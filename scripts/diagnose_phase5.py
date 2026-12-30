"""Script chạy chẩn đoán tự động cho Giai đoạn 5 (Web Dashboard SPA & Xuất Báo cáo Word/PDF).

Chạy bằng lệnh:
    .venv/bin/python scripts/diagnose_phase5.py
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from docx import Document
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog
from app.services.report_exporter import APPROVED_STAMP_TEXT, DRAFT_WATERMARK_TEXT
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


def _docx_text(raw: bytes) -> str:
    doc = Document(io.BytesIO(raw))
    parts = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def check_dashboard_apis() -> dict:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)

    with TestClient(app) as client:
        r_port = client.get(f"/api/dashboard/portfolio?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}")
        port = r_port.json()
        p1_id = next(p["id"] for p in port["projects"] if p["code"] == "DA-GT-2026-01")
        r_dash = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        )
        d = r_dash.json()

    as_of_pt = next(pt for pt in d["s_curve"] if pt["date"] == DEFAULT_AS_OF_DATE.isoformat())
    ok = (
        r_port.status_code == 200
        and r_dash.status_code == 200
        and port["project_count"] == 2
        and len(d["gantt_tasks"]) == 22
        and len(d["work_items"]) == 5
        and as_of_pt["actual_pct"] == d["actual_pct"]
    )
    return {
        "check_id": "P5-01",
        "name": "API Dashboard đa dự án, đường cong S-Curve, Gantt & Phân tải nhân sự",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "portfolio_projects": port["project_count"],
            "s_curve_points": len(d["s_curve"]),
            "work_items": len(d["work_items"]),
            "gantt_tasks": len(d["gantt_tasks"]),
            "assignees": len(d["assignee_workload"]),
            "as_of_point_matches_kpi": as_of_pt["actual_pct"] == d["actual_pct"],
        },
    }


def check_spa_and_static_assets() -> dict:
    assets = [
        "/",
        "/static/css/styles.css",
        "/static/js/api.js",
        "/static/js/charts.js",
        "/static/js/app.js",
    ]
    results = {}
    all_ok = True
    with TestClient(app) as client:
        for path in assets:
            r = client.get(path)
            results[path] = {"status": r.status_code, "bytes": len(r.content)}
            if r.status_code != 200 or len(r.content) < 500:
                all_ok = False
    return {
        "check_id": "P5-02",
        "name": "Phục vụ giao diện Web Dashboard SPA & tài nguyên tĩnh nội bộ (Zero-CDN)",
        "status": "PASS" if all_ok else "FAIL",
        "details": results,
    }


def check_docx_export_governance() -> dict:
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")

        r_ai = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        rep_id = r_ai.json()["id"]

        r_draft = client.get(
            f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        t_draft = _docx_text(r_draft.content)

        client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={
                "approval_status": "APPROVED",
                "reviewer_user_id": 2,
                "manager_comment": "Xác nhận báo cáo định kỳ.",
            },
        )
        r_app = client.get(
            f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        t_app = _docx_text(r_app.content)

    # Lưu 1 bản mẫu Word đã duyệt vào exports/ để người dùng kiểm tra
    sample_docx_path = settings.exports_dir / "BaoCao_Mau_DA-GT-2026-01_APPROVED.docx"
    sample_docx_path.write_bytes(r_app.content)

    ok = (
        r_draft.status_code == 200
        and r_app.status_code == 200
        and DRAFT_WATERMARK_TEXT in t_draft
        and APPROVED_STAMP_TEXT in t_app
        and DRAFT_WATERMARK_TEXT not in t_app
        and "Nguyễn Hoàng Nam" in t_app
    )
    return {
        "check_id": "P5-03",
        "name": "Xuất báo cáo Word (.docx): đối chiếu dấu DRAFT vs APPROVED",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "draft_has_warning_label": DRAFT_WATERMARK_TEXT in t_draft,
            "approved_has_official_stamp": APPROVED_STAMP_TEXT in t_app,
            "approved_removes_draft_warning": DRAFT_WATERMARK_TEXT not in t_app,
            "sample_saved": str(sample_docx_path.relative_to(ROOT_DIR)),
            "approved_size_bytes": len(r_app.content),
        },
    }


def check_pdf_export_and_audit() -> dict:
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        r_pdf = client.get(
            f"/api/projects/{p1_id}/export/pdf?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )

    with SessionLocal() as db:
        docx_audits = db.query(AuditLog).filter(AuditLog.action == "EXPORT_DOCX").count()
        pdf_audits = db.query(AuditLog).filter(AuditLog.action == "EXPORT_PDF").count()

    sample_pdf_path = settings.exports_dir / "BaoCao_Mau_DA-GT-2026-01_APPROVED.pdf"
    sample_pdf_path.write_bytes(r_pdf.content)

    ok = (
        r_pdf.status_code == 200
        and r_pdf.content.startswith(b"%PDF-1.")
        and r_pdf.content.rstrip().endswith(b"%%EOF")
        and len(r_pdf.content) > 3000
        and docx_audits >= 2
        and pdf_audits >= 1
    )
    return {
        "check_id": "P5-04",
        "name": "Xuất báo cáo PDF Unicode tiếng Việt (.pdf) & Nhật ký Audit",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "pdf_http_status": r_pdf.status_code,
            "pdf_size_bytes": len(r_pdf.content),
            "valid_pdf_header_and_eof": (
                r_pdf.content.startswith(b"%PDF-1.") and r_pdf.content.rstrip().endswith(b"%%EOF")
            ),
            "sample_saved": str(sample_pdf_path.relative_to(ROOT_DIR)),
            "audit_export_docx_count": docx_audits,
            "audit_export_pdf_count": pdf_audits,
        },
    }


def main() -> int:
    checks = [
        check_dashboard_apis(),
        check_spa_and_static_assets(),
        check_docx_export_governance(),
        check_pdf_export_and_audit(),
    ]

    with SessionLocal() as db:
        seed_database(db, reset=True)

    summary = {
        "pass": sum(1 for c in checks if c["status"] == "PASS"),
        "warn": sum(1 for c in checks if c["status"] == "WARN"),
        "fail": sum(1 for c in checks if c["status"] == "FAIL"),
    }
    overall = "PASS" if summary["fail"] == 0 else "FAIL"
    report = {
        "phase": "Giai đoạn 5 — Web Dashboard Quản trị & Xuất Báo cáo Word/PDF",
        "overall_status": overall,
        "summary": summary,
        "checks": checks,
    }
    out_path = settings.exports_dir / "diagnostic_phase5_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"CHẨN ĐOÁN GIAI ĐOẠN 5 — TRẠNG THÁI CHUNG: {overall}")
    print("=" * 76)
    for c in checks:
        print(f"[{c['status']:4s}] {c['check_id']} | {c['name']}")
    print("-" * 76)
    print(f"Tổng hợp: PASS={summary['pass']} | WARN={summary['warn']} | FAIL={summary['fail']}")
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
