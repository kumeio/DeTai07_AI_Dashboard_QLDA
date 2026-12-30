"""Kiểm thử tự động Giai đoạn 3: CRUD Nghiệp vụ, Nhật ký Tiến độ, Kiểm toán & Nhập/Xuất Excel."""

from __future__ import annotations

import io
from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import Task
from app.services.excel_service import (
    SHEET_ALERTS,
    SHEET_KPI,
    SHEET_PROGRESS,
    generate_sample_excel_files,
)
from data.seed_data import seed_database


@pytest.fixture(autouse=True)
def _reset_db() -> None:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)


def test_full_crud_dag_guard_and_web_progress_provenance() -> None:
    with TestClient(app) as client:
        # 1. Tạo dự án mới
        r_proj = client.post(
            "/api/projects",
            json={
                "code": "DA-CAU-2026-03",
                "name": "Xây dựng Cầu vượt Kênh Xáng (Dữ liệu giả lập)",
                "location": "Khu vực C",
                "client_code": "CDT-MN-003",
                "planned_start": "2026-04-01",
                "planned_end": "2026-08-30",
                "budget_vnd": 14500000000,
                "status": "PLANNING",
                "user_id": 2,
            },
        )
        assert r_proj.status_code == 201
        proj_id = r_proj.json()["id"]

        # 2. Tạo Hạng mục WBS cấp 1
        r_wi = client.post(
            f"/api/projects/{proj_id}/work-items",
            json={
                "code": "HM-C01",
                "name": "Thi công cọc khoan nhồi & mố trụ cầu",
                "weight_pct": 100.0,
                "sort_order": 1,
                "user_id": 2,
            },
        )
        assert r_wi.status_code == 201
        wi_id = r_wi.json()["id"]

        # 3. Tạo 2 công việc có quan hệ tiền nhiệm hợp lệ
        r_t1 = client.post(
            f"/api/work-items/{wi_id}/tasks",
            json={
                "code": "TC-01",
                "name": "Khoan cọc thử & nén tĩnh",
                "assignee_name": "KS. Nguyễn Minh An",
                "planned_start": "2026-04-01",
                "planned_end": "2026-04-15",
                "weight_pct": 40.0,
                "planned_qty": 4.0,
                "unit": "cọc",
                "user_id": 2,
            },
        )
        assert r_t1.status_code == 201
        t1_id = r_t1.json()["id"]

        r_t2 = client.post(
            f"/api/work-items/{wi_id}/tasks",
            json={
                "code": "TC-02",
                "name": "Thi công cọc đại trà trụ T1",
                "assignee_name": "KS. Trần Quốc Bình",
                "planned_start": "2026-04-16",
                "planned_end": "2026-05-10",
                "weight_pct": 60.0,
                "planned_qty": 16.0,
                "unit": "cọc",
                "predecessor_task_id": t1_id,
                "user_id": 2,
            },
        )
        assert r_t2.status_code == 201
        t2_id = r_t2.json()["id"]

        # 4. Cố tình gán ngược TC-01 phụ thuộc TC-02 -> phải bị chặn 400 (DQ06 cycle)
        r_cycle = client.patch(
            f"/api/tasks/{t1_id}",
            json={"predecessor_task_id": t2_id, "user_id": 2},
        )
        assert r_cycle.status_code == 400
        assert "DQ06" in r_cycle.json()["detail"]

        # 5. Cập nhật tiến độ trực tiếp trên Web & kiểm tra tự động đồng bộ trạng thái + nguồn
        r_prog = client.post(
            f"/api/tasks/{t1_id}/progress",
            json={
                "report_date": "2026-04-14",
                "reported_pct": 100.0,
                "weather_note": "Nắng tốt",
                "issue_note": "Đã hoàn tất nén tĩnh 4/4 cọc thử đạt yêu cầu.",
                "user_id": 3,
            },
        )
        assert r_prog.status_code == 201
        log_body = r_prog.json()
        assert log_body["source_type"] == "WEB"
        assert log_body["reported_qty"] == 4.0

        r_detail = client.get(f"/api/projects/{proj_id}")
        t1_after = r_detail.json()["work_items"][0]["tasks"][0]
        assert t1_after["status"] == "COMPLETED"
        assert t1_after["actual_progress_pct"] == 100.0
        assert t1_after["actual_end"] == "2026-04-14"

        # 6. Kiểm tra Audit Logs ghi vết đầy đủ
        r_audit = client.get("/api/audit-logs?action=UPDATE_TASK_PROGRESS")
        assert r_audit.status_code == 200
        assert len(r_audit.json()) >= 1
        assert r_audit.json()[0]["detail"]["task_code"] == "TC-01"


