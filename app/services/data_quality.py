"""Tầng 1: Kiểm định chất lượng dữ liệu (DQ01–DQ08) & Bộ ẩn danh thông tin nhạy cảm (PII Redactor).

Đáp ứng yêu cầu:
- Kiểm tra tính hợp lệ, nhất quán và đồ thị phụ thuộc (DAG) trước khi import Excel hoặc chạy chẩn đoán.
- Tự động phát hiện và che thông tin cá nhân / hợp đồng mật (SĐT, Email, CCCD/MST, mã hợp đồng)
  theo Mục X đề cương trước khi đưa dữ liệu vào gói ngữ cảnh AI.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from app.models import Project

# --- Biểu thức chính quy nhận diện PII / Dữ liệu nhạy cảm (DQ08) ---
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Số điện thoại Việt Nam (03x, 05x, 07x, 08x, 09x, 02xx hoặc +84...) có thể ngăn cách bởi dấu chấm/gạch/khoảng trắng
VN_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9,10}(?!\d)"
)
# CCCD (12 chữ số bắt đầu bằng 0) hoặc nhãn CCCD/CMND/MST đi kèm dãy số
LABELED_ID_RE = re.compile(
    r"(?i)\b(?:CCCD|CMND|MST|Mã\s*số\s*thuế|Số\s*định\s*danh)\s*[:#\-]?\s*\d[\d\-]{8,13}\b"
)
CCCD_12_RE = re.compile(r"(?<!\d)0\d{11}(?!\d)")
# Mã hợp đồng hoặc đánh dấu tài liệu mật nội bộ
CONFIDENTIAL_CONTRACT_RE = re.compile(
    r"(?i)(?:\b(?:HĐ[\-_]?MẬT|HOP[\-_]?DONG[\-_]?MAT|BẢN\s*VẼ\s*NỘI\s*BỘ)\S*|\b(?:Số\s*HĐ|Hợp\s*đồng\s*số)\s*[:#\-]?\s*[A-Za-z0-9/\-_]{3,})"
)

VALID_TASK_STATUSES = {"NOT_STARTED", "IN_PROGRESS", "COMPLETED", "BLOCKED"}


@dataclass
class PIIFinding:
    """Thông tin một mẫu dữ liệu nhạy cảm được phát hiện và che."""

    pii_type: str
    replacement: str
    count: int


@dataclass
class RedactionResult:
    """Kết quả sau khi quét và che PII trên văn bản."""

    original_length: int
    redacted_text: str
    total_redactions: int
    findings: list[PIIFinding] = field(default_factory=list)


@dataclass
class DQIssue:
    """Một phát hiện vi phạm quy tắc chất lượng dữ liệu (DQ01–DQ08)."""

    rule_code: str
    severity: str  # CRITICAL | HIGH | MEDIUM | INFO
    blocking: bool
    entity_type: str  # PROJECT | WORK_ITEM | TASK
    entity_id: int
    entity_code: str
    metric_name: str
    threshold_value: str
    actual_value: str
    message: str
    recommendation: str
    row_number: int | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DataQualityReport:
    """Báo cáo tổng hợp kết quả kiểm định chất lượng dữ liệu."""

    passed_gate: bool
    score: float
    blocking_count: int
    warning_count: int
    issues: list[DQIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed_gate": self.passed_gate,
            "score": self.score,
            "blocking_count": self.blocking_count,
            "warning_count": self.warning_count,
            "issues": [i.to_dict() for i in self.issues],
        }


def redact_pii_text(text: str | None) -> RedactionResult:
    """Quét và che SĐT, Email, CCCD/MST và số hợp đồng nội bộ trong chuỗi văn bản."""
    if not text:
        return RedactionResult(original_length=0, redacted_text="", total_redactions=0)

    current = text
    findings: list[PIIFinding] = []
    total = 0

    patterns: list[tuple[str, re.Pattern[str], str]] = [
        ("EMAIL", EMAIL_RE, "[REDACTED_EMAIL]"),
        ("CONFIDENTIAL_CONTRACT", CONFIDENTIAL_CONTRACT_RE, "[REDACTED_CONTRACT]"),
        ("LABELED_ID", LABELED_ID_RE, "[REDACTED_ID]"),
        ("CCCD_12", CCCD_12_RE, "[REDACTED_ID]"),
        ("VN_PHONE", VN_PHONE_RE, "[REDACTED_PHONE]"),
    ]

    for pii_type, pattern, token in patterns:
        current, n = pattern.subn(token, current)
        if n > 0:
            total += n
            findings.append(PIIFinding(pii_type=pii_type, replacement=token, count=n))

    return RedactionResult(
        original_length=len(text),
        redacted_text=current,
        total_redactions=total,
        findings=findings,
    )


def redact_payload(value: Any) -> tuple[Any, int]:
    """Đệ quy quét và ẩn danh toàn bộ trường chuỗi trong dict/list trước khi gửi sang AI."""
    if isinstance(value, str):
        res = redact_pii_text(value)
        return res.redacted_text, res.total_redactions
    if isinstance(value, list):
        out_list = []
        count = 0
        for item in value:
            red_item, c = redact_payload(item)
            out_list.append(red_item)
            count += c
        return out_list, count
    if isinstance(value, dict):
        out_dict = {}
        count = 0
        for k, v in value.items():
            red_v, c = redact_payload(v)
            out_dict[k] = red_v
            count += c
        return out_dict, count
    return value, 0


def compute_dq_score(issues: list[DQIssue]) -> float:
    """Tính điểm chất lượng dữ liệu (0..100) xác định theo mức độ nghiêm trọng."""
    penalty = 0.0
    for issue in issues:
        if issue.severity == "CRITICAL":
            penalty += 25.0
        elif issue.severity == "HIGH":
            penalty += 10.0
        elif issue.severity == "MEDIUM":
            penalty += 5.0
        else:
            penalty += 1.0
    return round(max(0.0, min(100.0, 100.0 - penalty)), 2)


def _parse_date_value(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                from datetime import datetime

                return datetime.strptime(s[:10], fmt).date()
            except ValueError:
                continue
    return None


def detect_dependency_cycles(edges: dict[str, str | list[str] | None]) -> list[list[str]]:
    """Phát hiện mọi chu trình phụ thuộc (A -> B -> A) trên tập mã công việc bằng DFS 3 màu.

    Args:
        edges: Ánh xạ `task_code -> predecessor_code` (hoặc danh sách mã tiền nhiệm).
    """
    state: dict[str, int] = {}  # 0: chưa thăm, 1: đang thăm, 2: đã xong
    cycles: list[list[str]] = []

    def dfs(node: str, path: list[str]) -> None:
        state[node] = 1
        raw_preds = edges.get(node)
        if isinstance(raw_preds, list):
            preds = raw_preds
        elif raw_preds:
            preds = [raw_preds]
        else:
            preds = []

        for pred in preds:
            if pred and pred in edges:
                st = state.get(pred, 0)
                if st == 1:
                    idx = path.index(pred) if pred in path else 0
                    cycle = path[idx:] + [pred]
                    cycles.append(cycle)
                elif st == 0:
                    dfs(pred, path + [pred])
        state[node] = 2

    for code in sorted(edges.keys()):
        if state.get(code, 0) == 0:
            dfs(code, [code])

    return cycles


def validate_import_rows(
    rows: list[dict[str, Any]],
    project_code: str = "IMPORT",
    existing_project_edges: dict[str, str | None] | None = None,
    existing_wi_tasks: dict[str, dict[str, float]] | None = None,
    existing_wi_weights: dict[str, float] | None = None,
    foreign_task_codes: set[str] | None = None,
) -> DataQualityReport:
    """Kiểm định danh sách dòng công việc (từ Excel hoặc API batch) theo 8 quy tắc DQ01–DQ08."""
    issues: list[DQIssue] = []
    seen_task_codes: dict[str, int] = {}
    wi_task_weights: dict[str, float] = defaultdict(float)
    imported_wi_task_map: dict[str, dict[str, float]] = defaultdict(dict)
    wi_declared_weights: dict[str, float] = {}
    dep_edges: dict[str, list[str]] = {}
    row_by_code: dict[str, int] = {}

    required_fields = ("work_item_code", "code", "name", "assignee_name", "planned_start", "planned_end")

    for idx, row in enumerate(rows, start=1):
        row_no = int(row.get("row_number", idx))
        raw_code = str(row.get("code") or "").strip()
        entity_code = raw_code or f"ROW-{row_no}"
        wi_code = str(row.get("work_item_code") or "").strip()

        # DQ01: Thiếu trường bắt buộc
        missing = [
            f for f in required_fields if row.get(f) is None or str(row.get(f)).strip() == ""
        ]
        if missing:
            issues.append(
                DQIssue(
                    rule_code="DQ01",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="required_fields",
                    threshold_value="Đủ 6 trường bắt buộc",
                    actual_value=f"Thiếu: {', '.join(missing)}",
                    message=f"Dòng {row_no} ({entity_code}): Thiếu trường bắt buộc ({', '.join(missing)}).",
                    recommendation="Điền đầy đủ mã hạng mục, mã công việc, tên, người phụ trách và ngày kế hoạch.",
                    row_number=row_no,
                    evidence={"row_number": row_no, "missing_fields": missing},
                )
            )

        # DQ04: Trùng mã công việc trong file hoặc xung đột mã với dự án khác
        if raw_code:
            if foreign_task_codes and raw_code in foreign_task_codes:
                issues.append(
                    DQIssue(
                        rule_code="DQ04",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=raw_code,
                        metric_name="unique_task_code_global",
                        threshold_value="Chưa thuộc dự án khác",
                        actual_value=f"Mã '{raw_code}' đã thuộc dự án khác",
                        message=f"Dòng {row_no}: Mã công việc '{raw_code}' đã tồn tại ở một dự án khác trong hệ thống.",
                        recommendation="Đặt tiền tố dự án riêng cho mã công việc để tránh ghi đè chéo.",
                        row_number=row_no,
                        evidence={"code": raw_code, "row_number": row_no, "conflict": "OTHER_PROJECT"},
                    )
                )
            if raw_code in seen_task_codes:
                first_row = seen_task_codes[raw_code]
                issues.append(
                    DQIssue(
                        rule_code="DQ04",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=raw_code,
                        metric_name="unique_task_code",
                        threshold_value="Duy nhất (1 lần)",
                        actual_value=f"Trùng ở dòng {first_row} và {row_no}",
                        message=f"Mã công việc '{raw_code}' bị trùng lặp tại dòng {first_row} và dòng {row_no}.",
                        recommendation="Đặt mã công việc duy nhất theo chuẩn WBS trước khi import.",
                        row_number=row_no,
                        evidence={"code": raw_code, "first_row": first_row, "duplicate_row": row_no},
                    )
                )
            else:
                seen_task_codes[raw_code] = row_no
                row_by_code[raw_code] = row_no

        # DQ02: Nghịch lý mốc thời gian hoặc sai định dạng ngày
        p_start = _parse_date_value(row.get("planned_start"))
        p_end = _parse_date_value(row.get("planned_end"))
        a_start = _parse_date_value(row.get("actual_start"))
        a_end = _parse_date_value(row.get("actual_end"))

        if (row.get("planned_start") and p_start is None) or (row.get("planned_end") and p_end is None):
            issues.append(
                DQIssue(
                    rule_code="DQ02",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="date_format",
                    threshold_value="YYYY-MM-DD hoặc DD/MM/YYYY",
                    actual_value=f"{row.get('planned_start')} -> {row.get('planned_end')}",
                    message=f"Dòng {row_no} ({entity_code}): Định dạng ngày kế hoạch không hợp lệ.",
                    recommendation="Chuyển ngày về định dạng chuẩn YYYY-MM-DD hoặc DD/MM/YYYY.",
                    row_number=row_no,
                    evidence={"row_number": row_no},
                )
            )
        elif p_start and p_end and p_end < p_start:
            issues.append(
                DQIssue(
                    rule_code="DQ02",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="planned_date_order",
                    threshold_value=f"planned_end >= {p_start.isoformat()}",
                    actual_value=p_end.isoformat(),
                    message=(
                        f"Dòng {row_no} ({entity_code}): Ngày kết thúc kế hoạch ({p_end}) "
                        f"nhỏ hơn ngày bắt đầu ({p_start})."
                    ),
                    recommendation="Kiểm tra và hiệu chỉnh lại mốc thời gian kế hoạch.",
                    row_number=row_no,
                    evidence={
                        "row_number": row_no,
                        "planned_start": p_start.isoformat(),
                        "planned_end": p_end.isoformat(),
                    },
                )
            )

        if a_start and a_end and a_end < a_start:
            issues.append(
                DQIssue(
                    rule_code="DQ02",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="actual_date_order",
                    threshold_value=f"actual_end >= {a_start.isoformat()}",
                    actual_value=a_end.isoformat(),
                    message=(
                        f"Dòng {row_no} ({entity_code}): Ngày hoàn thành thực tế ({a_end}) "
                        f"nhỏ hơn ngày bắt đầu thực tế ({a_start})."
                    ),
                    recommendation="Hiệu chỉnh lại ngày thực tế thi công.",
                    row_number=row_no,
                    evidence={
                        "row_number": row_no,
                        "actual_start": a_start.isoformat(),
                        "actual_end": a_end.isoformat(),
                    },
                )
            )

        # DQ03: Tiến độ % hoặc trọng số ngoài biên
        try:
            pct = float(row.get("actual_progress_pct", 0.0))
            if pct < 0.0 or pct > 100.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ03",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=entity_code,
                        metric_name="actual_progress_pct",
                        threshold_value="[0.0, 100.0]",
                        actual_value=f"{pct:.2f}%",
                        message=f"Dòng {row_no} ({entity_code}): Tiến độ thực tế {pct:.2f}% nằm ngoài miền [0, 100].",
                        recommendation="Nhập tỷ lệ hoàn thành trong khoảng từ 0% đến 100%.",
                        row_number=row_no,
                        evidence={"row_number": row_no, "actual_progress_pct": pct},
                    )
                )
        except (TypeError, ValueError):
            pct = -1.0
            issues.append(
                DQIssue(
                    rule_code="DQ03",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="actual_progress_pct",
                    threshold_value="Số thực [0.0, 100.0]",
                    actual_value=str(row.get("actual_progress_pct")),
                    message=f"Dòng {row_no} ({entity_code}): Giá trị tiến độ không phải là số hợp lệ.",
                    recommendation="Nhập số thực từ 0 đến 100 cho cột tiến độ thực tế.",
                    row_number=row_no,
                    evidence={"row_number": row_no},
                )
            )

        try:
            weight = float(row.get("weight_pct", 10.0))
            if weight <= 0.0 or weight > 100.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ03",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=entity_code,
                        metric_name="weight_pct",
                        threshold_value="(0.0, 100.0]",
                        actual_value=f"{weight:.2f}%",
                        message=f"Dòng {row_no} ({entity_code}): Trọng số công việc {weight:.2f}% không hợp lệ.",
                        recommendation="Trọng số phải lớn hơn 0 và không vượt quá 100%.",
                        row_number=row_no,
                        evidence={"row_number": row_no, "weight_pct": weight},
                    )
                )
            elif wi_code:
                wi_task_weights[wi_code] += weight
                if raw_code:
                    imported_wi_task_map[wi_code][raw_code] = weight
        except (TypeError, ValueError):
            issues.append(
                DQIssue(
                    rule_code="DQ03",
                    severity="CRITICAL",
                    blocking=True,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="weight_pct",
                    threshold_value="Số thực (0.0, 100.0]",
                    actual_value=str(row.get("weight_pct")),
                    message=f"Dòng {row_no} ({entity_code}): Trọng số không phải là số hợp lệ.",
                    recommendation="Nhập số thực dương cho cột trọng số.",
                    row_number=row_no,
                    evidence={"row_number": row_no},
                )
            )

        if wi_code and row.get("work_item_weight_pct") is not None and str(row.get("work_item_weight_pct")).strip() != "":
            try:
                wi_declared_weights[wi_code] = float(row["work_item_weight_pct"])
            except (TypeError, ValueError):
                pass

        # DQ07: Trạng thái mâu thuẫn với % hoàn thành
        raw_status = str(row.get("status") or "NOT_STARTED").strip().upper()
        if raw_status not in VALID_TASK_STATUSES:
            issues.append(
                DQIssue(
                    rule_code="DQ07",
                    severity="MEDIUM",
                    blocking=False,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="status_enum",
                    threshold_value=", ".join(sorted(VALID_TASK_STATUSES)),
                    actual_value=raw_status,
                    message=f"Dòng {row_no} ({entity_code}): Trạng thái '{raw_status}' không chuẩn.",
                    recommendation="Sử dụng một trong 4 trạng thái: NOT_STARTED, IN_PROGRESS, COMPLETED, BLOCKED.",
                    row_number=row_no,
                    evidence={"row_number": row_no, "status": raw_status},
                )
            )
        elif 0.0 <= pct <= 100.0:
            if raw_status == "COMPLETED" and pct < 100.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=entity_code,
                        metric_name="status_vs_progress",
                        threshold_value="COMPLETED <=> 100%",
                        actual_value=f"status=COMPLETED, pct={pct:.1f}%",
                        message=f"Dòng {row_no} ({entity_code}): Đánh dấu COMPLETED nhưng tiến độ mới đạt {pct:.1f}%.",
                        recommendation="Chuyển trạng thái về IN_PROGRESS hoặc cập nhật tiến độ đủ 100%.",
                        row_number=row_no,
                        evidence={"row_number": row_no, "status": raw_status, "pct": pct},
                    )
                )
            elif pct == 100.0 and raw_status != "COMPLETED":
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=entity_code,
                        metric_name="status_vs_progress",
                        threshold_value="100% => COMPLETED",
                        actual_value=f"status={raw_status}, pct=100%",
                        message=f"Dòng {row_no} ({entity_code}): Tiến độ đạt 100% nhưng trạng thái đang là {raw_status}.",
                        recommendation="Đồng bộ trạng thái công việc sang COMPLETED.",
                        row_number=row_no,
                        evidence={"row_number": row_no, "status": raw_status, "pct": pct},
                    )
                )
            elif raw_status == "NOT_STARTED" and pct > 0.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=entity_code,
                        metric_name="status_vs_progress",
                        threshold_value="NOT_STARTED => 0%",
                        actual_value=f"status=NOT_STARTED, pct={pct:.1f}%",
                        message=f"Dòng {row_no} ({entity_code}): Có khối lượng {pct:.1f}% nhưng trạng thái vẫn là NOT_STARTED.",
                        recommendation="Chuyển trạng thái sang IN_PROGRESS.",
                        row_number=row_no,
                        evidence={"row_number": row_no, "status": raw_status, "pct": pct},
                    )
                )

        # DQ08: Phát hiện PII trong ghi chú / người phụ trách
        note_text = f"{row.get('assignee_name') or ''} | {row.get('issue_note') or ''}"
        red = redact_pii_text(note_text)
        if red.total_redactions > 0:
            pii_types = [f.pii_type for f in red.findings]
            issues.append(
                DQIssue(
                    rule_code="DQ08",
                    severity="HIGH",
                    blocking=False,
                    entity_type="TASK",
                    entity_id=0,
                    entity_code=entity_code,
                    metric_name="pii_exposure",
                    threshold_value="0 mẫu PII",
                    actual_value=f"{red.total_redactions} mẫu ({', '.join(pii_types)})",
                    message=(
                        f"Dòng {row_no} ({entity_code}): Phát hiện {red.total_redactions} thông tin nhạy cảm "
                        f"({', '.join(pii_types)}) trong ghi chú/nhân sự."
                    ),
                    recommendation=(
                        "Hệ thống sẽ tự động ẩn danh trước khi gửi AI; khuyến nghị dùng mã định danh nội bộ thay cho SĐT/CCCD/Hợp đồng thật."
                    ),
                    row_number=row_no,
                    evidence={
                        "row_number": row_no,
                        "redaction_count": red.total_redactions,
                        "pii_types": pii_types,
                    },
                )
            )

        pred_code = str(row.get("predecessor_code") or "").strip() or None
        if raw_code:
            preds_list = dep_edges.setdefault(raw_code, [])
            if pred_code and pred_code not in preds_list:
                preds_list.append(pred_code)

    # DQ05: Kiểm tra tổng trọng số theo hạng mục & dự án (kết hợp CSDL hiện hữu nếu cập nhật từng phần)
    if existing_wi_tasks is not None:
        merged_wi_totals: dict[str, float] = {}
        for wi_code in sorted(set(wi_task_weights.keys())):
            base_map = dict(existing_wi_tasks.get(wi_code, {}))
            base_map.update(imported_wi_task_map.get(wi_code, {}))
            merged_wi_totals[wi_code] = sum(base_map.values())
    else:
        merged_wi_totals = dict(wi_task_weights)

    for wi_code, total_w in sorted(merged_wi_totals.items()):
        if abs(total_w - 100.0) > 0.1:
            issues.append(
                DQIssue(
                    rule_code="DQ05",
                    severity="HIGH",
                    blocking=False,
                    entity_type="WORK_ITEM",
                    entity_id=0,
                    entity_code=wi_code,
                    metric_name="work_item_tasks_weight_sum",
                    threshold_value="100.0%",
                    actual_value=f"{total_w:.2f}%",
                    message=f"Hạng mục '{wi_code}': Tổng trọng số các công việc con bằng {total_w:.2f}% (lệch chuẩn 100%).",
                    recommendation="Cân đối lại trọng số công việc trong hạng mục về đúng 100% (hệ thống tạm tự chuẩn hóa tỷ lệ).",
                    evidence={"work_item_code": wi_code, "sum_weight_pct": round(total_w, 2)},
                )
            )

    if wi_declared_weights:
        merged_proj_wi = dict(existing_wi_weights or {})
        merged_proj_wi.update(wi_declared_weights)
        proj_w_sum = sum(merged_proj_wi.values())
        if abs(proj_w_sum - 100.0) > 0.1:
            issues.append(
                DQIssue(
                    rule_code="DQ05",
                    severity="HIGH",
                    blocking=False,
                    entity_type="PROJECT",
                    entity_id=0,
                    entity_code=project_code,
                    metric_name="project_work_items_weight_sum",
                    threshold_value="100.0%",
                    actual_value=f"{proj_w_sum:.2f}%",
                    message=f"Dự án '{project_code}': Tổng trọng số các hạng mục bằng {proj_w_sum:.2f}% (khác 100%).",
                    recommendation="Điều chỉnh trọng số các hạng mục WBS cấp 1 để tổng bằng 100%.",
                    evidence={"project_code": project_code, "sum_weight_pct": round(proj_w_sum, 2)},
                )
            )

    # DQ06: Kiểm tra mã tiền nhiệm không tồn tại hoặc tạo chu trình (gộp đồ thị hiện có nếu cập nhật dự án)
    merged_edges: dict[str, list[str]] = {}
    if existing_project_edges:
        for k, v in existing_project_edges.items():
            merged_edges[k] = [v] if v else []
    merged_edges.update(dep_edges)

    for code, preds in sorted(dep_edges.items()):
        for pred in preds:
            if pred not in merged_edges:
                r_no = row_by_code.get(code)
                issues.append(
                    DQIssue(
                        rule_code="DQ06",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=0,
                        entity_code=code,
                        metric_name="predecessor_exists",
                        threshold_value="Mã tiền nhiệm tồn tại",
                        actual_value=f"Không tìm thấy '{pred}'",
                        message=f"Công việc '{code}' tham chiếu mã tiền nhiệm '{pred}' không tồn tại.",
                        recommendation="Kiểm tra lại cột mã công việc tiền nhiệm.",
                        row_number=r_no,
                        evidence={"task_code": code, "missing_predecessor": pred},
                    )
                )

    cycles = detect_dependency_cycles(merged_edges)
    for cyc in cycles:
        cyc_str = " -> ".join(cyc)
        lead_code = cyc[0]
        issues.append(
            DQIssue(
                rule_code="DQ06",
                severity="CRITICAL",
                blocking=True,
                entity_type="TASK",
                entity_id=0,
                entity_code=lead_code,
                metric_name="dependency_dag",
                threshold_value="Đồ thị không chu trình (DAG)",
                actual_value=cyc_str,
                message=f"Phát hiện vòng lặp phụ thuộc công việc: {cyc_str}.",
                recommendation="Gỡ bỏ quan hệ phụ thuộc vòng tròn giữa các công việc.",
                row_number=row_by_code.get(lead_code),
                evidence={"cycle": cyc},
            )
        )

    blocking_count = sum(1 for i in issues if i.blocking)
    warning_count = len(issues) - blocking_count
    score = compute_dq_score(issues)
    return DataQualityReport(
        passed_gate=(blocking_count == 0),
        score=score,
        blocking_count=blocking_count,
        warning_count=warning_count,
        issues=issues,
    )


def diagnose_project_data_quality(project: Project) -> DataQualityReport:
    """Chạy kiểm định chất lượng dữ liệu (DQ01–DQ08) trực tiếp trên đối tượng Project trong CSDL."""
    issues: list[DQIssue] = []

    if not project.work_items:
        issues.append(
            DQIssue(
                rule_code="DQ01",
                severity="HIGH",
                blocking=False,
                entity_type="PROJECT",
                entity_id=project.id,
                entity_code=project.code,
                metric_name="work_items_count",
                threshold_value=">= 1 hạng mục",
                actual_value="0 hạng mục",
                message=f"Dự án {project.code} chưa có hạng mục công trình nào.",
                recommendation="Tạo danh mục hạng mục (WBS cấp 1) và công việc cho dự án.",
                evidence={"project_code": project.code},
            )
        )
        return DataQualityReport(
            passed_gate=True,
            score=compute_dq_score(issues),
            blocking_count=0,
            warning_count=len(issues),
            issues=issues,
        )

    total_wi_weight = sum(wi.weight_pct for wi in project.work_items)
    if abs(total_wi_weight - 100.0) > 0.1:
        issues.append(
            DQIssue(
                rule_code="DQ05",
                severity="HIGH",
                blocking=False,
                entity_type="PROJECT",
                entity_id=project.id,
                entity_code=project.code,
                metric_name="project_work_items_weight_sum",
                threshold_value="100.0%",
                actual_value=f"{total_wi_weight:.2f}%",
                message=f"Dự án {project.code}: Tổng trọng số các hạng mục bằng {total_wi_weight:.2f}% (lệch chuẩn 100%).",
                recommendation="Cân đối lại trọng số các hạng mục về đúng 100%.",
                evidence={"project_code": project.code, "sum_weight_pct": round(total_wi_weight, 2)},
            )
        )

    all_tasks = [t for wi in project.work_items for t in wi.tasks]
    id_to_code = {t.id: t.code for t in all_tasks}
    dep_edges: dict[str, str | None] = {}

    for wi in project.work_items:
        if wi.tasks:
            t_weight_sum = sum(t.weight_pct for t in wi.tasks)
            if abs(t_weight_sum - 100.0) > 0.1:
                issues.append(
                    DQIssue(
                        rule_code="DQ05",
                        severity="HIGH",
                        blocking=False,
                        entity_type="WORK_ITEM",
                        entity_id=wi.id,
                        entity_code=wi.code,
                        metric_name="work_item_tasks_weight_sum",
                        threshold_value="100.0%",
                        actual_value=f"{t_weight_sum:.2f}%",
                        message=f"Hạng mục {wi.code} ({wi.name}): Tổng trọng số công việc con bằng {t_weight_sum:.2f}%.",
                        recommendation="Hiệu chỉnh trọng số các công việc trong hạng mục về tổng 100%.",
                        evidence={"work_item_code": wi.code, "sum_weight_pct": round(t_weight_sum, 2)},
                    )
                )

        for t in wi.tasks:
            dep_edges[t.code] = id_to_code.get(t.predecessor_task_id) if t.predecessor_task_id else None

            if t.planned_end < t.planned_start:
                issues.append(
                    DQIssue(
                        rule_code="DQ02",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="planned_date_order",
                        threshold_value=f">= {t.planned_start.isoformat()}",
                        actual_value=t.planned_end.isoformat(),
                        message=f"Công việc {t.code}: planned_end ({t.planned_end}) < planned_start ({t.planned_start}).",
                        recommendation="Sửa lại mốc ngày kế hoạch của công việc.",
                        evidence={"task_code": t.code},
                    )
                )

            if t.actual_start and t.actual_end and t.actual_end < t.actual_start:
                issues.append(
                    DQIssue(
                        rule_code="DQ02",
                        severity="CRITICAL",
                        blocking=True,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="actual_date_order",
                        threshold_value=f">= {t.actual_start.isoformat()}",
                        actual_value=t.actual_end.isoformat(),
                        message=f"Công việc {t.code}: actual_end ({t.actual_end}) < actual_start ({t.actual_start}).",
                        recommendation="Sửa lại mốc ngày thực tế của công việc.",
                        evidence={"task_code": t.code},
                    )
                )

            if t.status == "COMPLETED" and t.actual_progress_pct < 100.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="status_vs_progress",
                        threshold_value="COMPLETED <=> 100%",
                        actual_value=f"{t.status} ({t.actual_progress_pct:.1f}%)",
                        message=f"Công việc {t.code}: Trạng thái COMPLETED nhưng tiến độ là {t.actual_progress_pct:.1f}%.",
                        recommendation="Đồng bộ trạng thái và % hoàn thành.",
                        evidence={"task_code": t.code, "status": t.status, "pct": t.actual_progress_pct},
                    )
                )
            elif t.actual_progress_pct == 100.0 and t.status != "COMPLETED":
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="status_vs_progress",
                        threshold_value="100% => COMPLETED",
                        actual_value=f"{t.status} (100%)",
                        message=f"Công việc {t.code}: Đạt 100% khối lượng nhưng trạng thái là {t.status}.",
                        recommendation="Cập nhật trạng thái công việc sang COMPLETED.",
                        evidence={"task_code": t.code, "status": t.status, "pct": 100.0},
                    )
                )
            elif t.status == "NOT_STARTED" and t.actual_progress_pct > 0.0:
                issues.append(
                    DQIssue(
                        rule_code="DQ07",
                        severity="MEDIUM",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="status_vs_progress",
                        threshold_value="NOT_STARTED => 0%",
                        actual_value=f"NOT_STARTED ({t.actual_progress_pct:.1f}%)",
                        message=f"Công việc {t.code}: Trạng thái NOT_STARTED nhưng đã có tiến độ {t.actual_progress_pct:.1f}%.",
                        recommendation="Cập nhật trạng thái sang IN_PROGRESS.",
                        evidence={"task_code": t.code, "status": t.status, "pct": t.actual_progress_pct},
                    )
                )

            # Quét PII trên ghi chú công việc & nhật ký
            combined_notes = [t.assignee_name or "", t.issue_note or ""]
            combined_notes.extend(log.issue_note or "" for log in t.progress_logs)
            red = redact_pii_text(" | ".join(combined_notes))
            if red.total_redactions > 0:
                pii_types = [f.pii_type for f in red.findings]
                issues.append(
                    DQIssue(
                        rule_code="DQ08",
                        severity="HIGH",
                        blocking=False,
                        entity_type="TASK",
                        entity_id=t.id,
                        entity_code=t.code,
                        metric_name="pii_exposure",
                        threshold_value="0 mẫu PII",
                        actual_value=f"{red.total_redactions} mẫu ({', '.join(pii_types)})",
                        message=(
                            f"Công việc {t.code}: Ghi chú chứa {red.total_redactions} thông tin nhạy cảm "
                            f"({', '.join(pii_types)}); sẽ tự động che khi gửi AI."
                        ),
                        recommendation="Tránh ghi SĐT/Email/CCCD/Số hợp đồng nội bộ trực tiếp vào ghi chú công trường.",
                        evidence={
                            "task_code": t.code,
                            "redaction_count": red.total_redactions,
                            "pii_types": pii_types,
                        },
                    )
                )

    for cyc in detect_dependency_cycles(dep_edges):
        lead = cyc[0]
        lead_task = next((t for t in all_tasks if t.code == lead), None)
        issues.append(
            DQIssue(
                rule_code="DQ06",
                severity="CRITICAL",
                blocking=True,
                entity_type="TASK",
                entity_id=lead_task.id if lead_task else 0,
                entity_code=lead,
                metric_name="dependency_dag",
                threshold_value="Đồ thị không chu trình (DAG)",
                actual_value=" -> ".join(cyc),
                message=f"Phát hiện vòng lặp phụ thuộc giữa các công việc: {' -> '.join(cyc)}.",
                recommendation="Chỉnh sửa lại quan hệ tiền nhiệm để loại bỏ chu trình.",
                evidence={"cycle": cyc},
            )
        )

    blocking_count = sum(1 for i in issues if i.blocking)
    return DataQualityReport(
        passed_gate=(blocking_count == 0),
        score=compute_dq_score(issues),
        blocking_count=blocking_count,
        warning_count=len(issues) - blocking_count,
        issues=issues,
    )
