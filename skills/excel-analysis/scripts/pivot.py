#!/usr/bin/env python3
"""CSV/XLSX 교차표를 생성합니다. 결과는 값 기반 표이며 네이티브 PivotTable은 아닙니다."""

import argparse
import csv
import html
import re
import sys
import tempfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xlsx_lite import read_xlsx, verify_roundtrip, write_xlsx  # noqa: E402


def read_csv(path):
    for enc in ("utf-8-sig", "cp949"):
        try:
            with path.open(encoding=enc, newline="") as stream:
                # Use the header alone so a malformed data row cannot change the dialect.
                first = next((line for line in stream if line.strip()), "")
                stream.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(first, delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
                reader = csv.reader(stream, delimiter=dialect.delimiter, strict=True)
                rows = []
                while True:
                    n = reader.line_num + 1
                    row = next(reader, None)
                    if row is None:
                        break
                    if row and (len(row) > 1 or row[0].strip()):
                        rows.append((n, row))
                return rows
        except UnicodeDecodeError:
            continue
    raise ValueError("인코딩 확인 필요 (UTF-8/CP949)")


def load(path, sheet):
    issues, currencies = {}, {}
    is_excel = path.suffix.lower() in (".xlsx", ".xlsm")
    if is_excel:
        numbers = {}
        book = read_xlsx(path, sheet=sheet, row_numbers=numbers, issues=issues, currencies=currencies)
        if not book:
            raise ValueError(f"시트를 찾을 수 없습니다: {sheet}")
        sheet = next(iter(book))
        rows = [(n, r) for n, r in zip(numbers.get(sheet, []), book[sheet])
                if any(v is not None and str(v).strip() for v in r)]
    else:
        if sheet:
            raise ValueError("--sheet는 XLSX에만 사용할 수 있습니다.")
        rows = read_csv(path)
    if not rows:
        raise ValueError("빈 표입니다.")
    line, labels = rows[0]
    header = [str(h).strip() if h is not None else "" for h in labels]
    if issues.get((sheet, line)) or "" in header or len(set(header)) != len(header):
        raise ValueError("빈 헤더, 오류 또는 중복 헤더를 확인하세요.")
    data = rows[1:]
    for n, row in data:
        if is_excel:
            # Missing trailing cells are normal in worksheet XML.
            while len(row) > len(header) and row[-1] is None:
                row.pop()
            row.extend([None] * (len(header) - len(row)))
        if len(row) != len(header):
            raise ValueError(f"원본 {n}행 필드 수가 헤더와 다릅니다. 쉼표가 든 값은 따옴표로 감싸세요.")
    return header, data, sheet, issues, currencies


def number(value, style_currency):
    text = str(value if value is not None else "").strip()
    markers = {"원": "KRW", "₩": "KRW", "$": "USD", "KRW": "KRW", "USD": "USD"}
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    match = re.fullmatch(
        r"([+-]?)\s*(KRW|USD|₩|\$)?\s*([+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)\s*(원|KRW|USD)?",
        text, re.I,
    )
    if not match:
        return None, None
    sign, left, raw, right = match.groups()
    if ((negative or sign) and raw.startswith(("+", "-"))) or (negative and sign):
        return None, None
    units = {markers[s.upper()] for s in (left, right) if s}
    if style_currency:
        units.add(style_currency)
    if len(units) > 1:
        raise ValueError("한 셀에 서로 다른 통화가 있습니다.")
    try:
        amount = Decimal(("-" if negative else sign) + raw.replace(",", ""))
    except InvalidOperation:
        return None, None
    if (not amount.is_finite() or not -15 <= amount.adjusted() <= 14
            or len(amount.normalize().as_tuple().digits) > 15):
        return None, None
    return amount, next(iter(units), None)


def fmt(value, digits):
    if value is None:
        return "N/A"
    if not -15 <= value.adjusted() <= 14 or digits + value.adjusted() >= 28:
        raise ValueError("집계가 지원하는 Excel 숫자 정밀도를 벗어났습니다.")
    rounded = value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if len(rounded.normalize().as_tuple().digits) > 15:
        raise ValueError("Excel에서 집계값을 정확히 저장할 수 없습니다.")
    return int(rounded) if rounded == rounded.to_integral_value() else float(rounded)


def md_cell(value):
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return f"{value:,}"
    return html.escape(str(value)).replace("|", r"\|").replace("\n", "<br>")


def run(a):
    header, data, sheet, issues, currencies = load(a.input, a.sheet)
    if a.list or a.preview or not a.rows:
        print(f"열: {header}\n데이터 행 수: {len(data)}")
        if a.preview:
            for _, row in data[:3]:
                print(row)
        return
    idx = {name: i for i, name in enumerate(header)}
    rows_cols = [s.strip() for s in a.rows.split(",")]
    filters = []
    for cond in a.where:
        col, sep, want = cond.partition("=")
        if not sep or col.strip() not in idx:
            raise ValueError("필터는 존재하는 열=값 형식이어야 합니다.")
        filters.append((idx[col.strip()], want.strip()))
    fields = rows_cols + [s for s in (a.cols, a.values) if s is not None]
    for name in fields:
        if name not in idx:
            raise ValueError(f"열 '{name}' 없음. 사용 가능: {header}")
    if a.agg != "count" and not a.values:
        raise ValueError("--values 필요")
    selected = {idx[c] for c in fields} | {i for i, _ in filters}
    currency_col = a.currency_column
    if currency_col is None:
        currency_col = next((h for h in header if h.lower() in {"통화", "통화코드", "currency", "currency_code"}), None)
    if currency_col and currency_col not in idx:
        raise ValueError(f"통화 열 없음: {currency_col}")
    if currency_col and a.agg != "count":
        selected.add(idx[currency_col])
    cells, counts = defaultdict(list), defaultdict(int)
    bad, audit, errors = [], [], []
    units = set()
    if a.currency:
        units.add(a.currency)
    valid, excluded, held = 0, 0, 0
    direct = Decimal(0)
    digits = 2
    for n, row in data:
        problems = issues.get((sheet, n), [])
        errors.extend([[n, address, reason] for _, address, reason in problems])
        blocking = [address for i, address, _ in problems if i in selected]
        if blocking:
            held += 1
            audit.append([n, "보류", ", ".join(blocking)])
            continue
        if any(str(row[i] if row[i] is not None else "").strip() != want for i, want in filters):
            excluded += 1
            audit.append([n, "제외", "필터 불일치"])
            continue
        def label_for(col):
            return str(row[idx[col]]).strip() if row[idx[col]] is not None else ""

        key = tuple(label_for(c) for c in rows_cols)
        col = label_for(a.cols) if a.cols else "값"
        if a.agg != "count":
            i = idx[a.values]
            num, unit = number(row[i], currencies.get((sheet, n, i)))
            if num is None:
                bad.append([n, "" if row[i] is None else str(row[i])])
                held += 1
                audit.append([n, "보류", "숫자 변환 실패"])
                continue
            if currency_col:
                raw_currency = label_for(currency_col).upper()
                code = {"원": "KRW", "₩": "KRW", "원화": "KRW", "$": "USD", "달러": "USD"}.get(
                    raw_currency, raw_currency)
                if not re.fullmatch("[A-Z]{3}", code):
                    held += 1
                    audit.append([n, "보류", "통화 코드 확인 필요"])
                    continue
                units.add(code)
            if unit:
                units.add(unit)
            if len(units) > 1:
                raise ValueError(f"원본 {n}행 통화 혼합 확인. 통화별 집계 또는 환산 기준이 필요합니다.")
            cells[(key, col)].append(num)
            direct += num
            digits = max(digits, -num.normalize().as_tuple().exponent)
        counts[(key, col)] += 1
        valid += 1
        audit.append([n, "유효", ""])
    if len(data) != valid + excluded + held or sum(counts.values()) != valid:
        raise ValueError("원본 행 수 대사 실패")
    keys = sorted({k for k, _ in counts})
    cols = sorted({c for _, c in counts})

    def cellval(ks, cs):
        vals, n = [], 0
        for k in ks:
            for c in cs:
                vals.extend(cells.get((k, c), []))
                n += counts.get((k, c), 0)
        if not n:
            return None
        if a.agg == "count":
            return Decimal(n)
        if a.agg == "avg":
            return sum(vals) / n
        return {"sum": sum, "min": min, "max": max}[a.agg](vals)

    label = f"{a.agg}({a.values or '행'})"
    head = [*rows_cols, *cols, "합계" if a.agg in ("count", "sum") else label] if a.cols else [*rows_cols, label]
    table = [head]
    for k in keys:
        line = [*k]
        if a.cols:
            line += [fmt(cellval([k], [c]), digits) if (k, c) in counts else None for c in cols]
        line.append(fmt(cellval([k], cols), digits))
        table.append(line)
    total = ["합계" if a.agg in ("count", "sum") else label, *[""] * (len(rows_cols) - 1)]
    if a.cols:
        total += [fmt(cellval(keys, [c]), digits) for c in cols]
    grand = cellval(keys, cols)
    total.append(fmt(grand, digits))
    check = "해당 없음 (sum 아님)"
    if not valid:
        check = "검산 불가 (유효 데이터 없음)"
    elif a.agg == "sum":
        displayed = sum(Decimal(str(row[-1])) for row in table[1:])
        if not direct == grand == displayed == Decimal(str(total[-1])):
            raise ValueError("원본·그룹·표시 총합 대사 실패")
        check = "PASS"
    table.append(total)
    scope = "유효 데이터 없음" if not valid else "잠정 (보류 제외)" if held else "유효 행 기준"
    unit = next(iter(units), "미지정")
    checks = [["항목", "값"], ["원본 데이터 행", len(data)], ["유효", valid], ["필터 제외", excluded],
              ["보류", held], ["행 수 대사", "PASS"], ["숫자 변환 실패 행", len(bad)], ["집계 상태", scope],
              ["집계", label], ["통화", unit], ["필터", "; ".join(a.where) or "없음"], ["총합 독립 대사", check]]
    sheets = {"Pivot": table, "Source": [header, *(r for _, r in data)], "Checks": checks,
              "Row_Audit": [["원본 행", "상태", "사유"], *audit]}
    if bad:
        sheets["Bad_Values"] = [["원본 행", "값"], *bad]
    if errors:
        sheets["Cell_Issues"] = [["원본 행", "셀", "사유"], *errors]
    md = ["# 교차표", "", f"- 입력 {md_cell(a.input.name)}, 집계 {md_cell(label)}, 통화 {unit}",
          f"- 원본 {len(data)}행 / 유효 {valid}행 / 필터 제외 {excluded}행 / 보류 {held}행",
          f"- {scope}, 총합 대사 {check}", "", "| " + " | ".join(map(md_cell, head)) + " |",
          "|" + "---|" * len(head)]
    md.extend("| " + " | ".join(map(md_cell, row)) + " |" for row in table[1:])
    if errors:
        md.extend(["", "## 셀 확인 필요", *[f"- {md_cell(c)} — {md_cell(reason)}" for _, c, reason in errors]])
    report = "\n".join(md) + "\n"
    a.output_dir.mkdir(parents=True, exist_ok=True)
    outputs = [a.output_dir / name for name in ("pivot.xlsx", "pivot.md")]
    for output in outputs:
        if output.is_symlink() or (output.exists() and (not output.is_file() or output.samefile(a.input))):
            raise ValueError(f"원본 또는 잘못된 출력 경로와 충돌합니다: {output}")
    with tempfile.TemporaryDirectory(dir=a.output_dir) as tmp:
        xlsx, markdown = [Path(tmp) / path.name for path in outputs]
        write_xlsx(xlsx, sheets)
        verify_roundtrip(xlsx, sheets)
        markdown.write_text(report, encoding="utf-8")
        xlsx.replace(outputs[0])
        markdown.replace(outputs[1])
    print(report, end="")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("--sheet")
    p.add_argument("--rows", help="행 기준 열 (쉼표로 여러 개)")
    p.add_argument("--cols", help="열 기준 열")
    p.add_argument("--values", help="숫자 열 (count면 생략 가능)")
    p.add_argument("--agg", default="sum", choices=["sum", "count", "avg", "min", "max"])
    p.add_argument("--currency-column", help="통화 코드 열 이름")
    p.add_argument("--currency", choices=["KRW", "USD"], help="표기 없는 값의 기준 통화")
    p.add_argument("--where", action="append", default=[], help="필터 '열=값' (여러 번 가능)")
    inspection = p.add_mutually_exclusive_group()
    inspection.add_argument("--list", action="store_true", help="열 이름과 행 수만 출력")
    inspection.add_argument("--preview", action="store_true", help="처음 3개 행도 출력")
    try:
        run(p.parse_args())
    except (OSError, csv.Error, ValueError, InvalidOperation, BadZipFile, KeyError) as exc:
        p.exit(2, f"교차표 생성 실패: {exc}\n")


if __name__ == "__main__":
    main()
