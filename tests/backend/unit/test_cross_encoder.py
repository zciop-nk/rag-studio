"""Cross-encoder ranking must not silently lose candidates or rewrite a baseline."""

import pytest

from rag_studio.runtime.cross_encoder import rerank_prefix


def test_prefix_rerank_rank_blend_and_stable_tail():
    ids = ["a", "b", "c", "d", "e"]
    scores = [0.1, 1.2, 1.2]
    assert rerank_prefix(ids, scores, 0.0) == ids
    assert rerank_prefix(ids, scores, 1.0) == ["b", "c", "a", "d", "e"]
    assert rerank_prefix(ids, [], 1.0) == ids
    assert set(rerank_prefix(ids, scores, 0.25)) == set(ids)


@pytest.mark.parametrize(
    "ids,scores,weight",
    [
        (["a", "a"], [1.0], 1.0),
        (["a"], [1.0, 2.0], 1.0),
        (["a"], [float("nan")], 1.0),
        (["a"], [1.0], -0.1),
        (["a"], [1.0], float("nan")),
    ],
)
def test_invalid_cross_encoder_inputs(ids, scores, weight):
    with pytest.raises(ValueError):
        rerank_prefix(ids, scores, weight)


def test_model_manifest_revision_and_corruption(tmp_path):
    import hashlib
    import json

    from rag_studio.runtime.cross_encoder import CrossEncoder, installed_cross

    folder = tmp_path / CrossEncoder.MODEL
    entries = {}
    for name in CrossEncoder.FILES:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
        entries[name] = {"size": 7, "sha256": hashlib.sha256(b"fixture").hexdigest()}
    (folder / "manifest.json").write_text(
        json.dumps({"revision": CrossEncoder.REVISION, "files": entries}), encoding="utf-8"
    )
    assert installed_cross(tmp_path) is not None
    (folder / CrossEncoder.FILE).write_bytes(b"corrupt")
    assert installed_cross(tmp_path) is None


def test_cross_node_requires_model_and_preserves_candidates():
    from typing import cast

    from rag_studio.application.pipelines import guided_template
    from rag_studio.domain.schemas import PipelineSpec
    from rag_studio.runtime import engine
    from rag_studio.runtime.cross_encoder import CrossEncoder

    raw = guided_template("hash")
    baseline = PipelineSpec.model_validate(raw)
    raw["nodes"].append({"id": "cross", "type": "rerank.cross", "params": {"prefix": 2, "weight": 1}})
    raw["lanes"]["online"].append("cross")
    raw["edges"] += [["q", "cross"], ["fuse", "cross"]]
    spec = PipelineSpec.model_validate(raw)
    corpus = [engine.ChunkRecord(str(i), f"printer maintenance {i}") for i in range(3)]
    art = engine.build_offline(baseline, corpus)
    previous, _, _ = engine.run_online(baseline, art, "printer")
    assert len(previous) == 3
    with pytest.raises(ValueError, match="explicitly installed"):
        engine.run_online(spec, art, "printer")

    class Fake:
        REVISION = "fixture"

        def scores(self, question, passages):
            return [0.0, 1.0]

    result, _, notes = engine.run_online(spec, art, "printer", cross_encoder=lambda: cast(CrossEncoder, Fake()))
    ids = [c.chunk_id for c in previous]
    assert [c.chunk_id for c in result] == [ids[1], ids[0], ids[2]]
    assert notes[-1]["revision"] == "fixture"
