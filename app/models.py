"""Mô hình CSDL 9 bảng chuẩn hóa cho hệ thống quản lý & chẩn đoán tiến độ dự án xây dựng."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Trả về thời điểm UTC hiện tại (timezone-aware)."""
    return datetime.now(timezone.utc)


class User(Base):
    """Bảng 1: Người dùng và phân quyền (ADMIN, MANAGER, ENGINEER, VIEWER)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="ENGINEER")
    department: Mapped[str] = mapped_column(String(128), nullable=False, default="Phòng Kỹ thuật")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'MANAGER', 'ENGINEER', 'VIEWER')",
            name="ck_users_role",
        ),
    )


class Project(Base):
    """Bảng 2: Danh mục Dự án xây dựng."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    client_code: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="Mã chủ đầu tư đã ẩn danh theo quy định bảo mật"
    )
    planned_start: Mapped[date] = mapped_column(Date, nullable=False)
    planned_end: Mapped[date] = mapped_column(Date, nullable=False)
    budget_vnd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    work_items: Mapped[list[WorkItem]] = relationship(
        "WorkItem",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="WorkItem.sort_order",
    )
    diagnostic_runs: Mapped[list[DiagnosticRun]] = relationship(
        "DiagnosticRun",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="DiagnosticRun.created_at.desc()",
    )

    __table_args__ = (
        CheckConstraint("planned_end >= planned_start", name="ck_projects_dates"),
        CheckConstraint("budget_vnd >= 0", name="ck_projects_budget"),
        CheckConstraint(
            "status IN ('PLANNING', 'ACTIVE', 'DELAYED', 'COMPLETED')",
            name="ck_projects_status",
        ),
    )


class WorkItem(Base):
    """Bảng 3: Hạng mục công trình (WBS cấp 1 thuộc Dự án)."""

    __tablename__ = "work_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    weight_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    project: Mapped[Project] = relationship("Project", back_populates="work_items")
    tasks: Mapped[list[Task]] = relationship(
        "Task",
        back_populates="work_item",
        cascade="all, delete-orphan",
        order_by="Task.code",
    )

    __table_args__ = (
        UniqueConstraint("project_id", "code", name="uq_work_items_project_code"),
        CheckConstraint("weight_pct > 0 AND weight_pct <= 100", name="ck_work_items_weight"),
    )


