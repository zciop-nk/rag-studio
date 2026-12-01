"""테스트용 원문 fixture를 코드로 만든다(저장소에 바이너리를 두지 않음). fpdf2는 dev 의존성(LGPL, 배포본 제외)."""

from __future__ import annotations

import io
import zipfile

from fpdf import FPDF

LEFT = "Left column. Vacation policy grants fifteen days of paid leave every year to each employee."
RIGHT = "Right column. Travel expenses are reimbursed within seven days after the trip with receipts."


def pdf_two_pages() -> bytes:
    pdf = FPDF()
    for i, body in enumerate(
        ["Vacation policy 2025. Employees get 15 days.", "Travel policy. Lodging limit is 120,000 won."]
    ):
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.multi_cell(0, 8, f"Page {i + 1}.\n\n{body}")
    return bytes(pdf.output())


def pdf_two_columns() -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.set_xy(10, 20)
    pdf.multi_cell(90, 7, LEFT)
    pdf.set_xy(110, 20)
    pdf.multi_cell(90, 7, RIGHT)
    return bytes(pdf.output())


def pdf_scanned() -> bytes:
    """텍스트 층 없이 그림(사각형)만 있는 쪽 2개 — 스캔 PDF 흉내."""
    pdf = FPDF()
    for _ in range(2):
        pdf.add_page()
        for y in range(20, 260, 12):
            pdf.rect(15, y, 170, 6, style="F")
    return bytes(pdf.output())


def pdf_encrypted() -> bytes:
    pdf = FPDF()
    pdf.set_encryption(owner_password="owner-test", user_password="user-test")  # check-secrets: allow
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "secret text")
    return bytes(pdf.output())


def pdf_corrupt() -> bytes:
    good = pdf_two_pages()
    return good[: len(good) // 3]


def docx_simple() -> bytes:
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {w}><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>출장비 정산 지침</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>숙박비는 1박 12만 원 한도에서 </w:t></w:r><w:r><w:t>실비로 정산한다.</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>구분</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>한도</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>숙박</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>120,000원</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        z.writestr("word/document.xml", doc)
    return buf.getvalue()
