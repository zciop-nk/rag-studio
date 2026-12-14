import io
import json

import httpx
from PIL import Image

from rag_studio.adapters import image_vision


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
