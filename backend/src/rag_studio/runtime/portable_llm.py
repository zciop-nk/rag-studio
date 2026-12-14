"""Explicit local-only portable LLM capability. No provider URL or credential is accepted."""

from __future__ import annotations

from time import monotonic
from typing import Any

import httpx

from . import generate, llm

BASE_URL = "http://127.0.0.1:11434"
LOCAL_MODELS = frozenset(("qwen2.5:1.5b", "qwen2.5:3b", "qwen2.5:7b"))


def model_allowed(model: str) -> bool:
    return model in LOCAL_MODELS


def check_model(
    model: str, transport: httpx.BaseTransport | None = None, *, deadline: float | None = None
) -> None:
    if not model_allowed(model):
        raise llm.LLMError("LOCAL_MODEL_UNSUPPORTED", "검증된 로컬 Qwen 모델을 선택하세요", retryable=False)
    try:
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False, transport=transport) as client:
            response = client.get(BASE_URL + "/api/tags", timeout=llm.remaining_timeout(deadline, 5.0))
            response.raise_for_status()
            rows = response.json()["models"]
            matched = next((row for row in rows if row.get("name") == model or row.get("model") == model), None)
            if (
                not matched
                or type(matched.get("size")) is not int
                or matched["size"] <= 0
                or matched.get("remote_model")
                or matched.get("remote_host")
            ):
                raise llm.LLMError("LOCAL_MODEL_NOT_READY", "로컬 모델 파일을 설치하세요")
            show = client.post(
                BASE_URL + "/api/show",
                json={"model": model, "name": model},
                timeout=llm.remaining_timeout(deadline, 5.0),
            )
            show.raise_for_status()
            info = show.json()
            if info.get("remote_model") or info.get("remote_host"):
                raise llm.LLMError("LOCAL_MODEL_NOT_READY", "원격 모델은 지원하지 않아요")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise llm.LLMError("LOCAL_MODEL_NOT_READY", "로컬 Ollama와 모델 설치를 확인하세요") from exc


def answer(
    question: str,
    evidence: list[generate.EvidenceItem],
    p: Any,
    transport: httpx.BaseTransport | None = None,
) -> generate.GenResult:
    if not evidence:
        return generate.GenResult(None, [], "abstained")
    try:
        deadline = monotonic() + 60
        check_model(p.model, transport, deadline=deadline)

        def call(messages: list[dict[str, str]], tokens: int, temperature: float) -> generate.GenResult:
            cfg = llm.ProviderConfig("ollama", BASE_URL, p.model, timeout=llm.remaining_timeout(deadline))
            reply = llm.chat(cfg, messages, tokens, temperature, transport, trust_env=False)
            llm.check_deadline(deadline)
            return generate.parse_llm_answer(reply.text, evidence)

        result = call(generate.build_messages(question, evidence, p.prompt_profile), p.max_tokens, p.temperature)
        if p.recover_missing_citation and result.error and result.error.get("code") == "CITATION_MISSING":
            try:
                retry = call(generate.recovery_messages(question, evidence), min(p.max_tokens, 192), 0.0)
                if retry.status == "answered" and retry.answer and retry.citations:
                    result = retry
            except llm.LLMError:
                pass
        return result
    except (llm.LLMError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        code = exc.code if isinstance(exc, llm.LLMError) else "LOCAL_MODEL_FAILED"
        return generate.GenResult(None, [], "error", error={"code": code, "message": "로컬 모델 실행 확인 필요"})
