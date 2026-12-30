"""Pydantic v2 schemas cho API nền tảng & Động cơ Chẩn đoán (Giai đoạn 1–2)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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


# --- Schemas Giai đoạn 2: Chẩn đoán chất lượng dữ liệu & Chẩn đoán tiến độ ---


class DiagnosticRunRequest(BaseModel):
    as_of_date: date | None = Field(
        default=None,
        description="Ngày mốc báo cáo chẩn đoán (mặc định dùng DEFAULT_AS_OF_DATE trong cấu hình).",
    )
    user_id: int | None = Field(default=None, description="ID người thực hiện chạy chẩn đoán.")


class DiagnosticAlertOut(BaseModel):
    id: int
    run_id: int
    rule_code: str
    severity: str
    entity_type: str
    entity_id: int
    entity_code: str
    metric_name: str
    threshold_value: str
    actual_value: str
    message: str
    recommendation: str
    evidence: dict[str, Any] = {}
    ack_status: str
    ack_note: str | None = None
    created_at: datetime


class DiagnosticRunSummaryOut(BaseModel):
    id: int
    project_id: int
    as_of_date: date
    planned_pct: float
    actual_pct: float
    schedule_variance_pct: float
    spi: float
    health_score: float
    health_status: str
    data_quality_score: float
    critical_count: int
    high_count: int
    medium_count: int
    info_count: int
    total_alerts: int
    snapshot_hash: str
    created_by: int | None = None
    created_at: datetime


class DiagnosticRunDetailOut(DiagnosticRunSummaryOut):
    rule_counts: dict[str, int] = {}
    work_item_metrics: list[dict[str, Any]] = []
    task_metrics: list[dict[str, Any]] = []
    alerts: list[DiagnosticAlertOut] = []


class AlertAckUpdate(BaseModel):
    ack_status: Literal["OPEN", "ACKNOWLEDGED", "RESOLVED"]
    ack_note: str | None = None
    user_id: int | None = None


class RedactionPreviewRequest(BaseModel):
    text: str


class RedactionPreviewOut(BaseModel):
    original_length: int
    redacted_text: str
    total_redactions: int
    findings: list[dict[str, Any]]


class ImportValidationRequest(BaseModel):
    project_code: str = "IMPORT"
    rows: list[dict[str, Any]]


class ImportValidationOut(BaseModel):
    passed_gate: bool
    score: float
    blocking_count: int
    warning_count: int
    issues: list[dict[str, Any]]

