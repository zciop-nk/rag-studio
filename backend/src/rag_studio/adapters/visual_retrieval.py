"""Bounded local image/text similarity; no hosted inference or implicit download."""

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

from .image_vision import prepare
from .parsers import ParseError

MAX_IMAGES = 20


def rank(scores: list[float], k: int) -> list[int]:
    if (
        not scores
        or not 1 <= k <= MAX_IMAGES
        or any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1.001 for x in scores)
    ):
        raise ParseError("VISUAL_OUTPUT_INVALID", "시각 검색 점수 형식이 올바르지 않아요")
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]


def pages(data: bytes, kind: str, limit: int) -> list[bytes]:
    if kind != "pdf":
        return [prepare(data)]
    try:
        pdfium = importlib.import_module("pypdfium2")
    except ImportError as exc:
        raise ParseError("VISUAL_DEPENDENCY", "PDF 시각 검색에는 pypdfium2가 필요해요") from exc
    doc = pdfium.PdfDocument(data)
    try:
        if len(doc) > limit:
            raise ParseError("VISUAL_LIMIT", "검색 대상은 최대 20페이지예요. 범위를 줄여 주세요")
        result = []
        for page in doc:
            bitmap = page.render(scale=min(2.0, 1200 / max(page.get_size())))
            try:
                out = io.BytesIO()
                bitmap.to_pil().convert("RGB").save(out, format="PNG")
                result.append(prepare(out.getvalue()))
            finally:
                bitmap.close()
                page.close()
        return result
    finally:
        doc.close()


def scores_for(images: list[bytes], questions: list[str]) -> tuple[list[list[float]], str]:
    if not 1 <= len(images) <= MAX_IMAGES or not 1 <= len(questions) <= MAX_IMAGES:
        raise ParseError("VISUAL_LIMIT", "시각 검색의 입력 수가 한도를 벗어났어요")
    python = os.environ.get("RS_CLIP_PYTHON")
    model = os.environ.get("RS_CLIP_MODEL_DIR")
    if not python or not Path(python).is_file() or not model:
        raise ParseError("VISUAL_MODEL_MISSING", "로컬 CLIP 실행 환경과 모델 경로를 설정하세요")
    model_dir = Path(model).resolve()
    weights = model_dir / "model.safetensors"
    if not weights.is_file() or not (model_dir / "config.json").is_file():
        raise ParseError("VISUAL_MODEL_MISSING", "로컬 safetensors 모델이 필요해요")
    digest = hashlib.sha256()
    with weights.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    with tempfile.TemporaryDirectory(prefix="rs-visual-") as name:
        root = Path(name)
        paths = []
        for i, image in enumerate(images):
            filename = f"{i}.png"
            (root / filename).write_bytes(prepare(image))
            paths.append(filename)
        (root / "request.json").write_text(
            json.dumps({"images": paths, "questions": questions}, ensure_ascii=False), encoding="utf-8"
        )
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        try:
            subprocess.run(
                [python, str(Path(__file__).with_name("clip_worker.py")), str(root), str(model_dir)],
                env=env,
                check=True,
                timeout=180,
                capture_output=True,
            )
            rows: Any = json.loads((root / "result.json").read_text(encoding="utf-8"))
            if not isinstance(rows, list) or len(rows) != len(questions):
                raise ValueError("invalid output")
            for row in rows:
                if not isinstance(row, list) or len(row) != len(images):
                    raise ValueError("invalid output")
                rank(row, 1)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise ParseError("VISUAL_FAILED", "로컬 CLIP 추론에 실패했어요. 설치 상태를 확인하세요") from exc
    return rows, digest.hexdigest()
