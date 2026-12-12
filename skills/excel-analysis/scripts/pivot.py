#!/usr/bin/env python3
"""임의의 CSV/XLSX 표에서 교차표(피벗형 집계)를 만든다. 표준 라이브러리만 사용.

예) python3 pivot.py sales.csv out/ --rows 지역 --cols 분기 --values 매출 --agg sum
    python3 pivot.py data.xlsx out/ --sheet Sheet1 --list        # 열 이름·행 수만 확인
결과: out/pivot.xlsx (Pivot, Source, Checks 시트), out/pivot.md
주의: 값으로 채운 교차표이며 Excel 네이티브 PivotTable 객체는 아니다.
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xlsx_lite import read_xlsx, verify_roundtrip, write_xlsx  # noqa: E402


def load(path, sheet):
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        book = read_xlsx(path)
        name = sheet or next(iter(book))
        rows = book[name]
    else:
        for enc in ("utf-8-sig", "cp949"):
            try:
                with path.open(encoding=enc, newline="") as f:
                    sample = f.read(4096)
                    f.seek(0)
                    try:
                        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                    except csv.Error:
                        dialect = csv.excel
                    rows = list(csv.reader(f, dialect))
                break
            except UnicodeDecodeError:
                continue
        else:
            sys.exit("인코딩을 읽을 수 없습니다 (UTF-8/CP949 시도).")
    rows = [r for r in rows if any(str(c).strip() for c in r if c is not None)]
    if not rows:
        sys.exit("빈 표입니다.")
    header = [str(h).strip() for h in rows[0]]
    return header, [list(r) + [None] * (len(header) - len(r)) for r in rows[1:]]


def to_number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Decimal(str(value))
    text = re.sub(r"[,\s원₩$]", "", str(value or ""))
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return Decimal(text)
    except Exception:
        return None


def fmt(x):
    if x is None:
        return "N/A"
    x = x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(x) if x == x.to_integral_value() else float(x)


def agg(values, how, count_all):
    if how == "count":
        return Decimal(count_all)
    if not values:
        return None
    return {"sum": sum(values), "avg": sum(values) / len(values), "min": min(values), "max": max(values)}[how]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("--sheet")
    p.add_argument("--rows", help="행 기준 열 (쉼표로 여러 개)")
    p.add_argument("--cols", help="열 기준 열 (선택)")
    p.add_argument("--values", help="집계할 숫자 열 (count면 생략 가능)")
    p.add_argument("--agg", default="sum", choices=["sum", "count", "avg", "min", "max"])
    p.add_argument("--where", action="append", default=[], help="필터 '열=값' (여러 번 가능)")
    p.add_argument("--list", action="store_true", help="열 이름과 행 수만 출력")
    a = p.parse_args()

    header, data = load(a.input, a.sheet)
    if a.list or not a.rows:
        print(f"열: {header}\n데이터 행 수: {len(data)}")
        for r in data[:3]:
            print(r)
        return
    idx = {h: i for i, h in enumerate(header)}
    for name in [*a.rows.split(","), a.cols, a.values]:
        if name and name not in idx:
            sys.exit(f"열 '{name}' 없음. 사용 가능: {header}")
    if a.agg != "count" and not a.values:
        sys.exit("--values 필요")
    rows_cols = a.rows.split(",")
    for cond in a.where:
        col, _, want = cond.partition("=")
        data = [r for r in data if str(r[idx[col]]).strip() == want]

    cells, bad = defaultdict(list), []
    counts = defaultdict(int)
    for n, r in enumerate(data, 2):
        key = tuple(str(r[idx[c]]).strip() for c in rows_cols)
        col = str(r[idx[a.cols]]).strip() if a.cols else "값"
        counts[(key, col)] += 1
        if a.agg != "count":
            num = to_number(r[idx[a.values]])
            if num is None:
                bad.append([n, str(r[idx[a.values]])])
                continue
            cells[(key, col)].append(num)
    keys = sorted({k for k, _ in counts})
    cols = sorted({c for _, c in counts})

    def cellval(ks, cs):
        vals, n = [], 0
        for k in ks:
            for c in cs:
                vals += cells.get((k, c), [])
                n += counts.get((k, c), 0)
        return agg(vals, a.agg, n) if n else None

    label = f"{a.agg}({a.values or '행'})"
    head = [*rows_cols, *cols, "합계"] if a.cols else [*rows_cols, label]
    table = [head]
    for k in keys:
        line = [*k]
        line += [fmt(cellval([k], [c])) if (k, c) in counts else None for c in cols] if a.cols else []
        line.append(fmt(cellval([k], cols)))
        table.append(line)
    total = ["합계", *[""] * (len(rows_cols) - 1)]
    total += [fmt(cellval(keys, [c])) for c in cols] if a.cols else []
    total.append(fmt(cellval(keys, cols)))
    table.append(total)

    # 독립 재계산: 합계(sum) 대사
    check = "해당 없음 (sum 아님)"
    if a.agg == "sum":
        direct = sum(to_number(r[idx[a.values]]) or 0 for r in data)
        grand = cellval(keys, cols) or Decimal(0)
        check = "PASS" if direct == grand else "FAIL"
    checks = [["항목", "값"], ["원본 데이터 행", len(data)], ["숫자 변환 실패 행", len(bad)],
              ["집계", label], ["필터", "; ".join(a.where) or "없음"], ["총합 독립 대사", check]]
    sheets = {"Pivot": table, "Source": [header, *data], "Checks": checks}
    if bad:
        sheets["Bad_Values"] = [["원본 행", "값"], *bad]
    a.output_dir.mkdir(parents=True, exist_ok=True)
    write_xlsx(a.output_dir / "pivot.xlsx", sheets)
    verify_roundtrip(a.output_dir / "pivot.xlsx", sheets)
    md = ["# 교차표", "", f"- 입력 {a.input.name}, 집계 {label}, 행 {len(data)}개, 변환 실패 {len(bad)}개, 총합 대사 {check}", "",
          "| " + " | ".join(map(str, head)) + " |", "|" + "---|" * len(head)]
    md += ["| " + " | ".join("" if c is None else f"{c:,}" if isinstance(c, (int, float)) else str(c) for c in row) + " |"
           for row in table[1:]]
    (a.output_dir / "pivot.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    if check == "FAIL":
        sys.exit(2)


if __name__ == "__main__":
    main()
