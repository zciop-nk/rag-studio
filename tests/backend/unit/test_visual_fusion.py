from rag_studio.application.visual_search import fuse_pages


def test_visual_fusion_preserves_baseline_and_adds_text_rank():
    records = [{"revision_id": "r", "page": 1}, {"revision_id": "r", "page": 2}]
    visual = {("r", 1): 1, ("r", 2): 2}
    text = {("r", 2): 1}
    baseline = fuse_pages(records, [0.9, 0.4], visual, text, False)
    fused = fuse_pages(records, [0.9, 0.4], visual, text, True)
    assert [h["page"] for h in baseline] == [1, 2]
    assert [h["page"] for h in fused] == [2, 1]
    assert fused[0]["text_rank"] == 1
    assert fused[0]["similarity"] == 0.4
    assert fused[1]["text_rank"] is None
    assert fuse_pages(records, [0.9, 0.4], visual, {}, True)[0]["page"] == 1


def test_guarded_fusion_retains_top_two_and_reorders_tail():
    records = [{"revision_id": "r", "page": i} for i in range(1, 5)]
    visual = {("r", i): i for i in range(1, 5)}
    text = {("r", 4): 1, ("r", 3): 2}
    hits = fuse_pages(records, [0.9, 0.8, 0.5, 0.3], visual, text, True, guarded=True)
    assert [h["page"] for h in hits[:2]] == [1, 2]
    assert {h["page"] for h in hits[2:]} == {3, 4}
