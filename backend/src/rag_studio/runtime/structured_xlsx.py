"""Read-only, explicitly selected Excel sheet calculations with physical cell provenance."""

from __future__ import annotations

import io
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from ..adapters.xlsx_parser import MAX_ROWS, MAX_SHEETS, validate_archive
from . import structured_csv

MAX_BYTES = structured_csv.MAX_BYTES
MAX_COLUMNS = structured_csv.MAX_COLUMNS
MAX_CELLS = 500000


def _reject_merged_cells(data: bytes, worksheet_path: str) -> None:
    # openpyxl 3.1.5 read-only sheets do not expose merged_cells. Inspect the
    # selected worksheet XML in the already validated, bounded ZIP instead.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive, archive.open(worksheet_path) as stream:
            for _, element in ET.iterparse(stream, events=("end",)):
                if element.tag.rsplit("}", 1)[-1] == "mergeCell":
                    raise ValueError("병합 셀이 있는 시트는 직접 계산하지 않아요")
                element.clear()
    except (KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
        raise ValueError("시트 구조를 검증하지 못했어요") from exc


def read(
    data: bytes, sheet_name: str | None, header_row: int = 1
) -> tuple[list[str], list[str], list[tuple[int, list[str]]]]:
    if not 1 <= header_row <= 100:
        raise ValueError("머리글 행은 1~100 사이에서 선택하세요")
    if len(data) > MAX_BYTES:
        raise ValueError("Excel 직접 계산은 5MB까지 지원해요")
    validate_archive(data)
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.sheetnames) > MAX_SHEETS:
            raise ValueError("시트 수 한도를 넘었어요")
        visible = [s.title for s in book.worksheets if s.sheet_state == "visible"]
        if sheet_name is None:
            return visible, [], []
        if sheet_name not in visible:
            raise ValueError("표시된 워크시트를 선택하세요")
        sheet = book[sheet_name]
        worksheet_path = getattr(sheet, "_worksheet_path", None)
        if not isinstance(worksheet_path, str):
            raise ValueError("시트 구조를 검증하지 못했어요")
        _reject_merged_cells(data, worksheet_path)
        if (sheet.max_row or 0) > MAX_ROWS or (sheet.max_column or 0) > MAX_COLUMNS:
            raise ValueError("행 또는 열 한도를 넘었어요")
        sheet.reset_dimensions()
        columns: list[str] = []
        rows: list[tuple[int, list[str]]] = []
        seen = 0
        for row_no, row in enumerate(sheet.iter_rows(), 1):
            seen += len(row)
            if row_no > MAX_ROWS or len(row) > MAX_COLUMNS or seen > MAX_CELLS:
                raise ValueError("셀 처리 한도를 넘었어요")
            if any(cell.data_type in ("f", "e") for cell in row if cell.value is not None):
                raise ValueError("수식 또는 Excel 오류값이 있는 시트는 직접 계산하지 않아요")
            values = [str(cell.value).strip() if cell.value is not None else "" for cell in row]
            if row_no < header_row:
                continue
            if row_no == header_row:
                while values and not values[-1]:
                    values.pop()
                if not values or not all(values) or len(set(values)) != len(values):
                    raise ValueError("선택한 머리글 행의 비어 있거나 중복된 열 이름을 검토하세요")
                columns = values
                continue
            if not any(values):
                continue
            if not columns or any(values[len(columns) :]):
                raise ValueError("머리글 열 범위 밖의 데이터가 있어요")
            rows.append((row_no, (values + [""] * len(columns))[: len(columns)]))
        if not columns:
            raise ValueError("읽을 수 있는 머리글 행이 없어요")
        return visible, columns, rows
    finally:
        book.close()


def execute(data: bytes, sheet_name: str, query: structured_csv.Query, header_row: int = 1) -> dict[str, Any]:
    _, columns, rows = read(data, sheet_name, header_row)
    result = structured_csv.execute(columns, rows, query)
    letters = {name: get_column_letter(i + 1) for i, name in enumerate(columns)}
    value_cells = (
        [f"{letters[query.column]}{row}" for row in result["record_numbers"]]
        if query.operation != "count" and query.column
        else []
    )
    if query.group_by is not None:
        for group in result["groups"]:
            group["group_cells"] = [f"{letters[query.group_by]}{row}" for row in group["record_numbers"]]
            group["value_cells"] = (
                [f"{letters[query.column]}{row}" for row in group["record_numbers"]]
                if query.operation != "count" and query.column
                else []
            )
    return {
        **result,
        "sheet": sheet_name,
        "header_row": header_row,
        "value_cells": value_cells,
        "filter_columns": {f.column: letters[f.column] for f in query.filters},
        "numeric_scope": "decimal of openpyxl-decoded cell value; no formula evaluation",
    }
