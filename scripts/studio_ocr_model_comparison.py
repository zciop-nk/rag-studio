"""Compare system and pinned high-accuracy Tesseract models on paired Korean samples."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import time
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps
from studio_image_ocr_audit import paired
from studio_public_ocr_audit import REPO, REVISION, download

from rag_studio.adapters.parsers import ParseError, parse
from rag_studio.runtime.ocr_metrics import evaluate

BEST_REVISION = "e12c65a915945e4c28e237a9b52bc4a8f39a0cec"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_one(data: bytes, psm: int, models: Path) -> tuple[str, int, str | None, float]:
    before = os.environ.get("TESSDATA_PREFIX")
    os.environ["TESSDATA_PREFIX"] = str(models.resolve())
    start = time.perf_counter()
    try:
        result = parse("png", data, {"image_psm": psm})
        assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)
        for block in result.blocks:
            x0, y0, x1, y1 = block.meta["bbox_px"]
            width, height = block.meta["image_size"]
            assert 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height
        return result.text, len(result.blocks), None, (time.perf_counter() - start) * 1000
    except ParseError as exc:
        return "", 0, exc.code, (time.perf_counter() - start) * 1000
    finally:
        if before is None:
            os.environ.pop("TESSDATA_PREFIX", None)
        else:
            os.environ["TESSDATA_PREFIX"] = before


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--system-models", type=Path, required=True)
    p.add_argument("--best-models", type=Path, required=True)
    args = p.parse_args()
    model_paths = {"original": args.system_models, "best": args.best_models}
    model_hashes = {
        key: {lang: digest(path / f"{lang}.traineddata") for lang in ("kor", "eng")}
        for key, path in model_paths.items()
    }
    rows = [json.loads(line) for line in download("manifest.jsonl", args.cache).read_text().splitlines() if line]
    available = [row for row in rows if row["truth"].get("type") == "page_text"]
    groups = {
        "printed": [r for r in available if r["slice"] == "gwanbo_table"],
        "handwritten_unknown": [
            r
            for r in available
            if any(key in r["slice"].casefold() for key in ("handwritten", "handwriting", "손글씨"))
        ],
    }
    details = []
    reports = {}
    for cohort, start in (("development", 0), ("new_to_image_audit", 3)):
        samples: dict[str, list[dict]] = {f"{key}:{psm}": [] for key in model_paths for psm in (6, 11)}
        exclusions = []
        for label, eligible in groups.items():
            ordered = sorted(eligible, key=lambda r: hashlib.sha256(("rs-image-v1:" + r["id"]).encode()).hexdigest())
            selected = ordered[start : start + 3]
            if len(selected) != 3:
                raise ValueError(f"insufficient fixed {label} samples for {cohort}")
            for row in selected:
                image = download(row["image"], args.cache)
                truth = download(row["truth"]["text"], args.cache).read_text(encoding="utf-8")
                if not truth.strip() or len(truth) > 10000:
                    exclusions.append({"id": row["id"], "reason": "reference_limit", "group": label})
                    continue
                out = io.BytesIO()
                with Image.open(image) as source:
                    ImageOps.exif_transpose(source).convert("RGB").save(out, format="PNG")
                data = out.getvalue()
                for key, bucket in samples.items():
                    model, mode = key.split(":")
                    text, boxes, error, ms = run_one(data, int(mode), model_paths[model])
                    bucket.append({"id": row["id"], "group": label, "reference": truth, "prediction": text})
                    details.append(
                        {
                            "cohort": cohort,
                            "id": row["id"],
                            "group": label,
                            "model": model,
                            "psm": int(mode),
                            "error": error,
                            "ms": ms,
                            "bbox_blocks": boxes,
                            "source_sha256": digest(image),
                        }
                    )
        metrics = {key: evaluate(items) for key, items in samples.items()}
        if not all("printed" in m and "handwritten_unknown" in m for m in metrics.values()):
            raise ValueError("missing a fixed evaluation group")
        reports[cohort] = {"metrics": metrics, "paired": paired(metrics), "excluded": exclusions}
    report = {
        "dataset": REPO,
        "revision": REVISION,
        "best_model_revision": BEST_REVISION,
        "model_sha256": model_hashes,
        "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
        "available_slices": dict(Counter(r["slice"] for r in rows)),
        "reports": reports,
        "details": details,
        "automatic_promotion": False,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        cohort: {
            key: {group: {k: v for k, v in m.items() if k != "details"} for group, m in groups.items()}
            for key, groups in row["metrics"].items()
        }
        for cohort, row in reports.items()
    }
    print(json.dumps({"model_sha256": model_hashes, "summary": summary}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
