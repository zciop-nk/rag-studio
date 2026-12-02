"""09a-2: DB 원자적 예약·정산(동일 SQLite/Postgres fixture), 실패 시 유료 호출 차단."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import httpx
import pytest
from sqlalchemy import func, select

from rag_studio.application import budget
from rag_studio.domain.providers import Provider
from rag_studio.errors import DomainError
from rag_studio.runtime import llm
from rag_studio.storage.db import AppSetting, BudgetReservation, Database, Project, UsageRecord

P = Provider(id="ext", kind="openai_compat", base_url="https://api.example.com", api_key_env="RS_TEST_KEY")
PRICE = {
    "provider_kind": "openai_compat",
    "model": "m",
    "input_per_1k": 1.0,
    "output_per_1k": 10.0,
    "updated_at": "2026-12-02",
}


@pytest.fixture
def db(migrated_url: str):
    d = Database(migrated_url)
    with d.session() as s:
        s.add_all(
            [
                Project(id="a", name="A", budget_limit=10),
                Project(id="b", name="B", budget_limit=10),
                AppSetting(section="budget", value={"app_limit": 10}),
                AppSetting(section="security", value={"external_transfer": "ask"}),
                AppSetting(section="providers", value={"items": [P.model_dump()]}),
                AppSetting(section="pricing", value={"items": [PRICE]}),
            ]
        )
    yield d
    d.engine.dispose()


def test_two_projects_cannot_reserve_same_app_budget(db: Database):
    # 6원 이상인 예약 두 건은 동시에 허용될 수 없다. 별도 세션·연결을 사용한다.
    start = Barrier(2)

    def attempt(pid: str) -> str:
        with db.session() as s:
            start.wait(timeout=10)
            try:
                rid, _ = budget.reserve(s, pid, P, "m", "q", 600, True)
                return rid
            except DomainError as e:
                return e.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(attempt, "a"), pool.submit(attempt, "b")
        outcomes = [a.result(timeout=20), b.result(timeout=20)]
    assert outcomes.count("BUDGET_EXCEEDED") == 1
    rid = next(x for x in outcomes if x != "BUDGET_EXCEEDED")
    with db.session() as s:
        assert budget.reserved_total(s) == pytest.approx(6.001)
        assert budget.settle(s, rid, 100, 100) == pytest.approx(1.1)
        assert budget.settle(s, rid, 200, 200) == pytest.approx(1.1)
        assert budget.reserved_total(s) == 0
        assert budget.month_spend(s) == pytest.approx(1.1)
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(UsageRecord)) == 1


def test_reservation_survives_caller_rollback_and_uses_frozen_price(db: Database):
    rid: str | None = None
    with pytest.raises(RuntimeError), db.session() as s:
        rid, _ = budget.reserve(s, "a", P, "m", "q", 600, True)
        raise RuntimeError("호출자 Run 저장 실패")
    assert rid is not None
    with db.session() as s:
        p = s.get(AppSetting, "pricing")
        assert p is not None
        p.value = {"items": [PRICE | {"output_per_1k": 20.0}]}
    with db.session() as s:
        assert budget.settle(s, rid, 100, 100) == pytest.approx(1.1)
        row = s.get(BudgetReservation, rid)
        assert row is not None and row.state == "settled"


def test_unknown_usage_holds_reservation_and_blocks_new_paid_call(db: Database, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RS_TEST_KEY", "test-only")  # check-secrets: allow
    calls = 0

    def response(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    messages = [{"role": "user", "content": "q"}]
    transport = httpx.MockTransport(response)
    with db.session() as s:
        _, cost, info = budget.call(s, "a", P, "m", messages, 600, True, transport=transport)
        assert cost is None and info["cost_status"] == "unknown"
    with db.session() as s:
        assert budget.unresolved_count(s) == 1 and budget.reserved_total(s) == pytest.approx(6.001)
        with pytest.raises(DomainError) as err:
            budget.call(s, "b", P, "m", messages, 1, True, transport=transport)
        assert err.value.code == "BUDGET_RECONCILIATION_REQUIRED" and calls == 1


def test_network_does_not_hold_reservation_lock(db: Database, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RS_TEST_KEY", "test-only")  # check-secrets: allow
    entered, release = Event(), Event()

    def response(req: httpx.Request) -> httpx.Response:
        entered.set()
        assert release.wait(timeout=15)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 10}},
        )

    def call() -> float | None:
        with db.session() as s:
            return budget.call(
                s,
                "a",
                P,
                "m",
                [{"role": "user", "content": "q"}],
                600,
                True,
                transport=httpx.MockTransport(response),
            )[1]

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(call)
        try:
            assert entered.wait(timeout=10)
            with db.session() as s, pytest.raises(DomainError) as err:
                budget.reserve(s, "b", P, "m", "q", 600, True)
            assert err.value.code == "BUDGET_EXCEEDED"
        finally:
            release.set()
        assert future.result(timeout=20) == pytest.approx(0.11)


def test_missing_key_releases_unsent_reservation(db: Database, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("RS_TEST_KEY", raising=False)
    with db.session() as s, pytest.raises(llm.LLMError) as err:
        budget.call(s, "a", P, "m", [{"role": "user", "content": "q"}], 600, True)
    assert err.value.code == "API_KEY_MISSING"
    with db.session() as s:
        assert budget.reserved_total(s) == 0
        assert budget.unresolved_count(s) == 0
        assert s.scalar(select(func.count()).select_from(UsageRecord)) == 0


def test_deadline_after_reserve_releases_only_unsent_call(db: Database, monkeypatch: pytest.MonkeyPatch):
    ticks = iter([0.0, 2.0])
    monkeypatch.setattr(llm, "monotonic", lambda: next(ticks))
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        raise AssertionError("마감 후 호출 금지")

    with db.session() as s, pytest.raises(llm.LLMError) as err:
        budget.call(
            s,
            "a",
            P,
            "m",
            [{"role": "user", "content": "q"}],
            600,
            True,
            deadline=1.0,
            transport=httpx.MockTransport(handler),
        )
    assert err.value.code == "LLM_TIMEOUT" and calls == []
    with db.session() as s:
        row = s.scalars(select(BudgetReservation)).one()
        assert row.state == "released" and budget.reserved_total(s) == 0
        assert s.scalar(select(func.count()).select_from(UsageRecord)) == 0


def test_late_paid_reply_is_settled_before_timeout(db: Database, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RS_TEST_KEY", "test-only")  # check-secrets: allow
    now = [0.0]
    monkeypatch.setattr(llm, "monotonic", lambda: now[0])

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.extensions["timeout"]["read"] == 1.0
        now[0] = 2.0
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100},
            },
        )

    with db.session() as s, pytest.raises(llm.LLMError) as err:
        budget.call(
            s,
            "a",
            P,
            "m",
            [{"role": "user", "content": "q"}],
            600,
            True,
            deadline=1.0,
            transport=httpx.MockTransport(handler),
        )
    assert err.value.code == "LLM_TIMEOUT"
    with db.session() as s:
        row = s.scalars(select(BudgetReservation)).one()
        assert row.state == "settled" and budget.reserved_total(s) == 0
        assert budget.month_spend(s) == pytest.approx(1.1)
