import hashlib
import io
import os
import zipfile
from decimal import Decimal, localcontext
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.runtime import structured_csv, structured_xlsx
from rag_studio.settings import Settings


def workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "매출"
    sheet.append(["품목", "금액"])
    sheet.append(["A", 0.1])
    sheet.append([None, None])
    sheet.append(["A", 0.2])
    other = book.create_sheet("다른 시트")
    other.append(["품목", "금액"])
    other.append(["A", 99])
    formula = book.create_sheet("수식")
    formula.append(["금액"])
    formula.append(["=1+2"])
    merged = book.create_sheet("병합")
    merged.append(["품목", "금액"])
    merged.append(["A", 10])
    merged.append([None, 20])
    merged.merge_cells("A2:A3")
    hidden = book.create_sheet("숨김")
    hidden.sheet_state = "hidden"
    hidden.append(["비공개"])
    output = io.BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


def test_xlsx_exact_rows_and_fail_closed():
    raw = workbook()
    sheets, cols, rows = structured_xlsx.read(raw, "매출")
    assert sheets == ["매출", "다른 시트", "수식", "병합"]
    assert cols == ["품목", "금액"] and [row for row, _ in rows] == [2, 4]
    request = structured_csv.Query.model_validate(
        {"operation": "sum", "column": "금액", "filters": [{"column": "품목", "value": "A"}]}
    )
    result = structured_xlsx.execute(raw, "매출", request)
    assert result["value"] == "0.3" and result["value_cells"] == ["B2", "B4"]
    assert result["filter_columns"] == {"품목": "A"}
    assert structured_xlsx.execute(raw, "다른 시트", request)["value"] == "99"
    for invalid in ("숨김", "수식", "병합", "없는 시트"):
        with pytest.raises(ValueError):
            structured_xlsx.read(raw, invalid)


def upload(client: TestClient, app, raw: bytes) -> tuple[str, str]:
    pid = client.post("/api/v1/projects", json={"name": "Excel table"}).json()["data"]["id"]
    base = f"/api/v1/projects/{pid}"
    assert client.post(base + "/sources", files=[("files", ("data.xlsx", raw))]).is_success
    jobs.run_pending(app.state.db, app.state.files)
    doc = client.get(base + "/sources").json()["data"][0]
    rev = doc["current_revision"]
    assert rev["parse_status"] == "parsed"
    return pid, f"/sources/{doc['id']}/revisions/{rev['id']}/xlsx-table"


def test_xlsx_api_provenance_and_isolation(tmp_path: Path, migrated_url: str):
    raw = workbook()
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    try:
        with TestClient(app) as client:
            pid, endpoint = upload(client, app, raw)
            base = f"/api/v1/projects/{pid}" + endpoint
            assert client.get(base).json()["data"]["sheets"] == ["매출", "다른 시트", "수식", "병합"]
            result = client.post(
                base + ":query", params={"sheet": "매출"}, json={"operation": "sum", "column": "금액"}
            ).json()["data"]
            assert result["value"] == "0.3" and result["value_cells"] == ["B2", "B4"]
            assert result["sha256"] == hashlib.sha256(raw).hexdigest()
            assert client.get(base, params={"sheet": "수식"}).status_code == 422
            assert client.get(base, params={"sheet": "병합"}).status_code == 422
            assert (
                client.post(base + ":query", params={"sheet": "병합"}, json={"operation": "count"}).status_code == 422
            )
            other = client.post("/api/v1/projects", json={"name": "other"}).json()["data"]["id"]
            assert client.get(f"/api/v1/projects/{other}" + endpoint).status_code == 404
    finally:
        app.state.db.engine.dispose()


