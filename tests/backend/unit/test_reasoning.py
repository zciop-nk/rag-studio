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
    _, _, notes = engine.run_online(pipeline, art, "그럼 며칠?", history=["2023년 연차휴가", "그럼 2024년은?"])
    assert next(n["period"] for n in notes if n["kind"] == "temporal") == ["2024-01-01", "2024-12-31"]


def _effect_spec(kind="retrieve.bm25", middle=None):
    raw = spec(kind, middle).model_dump(mode="json")
    next(n for n in raw["nodes"] if n["id"] == "r")["params"]["k"] = 2
    return PipelineSpec.model_validate(raw)


@pytest.mark.parametrize(
    ("question", "gold", "expected"),
    [
        ("annual leave policy ; travel", {"a_leave", "z_travel"}, (0.5, 1.0)),
        ("annual leave policy", {"a_leave"}, (1.0, 1.0)),
        ("travel", {"z_travel"}, (1.0, 1.0)),
    ],
)
def test_decomposition_ablation_recall_at_two(question, gold, expected):
    plain, variant = _effect_spec(), _effect_spec(middle="query.decompose")
    corpus = [
        engine.ChunkRecord("a_leave", "annual leave policy"),
        engine.ChunkRecord("b_leave", "annual leave policy"),
        engine.ChunkRecord("z_travel", "travel reimbursement instructions receipts"),
    ]
    art = engine.build_offline(plain, corpus)
    scores = []
    for pipeline in (plain, variant):
        hits, _, _ = engine.run_online(pipeline, art, question)
        scores.append(len(gold & {c.chunk_id for c in hits}) / len(gold))
    assert tuple(scores) == expected


@pytest.mark.parametrize(
    ("question", "gold", "expected", "steps"),
    [
        ("출 장 비?", "travel", (0, 1), 2),
        ("휴 가?", "leave", (0, 1), 2),
        ("annual leave policy", "policy", (1, 1), 1),
        ("unknown?", "travel", (0, 0), 1),
    ],
)
def test_adaptive_ablation_hit_at_two(question, gold, expected, steps):
    plain, variant = _effect_spec(), _effect_spec("retrieve.adaptive")
    corpus = [
        engine.ChunkRecord("policy", "annual leave policy"),
        engine.ChunkRecord("policy_copy", "annual leave policy"),
        engine.ChunkRecord("travel", "출장비 정산"),
        engine.ChunkRecord("leave", "휴가 규정"),
    ]
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, question)
    after, _, notes = engine.run_online(variant, art, question)
    assert (int(gold in {c.chunk_id for c in before}), int(gold in {c.chunk_id for c in after})) == expected
    assert len(notes[0]["steps"]) == steps


@pytest.mark.parametrize(
    ("subject", "end", "period", "expected"),
    [
        ("연차", "2024-03-01", (date(2024, 3, 1), date(2024, 3, 1)), True),
        ("연차", "2024-02-29", (date(2024, 3, 1), date(2024, 3, 1)), False),
        ("출장", "2024-03-01", None, False),
        ("연차", None, (date(2024, 3, 1), date(2024, 3, 31)), True),
        ("연차", "2024-03-01", (date(2024, 4, 1), date(2024, 4, 30)), False),
    ],
)
def test_overlap_boundaries(subject, end, period, expected):
    validity = {
        "a": reasoning.Validity.model_validate(
            {"effective_from": "2024-01-01", "effective_to": end, "subject": "연차"}
        ),
        "b": reasoning.Validity.model_validate({"effective_from": "2024-03-01", "subject": subject}),
    }
    conflicts = reasoning.conflicts(["a", "a", "b"], validity, period)
    assert bool(conflicts) is expected
    if expected:
        assert len(conflicts) == 1
        assert conflicts[0]["revisions"] == ["a", "b"]
        assert conflicts[0]["overlap_from"] == "2024-03-01"


