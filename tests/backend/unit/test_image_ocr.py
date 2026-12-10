import io

import pytest
from PIL import Image

from rag_studio.adapters import image_ocr, parsers


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (100, 60), "white").save(out, format="PNG")
    return out.getvalue()


def test_image_ocr_pixels_and_text_offsets(monkeypatch: pytest.MonkeyPatch):
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t2\t3\t10\t8\t90\t금액\n"
        "5\t1\t1\t1\t1\t2\t20\t4\t15\t8\t90\t120\n"
    )
    monkeypatch.setattr(image_ocr, "_recognize", lambda _path, _psm: tsv)
    raw = png()
    assert parsers.detect_kind("source.png", raw) == "png"
    result = parsers.parse("png", raw)
    assert result.text == "금액 120"
    assert result.blocks[0].meta["bbox_px"] == [2, 3, 35, 12]
    assert result.text[result.blocks[0].char_start : result.blocks[0].char_end] == result.blocks[0].text
    assert not result.blocks[0].meta["verified"]


def test_image_validation_and_missing_engine(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(parsers.ParseError, match="일치"):
        parsers.detect_kind("fake.jpg", png())
    with pytest.raises(parsers.ParseError):
        parsers.parse("png", png(), {"image_psm": "6"})
    monkeypatch.setattr(image_ocr.shutil, "which", lambda _: None)
    with pytest.raises(parsers.ParseError) as error:
        parsers.parse("png", png())
    assert error.value.code == "OCR_NOT_INSTALLED"


def test_exif_orientation_matches_displayed_pixels(monkeypatch: pytest.MonkeyPatch):
    out = io.BytesIO()
    image = Image.new("RGB", (100, 60), "white")
    exif = image.getexif()
    exif[274] = 6
    image.save(out, format="JPEG", exif=exif)
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t2\t80\t10\t8\t90\t금액\n"
    )

    def recognize(path, _psm):
        with Image.open(path) as source:
            assert source.size == (60, 100)
        return tsv

    monkeypatch.setattr(image_ocr, "_recognize", recognize)
    result = parsers.parse("jpg", out.getvalue())
    assert result.blocks[0].meta["image_size"] == [60, 100]
    assert result.blocks[0].meta["bbox_px"] == [2, 80, 12, 88]
