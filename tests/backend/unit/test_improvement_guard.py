from rag_studio.runtime.improvement_guard import compare


def value(score, status="scored"):
    return {"status": status, "value": score}


def test_all_metrics_must_be_preserved():
    old = {"a": {"ndcg": value(0.8), "f1": value(0.2)}, "b": {"ndcg": value(0.8), "f1": value(0.2)}}
    new = {"a": {"ndcg": value(0.7), "f1": value(0.9)}, "b": {"ndcg": value(0.9), "f1": value(0.9)}}
    result = compare(old, new, ["a", "b"], ["ndcg", "f1"])
    assert not result["passed"] and result["metrics"]["ndcg"]["worsened_ids"] == ["a"]
    new["a"]["ndcg"] = value(0.8)
    assert compare(old, new, ["a", "b"], ["ndcg", "f1"])["passed"]


def test_recovery_and_failure_are_distinct():
    old = {"a": {"f1": value(0, "failed")}}
    assert compare(old, {"a": {"f1": value(0.5)}}, ["a"], ["f1"])["passed"]
    assert not compare(old, old, ["a"], ["f1"])["passed"]
    assert not compare(old, {}, ["a"], ["f1"])["passed"]
    assert not compare(old, {"a": {"f1": value(float("nan"))}}, ["a"], ["f1"])["passed"]


def test_missing_or_changed_eligibility_blocks():
    old = {"a": {"f1": value(0.5), "judge": value(None, "unsupported")}}
    assert compare(old, old, ["a"], ["f1", "judge"])["passed"]
    assert not compare(old, {"a": {"f1": value(0.5)}}, ["a"], ["f1", "judge"])["passed"]
    assert not compare(old, {"a": {"f1": value(0.5), "judge": value(1)}}, ["a"], ["f1", "judge"])["passed"]
