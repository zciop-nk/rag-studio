"""Docling PDF 어댑터(레이아웃 순서·표·OCR). 로컬 전용(local_only) — Vercel 함수에 넣지 않는다(절대 규칙 9).

설치: uv sync --extra ocr   (약 1 GB, PyTorch 포함 — docs/spikes/README.md)
설치되어 있지 않으면 OCR_NOT_INSTALLED 오류로 알리고, 가짜 결과를 만들지 않는다.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from ..domain.protocols import AdapterMeta
from .parsers import ParsedBlock, ParseError, ParseResult, _paragraphs, assemble, parse_pdf

META = AdapterMeta(name="pdf.docling", license="MIT", requires_models=("ds4sd/docling-models",), local_only=True)


def available() -> bool:
    try:
        import docling  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


def parse_pdf_docling(data: bytes, *, profile: str = "default") -> ParseResult:
    if profile not in ("default", "ko-tesseract"):
        raise ParseError("OCR_PROFILE_INVALID", "지원하지 않는 OCR 설정이에요")
    if not available():
        raise ParseError(
            "OCR_NOT_INSTALLED",
            "OCR 엔진(Docling)이 설치되지 않았어요 — 터미널에서 `uv sync --extra ocr`를 실행한 뒤 다시 읽기를 누르세요",
            retryable=True,
        )
    from docling.document_converter import DocumentConverter  # type: ignore[import-not-found]

    original = parse_pdf(data)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "in.pdf"
        path.write_bytes(data)
        try:
            if profile == "ko-tesseract":
                from docling.datamodel.base_models import InputFormat  # type: ignore[import-not-found]
                from docling.datamodel.pipeline_options import (  # type: ignore[import-not-found]
                    PdfPipelineOptions,
                    TesseractCliOcrOptions,
                )
                from docling.document_converter import PdfFormatOption  # type: ignore[import-not-found]

                options = PdfPipelineOptions(ocr_options=TesseractCliOcrOptions(lang=["kor", "eng"]))
                converter = DocumentConverter(
                    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
                )
            else:
                converter = DocumentConverter()
            doc = converter.convert(str(path)).document
        except Exception as exc:  # noqa: BLE001 — engine failures remain explicit
            raise ParseError("OCR_FAILED", "OCR 엔진에서 문서를 처리하지 못했어요", retryable=True) from exc
    blocks: list[ParsedBlock] = []
    counts: dict[int, int] = {}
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
            counts[page] = counts.get(page, 0) + len(text.strip())
        label = str(getattr(item, "label", "text"))
        kind = "heading" if "header" in label or "title" in label else "table" if "table" in label else "text"
        for p in _paragraphs(text) if kind != "table" else [text]:
            meta: dict[str, Any] = {"source": "docling", "ocr_profile": profile, "confidence": None, "verified": False}
            if prov:
                bbox = getattr(prov[0], "bbox", None)
                if bbox is not None and hasattr(bbox, "model_dump"):
                    meta["bbox"] = bbox.model_dump(mode="json")
            blocks.append(ParsedBlock(p, kind=kind, page=page, meta=meta))
    missing = [n for n in range(1, (original.page_count or 0) + 1) if not counts.get(n)]
    warnings = [
        {
            "code": "OCR_UNVERIFIED",
            "message": "OCR 결과는 원문과 대조 전까지 검증되지 않았어요. 신뢰도는 추정하지 않아요.",
        }
    ]
    return assemble(blocks, "pdf.docling", page_count=original.page_count, needs_ocr_pages=missing, warnings=warnings)
