"""Kiwi 스모크: 한국어 문장 형태소 분석, '작년' 토큰 분리 확인."""

import json
import sys
import time

from kiwipiepy import Kiwi

t0 = time.perf_counter()
kiwi = Kiwi()
load_ms = (time.perf_counter() - t0) * 1000
t1 = time.perf_counter()
tokens = [t.form for t in kiwi.tokenize("작년 휴가 규정은 올해 개정본과 무엇이 다른가요?")]
ok = "작년" in tokens and "휴가" in tokens
print(json.dumps({"ok": ok, "tokens": tokens, "load_ms": round(load_ms, 1),
                  "tokenize_ms": round((time.perf_counter() - t1) * 1000, 1)}, ensure_ascii=False))
sys.exit(0 if ok else 1)
