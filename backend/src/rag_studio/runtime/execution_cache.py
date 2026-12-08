"""Bounded, process-local memoization of deterministic evaluation operations only."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections import OrderedDict
from collections.abc import Callable
from typing import Any


class ExecutionCache:
    """One local evaluation job; no persistence, provider replies or cross-project reuse."""

    def __init__(self, max_entries: int = 512, max_bytes: int = 8 * 1024 * 1024):
        if max_entries < 1 or max_bytes < 1:
            raise ValueError("positive cache limits required")
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.entries: OrderedDict[str, tuple[Any, int]] = OrderedDict()
        self.disk_keys: set[str] = set()
        self.bytes = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def compute[T](self, operation: str, identity: Any, fn: Callable[[], T]) -> T:
        encoded = json.dumps([operation, identity], ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
        key = hashlib.sha256(encoded).hexdigest()
        if key in self.entries:
            self.hits += 1
            value, _ = self.entries[key]
            self.entries.move_to_end(key)
            return copy.deepcopy(value)
        self.misses += 1
        value = fn()
        # Only JSON-compatible, deterministic outputs are admitted. Account payload + key.
        size = len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) + 64
        if size <= self.max_bytes:
            while self.entries and (len(self.entries) >= self.max_entries or self.bytes + size > self.max_bytes):
                old_key, (_, old_size) = self.entries.popitem(last=False)
                self.disk_keys.discard(old_key)
                self.bytes -= old_size
                self.evictions += 1
            self.entries[key] = (copy.deepcopy(value), size)
            self.bytes += size
            if operation in {"bm25", "dense", "sparse", "rerank.lexical"}:
                self.disk_keys.add(key)
        return value

    def dump_search(self, revision: str) -> bytes:
        """Only ranked IDs/scores, never question text, answers or evidence."""
        payload = [[key, value] for key, (value, _) in self.entries.items() if key in self.disk_keys]
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return json.dumps(
            {"revision": revision, "sha256": hashlib.sha256(raw.encode()).hexdigest(), "payload": raw},
            ensure_ascii=False,
        ).encode()

    def restore_search(self, raw: bytes, revision: str) -> int:
        """Read a trusted local cache defensively. Invalid/stale content is ignored atomically."""
        if len(raw) > self.max_bytes * 2 + 4096:
            return 0
        try:
            data = json.loads(raw)
            payload = data["payload"]
            if data["revision"] != revision or hashlib.sha256(payload.encode()).hexdigest() != data["sha256"]:
                return 0
            rows = json.loads(payload)
            if not isinstance(rows, list) or len(rows) > self.max_entries:
                return 0
            entries: OrderedDict[str, tuple[Any, int]] = OrderedDict()
            total = 0
            for key, values in rows:
                if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key) or key in entries:
                    return 0
                if not isinstance(values, list):
                    return 0
                ranking = []
                for item in values:
                    if (
                        not isinstance(item, list)
                        or len(item) != 2
                        or not isinstance(item[0], str)
                        or not isinstance(item[1], (int, float))
                        or isinstance(item[1], bool)
                        or not math.isfinite(item[1])
                    ):
                        return 0
                    ranking.append((item[0], float(item[1])))
                size = len(json.dumps(ranking, ensure_ascii=False, allow_nan=False).encode()) + 64
                total += size
                if total > self.max_bytes:
                    return 0
                entries[key] = (ranking, size)
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, OverflowError):
            return 0
        self.entries = entries
        self.disk_keys = set(entries)
        self.bytes = total
        return len(entries)

    def stats(self) -> dict[str, int]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "entries": len(self.entries),
            "payload_bytes": self.bytes,
        }
