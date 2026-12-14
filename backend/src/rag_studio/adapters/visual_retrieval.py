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

from ..storage.files import LocalFileStore

from .image_vision import prepare
from .parsers import ParseError

MAX_IMAGES = 20
CACHE_PATH = "visual-cache/embeddings-v1.json"
CACHE_MAX_BYTES = 2_000_000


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


def valid_vectors(value: Any, count: int) -> bool:
    if not isinstance(value, list) or len(value) != count or not value:
        return False
    width = len(value[0]) if isinstance(value[0], list) else 0
    if not 1 <= width <= 2048:
        return False
    return all(
        isinstance(row, list)
        and len(row) == width
        and all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 1.001 for x in row)
        and abs(sum(x * x for x in row) - 1) <= 0.005
        for row in value
    )


def cache_key(model_dir: Path, images: list[bytes], digest: str) -> str:
    h = hashlib.sha256()
    h.update(b"visual-embedding-cache-v1")
    h.update(digest.encode())
    h.update(Path(__file__).with_name("clip_worker.py").read_bytes())
    h.update(Path(__file__).read_bytes())
    for file in sorted(model_dir.iterdir()):
        if file.is_file() and file.suffix in (".json", ".txt", ".model"):
            h.update(file.name.encode())
            h.update(hashlib.sha256(file.read_bytes()).digest())
    for image in images:
        h.update(hashlib.sha256(image).digest())
    return h.hexdigest()


def read_cache(store: LocalFileStore, pid: str, key: str, count: int) -> list[list[float]] | None:
    try:
        raw = store.get(pid, CACHE_PATH)
        if len(raw) > CACHE_MAX_BYTES:
            return None
        value = json.loads(raw)
        if (
            not isinstance(value, dict)
            or value.get("key") != key
            or not valid_vectors(value.get("vectors"), count)
        ):
            return None
        vectors = value["vectors"]
        encoded = json.dumps(vectors, separators=(",", ":"), allow_nan=False).encode()
        if value.get("vector_sha256") != hashlib.sha256(encoded).hexdigest():
            return None
        return vectors
    except (OSError, ValueError, TypeError):
        return None


def write_cache(store: LocalFileStore, pid: str, key: str, vectors: list[list[float]]) -> None:
    encoded = json.dumps(vectors, separators=(",", ":"), allow_nan=False).encode()
    raw = json.dumps(
        {"key": key, "vector_sha256": hashlib.sha256(encoded).hexdigest(), "vectors": vectors},
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    if len(raw) <= CACHE_MAX_BYTES:
        store.put(pid, CACHE_PATH, raw)


def scores_with_cache(
    images: list[bytes],
    questions: list[str],
    store: LocalFileStore | None = None,
    pid: str | None = None,
) -> tuple[list[list[float]], str, bool]:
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
    prepared = [prepare(image) for image in images]
    key = cache_key(model_dir, prepared, digest.hexdigest()) if store is not None and pid else None
    cached = read_cache(store, pid, key, len(images)) if store is not None and pid and key else None
    with tempfile.TemporaryDirectory(prefix="rs-visual-") as name:
        root = Path(name)
        paths = []
        if cached is None:
            for i, image in enumerate(prepared):
                filename = f"{i}.png"
                (root / filename).write_bytes(image)
                paths.append(filename)
        request = {"images": paths, "questions": questions, "image_vectors": cached}
        (root / "request.json").write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        try:
            subprocess.run(
                [python, str(Path(__file__).with_name("clip_worker.py")), str(root), str(model_dir)],
                env=env,
                check=True,
                timeout=180,
                capture_output=True,
            )
            output = root / "result.json"
            if output.stat().st_size > 8_000_000:
                raise ValueError("invalid output size")
            payload = json.loads(output.read_text(encoding="utf-8"))
            rows: Any = payload["scores"]
            vectors = payload["image_vectors"]
            if not isinstance(rows, list) or len(rows) != len(questions) or not valid_vectors(vectors, len(images)):
                raise ValueError("invalid output")
            for row in rows:
                if not isinstance(row, list) or len(row) != len(images):
                    raise ValueError("invalid output")
                rank(row, 1)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
            raise ParseError("VISUAL_FAILED", "로컬 CLIP 추론에 실패했어요. 설치 상태를 확인하세요") from exc
    if store is not None and pid and key and cached is None:
        write_cache(store, pid, key, vectors)
    return rows, digest.hexdigest(), cached is not None


def scores_for(images: list[bytes], questions: list[str]) -> tuple[list[list[float]], str]:
    rows, digest, _ = scores_with_cache(images, questions)
    return rows, digest
