"""Real subprocess output from a non-Studio retriever on new synthetic user inputs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.settings import Settings

DOMAINS = [
    (
        "equipment",
        [
            ("drive", "The inverter error E17 indicates an overvoltage event."),
            ("bearing", "The bearing oil inspection interval is 500 operating hours."),
            ("sensor", "Calibrate the humidity sensor using the reference chamber."),
        ],
        [
            "What does inverter error E17 indicate?",
            "What is the bearing oil inspection interval?",
            "How to calibrate humidity sensor?",
        ],
    ),
    (
        "subscription",
        [
            ("refund", "Annual subscription refunds require a request within fourteen days."),
            ("invoice", "An invoice can be downloaded from the billing history."),
            ("access", "Account access is revoked when the workspace membership expires."),
        ],
        [
            "When can annual subscription refunds be requested?",
            "Where is an invoice downloaded?",
            "When is workspace account access revoked?",
        ],
    ),
]

RETRIEVER = """import json, re, sys
from pathlib import Path
docs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines():
    q = json.loads(line)
    terms = set(re.findall(r"[a-z0-9]+", q["question"].lower()))
    ranked = sorted(docs, key=lambda d: (-len(terms & set(re.findall(r"[a-z0-9]+", d["text"].lower()))), d["id"]))
    if sys.argv[3] == "reverse":
        ranked.reverse()
    print(json.dumps({"case_id": q["case_id"], "response": {"hits": [{"source": {"id": d["id"]}} for d in ranked]}}))
"""


@pytest.mark.parametrize(("name", "documents", "questions"), DOMAINS)
def test_independent_retriever_new_inputs(tmp_path: Path, migrated_url: str, name, documents, questions):
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    with TestClient(app) as client:

        def data(method, path, **kwargs):
            response = client.request(method, "/api/v1" + path, **kwargs)
            assert response.is_success, response.text
            return response.json()["data"]

        pid = data("POST", "/projects", json={"name": name})["id"]
        base = f"/projects/{pid}"
        files = [("files", (f"{cid}.txt", text.encode())) for cid, text in documents]
        data("POST", base + "/sources", files=files)
        jobs.run_pending(app.state.db, app.state.files)
        sources = data("GET", base + "/sources")
        assert len(sources) == 3 and all(source["status"] == "parsed" for source in sources)
        id_map = {}
        for source in sources:
            rid = source["current_revision"]["id"]
            original = data("GET", f"{base}/sources/{source['id']}/revisions/{rid}/text")["text"]
            id_map[source["name"].removesuffix(".txt")] = {
                "document_id": source["id"],
                "revision_id": rid,
                "page": None,
                "char_start": 0,
                "char_end": len(original),
            }
        did = data("POST", base + "/datasets", json={"name": "user DEV"})["id"]
        rows = []
        for (cid, text), question in zip(documents, questions, strict=True):
            rows.append({"question": question, "external_id": cid, "gold_doc": f"{cid}.txt", "gold_quote": text})
        raw = "\n".join(json.dumps(row) for row in rows)
        imported = data(
            "POST",
            f"{base}/datasets/{did}:import-questions",
            json={"format": "jsonl", "text": raw, "official_split": "dev"},
        )
        assert imported["added"] == 3 and imported["unresolved_quotes"] == []
        for case in data("GET", f"{base}/datasets/{did}/cases"):
            data("PATCH", f"{base}/cases/{case['id']}", json={"review_status": "reviewed"})
        data("POST", f"{base}/datasets/{did}:freeze")
        cases = data("GET", f"{base}/datasets/{did}/cases?split=dev&status=reviewed")
        assert len(cases) == 3
        docfile, questionfile, program = tmp_path / "docs.json", tmp_path / "questions.jsonl", tmp_path / "retriever.py"
        docfile.write_text(json.dumps([{"id": cid, "text": text} for cid, text in documents]), encoding="utf-8")
        questionfile.write_text(
            "\n".join(json.dumps({"case_id": c["id"], "question": c["question"]}) for c in cases), encoding="utf-8"
        )
        program.write_text(RETRIEVER, encoding="utf-8")
        mapping = {
            "answer_path": None,
            "candidates_path": "hits",
            "candidate_id_path": "source.id",
            "candidate_id_map": id_map,
        }
        results = []
        for variant in ("normal", "reverse"):
            output = subprocess.check_output(
                [sys.executable, str(program), str(docfile), str(questionfile), variant], text=True, encoding="utf-8"
            )
            req = {"dataset_id": did, "k": 1, "mapping": mapping, "text": output}
            if results:
                req["repeat_of"] = results[0]["id"]
            imported = data("POST", base + "/imports", json=req)
            report = data("GET", f"{base}/evaluations/{imported['evaluation_id']}")
            assert report["executed"] == report["total"] == 3
            results.append(report)
        assert results[0]["metrics"]["recall"]["value"] == 1
        assert results[1]["metrics"]["recall"]["value"] == 0
        regression = data(
            "POST", base + "/regression", json={"baseline_id": results[0]["id"], "candidate_id": results[1]["id"]}
        )
        assert sum(row["metric"] == "recall" for row in regression["worse"]) == 3
        invalid = {"case_id": cases[0]["id"], "response": {"hits": [{"source": {"id": "unknown"}}]}}
        response = client.post(
            "/api/v1" + base + "/imports",
            json={"dataset_id": did, "mapping": mapping, "text": json.dumps(invalid)},
        )
        assert response.status_code == 422 and response.json()["error"]["code"] == "EXTERNAL_ID_UNMAPPED"
