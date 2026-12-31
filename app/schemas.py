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
    gemini_configured: bool = False
    gemini_model: str = ""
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


# --- Schemas Giai đoạn 3: CRUD Nghiệp vụ, Nhật ký Tiến độ, Kiểm toán & Excel ---

ProjectStatusLiteral = Literal["PLANNING", "ACTIVE", "DELAYED", "COMPLETED"]
TaskStatusLiteral = Literal["NOT_STARTED", "IN_PROGRESS", "COMPLETED", "BLOCKED"]


class ProjectCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=255)
    location: str = Field(..., min_length=2, max_length=255)
    client_code: str = Field(..., min_length=2, max_length=64)
    planned_start: date
    planned_end: date
    budget_vnd: float = Field(default=0.0, ge=0.0)
    status: ProjectStatusLiteral = "ACTIVE"
    description: str | None = None
    user_id: int | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    location: str | None = Field(default=None, min_length=2, max_length=255)
    client_code: str | None = Field(default=None, min_length=2, max_length=64)
    planned_start: date | None = None
    planned_end: date | None = None
    budget_vnd: float | None = Field(default=None, ge=0.0)
    status: ProjectStatusLiteral | None = None
    description: str | None = None
    user_id: int | None = None


class WorkItemCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=255)
    weight_pct: float = Field(..., gt=0.0, le=100.0)
    sort_order: int = 1
    user_id: int | None = None


class WorkItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    weight_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    sort_order: int | None = None
    user_id: int | None = None


class TaskCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=255)
    assignee_name: str = Field(..., min_length=2, max_length=128)
    planned_start: date
    planned_end: date
    actual_start: date | None = None
    actual_end: date | None = None
    weight_pct: float = Field(default=10.0, gt=0.0, le=100.0)
    actual_progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    planned_qty: float = 0.0
    actual_qty: float = 0.0
    unit: str = "%"
    planned_cost_vnd: float = 0.0
    actual_cost_vnd: float = 0.0
    predecessor_task_id: int | None = None
    status: TaskStatusLiteral = "NOT_STARTED"
    blocked_since: date | None = None
    issue_note: str | None = None
    user_id: int | None = None


class TaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    assignee_name: str | None = Field(default=None, min_length=2, max_length=128)
    planned_start: date | None = None
    planned_end: date | None = None
    actual_start: date | None = None
    actual_end: date | None = None
    weight_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    actual_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    planned_qty: float | None = None
    actual_qty: float | None = None
    unit: str | None = None
    planned_cost_vnd: float | None = None
    actual_cost_vnd: float | None = None
    predecessor_task_id: int | None = None
    clear_predecessor: bool = False
    status: TaskStatusLiteral | None = None
    blocked_since: date | None = None
    issue_note: str | None = None
    user_id: int | None = None


class ProgressUpdateCreate(BaseModel):
    report_date: date
    reported_pct: float = Field(..., ge=0.0, le=100.0)
    reported_qty: float | None = None
    weather_note: str | None = None
    issue_note: str | None = None
    status: TaskStatusLiteral | None = None
    source_ref: str | None = None
    user_id: int | None = None


class AuditLogOut(BaseModel):
    id: int
    user_id: int | None = None
    action: str
    target_type: str
    target_id: int | None = None
    detail: dict[str, Any] = {}
    created_at: datetime


class ExcelImportResultOut(BaseModel):
    imported: bool
    dry_run: bool
    project_id: int
    project_code: str
    filename: str
    report_date: date
    total_rows: int
    created_work_items: int
    created_tasks: int
    updated_tasks: int
    logs_created: int
    dq_report: ImportValidationOut


# --- Schemas Giai đoạn 4: Tích hợp Ollama, Hậu kiểm Chống Ảo giác & Phê duyệt AI ---


class AIStatusOut(BaseModel):
    provider: str
    gemini_configured: bool = False
    gemini_model: str = ""
    ollama_base_url: str
    configured_model: str
    service_online: bool
    available_models: list[str] = []
    offline_fallback_enabled: bool
    prompt_version: str


