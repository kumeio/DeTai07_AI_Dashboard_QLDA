"""Sinh Bài tập Thực hành 15 Công việc (Mục 3 Hướng dẫn Thực hành Đề tài 07).

Đầu ra:
1. data/samples/BaiTap_ThucHanh_15_CongViec.xlsx (3 sheet: TienDo_CongTrinh, ThongKe_15_CongViec, HuongDan)
2. docs/07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md (Bài 3.1–3.5 kèm bảng kiểm chứng 5 câu tóm tắt AI)

Chạy:
    .venv/bin/python scripts/generate_practice_exercise.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.config import settings
from app.services.data_quality import validate_import_rows
from app.services.excel_service import SHEET_GUIDE, SHEET_PROGRESS, STANDARD_COLUMNS
from app.services.rule_engine import compute_task_planned_pct

AS_OF_DATE = date(2026, 4, 20)
PROJECT_CODE = "DA-BT-2026-15"
PROJECT_NAME = "Xây dựng Khu Nhà Điều hành & Hạ tầng Kỹ thuật Mẫu (Bài tập 15 CV)"

# 3 hạng mục (30% + 40% + 30% = 100%) và đúng 15 công việc (BT-01..BT-15)
# Phân loại loại trừ lẫn nhau để thuận tiện chấm bài:
# - Đúng hạn: 9 CV (4 COMPLETED + 3 IN_PROGRESS đúng hạn có mốc sắp đến ≤ 14 ngày + 2 NOT_STARTED tương lai)
# - Trễ hạn / Bị chặn: 4 CV (BT-06 R01, BT-07 R02, BT-10 R04, BT-11 R10)
# - Chưa cập nhật (> 7 ngày / R05): 2 CV (BT-08 cập nhật lần cuối 2026-04-06, BT-13 cập nhật lần cuối 2026-04-08)
PRACTICE_TASKS: list[dict[str, Any]] = [
    # --- HM-01 (30%): Chuẩn bị & Móng (tổng trọng số CV = 100%) ---
    {
        "work_item_code": "HM-01",
        "work_item_name": "Chuẩn bị mặt bằng & Kết cấu móng",
        "work_item_weight_pct": 30.0,
        "code": "BT-01",
        "name": "Khảo sát địa chất và bàn giao tim mốc",
        "assignee_name": "KS. Lê Minh Tuấn",
        "planned_start": date(2026, 3, 2),
        "planned_end": date(2026, 3, 12),
        "actual_start": date(2026, 3, 2),
        "actual_end": date(2026, 3, 11),
        "weight_pct": 20.0,
        "actual_progress_pct": 100.0,
        "planned_qty": 1.0,
        "actual_qty": 1.0,
        "unit": "hồ sơ",
        "predecessor_code": "",
        "status": "COMPLETED",
        "issue_note": "Đã nghiệm thu tim mốc.",
        "last_update": date(2026, 3, 11),
        "category": "ON_TRACK",
        "rule_hint": "Hoàn thành",
    },
    {
        "work_item_code": "HM-01",
        "work_item_name": "Chuẩn bị mặt bằng & Kết cấu móng",
        "work_item_weight_pct": 30.0,
        "code": "BT-02",
        "name": "Rào chắn tạm và dựng lán trại chỉ huy",
        "assignee_name": "Đội XD-01",
        "planned_start": date(2026, 3, 10),
        "planned_end": date(2026, 3, 20),
        "actual_start": date(2026, 3, 10),
        "actual_end": date(2026, 3, 19),
        "weight_pct": 15.0,
        "actual_progress_pct": 100.0,
        "planned_qty": 120.0,
        "actual_qty": 120.0,
        "unit": "m",
        "predecessor_code": "BT-01",
        "status": "COMPLETED",
        "issue_note": "Đảm bảo an toàn lao động.",
        "last_update": date(2026, 3, 19),
        "category": "ON_TRACK",
        "rule_hint": "Hoàn thành",
    },
    {
        "work_item_code": "HM-01",
        "work_item_name": "Chuẩn bị mặt bằng & Kết cấu móng",
        "work_item_weight_pct": 30.0,
        "code": "BT-03",
        "name": "Đào đất hố móng và đắp cát lót",
        "assignee_name": "Đội XD-01",
        "planned_start": date(2026, 3, 20),
        "planned_end": date(2026, 4, 2),
        "actual_start": date(2026, 3, 20),
        "actual_end": date(2026, 4, 1),
        "weight_pct": 25.0,
        "actual_progress_pct": 100.0,
        "planned_qty": 450.0,
        "actual_qty": 450.0,
        "unit": "m3",
        "predecessor_code": "BT-02",
        "status": "COMPLETED",
        "issue_note": "Đạt cao độ thiết kế.",
        "last_update": date(2026, 4, 1),
        "category": "ON_TRACK",
        "rule_hint": "Hoàn thành",
    },
    {
        "work_item_code": "HM-01",
        "work_item_name": "Chuẩn bị mặt bằng & Kết cấu móng",
        "work_item_weight_pct": 30.0,
        "code": "BT-04",
        "name": "Gia công lắp dựng cốt thép đài móng",
        "assignee_name": "KS. Phạm Quốc Huy",
        "planned_start": date(2026, 4, 2),
        "planned_end": date(2026, 4, 14),
        "actual_start": date(2026, 4, 2),
        "actual_end": date(2026, 4, 13),
        "weight_pct": 20.0,
        "actual_progress_pct": 100.0,
        "planned_qty": 18.0,
        "actual_qty": 18.0,
        "unit": "tấn",
        "predecessor_code": "BT-03",
        "status": "COMPLETED",
        "issue_note": "Đã kiểm tra TVGS trước khi đổ bê tông.",
        "last_update": date(2026, 4, 13),
        "category": "ON_TRACK",
        "rule_hint": "Hoàn thành",
    },
    {
        "work_item_code": "HM-01",
        "work_item_name": "Chuẩn bị mặt bằng & Kết cấu móng",
        "work_item_weight_pct": 30.0,
        "code": "BT-05",
        "name": "Đổ bê tông móng và bảo dưỡng ẩm",
        "assignee_name": "KS. Phạm Quốc Huy",
        "planned_start": date(2026, 4, 14),
        "planned_end": date(2026, 4, 24),
        "actual_start": date(2026, 4, 14),
        "actual_end": None,
        "weight_pct": 20.0,
        "actual_progress_pct": 65.0,
        "planned_qty": 160.0,
        "actual_qty": 104.0,
        "unit": "m3",
        "predecessor_code": "BT-04",
        "status": "IN_PROGRESS",
        "issue_note": "Đang bảo dưỡng ẩm theo quy trình (còn 4 ngày đến hạn).",
        "last_update": date(2026, 4, 19),
        "category": "ON_TRACK",
        "rule_hint": "Đúng hạn / Mốc sắp đến",
    },
    # --- HM-02 (40%): Thân & Hạ tầng thoát nước (tổng trọng số CV = 100%) ---
    {
        "work_item_code": "HM-02",
        "work_item_name": "Kết cấu thân & Hệ thống thoát nước",
        "work_item_weight_pct": 40.0,
        "code": "BT-06",
        "name": "Lắp đặt cống thoát nước D800 trục chính",
        "assignee_name": "Đội HT-02",
        "planned_start": date(2026, 3, 25),
        "planned_end": date(2026, 4, 12),
        "actual_start": date(2026, 3, 26),
        "actual_end": None,
        "weight_pct": 25.0,
        "actual_progress_pct": 70.0,
        "planned_qty": 200.0,
        "actual_qty": 140.0,
        "unit": "m",
        "predecessor_code": "BT-02",
        "status": "IN_PROGRESS",
        "issue_note": "Quá hạn 8 ngày do xe cẩu cấp cống đến trễ.",
        "last_update": date(2026, 4, 19),
        "category": "DELAYED",
        "rule_hint": "R01 (Quá hạn 8 ngày)",
    },
    {
        "work_item_code": "HM-02",
        "work_item_name": "Kết cấu thân & Hệ thống thoát nước",
        "work_item_weight_pct": 40.0,
        "code": "BT-07",
        "name": "Thi công cột và dầm sàn tầng 1",
        "assignee_name": "KS. Trần Văn Đức",
        "planned_start": date(2026, 4, 1),
        "planned_end": date(2026, 5, 1),
        "actual_start": date(2026, 4, 3),
        "actual_end": None,
        "weight_pct": 25.0,
        "actual_progress_pct": 35.0,
        "planned_qty": 120.0,
        "actual_qty": 42.0,
        "unit": "m3",
        "predecessor_code": "BT-03",
        "status": "IN_PROGRESS",
        "issue_note": "Chậm tiến độ do mưa lớn 3 buổi chiều.",
        "last_update": date(2026, 4, 19),
        "category": "DELAYED",
        "rule_hint": "R02 (Chậm nghiêm trọng)",
    },
    {
        "work_item_code": "HM-02",
        "work_item_name": "Kết cấu thân & Hệ thống thoát nước",
        "work_item_weight_pct": 40.0,
        "code": "BT-08",
        "name": "Xây tường bao che khu hành chính",
        "assignee_name": "Đội HT-02",
        "planned_start": date(2026, 4, 2),
        "planned_end": date(2026, 5, 12),
        "actual_start": date(2026, 4, 2),
        "actual_end": None,
        "weight_pct": 15.0,
        "actual_progress_pct": 45.0,
        "planned_qty": 300.0,
        "actual_qty": 135.0,
        "unit": "m2",
        "predecessor_code": "BT-03",
        "status": "IN_PROGRESS",
        "issue_note": "Chưa nộp báo cáo tiến độ tuần mới.",
        "last_update": date(2026, 4, 6),  # 14 ngày chưa cập nhật -> R05
        "category": "STALE",
        "rule_hint": "R05 (Chưa cập nhật 14 ngày)",
    },
    {
        "work_item_code": "HM-02",
        "work_item_name": "Kết cấu thân & Hệ thống thoát nước",
        "work_item_weight_pct": 40.0,
        "code": "BT-09",
        "name": "Lắp đặt hố ga thu nước mưa nội bộ",
        "assignee_name": "Đội HT-02",
        "planned_start": date(2026, 4, 10),
        "planned_end": date(2026, 4, 30),
        "actual_start": date(2026, 4, 10),
        "actual_end": None,
        "weight_pct": 15.0,
        "actual_progress_pct": 55.0,
        "planned_qty": 10.0,
        "actual_qty": 5.5,
        "unit": "cái",
        "predecessor_code": "BT-02",
        "status": "IN_PROGRESS",
        "issue_note": "Triển khai đúng kế hoạch (còn 10 ngày đến hạn).",
        "last_update": date(2026, 4, 19),
        "category": "ON_TRACK",
        "rule_hint": "Đúng hạn / Mốc sắp đến",
    },
    {
        "work_item_code": "HM-02",
        "work_item_name": "Kết cấu thân & Hệ thống thoát nước",
        "work_item_weight_pct": 40.0,
        "code": "BT-10",
        "name": "Đổ bê tông nền sân bãi đỗ xe",
        "assignee_name": "KS. Trần Văn Đức",
        "planned_start": date(2026, 4, 15),
        "planned_end": date(2026, 5, 5),
        "actual_start": None,
        "actual_end": None,
        "weight_pct": 20.0,
        "actual_progress_pct": 0.0,
        "planned_qty": 500.0,
        "actual_qty": 0.0,
        "unit": "m2",
        "predecessor_code": "BT-06",
        "status": "NOT_STARTED",
        "issue_note": "Trễ khởi công 5 ngày, đang chờ nghiệm thu BT-06.",
        "last_update": date(2026, 4, 18),
        "category": "DELAYED",
        "rule_hint": "R04 (Trễ khởi công 5 ngày)",
    },
    # --- HM-03 (30%): Cơ điện, Hoàn thiện & Nghiệm thu (tổng trọng số CV = 100%) ---
    {
        "work_item_code": "HM-03",
        "work_item_name": "Hệ thống cơ điện, Hoàn thiện & Nghiệm thu",
        "work_item_weight_pct": 30.0,
        "code": "BT-11",
        "name": "Di dời tủ điện tạm và đấu nối nguồn chính",
        "assignee_name": "KS. Võ Thị Lan",
        "planned_start": date(2026, 4, 12),
        "planned_end": date(2026, 5, 2),
        "actual_start": date(2026, 4, 12),
        "actual_end": None,
        "weight_pct": 25.0,
        "actual_progress_pct": 20.0,
        "planned_qty": 1.0,
        "actual_qty": 0.2,
        "unit": "gói",
        "predecessor_code": "BT-02",
        "status": "BLOCKED",
        "issue_note": "Bị chặn 5 ngày chờ lịch cắt điện đấu nối.",
        "last_update": date(2026, 4, 19),
        "category": "DELAYED",
        "rule_hint": "R10 (Bị chặn 5 ngày)",
    },
    {
        "work_item_code": "HM-03",
        "work_item_name": "Hệ thống cơ điện, Hoàn thiện & Nghiệm thu",
        "work_item_weight_pct": 30.0,
        "code": "BT-12",
        "name": "Kéo dây điện chiếu sáng hành lang",
        "assignee_name": "KS. Võ Thị Lan",
        "planned_start": date(2026, 4, 10),
        "planned_end": date(2026, 4, 28),
        "actual_start": date(2026, 4, 10),
        "actual_end": None,
        "weight_pct": 20.0,
        "actual_progress_pct": 60.0,
        "planned_qty": 320.0,
        "actual_qty": 192.0,
        "unit": "m",
        "predecessor_code": "BT-04",
        "status": "IN_PROGRESS",
        "issue_note": "Bám sát tiến độ (còn 8 ngày đến hạn).",
        "last_update": date(2026, 4, 19),
        "category": "ON_TRACK",
        "rule_hint": "Đúng hạn / Mốc sắp đến",
    },
    {
        "work_item_code": "HM-03",
        "work_item_name": "Hệ thống cơ điện, Hoàn thiện & Nghiệm thu",
        "work_item_weight_pct": 30.0,
        "code": "BT-13",
        "name": "Lắp đặt đường ống cấp nước sinh hoạt",
        "assignee_name": "Đội ME-01",
        "planned_start": date(2026, 4, 5),
        "planned_end": date(2026, 5, 10),
        "actual_start": date(2026, 4, 5),
        "actual_end": None,
        "weight_pct": 15.0,
        "actual_progress_pct": 45.0,
        "planned_qty": 180.0,
        "actual_qty": 81.0,
        "unit": "m",
        "predecessor_code": "BT-04",
        "status": "IN_PROGRESS",
        "issue_note": "Đợi kỹ sư ME cập nhật nhật ký hiện trường.",
        "last_update": date(2026, 4, 8),  # 12 ngày chưa cập nhật -> R05
        "category": "STALE",
        "rule_hint": "R05 (Chưa cập nhật 12 ngày)",
    },
    {
        "work_item_code": "HM-03",
        "work_item_name": "Hệ thống cơ điện, Hoàn thiện & Nghiệm thu",
        "work_item_weight_pct": 30.0,
        "code": "BT-14",
        "name": "Sơn hoàn thiện nội thất và bảng chỉ dẫn",
        "assignee_name": "Đội HT-03",
        "planned_start": date(2026, 5, 13),
        "planned_end": date(2026, 5, 25),
        "actual_start": None,
        "actual_end": None,
        "weight_pct": 25.0,
        "actual_progress_pct": 0.0,
        "planned_qty": 450.0,
        "actual_qty": 0.0,
        "unit": "m2",
        "predecessor_code": "BT-08",
        "status": "NOT_STARTED",
        "issue_note": "Chưa đến kỳ triển khai.",
        "last_update": date(2026, 4, 18),
        "category": "ON_TRACK",
        "rule_hint": "Chưa đến hạn",
    },
    {
        "work_item_code": "HM-03",
        "work_item_name": "Hệ thống cơ điện, Hoàn thiện & Nghiệm thu",
        "work_item_weight_pct": 30.0,
        "code": "BT-15",
        "name": "Chạy thử liên động và bàn giao sử dụng",
        "assignee_name": "KS. Lê Minh Tuấn",
        "planned_start": date(2026, 5, 26),
        "planned_end": date(2026, 6, 5),
        "actual_start": None,
        "actual_end": None,
        "weight_pct": 15.0,
        "actual_progress_pct": 0.0,
        "planned_qty": 1.0,
        "actual_qty": 0.0,
        "unit": "đợt",
        "predecessor_code": "BT-14",
        "status": "NOT_STARTED",
        "issue_note": "Chưa đến kỳ triển khai.",
        "last_update": date(2026, 4, 18),
        "category": "ON_TRACK",
        "rule_hint": "Chưa đến hạn",
    },
]


def _compute_metrics() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    wi_weights: dict[str, float] = {}
    wi_acc_p: dict[str, float] = {}
    wi_acc_a: dict[str, float] = {}
    wi_w_sum: dict[str, float] = {}

    for t in PRACTICE_TASKS:
        p_pct = round(compute_task_planned_pct(t["planned_start"], t["planned_end"], AS_OF_DATE), 2)
        a_pct = round(float(t["actual_progress_pct"]), 2)
        sv = round(a_pct - p_pct, 2)
        days_since_update = (AS_OF_DATE - t["last_update"]).days
        days_to_deadline = (t["planned_end"] - AS_OF_DATE).days

        item = dict(t)
        item.update(
            {
                "planned_pct": p_pct,
                "sv_pct": sv,
                "days_since_update": days_since_update,
                "days_to_deadline": days_to_deadline,
            }
        )
        enriched.append(item)

        wc = t["work_item_code"]
        wi_weights[wc] = t["work_item_weight_pct"]
        wi_acc_p[wc] = wi_acc_p.get(wc, 0.0) + t["weight_pct"] * p_pct
        wi_acc_a[wc] = wi_acc_a.get(wc, 0.0) + t["weight_pct"] * a_pct
        wi_w_sum[wc] = wi_w_sum.get(wc, 0.0) + t["weight_pct"]

    total_wi_w = sum(wi_weights.values())
    proj_planned = round(sum(wi_weights[k] * (wi_acc_p[k] / wi_w_sum[k]) for k in wi_weights) / total_wi_w, 2)
    proj_actual = round(sum(wi_weights[k] * (wi_acc_a[k] / wi_w_sum[k]) for k in wi_weights) / total_wi_w, 2)
    proj_sv = round(proj_actual - proj_planned, 2)
    proj_spi = round(proj_actual / max(proj_planned, 0.01), 2)

    on_track = [x for x in enriched if x["category"] == "ON_TRACK"]
    delayed = [x for x in enriched if x["category"] == "DELAYED"]
    stale = [x for x in enriched if x["category"] == "STALE"]
    upcoming = [
        x for x in sorted(enriched, key=lambda r: (r["days_to_deadline"], r["code"]))
        if x["actual_progress_pct"] < 100.0 and 0 <= x["days_to_deadline"] <= 14
    ]

    summary = {
        "project_code": PROJECT_CODE,
        "project_name": PROJECT_NAME,
        "as_of_date": AS_OF_DATE.isoformat(),
        "total_tasks": len(enriched),
        "on_track_count": len(on_track),
        "delayed_count": len(delayed),
        "stale_count": len(stale),
        "completed_count": sum(1 for x in enriched if x["status"] == "COMPLETED"),
        "upcoming_milestones_count": len(upcoming),
        "planned_pct": proj_planned,
        "actual_pct": proj_actual,
        "sv_pct": proj_sv,
        "spi": proj_spi,
        "on_track_codes": [x["code"] for x in on_track],
        "delayed_codes": [x["code"] for x in delayed],
        "stale_codes": [x["code"] for x in stale],
        "upcoming_codes": [x["code"] for x in upcoming],
    }
    return enriched, summary


def _validate_with_dq_engine(rows: list[dict[str, Any]]) -> Any:
    dq_rows = []
    for idx, t in enumerate(rows, start=2):
        dq_rows.append(
            {
                "row_number": idx,
                "work_item_code": t["work_item_code"],
                "work_item_name": t["work_item_name"],
                "work_item_weight_pct": t["work_item_weight_pct"],
                "code": t["code"],
                "name": t["name"],
                "assignee_name": t["assignee_name"],
                "planned_start": t["planned_start"],
                "planned_end": t["planned_end"],
                "actual_start": t["actual_start"],
                "actual_end": t["actual_end"],
                "weight_pct": t["weight_pct"],
                "actual_progress_pct": t["actual_progress_pct"],
                "planned_qty": t["planned_qty"],
                "actual_qty": t["actual_qty"],
                "unit": t["unit"],
                "predecessor_code": t["predecessor_code"] or None,
                "status": t["status"],
                "issue_note": t["issue_note"],
            }
        )
    return validate_import_rows(dq_rows)


def _write_excel(enriched: list[dict[str, Any]], summary: dict[str, Any], out_path: Path) -> None:
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="1E3A8A")
    sub_fill = PatternFill("solid", fgColor="DBEAFE")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Sheet 1: TienDo_CongTrinh (18 cột chuẩn khớp STANDARD_COLUMNS)
    ws = wb.active
    ws.title = SHEET_PROGRESS
    for c_idx, (_key, label, width) in enumerate(STANDARD_COLUMNS, start=1):
        cell = ws.cell(row=1, column=c_idx, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[get_column_letter(c_idx)].width = width
    ws.row_dimensions[1].height = 28

    for r_idx, t in enumerate(enriched, start=2):
        for c_idx, (key, _label, _width) in enumerate(STANDARD_COLUMNS, start=1):
            val = t.get(key)
            if isinstance(val, date):
                val = val.isoformat()
            cell = ws.cell(row=r_idx, column=c_idx, value=val if val is not None else "")
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=(key in {"name", "issue_note"}))

    # Sheet 2: ThongKe_15_CongViec
    ws2 = wb.create_sheet("ThongKe_15_CongViec")
    ws2.append(["CHỈ TIÊU THỐNG KÊ BÀI TẬP 15 CÔNG VIỆC", "GIÁ TRỊ", "CHI TIẾT / DANH SÁCH MÃ CV"])
    for c_idx in range(1, 4):
        cell = ws2.cell(row=1, column=c_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    stat_rows = [
        ("Mã dự án giả lập", summary["project_code"], summary["project_name"]),
        ("Ngày mốc báo cáo (as_of_date)", summary["as_of_date"], "Mốc dùng để tính %KH và số ngày chậm/chưa cập nhật"),
        ("Tổng số công việc", f"=COUNTA({SHEET_PROGRESS}!D2:D16)", "15 công việc (BT-01 → BT-15), 3 hạng mục"),
        ("Số công việc Đúng hạn", summary["on_track_count"], ", ".join(summary["on_track_codes"])),
        ("Số công việc Trễ hạn / Bị chặn", summary["delayed_count"], ", ".join(summary["delayed_codes"])),
        ("Số công việc Chưa cập nhật (> 7 ngày)", summary["stale_count"], ", ".join(summary["stale_codes"])),
        ("Số công việc Hoàn thành (100%)", summary["completed_count"], "BT-01, BT-02, BT-03, BT-04"),
        ("Số mốc sắp đến (≤ 14 ngày tới)", summary["upcoming_milestones_count"], ", ".join(summary["upcoming_codes"])),
        ("Tiến độ Kế hoạch (%)", summary["planned_pct"], "Bình quân gia quyền 2 cấp (HM → CV)"),
        ("Tiến độ Thực tế (%)", summary["actual_pct"], "Bình quân gia quyền 2 cấp (HM → CV)"),
        ("Độ lệch tiến độ SV (%)", summary["sv_pct"], "Actual% - Planned%"),
        ("Chỉ số hiệu suất tiến độ SPI", summary["spi"], "Actual% / Planned%"),
    ]
    for r_idx, row in enumerate(stat_rows, start=2):
        for c_idx, val in enumerate(row, start=1):
            cell = ws2.cell(row=r_idx, column=c_idx, value=val)
            cell.border = border
            if r_idx in (4, 5, 6, 7):
                cell.fill = sub_fill

    ws2.append([])
    ws2.append(["Mã CV", "Tên công việc", "Cập nhật lần cuối", "Số ngày chưa cập nhật", "Phân loại", "Ghi chú quy tắc"])
    hdr_row = ws2.max_row
    for c_idx in range(1, 7):
        cell = ws2.cell(row=hdr_row, column=c_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
    cat_vi = {"ON_TRACK": "Đúng hạn", "DELAYED": "Trễ hạn / Bị chặn", "STALE": "Chưa cập nhật (>7 ngày)"}
    for t in enriched:
        ws2.append([
            t["code"],
            t["name"],
            t["last_update"].isoformat(),
            t["days_since_update"],
            cat_vi[t["category"]],
            t["rule_hint"],
        ])
        for c_idx in range(1, 7):
            ws2.cell(row=ws2.max_row, column=c_idx).border = border

    ws2.column_dimensions["A"].width = 36
    ws2.column_dimensions["B"].width = 24
    ws2.column_dimensions["C"].width = 48
    ws2.column_dimensions["D"].width = 22
    ws2.column_dimensions["E"].width = 24
    ws2.column_dimensions["F"].width = 30

    # Sheet 3: HuongDan
    ws3 = wb.create_sheet(SHEET_GUIDE)
    ws3.append(["Mục", "Hướng dẫn sử dụng & Quy tắc kiểm định DQ01–DQ08"])
    ws3.cell(row=1, column=1).fill = header_fill
    ws3.cell(row=1, column=1).font = header_font
    ws3.cell(row=1, column=2).fill = header_fill
    ws3.cell(row=1, column=2).font = header_font
    guide_rows = [
        ("1", "Sheet TienDo_CongTrinh sử dụng đúng 18 cột chuẩn, tương thích trực tiếp với cổng Import Excel của Web Dashboard."),
        ("2", "Tổng trọng số hạng mục (HM-01=30%, HM-02=40%, HM-03=30%) = 100%; tổng trọng số công việc trong mỗi hạng mục = 100%."),
        ("3", "Dữ liệu hoàn toàn giả lập/ẩn danh, không chứa SĐT, Email, CCCD hay số hợp đồng thật (tuân thủ Mục 7 & DQ08)."),
        ("4", "Phân loại bài tập tại mốc 2026-04-20: Đúng hạn = 9 CV, Trễ hạn/Bị chặn = 4 CV, Chưa cập nhật (>7 ngày) = 2 CV (tổng = 15 CV)."),
    ]
    for r in guide_rows:
        ws3.append(list(r))
    ws3.column_dimensions["A"].width = 10
    ws3.column_dimensions["B"].width = 96

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))


SYSTEM_PROMPT_5_SENTENCES = (
    "Bạn là trợ lý báo cáo tiến độ xây dựng. Hãy tóm tắt tình hình bảng dữ liệu 15 công việc "
    "thành ĐÚNG 5 câu tiếng Việt ngắn gọn, khách quan. QUY TẮC BẮT BUỘC: CHỈ dùng đúng mã "
    "(DA-BT-2026-15, BT-01..BT-15, HM-01..HM-03) và đúng con số trong JSON đầu vào; tuyệt đối "
    "không suy đoán nguyên nhân ngoài cột issue_note, không thêm số liệu ước lượng. "
    "Trả về DUY NHẤT JSON: {\"sentences\": [\"câu 1\", \"câu 2\", \"câu 3\", \"câu 4\", \"câu 5\"]}."
)


def _deterministic_5_sentences(summary: dict[str, Any], enriched: list[dict[str, Any]]) -> list[str]:
    by_code = {t["code"]: t for t in enriched}
    return [
        (
            f"Dự án {summary['project_code']} tại ngày mốc {summary['as_of_date']} có tổng cộng "
            f"{summary['total_tasks']} công việc với tiến độ kế hoạch đạt {summary['planned_pct']}% "
            f"và tiến độ thực tế đạt {summary['actual_pct']}% (độ lệch SV {summary['sv_pct']}%, SPI {summary['spi']})."
        ),
        (
            f"Theo phân loại trạng thái, có {summary['on_track_count']} công việc đúng hạn "
            f"(trong đó {summary['completed_count']} công việc đã hoàn thành 100%), "
            f"{summary['delayed_count']} công việc trễ hạn hoặc bị chặn và {summary['stale_count']} công việc chưa cập nhật quá 7 ngày."
        ),
        (
            f"Hai công việc chậm và quá hạn nghiêm trọng nhất là BT-06 (thực tế {by_code['BT-06']['actual_progress_pct']}%, "
            f"quá hạn 8 ngày do xe cẩu cấp cống đến trễ) và BT-07 (thực tế {by_code['BT-07']['actual_progress_pct']}%, "
            f"chậm tiến độ do mưa lớn 3 buổi chiều)."
        ),
        (
            f"Công việc BT-10 đang trễ khởi công 5 ngày ở mức {by_code['BT-10']['actual_progress_pct']}% chờ nghiệm thu BT-06, "
            f"trong khi BT-11 bị chặn (BLOCKED) 5 ngày ở mức {by_code['BT-11']['actual_progress_pct']}% chờ lịch cắt điện đấu nối."
        ),
        (
            f"Hai công việc chưa cập nhật quá 7 ngày là BT-08 (cập nhật cuối {by_code['BT-08']['last_update'].isoformat()}, "
            f"14 ngày) và BT-13 (cập nhật cuối {by_code['BT-13']['last_update'].isoformat()}, 12 ngày), đồng thời có "
            f"{summary['upcoming_milestones_count']} mốc sắp đến hạn trong 14 ngày tới gồm {', '.join(summary['upcoming_codes'])}."
        ),
    ]


def _verify_5_sentences(
    sentences: list[str], summary: dict[str, Any], enriched: list[dict[str, Any]]
) -> tuple[bool, list[dict[str, Any]]]:
    valid_codes = {t["code"] for t in enriched} | {t["work_item_code"] for t in enriched} | {PROJECT_CODE}
    by_code = {t["code"]: t for t in enriched}
    allowed_numbers = {
        float(summary["total_tasks"]),
        float(summary["on_track_count"]),
        float(summary["delayed_count"]),
        float(summary["stale_count"]),
        float(summary["completed_count"]),
        float(summary["upcoming_milestones_count"]),
        float(summary["planned_pct"]),
        float(summary["actual_pct"]),
        abs(float(summary["sv_pct"])),
        float(summary["spi"]),
        7.0,
        14.0,
        100.0,
        8.0,
        5.0,
        12.0,
        3.0,
        4.0,
        10.0,
    }
    for t in enriched:
        allowed_numbers.add(float(t["actual_progress_pct"]))
        allowed_numbers.add(float(t["planned_pct"]))
        allowed_numbers.add(float(t["days_since_update"]))
        allowed_numbers.add(float(abs(t["days_to_deadline"])))

    code_re = re.compile(r"\b(?:DA-[A-Z0-9\-]+|HM-\d{2}|BT-\d{2}|T-\d{2})\b")
    num_re = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")

    checks: list[dict[str, Any]] = []
    all_ok = len(sentences) == 5

    for idx, sent in enumerate(sentences, start=1):
        found_codes = sorted(set(code_re.findall(sent)))
        unknown_codes = [c for c in found_codes if c not in valid_codes]
        found_pcts = [float(x) for x in num_re.findall(sent)]
        bad_pcts = [p for p in found_pcts if all(abs(p - a) > 0.05 for a in allowed_numbers)]

        ev_parts = []
        for c in found_codes:
            if c in by_code:
                t = by_code[c]
                ev_parts.append(f"{c}: TT={t['actual_progress_pct']}%, KH={t['planned_pct']}%, cập nhật cuối={t['last_update'].isoformat()}")
            elif c == PROJECT_CODE:
                ev_parts.append(f"{PROJECT_CODE}: KH={summary['planned_pct']}%, TT={summary['actual_pct']}%, SV={summary['sv_pct']}%, SPI={summary['spi']}")
        if not ev_parts:
            ev_parts.append(f"Thống kê bảng gốc: Đúng hạn={summary['on_track_count']}, Trễ={summary['delayed_count']}, Chưa cập nhật={summary['stale_count']}, Mốc ≤14 ngày={summary['upcoming_milestones_count']}")

        ok = (len(unknown_codes) == 0) and (len(bad_pcts) == 0)
        if not ok:
            all_ok = False
        checks.append(
            {
                "index": idx,
                "sentence": sent,
                "extracted_refs": ", ".join(found_codes + [f"{p}%" for p in found_pcts]) or "Chỉ tiêu tổng hợp",
                "evidence": "; ".join(ev_parts),
                "out_of_data": "Không" if ok else f"Có (mã lạ={unknown_codes}, % lệch={bad_pcts})",
                "verdict": "ĐẠT" if ok else "CẦN XEM LẠI",
            }
        )
    return all_ok, checks


def _generate_5_sentences_with_gemini_or_fallback(
    enriched: list[dict[str, Any]], summary: dict[str, Any]
) -> tuple[list[str], str, list[dict[str, Any]]]:
    payload = {
        "project": summary,
        "tasks": [
            {
                "code": t["code"],
                "work_item_code": t["work_item_code"],
                "name": t["name"],
                "assignee": t["assignee_name"],
                "planned_start": t["planned_start"].isoformat(),
                "planned_end": t["planned_end"].isoformat(),
                "planned_pct": t["planned_pct"],
                "actual_pct": t["actual_progress_pct"],
                "status": t["status"],
                "last_update": t["last_update"].isoformat(),
                "days_since_update": t["days_since_update"],
                "days_to_deadline": t["days_to_deadline"],
                "category": t["category"],
                "issue_note": t["issue_note"],
            }
            for t in enriched
        ],
    }

    if settings.ai_provider == "gemini" and settings.gemini_api_key.strip():
        user_msg = (
            "Dữ liệu bảng tiến độ 15 công việc (JSON đã ẩn danh PII):\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        models = [settings.gemini_model]
        if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
            models.append(settings.gemini_fallback_model)
        for model in models:
            try:
                resp = httpx.post(
                    f"{settings.gemini_api_base_url.rstrip('/')}/models/{model}:generateContent",
                    headers={"x-goog-api-key": settings.gemini_api_key.strip()},
                    json={
                        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT_5_SENTENCES}]},
                        "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                    },
                    timeout=35.0,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                parsed = json.loads(text)
                sents = [str(s).strip() for s in parsed.get("sentences", []) if str(s).strip()]
                if len(sents) == 5:
                    ok, checks = _verify_5_sentences(sents, summary, enriched)
                    if ok:
                        return sents, f"Google Gemini ({model})", checks
            except Exception:
                continue

    fallback_sents = _deterministic_5_sentences(summary, enriched)
    _ok, checks = _verify_5_sentences(fallback_sents, summary, enriched)
    return fallback_sents, "OFFLINE_RULE (deterministic-narrative-v1)", checks


def _write_markdown(
    enriched: list[dict[str, Any]],
    summary: dict[str, Any],
    provider_label: str,
    checks: list[dict[str, Any]],
    dq_score: float,
    out_path: Path,
) -> None:
    cat_vi = {"ON_TRACK": "Đúng hạn", "DELAYED": "Trễ hạn / Bị chặn", "STALE": "Chưa cập nhật (>7 ngày)"}
    lines: list[str] = [
        "# 07. Bài Tập Thực Hành 15 Công Việc & Kiểm Chứng 5 Câu Tóm Tắt AI",
        "",
        "- **Tài liệu gốc:** `Huong_dan_thuc_hanh_de_tai_07_CNTT.docx` (Mục 3 — Bài tập thực hành)",
        f"- **Dự án giả lập ẩn danh:** `{summary['project_code']}` — {summary['project_name']}",
        f"- **Ngày mốc báo cáo (`as_of_date`):** `{summary['as_of_date']}`",
        f"- **Tệp dữ liệu Excel:** `data/samples/BaiTap_ThucHanh_15_CongViec.xlsx` (Đạt cổng kiểm định `DQ01–DQ08`: **`{dq_score}/100`**)",
        f"- **Nguồn sinh 5 câu tóm tắt kiểm chứng:** **{provider_label}**",
        "",
        "---",
        "",
        "## Bài 3.1. Bảng dữ liệu dự án giả lập gồm đúng 15 công việc (`BT-01` → `BT-15`)",
        "",
        "| Mã CV | HM | Tên công việc | Phụ trách | Bắt đầu KH | Kết thúc KH | TT% | KH% | Trạng thái | Cập nhật cuối | Phân loại |",
        "| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for t in enriched:
        lines.append(
            f"| `{t['code']}` | `{t['work_item_code']}` | {t['name']} | {t['assignee_name']} | "
            f"{t['planned_start']} | {t['planned_end']} | {t['actual_progress_pct']:.1f}% | "
            f"{t['planned_pct']:.1f}% | `{t['status']}` | {t['last_update']} | **{cat_vi[t['category']]}** |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## Bài 3.2. Tính số công việc Đúng hạn, Trễ hạn và Chưa cập nhật",
        "",
        "Áp dụng quy tắc xác định tại ngày mốc `2026-04-20`:",
        "- **Trễ hạn / Bị chặn:** Công việc chưa hoàn thành và quá hạn `planned_end < as_of_date` (`R01`), chậm nghiêm trọng `SV% <= -15%` (`R02`), trễ khởi công (`R04`) hoặc đang bị chặn `BLOCKED` (`R10`).",
        "- **Chưa cập nhật (`R05`):** Công việc đang thi công (`IN_PROGRESS`) nhưng khoảng cách từ lần cập nhật cuối đến `as_of_date` lớn hơn `7 ngày`.",
        "- **Đúng hạn:** Các công việc còn lại đang bám sát tiến độ, đã hoàn thành 100%, hoặc chưa đến kỳ khởi công.",
        "",
        "| Nhóm phân loại | Số lượng | Tỷ lệ | Danh sách mã công việc |",
        "| :--- | :---: | :---: | :--- |",
        f"| **Đúng hạn** (gồm {summary['completed_count']} hoàn thành) | **{summary['on_track_count']}** | {summary['on_track_count']/15*100:.1f}% | {', '.join(f'`{c}`' for c in summary['on_track_codes'])} |",
        f"| **Trễ hạn / Bị chặn** | **{summary['delayed_count']}** | {summary['delayed_count']/15*100:.1f}% | {', '.join(f'`{c}`' for c in summary['delayed_codes'])} |",
        f"| **Chưa cập nhật (> 7 ngày)** | **{summary['stale_count']}** | {summary['stale_count']/15*100:.1f}% | {', '.join(f'`{c}`' for c in summary['stale_codes'])} |",
        "| **Tổng cộng** | **15** | **100.0%** | `BT-01` → `BT-15` |",
        "",
        f"- **Chỉ số tổng hợp dự án (gia quyền 2 cấp HM → CV):** Kế hoạch **`{summary['planned_pct']}%`** | Thực tế **`{summary['actual_pct']}%`** | Độ lệch `SV` **`{summary['sv_pct']}%`** | `SPI` **`{summary['spi']}`**.",
        f"- **Mốc sắp đến hạn trong 14 ngày tới:** **`{summary['upcoming_milestones_count']}` công việc** ({', '.join(f'`{c}`' for c in summary['upcoming_codes'])}).",
        "",
        "---",
        "",
        "## Bài 3.3. Thiết kế Dashboard có bộ lọc dự án và thời gian",
        "",
        "Trên giao diện Web Dashboard (`app/static/index.html`):",
        "1. **Bộ lọc Dự án (`#project-select`) & Thẻ danh mục:** Chuyển đổi tức thời giữa các dự án (`DA-GT-2026-01`, `DA-XD-2026-02` hoặc dự án tạo mới từ file `BaiTap_ThucHanh_15_CongViec.xlsx`).",
        "2. **Bộ lọc Thời gian (`#as-of-date-input`):** Cho phép chọn bất kỳ ngày mốc `as_of_date` nào để tính lại `Planned%`, `SV%`, `SPI`, biểu đồ **S-Curve**, vạch đỏ trên **Gantt**, danh sách **cảnh báo `R01–R10`** và bảng **Mốc sắp đến trong 14 ngày tới**.",
        "3. **Khối phân loại nhanh ở Tab 1:** Hiển thị dải nhãn `Đúng hạn`, `Trễ hạn / Rủi ro`, `Chưa cập nhật (R05)`, `Mốc sắp đến (≤ 14 ngày)` và `Hoàn thành / Chưa bắt đầu`.",
        "",
        "---",
        "",
        "## Bài 3.4. Prompt chuẩn để AI tóm tắt tình hình từ bảng dữ liệu",
        "",
        "```text",
        "[SYSTEM PROMPT]",
        SYSTEM_PROMPT_5_SENTENCES,
        "",
        "[USER PROMPT]",
        "Dữ liệu bảng tiến độ 15 công việc (JSON đã ẩn danh PII):",
        "{",
        f'  "project": {{"project_code": "{summary["project_code"]}", "as_of_date": "{summary["as_of_date"]}", "total_tasks": 15, "on_track_count": {summary["on_track_count"]}, "delayed_count": {summary["delayed_count"]}, "stale_count": {summary["stale_count"]}, "planned_pct": {summary["planned_pct"]}, "actual_pct": {summary["actual_pct"]}, "sv_pct": {summary["sv_pct"]}, "spi": {summary["spi"]}}},',
        '  "tasks": [ /* 15 đối tượng BT-01..BT-15 gồm mã, HM, hạn KH, %KH, %TT, trạng thái, last_update, issue_note */ ]',
        "}",
        "```",
        "",
        "---",
        "",
        "## Bài 3.5. Kiểm tra 5 câu tóm tắt AI xem có thông tin ngoài dữ liệu không",
        "",
        "| Câu # | Nội dung câu tóm tắt AI | Mã & số liệu trích xuất | Đối chiếu dữ liệu nguồn 15 CV | Thông tin ngoài dữ liệu? | Kết luận |",
        "| :---: | :--- | :--- | :--- | :---: | :---: |",
    ])

    for ch in checks:
        sent_safe = ch["sentence"].replace("|", "\\|")
        ev_safe = ch["evidence"].replace("|", "\\|")
        lines.append(
            f"| **{ch['index']}** | {sent_safe} | {ch['extracted_refs']} | {ev_safe} | **{ch['out_of_data']}** | **{ch['verdict']}** |"
        )

    lines.extend([
        "",
        "> **Lưu ý an toàn & đạo đức AI (Mục 7):** Không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu. "
        "Tiến độ và mọi báo cáo tóm tắt phải được người phụ trách/Quản lý dự án kiểm tra đối chiếu và xác nhận phê duyệt.",
        "",
    ])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    enriched, summary = _compute_metrics()
    assert summary["total_tasks"] == 15
    assert summary["on_track_count"] + summary["delayed_count"] + summary["stale_count"] == 15

    dq_report = _validate_with_dq_engine(enriched)
    assert dq_report.passed_gate, f"DQ failed: {dq_report.issues}"

    xlsx_path = ROOT_DIR / "data" / "samples" / "BaiTap_ThucHanh_15_CongViec.xlsx"
    _write_excel(enriched, summary, xlsx_path)

    sentences, provider_label, checks = _generate_5_sentences_with_gemini_or_fallback(enriched, summary)
    md_path = ROOT_DIR / "docs" / "07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md"
    _write_markdown(enriched, summary, provider_label, checks, dq_report.score, md_path)

    print(f"Đã tạo Excel 15 công việc: {xlsx_path} (DQ={dq_report.score}/100, passed={dq_report.passed_gate})")
    print(f"Thống kê: Tổng={summary['total_tasks']} | Đúng hạn={summary['on_track_count']} | Trễ hạn={summary['delayed_count']} | Chưa cập nhật={summary['stale_count']} | Mốc ≤14 ngày={summary['upcoming_milestones_count']}")
    print(f"Nguồn 5 câu AI: {provider_label} | Số câu ĐẠT: {sum(1 for c in checks if c['verdict']=='ĐẠT')}/5")
    print(f"Đã xuất tài liệu: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
