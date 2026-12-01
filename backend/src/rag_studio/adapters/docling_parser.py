"""Docling PDF 어댑터(레이아웃 순서·표·OCR). 로컬 전용(local_only) — Vercel 함수에 넣지 않는다(절대 규칙 9).

설치: uv sync --extra ocr   (약 1 GB, PyTorch 포함 — docs/spikes/README.md)
설치되어 있지 않으면 OCR_NOT_INSTALLED 오류로 알리고, 가짜 결과를 만들지 않는다.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..domain.protocols import AdapterMeta
from .parsers import ParsedBlock, ParseError, ParseResult, _paragraphs, assemble

META = AdapterMeta(name="pdf.docling", license="MIT", requires_models=("ds4sd/docling-models",), local_only=True)


def available() -> bool:
    try:
        import docling  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


def parse_pdf_docling(data: bytes) -> ParseResult:
    if not available():
        raise ParseError(
            "OCR_NOT_INSTALLED",
            "OCR 엔진(Docling)이 설치되지 않았어요 — 터미널에서 `uv sync --extra ocr`를 실행한 뒤 다시 읽기를 누르세요",
            retryable=True,
        )
    from docling.document_converter import DocumentConverter  # type: ignore[import-not-found]

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "in.pdf"
        path.write_bytes(data)
        doc = DocumentConverter().convert(str(path)).document
    blocks: list[ParsedBlock] = []
    pages: set[int] = set()
    for item, _level in doc.iterate_items():
        text = getattr(item, "text", None)
        if not text:
            export = getattr(item, "export_to_markdown", None)
            text = export(doc) if callable(export) else None
        if not isinstance(text, str) or not text:
            continue
        prov = getattr(item, "prov", None) or []
        page = prov[0].page_no if prov else None
        if page:
            pages.add(page)
        label = str(getattr(item, "label", "text"))
        kind = "heading" if "header" in label or "title" in label else "table" if "table" in label else "text"
        for p in _paragraphs(text) if kind != "table" else [text]:
            blocks.append(ParsedBlock(p, kind=kind, page=page))
    return assemble(
        blocks, "pdf.docling", page_count=doc.num_pages() if hasattr(doc, "num_pages") else len(pages) or None
    )