@pytest.mark.skipif(not os.getenv("RS_PUBLIC_XLSX"), reason="public workbook audit is opt-in")
def test_public_xlsx_direct_api(tmp_path: Path, migrated_url: str):
    raw = Path(os.environ["RS_PUBLIC_XLSX"]).read_bytes()
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = ET.fromstring(z.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in si.findall(".//m:t", ns)) for si in shared]
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        expected: list[tuple[int, Decimal, str]] = []
        for row in root.findall(".//m:row", ns):
            row_no = int(row.attrib["r"])
            if row_no == 1:
                continue
            cells = {c.attrib["r"]: c for c in row.findall("m:c", ns)}
            area = cells[f"A{row_no}"].findtext("m:v", namespaces=ns)
            cls = cells[f"Q{row_no}"].findtext("m:v", namespaces=ns)
            assert area is not None and cls is not None
            expected.append((row_no, Decimal(area), strings[int(cls)]))
    assert len(expected) == 13611
    groups = sorted({c for _, _, c in expected})
    assert len(groups) == 7
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    try:
        with TestClient(app) as client:
            pid, endpoint = upload(client, app, raw)
            base = f"/api/v1/projects/{pid}" + endpoint
            params = {"sheet": "Dry_Beans_Dataset"}
            schema = client.get(base, params=params).json()["data"]
            assert schema["rows"] == len(expected) and "Area" in schema["columns"]
            assert schema["sha256"] == hashlib.sha256(raw).hexdigest()
            checks = 0
            for group in [None, *groups]:
                rows = [r for r in expected if group is None or r[2] == group]
                nums = [r[1] for r in rows]
                for operation in ("count", "sum", "avg", "min", "max"):
                    request = {
                        "operation": operation,
                        "column": None if operation == "count" else "Area",
                        "filters": [] if group is None else [{"column": "Class", "value": group}],
                    }
                    response = client.post(base + ":query", params=params, json=request)
                    assert response.is_success, response.text
                    result = response.json()["data"]
                    with localcontext() as ctx:
                        ctx.prec = 120
                        want = {
                            "count": Decimal(len(nums)),
                            "sum": sum(nums),
                            "avg": sum(nums) / len(nums),
                            "min": min(nums),
                            "max": max(nums),
                        }[operation]
                    assert Decimal(result["value"]) == want
                    assert result["record_numbers"] == [r[0] for r in rows]
                    if operation != "count":
                        assert result["value_cells"] == [f"A{r[0]}" for r in rows]
                    checks += 1
            for group in groups:
                selected = [r for r in expected if r[2] == group and Decimal(30000) <= r[1] < Decimal(50000)]
                request = {
                    "operation": "sum",
                    "column": "Area",
                    "filters": [
                        {"column": "Class", "value": group},
                        {"column": "Area", "op": "gte", "value": "30000"},
                        {"column": "Area", "op": "lt", "value": "50000"},
                    ],
                }
                response = client.post(base + ":query", params=params, json=request)
                assert response.is_success, response.text
                result = response.json()["data"]
                assert result["record_numbers"] == [r[0] for r in selected]
                assert result["value_cells"] == [f"A{r[0]}" for r in selected]
                assert (Decimal(result["value"]) if result["value"] is not None else None) == (
                    sum(r[1] for r in selected) if selected else None
                )
                checks += 1
            for operation in ("count", "sum", "avg", "min", "max"):
                request = {"operation": operation, "column": "Area", "group_by": "Class"}
                response = client.post(base + ":query", params=params, json=request)
                assert response.is_success, response.text
                result = response.json()["data"]
                assert len(result["groups"]) == len(groups)
                for group in result["groups"]:
                    matched = [r for r in expected if r[2] == group["key"]]
                    nums = [r[1] for r in matched]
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
                    assert group["record_numbers"] == [r[0] for r in matched]
                    if operation != "count":
                        assert group["value_cells"] == [f"A{r[0]}" for r in matched]
                checks += 1
            print({"source_rows": len(expected), "groups": len(groups), "query_checks": checks})
            # Exercise two-sheet joins on all real public rows. The lookup
            # sheet is derived from independently parsed source class counts,
            # not a claim that UCI published a relational workbook.
            derived = Workbook()
            facts = derived.active
            assert facts is not None
            facts.title = "Beans"
            facts.append(["Class", "Area"])
            dimension = derived.create_sheet("Classes")
            dimension.append(["Class", "ClassCount"])
            for row_no, area, cls in expected:
                assert area == int(area)
                facts.cell(row_no, 1, cls)
                facts.cell(row_no, 2, int(area))
            for cls in groups:
                dimension.append([cls, sum(1 for _, _, c in expected if c == cls)])
            output = io.BytesIO()
            derived.save(output)
            derived.close()
            join_pid, join_endpoint = upload(client, app, output.getvalue())
            join_base = f"/api/v1/projects/{join_pid}" + join_endpoint + ":join"
            join_checks = 0
            for operation in ("count", "sum", "avg", "min", "max"):
                response = client.post(
                    join_base,
                    json={
                        "left_sheet": "Beans",
                        "right_sheet": "Classes",
                        "left_key": "Class",
                        "right_key": "Class",
                        "query": {
                            "operation": operation,
                            "column": "left.Area",
                            "group_by": "right.Class",
                        },
                    },
                )
                assert response.is_success, response.text
                result = response.json()["data"]
                assert result["joined_rows"] == len(expected) and result["unmatched_left_rows"] == 0
                assert len(result["join_pairs"]) == len(expected)
                assert len(result["groups"]) == len(groups)
                for group in result["groups"]:
                    cls = group["key"]
                    selected = [row for row in expected if row[2] == cls]
                    nums = [row[1] for row in selected]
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
                    assert group["record_numbers"] == [row[0] for row in selected]
                    group_cell = {"sheet": "Classes", "cell": f"A{groups.index(cls) + 2}"}
                    assert group["group_cells"] == [group_cell] * len(selected)
                for pair, (row_no, _, cls) in zip(result["join_pairs"], expected, strict=True):
                    assert pair["left_key_cell"] == {"sheet": "Beans", "cell": f"A{row_no}"}
                    assert pair["right_key_cell"] == {"sheet": "Classes", "cell": f"A{groups.index(cls) + 2}"}
                join_checks += 1
            print(
                {"derived_join_rows": len(expected), "derived_lookup_groups": len(groups), "join_checks": join_checks}
            )
    finally:
        app.state.db.engine.dispose()