def test_overlap_reaches_runtime_trace_without_discarding_evidence():
    raw = spec().model_dump(mode="json")
    raw["nodes"].append(
        {
            "id": "time",
            "type": "filter.temporal",
            "params": {
                "validity": {
                    "a": {
                        "effective_from": "2024-01-01",
                        "subject": "연차",
                        "facts": {"연차 일수": {"value": 10, "unit": "일"}},
                    },
                    "b": {
                        "effective_from": "2024-03-01",
                        "subject": "연차",
                        "facts": {"연차 일수": {"value": 15, "unit": "일"}},
                    },
                }
            },
        }
    )
    raw["edges"] += [["q", "time"], ["r", "time"]]
    raw["lanes"]["online"].append("time")
    pipeline = PipelineSpec.model_validate(raw)
    corpus = [
        engine.ChunkRecord("one", "연차휴가 10일", {"revision_id": "a"}),
        engine.ChunkRecord("two", "연차휴가 15일", {"revision_id": "b"}),
    ]
    art = engine.build_offline(pipeline, corpus)
    hits, _, notes = engine.run_online(pipeline, art, "2024년 3월 연차휴가")
    assert {c.chunk_id for c in hits} == {"one", "two"}
    temporal_note = next(n for n in notes if n["kind"] == "temporal")
    conflicts = temporal_note["potential_conflicts"]
    assert conflicts == [
        {"subject": "연차", "revisions": ["a", "b"], "overlap_from": "2024-03-01", "overlap_to": "2024-03-31"}
    ]
    assert temporal_note["numeric_conflicts"] == [
        {**conflicts[0], "fact": "연차 일수", "unit": "일", "values": [10, 15]}
    ]


def test_answer_uses_connected_candidate_branch():
    raw = spec().model_dump(mode="json")
    raw["nodes"] += [
        {"id": "ans", "type": "answer.extractive", "params": {}},
        {"id": "zzz", "type": "retrieve.bm25", "params": {"k": 1}},
    ]
    raw["edges"] += [["q", "ans"], ["r", "ans"], ["q", "zzz"], ["idx", "zzz"]]
    raw["lanes"]["online"] += ["ans", "zzz"]
    pipeline = PipelineSpec.model_validate(raw)
    art = engine.build_offline(
        pipeline, [engine.ChunkRecord("a", "연차휴가 10일"), engine.ChunkRecord("b", "연차휴가 15일")]
    )
    hits, stages, notes = engine.run_online(pipeline, art, "연차휴가")
    assert {c.chunk_id for c in hits} == {"a", "b"}
    assert stages[-1].candidates == hits
    assert {"kind": "answer_candidates", "source": "r"} in notes


@pytest.mark.parametrize(
    ("value", "unit", "key", "subject", "start", "expected"),
    [
        (15, "일", "연차 일수", "연차", "2024-02-01", True),
        (10, "일", "연차 일수", "연차", "2024-02-01", False),
        (80, "시간", "연차 일수", "연차", "2024-02-01", False),
        (15, "일", "병가 일수", "연차", "2024-02-01", False),
        (15, "일", "연차 일수", "출장", "2024-02-01", False),
        (15, "일", "연차 일수", "연차", "2025-01-01", False),
    ],
)
def test_numeric_conflict_requires_comparable_explicit_facts(value, unit, key, subject, start, expected):
    rules = {
        "a": reasoning.Validity.model_validate(
            {
                "effective_from": "2024-01-01",
                "effective_to": "2024-12-31",
                "subject": "연차",
                "facts": {"연차 일수": {"value": 10, "unit": "일"}},
            }
        ),
        "b": reasoning.Validity.model_validate(
            {"effective_from": start, "subject": subject, "facts": {key: {"value": value, "unit": unit}}}
        ),
    }
    overlaps = reasoning.conflicts(["a", "b"], rules, None)
    assert bool(reasoning.numeric_conflicts(overlaps, rules)) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("last year policy", ("2023-01-01", "2023-12-31")),
        ("this month policy", ("2024-03-01", "2024-03-31")),
        ("yesterday policy", ("2024-02-29", "2024-02-29")),
        ("next month policy", ("2024-04-01", "2024-04-30")),
        ("last year and this year", None),
        ("today and 올해", None),
    ],
)
def test_english_temporal(question, expected):
    period = reasoning.temporal(question, REFERENCE)
    assert (tuple(d.isoformat() for d in period) if period else None) == expected


