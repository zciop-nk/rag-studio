"""Historical public facts curated from the US DOL chart, not an independent blind benchmark."""

from datetime import date, timedelta
from typing import Any

import pytest

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine

# https://www.dol.gov/agencies/whd/minimum-wage/history/chart
# General federal rates for covered nonexempt workers, historical excerpt 1978–2009.
FACTS = [
    ("1978-01-01", "2.65"),
    ("1979-01-01", "2.90"),
    ("1980-01-01", "3.10"),
    ("1981-01-01", "3.35"),
    ("1990-04-01", "3.80"),
    ("1991-04-01", "4.25"),
    ("1996-10-01", "4.75"),
    ("1997-09-01", "5.15"),
    ("2007-07-24", "5.85"),
    ("2008-07-24", "6.55"),
    ("2009-07-24", "7.25"),
]


def fixture():
    records, validity = [], {}
    for i, (start, value) in enumerate(FACTS):
        key = f"rate-{i}"
        end = date.fromisoformat(FACTS[i + 1][0]) - timedelta(days=1) if i + 1 < len(FACTS) else date(2009, 12, 31)
        records.append(engine.ChunkRecord(key, f"Federal minimum wage: USD {value} per hour.", {"revision_id": key}))
        validity[key] = {"effective_from": start, "effective_to": end.isoformat(), "subject": "federal minimum wage"}
    return records, validity


def spec(kind: str, validity: dict) -> PipelineSpec:
    params: dict[str, Any] = {"k": 1}
    nodes: list[dict[str, Any]] = [
        {"id": "s", "type": "source.snapshot", "params": {}},
        {"id": "i", "type": "index.bm25", "params": {"tokenizer": "char_bigram"}},
        {"id": "q", "type": "query.input", "params": {}},
        {"id": "ctx", "type": "query.context", "params": {}},
        {"id": "r", "type": "retrieve.bm25" if kind == "post" else "retrieve.temporal", "params": params},
    ]
    edges = [["s", "i"], ["i", "r"], ["q", "ctx"], ["ctx", "r"]]
    online = ["q", "ctx", "r"]
    time_params = {"validity": validity, "reference_date": "2008-07-24"}
    if kind == "post":
        nodes.append({"id": "time", "type": "filter.temporal", "params": time_params})
        edges += [["ctx", "time"], ["r", "time"]]
        online.append("time")
    else:
        params.update(time_params)
    return PipelineSpec.model_validate(
        {"schema_version": 1, "nodes": nodes, "edges": edges, "lanes": {"offline": ["s", "i"], "online": online}}
    )


@pytest.mark.parametrize(("i", "start"), [(i, start) for i, (start, _) in enumerate(FACTS)])
def test_historical_effective_date(i, start):
    records, validity = fixture()
    old, new = spec("post", validity), spec("pre", validity)
    art = engine.build_offline(old, records)
    question = f"Federal minimum wage on {start}?"
    before, _, _ = engine.run_online(old, art, question)
    after, _, notes = engine.run_online(new, art, question)
    assert [c.chunk_id for c in after] == [f"rate-{i}"]
    assert not before or [c.chunk_id for c in before] == [f"rate-{i}"]
    assert next(n["eligible"] for n in notes if n["kind"] == "temporal") == 1


def test_public_history_boundary_and_followups():
    records, validity = fixture()
    pipeline = spec("pre", validity)
    art = engine.build_offline(pipeline, records)
    for query, history, expected in [
        ("그럼 얼마?", ["Federal minimum wage on 2007-07-24?"], "rate-8"),
        ("Federal minimum wage yesterday", [], "rate-8"),
        ("Federal minimum wage today", [], "rate-9"),
        ("Federal minimum wage on 2009-07-23", [], "rate-9"),
        ("Federal minimum wage on 2009-07-24", [], "rate-10"),
    ]:
        hits, _, _ = engine.run_online(pipeline, art, query, history=history)
        assert [c.chunk_id for c in hits] == [expected]
    for query in ("Federal minimum wage 2007-07-24 and 2008-07-24", "Federal minimum wage on 2010-01-01"):
        hits, _, _ = engine.run_online(pipeline, art, query)
        assert not hits


def test_no_time_preserves_original_search():
    records, validity = fixture()
    old, new = spec("post", validity), spec("pre", validity)
    art = engine.build_offline(old, records)
    before, _, _ = engine.run_online(old, art, "Federal minimum wage")
    after, _, _ = engine.run_online(new, art, "Federal minimum wage")
    assert before == after


def test_large_temporal_conflict_check_is_explicitly_skipped():
    records = [engine.ChunkRecord(f"r{i}", "Federal minimum wage", {"revision_id": f"r{i}"}) for i in range(257)]
    validity = {r.id: {"effective_from": "2000-01-01", "subject": "federal minimum wage"} for r in records}
    pipeline = spec("pre", validity)
    art = engine.build_offline(pipeline, records)
    hits, _, notes = engine.run_online(pipeline, art, "Federal minimum wage today")
    note = next(n for n in notes if n["kind"] == "temporal")
    assert len(hits) == 1 and note["eligible"] == 257
    assert note["conflict_check_skipped"] is True and note["conflict_eligible_revisions"] == 257
