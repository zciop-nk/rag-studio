from types import SimpleNamespace

import httpx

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
