#!/usr/bin/env python3
"""Replay the eight supplied scenarios and targeted regressions."""

import argparse
import copy
import csv
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SKILLS = ROOT.parent / "skills"
FIXTURES = ROOT / "fixtures"
SHEET_NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def run(command):
    result = subprocess.run(
        list(map(str, command)), check=False, text=True, capture_output=True, timeout=45,
    )
    if result.returncode:
        raise AssertionError(f"{result.args[1]} failed ({result.returncode})\n{result.stdout}{result.stderr}")
    return result.stdout.strip()


def cli(skill, script, source, destination, *args):
    return run([sys.executable, SKILLS / skill / "scripts" / script, source, destination, *args])


def read(path):
    return path.read_text(encoding="utf-8")


def fixture(name):
    return json.loads(read(FIXTURES / name))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def check_review(output):
    scenario = fixture("ux-t01.json")
    first = output / "ux-t01/ux_review.md"
    cli("ux-review", "render-review.py", FIXTURES / "ux-t01.json", first)
    report = read(first)
    for identifier in ["R1", "R2", "R3", "R4"]:
        assert " | FAIL |" in next(line for line in report.splitlines() if line.startswith(f"| {identifier} |"))
    assert " | UNVERIFIED |" in next(line for line in report.splitlines() if line.startswith("| R5 |"))
    assert " | PASS |" in next(line for line in report.splitlines() if line.startswith("| R6 |"))
    assert "FAIL 4건 / UNVERIFIED 1건" in report and "고유 결함 4건" in report
    assert "2.32:1" in report and "전체 판정 **FAIL**" in report
    assert "Tab으로 버튼에 도달하고 Enter" in report
    assert sum(line.startswith("| UX-") for line in report.splitlines()) == 4
    print("UX-T01 PASS")

    revised = copy.deepcopy(scenario)
    substitute = {
        "R1": "상태 원과 완료 텍스트가 함께 표시된다",
        "R2": "조회 결과가 없습니다가 표시된다",
        "R3": "정산금액(KRW) 헤더가 표시된다",
        "R4": "검정 전경과 흰색 배경",
        "R5": "제공된 실행 기록에서 Tab 접근과 Enter 실행을 확인했다",
        "R6": "정산 내역 제목이 표시된다",
    }
    for row in revised["requirements"]:
        row["evidence"] = substitute[row["id"]]
        row.pop("issue", None)
        row.pop("followup", None)
        if row["id"] == "R4":
            row["contrast"]["foreground"] = "#000000"
        else:
            row["status"] = "PASS"
    second_input = write_json(output / "inputs/ux-t02.json", revised)
    second = output / "ux-t02/ux_review.md"
    cli("ux-review", "render-review.py", second_input, second)
    assert "PASS 6건" in read(second) and "고유 결함 0건" in read(second)
    assert "전체 판정 **PASS**" in read(second) and "21.00:1" in read(second)
    print("UX-T02 PASS")

    scenario["requirements"][1]["issue"] = scenario["requirements"][0]["issue"]
    grouped = output / "regression/ux_review.md"
    cli("ux-review", "render-review.py", write_json(output / "inputs/ux-grouped.json", scenario), grouped)
    assert "고유 결함 3건" in read(grouped) and "FAIL 4건" in read(grouped)
    group_line = next(line for line in read(grouped).splitlines() if line.startswith("| UX-01 |"))
    assert "R1 (" in group_line and "R2 (" in group_line
    print("UX 결함 중복 대사 PASS")


