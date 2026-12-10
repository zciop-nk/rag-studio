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
    assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)
    # Independently read source cell coordinates and class values, including non-data rows.
    from xml.etree import ElementTree as ET

    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = ET.fromstring(z.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in si.findall(".//m:t", ns)) for si in shared]
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        expected = {}
        expected_addresses = set()
        for cell in root.findall(".//m:c", ns):
            addr = cell.get("r", "")
            v = cell.find("m:v", ns)
            if v is None or v.text is None:
                inline = cell.find("m:is", ns)
                if inline is not None:
                    expected_addresses.add(addr)
                continue
            expected_addresses.add(addr)
            if not addr.startswith("Q") or addr == "Q1":
                continue
            value = strings[int(v.text)] if cell.get("t") == "s" else v.text
            if value.strip():
                expected[value] = expected.get(value, 0) + 1
    actual_addresses = {
        cell["address"]
        for block in result.blocks
        if block.meta["sheet"] == "Dry_Beans_Dataset"
        for cell in block.meta["cells"]
    }
    assert actual_addresses == expected_addresses
    classes = {}
    for block in result.blocks:
        if block.meta["sheet"] != "Dry_Beans_Dataset" or block.meta["row"] == 1:
            continue
        if not any(cell["address"] == f"Q{block.meta['row']}" for cell in block.meta["cells"]):
            continue
        value = block.text.rsplit(": ", 1)[-1].strip()
        if value in expected:
            classes[value] = classes.get(value, 0) + 1
    assert len(expected) == 7 and sum(expected.values()) == 13611
    assert classes == expected
    print(
        {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "blocks": len(result.blocks),
            "cells": len(actual_addresses),
            "records": sum(classes.values()),
            "classes": classes,
        }
    )
