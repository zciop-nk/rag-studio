"""Bounded, process-local memoization of deterministic evaluation operations only."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")


class ExecutionCache:
    """One local evaluation job; no persistence, provider replies or cross-project reuse."""

    def __init__(self, max_entries: int = 512, max_bytes: int = 8 * 1024 * 1024):
        if max_entries < 1 or max_bytes < 1:
            raise ValueError("positive cache limits required")
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.entries: OrderedDict[str, tuple[Any, int]] = OrderedDict()
        self.bytes = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def compute(self, operation: str, identity: Any, fn: Callable[[], T]) -> T:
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
                _, (_, old_size) = self.entries.popitem(last=False)
                self.bytes -= old_size
                self.evictions += 1
            self.entries[key] = (copy.deepcopy(value), size)
            self.bytes += size
        return value

    def stats(self) -> dict[str, int]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "entries": len(self.entries),
            "payload_bytes": self.bytes,
        }
