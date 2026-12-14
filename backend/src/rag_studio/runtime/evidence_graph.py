"""Bounded source-backed document graph, not an inferred semantic knowledge graph."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath
from typing import Any, Protocol

from .reasoning import BRIDGE_PHRASE, REF

MAX_CORPUS = 20000
MAX_TEXT = 4000
MAX_VISITS = 24


class Record(Protocol):
    @property
    def text(self) -> str: ...

    @property
    def meta(self) -> dict[str, Any]: ...


def title_key(text: str) -> str:
    return " ".join(text.strip().rstrip(".").split()).casefold()


def build_titles(
    corpus: Mapping[str, Record],
    *,
    metadata_titles: bool = False,
    checkpoint: Callable[[], None] | None = None,
) -> dict[str, str | None]:
    """Snapshot-local unique aliases. Ambiguous aliases are never resolved by rank."""
    if len(corpus) > MAX_CORPUS:
        return {}
    titles: dict[str, str | None] = {}

    def add(label: str, cid: str) -> None:
        if not 2 <= len(label) <= 80:
            return
        key = title_key(label)
        if not key:
            return
        titles[key] = cid if key not in titles or titles[key] == cid else None

    for i, (cid, rec) in enumerate(corpus.items()):
        if checkpoint is not None and i % 256 == 0:
            checkpoint()
        add(rec.text.split("\n", 1)[0].strip(), cid)
        # The first chunk is the only document-name target; later chunks cannot
        # turn a single file name into ambiguous aliases. No cross-snapshot data.
        if metadata_titles and rec.meta.get("seq") == 0:
            name = rec.meta.get("document")
            if isinstance(name, str):
                filename = PurePosixPath(name.replace("\\", "/")).name
                add(filename, cid)
                add(PurePosixPath(filename).stem, cid)
    return titles


def expand(
    corpus: Mapping[str, Record],
    baseline: list[str],
    k: int,
    seed_k: int,
    max_depth: int,
    additions: int,
    checkpoint: Callable[[], None] | None = None,
    *,
    titles: Mapping[str, str | None] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Discover exact title edges, retain the baseline prefix and store edge provenance."""
    detail: dict[str, Any] = {"added": [], "paths": [], "scope": "snapshot", "status": "no_link"}
    if not baseline or k < 2 or len(corpus) > MAX_CORPUS:
        detail["status"] = "corpus_limit" if len(corpus) > MAX_CORPUS else "no_seed_or_slot"
        return baseline, detail
    if titles is None:
        titles = build_titles(corpus, checkpoint=checkpoint)
    original = set(baseline)
    visited = set(baseline[:seed_k])
    queue: deque[tuple[str, int, list[dict[str, Any]]]] = deque((cid, 0, []) for cid in baseline[:seed_k])
    added: list[str] = []
    paths: list[dict[str, Any]] = []
    cap = min(additions, k - 1)
    visits = 0
    while queue and len(added) < cap and visits < MAX_VISITS:
        if checkpoint is not None:
            checkpoint()
        src, depth, path = queue.popleft()
        visits += 1
        if depth >= max_depth:
            continue
        text = corpus[src].text[:MAX_TEXT]
        mentions = [(m.group(1), m.start(1), m.end(1), "explicit_reference") for m in REF.finditer(text)]
        mentions += [(m.group(), m.start(), m.end(), "literal_title_mention") for m in BRIDGE_PHRASE.finditer(text)]
        for label, start, end, kind in mentions[:80]:
            target = titles.get(title_key(label))
            if target is None or target in visited:
                continue
            visited.add(target)
            edge = {"source": src, "target": target, "relation": kind, "start": start, "end": end, "text": label}
            chain = [*path, edge]
            queue.append((target, depth + 1, chain))
            if target in original:
                continue
            added.append(target)
            paths.append({"target": target, "edges": chain})
            if len(added) >= cap:
                break
    if added:
        detail.update(added=added, paths=paths, status="expanded")
    detail["visited"] = visits
    return [*baseline[: k - len(added)], *added], detail
