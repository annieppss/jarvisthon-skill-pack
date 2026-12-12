#!/usr/bin/env python3
"""의존성 없는 XLSX 읽기·쓰기 (표준 라이브러리만 사용).

문자열은 항상 inlineStr로 저장하므로 '=SUM(A1)' 같은 값도 수식으로 실행되지 않는다.
쓰기: write_xlsx(path, {"시트": [[행...], ...]})
읽기: read_xlsx(path) -> {"시트": [[값...], ...]}
"""

import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def col_letter(index):
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _safe_sheet_name(name, used):
    cleaned = re.sub(r"[\[\]:*?/\\]", "_", str(name))[:31] or "Sheet"
    base, n = cleaned, 2
    while cleaned.lower() in used:
        cleaned = f"{base[:28]}_{n}"
        n += 1
    used.add(cleaned.lower())
    return cleaned


def _cell(ref, value, style):
    s = f' s="{style}"' if style else ""
    if value is None or value == "":
        return f'<c r="{ref}"{s}/>' if style else ""
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"{s}><v>{int(value)}</v></c>'
    if isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        return f'<c r="{ref}"{s}><v>{value!r}</v></c>'
    text = escape(_BAD_XML.sub("", str(value)))
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{text}</t></is></c>'


STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="10"/><name val="Arial"/></font>
<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Arial"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF233B32"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>
</styleSheet>"""


def write_xlsx(path, sheets, freeze_header=True):
    used = set()
    names = [_safe_sheet_name(n, used) for n in sheets]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for i in range(1, len(names) + 1))
            + "</Types>")
        z.writestr("_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
            + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                      for i in range(1, len(names) + 1))
            + f'<Relationship Id="rId{len(names) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", STYLES)
        for i, rows in enumerate(sheets.values(), 1):
            width = max((len(r) for r in rows), default=1)
            widths = [8] * width
            body = []
            for r, row in enumerate(rows):
                cells = []
                for c, value in enumerate(row):
                    style = 1 if r == 0 else (2 if isinstance(value, int) and not isinstance(value, bool) else 0)
                    cells.append(_cell(f"{col_letter(c)}{r + 1}", value, style))
                    length = sum(2 if ord(ch) > 0x2E80 else 1 for ch in str(value)) if value is not None else 0
                    widths[c] = min(max(widths[c], length + 2), 60)
                body.append(f'<row r="{r + 1}">{"".join(cells)}</row>')
            pane = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                    if freeze_header and len(rows) > 1 else "")
            cols = "<cols>" + "".join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>' for c, w in enumerate(widths)) + "</cols>"
            z.writestr(f"xl/worksheets/sheet{i}.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'{pane}{cols}<sheetData>{"".join(body)}</sheetData></worksheet>')
    return names


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref).group()
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(path):
    out = {}
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for sheet in wb.find("m:sheets", NS):
            target = targets[sheet.get(rid)].lstrip("/")
            part = target if target.startswith("xl/") else "xl/" + target
            root = ET.fromstring(z.read(part))
            rows = []
            for row in root.iter(f"{{{NS['m']}}}row"):
                values = []
                for c in row.findall("m:c", NS):
                    idx = _col_index(c.get("r"))
                    while len(values) < idx:
                        values.append(None)
                    t = c.get("t")
                    if t == "inlineStr":
                        value = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                    else:
                        v = c.find("m:v", NS)
                        if v is None:
                            value = None
                        elif t == "s":
                            value = shared[int(v.text)]
                        elif t == "b":
                            value = v.text == "1"
                        elif t == "str":
                            value = v.text
                        else:
                            f = float(v.text)
                            value = int(f) if f.is_integer() and "." not in v.text and "E" not in v.text.upper() else f
                    values.append(value)
                rows.append(values)
            out[sheet.get("name")] = rows
    return out


def verify_roundtrip(path, sheets):
    """저장한 파일을 다시 열어 모든 셀을 대조한다. 실패하면 ValueError."""
    back = read_xlsx(path)
    for (name, rows), (back_name, back_rows) in zip(sheets.items(), back.items()):
        for r, row in enumerate(rows):
            got = back_rows[r] if r < len(back_rows) else []
            for c, value in enumerate(row):
                found = got[c] if c < len(got) else None
                if value in (None, ""):
                    if found not in (None, ""):
                        raise ValueError(f"{name} {r + 1}행 {c + 1}열 불일치")
                elif isinstance(value, float):
                    if found is None or abs(float(found) - value) > 1e-9:
                        raise ValueError(f"{name} {r + 1}행 {c + 1}열 불일치")
                elif found != value:
                    raise ValueError(f"{name} {r + 1}행 {c + 1}열 불일치: {value!r} != {found!r}")
    return True
