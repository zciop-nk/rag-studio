"""Paired actual Korean OCR audit using the existing pinned public source manifest."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
from pathlib import Path

from PIL import Image, ImageOps
from studio_public_ocr_audit import REPO, REVISION, download

from rag_studio.adapters.parsers import ParseError, parse
from rag_studio.runtime.ocr_metrics import evaluate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-group", type=int, choices=(3, 6), default=6)
    args = parser.parse_args()
    rows = [json.loads(line) for line in download("manifest.jsonl", args.cache).read_text().splitlines() if line]
    groups = {
        "printed": [r for r in rows if r["slice"] == "gwanbo_table" and r["truth"].get("type") == "page_text"],
        "handwritten_unknown": [
            r
            for r in rows
            if r["truth"].get("type") == "page_text"
            and any(key in r["slice"].casefold() for key in ("handwritten", "handwriting", "손글씨"))
        ],
    }
    samples = {"tesseract": [], "paddle": [], "paddle_contrast": []}
    details = []
    cohorts = {cohort: {name: [] for name in samples} for cohort in ("previous", "new")}
    for group, eligible in groups.items():
        selected = sorted(eligible, key=lambda r: hashlib.sha256(("rs-paddle-v1:" + r["id"]).encode()).hexdigest())[
            : args.per_group
        ]
        if len(selected) < 3:
            raise ValueError("insufficient fixed samples")
        for i, row in enumerate(selected):
            cohort = "previous" if i < 3 else "new"
            image = download(row["image"], args.cache)
            truth = download(row["truth"]["text"], args.cache).read_text(encoding="utf-8")
            if not truth.strip() or len(truth) > 10000:
                raise ValueError("invalid reference length")
            output = io.BytesIO()
            with Image.open(image) as source:
                ImageOps.exif_transpose(source).convert("RGB").save(output, format="PNG")
            for name, opts in (
                ("tesseract", {"image_psm": 11 if group == "printed" else 6}),
                ("paddle", {"image_engine": "paddle"}),
                ("paddle_contrast", {"image_engine": "paddle-contrast"}),
            ):
                start = time.perf_counter()
                error = None
                model_hashes = None
                low_confidence = 0
                try:
                    result = parse("png", output.getvalue(), opts)
                    prediction = result.text
                    for block in result.blocks:
                        assert result.text[block.char_start : block.char_end] == block.text
                        x0, y0, x1, y1 = block.meta["bbox_px"]
                        width, height = block.meta["image_size"]
                        assert 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height
                        model_hashes = block.meta.get("model_sha256")
                        if name.startswith("paddle") and block.meta.get("confidence", 1.0) < 0.7:
                            low_confidence += 1
                except ParseError as exc:
                    prediction, error = "", exc.code
                sample = {"id": row["id"], "group": group, "reference": truth, "prediction": prediction}
                samples[name].append(sample)
                cohorts[cohort][name].append(sample)
                details.append(
                    {
                        "id": row["id"],
                        "group": group,
                        "engine": name,
                        "cohort": cohort,
                        "low_confidence_blocks": low_confidence,
                        "error": error,
                        "ms": (time.perf_counter() - start) * 1000,
                        "source_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "model_sha256": model_hashes,
                    }
                )
            if group == "printed" and cohort == "previous":
                pdf = io.BytesIO()
                with Image.open(image) as source:
                    source.convert("RGB").save(pdf, format="PDF", resolution=150)
                result = parse("pdf", pdf.getvalue(), {"ocr": True, "ocr_profile": "ko-paddle"})
                assert result.page_count == 1 and result.blocks
                assert all(
                    block.page == 1 and block.meta["coordinate_space"] == "rendered-pdf-page" for block in result.blocks
                )
    report = {
        "dataset": REPO,
        "revision": REVISION,
        "metrics": {k: evaluate(v) for k, v in samples.items()},
        "details": details,
        "cohort_metrics": {
            cohort: {name: evaluate(rows) for name, rows in arms.items() if rows} for cohort, arms in cohorts.items()
        },
        "requested_per_group": args.per_group,
        "actual_group_counts": {group: sum(r["group"] == group for r in samples["paddle"]) for group in groups},
        "automatic_promotion": False,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    if any(row["error"] for row in details):
        raise RuntimeError("OCR failure recorded")


if __name__ == "__main__":
    main()