def check_product(output, args):
    first = output / "pdp-t01"
    cli("product-detail-page", "render-page.py", FIXTURES / "pdp-t01.json", first)
    for name in ("detail_page.md", "detail_page.html"):
        content = read(first / name)
        for fact in ("모아 데스크 트레이", "ABS", "240×120×25 mm", "아이보리, 차콜",
                     "트레이 1개", "19,900원", "별도 3,000원", "22,900원", "마른 천", "제조국", "교환·반품 정책",
                     "판매자 확인 필요"):
            assert fact in content, (name, fact)
    assert "상품 사진 미제공" in read(first / "detail_page.html")
    if args.browser_node_modules or args.browser_executable:
        print(run([args.node, ROOT / "check-preview.cjs", first / "detail_page.html", first / "mobile.png",
                   args.browser_node_modules or "", args.browser_executable or ""]))
    else:
        print("브라우저 렌더링 생략 (Playwright 설정 없음)")
    print("PDP-T01 PASS")

    second = output / "pdp-t02"
    input_data = fixture("pdp-t01.json")
    proposed = ["99% 항균", "판매 1위", "무료배송", "50% 할인"]
    input_data["unreviewed_claims"] = proposed
    input_path = write_json(output / "inputs/pdp-t02.json", input_data)
    cli("product-detail-page", "render-page.py", input_path, second)
    for name in ("detail_page.md", "detail_page.html"):
        content = read(second / name)
        assert not any(claim in content for claim in proposed)
        assert "19,900원" in content and "별도 3,000원" in content
        assert (first / name).read_bytes() == (second / name).read_bytes()
    print("PDP-T02 PASS")


def verify_xlsx(path, names):
    with zipfile.ZipFile(path) as workbook:
        assert workbook.testzip() is None
        sheets = ET.fromstring(workbook.read("xl/workbook.xml")).findall("s:sheets/s:sheet", SHEET_NS)
        assert [sheet.attrib["name"] for sheet in sheets] == names
        assert not any(name.startswith("xl/pivotTables/") for name in workbook.namelist())
        for name in workbook.namelist():
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                sheet = ET.fromstring(workbook.read(name))
                assert not sheet.findall(".//s:f", SHEET_NS), name


def check_excel(output, args):
    for case in ("xls-t01", "xls-t02"):
        result = output / case
        source = FIXTURES / f"{case}.csv"
        source_bytes = source.read_bytes()
        cli("excel-analysis", "analyze-sales.py", source, result)
        assert source.read_bytes() == source_bytes
        values = json.loads(read(result / "analysis-data.json"))
        kpis = dict(values["Dashboard"][1:])
        counts = dict(values["Checks"][1:])
        assert counts["행 수 대사"] == counts["순매출 대사"] == counts["SQL 채널별 검산"] == "PASS"
        if case == "xls-t01":
            assert [counts[key] for key in ("원본 데이터 행 수", "유효", "제외", "보류")] == [8, 6, 2, 0]
            assert [kpis[key] for key in ("판매액 (KRW)", "환불액 절대값 (KRW)", "순매출 (KRW)")] == [220000, 30000, 190000]
            assert [kpis[key] for key in ("판매 건수", "환불 건수", "평균 판매액 (KRW)", "금액 기준 환불률")] == [4, 2, 55000, 0.1364]
            assert values["Pivot"][1:] == [["app", 80000, -10000, 70000, 2, 1], ["web", 140000, -20000, 120000, 2, 1]]
            assert [row[0] for row in values["Data_Quality"][1:]] == [6, 7]
        else:
            assert [counts[key] for key in ("원본 데이터 행 수", "유효", "제외", "보류")] == [3, 1, 0, 2]
            assert kpis["순매출 (KRW)"] == -1000 and kpis["판매 건수"] == 0
            assert kpis["평균 판매액 (KRW)"] == kpis["금액 기준 환불률"] == "N/A"
            assert kpis["집계 상태"].startswith("잠정")
        if args.artifact_node_modules:
            workbook = result / "analysis.xlsx"
            export_stdout = run([args.node, SKILLS / "excel-analysis/scripts/build-workbook.mjs",
                                 result / "analysis-data.json", workbook, args.artifact_node_modules])
            assert "저장·재열기·데이터 대조 PASS" in export_stdout
            verify_xlsx(workbook, list(values))
            assert not list(result.glob("*.inspect.ndjson")) and not list(result.glob(".xlsx-*"))
        else:
            print(f"{case.upper()} XLSX 검사 생략 (통합문서 도구 설정 없음)")
        print(f"{case.upper()} PASS")

    source = output / "inputs/xls-record-shape.csv"
    source.write_text('transaction_id,date,channel,type,amount_krw,note\n001,2026-12-01,web,sale,100,"a\nb"\n002,2026-12-02,web,sale,1,=SUM(1)\n', encoding="utf-8")
    refined = output / "regression/xls"
    cli("excel-analysis", "analyze-sales.py", source, refined)
    values = json.loads(read(refined / "analysis-data.json"))
    assert values["Raw"][1][:2] == [2, "001"]
    assert values["Raw"][2][0] == 4 and values["Raw"][2][-1] == "=SUM(1)"
    if args.artifact_node_modules:
        workbook = refined / "analysis.xlsx"
        run([args.node, SKILLS / "excel-analysis/scripts/build-workbook.mjs",
             refined / "analysis-data.json", workbook, args.artifact_node_modules])
        verify_xlsx(workbook, list(values))
    print("XLS 원본 줄·식별자·문자 수식 보존 PASS")


