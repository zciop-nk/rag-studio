"""Opt-in local PaddleOCR PP-OCRv5; model setup and inference are separate."""

from __future__ import annotations

import hashlib
import importlib
import io
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .parsers import ParsedBlock, ParseError, ParseResult, assemble, parse_pdf

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_PAGES = 10
MODEL = "PP-OCRv5_mobile_det+korean_PP-OCRv5_mobile_rec"


def _local_config() -> tuple[Path, Path, Path]:
    paths = [os.environ.get(key) for key in ("RS_PADDLE_PYTHON", "RS_PADDLE_DET_DIR", "RS_PADDLE_REC_DIR")]
    if not all(paths):
        raise ParseError("OCR_NOT_INSTALLED", "PaddleOCR 로컬 환경 및 모델 경로를 설정하세요", retryable=True)
    python = Path(str(paths[0])).expanduser().absolute()
    detection, recognition = (Path(str(value)).expanduser().resolve() for value in paths[1:])
    if not python.is_file() or not all(
        (path / "inference.yml").is_file() and (path / "inference.pdiparams").is_file()
        for path in (detection, recognition)
    ):
        raise ParseError("OCR_NOT_INSTALLED", "PaddleOCR 실행 파일과 모델 파일을 확인하세요", retryable=True)
    return python, detection, recognition


