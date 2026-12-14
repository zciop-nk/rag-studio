"""Isolated local PaddleOCR worker; no source-dependent network or model acquisition."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path


def main() -> None:
    image, detection, recognition, output = map(Path, sys.argv[1:])
    paddleocr = importlib.import_module("paddleocr")
    engine = paddleocr.PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_detection_model_dir=str(detection),
        text_recognition_model_name="korean_PP-OCRv5_mobile_rec",
        text_recognition_model_dir=str(recognition),
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        device="cpu",
        enable_mkldnn=False,
    )
    rows = []
    for result in engine.predict(str(image)):
        for text, score, polygon in zip(result["rec_texts"], result["rec_scores"], result["rec_polys"], strict=True):
            rows.append({"text": text, "score": float(score), "polygon": polygon.tolist()})
    output.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
