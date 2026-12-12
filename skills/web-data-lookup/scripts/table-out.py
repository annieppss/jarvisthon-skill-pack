#!/usr/bin/env python3
"""수집한 표를 CSV·XLSX·MD로 저장한다. 표준 라이브러리만 사용."""

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for candidate in (HERE.parent.parent / "excel-analysis" / "scripts", HERE):
    if (candidate / "xlsx_lite.py").exists():
        sys.path.insert(0, str(candidate))
try:
    from xlsx_lite import verify_roundtrip, write_xlsx
except ImportError:
    write_xlsx = None


def md_cell(v):
    return str("" if v is None else v).replace("|", r"\|").replace("\n", "<br>")


def load(path):
    if path.suffix.lower() == ".json":
        d = json.loads(path.read_text(encoding="utf-8"))
        return d["columns"], d["rows"], d.get("sources", []), d.get("as_of", "")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:], [], ""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output_dir", type=Path)
    p.add_argument("--name", default="result")
    a = p.parse_args()
    cols, rows, sources, as_of = load(a.input)
    bad = [i for i, r in enumerate(rows, 1) if len(r) != len(cols)]
    if bad:
        sys.exit(f"열 수가 다른 행: {bad[:10]}")
    a.output_dir.mkdir(parents=True, exist_ok=True)
    base = a.output_dir / a.name
    with base.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(cols)
        w.writerows(rows)
    if write_xlsx:
        sheets = {"Data": [cols, *rows]}
        write_xlsx(base.with_suffix(".xlsx"), sheets)
        verify_roundtrip(base.with_suffix(".xlsx"), sheets)
    md = ["| " + " | ".join(map(md_cell, cols)) + " |", "|" + "---|" * len(cols)]
    md += ["| " + " | ".join(map(md_cell, r)) + " |" for r in rows]
    if as_of:
        md += ["", f"기준 시각: {as_of}"]
    md += [f"출처: {s}" for s in sources]
    base.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"저장 완료: {len(rows)}행 × {len(cols)}열 → {base}.[csv{',xlsx' if write_xlsx else ''},md]")


if __name__ == "__main__":
    main()
