#!/usr/bin/env python3
"""analysis-data.json -> analysis.xlsx (표준 라이브러리만 사용, 저장 후 재열기 대조)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xlsx_lite import verify_roundtrip, write_xlsx  # noqa: E402


def main():
    if len(sys.argv) != 3 or not sys.argv[2].lower().endswith(".xlsx"):
        sys.exit("사용법: build-workbook.py <analysis-data.json> <analysis.xlsx>")
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if src.resolve() == dst.resolve():
        sys.exit("입력과 출력 파일이 같습니다.")
    sheets = json.loads(src.read_text(encoding="utf-8"))
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_xlsx(dst, sheets)
    verify_roundtrip(dst, sheets)
    print("XLSX 저장·재열기·데이터 대조 PASS")


if __name__ == "__main__":
    main()
