"""Dịch vụ tổng hợp dữ liệu cho Web Dashboard Quản trị (Giai đoạn 5).

Cung cấp:
- Tổng quan đa dự án (Portfolio Overview).
- Dữ liệu Dashboard chi tiết một dự án: KPI EVM, đường cong S-Curve theo tuần,
  bảng hạng mục (WBS cấp 1), dòng thời gian Gantt (WBS cấp 2), phân tải nhân sự,
  cảnh báo chẩn đoán (đồng bộ trạng thái ack từ phiên lưu gần nhất) và báo cáo AI mới nhất.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import AIReport, DiagnosticRun, Project, Task, User, WorkItem
from app.services.rule_engine import (
    compute_task_planned_pct,
    evaluate_project_diagnostics,
    load_project_for_diagnostics,
)

RISK_RULES = {"R01", "R02", "R03", "R04", "R10"}


def _serialize_ai_report_detail(report: AIReport, db: Session) -> dict[str, Any]:
    run = report.run
    approver_name: str | None = None
    if report.approved_by is not None:
        row = db.query(User.full_name).filter(User.id == report.approved_by).first()
        approver_name = row[0] if row else None

    def _load_json(raw: str | None, fallback: Any) -> Any:
        if not raw:
            return fallback
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return fallback

    return {
        "id": report.id,
        "run_id": report.run_id,
        "project_id": run.project_id,
        "as_of_date": run.as_of_date,
        "provider": report.provider,
        "model_name": report.model_name,
        "prompt_version": report.prompt_version,
        "redaction_count": report.redaction_count,
        "fact_check_status": report.fact_check_status,
        "approval_status": report.approval_status,
        "approved_by": report.approved_by,
        "approved_by_name": approver_name,
        "approved_at": report.approved_at,
        "manager_comment": report.manager_comment,
        "created_at": report.created_at,
        "summary_md": report.summary_md,
        "attention_points": _load_json(report.attention_points_json, []),
        "citations": _load_json(report.citations_json, []),
        "fact_check_details": _load_json(report.fact_check_details_json, {}),
        "input_snapshot": _load_json(report.input_snapshot_json, {}),
    }


def _compute_s_curve(project: Project, eff_date: date) -> list[dict[str, Any]]:
    """Tính chuỗi điểm đường cong S-Curve theo tuần (Kế hoạch vs Thực tế)."""
    dates: set[date] = {project.planned_start, project.planned_end}
    cur = project.planned_start
    while cur <= project.planned_end:
        dates.add(cur)
        cur += timedelta(days=7)
    if eff_date >= project.planned_start:
        dates.add(eff_date)

    sorted_dates = sorted(dates)
    sorted_wis = sorted(project.work_items, key=lambda w: (w.sort_order, w.code))
    proj_w_sum = sum(w.weight_pct for w in sorted_wis)

    # Sắp xếp sẵn progress_logs cho từng task để tra cứu nhanh
    logs_by_task: dict[int, list[tuple[date, float]]] = {}
    for wi in sorted_wis:
        for t in wi.tasks:
            logs_by_task[t.id] = [
                (lg.report_date, float(lg.reported_pct))
                for lg in sorted(t.progress_logs, key=lambda x: (x.report_date, x.id))
            ]

    points: list[dict[str, Any]] = []
    for d in sorted_dates:
        p_proj_acc = 0.0
        a_proj_acc = 0.0
        include_actual = d <= eff_date

        for wi in sorted_wis:
            t_w_sum = sum(t.weight_pct for t in wi.tasks)
            if t_w_sum <= 0:
                continue
            wi_p_acc = 0.0
            wi_a_acc = 0.0
            for t in wi.tasks:
                t_p = compute_task_planned_pct(t.planned_start, t.planned_end, d)
                wi_p_acc += t.weight_pct * t_p

                if include_actual:
                    if d == eff_date:
                        t_a = float(t.actual_progress_pct)
                    else:
                        t_a = 0.0
                        matched = False
                        for r_date, r_pct in logs_by_task.get(t.id, []):
                            if r_date <= d:
                                t_a = r_pct
                                matched = True
                            else:
                                break
                        if not matched and t.actual_end and t.actual_end <= d:
                            t_a = 100.0
                    wi_a_acc += t.weight_pct * t_a

            p_proj_acc += wi.weight_pct * (wi_p_acc / t_w_sum)
            if include_actual:
                a_proj_acc += wi.weight_pct * (wi_a_acc / t_w_sum)

        planned_val = round(p_proj_acc / proj_w_sum, 2) if proj_w_sum > 0 else 0.0
        actual_val = (
            round(a_proj_acc / proj_w_sum, 2)
            if (include_actual and proj_w_sum > 0)
            else (0.0 if include_actual else None)
        )
        points.append(
            {
                "date": d,
                "label": d.strftime("%d/%m"),
                "planned_pct": planned_val,
                "actual_pct": actual_val,
            }
        )
    return points


def build_portfolio_overview(
    db: Session,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Tổng hợp tình trạng sức khỏe toàn bộ dự án xây dựng tại ngày `as_of_date`."""
    eff_date = as_of_date or settings.default_as_of_date
    projects = (
        db.query(Project)
        .options(
            selectinload(Project.work_items)
            .selectinload(WorkItem.tasks)
            .selectinload(Task.progress_logs)
        )
        .order_by(Project.id)
        .all()
    )

    cards: list[dict[str, Any]] = []
    healthy_count = 0
    warning_count = 0
    critical_count = 0
    total_budget = 0.0
    total_alerts = 0

    for p in projects:
        ev = evaluate_project_diagnostics(p, as_of_date=eff_date)
        total_budget += float(p.budget_vnd)
        n_alerts = len(ev.alerts)
        total_alerts += n_alerts
        if ev.health_status == "GOOD":
            healthy_count += 1
        elif ev.health_status == "WARNING":
            warning_count += 1
        else:
            critical_count += 1

        cards.append(
            {
                "id": p.id,
                "code": p.code,
                "name": p.name,
                "location": p.location,
                "client_code": p.client_code,
                "status": p.status,
                "planned_start": p.planned_start,
                "planned_end": p.planned_end,
                "budget_vnd": float(p.budget_vnd),
                "planned_pct": ev.planned_pct,
                "actual_pct": ev.actual_pct,
                "schedule_variance_pct": ev.schedule_variance_pct,
                "spi": ev.spi,
                "health_score": ev.health_score,
                "health_status": ev.health_status,
                "data_quality_score": ev.data_quality_score,
                "critical_count": ev.critical_count,
                "high_count": ev.high_count,
                "medium_count": ev.medium_count,
                "total_alerts": n_alerts,
            }
        )

    return {
        "as_of_date": eff_date,
        "project_count": len(projects),
        "healthy_count": healthy_count,
        "warning_count": warning_count,
        "critical_count": critical_count,
        "total_budget_vnd": round(total_budget, 2),
        "total_alerts": total_alerts,
        "projects": cards,
    }


