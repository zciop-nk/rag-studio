import hashlib
import io
import os
import zipfile
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from rag_studio.adapters.parsers import ParseError, detect_kind, parse


def fixture() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "2026 규정"
    sheet.append(["품목", "금액", "날짜", "수식"])
    sheet.append(["숙박", 120000, date(2026, 12, 10), "=B2*2"])
    other = book.create_sheet("2025 규정")
    other.append(["품목", "금액"])
    other.append(["숙박", 90000])
    hidden = book.create_sheet("숨김")
    hidden.sheet_state = "hidden"
    hidden.append(["NOT INDEXED"])
    output = io.BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def test_excel_sheet_cell_identity_and_formula_guard():
    raw = fixture()
    assert detect_kind("규정.xlsx", raw) == "xlsx"
    result = parse("xlsx", raw)
    assert "NOT INDEXED" not in result.text
    assert "B2 (금액): 120000" in result.text
    assert "2026-12-10" in result.text
    assert "수식 계산값 미검증" in result.text
    assert "=B2*2" not in result.text
    assert {"XLSX_HIDDEN_SHEET", "XLSX_FORMULA_UNVERIFIED", "XLSX_LAYOUT_REVIEW"} <= {
        warning["code"] for warning in result.warnings
    }
    rows = [b for b in result.blocks if b.meta["row"] == 2]
    assert [b.meta["sheet"] for b in rows] == ["2026 규정", "2025 규정"]
    assert rows[0].meta["cells"][1]["address"] == "B2"
    assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)


def test_excel_disguised():
    with pytest.raises(ParseError, match="Excel"):
        detect_kind("fake.xlsx", b"not an excel file")


@pytest.mark.skipif(not os.getenv("RS_PUBLIC_XLSX"), reason="public workbook audit is opt-in")
def test_public_workbook_source_integrity():
    raw = Path(os.environ["RS_PUBLIC_XLSX"]).read_bytes()
    result = parse("xlsx", raw)
    assert len(result.blocks) == 13612  # 13,611 records plus header
    assert sum(len(b.meta["cells"]) for b in result.blocks) == 13612 * 17
    assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)
    assert all(b.meta["row"] == i for i, b in enumerate(result.blocks, 1))
    classes = {}
    for block in result.blocks[1:]:
        value = block.text.rsplit(": ", 1)[-1]
        classes[value] = classes.get(value, 0) + 1
    # Independently inspect shared strings/cell references in the original OOXML, not parser output.
    from xml.etree import ElementTree as ET

    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = ET.fromstring(z.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in si.findall(".//m:t", ns)) for si in shared]
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        expected = {}
        for cell in root.findall(".//m:c", ns):
            addr = cell.get("r", "")
            if not addr.startswith("Q") or addr == "Q1":
                continue
            v = cell.find("m:v", ns)
            assert v is not None and v.text is not None
            value = strings[int(v.text)] if cell.get("t") == "s" else v.text
            expected[value] = expected.get(value, 0) + 1
    assert len(expected) == 7 and classes == expected
    print({"sha256": hashlib.sha256(raw).hexdigest(), "rows": len(result.blocks), "classes": classes})
