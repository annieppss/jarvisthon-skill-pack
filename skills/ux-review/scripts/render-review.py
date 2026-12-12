#!/usr/bin/env python3
"""Render a review from scoped, evidence-backed findings."""

import argparse
import html
import json
import re
from collections import Counter
from pathlib import Path


STATUSES = ("PASS", "FAIL", "UNVERIFIED", "N/A")
SEVERITIES = ("P0", "P1", "P2", "P3")


def cell(value):
    return html.escape(str(value), quote=False).replace("|", r"\|").replace("\n", "<br>")


def text_field(record, key):
    value = record[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} 필드에 비어 있지 않은 문자열이 필요합니다.")
    return value


def luminance(color):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"색상은 #RRGGBB 형식이어야 합니다: {color}")
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return sum(weight * channel for weight, channel in zip((0.2126, 0.7152, 0.0722), linear))


def contrast_result(measurement):
    foreground = measurement["foreground"]
    background = measurement["background"]
    minimum = float(measurement.get("minimum", 4.5))
    if not 1 <= minimum <= 21:
        raise ValueError("최소 대비는 1~21 범위여야 합니다.")
    dark, light = sorted((luminance(foreground), luminance(background)))
    ratio = (light + 0.05) / (dark + 0.05)
    status = "PASS" if ratio >= minimum else "FAIL"
    displayed = f"{ratio:.2f}" if (float(f"{ratio:.2f}") >= minimum) == (ratio >= minimum) else repr(ratio)
    return status, f"{foreground} / {background}, {displayed}:1 (기준 {minimum:g}:1)"


def render(report):
    scope = report["scope"]
    rows = report["requirements"]
    if not rows:
        raise ValueError("검수 요구사항을 한 개 이상 입력하세요.")
    counts = Counter()
    findings = {}
    required_fail = False
    unverified = []
    matrix = []
    ids = set()
    for row in rows:
        row_id = text_field(row, "id")
        if row_id in ids:
            raise ValueError(f"중복 요구사항 ID: {row_id}")
        ids.add(row_id)
        evidence = text_field(row, "evidence")
        location = text_field(row, "location")
        if "contrast" in row:
            if "status" in row:
                raise ValueError(f"{row_id}에 contrast와 status 중 하나만 제공하세요.")
            status, measurement = contrast_result(row["contrast"])
            evidence = f"{evidence} ({measurement})"
        else:
            status = row["status"]
        required = row.get("required", True)
        if status not in STATUSES or not isinstance(required, bool):
            raise ValueError(f"{row_id}의 status 또는 required 값이 올바르지 않습니다.")
        counts[status] += 1
        requirement = text_field(row, "requirement")
        matrix.append((row_id, requirement, "필수" if required else "선택", status, location, evidence))
        if status == "UNVERIFIED":
            unverified.append((row_id, text_field(row, "followup")))
        if status == "FAIL":
            required_fail = required_fail or required
            issue = row["issue"]
            issue_id = text_field(issue, "id")
            severity = text_field(issue, "severity")
            if severity not in SEVERITIES:
                raise ValueError(f"{issue_id}의 심각도는 P0~P3여야 합니다.")
            details = tuple(text_field(issue, key) for key in ("severity", "impact", "fix", "retest"))
            grouped = findings.setdefault(issue_id, {"details": details, "rows": []})
            if grouped["details"] != details:
                raise ValueError(f"{issue_id}에 상충하는 결함 정보가 있습니다.")
            grouped["rows"].append((row_id, location))

    if counts["N/A"] == len(rows):
        verdict = "N/A"
    elif required_fail:
        verdict = "FAIL"
    elif findings or unverified:
        verdict = "PARTIAL"
    else:
        verdict = "PASS"
    severities = Counter(item["details"][0] for item in findings.values())
    lines = [
        "# UX 검수 결과", "",
        f"- 대상 {cell(text_field(scope, 'target'))}",
        f"- 사용자 목표 {cell(text_field(scope, 'goal'))}",
        f"- 확인 방법 {cell(text_field(scope, 'method'))}",
        f"- 전체 판정 **{verdict}**",
        "- 요구사항 " + " / ".join(f"{status} {counts[status]}건" for status in STATUSES),
        f"- 고유 결함 {len(findings)}건 (" + ", ".join(f"{item} {severities[item]}건" for item in SEVERITIES) + ")",
        "", "## 요구사항별 판정", "",
        "| ID | 요구사항 | 범위 | 상태 | 화면·요소 | 근거 |",
        "|---|---|---|---|---|---|",
    ]
    if verdict == "N/A":
        lines.insert(6, "- 적용 가능한 요구사항이 없습니다. 항목별 사유는 아래 근거를 확인하세요.")
    lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in matrix)
    lines.extend(["", "## 결함 및 재검수", ""])
    if findings:
        lines.extend([
            "| 결함 | 요구사항·위치 | 심각도 | 사용자 영향 | 수정안 | 재검수 조건 |",
            "|---|---|---|---|---|---|",
        ])
        for issue_id, item in sorted(findings.items(), key=lambda pair: pair[1]["details"][0]):
            locations = ", ".join(f"{row_id} ({location})" for row_id, location in item["rows"])
            lines.append("| " + " | ".join(map(cell, (issue_id, locations, *item["details"]))) + " |")
    else:
        lines.append("확인된 결함 0건.")
    if unverified:
        lines.extend(["", "## 미검증 및 확인 방법", ""])
        lines.extend(f"- {cell(row_id)} — {cell(followup)}" for row_id, followup in unverified)
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.output.resolve():
            raise ValueError("입력과 출력에 다른 경로를 사용하세요.")
        report = json.loads(args.input.read_text(encoding="utf-8-sig"))
        markdown = render(report)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"보고서 생성 실패: {error}\n")


if __name__ == "__main__":
    main()