def build_project_dashboard(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Tổng hợp toàn bộ dữ liệu Dashboard cho một dự án cụ thể."""
    project = load_project_for_diagnostics(db, project_id)
    if not project:
        raise LookupError(f"Không tìm thấy dự án ID={project_id}.")

    eff_date = as_of_date or settings.default_as_of_date
    ev = evaluate_project_diagnostics(project, as_of_date=eff_date)

    # Đối chiếu phiên DiagnosticRun lưu mới nhất để giữ nguyên trạng thái ack của cảnh báo
    latest_run = (
        db.query(DiagnosticRun)
        .options(selectinload(DiagnosticRun.alerts))
        .filter(DiagnosticRun.project_id == project.id)
        .order_by(DiagnosticRun.id.desc())
        .first()
    )
    persisted_ack_map: dict[tuple[str, str, str], tuple[int, str, str | None]] = {}
    matched_run_id: int | None = latest_run.id if latest_run else None
    if latest_run and latest_run.snapshot_hash == ev.snapshot_hash and latest_run.as_of_date == eff_date:
        for pa in latest_run.alerts:
            persisted_ack_map[(pa.rule_code, pa.entity_code, pa.actual_value)] = (
                pa.id,
                pa.ack_status,
                pa.ack_note,
            )

    alerts_out: list[dict[str, Any]] = []
    for a in ev.alerts:
        key = (a.rule_code, a.entity_code, a.actual_value)
        alert_id, ack_status, ack_note = persisted_ack_map.get(key, (None, "OPEN", None))
        alerts_out.append(
            {
                "alert_id": alert_id,
                "rule_code": a.rule_code,
                "severity": a.severity,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "entity_code": a.entity_code,
                "metric_name": a.metric_name,
                "threshold_value": a.threshold_value,
                "actual_value": a.actual_value,
                "message": a.message,
                "recommendation": a.recommendation,
                "evidence": a.evidence,
                "ack_status": ack_status,
                "ack_note": ack_note,
            }
        )

    # Gantt tasks kèm ngày thực tế và ghi chú vướng mắc
    task_orm_by_id: dict[int, Task] = {
        t.id: t for wi in project.work_items for t in wi.tasks
    }
    gantt_tasks: list[dict[str, Any]] = []
    for tm in ev.task_metrics:
        orm_t = task_orm_by_id.get(tm.task_id)
        gantt_tasks.append(
            {
                "id": tm.task_id,
                "code": tm.code,
                "name": tm.name,
                "work_item_code": tm.work_item_code,
                "assignee_name": tm.assignee_name,
                "status": tm.status,
                "weight_pct": tm.weight_pct,
                "planned_start": date.fromisoformat(tm.planned_start),
                "planned_end": date.fromisoformat(tm.planned_end),
                "actual_start": orm_t.actual_start if orm_t else None,
                "actual_end": orm_t.actual_end if orm_t else None,
                "planned_pct": tm.planned_pct,
                "actual_pct": tm.actual_pct,
                "sv_pct": tm.sv_pct,
                "spi": tm.spi,
                "is_overdue": tm.is_overdue,
                "overdue_days": tm.overdue_days,
                "predecessor_code": tm.predecessor_code,
                "triggered_rules": tm.triggered_rules,
                "issue_note": orm_t.issue_note if orm_t else None,
            }
        )

    # Phân tải công việc theo người phụ trách
    workload_groups: dict[str, list] = defaultdict(list)
    for tm in ev.task_metrics:
        workload_groups[tm.assignee_name].append(tm)

    workload_out: list[dict[str, Any]] = []
    for assignee in sorted(workload_groups.keys()):
        items = workload_groups[assignee]
        completed = sum(1 for x in items if x.actual_pct >= 100.0 or x.status == "COMPLETED")
        in_prog = sum(1 for x in items if x.status == "IN_PROGRESS")
        delayed_or_blocked = sum(
            1 for x in items if (set(x.triggered_rules) & RISK_RULES) or x.status == "BLOCKED"
        )
        avg_pct = round(sum(x.actual_pct for x in items) / len(items), 2) if items else 0.0
        workload_out.append(
            {
                "assignee_name": assignee,
                "total_tasks": len(items),
                "completed_tasks": completed,
                "in_progress_tasks": in_prog,
                "delayed_or_blocked_tasks": delayed_or_blocked,
                "avg_actual_pct": avg_pct,
            }
        )

    # Phân loại trạng thái công việc (Đúng hạn / Trễ hạn / Chưa cập nhật R05) & Mốc sắp đến (14 ngày)
    completed_count = sum(
        1 for tm in ev.task_metrics if tm.actual_pct >= 100.0 or tm.status == "COMPLETED"
    )
    delayed_count = sum(
        1
        for tm in ev.task_metrics
        if not (tm.actual_pct >= 100.0 or tm.status == "COMPLETED")
        and (tm.is_overdue or tm.status == "BLOCKED" or bool(set(tm.triggered_rules) & RISK_RULES))
    )
    on_track_count = len(ev.task_metrics) - delayed_count
    stale_unupdated_count = sum(1 for tm in ev.task_metrics if "R05" in tm.triggered_rules)
    not_started_count = sum(1 for tm in ev.task_metrics if tm.status == "NOT_STARTED")

    upcoming_milestones = [
        {
            "task_id": tm.task_id,
            "code": tm.code,
            "name": tm.name,
            "work_item_code": tm.work_item_code,
            "assignee_name": tm.assignee_name,
            "planned_end": date.fromisoformat(tm.planned_end),
            "days_remaining": tm.days_to_deadline,
            "planned_pct": tm.planned_pct,
            "actual_pct": tm.actual_pct,
            "status": tm.status,
            "triggered_rules": tm.triggered_rules,
        }
        for tm in sorted(ev.task_metrics, key=lambda x: (x.days_to_deadline, x.code))
        if tm.actual_pct < 100.0 and tm.status != "COMPLETED" and 0 <= tm.days_to_deadline <= 14
    ]

    task_status_breakdown = {
        "total_tasks": len(ev.task_metrics),
        "on_track_count": on_track_count,
        "delayed_count": delayed_count,
        "stale_unupdated_count": stale_unupdated_count,
        "completed_count": completed_count,
        "not_started_count": not_started_count,
        "upcoming_milestones_count": len(upcoming_milestones),
    }

    # Báo cáo AI mới nhất của dự án (nếu có)
    latest_ai = (
        db.query(AIReport)
        .join(DiagnosticRun, AIReport.run_id == DiagnosticRun.id)
        .options(selectinload(AIReport.run))
        .filter(DiagnosticRun.project_id == project.id)
        .order_by(AIReport.id.desc())
        .first()
    )
    latest_ai_payload = _serialize_ai_report_detail(latest_ai, db) if latest_ai else None

    return {
        "project_id": project.id,
        "project_code": project.code,
        "project_name": project.name,
        "location": project.location,
        "client_code": project.client_code,
        "planned_start": project.planned_start,
        "planned_end": project.planned_end,
        "budget_vnd": float(project.budget_vnd),
        "as_of_date": eff_date,
        "planned_pct": ev.planned_pct,
        "actual_pct": ev.actual_pct,
        "schedule_variance_pct": ev.schedule_variance_pct,
        "spi": ev.spi,
        "health_score": ev.health_score,
        "health_status": ev.health_status,
        "data_quality_score": ev.data_quality_score,
        "critical_count": ev.critical_count,
        "high_count": ev.high_count,
        "medium_count": ev.medium_count,
        "info_count": ev.info_count,
        "total_alerts": len(ev.alerts),
        "rule_counts": ev.rule_counts,
        "latest_run_id": matched_run_id,
        "latest_ai_report": latest_ai_payload,
        "s_curve": _compute_s_curve(project, eff_date),
        "work_items": [asdict(w) for w in ev.work_item_metrics],
        "gantt_tasks": gantt_tasks,
        "assignee_workload": workload_out,
        "alerts": alerts_out,
        "task_status_breakdown": task_status_breakdown,
        "upcoming_milestones": upcoming_milestones,
    }
