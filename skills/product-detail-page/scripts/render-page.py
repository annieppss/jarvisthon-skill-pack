#!/usr/bin/env python3
"""Render reviewed product details as Markdown and offline HTML."""

import argparse
import base64
import html
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from string import Template
from urllib.parse import urlsplit


GROUPS = {"spec": "상품 정보와 구성", "care": "사용·관리", "terms": "가격과 구매 조건"}
IMAGE_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp", ".gif": "gif"}


def escape(value):
    return html.escape(value)


def cell(value):
    return escape(value).replace("|", r"\|").replace("\n", "<br>")


def compact(value):
    return re.sub(r"[\s,]", "", unicodedata.normalize("NFKC", value)).lower()


def check_claims(section, facts):
    """Check common explicit claims. Editorial review is still required."""
    support = [facts[key] for key in section["fact_ids"]]
    cited = [compact(f["label"] + " " + f["value"]) for f in support]
    shipping = [f for f in facts.values() if re.fullmatch(
        r"(?:기본|일반|국내|단품)?(?:배송비|배송료|배송|배송조건|배송정책)", compact(f["label"])
    )]
    free = {"무료", "무료배송", "배송비무료", "0", "0원", "배송비0원", "없음"}
    free_pattern = r"무료배송|배송(?:비|료)?(?:는|가|이)?(?:무료|0원|없음)"
    for field in ("title", "copy", "visual"):
        text = compact(section.get(field, ""))
        if re.search(free_pattern, text):
            verified = any(f in support and compact(f["value"]) in free for f in shipping)
            conflict = any(compact(f["value"]) not in free for f in shipping)
            if conflict or not verified:
                raise ValueError("무료배송 근거가 없거나 배송 조건과 충돌합니다. 조건부 배송은 별도로 검토하세요.")
        for match in re.finditer(r"(?:기본)?배송(?:비|료)(?:는|가|이)?(?:별도)?[:：]?(\d+)원", text):
            amount = int(match[1])
            if amount and not any(f in support and re.search(
                    rf"(?<!\d){amount}원", compact(f["value"])) for f in shipping):
                raise ValueError("카피의 배송비와 인용한 배송 조건을 확인하세요.")
        for claim in re.findall(r"\d+(?:\.\d+)?%(?:항균|할인)|(?:판매|매출)\d+위|항균\d+(?:\.\d+)?%", text):
            if not any(re.search(r"(?<!\d)" + re.escape(claim), item) for item in cited):
                raise ValueError(f"인용한 근거에서 확인되지 않는 주장: {claim}")


def validate(data):
    for name in ("product_name", "category", "audience"):
        if not data[name].strip():
            raise ValueError(f"{name}에 비어 있지 않은 값이 필요합니다.")
    facts = data["facts"]
    if not facts:
        raise ValueError("확인된 상품 사실이 한 개 이상 필요합니다.")
    known_ids = set()
    for fact in facts:
        if any(not fact[key].strip() for key in ("id", "label", "value")):
            raise ValueError("각 사실에 ID, 제목, 값이 필요합니다.")
        if fact["id"] in known_ids or fact.get("group", "spec") not in GROUPS:
            raise ValueError(f"중복 ID 또는 잘못된 그룹: {fact['id']}")
        known_ids.add(fact["id"])
    by_id = {f["id"]: f for f in facts}
    for section in data.get("sections", []):
        ids = section["fact_ids"]
        if not section["title"].strip() or not section["copy"].strip():
            raise ValueError("섹션에는 제목과 카피가 필요합니다.")
        if not isinstance(ids, list) or not ids or set(ids) - known_ids:
            raise ValueError(f"섹션의 근거 ID를 확인하세요: {section['title']}")
        check_claims(section, by_id)
    unknown = data.get("unknown", [])
    if not isinstance(unknown, list) or any(not item.strip() for item in unknown):
        raise ValueError("unknown에 확인할 항목의 목록을 제공하세요.")
    reviewed = data.get("reviewed_for_publication", False)
    if not isinstance(reviewed, bool):
        raise ValueError("reviewed_for_publication에는 true 또는 false를 사용하세요.")


