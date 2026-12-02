"""템플릿 라이브러리 계약. 저장·적용은 명시적이며 기존 활성 버전은 바꾸지 않는다."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..application import templates as svc
from .deps import db_session

router = APIRouter(prefix="/api/v1", tags=["templates"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class NamePurpose(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(default="", max_length=400)


class TemplateImport(NamePurpose):
    schema_version: Literal[1] = 1
    spec: dict[str, Any]


class TemplateSave(NamePurpose):
    version_id: str


class DefaultRequest(BaseModel):
    template_id: str


class ApplyRequest(BaseModel):
    project_id: str
    etag: int = Field(ge=1)
    confirm: Literal[True]


@router.get("/templates")
def list_templates(s: DB) -> dict[str, Any]:
    return {"data": svc.list_templates(s)}


@router.get("/templates/default")
def get_default(s: DB) -> dict[str, Any]:
    return {"data": {"template_id": svc.default_id(s)}}


@router.patch("/templates/default")
def set_default(s: DB, body: DefaultRequest) -> dict[str, Any]:
    result = svc.set_default(s, body.template_id)
    return {"data": {"template_id": result["id"]}}


@router.post("/templates:import", status_code=201)
def import_template(s: DB, body: TemplateImport) -> dict[str, Any]:
    return {"data": svc.create(s, body.name, body.purpose, body.spec)}


@router.post("/projects/{pid}/templates", status_code=201)
def save_template(pid: str, body: TemplateSave, s: DB) -> dict[str, Any]:
    return {"data": svc.from_version(s, pid, body.version_id, body.name, body.purpose)}


@router.get("/templates/{tid}")
def detail(tid: str, s: DB) -> dict[str, Any]:
    return {"data": svc.get(s, tid)}


@router.get("/templates/{tid}/export")
def export(tid: str, s: DB) -> dict[str, Any]:
    t = svc.get(s, tid)
    return {"data": {"schema_version": 1, "name": t["name"], "purpose": t["purpose"], "spec": t["spec"]}}


@router.post("/templates/{tid}:apply")
def apply(tid: str, body: ApplyRequest, s: DB) -> dict[str, Any]:
    return {"data": svc.apply(s, tid, body.project_id, body.etag)}
