"""Public HotpotQA data through the same first-build API as the guided UI."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from statistics import mean
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from studio_generalization import write
from studio_generation_diagnostics import score
from studio_hotpot_audit import inputs, read_rows

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.settings import Settings
from rag_studio.storage.migrate import upgrade
from rag_studio.storage.models_data import Chunk


def run(cache: Path, ollama_model: str | None = None) -> dict[str, Any]:
    rows, digest = read_rows(cache)
    corpus, cases = inputs(rows[32:48])
    with tempfile.TemporaryDirectory(prefix="rs-guided-audit-") as temp:
        root = Path(temp)
        url = f"sqlite:///{(root / 'app.db').as_posix()}"
        upgrade(url)
        app = create_app(Settings(data_dir=root / "data", database_url=url, static_dir=root, run_worker=False))
        with TestClient(app) as client:

            def data(method: str, path: str, **kwargs: Any) -> Any:
                response = client.request(method, "/api/v1" + path, **kwargs)
                if not response.is_success:
                    raise ValueError(f"{method} {path}: {response.text[:1000]}")
                return response.json()["data"]

            def drain() -> None:
                jobs.run_pending(app.state.db, app.state.files)

            pid = data("POST", "/projects", json={"name": "Guided public audit", "language": "en"})["id"]
            base = f"/projects/{pid}"
            names = {d.id: f"passage-{i:03}.txt" for i, d in enumerate(corpus)}
            data("POST", base + "/sources", files=[("files", (names[d.id], d.text.encode())) for d in corpus])
            drain()
            docs = data("GET", base + "/sources")
            if len(docs) != len(corpus) or any(d["status"] != "parsed" for d in docs):
                raise ValueError("source upload incomplete")
            ids = {d["name"]: d["id"] for d in docs}
            by_doc = {ids[name]: cid for cid, name in names.items()}
            data("POST", base + "/snapshots", json={"chunk_config": {"max_chars": 800, "method": "paragraph"}})
            drain()
            snapshot = data("GET", base + "/snapshots")[0]
            snap = snapshot["id"]
            ideas = data("GET", base + "/source-ideas", params={"snapshot_id": snap})
            assert ideas["snapshot_id"] == snap
            if ideas["external_calls"] or not ideas["ideas"]:
                raise ValueError("unexpected recommendation result")
            evidence_count = 0
            for idea in ideas["ideas"]:
                for e in idea["evidence"]:
                    assert e["revision_id"] in snapshot["revision_ids"]
                    path = f"{base}/sources/{e['document_id']}/revisions/{e['revision_id']}/text"
                    original = data("GET", path)["text"]
                    if original[e["char_start"] : e["char_end"]] != e["excerpt"]:
                        raise ValueError("source suggestion evidence mismatch")
                    evidence_count += 1
            # Select the general-purpose option without using question labels or gold answers to choose.
            idea = next(i for i in ideas["ideas"] if i["task"] == "general")
            brief = {"purpose": idea["purpose"], "task": "general", "snapshot_id": snap}
            rec = data("POST", base + "/recommendations", json=brief)
            request = {**brief, "candidate_id": rec["recommended"], "ollama_model": ollama_model}
            data("POST", base + "/first-build", json=request)
            drain()
            version = data("POST", base + "/first-build", json=request | {"phase": "finish"})
            if version["status"] != "active":
                raise ValueError("first build incomplete")
            with app.state.db.session() as s:
                doc_of_chunk = {
                    c.id: by_doc[c.document_id] for c in s.scalars(select(Chunk).where(Chunk.project_id == pid))
                }
            details = []
            for qid, case in cases.items():
                out = data("POST", base + "/query", json={"question": case["question"], "mode": "answer"})
                result = out["run"]
                if result["status"] not in ("succeeded", "partial") or result["cost"] not in (None, 0):
                    raise ValueError("local first answer failed")
                stages = [s for s in result["stages"] if s["candidates"] and "answer." not in s["name"]]
                ranked = [doc_of_chunk[c["chunk_id"]] for c in stages[-1]["candidates"][:5]] if stages else []
                gold = set(case["gold"])
                em, f1 = score(result["answer"] or "", case["answer"])
                details.append(
                    {
                        "id": qid,
                        "recall5": len(gold & set(ranked)) / len(gold),
                        "hit5": bool(gold & set(ranked)),
                        "em": em,
                        "f1": f1,
                        "latency_ms": result["latency_ms"],
                        "answer_status": result["answer_status"],
                    }
                )
            metric_keys = ("recall5", "hit5", "em", "f1", "latency_ms")
            return {
                "scope": "HotpotQA validation offset 32, guided paragraph 800, no gold in selection",
                "answer_mode": "ollama" if ollama_model else "extractive",
                "ollama_model": ollama_model,
                "answer_errors": sum(d["answer_status"] == "error" for d in details),
                "sha256": digest,
                "documents": len(docs),
                "questions": len(cases),
                "topic_evidence_checks": evidence_count,
                "selected_candidate": rec["recommended"],
                "external_model_calls": 0,
                "metrics": {key: mean(d[key] for d in details) for key in metric_keys},
                "details": details,
            }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--ollama-model", default=None)
    args = p.parse_args()
    report = run(args.cache, args.ollama_model)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write(args.out, report)
    print(json.dumps({k: v for k, v in report.items() if k != "details"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
