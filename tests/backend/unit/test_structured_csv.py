from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.runtime.structured_csv import Query, execute, read
from rag_studio.settings import Settings


def test_exact_decimal_and_sql_parameterization():
    cols, rows = read(b"item,amount\na,0.1\na,0.2\nb,99\n", True)
    result = execute(
        cols,
        rows,
        Query.model_validate({"operation": "sum", "column": "amount", "filters": [{"column": "item", "value": "a"}]}),
    )
    assert result["value"] == "0.3" and result["record_numbers"] == [2, 3]
    injected = Query.model_validate({"filters": [{"column": "item", "value": "a' OR 1=1 --"}]})
    assert execute(cols, rows, injected)["value"] == "0"
    with pytest.raises(ValueError):
        execute(cols, rows, Query(operation="sum", column="item"))


def test_table_api_preserves_revision_and_project_isolation(tmp_path: Path, migrated_url: str):
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "table"}).json()["data"]["id"]
        base = f"/api/v1/projects/{pid}"
        response = client.post(base + "/sources", files=[("files", ("data.csv", b"x,y\na,10\nb,20\n"))])
        assert response.status_code == 201
        jobs.run_pending(app.state.db, app.state.files)
        doc = client.get(base + "/sources").json()["data"][0]
        rev = doc["current_revision"]
        path = f"/sources/{doc['id']}/revisions/{rev['id']}/table"
        assert client.get(base + path).json()["data"]["columns"] == ["x", "y"]
        result = client.post(base + path + ":query", json={"operation": "sum", "column": "y"}).json()["data"]
        assert result["value"] == "30" and result["sha256"] == rev["sha256"]
        other = client.post("/api/v1/projects", json={"name": "other"}).json()["data"]["id"]
        assert client.get(f"/api/v1/projects/{other}" + path).status_code == 404
    app.state.db.engine.dispose()
