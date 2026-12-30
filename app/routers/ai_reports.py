"""Router API cho Tóm tắt AI nội bộ (Ollama), Đối chiếu nguồn & Phê duyệt Quản lý (Giai đoạn 4)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import AIReport, DiagnosticRun, Project, User
from app.schemas import (
    AIAttentionPointOut,
    AICitationOut,
    AIReportDetailOut,
    AIReportGenerateRequest,
    AIReportReviewRequest,
    AIReportSummaryOut,
    AIStatusOut,
)
from app.services.ai_service import (
    generate_and_persist_ai_report,
    get_ollama_status,
    review_ai_report,
)
from app.services.rule_engine import run_and_persist_diagnostics

router = APIRouter(prefix="/api", tags=["Tóm tắt AI & Phê duyệt"])


def _get_approver_name(db: Session, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    u = db.query(User.full_name).filter(User.id == user_id).first()
    return u[0] if u else None


def _serialize_summary(report: AIReport, db: Session) -> AIReportSummaryOut:
    run = report.run
    return AIReportSummaryOut(
        id=report.id,
        run_id=report.run_id,
        project_id=run.project_id,
        as_of_date=run.as_of_date,
        provider=report.provider,
        model_name=report.model_name,
        prompt_version=report.prompt_version,
        redaction_count=report.redaction_count,
        fact_check_status=report.fact_check_status,
        approval_status=report.approval_status,
        approved_by=report.approved_by,
        approved_by_name=_get_approver_name(db, report.approved_by),
        approved_at=report.approved_at,
        manager_comment=report.manager_comment,
        created_at=report.created_at,
    )


def _serialize_detail(report: AIReport, db: Session) -> AIReportDetailOut:
    base = _serialize_summary(report, db)
    try:
        points_raw = json.loads(report.attention_points_json) if report.attention_points_json else []
    except json.JSONDecodeError:
        points_raw = []
    try:
        citations_raw = json.loads(report.citations_json) if report.citations_json else []
    except json.JSONDecodeError:
        citations_raw = []
    try:
        fc_details = json.loads(report.fact_check_details_json) if report.fact_check_details_json else {}
    except json.JSONDecodeError:
        fc_details = {}
    try:
        input_snap = json.loads(report.input_snapshot_json) if report.input_snapshot_json else {}
    except json.JSONDecodeError:
        input_snap = {}

    return AIReportDetailOut(
        **base.model_dump(),
        summary_md=report.summary_md,
        attention_points=[AIAttentionPointOut(**p) for p in points_raw],
        citations=[AICitationOut(**c) for c in citations_raw],
        fact_check_details=fc_details,
        input_snapshot=input_snap,
    )


@router.get("/ai/status", response_model=AIStatusOut, summary="Kiểm tra trạng thái dịch vụ AI nội bộ (Ollama)")
def ai_status() -> AIStatusOut:
    return AIStatusOut(**get_ollama_status())


@router.post(
    "/diagnostics/runs/{run_id}/ai-summary",
    response_model=AIReportDetailOut,
    summary="Sinh báo cáo tóm tắt AI (Ollama/Offline) kèm hậu kiểm số liệu cho phiên chẩn đoán",
)
def generate_ai_summary_for_run(
    run_id: int,
    payload: AIReportGenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> AIReportDetailOut:
    req = payload or AIReportGenerateRequest()
    try:
        report = generate_and_persist_ai_report(
            db=db,
            run_id=run_id,
            mode=req.mode,
            model_name=req.model_name,
            user_id=req.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _serialize_detail(report, db)


@router.post(
    "/projects/{project_id}/ai-summary",
    response_model=AIReportDetailOut,
    summary="Sinh báo cáo tóm tắt AI trực tiếp cho dự án (tự dùng phiên chẩn đoán mới nhất hoặc chạy mới)",
)
def generate_ai_summary_for_project(
    project_id: int,
    payload: AIReportGenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> AIReportDetailOut:
    req = payload or AIReportGenerateRequest()
    project_exists = db.query(Project.id).filter(Project.id == project_id).first()
    if not project_exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}.")

    latest_run = (
        db.query(DiagnosticRun)
        .filter(DiagnosticRun.project_id == project_id)
        .order_by(DiagnosticRun.id.desc())
        .first()
    )
    if latest_run is None or (req.as_of_date is not None and latest_run.as_of_date != req.as_of_date):
        latest_run = run_and_persist_diagnostics(
            db=db,
            project_id=project_id,
            as_of_date=req.as_of_date,
            user_id=req.user_id,
        )

    try:
        report = generate_and_persist_ai_report(
            db=db,
            run_id=latest_run.id,
            mode=req.mode,
            model_name=req.model_name,
            user_id=req.user_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _serialize_detail(report, db)


@router.get(
    "/projects/{project_id}/ai-reports",
    response_model=list[AIReportSummaryOut],
    summary="Liệt kê lịch sử báo cáo AI của dự án",
)
def list_project_ai_reports(
    project_id: int,
    db: Session = Depends(get_db),
) -> list[AIReportSummaryOut]:
    exists = db.query(Project.id).filter(Project.id == project_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}.")

    reports = (
        db.query(AIReport)
        .join(DiagnosticRun, AIReport.run_id == DiagnosticRun.id)
        .options(selectinload(AIReport.run))
        .filter(DiagnosticRun.project_id == project_id)
        .order_by(AIReport.id.desc())
        .all()
    )
    return [_serialize_summary(r, db) for r in reports]


@router.get(
    "/diagnostics/runs/{run_id}/ai-reports",
    response_model=list[AIReportSummaryOut],
    summary="Liệt kê các báo cáo AI gắn với một phiên chẩn đoán",
)
def list_run_ai_reports(
    run_id: int,
    db: Session = Depends(get_db),
) -> list[AIReportSummaryOut]:
    exists = db.query(DiagnosticRun.id).filter(DiagnosticRun.id == run_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy phiên chẩn đoán ID={run_id}.")

    reports = (
        db.query(AIReport)
        .options(selectinload(AIReport.run))
        .filter(AIReport.run_id == run_id)
        .order_by(AIReport.id.desc())
        .all()
    )
    return [_serialize_summary(r, db) for r in reports]


@router.get(
    "/ai-reports/{report_id}",
    response_model=AIReportDetailOut,
    summary="Xem chi tiết báo cáo AI kèm trích dẫn, snapshot đã ẩn danh và kết quả hậu kiểm",
)
def get_ai_report_detail(
    report_id: int,
    db: Session = Depends(get_db),
) -> AIReportDetailOut:
    report = (
        db.query(AIReport)
        .options(selectinload(AIReport.run))
        .filter(AIReport.id == report_id)
        .first()
    )
    if not report:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy báo cáo AI ID={report_id}.")
    return _serialize_detail(report, db)


@router.post(
    "/ai-reports/{report_id}/review",
    response_model=AIReportDetailOut,
    summary="Người quản lý phê duyệt hoặc từ chối báo cáo AI (DRAFT -> APPROVED / REJECTED)",
)
def review_ai_report_endpoint(
    report_id: int,
    payload: AIReportReviewRequest,
    db: Session = Depends(get_db),
) -> AIReportDetailOut:
    try:
        report = review_ai_report(
            db=db,
            report_id=report_id,
            approval_status=payload.approval_status,
            reviewer_user_id=payload.reviewer_user_id,
            manager_comment=payload.manager_comment,
            override_failed_fact_check=payload.override_failed_fact_check,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_detail(report, db)
