"""Native OCR on pinned public Korean images, with actual parser and source positions."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps
from studio_public_ocr_audit import REPO, REVISION, download

from rag_studio.adapters.parsers import ParseError, parse
from rag_studio.runtime.ocr_metrics import evaluate


def preprocess(source: Image.Image, profile: str) -> Image.Image:
    if profile == "original":
        return source.copy()
    gray = ImageOps.autocontrast(ImageOps.grayscale(source), cutoff=1)
    if profile == "contrast":
        return gray
    if profile == "binary":
        return gray.point(lambda x: 255 if x >= 160 else 0)
    if profile == "upscale":
        w, h = gray.size
        if w * h * 4 <= 20_000_000:
            return gray.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
        return gray
    raise ValueError("unknown preprocessing profile")


def paired(metrics: dict) -> dict:
    comparisons = {}
    for key, groups in metrics.items():
        profile, psm = key.split(":")
        if profile == "original":
            continue
        baseline = metrics[f"original:{psm}"]
        comparisons[key] = {}
        for group, score in groups.items():
            old = {row["id"]: row for row in baseline[group]["details"]}
            new = {row["id"]: row for row in score["details"]}
            assert old.keys() == new.keys()
            comparisons[key][group] = {
                "cer_delta": score["cer"] - baseline[group]["cer"],
                "numeric_error_delta": (
                    score["numeric_error_rate"] - baseline[group]["numeric_error_rate"]
                    if score["numeric_error_rate"] is not None and baseline[group]["numeric_error_rate"] is not None
                    else None
                ),
                "worsened_character_ids": [qid for qid in old if new[qid]["edits"] > old[qid]["edits"]],
                "worsened_numeric_ids": [qid for qid in old if new[qid]["numeric_edits"] > old[qid]["numeric_edits"]],
            }
    return comparisons


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows = [json.loads(line) for line in download("manifest.jsonl", args.cache).read_text().splitlines() if line]
    available = [r for r in rows if r["truth"].get("type") == "page_text"]
    groups = {
        "printed": [r for r in available if r["slice"] == "gwanbo_table"],
        "handwritten_unknown": [
            r
            for r in available
            if any(key in r["slice"].casefold() for key in ("handwritten", "handwriting", "손글씨"))
        ],
    }
    samples: dict[str, list[dict]] = {
        f"{profile}:{psm}": [] for profile in ("original", "contrast", "binary", "upscale") for psm in (3, 6, 11)
    }
    details = []
    for label, eligible in groups.items():
        selected = sorted(eligible, key=lambda r: hashlib.sha256(("rs-image-v1:" + r["id"]).encode()).hexdigest())[:3]
        for row in selected:
            image = download(row["image"], args.cache)
            truth = download(row["truth"]["text"], args.cache).read_text(encoding="utf-8")
            if not truth.strip() or len(truth) > 10000:
                details.append({"id": row["id"], "excluded": "reference_limit", "group": label})
                continue
            with Image.open(image) as source:
                original = ImageOps.exif_transpose(source).convert("RGB")
            for key, bucket in samples.items():
                profile, mode = key.split(":")
                psm = int(mode)
                start = time.perf_counter()
                error = None
                boxes = 0
                data = b""
                try:
                    candidate = preprocess(original, profile)
                    out = io.BytesIO()
                    candidate.save(out, format="PNG")
                    data = out.getvalue()
                    result = parse("png", data, {"image_psm": psm})
                    prediction = result.text
                    assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)
                    for block in result.blocks:
                        x0, y0, x1, y1 = block.meta["bbox_px"]
                        w, h = block.meta["image_size"]
                        assert 0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h
                        assert (w, h) == candidate.size
                    boxes = len(result.blocks)
                except ParseError as exc:
                    prediction, error = "", exc.code
                bucket.append({"id": row["id"], "group": label, "reference": truth, "prediction": prediction})
                details.append(
                    {
                        "id": row["id"],
                        "group": label,
                        "profile": profile,
                        "psm": psm,
                        "error": error,
                        "bbox_blocks": boxes,
                        "source_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "png_sha256": hashlib.sha256(data).hexdigest(),
                        "ms": (time.perf_counter() - start) * 1000,
                    }
                )
    if not all(samples.values()):
        raise ValueError("no eligible public samples")
    metrics = {key: evaluate(items) for key, items in samples.items()}
    report = {
        "dataset": REPO,
        "revision": REVISION,
        "available_slices": dict(Counter(r["slice"] for r in rows)),
        "eligible_groups": {k: len(v) for k, v in groups.items()},
        "metrics": metrics,
        "paired_comparisons": paired(metrics),
        "automatic_promotion": False,
        "details": details,
        "scope": "actual local OCR, not vision reasoning; writer ages are not inferred",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
