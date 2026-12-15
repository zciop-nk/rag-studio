import io

import pytest
from openpyxl import Workbook

from rag_studio.runtime.excel_formula import FormulaRequest, execute


def workbook(formula: str) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet["A1"] = 10
    sheet["A2"] = 20
    sheet["B1"] = "=SUM(A1:A2)"
    sheet["B2"] = formula
    out = io.BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


def test_formula_dependencies():
    result = execute(workbook("=B1/2+MIN(A1,A2)"), FormulaRequest(sheet="Data", cell="B2"))
    assert result["value"] == "25"
    assert {d["cell"] for d in result["dependencies"]} == {"A1", "A2", "B1", "B2"}


@pytest.mark.parametrize("formula", ["=B2", "=WEBSERVICE(A1)", "=Other!A1", "=A1/0", "=A3", "=A1^2"])
def test_formula_fails_closed(formula):
    with pytest.raises(ValueError):
        execute(workbook(formula), FormulaRequest(sheet="Data", cell="B2"))


def test_formula_looking_text_is_not_evaluated():
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet["A1"] = "=10+20"
    sheet["A1"].data_type = "s"
    sheet["A2"] = "=A1+1"
    out = io.BytesIO()
    book.save(out)
    book.close()
    with pytest.raises(ValueError):
        execute(out.getvalue(), FormulaRequest(sheet="Data", cell="A2"))