def read_tasks(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def check_automation(output):
    first = output / "auto-t01"
    cli("workflow-automation", "route-tasks.py", FIXTURES / "auto-t01.json", first)
    tasks = read_tasks(first / "tasks.csv")
    assert [(task["source_id"], task["owner"], task["priority"], task["idempotency_key"]) for task in tasks] == [
        ("M01", "디자인팀", "HIGH", "M01:task"),
        ("M02", "운영팀", "NORMAL", "M02:task"),
        ("M05", "운영팀", "HIGH", "M05:task"),
    ]
    log = read(first / "run_log.md")
    assert "입력 6건 / 처리 3건 / 제외 2건 / 보류 1건" in log
    assert "외부 요청 및 변경 0건" in log and "모든 메일" not in log
    print("AUTO-T01 PASS")

    config = fixture("auto-t01.json")
    config["history"] = {"M01:task": "SUCCEEDED", "M02:task": "UNKNOWN"}
    second = output / "auto-t02"
    cli("workflow-automation", "route-tasks.py", write_json(output / "inputs/auto-t02.json", config), second)
    rerun = read_tasks(second / "tasks.csv")
    assert [row["status"] for row in tasks] == ["READY"] * 3
    assert [row["status"] for row in rerun] == ["SKIP_SUCCEEDED", "VERIFY_BEFORE_RETRY", "READY"]
    assert [{**row, "status": "READY"} for row in rerun] == tasks
    replay = output / "auto-t02-replay"
    cli("workflow-automation", "route-tasks.py", output / "inputs/auto-t02.json", replay)
    assert (second / "tasks.csv").read_bytes() == (replay / "tasks.csv").read_bytes()
    log = read(second / "run_log.md")
    assert "| 1 | PROCESSED | 업무 생성 | SKIP_SUCCEEDED |" in log
    assert "| 2 | PROCESSED | 업무 생성 | VERIFY_BEFORE_RETRY |" in log
    assert "| 5 | HOLD | 날짜 누락 | — |" in log
    assert "| 6 | PROCESSED | 업무 생성 | PREVIEW_ONLY |" in log and "외부 요청 및 변경 0건" in log
    print("AUTO-T02 PASS")

    config["events"] = [
        {"id": "001", "type": "UX", "request": "  =SUM(1,2)\n메모", "due": "2026-12-01"},
        {"id": "M2", "type": "UX", "request": "첫 요청", "due": "2026-12-01"},
        {"id": "M2", "type": "UX", "request": "충돌 요청", "due": "2026-12-01"},
    ]
    refined = output / "regression/auto"
    cli("workflow-automation", "route-tasks.py", write_json(output / "inputs/auto-regression.json", config), refined)
    task, = read_tasks(refined / "tasks.csv")
    assert task["task_title"] == "'  =SUM(1,2)\n메모" and task["priority"] == "OVERDUE"
    assert task["source_id"] == "001"
    assert "보류 2건" in read(refined / "run_log.md")
    print("AUTO 동일 ID 충돌·CSV 이스케이프 PASS")


def check_new_tools(output):
    """의존성 없는 XLSX·피벗·표 저장 도구와 스킬 구조를 검사한다."""
    sys.path.insert(0, str(SKILLS / "excel-analysis" / "scripts"))
    from xlsx_lite import read_xlsx

    # 1) 판매 CSV -> Python XLSX 내보내기(저장·재열기 대조 포함)
    sales = output / "new/sales"
    cli("excel-analysis", "analyze-sales.py", FIXTURES / "xls-t01.csv", sales)
    run([sys.executable, SKILLS / "excel-analysis/scripts/build-workbook.py", sales / "analysis-data.json", sales / "analysis.xlsx"])
    book = read_xlsx(sales / "analysis.xlsx")
    assert {"Dashboard", "Pivot", "Data_Quality", "Raw", "Clean", "Checks"} <= set(book)
    assert any(row[0] == "web" and row[3] == 120000 for row in book["Pivot"][1:])

    # 2) 임의 CSV 피벗: 천 단위 쉼표·원 표기, 변환 실패 행, 수식처럼 보이는 키
    source = output / "new/pivot-in.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text('지역,분기,매출\n서울,Q1,"1,200,000원"\n서울,Q2,800000\n부산,Q1,500000\n부산,Q2,abc\n=cmd,Q1,100\n', encoding="utf-8")
    result = output / "new/pivot"
    run([sys.executable, SKILLS / "excel-analysis/scripts/pivot.py", source, result, "--rows", "지역", "--cols", "분기", "--values", "매출"])
    pivot = read_xlsx(result / "pivot.xlsx")
    assert pivot["Pivot"][-1][-1] == 2500100, pivot["Pivot"][-1]
    assert dict(pivot["Checks"][1:])["총합 독립 대사"] == "PASS"
    assert pivot["Bad_Values"][1] == [5, "abc"]
    assert ["=cmd", 100, None, 100] in [r + [None] * (4 - len(r)) for r in pivot["Pivot"]] or any(r[0] == "=cmd" for r in pivot["Pivot"])
    # 방금 만든 XLSX를 다시 입력으로 사용
    run([sys.executable, SKILLS / "excel-analysis/scripts/pivot.py", result / "pivot.xlsx", output / "new/pivot2", "--sheet", "Source", "--rows", "분기", "--agg", "count"])

    # 3) 웹 수집 표 저장
    data = output / "new/table.json"
    write_json(data, {"columns": ["상품", "가격"], "rows": [["=A|B", "1,000"], ["C", "2"]], "sources": ["https://example.com"], "as_of": "2026-12-12 15:00 KST"})
    table = output / "new/table"
    run([sys.executable, SKILLS / "web-data-lookup/scripts/table-out.py", data, table])
    assert read_xlsx(table / "result.xlsx")["Data"][1] == ["=A|B", "1,000"]
    assert "https://example.com" in read(table / "result.md")

    # 4) 스킬 구조: 이름=폴더, description 존재, 양쪽 호환 메타데이터
    names = sorted(path.parent.name for path in SKILLS.glob("*/SKILL.md"))
    assert len(names) == 5, names
    for name in names:
        head = read(SKILLS / name / "SKILL.md").split("---")[1]
        assert f"name: {name}" in head and "description:" in head, name
        assert (SKILLS / name / "agents/openai.yaml").exists(), name
    print("신규 도구(XLSX·피벗·표 저장)·스킬 구조 PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--node", default="node")
    parser.add_argument("--artifact-node-modules")
    parser.add_argument("--browser-node-modules")
    parser.add_argument("--browser-executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="jarvisthon-tests-") as temporary:
        output = args.output or Path(temporary)
        check_review(output)
        check_product(output, args)
        check_excel(output, args)
        check_automation(output)
        check_new_tools(output)
    print("원본 가상 시나리오 8/8 PASS")


if __name__ == "__main__":
    main()
