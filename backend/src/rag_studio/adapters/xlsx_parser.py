"""Bounded workbook ingestion, with worksheet/cell provenance and no formula execution."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .parsers import ParsedBlock, ParseError, ParseResult, assemble

MAX_EXPANDED = 64 * 1024 * 1024
MAX_SHEETS = 64
MAX_ROWS = 20000
MAX_COLUMNS = 256
MAX_CELLS = 500000


def validate_archive(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 4096 or sum(x.file_size for x in members) > MAX_EXPANDED:
                raise ParseError("XLSX_LIMIT", "Excel 압축 해제 크기 또는 구성 파일 수 한도를 넘었어요")
            names = {x.filename for x in members}
            if not {"[Content_Types].xml", "xl/workbook.xml"}.issubset(names):
                raise ParseError("FILE_DISGUISED", "Excel 통합 문서 구조가 아니에요")
            if any(x.flag_bits & 1 for x in members) or len(names) != len(members):
                raise ParseError("XLSX_INVALID", "암호화되거나 중복된 구성 파일이 있어요")
            if any("vbaproject" in n.lower() for n in names):
                raise ParseError("XLSX_INVALID", "매크로가 포함된 파일은 지원하지 않아요")
            for member in members:
                if member.filename.endswith((".xml", ".rels")):
                    raw = archive.read(member)
                    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                        raise ParseError("XLSX_INVALID", "외부 XML 엔티티 선언은 지원하지 않아요")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise ParseError("FILE_CORRUPT", "Excel 파일이 손상됐어요") from exc


def _cell_value(value: Any) -> str:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    return str(value)


def parse_xlsx(data: bytes) -> ParseResult:
    validate_archive(data)
    blocks: list[ParsedBlock] = []
    warnings: list[dict[str, Any]] = []
    formula_count = 0
    cells_seen = 0
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.sheetnames) > MAX_SHEETS:
                raise ParseError("XLSX_LIMIT", "시트 수 한도를 넘었어요")
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    warnings.append({"code": "XLSX_HIDDEN_SHEET", "message": f"숨김 시트 제외: {sheet.title}"})
                    continue
                if (sheet.max_row or 0) > MAX_ROWS or (sheet.max_column or 0) > MAX_COLUMNS:
                    raise ParseError("XLSX_LIMIT", "시트 행 또는 열 한도를 넘었어요")
                # Reset the claimed dimension: never silently drop cells because of an incorrect dimension tag.
                sheet.reset_dimensions()
                headers: dict[int, str] = {}
                for row_no, row in enumerate(sheet.iter_rows(), 1):
                    cells_seen += len(row)
                    if row_no > MAX_ROWS or len(row) > MAX_COLUMNS or cells_seen > MAX_CELLS:
                        raise ParseError("XLSX_LIMIT", "Excel 셀 처리 한도를 넘었어요")
                    values = []
                    meta_cells = []
                    for col, cell in enumerate(row, 1):
                        if cell.value is None:
                            continue
                        addr = f"{get_column_letter(col)}{row_no}"
                        is_formula = cell.data_type == "f"
                        is_error = cell.data_type == "e"
                        value = (
                            "수식 계산값 미검증"
                            if is_formula
                            else "Excel 오류값"
                            if is_error
                            else _cell_value(cell.value)
                        )
                        if is_formula:
                            formula_count += 1
                        if row_no == 1 and not is_formula and not is_error:
                            headers[col] = value
                        label = headers.get(col, get_column_letter(col))
                        values.append(f"{addr} ({label}): {value}")
                        meta_cells.append(
                            {"address": addr, "type": cell.data_type, "number_format": cell.number_format}
                        )
                    if values:
                        blocks.append(
                            ParsedBlock(
                                f"시트 {sheet.title} / 행 {row_no} | " + " | ".join(values),
                                kind="table_row",
                                meta={"sheet": sheet.title, "row": row_no, "cells": meta_cells},
                            )
                        )
        finally:
            book.close()
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001 — reject unsupported workbook internals rather than fabricating cells
        raise ParseError("XLSX_INVALID", "Excel 통합 문서를 읽지 못했어요") from exc
    if formula_count:
        warnings.append(
            {"code": "XLSX_FORMULA_UNVERIFIED", "message": f"수식 {formula_count}개 계산값 제외 — 원본 검증 필요"}
        )
    warnings.append(
        {
            "code": "XLSX_LAYOUT_REVIEW",
            "message": "첫 행을 열 제목으로 가정했어요. 병합 셀·다중 제목·표 범위를 확인하세요.",
        }
    )
    if not blocks:
        raise ParseError("FILE_EMPTY", "읽을 수 있는 Excel 셀이 없어요")
    return assemble(blocks, "xlsx.openpyxl", warnings=warnings)