def test_english_context_real_graph():
    corpus = [engine.ChunkRecord("leave", "annual leave entitlement"), engine.ChunkRecord("other", "travel expenses")]
    plain, context = spec(), spec(middle="query.context")
    art = engine.build_offline(plain, corpus)
    question = "And how much?"
    before, _, _ = engine.run_online(plain, art, question, history=["annual leave entitlement"])
    after, _, notes = engine.run_online(context, art, question, history=["annual leave entitlement"])
    assert "leave" not in {c.chunk_id for c in before}
    assert after[0].chunk_id == "leave"
    assert notes[0]["selected"] == ["annual leave entitlement"]
    assert reasoning.rewrite("New topic: travel", ["annual leave"], 2)[0] == "New topic: travel"
    assert reasoning.rewrite("How much is the travel allowance?", ["annual leave"], 2)[0] == (
        "How much is the travel allowance?"
    )
    assert reasoning.temporal("today", None) is None


def test_english_explicit_multihop_reference():
    corpus = [
        engine.ChunkRecord("start", "inverter fault. Reference: bearing policy."),
        engine.ChunkRecord("target", "bearing policy inspection 500 hours"),
    ]
    plain, hop = spec(), spec("retrieve.multihop")
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "inverter fault")
    after, _, notes = engine.run_online(hop, art, "inverter fault")
    assert "target" not in {c.chunk_id for c in before}
    assert "target" in {c.chunk_id for c in after}
    assert len(notes[0]["steps"]) == 2


def test_code_focused_retrieval_adds_bounded_query():
    raw = spec("retrieve.adaptive").model_dump(mode="json")
    next(n for n in raw["nodes"] if n["id"] == "r")["params"]["focus_codes"] = True
    pipeline = PipelineSpec.model_validate(raw)
    art = engine.build_offline(
        pipeline,
        [engine.ChunkRecord("a", "E-17 inverter overvoltage"), engine.ChunkRecord("b", "general inverter manual")],
    )
    _, _, notes = engine.run_online(pipeline, art, "what does E-17 mean in the inverter manual?")
    steps = notes[0]["steps"]
    assert len(steps) == 2
    assert steps[1]["queries"] == ["E-17"]


def test_corrective_retrieval_retries_only_for_coverage_gain():
    plain, corrected = spec(), spec("retrieve.corrective")
    corpus = [
        engine.ChunkRecord("a", "출장비 정산"),
        engine.ChunkRecord("b", "연차휴가 15일"),
    ]
    art = engine.build_offline(plain, corpus)
    before, _, _ = engine.run_online(plain, art, "출 장 비?")
    after, _, notes = engine.run_online(corrected, art, "출 장 비?")
    assert not before
    assert after[0].chunk_id == "a"
    detail = next(n for n in notes if n["kind"] == "corrective")
    assert detail["attempted"] and detail["accepted"]
    assert detail["before_coverage"] == 0.0 and detail["after_coverage"] == 1.0
    healthy, _, _ = engine.run_online(plain, art, "출장비")
    unchanged, _, notes = engine.run_online(corrected, art, "출장비")
    assert healthy == unchanged
    assert not next(n for n in notes if n["kind"] == "corrective")["attempted"]
    none, _, notes = engine.run_online(corrected, art, "unknown")
    assert not none
    assert not next(n for n in notes if n["kind"] == "corrective")["attempted"]


def test_corrective_does_not_displace_full_candidate_prefix():
    from rag_studio.runtime import corrective
    from rag_studio.runtime.bm25 import BM25Index
    from rag_studio.runtime.tokenize import get_tokenizer

    idx = BM25Index.build(["a", "b"], ["alpha", "beta"], get_tokenizer("char_bigram"))
    baseline = [("a", 1.0)]
    calls = []

    def search(question: str) -> list[tuple[str, float]]:
        calls.append(question)
        return [("b", 1.0)]

    got, notes = corrective.retry(idx, "alpha beta", baseline, search, 1, 1, 1.0)
    assert got == baseline and not calls
    assert notes["reason"] == "full_prefix_protected"
    got, notes = corrective.retry(idx, "alpha beta", baseline, search, 2, 2, 1.0)
    assert [cid for cid, _ in got] == ["a", "b"]
    assert notes["accepted"] and len(calls) == 1


