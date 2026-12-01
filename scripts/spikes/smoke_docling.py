"""Docling 스모크: fpdf2로 만든 PDF를 변환하고 텍스트가 보존되는지 확인(첫 실행 시 모델 다운로드 포함)."""

import json
import sys
import time
from pathlib import Path

from docling.document_converter import DocumentConverter
from fpdf import FPDF

work = Path(sys.argv[1])
pdf_path = work / "docling_sample.pdf"
pdf = FPDF()
pdf.add_page()
pdf.set_font("Helvetica", size=12)
pdf.multi_cell(0, 8, "Section 1. Vacation policy. Employees get 15 days of paid leave per year.")
pdf.output(str(pdf_path))

t0 = time.perf_counter()
conv = DocumentConverter()
result = conv.convert(str(pdf_path))
md = result.document.export_to_markdown()
ok = "15 days" in md
print(json.dumps({"ok": ok, "convert_s": round(time.perf_counter() - t0, 1), "chars": len(md)}))
sys.exit(0 if ok else 1)
