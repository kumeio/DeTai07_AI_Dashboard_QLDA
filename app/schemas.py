"""Pydantic v2 schemas cho API nền tảng Giai đoạn 1."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: str
    department: str
    is_active: bool


class ProgressLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    report_date: date
    reported_pct: float
    reported_qty: float
    weather_note: str | None = None
    issue_note: str | None = None
    source_type: str
    source_ref: str | None = None
    created_at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    work_item_id: int
    code: str
    name: str
    assignee_name: str
    planned_start: date
    planned_end: date
    actual_start: date | None = None
    actual_end: date | None = None
    weight_pct: float
    actual_progress_pct: float
    planned_qty: float
    actual_qty: float
    unit: str
    planned_cost_vnd: float
    actual_cost_vnd: float
    predecessor_task_id: int | None = None
    status: str
    blocked_since: date | None = None
    issue_note: str | None = None


class WorkItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    code: str
    name: str
    weight_pct: float
    sort_order: int
    tasks: list[TaskOut] = []


class ProjectSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    location: str
    client_code: str
    planned_start: date
    planned_end: date
    budget_vnd: float
    status: str
    work_item_count: int = 0
    task_count: int = 0


class ProjectDetailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    location: str
    client_code: str
    planned_start: date
    planned_end: date
    budget_vnd: float
    status: str
    description: str | None = None
    work_items: list[WorkItemOut] = []


class HealthOut(BaseModel):
    status: str
    app_name: str
    database_dialect: str
    database_ready: bool
    ai_provider: str
    ollama_base_url: str
    ollama_model: str
    ollama_reachable: bool
    offline_fallback_enabled: bool
    default_as_of_date: date
