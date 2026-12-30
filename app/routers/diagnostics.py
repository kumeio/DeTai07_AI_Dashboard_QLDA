"""Router API cho Hệ thống Chẩn đoán Tiến độ & Kiểm định Dữ liệu (Giai đoạn 2)."""

from __future__ import annotations

import json
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import AuditLog, DiagnosticAlert, DiagnosticRun, Project
from app.schemas import (
    AlertAckUpdate,
    DiagnosticAlertOut,
    DiagnosticRunDetailOut,
    DiagnosticRunRequest,
    DiagnosticRunSummaryOut,
    ImportValidationOut,
    ImportValidationRequest,
    RedactionPreviewOut,
    RedactionPreviewRequest,
)
from app.services.data_quality import redact_pii_text, validate_import_rows
from app.services.rule_engine import compute_health_score, run_and_persist_diagnostics

router = APIRouter(prefix="/api", tags=["Chẩn đoán & Kiểm định"])


def _serialize_alert(alert: DiagnosticAlert) -> DiagnosticAlertOut:
    try:
        evidence = json.loads(alert.evidence_json) if alert.evidence_json else {}
    except json.JSONDecodeError:
        evidence = {}
    return DiagnosticAlertOut(
        id=alert.id,
        run_id=alert.run_id,
        rule_code=alert.rule_code,
        severity=alert.severity,
        entity_type=alert.entity_type,
        entity_id=alert.entity_id,
        entity_code=alert.entity_code,
        metric_name=alert.metric_name,
        threshold_value=alert.threshold_value,
        actual_value=alert.actual_value,
        message=alert.message,
        recommendation=alert.recommendation,
        evidence=evidence,
        ack_status=alert.ack_status,
        ack_note=alert.ack_note,
        created_at=alert.created_at,
    )


def _extract_health_status(run: DiagnosticRun, summary: dict) -> str:
    if "health_status" in summary:
        return str(summary["health_status"])
    _, band = compute_health_score(
        sv_pct=run.schedule_variance_pct,
        critical_count=run.critical_count,
        high_count=run.high_count,
        data_quality_score=run.data_quality_score,
    )
    return band


def _serialize_run_summary(run: DiagnosticRun) -> DiagnosticRunSummaryOut:
    try:
        summary = json.loads(run.summary_json) if run.summary_json else {}
    except json.JSONDecodeError:
        summary = {}
    total_alerts = run.critical_count + run.high_count + run.medium_count + run.info_count
    return DiagnosticRunSummaryOut(
        id=run.id,
        project_id=run.project_id,
        as_of_date=run.as_of_date,
        planned_pct=run.planned_pct,
        actual_pct=run.actual_pct,
        schedule_variance_pct=run.schedule_variance_pct,
        spi=run.spi,
        health_score=run.health_score,
        health_status=_extract_health_status(run, summary),
        data_quality_score=run.data_quality_score,
        critical_count=run.critical_count,
        high_count=run.high_count,
        medium_count=run.medium_count,
        info_count=run.info_count,
        total_alerts=total_alerts,
        snapshot_hash=run.snapshot_hash,
        created_by=run.created_by,
        created_at=run.created_at,
    )


def _serialize_run_detail(
    run: DiagnosticRun,
    severity: str | None = None,
    rule_code: str | None = None,
    ack_status: str | None = None,
) -> DiagnosticRunDetailOut:
    try:
        summary = json.loads(run.summary_json) if run.summary_json else {}
    except json.JSONDecodeError:
        summary = {}

    alerts = list(run.alerts)
    if severity:
        alerts = [a for a in alerts if a.severity == severity.upper()]
    if rule_code:
        alerts = [a for a in alerts if a.rule_code == rule_code.upper()]
    if ack_status:
        alerts = [a for a in alerts if a.ack_status == ack_status.upper()]

    base = _serialize_run_summary(run)
    return DiagnosticRunDetailOut(
        **base.model_dump(),
        rule_counts=summary.get("rule_counts", {}),
        work_item_metrics=summary.get("work_item_metrics", []),
        task_metrics=summary.get("task_metrics", []),
        alerts=[_serialize_alert(a) for a in alerts],
    )


