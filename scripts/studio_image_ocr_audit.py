"""Native OCR on pinned public Korean images, with actual parser and source positions."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
from collections import Counter
from pathlib import Path

from PIL import Image
from studio_public_ocr_audit import REPO, REVISION, download

from rag_studio.adapters.parsers import ParseError, parse
from rag_studio.runtime.ocr_metrics import evaluate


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
    samples: dict[int, list[dict]] = {3: [], 6: [], 11: []}
    details = []
    for label, eligible in groups.items():
        selected = sorted(eligible, key=lambda r: hashlib.sha256(("rs-image-v1:" + r["id"]).encode()).hexdigest())[:3]
        for row in selected:
            image = download(row["image"], args.cache)
            truth = download(row["truth"]["text"], args.cache).read_text(encoding="utf-8")
            if not truth.strip() or len(truth) > 10000:
                details.append({"id": row["id"], "excluded": "reference_limit", "group": label})
                continue
            out = io.BytesIO()
            with Image.open(image) as source:
                source.convert("RGB").save(out, format="PNG")
            data = out.getvalue()
            for psm in samples:
                start = time.perf_counter()
                error = None
                try:
                    result = parse("png", data, {"image_psm": psm})
                    prediction = result.text
                    assert all(result.text[b.char_start : b.char_end] == b.text for b in result.blocks)
                    for block in result.blocks:
                        x0, y0, x1, y1 = block.meta["bbox_px"]
                        w, h = block.meta["image_size"]
                        assert 0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h
                    boxes = len(result.blocks)
                except ParseError as exc:
                    prediction, error, boxes = "", exc.code, 0
                samples[psm].append({"id": row["id"], "group": label, "reference": truth, "prediction": prediction})
                details.append(
                    {
                        "id": row["id"],
                        "group": label,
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
    report = {
        "dataset": REPO,
        "revision": REVISION,
        "available_slices": dict(Counter(r["slice"] for r in rows)),
        "eligible_groups": {k: len(v) for k, v in groups.items()},
        "metrics": {str(psm): evaluate(items) for psm, items in samples.items()},
        "details": details,
        "scope": "actual local OCR, not vision reasoning; writer ages are not inferred",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
