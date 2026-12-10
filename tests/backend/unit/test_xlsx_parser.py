import io
from datetime import date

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
