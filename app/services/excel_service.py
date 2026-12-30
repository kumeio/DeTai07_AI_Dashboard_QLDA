"""Dịch vụ Nhập/Xuất Biểu mẫu Excel Công trình bằng openpyxl (Giai đoạn 3).

Tính năng chính:
- Sinh biểu mẫu Excel chuẩn 2 sheet (`TienDo_CongTrinh` + `HuongDan`) cho kỹ sư hiện trường.
- Đọc & kiểm định file Excel qua cổng Chất lượng dữ liệu `DQ01–DQ08` (hỗ trợ `dry_run` và cập nhật thực).
- Ghi nhận nguồn dữ liệu (`source_type='EXCEL_IMPORT'`, `source_ref='<filename>:dong_<row>'`) và `AuditLog`.
- Xuất sổ làm việc Excel 3 sheet (`TienDo_CongTrinh`, `TongQuan_KPI`, `CanhBao_ChanDoan`) tương thích 100% round-trip.
- Tạo bộ tệp mẫu thực tế trong `data/templates/` và `data/samples/`.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import AuditLog, ProgressLog, Project, Task, WorkItem
from app.services.data_quality import DataQualityReport, _parse_date_value, validate_import_rows
from app.services.rule_engine import evaluate_project_diagnostics, load_project_for_diagnostics

SHEET_PROGRESS = "TienDo_CongTrinh"
SHEET_KPI = "TongQuan_KPI"
SHEET_ALERTS = "CanhBao_ChanDoan"
SHEET_GUIDE = "HuongDan"

# 18 cột chuẩn của bảng cập nhật tiến độ công trình
STANDARD_COLUMNS: list[tuple[str, str, int]] = [
    ("work_item_code", "Mã hạng mục *", 15),
    ("work_item_name", "Tên hạng mục", 32),
    ("work_item_weight_pct", "Trọng số HM (%)", 16),
    ("code", "Mã công việc *", 15),
    ("name", "Tên công việc *", 36),
    ("assignee_name", "Người phụ trách *", 24),
    ("planned_start", "Bắt đầu KH *", 14),
    ("planned_end", "Kết thúc KH *", 14),
    ("actual_start", "Bắt đầu TT", 14),
    ("actual_end", "Kết thúc TT", 14),
    ("weight_pct", "Trọng số CV (%) *", 17),
    ("actual_progress_pct", "Tiến độ TT (%) *", 17),
    ("planned_qty", "Khối lượng KH", 15),
    ("actual_qty", "Khối lượng TT", 15),
    ("unit", "Đơn vị", 10),
    ("predecessor_code", "Mã CV tiền nhiệm", 17),
    ("status", "Trạng thái", 16),
    ("issue_note", "Ghi chú / Vướng mắc", 40),
]


def _normalize_header(raw: Any) -> str:
    if raw is None:
        return ""
    s = str(raw).replace("*", "").strip().lower()
    s = " ".join(s.split())
    return s


HEADER_LOOKUP: dict[str, str] = {}
for _field_key, _vi_label, _width in STANDARD_COLUMNS:
    HEADER_LOOKUP[_normalize_header(_field_key)] = _field_key
    HEADER_LOOKUP[_normalize_header(_vi_label)] = _field_key

# Bổ sung một số bí danh thường gặp
HEADER_LOOKUP.update(
    {
        "ma hang muc": "work_item_code",
        "ten hang muc": "work_item_name",
        "trong so hm": "work_item_weight_pct",
        "ma cong viec": "code",
        "ten cong viec": "name",
        "nguoi phu trach": "assignee_name",
        "bat dau kh": "planned_start",
        "ket thuc kh": "planned_end",
        "bat dau tt": "actual_start",
        "ket thuc tt": "actual_end",
        "trong so cv": "weight_pct",
        "tien do tt": "actual_progress_pct",
        "tien do (%)": "actual_progress_pct",
        "khoi luong kh": "planned_qty",
        "khoi luong tt": "actual_qty",
        "don vi": "unit",
        "ma cv tien nhiem": "predecessor_code",
        "tien nhiem": "predecessor_code",
        "trang thai": "status",
        "ghi chu": "issue_note",
    }
)


@dataclass
class ExcelImportResult:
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
    dq_report: DataQualityReport


def _thin_border() -> Border:
    thin = Side(border_style="thin", color="CBD5E1")
    return Border(left=thin, right=thin, top=thin, bottom=thin)


def _style_header_row(ws, row_idx: int, col_count: int) -> None:
    fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    border = _thin_border()
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[row_idx].height = 28


def _write_progress_sheet(
    ws,
    project_code: str,
    report_date: date,
    task_rows: list[dict[str, Any]],
) -> None:
    col_count = len(STANDARD_COLUMNS)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    title_cell = ws.cell(
        row=1,
        column=1,
        value="BẢNG CẬP NHẬT TIẾN ĐỘ THI CÔNG CÔNG TRÌNH — CÔNG TY CP XD-GT-DV-TM MIỀN NAM",
    )
    title_cell.font = Font(name="Calibri", size=13, bold=True, color="0F172A")
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.cell(row=2, column=1, value="Mã dự án:").font = Font(bold=True)
    ws.cell(row=2, column=2, value=project_code)
    ws.cell(row=2, column=4, value="Ngày báo cáo:").font = Font(bold=True)
    ws.cell(row=2, column=5, value=report_date.isoformat())

    # Dòng 3: Tiêu đề cột chuẩn
    for idx, (_key, label, width) in enumerate(STANDARD_COLUMNS, start=1):
        ws.cell(row=3, column=idx, value=label)
        ws.column_dimensions[get_column_letter(idx)].width = width
    _style_header_row(ws, row_idx=3, col_count=col_count)

    border = _thin_border()
    for r_offset, item in enumerate(task_rows, start=4):
        for c_idx, (key, _label, _w) in enumerate(STANDARD_COLUMNS, start=1):
            val = item.get(key)
            if isinstance(val, date):
                val = val.isoformat()
            cell = ws.cell(row=r_offset, column=c_idx, value=val)
            cell.border = border
            cell.alignment = Alignment(
                vertical="center",
                wrap_text=(key in {"name", "work_item_name", "issue_note"}),
            )

    ws.freeze_panes = "A4"


def _write_guide_sheet(ws) -> None:
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 76
    ws.cell(row=1, column=1, value="HƯỚNG DẪN NHẬP LIỆU & QUY TẮC KIỂM ĐỊNH (DQ01–DQ08)").font = Font(
        size=13, bold=True, color="1E3A8A"
    )
    guide_rows = [
        ("Các cột bắt buộc (*)", "Mã hạng mục, Mã công việc, Tên công việc, Người phụ trách, Bắt đầu KH, Kết thúc KH, Trọng số CV (%), Tiến độ TT (%)."),
        ("Định dạng ngày", "Chuẩn ISO YYYY-MM-DD (ví dụ: 2026-04-20) hoặc DD/MM/YYYY."),
        ("Trạng thái hợp lệ", "NOT_STARTED (chưa bắt đầu), IN_PROGRESS (đang thi công), COMPLETED (hoàn thành 100%), BLOCKED (tạm dừng do vướng mắc)."),
        ("Trọng số WBS (DQ05)", "Tổng trọng số công việc trong mỗi hạng mục nên bằng 100%; tổng trọng số các hạng mục bằng 100%."),
        ("Phụ thuộc DAG (DQ06)", "Cột 'Mã CV tiền nhiệm' phải trỏ tới một mã công việc hợp lệ trong dự án và không tạo vòng lặp (A -> B -> A)."),
        ("Bảo mật dữ liệu (DQ08)", "Không ghi số CCCD, SĐT cá nhân, Email riêng hoặc mã hợp đồng mật vào cột Ghi chú theo quy định Mục X."),
    ]
    border = _thin_border()
    for idx, (k, v) in enumerate(guide_rows, start=3):
        c1 = ws.cell(row=idx, column=1, value=k)
        c2 = ws.cell(row=idx, column=2, value=v)
        c1.font = Font(bold=True)
        c1.border = border
        c2.border = border
        c2.alignment = Alignment(wrap_text=True)


def build_template_workbook_bytes(
    project_code: str = "DA-GT-2026-01",
    report_date: date | None = None,
    sample_rows: list[dict[str, Any]] | None = None,
) -> bytes:
    """Sinh file Excel biểu mẫu chuẩn 2 sheet dưới dạng bytes."""
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_PROGRESS

    eff_date = report_date or settings.default_as_of_date
    default_rows = sample_rows if sample_rows is not None else [
        {
            "work_item_code": "HM-01",
            "work_item_name": "Chuẩn bị mặt bằng & Khảo sát địa hình",
            "work_item_weight_pct": 100.0,
            "code": "T-MAU-01",
            "name": "Khảo sát đo đạc hiện trạng tuyến",
            "assignee_name": "KS. Nguyễn Minh An",
            "planned_start": "2026-03-01",
            "planned_end": "2026-03-10",
            "actual_start": "2026-03-01",
            "actual_end": "2026-03-10",
            "weight_pct": 40.0,
            "actual_progress_pct": 100.0,
            "planned_qty": 2400.0,
            "actual_qty": 2400.0,
            "unit": "m",
            "predecessor_code": "",
            "status": "COMPLETED",
            "issue_note": "Hoàn thành đúng tiến độ.",
        },
        {
            "work_item_code": "HM-01",
            "work_item_name": "Chuẩn bị mặt bằng & Khảo sát địa hình",
            "work_item_weight_pct": 100.0,
            "code": "T-MAU-02",
            "name": "Phát quang mặt bằng & lắp biển báo ATGT",
            "assignee_name": "Đội Thi công số 1",
            "planned_start": "2026-03-11",
            "planned_end": "2026-03-25",
            "actual_start": "2026-03-11",
            "actual_end": "",
            "weight_pct": 60.0,
            "actual_progress_pct": 55.0,
            "planned_qty": 12000.0,
            "actual_qty": 6600.0,
            "unit": "m2",
            "predecessor_code": "T-MAU-01",
            "status": "IN_PROGRESS",
            "issue_note": "Đang triển khai bình thường.",
        },
    ]

    _write_progress_sheet(ws, project_code=project_code, report_date=eff_date, task_rows=default_rows)
    ws_guide = wb.create_sheet(title=SHEET_GUIDE)
    _write_guide_sheet(ws_guide)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell_to_clean_value(val: Any) -> Any:
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, str):
        return val.strip()
    return val


def parse_progress_excel(file_bytes: bytes) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Đọc dữ liệu từ workbook Excel và ánh xạ về danh sách dict chuẩn kèm `row_number`."""
    wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb[SHEET_PROGRESS] if SHEET_PROGRESS in wb.sheetnames else wb.active

    header_row_idx: int | None = None
    col_map: dict[int, str] = {}
    meta: dict[str, Any] = {"sheet_name": ws.title}

    # Quét 12 dòng đầu để lấy metadata (dòng 2) và tìm dòng tiêu đề cột
    max_scan = min(12, ws.max_row)
    for r in range(1, max_scan + 1):
        row_vals = [ws.cell(row=r, column=c).value for c in range(1, ws.max_column + 1)]
        normalized = [_normalize_header(v) for v in row_vals]

        # Trích xuất metadata nếu có
        for idx_c, norm_val in enumerate(normalized):
            if norm_val in {"mã dự án:", "ma du an:"} and idx_c + 1 < len(row_vals):
                meta["project_code"] = str(row_vals[idx_c + 1] or "").strip()
            if norm_val in {"ngày báo cáo:", "ngay bao cao:"} and idx_c + 1 < len(row_vals):
                parsed_d = _parse_date_value(_cell_to_clean_value(row_vals[idx_c + 1]))
                if parsed_d:
                    meta["report_date"] = parsed_d

        matched_cols: dict[int, str] = {}
        for idx_c, norm_val in enumerate(normalized, start=1):
            if norm_val in HEADER_LOOKUP:
                matched_cols[idx_c] = HEADER_LOOKUP[norm_val]

        if "code" in matched_cols.values() and len(matched_cols) >= 4:
            header_row_idx = r
            col_map = matched_cols
            break

    if header_row_idx is None:
        raise ValueError(
            "Không tìm thấy dòng tiêu đề hợp lệ trong file Excel (cần có cột 'Mã công việc' / 'code')."
        )

    rows: list[dict[str, Any]] = []
    for r in range(header_row_idx + 1, ws.max_row + 1):
        row_dict: dict[str, Any] = {"row_number": r}
        non_empty = False
        for c_idx, field_key in col_map.items():
            raw_val = _cell_to_clean_value(ws.cell(row=r, column=c_idx).value)
            if raw_val is not None and str(raw_val).strip() != "":
                non_empty = True
            row_dict[field_key] = raw_val
        if non_empty:
            rows.append(row_dict)

    return rows, meta


