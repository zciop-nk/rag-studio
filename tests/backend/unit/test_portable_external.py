from types import SimpleNamespace

import httpx

from rag_studio.runtime import generate, portable_external


def test_external_paid_guard_and_citation_contract(monkeypatch):
    monkeypatch.setattr(portable_external, "_used", 0)
    monkeypatch.setenv("RS_EXPORT_ALLOW_PAID", "1")
    monkeypatch.setenv("RS_EXPORT_OWNER_TOKEN", "x" * 32)
    monkeypatch.setenv("RS_EXPORT_API_KEY", "fixture")
    monkeypatch.setenv("RS_EXPORT_MAX_CALLS", "1")
    p = SimpleNamespace(model="fixture-model", max_tokens=64, temperature=0, prompt_profile="grounded")
    config = portable_external.configuration("openai_compat", "https://api.openai.com", p.model, p.max_tokens)
    assert config is not None
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.host == "api.openai.com"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Paris [1]"}}]})

    transport = httpx.MockTransport(respond)
    evidence = [generate.EvidenceItem("c1", "Paris is in France.")]
    assert portable_external.answer("Where?", evidence, p, config, None, True, transport).status == "error"
    assert portable_external.answer("Where?", evidence, p, config, "x" * 32, False, transport).status == "error"
    assert not calls
    result = portable_external.answer("Where?", evidence, p, config, "x" * 32, True, transport)
    assert result.status == "answered" and result.citations == ["c1"]
    assert len(calls) == 1
    assert portable_external.answer("Where?", evidence, p, config, "x" * 32, True, transport).status == "error"
    assert len(calls) == 1


def test_external_config_rejects_untrusted_urls_and_limits():
    assert portable_external.configuration("openai_compat", "https://example.com", "m", 64) is None
    assert portable_external.configuration("anthropic", "https://api.anthropic.com", "m", 513) is None
