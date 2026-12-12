#!/usr/bin/env python3
"""Reconcile an integer-KRW sale/refund CSV and prepare an Excel dataset."""

import argparse
import csv
import html
import json
import re
import sqlite3
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


FIELDS = ("transaction_id", "date", "channel", "type", "amount_krw")
EXCEL_INTEGER_LIMIT = 999_999_999_999_999


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if len(set(header)) != len(header) or not set(FIELDS).issubset(header) or "source_row" in header:
            raise ValueError("필수 헤더를 확인하세요. 중복 헤더와 source_row는 사용할 수 없습니다.")
        records = []
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values:
                continue
            if len(values) != len(header):
                raise ValueError(f"CSV {line}행의 필드 수가 헤더와 다릅니다.")
            records.append((line, values, dict(zip(header, values))))
    return header, records


def normalized_amount(record):
    missing = [field for field in FIELDS if not record[field].strip()]
    if missing:
        raise ValueError("필수값 결측 (" + ", ".join(missing) + ")")
    try:
        parsed_date = date.fromisoformat(record["date"])
        if parsed_date.isoformat() != record["date"]:
            raise ValueError
    except ValueError:
        raise ValueError("거래일 오류 (YYYY-MM-DD 필요)") from None
    value = record["amount_krw"].strip()
    if not re.fullmatch(r"[+-]?[0-9]{1,15}", value):
        raise ValueError("금액 형식 오류 (15자리 이내 정수 KRW 필요)")
    amount = int(value)
    valid_sale = record["type"] == "sale" and amount > 0
    valid_refund = record["type"] == "refund" and amount < 0
    if not (valid_sale or valid_refund):
        raise ValueError("거래 유형 또는 금액 부호 오류")
    return amount


def clean(records):
    by_key = defaultdict(set)
    for _, values, record in records:
        if record["transaction_id"].strip():
            by_key[record["transaction_id"]].add(tuple(values))
    valid, exceptions, seen = [], [], set()
    for line, _, record in records:
        key = record["transaction_id"]
        if len(by_key.get(key, ())) > 1:
            exceptions.append([line, key, "HOLD", "동일 키의 내용 충돌"])
            continue
        if key in seen:
            exceptions.append([line, key, "EXCLUDED", "동일 행 중복"])
            continue
        if key.strip():
            seen.add(key)
        try:
            amount = normalized_amount(record)
        except ValueError as error:
            exceptions.append([line, key, "EXCLUDED", str(error)])
            continue
        valid.append([line, key, record["date"], record["channel"], record["type"], amount])
    return valid, exceptions


def summarize(valid):
    groups = defaultdict(lambda: [0, 0, 0, 0, 0])
    for _, _, _, channel, kind, amount in valid:
        values = groups[channel]
        column = 0 if kind == "sale" else 1
        values[column] += amount
        values[column + 3] += 1
        values[2] += amount
    pivot = [[channel, *values] for channel, values in sorted(groups.items())]
    totals = [sum(row[index] for row in pivot) for index in range(1, 6)]
    if any(abs(number) > EXCEL_INTEGER_LIMIT for row in pivot for number in row[1:]) or any(
        abs(number) > EXCEL_INTEGER_LIMIT for number in totals
    ):
        raise ValueError("집계가 Excel에서 정수로 정확히 표현할 수 있는 15자리 범위를 넘었습니다.")
    return pivot, totals


def verify_groups(valid, expected):
    with sqlite3.connect(":memory:") as database:
        database.execute("CREATE TABLE sales (channel TEXT, kind TEXT, amount INTEGER)")
        database.executemany("INSERT INTO sales VALUES (?, ?, ?)", (row[3:] for row in valid))
        independently_aggregated = database.execute("""
            SELECT channel,
                SUM(CASE WHEN kind = 'sale' THEN amount ELSE 0 END),
                SUM(CASE WHEN kind = 'refund' THEN amount ELSE 0 END),
                SUM(amount), SUM(kind = 'sale'), SUM(kind = 'refund')
            FROM sales GROUP BY channel ORDER BY channel
        """).fetchall()
    if independently_aggregated != [tuple(row) for row in expected]:
        raise ValueError("독립 SQL 검산과 채널별 집계가 일치하지 않습니다.")