def import_progress_excel(
    db: Session,
    project_id: int,
    file_bytes: bytes,
    filename: str = "upload.xlsx",
    report_date: date | None = None,
    user_id: int | None = None,
    dry_run: bool = False,
) -> ExcelImportResult:
    """Nhập & cập nhật tiến độ dự án từ file Excel, có kiểm định cổng DQ01–DQ08."""
    project = load_project_for_diagnostics(db, project_id)
    if not project:
        raise ValueError(f"Không tìm thấy dự án ID={project_id}")

    rows, meta = parse_progress_excel(file_bytes)
    eff_report_date = report_date or meta.get("report_date") or settings.default_as_of_date

    # Chuẩn bị ngữ cảnh CSDL hiện có để hỗ trợ cả import đầy đủ và cập nhật từng phần
    existing_tasks = [t for wi in project.work_items for t in wi.tasks]
    id_to_code = {t.id: t.code for t in existing_tasks}
    existing_project_edges: dict[str, str | None] = {
        t.code: (id_to_code.get(t.predecessor_task_id) if t.predecessor_task_id else None)
        for t in existing_tasks
    }
    existing_wi_tasks: dict[str, dict[str, float]] = {
        wi.code: {t.code: t.weight_pct for t in wi.tasks}
        for wi in project.work_items
    }
    existing_wi_weights: dict[str, float] = {
        wi.code: wi.weight_pct for wi in project.work_items
    }

    # Tìm tập mã công việc đã thuộc các dự án KHÁC (tránh lỗi trùng UNIQUE toàn cục)
    other_codes_rows = (
        db.query(Task.code)
        .join(WorkItem, Task.work_item_id == WorkItem.id)
        .filter(WorkItem.project_id != project.id)
        .all()
    )
    foreign_codes = {r[0] for r in other_codes_rows}

    dq_report = validate_import_rows(
        rows=rows,
        project_code=project.code,
        existing_project_edges=existing_project_edges,
        existing_wi_tasks=existing_wi_tasks,
        existing_wi_weights=existing_wi_weights,
        foreign_task_codes=foreign_codes,
    )

    if not dq_report.passed_gate or dry_run:
        return ExcelImportResult(
            imported=False,
            dry_run=dry_run,
            project_id=project.id,
            project_code=project.code,
            filename=filename,
            report_date=eff_report_date,
            total_rows=len(rows),
            created_work_items=0,
            created_tasks=0,
            updated_tasks=0,
            logs_created=0,
            dq_report=dq_report,
        )

    # Cổng DQ đạt (0 lỗi chặn) & dry_run=False -> Thực hiện Upsert nguyên tử
    wi_by_code: dict[str, WorkItem] = {wi.code: wi for wi in project.work_items}
    task_by_code: dict[str, Task] = {t.code: t for t in existing_tasks}
    next_sort_order = max((wi.sort_order for wi in project.work_items), default=0) + 1

    created_wi = 0
    created_tasks = 0
    updated_tasks = 0
    logs_created = 0
    pending_preds: list[tuple[Task, str | None]] = []

    for row in rows:
        row_no = int(row.get("row_number", 0))
        wi_code = str(row["work_item_code"]).strip()
        wi_name = str(row.get("work_item_name") or "").strip() or f"Hạng mục {wi_code}"
        raw_wi_weight = row.get("work_item_weight_pct")
        wi_weight = (
            float(raw_wi_weight)
            if (raw_wi_weight is not None and str(raw_wi_weight).strip() != "")
            else None
        )

        wi = wi_by_code.get(wi_code)
        if wi is None:
            wi = WorkItem(
                project_id=project.id,
                code=wi_code,
                name=wi_name,
                weight_pct=wi_weight if (wi_weight and 0 < wi_weight <= 100) else 10.0,
                sort_order=next_sort_order,
            )
            next_sort_order += 1
            db.add(wi)
            db.flush()
            wi_by_code[wi_code] = wi
            created_wi += 1
        else:
            if row.get("work_item_name") and str(row["work_item_name"]).strip():
                wi.name = str(row["work_item_name"]).strip()
            if wi_weight and 0 < wi_weight <= 100:
                wi.weight_pct = wi_weight

        t_code = str(row["code"]).strip()
        t_name = str(row["name"]).strip()
        assignee = str(row["assignee_name"]).strip()
        p_start = _parse_date_value(row["planned_start"])
        p_end = _parse_date_value(row["planned_end"])
        a_start = _parse_date_value(row.get("actual_start"))
        a_end = _parse_date_value(row.get("actual_end"))
        assert p_start is not None and p_end is not None

        weight = float(row.get("weight_pct") if row.get("weight_pct") not in (None, "") else 10.0)
        pct = float(
            row.get("actual_progress_pct")
            if row.get("actual_progress_pct") not in (None, "")
            else 0.0
        )
        p_qty = float(row.get("planned_qty") if row.get("planned_qty") not in (None, "") else 0.0)
        a_qty = float(row.get("actual_qty") if row.get("actual_qty") not in (None, "") else 0.0)
        unit = str(row.get("unit") or "%").strip() or "%"
        raw_status = str(row.get("status") or "").strip().upper()
        if raw_status not in {"NOT_STARTED", "IN_PROGRESS", "COMPLETED", "BLOCKED"}:
            if pct >= 100.0:
                raw_status = "COMPLETED"
            elif pct > 0.0:
                raw_status = "IN_PROGRESS"
            else:
                raw_status = "NOT_STARTED"

        note = str(row.get("issue_note") or "").strip() or None
        if pct > 0.0 and a_start is None:
            a_start = eff_report_date
        if pct >= 100.0 and a_end is None:
            a_end = eff_report_date

        task = task_by_code.get(t_code)
        if task is None:
            task = Task(
                work_item_id=wi.id,
                code=t_code,
                name=t_name,
                assignee_name=assignee,
                planned_start=p_start,
                planned_end=p_end,
                actual_start=a_start,
                actual_end=a_end,
                weight_pct=weight,
                actual_progress_pct=pct,
                planned_qty=p_qty,
                actual_qty=a_qty,
                unit=unit,
                status=raw_status,
                blocked_since=eff_report_date if raw_status == "BLOCKED" else None,
                issue_note=note,
            )
            db.add(task)
            db.flush()
            task_by_code[t_code] = task
            created_tasks += 1
        else:
            task.work_item_id = wi.id
            task.name = t_name
            task.assignee_name = assignee
            task.planned_start = p_start
            task.planned_end = p_end
            if a_start is not None:
                task.actual_start = a_start
            if a_end is not None:
                task.actual_end = a_end
            task.weight_pct = weight
            task.actual_progress_pct = pct
            task.planned_qty = p_qty
            task.actual_qty = a_qty
            task.unit = unit
            if raw_status == "BLOCKED" and task.status != "BLOCKED":
                task.blocked_since = eff_report_date
            elif raw_status != "BLOCKED":
                task.blocked_since = None
            task.status = raw_status
            if note is not None:
                task.issue_note = note
            updated_tasks += 1

        pred_code = str(row.get("predecessor_code") or "").strip() or None
        pending_preds.append((task, pred_code))

        db.add(
            ProgressLog(
                task_id=task.id,
                report_date=eff_report_date,
                reported_pct=pct,
                reported_qty=a_qty,
                issue_note=note,
                source_type="EXCEL_IMPORT",
                source_ref=f"{filename}:dong_{row_no}",
                created_by=user_id,
            )
        )
        logs_created += 1

    # Lượt 2: Gán khóa ngoại tiền nhiệm
    for task_obj, pred_code in pending_preds:
        if pred_code and pred_code in task_by_code:
            task_obj.predecessor_task_id = task_by_code[pred_code].id
        elif pred_code is None:
            task_obj.predecessor_task_id = None

    db.add(
        AuditLog(
            user_id=user_id,
            action="IMPORT_EXCEL",
            target_type="PROJECT",
            target_id=project.id,
            detail_json=json.dumps(
                {
                    "filename": filename,
                    "report_date": eff_report_date.isoformat(),
                    "total_rows": len(rows),
                    "created_work_items": created_wi,
                    "created_tasks": created_tasks,
                    "updated_tasks": updated_tasks,
                    "logs_created": logs_created,
                    "dq_score": dq_report.score,
                    "warning_count": dq_report.warning_count,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    return ExcelImportResult(
        imported=True,
        dry_run=False,
        project_id=project.id,
        project_code=project.code,
        filename=filename,
        report_date=eff_report_date,
        total_rows=len(rows),
        created_work_items=created_wi,
        created_tasks=created_tasks,
        updated_tasks=updated_tasks,
        logs_created=logs_created,
        dq_report=dq_report,
    )


def export_project_excel(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
) -> bytes:
    """Xuất báo cáo tổng hợp tiến độ & chẩn đoán dự án ra file Excel 3 sheet."""
    project = load_project_for_diagnostics(db, project_id)
    if not project:
        raise ValueError(f"Không tìm thấy dự án ID={project_id}")

    eff_date = as_of_date or settings.default_as_of_date
    ev = evaluate_project_diagnostics(project=project, as_of_date=eff_date)

    all_tasks = [t for wi in project.work_items for t in wi.tasks]
    id_to_code = {t.id: t.code for t in all_tasks}

    # Sheet 1: TienDo_CongTrinh (tương thích 100% round-trip re-import)
    wb = Workbook()
    ws_prog = wb.active
    ws_prog.title = SHEET_PROGRESS

    task_rows: list[dict[str, Any]] = []
    for wi in sorted(project.work_items, key=lambda w: (w.sort_order, w.code)):
        for t in sorted(wi.tasks, key=lambda item: item.code):
            task_rows.append(
                {
                    "work_item_code": wi.code,
                    "work_item_name": wi.name,
                    "work_item_weight_pct": wi.weight_pct,
                    "code": t.code,
                    "name": t.name,
                    "assignee_name": t.assignee_name,
                    "planned_start": t.planned_start.isoformat(),
                    "planned_end": t.planned_end.isoformat(),
                    "actual_start": t.actual_start.isoformat() if t.actual_start else "",
                    "actual_end": t.actual_end.isoformat() if t.actual_end else "",
                    "weight_pct": t.weight_pct,
                    "actual_progress_pct": t.actual_progress_pct,
                    "planned_qty": t.planned_qty,
                    "actual_qty": t.actual_qty,
                    "unit": t.unit,
                    "predecessor_code": id_to_code.get(t.predecessor_task_id, "")
                    if t.predecessor_task_id
                    else "",
                    "status": t.status,
                    "issue_note": t.issue_note or "",
                }
            )
    _write_progress_sheet(ws_prog, project_code=project.code, report_date=eff_date, task_rows=task_rows)

    # Sheet 2: TongQuan_KPI
    ws_kpi = wb.create_sheet(title=SHEET_KPI)
    ws_kpi.column_dimensions["A"].width = 24
    ws_kpi.column_dimensions["B"].width = 40
    ws_kpi.column_dimensions["C"].width = 16
    ws_kpi.column_dimensions["D"].width = 16
    ws_kpi.column_dimensions["E"].width = 16
    ws_kpi.column_dimensions["F"].width = 16
    ws_kpi.column_dimensions["G"].width = 16

    ws_kpi.cell(
        row=1,
        column=1,
        value=f"BÁO CÁO TỔNG QUAN TIẾN ĐỘ & CHẨN ĐOÁN DỰ ÁN: {project.code}",
    ).font = Font(size=13, bold=True, color="1E3A8A")

    summary_pairs = [
        ("Tên dự án", project.name),
        ("Địa điểm", project.location),
        ("Mã chủ đầu tư (ẩn danh)", project.client_code),
        ("Ngày mốc chẩn đoán", eff_date.isoformat()),
        ("Tiến độ Kế hoạch (%)", f"{ev.planned_pct:.2f}%"),
        ("Tiến độ Thực tế (%)", f"{ev.actual_pct:.2f}%"),
        ("Độ lệch tiến độ (SV%)", f"{ev.schedule_variance_pct:+.2f}%"),
        ("Chỉ số hiệu suất tiến độ (SPI)", f"{ev.spi:.2f}"),
        ("Điểm sức khỏe dự án", f"{ev.health_score:.2f}/100 ({ev.health_status})"),
        ("Điểm chất lượng dữ liệu", f"{ev.data_quality_score:.2f}/100"),
        ("Tổng số cảnh báo", f"{len(ev.alerts)} (CRITICAL={ev.critical_count}, HIGH={ev.high_count}, MEDIUM={ev.medium_count})"),
    ]
    border = _thin_border()
    for idx, (label, val) in enumerate(summary_pairs, start=3):
        c1 = ws_kpi.cell(row=idx, column=1, value=label)
        c2 = ws_kpi.cell(row=idx, column=2, value=val)
        c1.font = Font(bold=True)
        c1.border = border
        c2.border = border

    wi_header_row = 16
    wi_headers = [
        "Mã hạng mục",
        "Tên hạng mục",
        "Trọng số (%)",
        "Kế hoạch (%)",
        "Thực tế (%)",
        "Độ lệch SV (%)",
        "SPI",
    ]
    for c_idx, h in enumerate(wi_headers, start=1):
        ws_kpi.cell(row=wi_header_row, column=c_idx, value=h)
    _style_header_row(ws_kpi, wi_header_row, len(wi_headers))

    for r_idx, wim in enumerate(ev.work_item_metrics, start=wi_header_row + 1):
        vals = [
            wim.code,
            wim.name,
            wim.weight_pct,
            wim.planned_pct,
            wim.actual_pct,
            wim.sv_pct,
            wim.spi,
        ]
        for c_idx, v in enumerate(vals, start=1):
            cell = ws_kpi.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border

    # Sheet 3: CanhBao_ChanDoan
    ws_alerts = wb.create_sheet(title=SHEET_ALERTS)
    alert_cols = [
        ("Mã quy tắc", 14),
        ("Mức độ", 14),
        ("Loại đối tượng", 16),
        ("Mã đối tượng", 16),
        ("Ngưỡng quy định", 28),
        ("Giá trị thực tế", 28),
        ("Nội dung cảnh báo", 48),
        ("Khuyến nghị điều hành", 42),
    ]
    for c_idx, (h, width) in enumerate(alert_cols, start=1):
        ws_alerts.cell(row=1, column=c_idx, value=h)
        ws_alerts.column_dimensions[get_column_letter(c_idx)].width = width
    _style_header_row(ws_alerts, 1, len(alert_cols))

    sev_fills = {
        "CRITICAL": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        "HIGH": PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid"),
        "MEDIUM": PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid"),
    }

    for r_idx, a in enumerate(ev.alerts, start=2):
        vals = [
            a.rule_code,
            a.severity,
            a.entity_type,
            a.entity_code,
            a.threshold_value,
            a.actual_value,
            a.message,
            a.recommendation,
        ]
        fill = sev_fills.get(a.severity)
        for c_idx, v in enumerate(vals, start=1):
            cell = ws_alerts.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=(c_idx >= 5))
            if fill and c_idx <= 2:
                cell.fill = fill

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_sample_excel_files() -> dict[str, Path]:
    """Tạo bộ 3 file Excel chuẩn trong `data/templates/` và `data/samples/` để demo & kiểm thử."""
    templates_dir = settings.data_dir / "templates"
    samples_dir = settings.data_dir / "samples"
    templates_dir.mkdir(parents=True, exist_ok=True)
    samples_dir.mkdir(parents=True, exist_ok=True)

    # 1. Biểu mẫu trống có ví dụ minh họa + Hướng dẫn
    tpl_path = templates_dir / "Mau_Nhap_TienDo_DuAn.xlsx"
    tpl_path.write_bytes(build_template_workbook_bytes())

    # 2. Bản cập nhật tiến độ hợp lệ (Tuần tiếp theo ngày 2026-04-27 cho DA-GT-2026-01)
    valid_update_rows = [
        {
            "work_item_code": "HM-02",
            "work_item_name": "Đào đắp nền đường & Hệ thống cống thoát nước",
            "work_item_weight_pct": 30.0,
            "code": "T-06",
            "name": "Lắp đặt tuyến cống hộp bê tông cốt thép D1200",
            "assignee_name": "KS. Trần Quốc Bình",
            "planned_start": "2026-03-23",
            "planned_end": "2026-04-11",
            "actual_start": "2026-03-25",
            "actual_end": "",
            "weight_pct": 25.0,
            "actual_progress_pct": 92.0,
            "planned_qty": 950.0,
            "actual_qty": 874.0,
            "unit": "md",
            "predecessor_code": "T-04",
            "status": "IN_PROGRESS",
            "issue_note": "Đã nhận đủ đốt cống bổ sung và lắp đặt đạt 92%.",
        },
        {
            "work_item_code": "HM-03",
            "work_item_name": "Thi công móng cấp phối & Mặt đường bê tông nhựa",
            "work_item_weight_pct": 35.0,
            "code": "T-10",
            "name": "Vận chuyển & tập kết đá dăm cấp phối về bãi",
            "assignee_name": "KS. Trần Quốc Bình",
            "planned_start": "2026-04-14",
            "planned_end": "2026-04-26",
            "actual_start": "2026-04-21",
            "actual_end": "",
            "weight_pct": 15.0,
            "actual_progress_pct": 65.0,
            "planned_qty": 4200.0,
            "actual_qty": 2730.0,
            "unit": "m3",
            "predecessor_code": "T-05",
            "status": "IN_PROGRESS",
            "issue_note": "Đã huy động đoàn xe tập kết được 2.730 m3 đá dăm.",
        },
        {
            "work_item_code": "HM-03",
            "work_item_name": "Thi công móng cấp phối & Mặt đường bê tông nhựa",
            "work_item_weight_pct": 35.0,
            "code": "T-13",
            "name": "Tưới nhựa thấm bám & hoàn thiện lề đường đoạn 1",
            "assignee_name": "KS. Trần Quốc Bình",
            "planned_start": "2026-04-10",
            "planned_end": "2026-05-12",
            "actual_start": "2026-04-10",
            "actual_end": "",
            "weight_pct": 15.0,
            "actual_progress_pct": 40.0,
            "planned_qty": 12000.0,
            "actual_qty": 4800.0,
            "unit": "m2",
            "predecessor_code": "T-11",
            "status": "IN_PROGRESS",
            "issue_note": "Điện lực đã di dời xong 02 trụ điện hạ thế, tái thi công bình thường.",
        },
    ]
    valid_path = samples_dir / "CapNhat_TienDo_HopLe.xlsx"
    valid_path.write_bytes(
        build_template_workbook_bytes(
            project_code="DA-GT-2026-01",
            report_date=date(2026, 4, 27),
            sample_rows=valid_update_rows,
        )
    )

    # 3. File Excel cố tình gài đủ 8 lỗi DQ01–DQ08 để demo kiểm định đầu vào
    faulty_rows = [
        {
            "work_item_code": "HM-LOI",
            "work_item_weight_pct": 75.0,  # DQ05
            "code": "T-LOI-01",
            "name": "",  # DQ01 (thiếu tên)
            "assignee_name": "KS. A (0909.888.777)",  # DQ08 (PII SĐT)
            "planned_start": "2026-04-25",
            "planned_end": "2026-04-10",  # DQ02 (kết thúc < bắt đầu)
            "weight_pct": 40.0,  # DQ05
            "actual_progress_pct": 125.0,  # DQ03 (>100%)
            "status": "COMPLETED",
            "predecessor_code": "T-LOI-02",  # DQ06 (vòng lặp với T-LOI-02)
            "issue_note": "Email: ks.a@example.vn | CCCD: 079099112233",
        },
        {
            "work_item_code": "HM-LOI",
            "work_item_weight_pct": 75.0,
            "code": "T-LOI-02",
            "name": "Công việc lỗi mâu thuẫn trạng thái & vòng lặp",
            "assignee_name": "KS. B",
            "planned_start": "2026-04-01",
            "planned_end": "2026-04-20",
            "weight_pct": 25.0,
            "actual_progress_pct": 55.0,
            "status": "COMPLETED",  # DQ07 (COMPLETED nhưng mới 55%)
            "predecessor_code": "T-LOI-01",  # DQ06 (chu trình)
            "issue_note": "Hợp đồng số: HD-MAT-2026/99",
        },
        {
            "work_item_code": "HM-LOI",
            "work_item_weight_pct": 75.0,
            "code": "T-LOI-02",  # DQ04 (trùng mã công việc)
            "name": "Dòng bị trùng mã công việc",
            "assignee_name": "KS. B",
            "planned_start": "2026-04-01",
            "planned_end": "2026-04-20",
            "weight_pct": 10.0,
            "actual_progress_pct": 0.0,
            "status": "NOT_STARTED",
            "predecessor_code": "",
            "issue_note": "",
        },
    ]
    faulty_path = samples_dir / "DuLieu_Loi_ChanDoan_DQ.xlsx"
    faulty_path.write_bytes(
        build_template_workbook_bytes(
            project_code="DA-GT-2026-01",
            report_date=date(2026, 4, 20),
            sample_rows=faulty_rows,
        )
    )

    return {
        "template": tpl_path,
        "valid_sample": valid_path,
        "faulty_sample": faulty_path,
    }
