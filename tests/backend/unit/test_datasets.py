"""STEP 06 평가셋: 샘플 가져오기(인용문→locator), 검수 규칙, split 누수 0(완료 조건), 잠금, gold 재매핑, 가져오기, 격리."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.runtime import llm
from rag_studio.settings import Settings


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    return create_app(
        Settings(data_dir=tmp_path / "d", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def drain(app) -> None:
    jobs.run_pending(app.state.db, app.state.files)


def sample(client: TestClient, app) -> str:
    pid = client.post("/api/v1/projects:sample").json()["data"]["id"]
    drain(app)
    return pid


def new_ds(client: TestClient, pid: str, name: str = "기준 평가셋", seed: int = 42) -> str:
    return client.post(f"/api/v1/projects/{pid}/datasets", json={"name": name, "seed": seed}).json()["data"]["id"]


def text_at(client: TestClient, pid: str, g: dict) -> str:
    return client.get(
        f"/api/v1/projects/{pid}/sources/{g['document_id']}/revisions/{g['revision_id']}/text",
        params={"start": g["char_start"], "end": g["char_end"]},
    ).json()["data"]["text"]


def test_import_sample_quotes_to_locators(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    r = client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample").json()["data"]
    assert r == {"added": 20, "missing_question_rows": 0, "unresolved_quotes": []}
    cases = client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]
    q04 = next(c for c in cases if "2024년과 2025년" in c["question"])
    assert len(q04["gold_locators"]) == 2  # 비교 문항: 두 리비전 문서의 근거
    for c in cases:
        assert c["origin"] == "imported" and c["review_status"] == "draft"
        for g in c["gold_locators"]:
            assert text_at(client, pid, g).strip()  # 저장된 locator로 원문을 다시 열 수 있다
    unans = [c for c in cases if not c["answerable"]]
    assert len(unans) == 2 and all(c["gold_locators"] == [] for c in unans)


def test_review_rules(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    c = client.post(f"/api/v1/projects/{pid}/datasets/{did}/cases", json={"question": "연차는 며칠?"}).json()["data"]
    r = client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "GOLD_REQUIRED"
    assert (
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "excluded"}).status_code == 422
    )
    ok = client.patch(
        f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "excluded", "exclude_reason": "중복"}
    )
    assert ok.json()["data"]["review_status"] == "excluded"
    u = client.post(
        f"/api/v1/projects/{pid}/datasets/{did}/cases", json={"question": "주차 요금?", "answerable": False}
    ).json()["data"]
    assert (
        client.patch(f"/api/v1/projects/{pid}/cases/{u['id']}", json={"review_status": "reviewed"}).status_code == 200
    )
    doc = client.get(f"/api/v1/projects/{pid}/sources").json()["data"][0]
    gold = {
        "document_id": doc["id"],
        "revision_id": doc["current_revision"]["id"],
        "page": None,
        "char_start": 0,
        "char_end": 5,
    }
    r2 = client.post(f"/api/v1/projects/{pid}/cases/{u['id']}/gold-locators", json=gold)
    assert r2.status_code == 422  # '자료에 없음' 문항에는 근거 불가
    too_long = gold | {"char_end": 10_000_000}
    assert client.post(f"/api/v1/projects/{pid}/cases/{c['id']}/gold-locators", json=too_long).status_code == 422


def test_split_has_no_leak_and_is_deterministic(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    doc = client.get(f"/api/v1/projects/{pid}/sources").json()["data"][0]
    gold = {
        "document_id": doc["id"],
        "revision_id": doc["current_revision"]["id"],
        "page": None,
        "char_start": 0,
        "char_end": 5,
    }
    rows = []
    for i in range(24):
        rows.append(
            {"question": f"질문 {i}번: 규정 {i * 7}조의 적용 범위와 예외는 무엇인가요?", "group_id": f"conv{i // 3}"}
        )
    rows.append({"question": "연차 유급휴가는 1년에 며칠을 받나요?"})
    rows.append({"question": "연차 유급휴가는 1년에 며칠을 받나요??"})  # 거의 같은 질문(누수 후보)
    ids = []
    for r in rows:
        c = client.post(f"/api/v1/projects/{pid}/datasets/{did}/cases", json=r).json()["data"]
        client.post(f"/api/v1/projects/{pid}/cases/{c['id']}/gold-locators", json=gold)
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
        ids.append(c["id"])
    counts = client.post(f"/api/v1/projects/{pid}/datasets/{did}:split").json()["data"]
    assert sum(counts.values()) == 26 and all(v > 0 for v in counts.values())
    cases = {c["id"]: c for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]}
    for g in range(8):
        assert len({c["split"] for c in cases.values() if c["group_id"] == f"conv{g}"}) == 1  # 대화 그룹은 같은 split
    assert cases[ids[-1]]["split"] == cases[ids[-2]]["split"]  # 거의 같은 질문도 같은 split
    assert client.get(f"/api/v1/projects/{pid}/datasets/{did}/leaks").json()["data"]["leaks"] == 0  # split 누수 0
    first = {i: cases[i]["split"] for i in ids}
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:split")
    again = {c["id"]: c["split"] for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]}
    assert again == first  # seed 고정 → 결정적


def test_freeze_makes_immutable_and_next_version(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    assert client.post(f"/api/v1/projects/{pid}/datasets/{did}:freeze").json()["error"]["code"] == "DATASET_EMPTY"
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample")
    for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]:
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
    out = client.post(f"/api/v1/projects/{pid}/datasets/{did}:freeze").json()["data"]
    assert out["frozen"]["frozen"] is True and out["next"]["version"] == 2 and out["next"]["frozen"] is False
    assert sum(out["frozen"]["splits"].values()) == 20
    one = client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"][0]
    r = client.patch(f"/api/v1/projects/{pid}/cases/{one['id']}", json={"question": "바꿈"})
    assert r.status_code == 423 and r.json()["error"]["code"] == "DATASET_FROZEN"
    assert client.post(f"/api/v1/projects/{pid}/datasets/{did}/cases", json={"question": "x"}).status_code == 423
    nxt = out["next"]["id"]
    assert len(client.get(f"/api/v1/projects/{pid}/datasets/{nxt}/cases").json()["data"]) == 20


def test_gold_survives_rechunking(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample")
    case = next(
        c for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"] if c["gold_locators"]
    )
    maps = []
    for size in (400, 120):
        client.post(f"/api/v1/projects/{pid}/snapshots", json={"chunk_config": {"max_chars": size}})
        drain(app)
        snap = client.get(f"/api/v1/projects/{pid}/snapshots").json()["data"][0]["id"]
        maps.append(
            client.get(f"/api/v1/projects/{pid}/cases/{case['id']}/mapping", params={"snapshot_id": snap}).json()[
                "data"
            ]
        )
    assert all(m["status"] == "ok" and m["chunks"] for mm in maps for m in mm)
    assert maps[0][0]["gold"] == maps[1][0]["gold"]  # gold(원문 범위)는 그대로, 매핑만 다시 계산
    assert (
        client.get(f"/api/v1/projects/{pid}/cases/{case['id']}").json()["data"]["gold_locators"]
        == case["gold_locators"]
    )
    # 원문이 바뀌어 새 리비전만 담은 스냅샷 → 재매핑 필요
    g = case["gold_locators"][0]
    docs = client.get(f"/api/v1/projects/{pid}/sources").json()["data"]
    name = next(d["name"] for d in docs if d["id"] == g["document_id"])
    client.post(
        f"/api/v1/projects/{pid}/sources", files=[("files", (name, "# 바뀐 원문\n완전히 새 내용입니다.".encode()))]
    )
    drain(app)
    client.post(f"/api/v1/projects/{pid}/snapshots", json={})
    drain(app)
    snap = client.get(f"/api/v1/projects/{pid}/snapshots").json()["data"][0]["id"]
    m = client.get(f"/api/v1/projects/{pid}/cases/{case['id']}/mapping", params={"snapshot_id": snap}).json()["data"]
    assert m[0]["status"] == "remap_needed"


def test_import_csv_jsonl_reports_missing(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    csv_text = (
        "question,answerable,type,gold_doc,gold_quote\n"
        "출장 숙박비 한도는?,true,table,03_출장비_정산.md,국내 출장 숙박비는 1박 12만 원 한도에서 실비로 정산한다.\n"
        ",true,fact,,\n"
        "없는 근거 질문,true,fact,03_출장비_정산.md,이 문장은 문서에 없습니다\n"
    )
    r = client.post(f"/api/v1/projects/{pid}/datasets/{did}:import", json={"format": "csv", "text": csv_text}).json()[
        "data"
    ]
    assert r["added"] == 2 and r["missing_question_rows"] == 1 and len(r["unresolved_quotes"]) == 1
    jl = '{"question": "재택근무는 주 몇 회?", "gold_quotes": [{"doc": "05_재택근무_지침.md", "quote": "재택근무는 주 2회까지"}]}\n{"question": ""}\n'
    r2 = client.post(f"/api/v1/projects/{pid}/datasets/{did}:import", json={"format": "jsonl", "text": jl}).json()[
        "data"
    ]
    assert r2["added"] == 1 and r2["missing_question_rows"] == 1 and r2["unresolved_quotes"] == []
    assert (
        client.post(
            f"/api/v1/projects/{pid}/datasets/{did}:import", json={"format": "jsonl", "text": "{bad"}
        ).status_code
        == 422
    )


def test_isolation(client: TestClient, app):
    a = sample(client, app)
    b = client.post("/api/v1/projects", json={"name": "B"}).json()["data"]["id"]
    did = new_ds(client, a)
    c = client.post(f"/api/v1/projects/{a}/datasets/{did}/cases", json={"question": "q"}).json()["data"]
    assert client.get(f"/api/v1/projects/{b}/cases/{c['id']}").status_code == 404
    assert client.get(f"/api/v1/projects/{b}/datasets/{did}").status_code == 404
    bd = new_ds(client, b)
    bc = client.post(f"/api/v1/projects/{b}/datasets/{bd}/cases", json={"question": "q"}).json()["data"]
    doc = client.get(f"/api/v1/projects/{a}/sources").json()["data"][0]
    gold = {
        "document_id": doc["id"],
        "revision_id": doc["current_revision"]["id"],
        "page": None,
        "char_start": 0,
        "char_end": 3,
    }
    assert client.post(f"/api/v1/projects/{b}/cases/{bc['id']}/gold-locators", json=gold).status_code == 404


def test_reviewed_case_demoted_when_gold_removed(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    doc = client.get(f"/api/v1/projects/{pid}/sources").json()["data"][0]
    gold = {
        "document_id": doc["id"],
        "revision_id": doc["current_revision"]["id"],
        "page": None,
        "char_start": 0,
        "char_end": 5,
    }
    c = client.post(
        f"/api/v1/projects/{pid}/datasets/{did}/cases", json={"question": "q", "gold_locators": [gold]}
    ).json()["data"]
    assert (
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"}).status_code == 200
    )
    out = client.delete(f"/api/v1/projects/{pid}/cases/{c['id']}/gold-locators/0").json()["data"]
    assert out["review_status"] == "draft"  # 근거 없는 '검수 완료' 문항은 남지 않는다
    r = client.post(
        f"/api/v1/projects/{pid}/datasets/{did}:import", json={"rows": [{"question": "g", "group_id": "conv1"}]}
    )
    assert r.json()["data"]["added"] == 1
    last = client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"][-1]
    assert last["group_id"] == "conv1"


def test_plain_question_import_and_original_json(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}/datasets/{did}"
    r = client.post(f"{base}:import-questions", json={"text": "1. 연차는?\n2. 출장비는?", "format": "text"})
    assert r.is_success, r.text
    assert r.json()["data"]["added"] == 2
    r = client.post(
        f"{base}:import-question-file",
        files={"file": ("questions.json", '{"questions":[{"query":"휴가는?","answer":"15일"}]}'.encode())},
    )
    assert r.is_success, r.text
    cases = client.get(f"{base}/cases").json()["data"]
    assert [c["question"] for c in cases] == ["연차는?", "출장비는?", "휴가는?"]
    assert cases[-1]["reference_answer"] == "15일"
    assert all(c["review_status"] == "draft" for c in cases)
    assert all(not c["gold_locators"] for c in cases)


def test_ai_questions_grounding_and_review(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    calls = []

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        payload = json.loads(messages[-1]["content"])
        calls.append(payload)
        chunk = payload["sources"][0]
        quote = chunk["text"][:20]
        valid = {
            "question": "자료의 첫 부분에 무엇이 쓰여 있나요?",
            "reference_answer": quote,
            "type": "fact",
            "evidence": [{"chunk_id": chunk["chunk_id"], "quote": quote}],
        }
        invalid = {
            **valid,
            "question": "위조 근거",
            "evidence": [{"chunk_id": chunk["chunk_id"], "quote": "원문에 절대로 없는 위조 인용 123XYZ"}],
        }
        return llm.LLMReply(json.dumps([valid, invalid], ensure_ascii=False), 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {"purpose": "규정 검증", "provider_id": "ollama", "model": "fixture", "count": 2, "types": ["fact"]}
    path = f"{base}/datasets/{did}:generate-ai"
    assert client.post(path, json=req).status_code == 409
    assert calls == []
    pre = client.post(path + "-preflight", json=req)
    assert pre.is_success, pre.text
    req["plan_hash"] = pre.json()["data"]["plan_hash"]
    r = client.post(path, json=req)
    assert r.is_success, r.text
    out = r.json()["data"]
    assert out["added"] == 1 and out["rejected"] == 1
    assert len(calls) == 1 and calls[0]["purpose"] == "규정 검증"
    cases = client.get(f"{base}/datasets/{did}/cases").json()["data"]
    assert len(cases) == 1 and cases[0]["review_status"] == "draft"
    assert cases[0]["origin"] == "generated"
    assert text_at(client, pid, cases[0]["gold_locators"][0]) == cases[0]["reference_answer"]
    r = client.post(path + "-preflight", json=req | {"provider_id": "unknown", "reuse_covered": True})
    assert r.status_code == 422 and len(calls) == 1
    second = client.post(path + "-preflight", json=req | {"reuse_covered": True})
    assert second.is_success, second.text
    assert second.json()["data"]["previously_sent"] == out["sampled_chunks"]
    stale = client.post(path, json=req | {"reuse_covered": True})
    assert stale.status_code == 409 and len(calls) == 1


def test_official_dev_preserved_and_answer_only(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}/datasets/{did}"
    rows = [{"id": f"DEV{i:02d}", "question": f"문항 {i}의 정답?", "answer": f"답 {i}"} for i in range(1, 11)]
    r = client.post(f"{base}:import-questions", json={"format": "json", "text": json.dumps(rows), "preview": True})
    assert r.is_success, r.text
    assert client.get(f"{base}/cases").json()["data"] == []
    normalized = r.json()["data"]["rows"]
    bad = client.post(f"{base}:commit-questions", json={"rows": normalized[:-1], "official_split": "dev"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "OFFICIAL_SOURCE_CHANGED"
    assert client.post(f"{base}:commit-questions", json={"rows": normalized, "official_split": "dev"}).is_success
    cases = client.get(f"{base}/cases").json()["data"]
    assert [c["external_id"] for c in cases] == [row["id"] for row in rows]
    assert all(c["source_split"] == "dev" for c in cases)
    project = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/cases", json={"question": "자체 질문"}).status_code == 422
    assert client.patch(f"{project}/cases/{cases[0]['id']}", json={"question": "변조"}).status_code == 422
    for c in cases[:-1]:
        r = client.patch(f"{project}/cases/{c['id']}", json={"answer_only": True, "review_status": "reviewed"})
        assert r.is_success, r.text
    assert client.post(f"{base}:freeze").status_code == 422
    assert client.patch(
        f"{project}/cases/{cases[-1]['id']}", json={"answer_only": True, "review_status": "reviewed"}
    ).is_success
    r = client.post(f"{base}:freeze")
    assert r.is_success, r.text
    assert r.json()["data"]["frozen"]["splits"] == {"train": 0, "dev": 10, "test": 0}
    nxt = r.json()["data"]["next"]["id"]
    cloned = client.get(f"{project}/datasets/{nxt}/cases").json()["data"]
    assert [c["external_id"] for c in cloned] == [row["id"] for row in rows]


def test_official_duplicate_ids_rejected(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}/datasets/{did}"
    rows = [{"id": "1", "question": "첫 질문"}, {"id": "1", "question": "둘째 질문"}]
    r = client.post(f"{base}:commit-questions", json={"rows": rows, "official_split": "dev"})
    assert r.status_code == 422
    assert client.get(f"{base}/cases").json()["data"] == []


def test_ai_enrich_preserves_original_and_grounding(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    path = f"{base}/datasets/{did}"
    rows = [
        {"id": "DEV01", "question": "기존 질문 원문", "answer": "주최 측 정답"},
        {"id": "TEST01", "question": "최종 검증 질문", "split": "test"},
    ]
    assert client.post(f"{path}:commit-questions", json={"rows": rows, "official_split": "dev"}).is_success

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        payload = json.loads(messages[-1]["content"])
        assert len(payload["targets"]) == 1
        target = payload["targets"][0]
        assert target["question"] == "기존 질문 원문"
        chunk = payload["sources"][0]
        row = {
            **target,
            "reference_answer": "AI 정답 후보",
            "type": "fact",
            "evidence": [{"chunk_id": chunk["chunk_id"], "quote": chunk["text"][:20]}],
        }
        return llm.LLMReply(json.dumps([row], ensure_ascii=False), 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {
        "purpose": "규정 검증",
        "provider_id": "ollama",
        "model": "fixture",
        "mode": "enrich",
        "types": ["fact"],
    }
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    req["plan_hash"] = pre.json()["data"]["plan_hash"]
    r = client.post(f"{path}:generate-ai", json=req)
    assert r.is_success, r.text
    assert r.json()["data"]["added"] == 1
    cases = client.get(f"{path}/cases").json()["data"]
    assert len(cases) == 2
    assert cases[0]["question"] == "기존 질문 원문"
    assert cases[0]["reference_answer"] == "주최 측 정답"
    assert cases[0]["gold_locators"] and cases[0]["review_status"] == "draft"
    assert not cases[1]["gold_locators"]
    history = client.get(path).json()["data"]["generation_history"]
    assert history[-1]["mode"] == "enrich"
    assert history[-1]["model"] == "fixture"


def test_generation_sampling_rotates_and_spreads_documents():
    from rag_studio.application.ai_questions import _sample
    from rag_studio.storage.models_data import Chunk

    rows = [
        Chunk(id=f"{doc}-{i}", document_id=doc, text="프린터 매뉴얼", seq=i)
        for doc in ("A", "B", "C")
        for i in range(12)
    ]
    first = _sample(rows, "프린터", set(), [])
    assert len(first) == 16 and len({c.document_id for c in first}) == 3
    second = _sample(rows, "프린터", {c.id for c in first}, [])
    assert len(second) == 16
    assert not {c.id for c in first}.intersection(c.id for c in second)


def test_question_profile_allocation():
    from rag_studio.runtime.question_profiles import PROFILES, allocate

    for weights in PROFILES.values():
        result = allocate(17, weights)
        assert sum(result.values()) == 17
        assert set(result) == set(weights)
    assert allocate(10, {"fact": 30, "comparison": 70}) == {"fact": 3, "comparison": 7}


def test_negative_question_and_independent_audit(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    path = f"{base}/datasets/{did}"

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        payload = json.loads(messages[-1]["content"])
        if payload["mode"] == "audit":
            row = {"case_id": payload["targets"][0]["case_id"], "support": "supported", "reason": "표본 검토"}
        else:
            row = {
                "question": "우주 여행 지원금의 지급 조건은?",
                "reference_answer": "",
                "type": "unanswerable",
                "answerable": False,
                "evidence": [],
            }
        return llm.LLMReply(json.dumps([row], ensure_ascii=False), 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {"purpose": "규정 검증", "provider_id": "ollama", "model": "fixture", "count": 1, "types": ["unanswerable"]}
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    r = client.post(f"{path}:generate-ai", json=req | {"plan_hash": pre.json()["data"]["plan_hash"]})
    assert r.is_success, r.text
    case = client.get(f"{path}/cases").json()["data"][0]
    assert not case["answerable"] and case["review_status"] == "draft"
    assert case["id"] in r.json()["data"]["quality_flags"]
    req = req | {"mode": "audit", "model": "independent-fixture"}
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    r = client.post(f"{path}:generate-ai", json=req | {"plan_hash": pre.json()["data"]["plan_hash"]})
    assert r.is_success, r.text
    assert r.json()["data"]["quality_reviews"][case["id"]]["support"] == "uncertain"
    assert client.get(f"{path}/cases").json()["data"][0]["review_status"] == "draft"


def test_auto_batch_queue_cancel_and_execute(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    path = f"{base}/datasets/{did}"
    calls = []

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        payload = json.loads(messages[-1]["content"])
        chunk = payload["sources"][0]
        calls.append(chunk["chunk_id"])
        row = {
            "question": f"자료 확인 질문 {len(calls)}",
            "reference_answer": chunk["text"][:20],
            "type": "fact",
            "evidence": [{"chunk_id": chunk["chunk_id"], "quote": chunk["text"][:20]}],
        }
        return llm.LLMReply(json.dumps([row], ensure_ascii=False), 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {"purpose": "규정 검증", "provider_id": "ollama", "model": "fixture", "count": 1, "types": ["fact"]}
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    body = {"request": req | {"plan_hash": pre.json()["data"]["plan_hash"]}, "max_batches": 2}
    queued = client.post(f"{path}:generate-ai-batch", json=body)
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]
    assert client.post(f"{path}:generate-ai-batch", json=body).status_code == 409
    assert client.post(f"/api/v1/jobs/{job_id}:cancel").is_success
    drain(app)
    assert not calls
    queued = client.post(f"{path}:generate-ai-batch", json=body)
    assert queued.status_code == 202, queued.text
    drain(app)
    job = client.get(f"/api/v1/jobs/{queued.json()['data']['job_id']}").json()["data"]
    assert job["status"] == "succeeded", job["error"]
    assert 1 <= len(calls) <= 2 and len(calls) == len(set(calls))
    assert len(client.get(f"{path}/cases").json()["data"]) == len(calls)


def test_paid_question_same_plan_is_not_called_twice(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    path = f"{base}/datasets/{did}"
    monkeypatch.setenv("RS_EXT_KEY", "fixture-not-a-real-key")
    provider = {
        "id": "ext",
        "kind": "openai_compat",
        "base_url": "https://api.example.com",
        "api_key_env": "RS_EXT_KEY",
    }
    assert client.patch("/api/v1/settings/providers", json={"items": [provider]}).is_success
    assert client.patch("/api/v1/settings/security", json={"external_transfer": "ask"}).is_success
    assert client.patch("/api/v1/settings/budget", json={"app_limit": 5000}).is_success
    assert client.patch(base, json={"budget_limit": 3000}).is_success
    price = {
        "provider_kind": "openai_compat",
        "model": "fixture",
        "input_per_1k": 1.0,
        "output_per_1k": 4.0,
        "updated_at": "2026-12-01",
    }
    assert client.patch("/api/v1/settings/pricing", json={"items": [price]}).is_success
    entered, release = Event(), Event()
    calls = []

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        calls.append(1)
        entered.set()
        assert release.wait(15)
        return llm.LLMReply("malformed response", 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {
        "purpose": "규정 검증",
        "provider_id": "ext",
        "model": "fixture",
        "count": 1,
        "types": ["fact"],
        "confirm_cost": True,
    }
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    req["plan_hash"] = pre.json()["data"]["plan_hash"]
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(TestClient(app).post, f"{path}:generate-ai", json=req)
        try:
            assert entered.wait(15)
            second = client.post(f"{path}:generate-ai", json=req)
            assert second.status_code == 409, second.text
        finally:
            release.set()
        result = first.result(timeout=20)
    assert result.status_code == 422 and len(calls) == 1
    history = client.get(path).json()["data"]["generation_history"]
    assert history[-1]["status"] == "failed"
    assert history[-1]["error"] == "AI_OUTPUT_INVALID"
    assert history[-1]["reservation_id"]
    assert history[-1]["cost_status"] == "settled"
    assert history[-1]["cost"] == pytest.approx(0.3)


def test_long_question_source_segments_cover_entire_chunk():
    from rag_studio.application.ai_questions import _segments
    from rag_studio.storage.models_data import Chunk

    text = "가" * 1500 + "나" * 1500 + "다"
    row = Chunk(id="c", document_id="d", revision_id="r", seq=1, char_start=100, text=text)
    parts = _segments([row])
    assert "".join(c.text for c in parts) == text
    assert [c.char_start for c in parts] == [100, 1600, 3100]
    assert [c.char_end for c in parts] == [1600, 3100, 3101]
    assert len({c.id for c in parts}) == 3


def test_ai_draft_preserves_exact_reference_and_quote():
    from rag_studio.application.ai_questions import Draft

    draft = Draft.model_validate(
        {
            "question": " 질문? ",
            "reference_answer": " 원문 정답 ",
            "type": "fact",
            "evidence": [{"chunk_id": "chunk", "quote": " 원문 정답 "}],
        }
    )
    assert draft.question == "질문?"
    assert draft.reference_answer == draft.evidence[0].quote == " 원문 정답 "


def test_batch_audit_pins_each_target_once(client: TestClient, app, monkeypatch):
    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    path = f"{base}/datasets/{did}"
    ids = []
    for i in range(3):
        case = client.post(f"{path}/cases", json={"question": f"검토할 질문 {i}"}).json()["data"]
        ids.append(case["id"])
    called = []

    def fake_chat(cfg, messages, max_tokens, temperature, transport=None):
        payload = json.loads(messages[-1]["content"])
        targets = [c["case_id"] for c in payload["targets"]]
        called.extend(targets)
        rows = [{"case_id": cid, "support": "uncertain", "reason": "표본 검토"} for cid in targets]
        return llm.LLMReply(json.dumps(rows, ensure_ascii=False), 100, 50)

    monkeypatch.setattr(llm, "chat", fake_chat)
    req = {
        "purpose": "규정 검증",
        "provider_id": "ollama",
        "model": "fixture",
        "count": 1,
        "types": ["fact"],
        "mode": "audit",
    }
    pre = client.post(f"{path}:generate-ai-preflight", json=req)
    assert pre.is_success, pre.text
    body = {"request": req | {"plan_hash": pre.json()["data"]["plan_hash"]}, "max_batches": 5}
    r = client.post(f"{path}:generate-ai-batch", json=body)
    assert r.status_code == 202, r.text
    drain(app)
    job = client.get(f"/api/v1/jobs/{r.json()['data']['job_id']}").json()["data"]
    assert job["status"] == "succeeded", job["error"]
    assert sorted(called) == sorted(ids)
    assert all(c["review_status"] == "draft" for c in client.get(f"{path}/cases").json()["data"])


def test_semantic_scan_all_pairs_and_stale(client: TestClient, app, monkeypatch):
    import numpy as np

    from rag_studio.application import pipelines

    pid = sample(client, app)
    did = new_ds(client, pid)
    base = f"/api/v1/projects/{pid}"
    path = f"{base}/datasets/{did}"
    ids = []
    for question in ("출장비 규정", "출장 경비 규칙", "재택근무 규정"):
        ids.append(client.post(f"{path}/cases", json={"question": question}).json()["data"]["id"])

    class FixtureEmbedder:
        model_id = "fixture-semantic"
        revision = "a" * 40

        def embed(self, texts, kind="query"):
            return np.array([[1, 0] if "출장" in text else [0, 1] for text in texts], dtype=np.float32)

    monkeypatch.setattr(pipelines, "local_embedding_revision", lambda: "a" * 40)
    monkeypatch.setattr(pipelines, "embedder_factory", lambda name: FixtureEmbedder())
    r = client.post(f"{path}/semantic-scan", json={"threshold": 0.9})
    assert r.status_code == 202, r.text
    drain(app)
    out = client.get(f"{path}/semantic-scan").json()["data"]
    assert out["status"] == "succeeded" and not out["stale"]
    assert out["result"]["pairs_examined"] == out["result"]["pairs_expected"] == 3
    assert out["result"]["matches"] == 1
    assert {out["result"]["candidates"][0]["a"], out["result"]["candidates"][0]["b"]} == set(ids[:2])
    assert client.patch(f"{base}/cases/{ids[0]}", json={"question": "변경된 질문"}).is_success
    assert client.get(f"{path}/semantic-scan").json()["data"]["stale"]


def test_bulk_review_requires_confirmation_and_fresh_preview(client: TestClient, app):
    pid = sample(client, app)
    did = new_ds(client, pid, "bulk")
    doc = client.get(f"/api/v1/projects/{pid}/sources").json()["data"][0]
    text = client.get(
        f"/api/v1/projects/{pid}/sources/{doc['id']}/revisions/{doc['current_revision']['id']}/text"
    ).json()["data"]["text"]
    rows = [
        {
            "question": "실습 질문",
            "reference_answer": "실습 정답",
            "gold_quotes": [{"doc": doc["name"], "quote": text[:20].strip()}],
        },
        {"question": "근거 없음", "answerable": False},
    ]
    root = f"/api/v1/projects/{pid}/datasets/{did}"
    assert client.post(root + ":import", json={"rows": rows}).status_code == 200
    client.post(f"/api/v1/projects/{pid}/snapshots", json={"chunk_config": {"max_chars": 800}})
    drain(app)
    plan = client.post(root + ":bulk-review-preview").json()["data"]
    assert len(plan["eligible"]) == 1 and len(plan["skipped"]) == 1
    assert client.post(root + ":bulk-review", json={"token": plan["token"]}).status_code == 409
    assert client.post(root + ":bulk-review", json={"token": "wrong", "confirmed": True}).status_code == 409
    assert client.post(root + ":bulk-review", json={"token": plan["token"], "confirmed": True}).json()["data"] == {
        "approved": 1
    }
    assert client.post(root + ":bulk-review", json={"token": plan["token"], "confirmed": True}).status_code == 409
    cases = client.get(root + "/cases").json()["data"]
    assert [x["review_status"] for x in cases] == ["reviewed", "draft"]