def test_excel_faulty_rejected_valid_imported_and_roundtrip_export() -> None:
    paths = generate_sample_excel_files()
    assert paths["template"].is_file()
    assert paths["valid_sample"].is_file()
    assert paths["faulty_sample"].is_file()

    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")

        # 1. Tải template qua API
        r_tpl = client.get("/api/templates/excel")
        assert r_tpl.status_code == 200
        wb_tpl = load_workbook(io.BytesIO(r_tpl.content))
        assert SHEET_PROGRESS in wb_tpl.sheetnames

        # 2. Upload file lỗi DuLieu_Loi_ChanDoan_DQ.xlsx -> phải chặn import & bắt đủ DQ01-DQ08
        faulty_bytes = paths["faulty_sample"].read_bytes()
        r_faulty = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    "DuLieu_Loi_ChanDoan_DQ.xlsx",
                    faulty_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_faulty.status_code == 200
        f_body = r_faulty.json()
        assert f_body["imported"] is False
        assert f_body["dq_report"]["passed_gate"] is False
        triggered_dq = {i["rule_code"] for i in f_body["dq_report"]["issues"]}
        assert {f"DQ0{k}" for k in range(1, 9)} == triggered_dq

        # Đảm bảo CSDL không bị ghi bẩn sau khi chặn file lỗi
        with SessionLocal() as db:
            assert db.query(Task).filter(Task.code == "T-LOI-01").first() is None

        # 3. Upload file hợp lệ ở chế độ dry_run=true -> kiểm định PASS nhưng chưa ghi DB
        valid_bytes = paths["valid_sample"].read_bytes()
        r_dry = client.post(
            f"/api/projects/{p1_id}/import/excel?dry_run=true&user_id=3",
            files={
                "file": (
                    "CapNhat_TienDo_HopLe.xlsx",
                    valid_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_dry.status_code == 200
        assert r_dry.json()["imported"] is False
        assert r_dry.json()["dq_report"]["passed_gate"] is True

        with SessionLocal() as db:
            t06_before = db.query(Task).filter(Task.code == "T-06").one()
            assert t06_before.actual_progress_pct == 72.0

        # 4. Upload file hợp lệ thực sự (dry_run=false) -> cập nhật tiến độ & ghi nguồn EXCEL_IMPORT
        r_imp = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    "CapNhat_TienDo_HopLe.xlsx",
                    valid_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_imp.status_code == 200
        imp_body = r_imp.json()
        assert imp_body["imported"] is True
        assert imp_body["updated_tasks"] == 3
        assert imp_body["logs_created"] == 3

        with SessionLocal() as db:
            t06_after = db.query(Task).filter(Task.code == "T-06").one()
            t13_after = db.query(Task).filter(Task.code == "T-13").one()
            assert t06_after.actual_progress_pct == 92.0
            assert t13_after.status == "IN_PROGRESS"
            assert t13_after.blocked_since is None
            t06_id = t06_after.id

        r_logs = client.get(f"/api/tasks/{t06_id}/progress")
        assert r_logs.status_code == 200
        latest_log = r_logs.json()[-1]
        assert latest_log["source_type"] == "EXCEL_IMPORT"
        assert "CapNhat_TienDo_HopLe.xlsx:dong_4" in latest_log["source_ref"]

        # 5. Xuất báo cáo Excel 3 sheet & kiểm chứng Round-Trip Re-import
        r_exp = client.get(f"/api/projects/{p1_id}/export/excel?as_of_date=2026-04-27&user_id=2")
        assert r_exp.status_code == 200
        wb_exp = load_workbook(io.BytesIO(r_exp.content))
        assert [SHEET_PROGRESS, SHEET_KPI, SHEET_ALERTS] == wb_exp.sheetnames

        r_roundtrip = client.post(
            f"/api/projects/{p1_id}/import/excel?dry_run=true",
            files={
                "file": (
                    "Exported_Roundtrip.xlsx",
                    r_exp.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert r_roundtrip.status_code == 200
        rt_body = r_roundtrip.json()
        assert rt_body["dq_report"]["passed_gate"] is True
        assert rt_body["dq_report"]["score"] == 100.0
        assert rt_body["total_rows"] == 22
