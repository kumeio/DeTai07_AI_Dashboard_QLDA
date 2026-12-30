"""Tầng 2: Động cơ Chẩn đoán Tiến độ Xác định (Deterministic Rule Engine R01–R10 & EVM/SPI).

Nguyên tắc cốt lõi (Tiêu chí nghiệm thu VIII.3):
- 100% cảnh báo được tính từ công thức toán học và ngưỡng cấu hình xác định, KHÔNG tự suy diễn.
- Mỗi cảnh báo lưu đầy đủ bằng chứng dữ liệu nguồn (`evidence_json`) gồm giá trị đo, ngưỡng và công thức.
- Chạy lặp lại trên cùng dữ liệu tại cùng `as_of_date` luôn cho cùng kết quả và cùng `snapshot_hash`.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session, selectinload

from app.config import DiagnosticThresholds, settings
from app.models import (
    AuditLog,
    DiagnosticAlert,
    DiagnosticRun,
    Project,
    Task,
    WorkItem,
)
from app.services.data_quality import (
    DataQualityReport,
    diagnose_project_data_quality,
)


@dataclass
class TaskMetric:
    """Chỉ số tiến độ xác định của một công việc tại ngày báo cáo `as_of_date`."""

    task_id: int
    code: str
    name: str
    work_item_code: str
    assignee_name: str
    status: str
    weight_pct: float
    planned_start: str
    planned_end: str
    planned_pct: float
    actual_pct: float
    sv_pct: float
    spi: float
    is_overdue: bool
    overdue_days: int
    days_to_deadline: int
    predecessor_code: str | None = None
    triggered_rules: list[str] = field(default_factory=list)


@dataclass
class WorkItemMetric:
    """Chỉ số tiến độ tổng hợp có trọng số của một hạng mục (WBS cấp 1)."""

    work_item_id: int
    code: str
    name: str
    weight_pct: float
    task_count: int
    completed_task_count: int
    planned_pct: float
    actual_pct: float
    sv_pct: float
    spi: float


@dataclass
class AlertCandidate:
    """Đối tượng cảnh báo trung gian trước khi ghi xuống bảng `diagnostic_alerts`."""

    rule_code: str
    severity: str  # CRITICAL | HIGH | MEDIUM | INFO
    entity_type: str  # PROJECT | WORK_ITEM | TASK
    entity_id: int
    entity_code: str
    metric_name: str
    threshold_value: str
    actual_value: str
    message: str
    recommendation: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectDiagnosticEvaluation:
    """Kết quả đánh giá chẩn đoán toàn diện một dự án tại ngày `as_of_date`."""

    project_id: int
    project_code: str
    project_name: str
    as_of_date: date
    planned_pct: float
    actual_pct: float
    schedule_variance_pct: float
    spi: float
    health_score: float
    health_status: str  # GOOD | WARNING | CRITICAL
    data_quality_score: float
    critical_count: int
    high_count: int
    medium_count: int
    info_count: int
    rule_counts: dict[str, int]
    snapshot_hash: str
    dq_report: DataQualityReport
    work_item_metrics: list[WorkItemMetric]
    task_metrics: list[TaskMetric]
    alerts: list[AlertCandidate]

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "project_code": self.project_code,
            "project_name": self.project_name,
            "as_of_date": self.as_of_date.isoformat(),
            "planned_pct": self.planned_pct,
            "actual_pct": self.actual_pct,
            "schedule_variance_pct": self.schedule_variance_pct,
            "spi": self.spi,
            "health_score": self.health_score,
            "health_status": self.health_status,
            "data_quality_score": self.data_quality_score,
            "severity_counts": {
                "CRITICAL": self.critical_count,
                "HIGH": self.high_count,
                "MEDIUM": self.medium_count,
                "INFO": self.info_count,
            },
            "rule_counts": self.rule_counts,
            "snapshot_hash": self.snapshot_hash,
            "work_item_metrics": [asdict(w) for w in self.work_item_metrics],
            "task_metrics": [asdict(t) for t in self.task_metrics],
        }


def compute_task_planned_pct(planned_start: date, planned_end: date, as_of_date: date) -> float:
    """Tính % kế hoạch kỳ vọng tuyến tính theo thời gian của công việc tại ngày `as_of_date`."""
    if as_of_date < planned_start:
        return 0.0
    if as_of_date >= planned_end:
        return 100.0
    duration_days = max((planned_end - planned_start).days, 1)
    elapsed_days = (as_of_date - planned_start).days
    return round(min(100.0, max(0.0, (elapsed_days / duration_days) * 100.0)), 2)


def compute_sv_and_spi(planned_pct: float, actual_pct: float) -> tuple[float, float]:
    """Tính Độ lệch tiến độ (SV%) và Chỉ số hiệu suất tiến độ (SPI)."""
    sv_pct = round(actual_pct - planned_pct, 2)
    if planned_pct <= 0.0:
        if actual_pct <= 0.0:
            spi = 1.0
        else:
            spi = round(min(2.0, 1.0 + actual_pct / 100.0), 2)
    else:
        spi = round(actual_pct / planned_pct, 2)
    return sv_pct, spi


def compute_health_score(
    sv_pct: float,
    critical_count: int,
    high_count: int,
    data_quality_score: float,
) -> tuple[float, str]:
    """Tính Điểm sức khỏe dự án (0..100) và phân hạng màu trạng thái (GOOD / WARNING / CRITICAL)."""
    raw = (
        100.0
        - max(0.0, -sv_pct) * 1.8
        - 10.0 * critical_count
        - 4.0 * high_count
        - 0.15 * (100.0 - data_quality_score)
    )
    score = round(min(100.0, max(0.0, raw)), 2)
    if score >= 80.0:
        band = "GOOD"
    elif score >= 60.0:
        band = "WARNING"
    else:
        band = "CRITICAL"
    return score, band


def _compute_snapshot_hash(
    project_code: str,
    as_of_date: date,
    planned_pct: float,
    actual_pct: float,
    sv_pct: float,
    spi: float,
    dq_score: float,
    task_metrics: list[TaskMetric],
    alerts: list[AlertCandidate],
) -> str:
    canonical_payload = {
        "project_code": project_code,
        "as_of_date": as_of_date.isoformat(),
        "planned_pct": planned_pct,
        "actual_pct": actual_pct,
        "sv_pct": sv_pct,
        "spi": spi,
        "dq_score": dq_score,
        "tasks": [
            {
                "code": tm.code,
                "planned_pct": tm.planned_pct,
                "actual_pct": tm.actual_pct,
                "sv_pct": tm.sv_pct,
                "spi": tm.spi,
                "status": tm.status,
            }
            for tm in sorted(task_metrics, key=lambda x: x.code)
        ],
        "alerts": [
            {
                "rule_code": a.rule_code,
                "severity": a.severity,
                "entity_type": a.entity_type,
                "entity_code": a.entity_code,
                "actual_value": a.actual_value,
                "threshold_value": a.threshold_value,
            }
            for a in alerts
        ],
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def evaluate_project_diagnostics(
    project: Project,
    as_of_date: date | None = None,
    thresholds: DiagnosticThresholds | None = None,
) -> ProjectDiagnosticEvaluation:
    """Thực thi chẩn đoán Tầng 1 (DQ01–DQ08) + Tầng 2 (R01–R10) trên đối tượng Project."""
    eval_date = as_of_date or settings.default_as_of_date
    cfg = thresholds or settings.thresholds

    # 1. Chạy Tầng 1: Kiểm định chất lượng dữ liệu
    dq_report = diagnose_project_data_quality(project)
    alerts: list[AlertCandidate] = []
    for dqi in dq_report.issues:
        alerts.append(
            AlertCandidate(
                rule_code=dqi.rule_code,
                severity=dqi.severity,
                entity_type=dqi.entity_type,
                entity_id=dqi.entity_id,
                entity_code=dqi.entity_code,
                metric_name=dqi.metric_name,
                threshold_value=dqi.threshold_value,
                actual_value=dqi.actual_value,
                message=dqi.message,
                recommendation=dqi.recommendation,
                evidence=dqi.evidence,
            )
        )

    # 2. Chuẩn bị ánh xạ công việc và tính chỉ số EVM cấp Task & WorkItem
    sorted_work_items = sorted(project.work_items, key=lambda w: (w.sort_order, w.code))
    all_tasks: list[tuple[WorkItem, Task]] = []
    for wi in sorted_work_items:
        for t in sorted(wi.tasks, key=lambda item: item.code):
            all_tasks.append((wi, t))

    id_to_task: dict[int, Task] = {t.id: t for _, t in all_tasks}
    task_metrics_map: dict[int, TaskMetric] = {}
    work_item_metrics: list[WorkItemMetric] = []

    for wi in sorted_work_items:
        wi_tasks = sorted(wi.tasks, key=lambda item: item.code)
        w_sum = sum(t.weight_pct for t in wi_tasks)
        wi_p_acc = 0.0
        wi_a_acc = 0.0
        completed_cnt = 0

        for t in wi_tasks:
            t_planned = compute_task_planned_pct(t.planned_start, t.planned_end, eval_date)
            t_actual = round(float(t.actual_progress_pct), 2)
            t_sv, t_spi = compute_sv_and_spi(t_planned, t_actual)
            is_overdue = (eval_date > t.planned_end) and (t_actual < 100.0)
            overdue_days = (eval_date - t.planned_end).days if is_overdue else 0
            days_to_deadline = (t.planned_end - eval_date).days
            pred_code = (
                id_to_task[t.predecessor_task_id].code
                if (t.predecessor_task_id and t.predecessor_task_id in id_to_task)
                else None
            )

            if t_actual >= 100.0 or t.status == "COMPLETED":
                completed_cnt += 1

            wi_p_acc += t.weight_pct * t_planned
            wi_a_acc += t.weight_pct * t_actual

            task_metrics_map[t.id] = TaskMetric(
                task_id=t.id,
                code=t.code,
                name=t.name,
                work_item_code=wi.code,
                assignee_name=t.assignee_name,
                status=t.status,
                weight_pct=round(t.weight_pct, 2),
                planned_start=t.planned_start.isoformat(),
                planned_end=t.planned_end.isoformat(),
                planned_pct=t_planned,
                actual_pct=t_actual,
                sv_pct=t_sv,
                spi=t_spi,
                is_overdue=is_overdue,
                overdue_days=overdue_days,
                days_to_deadline=days_to_deadline,
                predecessor_code=pred_code,
            )

        if w_sum > 0:
            wi_planned = round(wi_p_acc / w_sum, 2)
            wi_actual = round(wi_a_acc / w_sum, 2)
        else:
            wi_planned = 0.0
            wi_actual = 0.0
        wi_sv, wi_spi = compute_sv_and_spi(wi_planned, wi_actual)

        work_item_metrics.append(
            WorkItemMetric(
                work_item_id=wi.id,
                code=wi.code,
                name=wi.name,
                weight_pct=round(wi.weight_pct, 2),
                task_count=len(wi_tasks),
                completed_task_count=completed_cnt,
                planned_pct=wi_planned,
                actual_pct=wi_actual,
                sv_pct=wi_sv,
                spi=wi_spi,
            )
        )

    # Tổng hợp cấp Dự án
    proj_w_sum = sum(w.weight_pct for w in work_item_metrics)
    if proj_w_sum > 0:
        proj_planned = round(
            sum(w.weight_pct * w.planned_pct for w in work_item_metrics) / proj_w_sum, 2
        )
        proj_actual = round(
            sum(w.weight_pct * w.actual_pct for w in work_item_metrics) / proj_w_sum, 2
        )
    else:
        proj_planned = 0.0
        proj_actual = 0.0
    proj_sv, proj_spi = compute_sv_and_spi(proj_planned, proj_actual)

    # 3. Đánh giá 10 quy tắc xác định R01–R10
    # --- Lượt 1 trên từng Task: R01, R02, R03, R04, R05, R09, R10 ---
    for wi, t in all_tasks:
        tm = task_metrics_map[t.id]
        remaining_pct = round(100.0 - tm.actual_pct, 2)

        # R01: Quá hạn hoàn thành (Overdue)
        if tm.is_overdue:
            tm.triggered_rules.append("R01")
            alerts.append(
                AlertCandidate(
                    rule_code="R01",
                    severity="CRITICAL",
                    entity_type="TASK",
                    entity_id=t.id,
                    entity_code=t.code,
                    metric_name="overdue_days",
                    threshold_value=f"Hoàn thành <= {t.planned_end.isoformat()}",
                    actual_value=f"Trễ {tm.overdue_days} ngày (còn {remaining_pct:.1f}%)",
                    message=(
                        f"[{t.code}] '{t.name}' đã quá hạn {tm.overdue_days} ngày "
                        f"(hạn {t.planned_end.isoformat()}, mới đạt {tm.actual_pct:.1f}%)."
                    ),
                    recommendation=(
                        f"Yêu cầu {t.assignee_name} lập kế hoạch bù tiến độ khẩn cấp cho {remaining_pct:.1f}% khối lượng còn lại."
                    ),
                    evidence={
                        "formula": "as_of_date > planned_end AND actual_pct < 100",
                        "as_of_date": eval_date.isoformat(),
                        "planned_end": t.planned_end.isoformat(),
                        "overdue_days": tm.overdue_days,
                        "actual_pct": tm.actual_pct,
                        "remaining_pct": remaining_pct,
                        "assignee_name": t.assignee_name,
                        "work_item_code": wi.code,
                    },
                )
            )

        # R02: Chậm tiến độ nghiêm trọng (Severe Schedule Variance / Low SPI)
        is_severe_delay = (
            tm.actual_pct < 100.0
            and tm.planned_pct >= 10.0
            and (
                tm.sv_pct <= cfg.severe_sv_pct
                or (tm.planned_pct >= 50.0 and tm.spi < cfg.severe_spi)
            )
        )
        if is_severe_delay:
            tm.triggered_rules.append("R02")
            alerts.append(
                AlertCandidate(
                    rule_code="R02",
                    severity="CRITICAL",
                    entity_type="TASK",
                    entity_id=t.id,
                    entity_code=t.code,
                    metric_name="schedule_variance_pct",
                    threshold_value=f"SV% > {cfg.severe_sv_pct:.1f}% & SPI >= {cfg.severe_spi:.2f}",
                    actual_value=f"SV={tm.sv_pct:+.2f}%, SPI={tm.spi:.2f}",
                    message=(
                        f"[{t.code}] '{t.name}' chậm tiến độ nghiêm trọng: "
                        f"Kế hoạch {tm.planned_pct:.1f}% vs Thực tế {tm.actual_pct:.1f}% "
                        f"(SV={tm.sv_pct:+.2f}%, SPI={tm.spi:.2f})."
                    ),
                    recommendation="Tăng cường máy móc/nhân lực thi công hoặc phân tách mũi thi công song song.",
                    evidence={
                        "formula": "planned_pct >= 10 AND (sv_pct <= severe_sv_pct OR (planned_pct >= 50 AND spi < severe_spi))",
                        "planned_pct": tm.planned_pct,
                        "actual_pct": tm.actual_pct,
                        "sv_pct": tm.sv_pct,
                        "spi": tm.spi,
                        "severe_sv_threshold": cfg.severe_sv_pct,
                        "severe_spi_threshold": cfg.severe_spi,
                        "assignee_name": t.assignee_name,
                        "issue_note": t.issue_note,
                    },
                )
            )

        # R03: Nguy cơ chậm tiến độ (At-Risk) — chỉ áp dụng khi chưa rơi vào R01/R02
        if "R01" not in tm.triggered_rules and "R02" not in tm.triggered_rules and tm.actual_pct < 100.0:
            cond_sv = tm.planned_pct >= 10.0 and (cfg.severe_sv_pct < tm.sv_pct <= cfg.at_risk_sv_pct)
            cond_deadline = (
                0 <= tm.days_to_deadline <= cfg.upcoming_deadline_days
                and remaining_pct > cfg.upcoming_remaining_pct
            )
            if cond_sv or cond_deadline:
                tm.triggered_rules.append("R03")
                reason_str = (
                    f"SV={tm.sv_pct:+.2f}% (kế hoạch {tm.planned_pct:.1f}%, thực tế {tm.actual_pct:.1f}%)"
                    if cond_sv
                    else f"còn {tm.days_to_deadline} ngày tới hạn nhưng còn {remaining_pct:.1f}% khối lượng"
                )
                alerts.append(
                    AlertCandidate(
                        rule_code="R03",
                        severity="HIGH",
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="at_risk_schedule",
                        threshold_value=(
                            f"SV% > {cfg.at_risk_sv_pct:.1f}% hoặc còn <= {cfg.upcoming_remaining_pct:.0f}% khi sát hạn"
                        ),
                        actual_value=reason_str,
                        message=f"[{t.code}] '{t.name}' có nguy cơ trễ hạn: {reason_str}.",
                        recommendation="Rà soát tiến độ tuần với kỹ sư phụ trách để ngăn chuyển thành chậm nghiêm trọng.",
                        evidence={
                            "formula": "(-15 < sv_pct <= -5) OR (0 <= days_to_deadline <= 5 AND remaining_pct > 30)",
                            "planned_pct": tm.planned_pct,
                            "actual_pct": tm.actual_pct,
                            "sv_pct": tm.sv_pct,
                            "spi": tm.spi,
                            "days_to_deadline": tm.days_to_deadline,
                            "remaining_pct": remaining_pct,
                            "assignee_name": t.assignee_name,
                        },
                    )
                )

        # R04: Trễ khởi công (Delayed Start)
        days_since_planned_start = (eval_date - t.planned_start).days
        if tm.actual_pct == 0.0 and days_since_planned_start > cfg.delayed_start_grace_days:
            tm.triggered_rules.append("R04")
            alerts.append(
                AlertCandidate(
                    rule_code="R04",
                    severity="HIGH",
                    entity_type="TASK",
                    entity_id=t.id,
                    entity_code=t.code,
                    metric_name="delayed_start_days",
                    threshold_value=f"Khởi công trong vòng {cfg.delayed_start_grace_days} ngày sau {t.planned_start.isoformat()}",
                    actual_value=f"Trễ khởi công {days_since_planned_start} ngày (0%)",
                    message=(
                        f"[{t.code}] '{t.name}' trễ khởi công {days_since_planned_start} ngày "
                        f"(kế hoạch bắt đầu {t.planned_start.isoformat()}, hiện vẫn 0%)."
                    ),
                    recommendation="Kiểm tra điều kiện mặt bằng, vật tư đầu vào và phát lệnh khởi công ngay.",
                    evidence={
                        "formula": "actual_pct == 0 AND (as_of_date - planned_start).days > grace_days",
                        "planned_start": t.planned_start.isoformat(),
                        "as_of_date": eval_date.isoformat(),
                        "delayed_start_days": days_since_planned_start,
                        "grace_days": cfg.delayed_start_grace_days,
                        "assignee_name": t.assignee_name,
                        "issue_note": t.issue_note,
                    },
                )
            )

        # Lọc nhật ký tiến độ đến ngày `eval_date`
        valid_logs = sorted(
            [lg for lg in t.progress_logs if lg.report_date <= eval_date],
            key=lambda lg: (lg.report_date, lg.id),
        )

        # R05: Đình trệ cập nhật nhật ký (Stale Progress Log)
        if t.status == "IN_PROGRESS" and tm.actual_pct < 100.0:
            last_date = (
                valid_logs[-1].report_date
                if valid_logs
                else (t.actual_start or t.planned_start)
            )
            days_stale = (eval_date - last_date).days
            if days_stale > cfg.stale_log_days:
                tm.triggered_rules.append("R05")
                alerts.append(
                    AlertCandidate(
                        rule_code="R05",
                        severity="MEDIUM",
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="days_since_last_log",
                        threshold_value=f"<= {cfg.stale_log_days} ngày",
                        actual_value=f"{days_stale} ngày chưa cập nhật (từ {last_date.isoformat()})",
                        message=(
                            f"[{t.code}] '{t.name}' đang thi công nhưng đã {days_stale} ngày "
                            f"chưa có nhật ký cập nhật mới (lần cuối: {last_date.isoformat()})."
                        ),
                        recommendation=f"Nhắc {t.assignee_name} cập nhật khối lượng thực tế tuần này lên hệ thống.",
                        evidence={
                            "formula": "status == 'IN_PROGRESS' AND (as_of_date - last_log_date).days > stale_log_days",
                            "last_log_date": last_date.isoformat(),
                            "as_of_date": eval_date.isoformat(),
                            "days_since_last_log": days_stale,
                            "stale_threshold_days": cfg.stale_log_days,
                            "assignee_name": t.assignee_name,
                        },
                    )
                )

        # R09: Bất thường nhật ký tiến độ (Giảm % kỳ sau hoặc Tăng đột biến > 40% trong <= 1 ngày không ghi chú)
        for idx in range(1, len(valid_logs)):
            prev_lg = valid_logs[idx - 1]
            curr_lg = valid_logs[idx]
            delta_pct = round(curr_lg.reported_pct - prev_lg.reported_pct, 2)
            delta_days = (curr_lg.report_date - prev_lg.report_date).days
            has_note = bool(curr_lg.issue_note and curr_lg.issue_note.strip())

            if delta_pct < 0.0:
                tm.triggered_rules.append("R09")
                alerts.append(
                    AlertCandidate(
                        rule_code="R09",
                        severity="MEDIUM",
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="progress_regression_pct",
                        threshold_value="delta_pct >= 0%",
                        actual_value=(
                            f"{prev_lg.reported_pct:.1f}% ({prev_lg.report_date}) -> "
                            f"{curr_lg.reported_pct:.1f}% ({curr_lg.report_date}) [{delta_pct:+.1f}%]"
                        ),
                        message=(
                            f"[{t.code}] Bất thường giảm tiến độ: từ {prev_lg.reported_pct:.1f}% "
                            f"(ngày {prev_lg.report_date}) xuống {curr_lg.reported_pct:.1f}% "
                            f"(ngày {curr_lg.report_date})."
                        ),
                        recommendation="Xác minh biên bản nghiệm thu/sửa chữa hoặc sai sót nhập liệu giữa 2 kỳ.",
                        evidence={
                            "anomaly_type": "REGRESSION",
                            "prev_log_id": prev_lg.id,
                            "prev_date": prev_lg.report_date.isoformat(),
                            "prev_pct": prev_lg.reported_pct,
                            "curr_log_id": curr_lg.id,
                            "curr_date": curr_lg.report_date.isoformat(),
                            "curr_pct": curr_lg.reported_pct,
                            "delta_pct": delta_pct,
                            "issue_note": curr_lg.issue_note,
                        },
                    )
                )
                break
            if delta_pct > cfg.anomaly_jump_pct and delta_days <= 1 and not has_note:
                tm.triggered_rules.append("R09")
                alerts.append(
                    AlertCandidate(
                        rule_code="R09",
                        severity="MEDIUM",
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="unexplained_progress_spike",
                        threshold_value=f"<= +{cfg.anomaly_jump_pct:.0f}%/ngày (hoặc phải có giải trình)",
                        actual_value=f"+{delta_pct:.1f}% trong {max(delta_days, 0)} ngày (thiếu ghi chú)",
                        message=(
                            f"[{t.code}] Tiến độ tăng đột biến +{delta_pct:.1f}% chỉ trong "
                            f"{max(delta_days, 0)} ngày ({prev_lg.report_date} -> {curr_lg.report_date}) "
                            "nhưng không kèm ghi chú nghiệm thu."
                        ),
                        recommendation="Yêu cầu bổ sung biên bản nghiệm thu khối lượng hoặc kiểm tra lại số liệu nhập.",
                        evidence={
                            "anomaly_type": "UNEXPLAINED_SPIKE",
                            "prev_date": prev_lg.report_date.isoformat(),
                            "prev_pct": prev_lg.reported_pct,
                            "curr_date": curr_lg.report_date.isoformat(),
                            "curr_pct": curr_lg.reported_pct,
                            "delta_pct": delta_pct,
                            "delta_days": delta_days,
                        },
                    )
                )
                break

        # R10: Công việc bị chặn kéo dài (Blocked > N ngày)
        if t.status == "BLOCKED" and tm.actual_pct < 100.0:
            blocked_ref = t.blocked_since or t.actual_start or t.planned_start
            blocked_days = (eval_date - blocked_ref).days
            if blocked_days > cfg.blocked_days:
                tm.triggered_rules.append("R10")
                alerts.append(
                    AlertCandidate(
                        rule_code="R10",
                        severity="HIGH",
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="blocked_days",
                        threshold_value=f"<= {cfg.blocked_days} ngày",
                        actual_value=f"Bị chặn {blocked_days} ngày (từ {blocked_ref.isoformat()})",
                        message=(
                            f"[{t.code}] '{t.name}' đang ở trạng thái BLOCKED suốt {blocked_days} ngày "
                            f"(từ {blocked_ref.isoformat()}). Vướng mắc: {t.issue_note or 'Chưa ghi rõ'}."
                        ),
                        recommendation="Đưa vào danh mục vướng mắc ưu tiên để Lãnh đạo/Chủ đầu tư tháo gỡ mặt bằng – hạ tầng.",
                        evidence={
                            "formula": "status == 'BLOCKED' AND (as_of_date - blocked_since).days > blocked_days",
                            "blocked_since": blocked_ref.isoformat(),
                            "as_of_date": eval_date.isoformat(),
                            "blocked_days": blocked_days,
                            "threshold_days": cfg.blocked_days,
                            "issue_note": t.issue_note,
                            "assignee_name": t.assignee_name,
                        },
                    )
                )

    # --- Lượt 2: R06 (Tác động dây chuyền tiền nhiệm -> kế nhiệm) ---
    cascade_horizon = eval_date + timedelta(days=cfg.cascade_window_days)
    for _wi, t in all_tasks:
        if not t.predecessor_task_id or t.predecessor_task_id not in task_metrics_map:
            continue
        tm = task_metrics_map[t.id]
        if tm.actual_pct >= 100.0:
            continue
        pred_tm = task_metrics_map[t.predecessor_task_id]
        pred_critical_rules = [r for r in pred_tm.triggered_rules if r in {"R01", "R02", "R10"}]
        if pred_critical_rules and pred_tm.actual_pct < 100.0 and t.planned_start <= cascade_horizon:
            tm.triggered_rules.append("R06")
            alerts.append(
                AlertCandidate(
                    rule_code="R06",
                    severity="HIGH",
                    entity_type="TASK",
                    entity_id=t.id,
                    entity_code=t.code,
                    metric_name="cascade_dependency_risk",
                    threshold_value=f"Tiền nhiệm {pred_tm.code} đúng tiến độ trước {t.planned_start.isoformat()}",
                    actual_value=(
                        f"Tiền nhiệm {pred_tm.code} đạt {pred_tm.actual_pct:.1f}% "
                        f"({','.join(pred_critical_rules)})"
                    ),
                    message=(
                        f"[{t.code}] Nguy cơ chậm dây chuyền: công việc tiền nhiệm [{pred_tm.code}] "
                        f"mới đạt {pred_tm.actual_pct:.1f}% ({', '.join(pred_critical_rules)}), "
                        f"ảnh hưởng mốc triển khai {t.planned_start.isoformat()} của [{t.code}]."
                    ),
                    recommendation=(
                        f"Ưu tiên dứt điểm [{pred_tm.code}] hoặc điều chỉnh biện pháp thi công gối đầu cho [{t.code}]."
                    ),
                    evidence={
                        "formula": "predecessor IN (R01,R02,R10) AND successor.planned_start <= as_of_date + window",
                        "predecessor_code": pred_tm.code,
                        "predecessor_actual_pct": pred_tm.actual_pct,
                        "predecessor_rules": pred_critical_rules,
                        "successor_code": t.code,
                        "successor_planned_start": t.planned_start.isoformat(),
                        "cascade_window_days": cfg.cascade_window_days,
                    },
                )
            )

    # --- Lượt 3: R07 (Hạng mục chậm tổng thể) ---
    for wim in work_item_metrics:
        is_wi_delayed = wim.planned_pct >= 10.0 and (
            wim.sv_pct <= cfg.work_item_sv_pct
            or (wim.planned_pct >= 25.0 and wim.spi < cfg.work_item_spi)
        )
        if is_wi_delayed:
            lagging = [
                {"code": tm.code, "sv_pct": tm.sv_pct, "actual_pct": tm.actual_pct}
                for tm in task_metrics_map.values()
                if tm.work_item_code == wim.code and tm.sv_pct <= cfg.at_risk_sv_pct
            ]
            alerts.append(
                AlertCandidate(
                    rule_code="R07",
                    severity="HIGH",
                    entity_type="WORK_ITEM",
                    entity_id=wim.work_item_id,
                    entity_code=wim.code,
                    metric_name="work_item_schedule_variance",
                    threshold_value=f"SV% > {cfg.work_item_sv_pct:.1f}% & SPI >= {cfg.work_item_spi:.2f}",
                    actual_value=f"SV={wim.sv_pct:+.2f}%, SPI={wim.spi:.2f}",
                    message=(
                        f"Hạng mục [{wim.code}] '{wim.name}' chậm tổng thể: "
                        f"Kế hoạch {wim.planned_pct:.1f}% vs Thực tế {wim.actual_pct:.1f}% "
                        f"(SV={wim.sv_pct:+.2f}%, SPI={wim.spi:.2f})."
                    ),
                    recommendation="Tổ chức họp điều phối chuyên đề cho hạng mục và phân bổ lại nguồn lực các mũi chậm.",
                    evidence={
                        "work_item_code": wim.code,
                        "weight_pct": wim.weight_pct,
                        "planned_pct": wim.planned_pct,
                        "actual_pct": wim.actual_pct,
                        "sv_pct": wim.sv_pct,
                        "spi": wim.spi,
                        "lagging_tasks": lagging,
                    },
                )
            )

    # --- Lượt 4: R08 (Quá tải người phụ trách có >= N công việc rủi ro/chậm đồng thời) ---
    risk_rule_set = {"R01", "R02", "R03", "R04", "R10"}
    assignee_risk_tasks: dict[str, list[TaskMetric]] = defaultdict(list)
    for tm in task_metrics_map.values():
        if any(r in risk_rule_set for r in tm.triggered_rules):
            assignee_risk_tasks[tm.assignee_name].append(tm)

    for assignee in sorted(assignee_risk_tasks.keys()):
        r_tasks = sorted(assignee_risk_tasks[assignee], key=lambda x: x.code)
        if len(r_tasks) >= cfg.overload_task_count:
            codes = [x.code for x in r_tasks]
            alerts.append(
                AlertCandidate(
                    rule_code="R08",
                    severity="MEDIUM",
                    entity_type="PROJECT",
                    entity_id=project.id,
                    entity_code=project.code,
                    metric_name="assignee_concurrent_risk_tasks",
                    threshold_value=f"< {cfg.overload_task_count} công việc chậm/rủi ro",
                    actual_value=f"{assignee}: {len(r_tasks)} việc ({', '.join(codes)})",
                    message=(
                        f"Quá tải đầu mối phụ trách: '{assignee}' đang đồng thời gánh {len(r_tasks)} "
                        f"công việc có cảnh báo chậm/vướng mắc ({', '.join(codes)})."
                    ),
                    recommendation=f"Điều phối thêm kỹ sư hỗ trợ hoặc san tải bớt đầu việc cho '{assignee}'.",
                    evidence={
                        "assignee_name": assignee,
                        "risk_task_count": len(r_tasks),
                        "threshold_count": cfg.overload_task_count,
                        "task_codes": codes,
                        "tasks_detail": [
                            {"code": x.code, "sv_pct": x.sv_pct, "rules": x.triggered_rules}
                            for x in r_tasks
                        ],
                    },
                )
            )

    # Sắp xếp danh sách cảnh báo theo mức độ ưu tiên xác định
    severity_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "INFO": 3}
    alerts.sort(
        key=lambda a: (
            severity_rank.get(a.severity, 9),
            a.rule_code,
            a.entity_code,
            a.actual_value,
        )
    )

    sev_counter = Counter(a.severity for a in alerts)
    rule_counter = dict(sorted(Counter(a.rule_code for a in alerts).items()))
    critical_count = sev_counter.get("CRITICAL", 0)
    high_count = sev_counter.get("HIGH", 0)
    medium_count = sev_counter.get("MEDIUM", 0)
    info_count = sev_counter.get("INFO", 0)

    health_score, health_status = compute_health_score(
        sv_pct=proj_sv,
        critical_count=critical_count,
        high_count=high_count,
        data_quality_score=dq_report.score,
    )

    ordered_task_metrics = [task_metrics_map[t.id] for _, t in all_tasks]
    snapshot_hash = _compute_snapshot_hash(
        project_code=project.code,
        as_of_date=eval_date,
        planned_pct=proj_planned,
        actual_pct=proj_actual,
        sv_pct=proj_sv,
        spi=proj_spi,
        dq_score=dq_report.score,
        task_metrics=ordered_task_metrics,
        alerts=alerts,
    )

    return ProjectDiagnosticEvaluation(
        project_id=project.id,
        project_code=project.code,
        project_name=project.name,
        as_of_date=eval_date,
        planned_pct=proj_planned,
        actual_pct=proj_actual,
        schedule_variance_pct=proj_sv,
        spi=proj_spi,
        health_score=health_score,
        health_status=health_status,
        data_quality_score=dq_report.score,
        critical_count=critical_count,
        high_count=high_count,
        medium_count=medium_count,
        info_count=info_count,
        rule_counts=rule_counter,
        snapshot_hash=snapshot_hash,
        dq_report=dq_report,
        work_item_metrics=work_item_metrics,
        task_metrics=ordered_task_metrics,
        alerts=alerts,
    )


def load_project_for_diagnostics(db: Session, project_id: int) -> Project | None:
    """Tải Project cùng đầy đủ cây Hạng mục -> Công việc -> Nhật ký tiến độ."""
    return (
        db.query(Project)
        .options(
            selectinload(Project.work_items)
            .selectinload(WorkItem.tasks)
            .selectinload(Task.progress_logs)
        )
        .filter(Project.id == project_id)
        .first()
    )


def run_and_persist_diagnostics(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
    user_id: int | None = None,
) -> DiagnosticRun:
    """Chạy chẩn đoán toàn diện và lưu phiên `DiagnosticRun`, `DiagnosticAlert` & `AuditLog`."""
    project = load_project_for_diagnostics(db, project_id)
    if not project:
        raise ValueError(f"Không tìm thấy dự án ID={project_id}")

    evaluation = evaluate_project_diagnostics(project=project, as_of_date=as_of_date)

    run = DiagnosticRun(
        project_id=project.id,
        as_of_date=evaluation.as_of_date,
        planned_pct=evaluation.planned_pct,
        actual_pct=evaluation.actual_pct,
        schedule_variance_pct=evaluation.schedule_variance_pct,
        spi=evaluation.spi,
        health_score=evaluation.health_score,
        data_quality_score=evaluation.data_quality_score,
        critical_count=evaluation.critical_count,
        high_count=evaluation.high_count,
        medium_count=evaluation.medium_count,
        info_count=evaluation.info_count,
        snapshot_hash=evaluation.snapshot_hash,
        summary_json=json.dumps(evaluation.to_summary_dict(), ensure_ascii=False),
        created_by=user_id,
    )
    db.add(run)
    db.flush()

    for alert in evaluation.alerts:
        db.add(
            DiagnosticAlert(
                run_id=run.id,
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
                evidence_json=json.dumps(alert.evidence, ensure_ascii=False),
                ack_status="OPEN",
            )
        )

    db.add(
        AuditLog(
            user_id=user_id,
            action="RUN_DIAGNOSTICS",
            target_type="PROJECT",
            target_id=project.id,
            detail_json=json.dumps(
                {
                    "run_id": run.id,
                    "project_code": project.code,
                    "as_of_date": evaluation.as_of_date.isoformat(),
                    "snapshot_hash": evaluation.snapshot_hash,
                    "health_score": evaluation.health_score,
                    "health_status": evaluation.health_status,
                    "alert_total": len(evaluation.alerts),
                    "rule_counts": evaluation.rule_counts,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    return (
        db.query(DiagnosticRun)
        .options(selectinload(DiagnosticRun.alerts))
        .filter(DiagnosticRun.id == run.id)
        .one()
    )
