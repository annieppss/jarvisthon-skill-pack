#!/usr/bin/env python3
"""수집한 표와 출처를 CSV·XLSX·MD로 저장한다. 표준 라이브러리만 사용."""

import argparse
import csv
import html
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
write_xlsx = None
for candidate in (HERE.parent.parent / "excel-analysis" / "scripts", HERE):
    if (candidate / "xlsx_lite.py").is_file():
        sys.path.insert(0, str(candidate))
        from xlsx_lite import verify_roundtrip, write_xlsx
        break


def md_cell(v):
    return html.escape(str("" if v is None else v)).replace("|", r"\|").replace("\n", "<br>")


def load(path):
    if path.suffix.lower() == ".json":
        d = json.loads(path.read_text(encoding="utf-8-sig"))
        return d["columns"], d["rows"], d.get("sources", []), d.get("as_of", "")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, strict=True))
    if not rows:
        raise ValueError("입력 표가 비었습니다.")
    return rows[0], rows[1:], [], ""


def save_csv(path, records):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream, quoting=csv.QUOTE_ALL).writerows(records)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        expected = [["" if v is None else str(v) for v in row] for row in records]
        if list(csv.reader(stream)) != expected:
            raise ValueError(f"CSV 재열기 대조 실패: {path.name}")


def export(a):
    if not a.name.strip() or a.name in {".", ".."} or "/" in a.name or "\\" in a.name:
        raise ValueError("--name에는 경로 없이 파일 기본 이름만 입력하세요.")
    cols, rows, sources, as_of = load(a.input)
    if not isinstance(cols, list) or not cols or not isinstance(rows, list):
        raise ValueError("열과 행 목록이 필요합니다.")
    bad = [i for i, r in enumerate(rows, 1) if not isinstance(r, list) or len(r) != len(cols)]
    if bad:
        raise ValueError(f"열 수가 다른 행: {bad[:10]}")
    sources = a.source or sources
    as_of = a.as_of or as_of
    if not isinstance(sources, list) or not all(isinstance(s, str) and s.strip() for s in sources) or not isinstance(as_of, str):
        raise ValueError("sources는 문자열 목록, as_of는 기준 시각 문자열이어야 합니다.")
    source = " | ".join(sources) or "미제공"
    time = as_of.strip() or "미제공"
    metadata = ["출처", "기준 시각"]
    links = [["데이터 순번", *metadata], *[[i, source, time] for i in range(1, len(rows) + 1)]]
    separate = a.keep_columns or any(c in cols for c in metadata)
    suffixes = [".csv", ".md"]
    if separate:
        suffixes.append(".sources.csv")
    if write_xlsx:
        suffixes.append(".xlsx")
    a.output_dir.mkdir(parents=True, exist_ok=True)
    paths = {ext: a.output_dir / (a.name + ext) for ext in suffixes}
    for path in paths.values():
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.samefile(a.input))):
            raise ValueError(f"원본 또는 잘못된 출력 경로와 충돌합니다: {path}")
    md = ["| " + " | ".join(map(md_cell, cols)) + " |", "|" + "---|" * len(cols)]
    md.extend("| " + " | ".join(map(md_cell, row)) + " |" for row in rows)
    md.extend(["", f"기준 시각: {md_cell(time)}", *[f"출처: {md_cell(s)}" for s in sources or ["미제공"]]])
    with tempfile.TemporaryDirectory(dir=a.output_dir) as tmp:
        staged = {ext: Path(tmp) / p.name for ext, p in paths.items()}
        if separate:
            save_csv(staged[".csv"], [cols, *rows])
            save_csv(staged[".sources.csv"], links)
        else:
            save_csv(staged[".csv"], [[*cols, *metadata], *[[*row, source, time] for row in rows]])
        if write_xlsx:
            sheets = {"Data": [cols, *rows], "Sources": links}
            write_xlsx(staged[".xlsx"], sheets)
            verify_roundtrip(staged[".xlsx"], sheets)
        staged[".md"].write_text("\n".join(md) + "\n", encoding="utf-8")
        for ext, path in paths.items():
            staged[ext].replace(path)
    if not sources or not as_of.strip():
        print("출처 또는 기준 시각이 미제공 상태입니다. 제출 전에 확인하세요.", file=sys.stderr)
    print(f"저장 완료: {len(rows)}행 × {len(cols)}개 원본 열")
    print("\n".join(map(str, paths.values())))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("--name", default="result")
    p.add_argument("--source", action="append", help="표에 공통인 출처 URL, 여러 번 지정 가능")
    p.add_argument("--as-of", help="시간대가 포함된 기준 시각")
    p.add_argument("--keep-columns", action="store_true", help="CSV 열을 유지하고 출처를 별도 CSV로 저장")
    try:
        export(p.parse_args())
    except (OSError, csv.Error, ValueError, KeyError, TypeError) as exc:
        p.exit(2, f"표 저장 실패: {exc}\n")


if __name__ == "__main__":
    main()