@router.post(
    "/projects/{project_id}/diagnostics/run",
    response_model=DiagnosticRunDetailOut,
    summary="Chạy chẩn đoán tiến độ & chất lượng dữ liệu dự án (DQ01–DQ08 + R01–R10)",
)
def trigger_project_diagnostics(
    project_id: int,
    payload: DiagnosticRunRequest | None = None,
    db: Session = Depends(get_db),
) -> DiagnosticRunDetailOut:
    """Chạy động cơ chẩn đoán xác định và lưu snapshot bất biến vào CSDL."""
    req = payload or DiagnosticRunRequest()
    exists = db.query(Project.id).filter(Project.id == project_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    run = run_and_persist_diagnostics(
        db=db,
        project_id=project_id,
        as_of_date=req.as_of_date,
        user_id=req.user_id,
    )
    return _serialize_run_detail(run)


@router.get(
    "/projects/{project_id}/diagnostics/runs",
    response_model=list[DiagnosticRunSummaryOut],
    summary="Liệt kê lịch sử các phiên chạy chẩn đoán của dự án",
)
def list_project_diagnostic_runs(
    project_id: int,
    db: Session = Depends(get_db),
) -> list[DiagnosticRunSummaryOut]:
    exists = db.query(Project.id).filter(Project.id == project_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    runs = (
        db.query(DiagnosticRun)
        .filter(DiagnosticRun.project_id == project_id)
        .order_by(DiagnosticRun.id.desc())
        .all()
    )
    return [_serialize_run_summary(r) for r in runs]


@router.get(
    "/projects/{project_id}/diagnostics/latest",
    response_model=DiagnosticRunDetailOut,
    summary="Xem kết quả phiên chẩn đoán gần nhất của dự án",
)
def get_latest_project_diagnostic_run(
    project_id: int,
    db: Session = Depends(get_db),
) -> DiagnosticRunDetailOut:
    run = (
        db.query(DiagnosticRun)
        .options(selectinload(DiagnosticRun.alerts))
        .filter(DiagnosticRun.project_id == project_id)
        .order_by(DiagnosticRun.id.desc())
        .first()
    )
    if not run:
        raise HTTPException(
            status_code=404,
            detail=f"Dự án ID={project_id} chưa có phiên chạy chẩn đoán nào.",
        )
    return _serialize_run_detail(run)


@router.get(
    "/diagnostics/runs/{run_id}",
    response_model=DiagnosticRunDetailOut,
    summary="Xem chi tiết một phiên chẩn đoán kèm bộ lọc cảnh báo",
)
def get_diagnostic_run_detail(
    run_id: int,
    severity: str | None = Query(default=None, description="CRITICAL | HIGH | MEDIUM | INFO"),
    rule_code: str | None = Query(default=None, description="R01..R10 hoặc DQ01..DQ08"),
    ack_status: str | None = Query(default=None, description="OPEN | ACKNOWLEDGED | RESOLVED"),
    db: Session = Depends(get_db),
) -> DiagnosticRunDetailOut:
    run = (
        db.query(DiagnosticRun)
        .options(selectinload(DiagnosticRun.alerts))
        .filter(DiagnosticRun.id == run_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy phiên chẩn đoán ID={run_id}")
    return _serialize_run_detail(
        run,
        severity=severity,
        rule_code=rule_code,
        ack_status=ack_status,
    )


@router.patch(
    "/diagnostics/alerts/{alert_id}/ack",
    response_model=DiagnosticAlertOut,
    summary="Xác nhận tiếp nhận hoặc đánh dấu đã xử lý cảnh báo chẩn đoán",
)
def acknowledge_diagnostic_alert(
    alert_id: int,
    payload: AlertAckUpdate,
    db: Session = Depends(get_db),
) -> DiagnosticAlertOut:
    alert = db.query(DiagnosticAlert).filter(DiagnosticAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy cảnh báo ID={alert_id}")

    prev_status = alert.ack_status
    alert.ack_status = payload.ack_status
    alert.ack_note = payload.ack_note

    db.add(
        AuditLog(
            user_id=payload.user_id,
            action="UPDATE_ALERT_ACK",
            target_type="DIAGNOSTIC_ALERT",
            target_id=alert.id,
            detail_json=json.dumps(
                {
                    "alert_id": alert.id,
                    "rule_code": alert.rule_code,
                    "entity_code": alert.entity_code,
                    "previous_status": prev_status,
                    "new_status": payload.ack_status,
                    "ack_note": payload.ack_note,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()
    db.refresh(alert)
    return _serialize_alert(alert)


@router.post(
    "/diagnostics/redact-preview",
    response_model=RedactionPreviewOut,
    summary="Kiểm tra bộ lọc ẩn danh thông tin nhạy cảm (PII Redactor - DQ08)",
)
def preview_pii_redaction(payload: RedactionPreviewRequest) -> RedactionPreviewOut:
    res = redact_pii_text(payload.text)
    return RedactionPreviewOut(
        original_length=res.original_length,
        redacted_text=res.redacted_text,
        total_redactions=res.total_redactions,
        findings=[asdict(f) for f in res.findings],
    )


@router.post(
    "/diagnostics/validate-rows",
    response_model=ImportValidationOut,
    summary="Kiểm định trước lô dữ liệu công việc theo quy tắc DQ01–DQ08",
)
def preview_import_validation(payload: ImportValidationRequest) -> ImportValidationOut:
    report = validate_import_rows(rows=payload.rows, project_code=payload.project_code)
    return ImportValidationOut(**report.to_dict())
