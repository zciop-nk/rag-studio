import csv
import hashlib
import io
import json
import os
from decimal import Decimal, localcontext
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


@pytest.mark.skipif(not os.getenv("RS_PUBLIC_CSV"), reason="public data audit is opt-in")
def test_public_csv_api(tmp_path: Path, migrated_url: str):
    path = os.environ["RS_PUBLIC_CSV"]
    raw = Path(path).read_bytes()
    expected = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))
    assert len(expected) == 1599
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    try:
        with TestClient(app) as client:
            pid = client.post("/api/v1/projects", json={"name": "UCI Wine Quality"}).json()["data"]["id"]
            base = f"/api/v1/projects/{pid}"
            assert client.post(base + "/sources", files=[("files", ("winequality-red.csv", raw))]).is_success
            jobs.run_pending(app.state.db, app.state.files)
            doc = client.get(base + "/sources").json()["data"][0]
            rev = doc["current_revision"]
            assert rev["parse_status"] == "parsed"
            endpoint = f"{base}/sources/{doc['id']}/revisions/{rev['id']}/table"
            schema = client.get(endpoint).json()["data"]
            assert schema["rows"] == len(expected)
            assert schema["sha256"] == hashlib.sha256(raw).hexdigest()
            reports = []
            for quality in (None, "5", "6", "8"):
                rows = [(i, row) for i, row in enumerate(expected, 2) if quality is None or row["quality"] == quality]
                for op, col in (
                    ("count", None),
                    ("sum", "quality"),
                    ("min", "alcohol"),
                    ("max", "alcohol"),
                    ("avg", "alcohol"),
                ):
                    filters = [{"column": "quality", "value": quality}] if quality is not None else []
                    request = {"operation": op, "column": col, "filters": filters}
                    response = client.post(endpoint + ":query", json=request)
                    assert response.is_success, response.text
                    result = response.json()["data"]
                    nums = [Decimal(row[col]) for _, row in rows] if col else []
                    if op == "count":
                        want = Decimal(len(rows))
                    elif op == "sum":
                        want = sum(nums)
                    elif op == "avg":
                        with localcontext() as ctx:
                            ctx.prec = 120
                            want = sum(nums) / len(nums)
                    elif op == "min":
                        want = min(nums)
                    else:
                        want = max(nums)
                    assert Decimal(result["value"]) == want
                    assert result["record_numbers"] == [i for i, _ in rows]
                    reports.append({"query": request, "value": result["value"], "rows": result["matched_rows"]})
            for quality in ("5", "6", "7"):
                rows = [(i, row) for i, row in enumerate(expected, 2) if row["quality"] == quality]
                for lower, upper in (("9", "10"), ("10", "12"), ("12", "15")):
                    selected = [
                        (i, row) for i, row in rows if Decimal(lower) <= Decimal(row["alcohol"]) < Decimal(upper)
                    ]
                    request = {
                        "operation": "count",
                        "filters": [
                            {"column": "quality", "value": quality},
                            {"column": "alcohol", "op": "gte", "value": lower},
                            {"column": "alcohol", "op": "lt", "value": upper},
                        ],
                    }
                    response = client.post(endpoint + ":query", json=request)
                    assert response.is_success, response.text
                    result = response.json()["data"]
                    assert int(result["value"]) == len(selected)
                    assert result["record_numbers"] == [i for i, _ in selected]
                    reports.append({"query": request, "value": result["value"], "rows": result["matched_rows"]})
            for operation in ("count", "sum", "avg", "min", "max"):
                request = {"operation": operation, "column": "alcohol", "group_by": "quality"}
                response = client.post(endpoint + ":query", json=request)
                assert response.is_success, response.text
                result = response.json()["data"]
                for group in result["groups"]:
                    matched = [
                        (i, Decimal(row["alcohol"]))
                        for i, row in enumerate(expected, 2)
                        if row["quality"] == group["key"]
                    ]
                    nums = [v for _, v in matched]
                    with localcontext() as ctx:
                        ctx.prec = 120
                        want = {
                            "count": Decimal(len(nums)),
                            "sum": sum(nums),
                            "avg": sum(nums) / len(nums),
                            "min": min(nums),
                            "max": max(nums),
                        }[operation]
                    assert Decimal(group["value"]) == want
                    assert group["record_numbers"] == [i for i, _ in matched]
                reports.append({"query": request, "groups": len(result["groups"])})
            print(json.dumps({"sha256": schema["sha256"], "source_rows": schema["rows"], "queries": reports}))
    finally:
        app.state.db.engine.dispose()


def test_multiple_filters_numeric_ranges_and_blank_values():
    cols, rows = read(b"item,amount,note\na,0.1,\na,0.2,ok\nb,99,\na,0.3,\n", True)
    query = Query.model_validate(
        {
            "operation": "sum",
            "column": "amount",
            "filters": [
                {"column": "item", "value": "a"},
                {"column": "amount", "op": "gte", "value": "0.2"},
                {"column": "note", "op": "empty"},
            ],
        }
    )
    result = execute(cols, rows, query)
    assert result["value"] == "0.3" and result["record_numbers"] == [5]
    with pytest.raises(ValueError):
        execute(cols, rows, Query.model_validate({"filters": [{"column": "amount", "op": "lt", "value": "bad"}]}))


def test_exact_sum_preserves_small_term_after_large_cancellation():
    data = b"amount\n1e50\n1.1234567890123456789012345678901234567890123456789e-50\n-1e50\n"
    columns, rows = read(data, True)
    expected = Decimal("1.1234567890123456789012345678901234567890123456789e-50")
    result = execute(columns, rows, Query(operation="sum", column="amount"))
    assert Decimal(result["value"]) == expected
    result = execute(columns, rows, Query(operation="avg", column="amount"))
    with localcontext() as context:
        context.prec = 120
        assert Decimal(result["value"]) == expected / 3


def test_grouped_counts_sums_and_provenance():
    cols, rows = read(b"item,amount\na,0.1\nb,0.2\na,0.3\n,0.5\n", True)
    result = execute(cols, rows, Query(operation="sum", column="amount", group_by="item"))
    assert result["value"] == "1.1"
    assert [(g["key"], g["value"], g["record_numbers"]) for g in result["groups"]] == [
        ("", "0.5", [5]),
        ("a", "0.4", [2, 4]),
        ("b", "0.2", [3]),
    ]
