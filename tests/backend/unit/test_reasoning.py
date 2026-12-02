"""STEP 10 시간 조건 및 독립 검색 실험. 합성 fixture 결과만 검증한다."""

from datetime import date

import pytest

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine, reasoning

REFERENCE = date(2024, 3, 1)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("작년 규정", ("2023-01-01", "2023-12-31")),
        ("지난해 규정", ("2023-01-01", "2023-12-31")),
        ("올해 규정", ("2024-01-01", "2024-12-31")),
        ("금년 규정", ("2024-01-01", "2024-12-31")),
        ("내년 규정", ("2025-01-01", "2025-12-31")),
        ("지난달 규정", ("2024-02-01", "2024-02-29")),
        ("이번 달 규정", ("2024-03-01", "2024-03-31")),
        ("다음 달 규정", ("2024-04-01", "2024-04-30")),
        ("어제 규정", ("2024-02-29", "2024-02-29")),
        ("오늘 규정", ("2024-03-01", "2024-03-01")),
        ("내일 규정", ("2024-03-02", "2024-03-02")),
        ("2020년 기준", ("2020-01-01", "2020-12-31")),
        ("2025년 2월", ("2025-02-01", "2025-02-28")),
        ("2024년 2월", ("2024-02-01", "2024-02-29")),
        ("2024년 2월 29일", ("2024-02-29", "2024-02-29")),
        ("2025년 2월 29일", None),
        ("2024년 13월", None),
        ("2024년 0월", None),
        ("2024년 4월 31일", None),
        ("2024-02-29", ("2024-02-29", "2024-02-29")),
        ("2025-02-29", None),
        ("2024-13-01", None),
        ("2024-00-01", None),
        ("2024-12-31", ("2024-12-31", "2024-12-31")),
        ("2024-01-01", ("2024-01-01", "2024-01-01")),
        ("작년과 올해 비교", None),
        ("2023년과 2024년", None),
        ("작년 2023년", None),
        ("규정 알려줘", None),
        ("지난 달", ("2024-02-01", "2024-02-29")),
        ("다음달", ("2024-04-01", "2024-04-30")),
        ("이번달", ("2024-03-01", "2024-03-31")),
    ],
)
def test_temporal(question, expected):
    period = reasoning.temporal(question, REFERENCE)
    assert (tuple(d.isoformat() for d in period) if period else None) == expected


def test_reference_is_explicit():
    assert reasoning.temporal("오늘", None) is None
    assert reasoning.temporal("2024년", None) is not None
    assert reasoning.temporal("지난달", date(2025, 1, 1)) == (date(2024, 12, 1), date(2024, 12, 31))
    assert reasoning.temporal("다음달", date(2024, 12, 1)) == (date(2025, 1, 1), date(2025, 1, 31))


def test_context_and_topic_reset():
    assert reasoning.rewrite("그럼 기간은?", ["연차 휴가"], 2)[0] == "연차 휴가 그럼 기간은?"
    assert reasoning.rewrite("출장비는?", ["연차 휴가"], 2)[0] == "출장비는?"
    assert reasoning.rewrite("그럼 비용은?", ["연차", "새 주제 출장"], 2)[0] == "새 주제 출장 그럼 비용은?"
    assert reasoning.decompose("연차? 출장비?", 3) == ["연차?", "출장비?"]
    assert reasoning.decompose("연차; 출장; 보험; 복지", 3) == ["연차; 출장; 보험; 복지"]


def test_validity_and_potential_conflict():
    rules = {
        "old": reasoning.Validity(effective_from=date(2023, 1, 1), effective_to=date(2024, 4, 1), subject="연차"),
        "new": reasoning.Validity(effective_from=date(2024, 1, 1), subject="연차"),
    }
    kept, dropped = reasoning.filter_time(["a", "b", "c"], {"a": "old", "b": "new"}, rules, (REFERENCE, REFERENCE))
    assert kept == ["a", "b"] and dropped[0]["chunk_id"] == "c"
    assert len(reasoning.conflicts(["old", "new"], rules, (REFERENCE, REFERENCE))) == 1
    assert not reasoning.conflicts(["old", "new"], rules, (date(2025, 1, 1), date(2025, 1, 1)))


def spec(kind="retrieve.bm25", middle=None):
    nodes = [
        {"id": "src", "type": "source.snapshot", "params": {}},
        {"id": "idx", "type": "index.bm25", "params": {"tokenizer": "char_bigram"}},
        {"id": "q", "type": "query.input", "params": {}},
        {"id": "r", "type": kind, "params": {"k": 3}},
    ]
    edges = [["src", "idx"], ["idx", "r"], ["q", "r"]]
    online = ["q", "r"]
    if middle:
        nodes.append({"id": "m", "type": middle, "params": {}})
        edges.remove(["q", "r"])
        edges += [["q", "m"], ["m", "r"]]
        online.append("m")
    return PipelineSpec.model_validate(
        {"nodes": nodes, "edges": edges, "lanes": {"offline": ["src", "idx"], "online": online}}
    )


def test_context_fixture_retrieval_gain():
    corpus = [engine.ChunkRecord("leave", "연차휴가 유급휴가 15일"), engine.ChunkRecord("other", "출장비 정산")]
    plain, context = spec(), spec(middle="query.context")
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "그럼 며칠?", history=["연차휴가"])
    after, _, notes = engine.run_online(context, art, "그럼 며칠?", history=["연차휴가"])
    assert "leave" not in {c.chunk_id for c in before}
    assert after[0].chunk_id == "leave"
    assert notes[0]["selected"] == ["연차휴가"]


