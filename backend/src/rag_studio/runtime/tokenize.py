"""BM25 토크나이저(rag_runtime). 이름·버전이 색인 메타에 들어가 바뀌면 재색인이 필요하다(ADR 0007)."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any, Protocol

WORD = re.compile(r"[0-9A-Za-z가-힣]+")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


class Tokenizer(Protocol):
    name: str
    version: str

    def __call__(self, text: str) -> list[str]: ...


class WhitespaceTokenizer:
    """공백 토큰(테스트·수기 계산용)."""

    name, version = "whitespace", "1"

    def __call__(self, text: str) -> list[str]:
        return _norm(text).split()


class BigramTokenizer:
    """문자 bigram: 설치 없이 한국어 조사 변형에도 어느 정도 강하다. 한 글자 단어는 그대로 둔다."""

    name, version = "char_bigram", "1"

    def __call__(self, text: str) -> list[str]:
        out: list[str] = []
        for w in WORD.findall(_norm(text)):
            if len(w) == 1 or w.isascii():
                out.append(w)
            else:
                out.extend(w[i : i + 2] for i in range(len(w) - 1))
        return out


KEEP_TAGS = ("NN", "NR", "NP", "VV", "VA", "XR", "SL", "SN", "SH", "MAG")


@lru_cache(maxsize=1)
def _kiwi():  # type: ignore[no-untyped-def]
    from kiwipiepy import Kiwi

    return Kiwi()


class KiwiTokenizer:
    """Kiwi 형태소: 명사·동사·형용사 어간·외국어·숫자만 남긴다(조사·어미 제거)."""

    name = "kiwi"

    def __init__(self) -> None:
        import kiwipiepy

        self.version = f"{kiwipiepy.__version__}:{','.join(KEEP_TAGS)}"

    def __call__(self, text: str) -> list[str]:
        toks: list[Any] = list(_kiwi().tokenize(_norm(text)))
        return [t.form for t in toks if t.tag.startswith(KEEP_TAGS)]


def get_tokenizer(name: str) -> Tokenizer:
    match name:
        case "kiwi":
            return KiwiTokenizer()
        case "char_bigram":
            return BigramTokenizer()
        case "whitespace":
            return WhitespaceTokenizer()
    raise ValueError(f"알 수 없는 토크나이저: {name}")