class Task(Base):
    """Bảng 4: Công việc chi tiết (WBS cấp 2 thuộc Hạng mục)."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    assignee_name: Mapped[str] = mapped_column(String(128), nullable=False)
    planned_start: Mapped[date] = mapped_column(Date, nullable=False)
    planned_end: Mapped[date] = mapped_column(Date, nullable=False)
    actual_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    weight_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    actual_progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    planned_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    actual_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="%")
    planned_cost_vnd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    actual_cost_vnd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    predecessor_task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_STARTED")
    blocked_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    issue_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    work_item: Mapped[WorkItem] = relationship("WorkItem", back_populates="tasks")
    predecessor: Mapped[Task | None] = relationship(
        "Task", remote_side=[id], foreign_keys=[predecessor_task_id]
    )
    progress_logs: Mapped[list[ProgressLog]] = relationship(
        "ProgressLog",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="ProgressLog.report_date",
    )

    __table_args__ = (
        CheckConstraint("planned_end >= planned_start", name="ck_tasks_planned_dates"),
        CheckConstraint(
            "actual_progress_pct >= 0 AND actual_progress_pct <= 100",
            name="ck_tasks_progress_range",
        ),
        CheckConstraint("weight_pct > 0 AND weight_pct <= 100", name="ck_tasks_weight"),
        CheckConstraint(
            "status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'BLOCKED')",
            name="ck_tasks_status",
        ),
    )


class ProgressLog(Base):
    """Bảng 5: Nhật ký cập nhật tiến độ theo ngày/tuần (truy vết nguồn dữ liệu)."""

    __tablename__ = "progress_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    reported_pct: Mapped[float] = mapped_column(Float, nullable=False)
    reported_qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    weather_note: Mapped[str | None] = mapped_column(String(128), nullable=True)
    issue_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="WEB")
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    task: Mapped[Task] = relationship("Task", back_populates="progress_logs")

    __table_args__ = (
        CheckConstraint("reported_pct >= 0 AND reported_pct <= 100", name="ck_logs_pct"),
        CheckConstraint(
            "source_type IN ('WEB', 'EXCEL_IMPORT', 'SEED')",
            name="ck_logs_source_type",
        ),
        Index("ix_progress_logs_task_date", "task_id", "report_date"),
    )


class DiagnosticRun(Base):
    """Bảng 6: Phiên chạy chẩn đoán tiến độ dự án (lưu snapshot & chỉ số tổng hợp)."""

    __tablename__ = "diagnostic_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_pct: Mapped[float] = mapped_column(Float, nullable=False)
    actual_pct: Mapped[float] = mapped_column(Float, nullable=False)
    schedule_variance_pct: Mapped[float] = mapped_column(Float, nullable=False)
    spi: Mapped[float] = mapped_column(Float, nullable=False)
    health_score: Mapped[float] = mapped_column(Float, nullable=False)
    data_quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    critical_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    high_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    medium_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    info_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    project: Mapped[Project] = relationship("Project", back_populates="diagnostic_runs")
    alerts: Mapped[list[DiagnosticAlert]] = relationship(
        "DiagnosticAlert",
        back_populates="run",
        cascade="all, delete-orphan",
    )
    ai_reports: Mapped[list[AIReport]] = relationship(
        "AIReport",
        back_populates="run",
        cascade="all, delete-orphan",
    )


class DiagnosticAlert(Base):
    """Bảng 7: Chi tiết cảnh báo xác định (DQ01–DQ08 & R01–R10) kèm bằng chứng JSON."""

    __tablename__ = "diagnostic_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("diagnostic_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    entity_code: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False)
    threshold_value: Mapped[str] = mapped_column(String(64), nullable=False)
    actual_value: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    ack_status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    ack_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    run: Mapped[DiagnosticRun] = relationship("DiagnosticRun", back_populates="alerts")

    __table_args__ = (
        CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'INFO')",
            name="ck_alerts_severity",
        ),
        CheckConstraint(
            "entity_type IN ('PROJECT', 'WORK_ITEM', 'TASK')",
            name="ck_alerts_entity_type",
        ),
        CheckConstraint(
            "ack_status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')",
            name="ck_alerts_ack_status",
        ),
    )


class AIReport(Base):
    """Bảng 8: Báo cáo tóm tắt AI (Ollama / Offline) kèm hậu kiểm số liệu & phê duyệt quản lý."""

    __tablename__ = "ai_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("diagnostic_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="OLLAMA")
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    input_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    redaction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_md: Mapped[str] = mapped_column(Text, nullable=False)
    attention_points_json: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[str] = mapped_column(Text, nullable=False)
    fact_check_status: Mapped[str] = mapped_column(String(32), nullable=False, default="VERIFIED")
    fact_check_details_json: Mapped[str] = mapped_column(Text, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manager_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    run: Mapped[DiagnosticRun] = relationship("DiagnosticRun", back_populates="ai_reports")

    __table_args__ = (
        CheckConstraint(
            "fact_check_status IN ('VERIFIED', 'NEEDS_REVIEW', 'FAILED')",
            name="ck_ai_fact_check",
        ),
        CheckConstraint(
            "approval_status IN ('DRAFT', 'APPROVED', 'REJECTED')",
            name="ck_ai_approval",
        ),
    )


class AuditLog(Base):
    """Bảng 9: Nhật ký kiểm toán nguồn dữ liệu, thao tác import, chẩn đoán và phê duyệt AI."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
