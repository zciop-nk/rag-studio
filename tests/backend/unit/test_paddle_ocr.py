import io

import pytest
from PIL import Image

from rag_studio.adapters import paddle_ocr
from rag_studio.adapters.parsers import ParseError, parse


def test_paddle_image_parser_keeps_exact_provenance(monkeypatch):
    def run(path):
        with Image.open(path) as image:
            assert image.size == (100, 60)
        return [{"text": "연차 15일", "score": 0.8, "polygon": [[1, 2], [40, 2], [40, 20], [1, 20]]}], {
            "det": "fixture",
            "rec": "fixture",
        }

    monkeypatch.setattr(paddle_ocr, "_run", run)
    raw = io.BytesIO()
    Image.new("RGB", (100, 60), "white").save(raw, "PNG")
    result = parse("png", raw.getvalue(), {"image_engine": "paddle"})
    block = result.blocks[0]
    assert result.text[block.char_start : block.char_end] == "연차 15일"
    assert block.meta["bbox_px"] == [1, 2, 40, 20]
    assert block.meta["coordinate_space"] == "exif-oriented-image"
    assert block.meta["verified"] is False


def test_paddle_rejects_out_of_bounds_and_invalid_scores():
    row = {"text": "테스트", "score": 0.8, "polygon": [[1, 2], [400, 2], [40, 20], [1, 20]]}
    with pytest.raises(ParseError, match="좌표"):
        paddle_ocr._blocks([row], 100, 60, 1, {}, "image")
    row["polygon"] = [[1, 2], [40, 2], [40, 20], [1, 20]]
    row["score"] = float("nan")
    with pytest.raises(ParseError, match="점수"):
        paddle_ocr._blocks([row], 100, 60, 1, {}, "image")


def test_missing_model_is_explicit(monkeypatch):
    monkeypatch.delenv("RS_PADDLE_PYTHON", raising=False)
    with pytest.raises(ParseError, match="모델 경로"):
        paddle_ocr._local_config()


def test_low_confidence_warning_retains_source():
    rows = [{"text": "금액 15원", "score": 0.45, "polygon": [[1, 2], [40, 2], [40, 20], [1, 20]]}]
    blocks = paddle_ocr._blocks(rows, 100, 60, 1, {}, "image")
    warnings = paddle_ocr._warnings(blocks)
    assert blocks[0].text == "금액 15원"
    assert warnings[-1]["code"] == "OCR_LOW_CONFIDENCE"
    assert warnings[-1]["pages"] == [1] and warnings[-1]["count"] == 1


def test_contrast_preserves_pixel_coordinate_space(monkeypatch):
    def run(path):
        with Image.open(path) as image:
            assert image.size == (100, 60)
            pixel = image.getpixel((0, 0))
            assert isinstance(pixel, tuple)
            assert pixel[0] == pixel[1]
        return [{"text": "손글씨", "score": 0.8, "polygon": [[1, 2], [40, 2], [40, 20], [1, 20]]}], {}

    monkeypatch.setattr(paddle_ocr, "_run", run)
    raw = io.BytesIO()
    Image.new("RGB", (100, 60), (200, 180, 150)).save(raw, "PNG")
    result = parse("png", raw.getvalue(), {"image_engine": "paddle-contrast"})
    assert result.blocks[0].meta["preprocessing"] == "grayscale_autocontrast_1pct"
    assert result.blocks[0].meta["bbox_px"] == [1, 2, 40, 20]
    assert result.blocks[0].meta["image_size"] == [100, 60]
