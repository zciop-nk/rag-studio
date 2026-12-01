"""pypdf 스모크: fpdf2로 2쪽 PDF를 만들고 pypdf로 쪽별 텍스트를 추출한다."""

import json
import sys
import time
from pathlib import Path

from fpdf import FPDF
from pypdf import PdfReader

work = Path(sys.argv[1])
pdf_path = work / "sample.pdf"
pdf = FPDF()
for i in range(2):
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, f"Page {i + 1}. Vacation policy revision 2025. Employees get 15 days.")
pdf.output(str(pdf_path))

t0 = time.perf_counter()
reader = PdfReader(str(pdf_path))
pages = [p.extract_text() or "" for p in reader.pages]
ok = len(pages) == 2 and "Vacation policy" in pages[0] and "Page 2" in pages[1]
print(json.dumps({"ok": ok, "pages": len(pages), "extract_ms": round((time.perf_counter() - t0) * 1000, 1)}))
sys.exit(0 if ok else 1)