def test_selected_header_row_preserves_physical_cell_provenance():
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["매출 보고서"])
    sheet.append(["품목", "금액"])
    sheet.append(["A", 10])
    sheet.append(["A", 20])
    sheet.append(["B", 30])
    output = io.BytesIO()
    book.save(output)
    book.close()
    request = structured_csv.Query.model_validate(
        {
            "operation": "sum",
            "column": "금액",
            "filters": [{"column": "품목", "value": "A"}, {"column": "금액", "op": "gte", "value": "20"}],
        }
    )
    result = structured_xlsx.execute(output.getvalue(), sheet.title, request, header_row=2)
    assert result["value"] == "20" and result["value_cells"] == ["B4"]
    assert result["header_row"] == 2


def test_join_exact_keys_grouping_and_both_sheet_provenance():
    request = structured_xlsx.JoinQuery.model_validate(
        {
            "left_sheet": "매출",
            "right_sheet": "다른 시트",
            "left_key": "품목",
            "right_key": "품목",
            "query": {"operation": "sum", "column": "right.금액", "group_by": "left.품목"},
        }
    )
    result = structured_xlsx.execute_join(workbook(), request)
    assert result["value"] == "198"
    assert result["record_numbers"] == [2, 4]
    assert result["joined_rows"] == 2 and result["unmatched_left_rows"] == 0
    assert result["groups"][0]["value"] == "198"
    assert result["value_cells"] == [{"sheet": "다른 시트", "cell": "B2"}] * 2
    assert result["join_pairs"][1]["left_key_cell"] == {"sheet": "매출", "cell": "A4"}
    assert result["join_pairs"][1]["right_key_cell"] == {"sheet": "다른 시트", "cell": "A2"}
    # Reversing the join would multiply rows; fail rather than silently inflate totals.
    reversed_request = request.model_copy(update={"left_sheet": "다른 시트", "right_sheet": "매출"})
    with pytest.raises(ValueError, match="중복"):
        structured_xlsx.execute_join(workbook(), reversed_request)


def test_join_does_not_match_empty_or_missing_keys():
    book = Workbook()
    left = book.active
    assert left is not None
    left.title = "left"
    left.append(["key", "value"])
    left.append(["A", 5])
    left.append(["B", 6])
    left.append([None, 7])
    right = book.create_sheet("right")
    right.append(["key", "value"])
    right.append(["A", 10])
    right.append([None, 99])
    output = io.BytesIO()
    book.save(output)
    book.close()
    request = structured_xlsx.JoinQuery.model_validate(
        {"left_sheet": "left", "right_sheet": "right", "left_key": "key", "right_key": "key", "query": {}}
    )
    result = structured_xlsx.execute_join(output.getvalue(), request)
    assert result["value"] == "1"
    assert result["joined_rows"] == 1 and result["unmatched_left_rows"] == 2
    assert result["record_numbers"] == [2]


def test_join_api_revision_and_project_isolation(tmp_path: Path, migrated_url: str):
    raw = workbook()
    app = create_app(
        Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    try:
        with TestClient(app) as client:
            pid, endpoint = upload(client, app, raw)
            body = {
                "left_sheet": "매출",
                "right_sheet": "다른 시트",
                "left_key": "품목",
                "right_key": "품목",
                "query": {"operation": "sum", "column": "left.금액"},
            }
            response = client.post(f"/api/v1/projects/{pid}" + endpoint + ":join", json=body)
            assert response.is_success, response.text
            result = response.json()["data"]
            assert result["value"] == "0.3"
            assert result["sha256"] == hashlib.sha256(raw).hexdigest()
            other = client.post("/api/v1/projects", json={"name": "other"}).json()["data"]["id"]
            assert client.post(f"/api/v1/projects/{other}" + endpoint + ":join", json=body).status_code == 404
    finally:
        app.state.db.engine.dispose()