def test_multihop_fixture_retrieval_gain():
    corpus = [
        engine.ChunkRecord("start", "출장승인 절차. 참조: 비품규정."),
        engine.ChunkRecord("target", "비품규정 구매한도 10만원"),
    ]
    plain, hop = spec(), spec("retrieve.multihop")
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "출장승인")
    after, _, notes = engine.run_online(hop, art, "출장승인")
    assert "target" not in {c.chunk_id for c in before}
    assert "target" in {c.chunk_id for c in after}
    assert len(notes[0]["steps"]) == 2


def test_decomposition_runs_separate_searches():
    corpus = [engine.ChunkRecord("a", "연차휴가"), engine.ChunkRecord("b", "출장비")]
    plain, split = spec(), spec(middle="query.decompose")
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "연차휴가? 출장비?")
    after, _, notes = engine.run_online(split, art, "연차휴가? 출장비?")
    assert {c.chunk_id for c in before} == {c.chunk_id for c in after} == {"a", "b"}
    assert notes[0]["queries"] == ["연차휴가?", "출장비?"]


def test_adaptive_is_bounded():
    plain, adaptive = spec(), spec("retrieve.adaptive")
    corpus = [engine.ChunkRecord("a", "연차 휴가 15일")]
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "연차 휴가는?")
    after, _, notes = engine.run_online(adaptive, art, "연차 휴가는?")
    assert before and after
    assert len(notes[0]["steps"]) <= 2


def test_temporal_fixture_filters_expired_version():
    plain = spec()
    raw = plain.model_dump(mode="json")
    raw["nodes"].append(
        {
            "id": "time",
            "type": "filter.temporal",
            "params": {
                "reference_date": "2024-03-01",
                "validity": {
                    "old": {"effective_from": "2020-01-01", "effective_to": "2023-12-31", "subject": "연차"},
                    "new": {"effective_from": "2024-01-01", "subject": "연차"},
                },
            },
        }
    )
    raw["edges"] += [["q", "time"], ["r", "time"]]
    raw["lanes"]["online"].append("time")
    temporal = PipelineSpec.model_validate(raw)
    corpus = [
        engine.ChunkRecord("old", "연차휴가 10일", {"revision_id": "old"}),
        engine.ChunkRecord("new", "연차휴가 15일", {"revision_id": "new"}),
    ]
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "올해 연차휴가")
    after, _, notes = engine.run_online(temporal, art, "올해 연차휴가")
    assert {c.chunk_id for c in before} == {"old", "new"}
    assert [c.chunk_id for c in after] == ["new"]
    assert notes[0]["dropped"][0]["chunk_id"] == "old"


def test_answer_context_follows_connected_query_only():
    raw = spec(middle="query.context").model_dump(mode="json")
    raw["nodes"].append({"id": "ans", "type": "answer.extractive", "params": {}})
    raw["lanes"]["online"].append("ans")
    raw["edges"] += [["q", "ans"], ["r", "ans"]]
    direct = PipelineSpec.model_validate(raw)
    art = engine.build_offline(direct, [engine.ChunkRecord("a", "연차휴가 15일")])
    _, _, notes = engine.run_online(direct, art, "그럼 며칠?", history=["연차휴가"])
    assert any(n["kind"] == "context" for n in notes)
    assert not any(n["kind"] == "answer_query" for n in notes)
    raw["edges"].remove(["q", "ans"])
    raw["edges"].append(["m", "ans"])
    linked = PipelineSpec.model_validate(raw)
    _, _, notes = engine.run_online(linked, art, "그럼 며칠?", history=["연차휴가"])
    assert next(n["question"] for n in notes if n["kind"] == "answer_query") == "연차휴가 그럼 며칠?"


def test_temporal_inherits_connected_history_and_blocks_ambiguity():
    raw = spec(middle="query.context").model_dump(mode="json")
    raw["nodes"].append(
        {
            "id": "time",
            "type": "filter.temporal",
            "params": {
                "reference_date": "2024-03-01",
                "validity": {"new": {"effective_from": "2024-01-01", "subject": "연차"}},
            },
        }
    )
    raw["edges"] += [["m", "time"], ["r", "time"]]
    raw["lanes"]["online"].append("time")
    temporal = PipelineSpec.model_validate(raw)
    art = engine.build_offline(temporal, [engine.ChunkRecord("a", "연차휴가 15일", {"revision_id": "new"})])
    hits, _, notes = engine.run_online(temporal, art, "그럼 며칠?", history=["올해 연차휴가"])
    assert [h.chunk_id for h in hits] == ["a"]
    assert next(n["period"] for n in notes if n["kind"] == "temporal") == ["2024-01-01", "2024-12-31"]
    hits, _, notes = engine.run_online(temporal, art, "그럼 작년과 올해 비교?", history=["연차휴가"])
    assert hits == []
    assert next(n["warning"] for n in notes if n["kind"] == "temporal") == "시간 조건 해석 불가 — 후보 제외"


def test_temporal_inherits_latest_selected_turn():
    raw = spec(middle="query.context").model_dump(mode="json")
    raw["nodes"].append({"id": "time", "type": "filter.temporal", "params": {}})
    raw["edges"] += [["m", "time"], ["r", "time"]]
    raw["lanes"]["online"].append("time")
    pipeline = PipelineSpec.model_validate(raw)
    art = engine.build_offline(pipeline, [engine.ChunkRecord("a", "연차휴가")])
    _, _, notes = engine.run_online(
        pipeline, art, "그럼 며칠?", history=["2023년 연차휴가", "그럼 2024년은?"]
    )
    assert next(n["period"] for n in notes if n["kind"] == "temporal") == ["2024-01-01", "2024-12-31"]
