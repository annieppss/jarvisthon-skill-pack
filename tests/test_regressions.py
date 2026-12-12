"""Focused, offline regressions. All input, output and installation targets are temporary."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
EXCEL = SKILLS / "excel-analysis/scripts"
TABLE = SKILLS / "web-data-lookup/scripts/table-out.py"
FIXTURES = ROOT / "tests/fixtures"
sys.path.insert(0, str(EXCEL))
sys.path.insert(0, str(ROOT / "scripts"))
import install
from xlsx_lite import read_xlsx, write_xlsx


class PackTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name).resolve()
        self.out = self.dir / "out"

    def cli(self, *cmd, ok=True):
        proc = subprocess.run([str(arg) for arg in cmd], cwd=self.dir, capture_output=True,
                              text=True, timeout=30, env={**os.environ, "HOME": str(self.dir),
                                                         "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def data(self, text, name="input.csv"):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def pivot(self, path, *args, ok=True):
        return self.cli(sys.executable, EXCEL / "pivot.py", path, self.out,
                        "--rows", "지역", "--values", "매출", *args, ok=ok)

    def book(self):
        return read_xlsx(self.out / "pivot.xlsx")

    def test_installer_scope_and_backup(self):
        dest = self.dir / ".agents/skills/ux-review"
        dest.mkdir(parents=True)
        custom = dest / "custom.txt"
        custom.write_text("local", encoding="utf-8")
        self.cli(ROOT / "install.sh", "usr", ok=False)
        self.assertEqual(custom.read_text(), "local")
        self.cli(ROOT / "install.sh", "user", "--codex-only")
        self.assertFalse((self.dir / ".claude").exists())
        backups = list((self.dir / ".jarvisthon-backups").glob("*/.agents/skills/ux-review/custom.txt"))
        self.assertEqual([f.read_text() for f in backups], ["local"])
        for skill in install.SKILLS:
            self.assertEqual((dest.parent / skill / "SKILL.md").read_bytes(), (SKILLS / skill / "SKILL.md").read_bytes())
        self.cli(ROOT / "install.sh", "project")
        self.assertTrue((self.dir / ".claude/skills/web-data-lookup/SKILL.md").exists())

    def test_installer_rollback_after_partial_update(self):
        for tool in (".agents", ".claude"):
            for name in install.SKILLS:
                original = self.dir / tool / "skills" / name
                original.mkdir(parents=True)
                (original / "note").write_text(tool + name)
        rename = Path.rename

        def interrupt(path, target):
            if (target == self.dir / ".claude/skills/ux-review"
                    and any(part.startswith(".jarvisthon-stage-") for part in path.parts)):
                raise OSError("simulated replacement failure")
            return rename(path, target)

        with patch.object(Path, "rename", interrupt), self.assertRaisesRegex(OSError, "simulated replacement"):
            install.install(self.dir, [".agents", ".claude"])
        for tool in (".agents", ".claude"):
            for name in install.SKILLS:
                self.assertEqual((self.dir / tool / "skills" / name / "note").read_text(), tool + name)

    def test_source_and_sidecar_collision(self):
        self.out.mkdir()
        original = self.out / "pivot.xlsx"
        write_xlsx(original, {"Data": [["지역", "매출"], ["서울", 100]], "Notes": [["원본"]]})
        before = original.read_bytes()
        self.pivot(original, ok=False)
        self.assertEqual(before, original.read_bytes())
        self.assertFalse((self.out / "pivot.md").exists())
        original = self.data("열\n001\n", "out/result.csv")
        before = original.read_bytes()
        self.cli(sys.executable, TABLE, original, self.out, ok=False)
        self.assertEqual(before, original.read_bytes())
        self.assertFalse((self.out / "result.xlsx").exists())
        other = self.data("열\n002\n")
        (self.out / "result.md").symlink_to(other)
        self.cli(sys.executable, TABLE, other, self.out, ok=False)
        self.assertEqual(before, original.read_bytes())
        self.assertEqual(other.read_text(), "열\n002\n")

    def test_malformed_table_and_mixed_units(self):
        for text, reason in [
            ("지역,매출\n서울,1,200\n부산,300\n", "2행"),
            ("지역,매출,매출\n서울,100,200\n", "중복"),
            ("지역,매출\n서울,1000원\n서울,$10\n", "통화"),
            ("지역,매출,통화\n서울,100,KRW\n서울,10,USD\n", "통화"),
            ("지역,매출\n서울,KRW 100\n서울,10 USD\n", "통화"),
        ]:
            with self.subTest(text=text):
                proc = self.pivot(self.data(text), ok=False)
                self.assertIn(reason, proc.stderr)
                self.assertFalse(self.out.exists())

    def test_invalid_amounts_have_no_passing_total(self):
        self.pivot(self.data("지역,매출\n서울,미입력\n부산,NaN\n서울,Infinity\n"))
        book = self.book()
        checks = dict(book["Checks"][1:])
        self.assertEqual((checks["유효"], checks["보류"]), (0, 3))
        self.assertIn("검산 불가", checks["총합 독립 대사"])
        self.assertEqual(book["Pivot"][-1][-1], "N/A")

    def test_physical_lines_and_filter(self):
        self.pivot(self.data("지역,매출\n서울,100\n부산,abc\n부산,200\n"), "--where", "지역=부산")
        book = self.book()
        checks = dict(book["Checks"][1:])
        self.assertEqual([checks[k] for k in ("원본 데이터 행", "필터 제외", "보류", "유효")], [3, 1, 1, 1])
        self.assertEqual(book["Source"][1], ["서울", "100"])
        self.assertEqual(book["Bad_Values"][1], [3, "abc"])
        self.assertEqual(book["Pivot"][-1][-1], 200)
        self.pivot(self.data('지역,매출,비고\n서울,10,"첫줄\n둘째줄"\n\n부산,abc,X\n'))
        self.assertEqual(self.book()["Bad_Values"][1], [5, "abc"])

    def test_decimal_precision_and_safe_list(self):
        path = self.data("지역,매출\n가상상품A,0.004\n가상상품B,0.004\n")
        self.assertNotIn("가상상품", self.pivot(path, "--list").stdout)
        self.assertIn("가상상품", self.pivot(path, "--preview").stdout)
        self.pivot(path)
        self.assertEqual([r[-1] for r in self.book()["Pivot"][1:]], [0.004, 0.004, 0.008])

    def test_dates_formulas_error_cells_and_sparse_rows(self):
        # Construct a sparse worksheet without relying on a formula engine.
        source = self.dir / "book.xlsx"
        write_xlsx(source, {"매출표": [["지역", "매출"]]})
        with zipfile.ZipFile(source) as z:
            files = {name: z.read(name) for name in z.namelist()}
        extra = """
        <row r="3"><c r="A3" s="2"><v>46368</v></c><c r="B3"><f>100+100</f><v>200</v></c></row>
        <row r="6"><c r="A6" s="2"><v>46368</v></c><c r="B6"><f>100+100</f><v/></c></row>
        <row r="9"><c r="A9" s="2"><v>46368</v></c><c r="B9" t="e"><v>#N/A</v></c></row>
        """
        ws = "xl/worksheets/sheet1.xml"
        files[ws] = files[ws].replace(b"</sheetData>", extra.encode() + b"</sheetData>")
        files["xl/styles.xml"] = files["xl/styles.xml"].replace(b'numFmtId="3"', b'numFmtId="14"')
        with zipfile.ZipFile(source, "w") as z:
            for name, raw in files.items():
                z.writestr(name, raw)
        self.pivot(source)
        book = self.book()
        self.assertEqual(book["Pivot"][1], ["2026-12-12", 200])
        self.assertEqual([r[1] for r in book["Cell_Issues"][1:]], ["매출표!B6", "매출표!B9"])
        self.assertEqual(dict(book["Checks"][1:])["보류"], 2)
        self.assertEqual(book["Source"][2][-1], "=100+100")

    def test_table_provenance_and_dotted_name(self):
        source = "https://example.com/test"
        timestamp = "2026-12-12 09:00 KST"
        data = {"columns": ["상품"], "rows": [["001"], ["=문자"]], "sources": [source], "as_of": timestamp}
        path = self.data(json.dumps(data), "table.json")
        args = (sys.executable, TABLE, path, self.out, "--name", "sales.v2")
        stdout = self.cli(*args).stdout
        self.assertIn("sales.v2.xlsx", stdout)
        self.assertFalse((self.out / "sales.csv").exists())
        book = read_xlsx(self.out / "sales.v2.xlsx")
        self.assertEqual(book["Data"][2], ["=문자"])
        self.assertEqual(book["Sources"][2], [2, source, timestamp])
        def rows(name):
            with (self.out / name).open(encoding="utf-8-sig", newline="") as stream:
                return list(csv.reader(stream))
        self.assertEqual(rows("sales.v2.csv")[1], ["001", source, timestamp])
        self.cli(*args, "--keep-columns")
        self.assertEqual(rows("sales.v2.csv"), [["상품"], ["001"], ["=문자"]])
        self.assertEqual(rows("sales.v2.sources.csv")[1], ["1", source, timestamp])
        self.cli(sys.executable, TABLE, path, self.out, "--name", "../other", ok=False)
        self.assertFalse((self.dir / "other.csv").exists())

    def test_all_not_applicable(self):
        case = json.loads((FIXTURES / "ux-t01.json").read_text())
        case["requirements"] = [dict(id="R", requirement="배송", location="주문",
                                     evidence="배송 대상 상품 없음", status="N/A")]
        path = self.data(json.dumps(case), "ux.json")
        result = self.dir / "ux_review.md"
        self.cli(sys.executable, SKILLS / "ux-review/scripts/render-review.py", path, result)
        self.assertIn("전체 판정 **N/A**", result.read_text())
        self.assertIn("적용 가능한 요구사항이 없습니다", result.read_text())

    def test_actual_product_copy(self):
        case = json.loads((FIXTURES / "pdp-t01.json").read_text())
        section = {"title": "배송", "fact_ids": ["F7"]}
        case["sections"] = [section]
        def render(ok):
            path = self.data(json.dumps(case), "pdp.json")
            self.cli(sys.executable, SKILLS / "product-detail-page/scripts/render-page.py", path, self.out, ok=ok)
        for text in ("무료배송", "무료 배송", "배송비 0원", "배송비 5,000원", "99% 항균", "판매 1위", "50% 할인"):
            with self.subTest(text=text):
                section["copy"] = text
                render(False)
                self.assertFalse(self.out.exists())
        section["copy"] = "배송비 3,000원"
        render(True)
        next(f for f in case["facts"] if f["id"] == "F7")["value"] = "무료"
        case["facts"] = [f for f in case["facts"] if f["id"] != "D1"]
        section["copy"] = "무료배송"
        render(True)
        self.assertIn("무료배송", (self.out / "detail_page.html").read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
