#!/usr/bin/env python3
"""의존성 없는 XLSX 읽기·쓰기 (표준 라이브러리만 사용).

문자열은 항상 inlineStr로 저장하므로 '=SUM(A1)' 같은 값도 수식으로 실행되지 않는다.
쓰기: write_xlsx(path, {"시트": [[행...], ...]})
읽기: read_xlsx(path) -> {"시트": [[값...], ...]}
"""

import math
import re
import zipfile
from datetime import datetime, timedelta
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
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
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


def _formats(archive):
    if "xl/styles.xml" not in archive.namelist():
        return []
    styles = ET.fromstring(archive.read("xl/styles.xml"))
    custom = {int(node.get("numFmtId")): node.get("formatCode", "")
              for node in styles.findall("m:numFmts/m:numFmt", NS)}
    formats = []
    for xf in styles.findall("m:cellXfs/m:xf", NS):
        num = int(xf.get("numFmtId", "0"))
        code = custom.get(num, "").split(";")[0]
        currency = "KRW" if re.search(r"₩|원|KRW", code, re.I) else None
        if not currency and ("$" in re.sub(r"\[\$-[^]]*\]", "", code) or "USD" in code.upper()):
            currency = "USD"
        tokens = re.sub(r'"[^"]*"|\\.|\[[^]]*\]|_.|\*.', '', code.lower())
        has_date = num in {14, 15, 16, 17, 22, *range(27, 37), *range(50, 59)} or bool(re.search("[yd]", tokens))
        has_time = num in {18, 19, 20, 21, 22, 45, 46, 47} or bool(re.search("[hs]", tokens))
        formats.append((has_date, has_time, currency))
    return formats


def _excel_date(value, date1904, has_date, has_time):
    if not has_date and not 0 <= value < 1:
        raise ValueError("시간 또는 기간 서식 확인 필요")
    if has_date and not date1904 and 60 <= value < 61:
        raise ValueError("유효하지 않은 Excel 날짜(1900-02-29)")
    epoch = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    if not date1904 and 0 < value < 60:
        value += 1
    result = epoch + timedelta(milliseconds=round(value * 86400000))
    if has_date and has_time:
        return result.isoformat(sep=" ")
    return result.date().isoformat() if has_date else result.time().isoformat()


def _value(cell, shared, style, date1904):
    kind = cell.get("t")
    if kind == "inlineStr":
        return "".join(x.text or "" for x in cell.iter(f"{{{NS['m']}}}t"))
    raw = cell.findtext("m:v", namespaces=NS)
    if kind == "e":
        raise ValueError(f"Excel 오류 {raw or '미상'}")
    if raw is None or raw == "":
        if cell.find("m:f", NS) is not None:
            raise ValueError("수식 계산값 없음")
        return None
    if kind == "s":
        return shared[int(raw)]
    if kind == "b":
        return raw == "1"
    if kind in ("str", "d"):
        return raw
    if style[0] or style[1]:
        return _excel_date(float(raw), date1904, *style[:2])
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    number = float(raw)
    if not math.isfinite(number):
        raise ValueError("유한한 숫자 필요")
    return number


def read_xlsx(path, *, sheet=None, row_numbers=None, issues=None, currencies=None):
    """Pass issues to retain problematic cells as text and record their physical coordinates."""
    out = {}
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        properties = wb.find("m:workbookPr", NS)
        epoch1904 = properties is not None and properties.get("date1904") in ("1", "true")
        styles = _formats(z)
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for item in wb.find("m:sheets", NS):
            name = item.get("name")
            if sheet is not None and sheet != name:
                continue
            target = targets[item.get(rid)].lstrip("/")
            part = target if target.startswith("xl/") else "xl/" + target
            root = ET.fromstring(z.read(part))
            rows = []
            for row in root.iter(f"{{{NS['m']}}}row"):
                n = int(row.get("r", len(rows) + 1))
                if row_numbers is not None:
                    row_numbers.setdefault(name, []).append(n)
                values = []
                for c in row.findall("m:c", NS):
                    ref = c.get("r") or f"{col_letter(len(values))}{n}"
                    idx = _col_index(ref)
                    style_id = int(c.get("s", "0"))
                    style = styles[style_id] if style_id < len(styles) else (False, False, None)
                    if currencies is not None and style[2]:
                        currencies[(name, n, idx)] = style[2]
                    try:
                        value = _value(c, shared, style, epoch1904)
                    except (ValueError, OverflowError, IndexError) as exc:
                        if issues is None:
                            raise ValueError(f"{name}!{ref}: {exc}") from exc
                        issues.setdefault((name, n), []).append((idx, f"{name}!{ref}", str(exc)))
                        formula = c.findtext("m:f", namespaces=NS)
                        value = "=" + formula if formula else c.findtext("m:v", namespaces=NS) or "#오류"
                    values.extend([None] * (idx + 1 - len(values)))
                    values[idx] = value
                rows.append(values)
            out[name] = rows
    return out


def verify_roundtrip(path, sheets):
    """저장한 파일을 다시 열어 모든 셀을 대조한다. 실패하면 ValueError."""
    back = read_xlsx(path)
    used = set()
    if list(back) != [_safe_sheet_name(n, used) for n in sheets]:
        raise ValueError("시트 이름 또는 개수가 다릅니다.")
    for (name, rows), (back_name, back_rows) in zip(sheets.items(), back.items()):
        if len(rows) != len(back_rows):
            raise ValueError(f"{name} 행 수 불일치")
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