class AIReportGenerateRequest(BaseModel):
    mode: Literal["auto", "gemini", "ollama", "offline"] = "auto"
    model_name: str | None = None
    as_of_date: date | None = None
    user_id: int | None = None


class AIAttentionPointOut(BaseModel):
    priority: str
    title: str
    detail: str
    action: str
    entity_code: str | None = None
    rule_code: str | None = None


class AICitationOut(BaseModel):
    entity_type: str
    entity_code: str
    rule_code: str
    metric_evidence: str


class AIReportSummaryOut(BaseModel):
    id: int
    run_id: int
    project_id: int
    as_of_date: date
    provider: str
    model_name: str
    prompt_version: str
    redaction_count: int
    fact_check_status: str
    approval_status: str
    approved_by: int | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    manager_comment: str | None = None
    created_at: datetime


class AIReportDetailOut(AIReportSummaryOut):
    summary_md: str
    attention_points: list[AIAttentionPointOut] = []
    citations: list[AICitationOut] = []
    fact_check_details: dict[str, Any] = {}
    input_snapshot: dict[str, Any] = {}


class AIReportReviewRequest(BaseModel):
    approval_status: Literal["APPROVED", "REJECTED"]
    reviewer_user_id: int
    manager_comment: str | None = None
    override_failed_fact_check: bool = False


# --- Schemas Giai đoạn 5: Dashboard Quản trị (Portfolio, S-Curve, Gantt, Workload) ---


class PortfolioProjectCardOut(BaseModel):
    id: int
    code: str
    name: str
    location: str
    client_code: str
    status: str
    planned_start: date
    planned_end: date
    budget_vnd: float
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
    total_alerts: int


class PortfolioOverviewOut(BaseModel):
    as_of_date: date
    project_count: int
    healthy_count: int
    warning_count: int
    critical_count: int
    total_budget_vnd: float
    total_alerts: int
    projects: list[PortfolioProjectCardOut] = []


class SCurvePointOut(BaseModel):
    date: date
    label: str
    planned_pct: float
    actual_pct: float | None = None


class GanttTaskOut(BaseModel):
    id: int
    code: str
    name: str
    work_item_code: str
    assignee_name: str
    status: str
    weight_pct: float
    planned_start: date
    planned_end: date
    actual_start: date | None = None
    actual_end: date | None = None
    planned_pct: float
    actual_pct: float
    sv_pct: float
    spi: float
    is_overdue: bool
    overdue_days: int
    predecessor_code: str | None = None
    triggered_rules: list[str] = []
    issue_note: str | None = None


class AssigneeWorkloadOut(BaseModel):
    assignee_name: str
    total_tasks: int
    completed_tasks: int
    in_progress_tasks: int
    delayed_or_blocked_tasks: int
    avg_actual_pct: float


class DashboardAlertItemOut(BaseModel):
    alert_id: int | None = None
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
    ack_status: str = "OPEN"
    ack_note: str | None = None


class TaskStatusBreakdownOut(BaseModel):
    total_tasks: int
    on_track_count: int
    delayed_count: int
    stale_unupdated_count: int
    completed_count: int
    not_started_count: int
    upcoming_milestones_count: int


class UpcomingMilestoneOut(BaseModel):
    task_id: int
    code: str
    name: str
    work_item_code: str
    assignee_name: str
    planned_end: date
    days_remaining: int
    planned_pct: float
    actual_pct: float
    status: str
    triggered_rules: list[str] = []


class ProjectDashboardOut(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    location: str
    client_code: str
    planned_start: date
    planned_end: date
    budget_vnd: float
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
    rule_counts: dict[str, int] = {}
    latest_run_id: int | None = None
    latest_ai_report: AIReportDetailOut | None = None
    s_curve: list[SCurvePointOut] = []
    work_items: list[dict[str, Any]] = []
    gantt_tasks: list[GanttTaskOut] = []
    assignee_workload: list[AssigneeWorkloadOut] = []
    alerts: list[DashboardAlertItemOut] = []
    task_status_breakdown: TaskStatusBreakdownOut
    upcoming_milestones: list[UpcomingMilestoneOut] = []




