"""도메인 오류 → API 오류 응답 {error:{code,message,stage,retryable,request_id}} (PLAN PART 11 '오류·이벤트')."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status_code = 400

    def __init__(
        self,
        code: str,
        message: str,
        *,
        stage: str | None = None,
        retryable: bool = False,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.stage = stage
        self.retryable = retryable
        self.details = details
        if status_code is not None:
            self.status_code = status_code


class NotFoundError(DomainError):
    """없거나 다른 프로젝트의 리소스 — 존재 여부를 드러내지 않고 404."""

    def __init__(self, what: str = "리소스") -> None:
        super().__init__("NOT_FOUND", f"{what}를 찾을 수 없어요", status_code=404)
