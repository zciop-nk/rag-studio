import json
from types import SimpleNamespace

import httpx
import pytest

from rag_studio.runtime import generate, portable_llm


def test_local_model_answer_contract_and_no_remote_provider():
    seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        seen.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b", "size": 100}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"message": {"content": "15일 [1]"}})

    params = SimpleNamespace(
        model="qwen2.5:1.5b", prompt_profile="grounded", max_tokens=64, temperature=0, recover_missing_citation=False
    )
    evidence = [generate.EvidenceItem("a", "연차 휴가 15일")]
    result = portable_llm.answer("연차 휴가?", evidence, params, httpx.MockTransport(respond))
    assert result.status == "answered" and result.citations == ["a"]
    assert seen == ["/api/tags", "/api/show", "/api/chat"]
    params.model = "example:cloud"
    result = portable_llm.answer("연차 휴가?", evidence, params, httpx.MockTransport(respond))
    assert result.status == "error"
    assert len(seen) == 3


@pytest.mark.parametrize(
    ("first", "second", "expected_status", "expected_calls"),
    [
        ("15일", '{"answer":"15일","citations":[1]}', "answered", 2),
        ("15일", '{"answer":"15일","citations":[9]}', "error", 2),
        ("15일", "15일 [1]", "error", 2),
        ("15일", '{"answer":"","citations":[]}', "abstained", 2),
        ("15일 [9]", "15일 [1]", "error", 1),
        ("15일 [1]", "15일 [9]", "answered", 1),
    ],
)
def test_portable_citation_recovery_is_bounded(first, second, expected_status, expected_calls):
    calls = []

    def respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b", "size": 100}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        calls.append(request.url.path)
        payload = json.loads(request.content)
        if len(calls) == 2:
            assert payload["format"]["properties"]["citations"]["items"]["maximum"] == 1
            assert payload["options"]["temperature"] == 0
        else:
            assert "format" not in payload
        return httpx.Response(200, json={"message": {"content": first if len(calls) == 1 else second}})

    params = SimpleNamespace(
        model="qwen2.5:1.5b", prompt_profile="grounded", max_tokens=64, temperature=0, recover_missing_citation=True
    )
    result = portable_llm.answer(
        "연차 휴가?", [generate.EvidenceItem("a", "연차 휴가 15일")], params, httpx.MockTransport(respond)
    )
    assert result.status == expected_status
    assert len(calls) == expected_calls
    assert result.citations == (["a"] if expected_status == "answered" else [])


def test_portable_deadline_includes_model_readiness(monkeypatch):
    import rag_studio.runtime.llm as llm

    clock = [0.0]
    monkeypatch.setattr(portable_llm, "monotonic", lambda: clock[0])
    monkeypatch.setattr(llm, "monotonic", lambda: clock[0])
    seen = []

    def respond(request):
        seen.append(request.url.path)
        clock[0] = 61.0
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b", "size": 100}]})

    params = SimpleNamespace(model="qwen2.5:1.5b")
    result = portable_llm.answer(
        "연차 휴가?", [generate.EvidenceItem("a", "연차 휴가 15일")], params, httpx.MockTransport(respond)
    )
    assert result.status == "error"
    assert result.error and result.error["code"] == "LLM_TIMEOUT"
    assert seen == ["/api/tags"]
