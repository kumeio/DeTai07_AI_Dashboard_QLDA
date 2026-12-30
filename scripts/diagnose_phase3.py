"""Script chạy chẩn đoán tự động cho Giai đoạn 3 (API CRUD, Truy vết nguồn dữ liệu & Nhập/Xuất Excel).

Chạy bằng lệnh:
    .venv/bin/python scripts/diagnose_phase3.py
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.main import app
from app.services.excel_service import (
    SHEET_ALERTS,
    SHEET_GUIDE,
    SHEET_KPI,
    SHEET_PROGRESS,
    generate_sample_excel_files,
)
from data.seed_data import seed_database


def check_sample_excel_assets() -> dict:
    paths = generate_sample_excel_files()
    files_status = {}
    all_ok = True
    for key, p in paths.items():
        exists = p.is_file() and p.stat().st_size > 2000
        wb = load_workbook(p) if exists else None
        sheets = wb.sheetnames if wb else []
        files_status[key] = {
            "path": str(p.relative_to(ROOT_DIR)),
            "size_bytes": p.stat().st_size if exists else 0,
            "sheets": sheets,
        }
        if not exists or SHEET_PROGRESS not in sheets or SHEET_GUIDE not in sheets:
            all_ok = False

    return {
        "check_id": "P3-01",
        "name": "Sinh bộ tệp Biểu mẫu & Dữ liệu thử nghiệm Excel (.xlsx)",
        "status": "PASS" if all_ok else "FAIL",
        "details": files_status,
    }


def check_excel_dq_gate_and_provenance() -> dict:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)

    paths = generate_sample_excel_files()
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")

        # Kiểm tra chặn file lỗi DQ01-DQ08
        r_bad = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    "DuLieu_Loi_ChanDoan_DQ.xlsx",
                    paths["faulty_sample"].read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        bad_body = r_bad.json()
        caught_rules = sorted({i["rule_code"] for i in bad_body["dq_report"]["issues"]})

        # Kiểm tra nhập file hợp lệ & tái chẩn đoán sau cập nhật
        r_good = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    "CapNhat_TienDo_HopLe.xlsx",
                    paths["valid_sample"].read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        good_body = r_good.json()

        # Chạy chẩn đoán sau cập nhật tại ngày 2026-04-27 để thấy tiến độ thực tế tăng lên
        r_diag = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": "2026-04-27", "user_id": 2},
        )
        diag_body = r_diag.json()

        # Xuất Excel 3 sheet & kiểm tra đọc ngược (Round-trip)
        r_exp = client.get(f"/api/projects/{p1_id}/export/excel?as_of_date=2026-04-27&user_id=2")
        wb_exp = load_workbook(io.BytesIO(r_exp.content))
        r_rt = client.post(
            f"/api/projects/{p1_id}/import/excel?dry_run=true",
            files={
                "file": (
                    "Roundtrip.xlsx",
                    r_exp.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        rt_body = r_rt.json()

        r_audits = client.get("/api/audit-logs?limit=20")
        audit_actions = [a["action"] for a in r_audits.json()]

    # Khôi phục trạng thái seed chuẩn sau khi kiểm chứng để dữ liệu mặc định luôn sạch
    with SessionLocal() as db:
        seed_database(db, reset=True)

    ok = (
        bad_body["imported"] is False
        and caught_rules == [f"DQ0{i}" for i in range(1, 9)]
        and good_body["imported"] is True
        and good_body["updated_tasks"] == 3
        and wb_exp.sheetnames == [SHEET_PROGRESS, SHEET_KPI, SHEET_ALERTS]
        and rt_body["dq_report"]["passed_gate"] is True
        and rt_body["dq_report"]["score"] == 100.0
        and "IMPORT_EXCEL" in audit_actions
        and "EXPORT_EXCEL" in audit_actions
    )
    return {
        "check_id": "P3-02",
        "name": "Kiểm chứng Cổng chặn Excel lỗi, Cập nhật tiến độ, Xuất 3 sheet & Round-trip",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "faulty_import_blocked": not bad_body["imported"],
            "caught_dq_rules": caught_rules,
            "valid_import_updated_tasks": good_body["updated_tasks"],
            "post_update_actual_pct": diag_body["actual_pct"],
            "exported_sheets": wb_exp.sheetnames,
            "roundtrip_dq_score": rt_body["dq_report"]["score"],
            "roundtrip_rows": rt_body["total_rows"],
            "recorded_audit_actions": audit_actions,
        },
    }


def main() -> int:
    checks = [
        check_sample_excel_assets(),
        check_excel_dq_gate_and_provenance(),
    ]
    summary = {
        "pass": sum(1 for c in checks if c["status"] == "PASS"),
        "warn": sum(1 for c in checks if c["status"] == "WARN"),
        "fail": sum(1 for c in checks if c["status"] == "FAIL"),
    }
    overall = "PASS" if summary["fail"] == 0 else "FAIL"
    report = {
        "phase": "Giai đoạn 3 — REST API Nghiệp vụ CRUD, Truy vết Nguồn & Nhập/Xuất Excel",
        "overall_status": overall,
        "summary": summary,
        "checks": checks,
    }
    out_path = settings.exports_dir / "diagnostic_phase3_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"CHẨN ĐOÁN GIAI ĐOẠN 3 — TRẠNG THÁI CHUNG: {overall}")
    print("=" * 76)
    for c in checks:
        print(f"[{c['status']:4s}] {c['check_id']} | {c['name']}")
    print("-" * 76)
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