def rounded(numerator, denominator):
    if denominator == 0:
        return "N/A"
    return str((Decimal(numerator) / denominator).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def cell(value):
    return html.escape(str(value), quote=False).replace("|", r"\|").replace("\n", "<br>")


def analyze(path):
    header, records = read_csv(path)
    valid, exceptions = clean(records)
    pivot, (sales, refunds, net, sales_count, refunds_count) = summarize(valid)
    verify_groups(valid, pivot)
    held = sum(row[2] == "HOLD" for row in exceptions)
    excluded = len(exceptions) - held
    checked_rows = len(records) == len(valid) + excluded + held
    checked_net = net == sum(row[-1] for row in valid)
    if not checked_rows or not checked_net:
        raise ValueError("원본 행 수 또는 순매출 대사가 실패했습니다.")
    average = rounded(sales, sales_count)
    refund_rate = rounded(-refunds * 100, sales)
    scope = "잠정 (충돌 보류)" if held else "유효 거래 범위"
    pivot_header = ["채널", "판매액 (KRW)", "환불액 (KRW)", "순매출 (KRW)", "판매 건수", "환불 건수"]
    kpis = [
        ["판매액 (KRW)", sales], ["환불액 절대값 (KRW)", -refunds], ["순매출 (KRW)", net],
        ["판매 건수", sales_count], ["환불 건수", refunds_count],
        ["평균 판매액 (KRW)", average if average == "N/A" else float(average)],
        ["금액 기준 환불률", refund_rate if refund_rate == "N/A" else float(Decimal(refund_rate) / 100)],
    ]
    sheets = {
        "Dashboard": [["지표", "값"], *kpis, ["집계 상태", scope]],
        "Pivot": [pivot_header, *pivot],
        "Data_Quality": [["원본 줄", "거래 ID", "처리 상태", "사유"], *exceptions],
        "Raw": [["source_row", *header], *[[line, *values] for line, values, _ in records]],
        "Clean": [["source_row", *FIELDS], *valid],
        "Checks": [
            ["항목", "값"], ["원본 데이터 행 수", len(records)], ["유효", len(valid)],
            ["제외", excluded], ["보류", held], ["행 수 대사", "PASS"],
            ["순매출 대사", "PASS"], ["SQL 채널별 검산", "PASS"],
        ],
    }
    lines = [
        "# 매출 분석 결과", "",
        f"- 입력 {cell(path.name)}", f"- 집계 범위 {scope}",
        f"- 원본 {len(records)}행 / 유효 {len(valid)}행 / 제외 {excluded}행 / 보류 {held}행",
        f"- 판매 {sales:,}원 ({sales_count}건), 환불 {abs(refunds):,}원 ({refunds_count}건), 순매출 **{net:,}원**",
        f"- 평균 판매액 {average if average == 'N/A' else f'{Decimal(average):,}원'}",
        f"- 금액 기준 환불률 {refund_rate if refund_rate == 'N/A' else refund_rate + '%'}",
        "- 평균 판매액은 판매액 ÷ 유효 판매 건수, 금액 기준 환불률은 환불액 절대값 ÷ 판매액으로 계산했다.",
        "", "## 채널별 교차표", "",
        "| " + " | ".join(pivot_header) + " |", "|---|---:|---:|---:|---:|---:|",
    ]
    lines.extend("| " + " | ".join([cell(row[0]), *(f"{value:,}" for value in row[1:])]) + " |" for row in pivot)
    lines.extend(["", "## 제외·보류 및 검산", ""])
    lines.extend(f"- CSV {line}행 ({cell(key)}) {status} — {reason}" for line, key, status, reason in exceptions)
    lines.append("- 행 수·순매출 대사와 채널별 독립 SQL 집계 PASS.")
    return sheets, "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        sheets, markdown = analyze(args.input)
        destinations = [args.output_dir / "analysis-data.json", args.output_dir / "analysis_summary.md"]
        if args.input.resolve() in [path.resolve() for path in destinations]:
            raise ValueError("결과 경로가 원본을 덮어씁니다.")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        destinations[0].write_text(json.dumps(sheets, ensure_ascii=False, indent=2), encoding="utf-8")
        destinations[1].write_text(markdown, encoding="utf-8")
    except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
        parser.exit(2, f"매출 분석 실패: {error}\n")


if __name__ == "__main__":
    main()
