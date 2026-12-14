import io
import json

import httpx
import pytest
from PIL import Image

from rag_studio.adapters import image_vision
from rag_studio.adapters.parsers import ParseError


def test_visual_question_uses_actual_image_payload_and_fixed_loopback():
    image = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(image, "PNG")
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        requests.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": image_vision.MODEL, "size": 100}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        body = json.loads(request.content)
        assert body["messages"][1]["images"] and body["messages"][1]["content"] == "무슨 색인가요?"
        return httpx.Response(200, json={"message": {"content": "흰색"}})

    result = image_vision.ask(image.getvalue(), "무슨 색인가요?", httpx.MockTransport(respond))
    assert result["answer"] == "흰색"
    assert requests == ["/api/tags", "/api/show", "/api/chat"]


def test_image_decompression_bomb_maps_to_domain_error(monkeypatch):
    def reject(*args, **kwargs):
        raise Image.DecompressionBombError("test image is too large")

    monkeypatch.setattr(Image, "open", reject)
    with pytest.raises(ParseError, match="2천만"):
        image_vision.prepare(b"image")


def test_image_pixel_limit_prevents_model_call(monkeypatch):
    image = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(image, "PNG")
    monkeypatch.setattr(image_vision, "MAX_PIXELS", 100)

    def unexpected(request):
        pytest.fail("oversized image must not reach Ollama")

    with pytest.raises(ParseError, match="2천만"):
        image_vision.ask(image.getvalue(), "무슨 색인가요?", httpx.MockTransport(unexpected))


def test_remote_visual_model_is_rejected_before_image_transfer():
    image = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(image, "PNG")
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": image_vision.MODEL, "size": 100}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"remote_host": "https://example.invalid"})
        pytest.fail("remote visual model must not receive the image")

    with pytest.raises(ParseError, match="원격"):
        image_vision.ask(image.getvalue(), "무슨 색인가요?", httpx.MockTransport(respond))
    assert calls == ["/api/tags", "/api/show"]