def _run(path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    python, detection, recognition = _local_config()
    worker = Path(__file__).with_name("paddle_worker.py")
    output = path.with_suffix(".json")
    env = {**os.environ, "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True"}
    try:
        subprocess.run(
            [str(python), str(worker), str(path), str(detection), str(recognition), str(output)],
            env=env,
            capture_output=True,
            timeout=180,
            check=True,
        )
        if not output.is_file() or output.stat().st_size > 8_000_000:
            raise ValueError("invalid OCR response size")
        result = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(result, list) or len(result) > 10000:
            raise ValueError("invalid OCR response")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ParseError("PADDLE_OCR_FAILED", "PaddleOCR 실행 또는 모델 파일을 확인하세요", retryable=True) from exc
    hashes = {
        name: hashlib.sha256((directory / "inference.pdiparams").read_bytes()).hexdigest()
        for name, directory in (("det", detection), ("rec", recognition))
    }
    return result, hashes


def _blocks(
    rows: list[dict[str, Any]], width: int, height: int, page: int, hashes: dict[str, str], space: str
) -> list[ParsedBlock]:
    blocks: list[ParsedBlock] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ParseError("OCR_OUTPUT_INVALID", "인식 결과 형식이 올바르지 않아요")
        text, score, polygon = row.get("text"), row.get("score"), row.get("polygon")
        if (
            not isinstance(text, str)
            or len(text) > 5000
            or not isinstance(score, (int, float))
            or isinstance(score, bool)
        ):
            raise ParseError("OCR_OUTPUT_INVALID", "인식 결과 형식이 올바르지 않아요")
        if not text.strip():
            continue
        if (
            not math.isfinite(score)
            or not 0 <= score <= 1
            or not isinstance(polygon, list)
            or len(polygon) != 4
            or any(
                not isinstance(point, list)
                or len(point) != 2
                or any(type(v) is not int for v in point)
                or not 0 <= point[0] <= width
                or not 0 <= point[1] <= height
                for point in polygon
            )
        ):
            raise ParseError("OCR_OUTPUT_INVALID", "인식 좌표 또는 점수를 검증하지 못했어요")
        xs, ys = [point[0] for point in polygon], [point[1] for point in polygon]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
            raise ParseError("OCR_OUTPUT_INVALID", "인식 좌표가 올바르지 않아요")
        blocks.append(
            ParsedBlock(
                text.strip(),
                kind="text",
                page=page,
                meta={
                    "source": "paddleocr",
                    "model": MODEL,
                    "model_sha256": hashes,
                    "bbox_px": bbox,
                    "polygon_px": polygon,
                    "image_size": [width, height],
                    "coordinate_origin": "top-left",
                    "coordinate_space": space,
                    "confidence": score,
                    "verified": False,
                },
            )
        )
    return blocks


def _image_blocks(
    data: bytes, kind: str, page: int = 1, space: str = "exif-oriented-image", *, contrast: bool = False
) -> list[ParsedBlock]:
    if len(data) > MAX_BYTES:
        raise ParseError("FILE_TOO_LARGE", "이미지는 15MB까지 지원해요")
    from PIL import Image, ImageOps

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "input.png"
        try:
            with Image.open(io.BytesIO(data)) as image:
                expected = "PNG" if kind == "png" else "JPEG"
                if image.format != expected or getattr(image, "n_frames", 1) != 1:
                    raise ParseError("FILE_DISGUISED", "단일 PNG/JPG를 선택하세요")
                if image.width * image.height > MAX_PIXELS:
                    raise ParseError("IMAGE_TOO_LARGE", "이미지는 2천만 픽셀까지 지원해요")
                oriented = ImageOps.exif_transpose(image).convert("RGB")
                width, height = oriented.size
                if contrast:
                    oriented = ImageOps.autocontrast(ImageOps.grayscale(oriented), cutoff=1).convert("RGB")
                oriented.save(path, format="PNG")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ParseError("IMAGE_CORRUPT", "이미지를 읽지 못했어요") from exc
        rows, hashes = _run(path)
    blocks = _blocks(rows, width, height, page, hashes, space)
    if contrast:
        for block in blocks:
            block.meta["preprocessing"] = "grayscale_autocontrast_1pct"
    return blocks


def _warnings(blocks: list[ParsedBlock]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = [
        {"code": "OCR_UNVERIFIED", "message": "PaddleOCR 결과와 인식 점수는 원문 검수가 필요해요"}
    ]
    low = [b for b in blocks if b.meta.get("source") == "paddleocr" and b.meta.get("confidence", 1.0) < 0.7]
    if low:
        pages = sorted({b.page for b in low if b.page is not None})
        warnings.append(
            {
                "code": "OCR_LOW_CONFIDENCE",
                "message": f"인식 점수 0.7 미만 {len(low)}개 영역이 있어요 — 원본에서 숫자와 글자를 확인하세요",
                "pages": pages,
                "count": len(low),
            }
        )
    return warnings


def parse_image_paddle(kind: str, data: bytes, *, contrast: bool = False) -> ParseResult:
    blocks = _image_blocks(data, kind, contrast=contrast)
    return assemble(
        blocks, "image.paddleocr", page_count=1, needs_ocr_pages=[] if blocks else [1], warnings=_warnings(blocks)
    )


def parse_pdf_paddle(data: bytes) -> ParseResult:
    original = parse_pdf(data)
    missing = set(original.needs_ocr_pages)
    if not missing:
        return original
    if len(missing) > MAX_PAGES:
        raise ParseError("OCR_PAGE_LIMIT", "한 번에 스캔 PDF 10쪽까지 지원해요")
    try:
        pdfium = importlib.import_module("pypdfium2")
    except ImportError as exc:
        raise ParseError("OCR_NOT_INSTALLED", "PDF 렌더링용 pypdfium2를 설치하세요", retryable=True) from exc
    blocks = [block for block in original.blocks if block.page not in missing]
    still_missing = []
    doc = pdfium.PdfDocument(data)
    try:
        for page in sorted(missing):
            source = doc[page - 1]
            try:
                width, height = source.get_size()
                if width <= 0 or height <= 0:
                    raise ParseError("PDF_CORRUPT", "PDF 쪽 크기가 올바르지 않아요")
                scale = min(2.0, math.sqrt((MAX_PIXELS - 100000) / (width * height)))
                bitmap = source.render(scale=scale)
                try:
                    output = io.BytesIO()
                    bitmap.to_pil().convert("RGB").save(output, format="PNG")
                    extracted = _image_blocks(output.getvalue(), "png", page, "rendered-pdf-page")
                finally:
                    bitmap.close()
            finally:
                source.close()
            if extracted:
                blocks.extend(extracted)
            else:
                still_missing.append(page)
                blocks.extend(block for block in original.blocks if block.page == page)
    finally:
        doc.close()
    blocks.sort(key=lambda block: block.page or 0)
    return assemble(
        blocks,
        "pdf.paddleocr",
        page_count=original.page_count,
        needs_ocr_pages=still_missing,
        warnings=_warnings(blocks),
    )
