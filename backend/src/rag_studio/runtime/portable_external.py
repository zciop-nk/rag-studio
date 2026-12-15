"""Explicit owner-only paid inference in a portable export; no automatic verification calls."""

from __future__ import annotations

import hmac
import os
import re
from threading import Lock
from typing import Any

import httpx

from . import generate, llm

ENDPOINTS = {"openai_compat": "https://api.openai.com", "anthropic": "https://api.anthropic.com"}
KEY_ENV = "RS_EXPORT_API_KEY"
OWNER_ENV = "RS_EXPORT_OWNER_TOKEN"
MAX_INPUT_BYTES = 64_000
MAX_OUTPUT_TOKENS = 512
_lock = Lock()
_used = 0


def configuration(kind: str, base_url: str, model: str, max_tokens: int) -> dict[str, Any] | None:
    if (
        ENDPOINTS.get(kind) != base_url
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}", model)
        or type(max_tokens) is not int
        or not 1 <= max_tokens <= MAX_OUTPUT_TOKENS
    ):
        return None
    return {"kind": kind, "base_url": base_url, "model": model, "max_tokens": max_tokens}


def authorized(token: str | None, confirmed: bool) -> bool:
    owner = os.environ.get(OWNER_ENV, "")
    return bool(
        confirmed
        and os.environ.get("RS_EXPORT_ALLOW_PAID") == "1"
        and len(owner) >= 32
        and token
        and hmac.compare_digest(owner.encode(), token.encode())
    )


def _reserve() -> bool:
    global _used
    try:
        cap = int(os.environ.get("RS_EXPORT_MAX_CALLS", "0"))
    except ValueError:
        return False
    if not 1 <= cap <= 10_000 or not os.environ.get(KEY_ENV):
        return False
    with _lock:
        if _used >= cap:
            return False
        _used += 1
        return True


def answer(
    question: str,
    evidence: list[generate.EvidenceItem],
    p: Any,
    config: dict[str, Any],
    token: str | None,
    confirmed: bool,
    transport: httpx.BaseTransport | None = None,
) -> generate.GenResult:
    def blocked(code: str) -> generate.GenResult:
        return generate.GenResult(None, [], "error", error={"code": code, "message": "외부 실행 조건 확인 필요"})

    if not authorized(token, confirmed):
        return blocked("EXTERNAL_CONFIRM_REQUIRED")
    if configuration(config.get("kind", ""), config.get("base_url", ""), p.model, p.max_tokens) != config:
        return blocked("EXTERNAL_CONFIG_MISMATCH")
    if not evidence:
        return generate.GenResult(None, [], "abstained")
    messages = generate.build_messages(question, evidence, p.prompt_profile)
    if sum(len(m["content"].encode()) for m in messages) > MAX_INPUT_BYTES:
        return blocked("EXTERNAL_INPUT_LIMIT")
    if not _reserve():
        return blocked("EXTERNAL_CALL_LIMIT")
    try:
        cfg = llm.ProviderConfig(config["kind"], config["base_url"], p.model, KEY_ENV, timeout=60)
        reply = llm.chat(cfg, messages, p.max_tokens, p.temperature, transport, trust_env=False)
        result = generate.parse_llm_answer(reply.text, evidence)
        result.notes["usage"] = {"tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}
        return result
    except (llm.LLMError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return blocked(exc.code if isinstance(exc, llm.LLMError) else "EXTERNAL_MODEL_FAILED")