def render_visual(image, root):
    if image is None:
        return '<figure class="image-placeholder"><figcaption>상품 사진 미제공</figcaption></figure>'
    path = (root / image["path"]).resolve()
    media_type = IMAGE_TYPES.get(path.suffix.lower())
    if Path(image["path"]).is_absolute() or not path.is_relative_to(root) or not media_type:
        raise ValueError("입력 폴더 안의 PNG, JPEG, WebP 또는 GIF를 선택하세요.")
    alt = image["alt"].strip()
    if not alt:
        raise ValueError("상품 이미지의 대체 텍스트가 필요합니다.")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<figure><img alt="{escape(alt)}" src="data:image/{media_type};base64,{encoded}"></figure>'


def render_html(data, root, draft):
    groups = defaultdict(list)
    for fact in data["facts"]:
        groups[fact.get("group", "spec")].append(
            f'<div class="specification"><dt>{escape(fact["label"])}</dt><dd>{escape(fact["value"])}</dd></div>'
        )
    facts = [
        f'<section><h2>{title}</h2><dl>{"".join(groups[group])}</dl></section>'
        for group, title in GROUPS.items() if groups[group]
    ]
    sections = [
        f'<section><h2>{escape(item["title"])}</h2><p>{escape(item["copy"])}</p></section>'
        for item in data.get("sections", [])
    ]
    unknown = "".join(f"<li>{escape(item)}</li>" for item in data.get("unknown", []))
    status = ""
    if draft:
        list_html = f"<ul>{unknown}</ul>" if unknown else ""
        status = f'<section class="status"><h2>판매자 확인 필요</h2>{list_html}</section>'
    url = data.get("purchase_url")
    cta = "<span>구매 버튼 예시</span>"
    if url and not draft:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("구매 링크는 인증 정보가 없는 유효한 HTTPS 주소여야 합니다.")
        cta = f'<a href="{escape(url)}">구매하기</a>'
    template_path = Path(__file__).resolve().parents[1] / "assets" / "detail-page.html"
    template = Template(template_path.read_text(encoding="utf-8"))
    return template.substitute(
        title=escape(data["product_name"]), category=escape(data["category"]),
        visual=render_visual(data.get("image"), root), sections="\n".join(sections),
        facts="\n".join(facts), cta=cta, status=status,
    )


def render_markdown(data, draft):
    status = "판매자 확인 필요 초안" if draft else "제작 완료"
    lines = [
        "# 상세페이지 콘텐츠 명세", "",
        f"- 상품명 {cell(data['product_name'])}",
        f"- 상품 유형 {cell(data['category'])}",
        f"- 타깃 {cell(data['audience'])}",
        f"- 상태 **{status}**",
        "", "## 섹션별 카피", "",
        "| 섹션 | 카피 | 비주얼 | 근거 ID |", "|---|---|---|---|",
    ]
    for item in data.get("sections", []):
        columns = (item["title"], item["copy"], item.get("visual", "텍스트"), ", ".join(item["fact_ids"]))
        lines.append("| " + " | ".join(map(cell, columns)) + " |")
    lines.extend(["", "## 상품 정보 및 구매 조건", "", "| ID | 항목 | 값 |", "|---|---|---|"])
    for fact in data["facts"]:
        lines.append("| " + " | ".join(cell(fact[key]) for key in ("id", "label", "value")) + " |")
    lines.extend([
        "", "## 디자인 가이드", "",
        "- 모바일 단일 열, 본문 기본 16px, 시스템 글꼴, 중립 배경과 진녹색 강조색을 사용한다.",
        "- 실제 상품 사진은 제공된 이미지로 구성한다." if data.get("image") else "- 상품 사진 미제공 안내를 표시한다.",
        "", "## 확인 필요 사항", "",
    ])
    unknown = data.get("unknown", [])
    lines.extend(f"- {cell(item)}" for item in unknown)
    if not unknown:
        lines.append("판매 정보 검토 필요." if draft else "입력 기준 확인 필요 항목 없음.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--format", choices=("md", "html", "both"), default="both")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        validate(data)
        draft = bool(data.get("unknown")) or not data.get("reviewed_for_publication", False)
        outputs = {}
        if args.format in ("md", "both"):
            outputs["detail_page.md"] = render_markdown(data, draft)
        if args.format in ("html", "both"):
            outputs["detail_page.html"] = render_html(data, args.input.resolve().parent, draft)
        if args.input.resolve() in [(args.output_dir / name).resolve() for name in outputs]:
            raise ValueError("결과 경로가 원본을 덮어씁니다.")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in outputs.items():
            (args.output_dir / filename).write_text(content, encoding="utf-8")
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        parser.exit(2, f"상세페이지 생성 실패: {error}\n")


if __name__ == "__main__":
    main()