def test_bridge_terms_opt_in_and_no_cycles():
    corpus = [
        engine.ChunkRecord("start", "Orchid expedition origin. It was led by Ada Lovelace."),
        engine.ChunkRecord("target", "Ada Lovelace\nThe mathematician was born in London."),
        engine.ChunkRecord("other", "Orchid expedition general summary."),
    ]
    raw = spec("retrieve.multihop").model_dump(mode="json")
    old = PipelineSpec.model_validate(raw)
    art = engine.build_offline(old, corpus)
    _, _, baseline = engine.run_online(old, art, "Orchid expedition origin")
    assert len(baseline[0]["steps"]) == 1
    next(n for n in raw["nodes"] if n["id"] == "r")["params"]["bridge_terms"] = True
    candidate = PipelineSpec.model_validate(raw)
    hits, _, notes = engine.run_online(candidate, art, "Orchid expedition origin")
    assert "target" in {hit.chunk_id for hit in hits}
    assert len(notes[0]["steps"]) == 2
    assert notes[0]["steps"][1]["queries"] == ["Ada Lovelace"]
    assert reasoning.bridge_query("Ada Lovelace", ["Ada Lovelace"], set(), lambda _: 1) is None
    assert reasoning.bridge_query("Other", ["Ada Lovelace"], {"ada lovelace"}, lambda _: 1) is None


def test_bridge_preserves_all_but_last_rank_and_requires_title():
    corpus = [
        engine.ChunkRecord("a", "Orchid expedition origin. It was led by Ada Lovelace."),
        engine.ChunkRecord("b", "Orchid expedition origin notes."),
        engine.ChunkRecord("c", "Orchid expedition other summary."),
        engine.ChunkRecord("target", "Ada Lovelace\nMathematician."),
        engine.ChunkRecord("loose", "A biography of Ada Lovelace."),
    ]
    raw = spec("retrieve.multihop").model_dump(mode="json")
    baseline = PipelineSpec.model_validate(raw)
    art = engine.build_offline(baseline, corpus)
    before, _, _ = engine.run_online(baseline, art, "Orchid expedition origin")
    next(n for n in raw["nodes"] if n["id"] == "r")["params"]["bridge_terms"] = True
    after, _, notes = engine.run_online(PipelineSpec.model_validate(raw), art, "Orchid expedition origin")
    assert [h.chunk_id for h in before[:2]] == [h.chunk_id for h in after[:2]]
    assert after[-1].chunk_id == "target" and notes[0]["steps"][-1]["accepted"]


def test_bridge_skips_missing_duplicate_and_already_ranked_titles():
    corpus = [
        engine.ChunkRecord("a", "Orchid expedition origin. It was led by Ada Lovelace."),
        engine.ChunkRecord("b", "Orchid expedition origin notes."),
        engine.ChunkRecord("c", "Orchid expedition summary."),
        engine.ChunkRecord("loose", "Biography of Ada Lovelace."),
    ]
    raw = spec("retrieve.multihop").model_dump(mode="json")
    baseline = PipelineSpec.model_validate(raw)
    next(n for n in raw["nodes"] if n["id"] == "r")["params"]["bridge_terms"] = True
    candidate = PipelineSpec.model_validate(raw)
    for extra in (
        [],
        [
            engine.ChunkRecord("title1", "Ada Lovelace\nOne."),
            engine.ChunkRecord("title2", "Ada Lovelace\nTwo."),
        ],
        [engine.ChunkRecord("title", "Ada Lovelace\nOrchid expedition origin Orchid expedition origin.")],
    ):
        art = engine.build_offline(baseline, [*corpus, *extra])
        before, _, _ = engine.run_online(baseline, art, "Orchid expedition origin")
        after, _, notes = engine.run_online(candidate, art, "Orchid expedition origin")
        assert [h.chunk_id for h in before] == [h.chunk_id for h in after]
        assert len(notes[0]["steps"]) == 1
        assert notes[1]["kind"] == "bridge_decision" and not notes[1]["searched"]
