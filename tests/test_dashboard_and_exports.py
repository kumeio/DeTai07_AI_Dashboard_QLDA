"""Kiểm thử tự động Giai đoạn 5: Dashboard API (Portfolio/S-Curve/Gantt), SPA Assets & Xuất Báo cáo Word/PDF."""

from __future__ import annotations

import io
import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog
from app.services.report_exporter import APPROVED_STAMP_TEXT, DRAFT_WATERMARK_TEXT
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


@pytest.fixture(autouse=True)
def _reset_db() -> None:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)


def _extract_docx_all_text(docx_bytes: bytes) -> str:
    doc = Document(io.BytesIO(docx_bytes))
    chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    return "\n".join(chunks)


def test_dashboard_portfolio_and_project_scurve_gantt() -> None:
    with TestClient(app) as client:
        r_port = client.get(f"/api/dashboard/portfolio?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}")
        assert r_port.status_code == 200
        port = r_port.json()
        assert port["project_count"] == 2
        assert port["healthy_count"] == 1
        assert port["critical_count"] == 1
        assert port["total_alerts"] == 20

        p1_id = next(p["id"] for p in port["projects"] if p["code"] == "DA-GT-2026-01")
        r_dash = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        )
        assert r_dash.status_code == 200
        d = r_dash.json()
        assert d["project_code"] == "DA-GT-2026-01"
        assert d["planned_pct"] == 44.56
        assert d["actual_pct"] == 33.22
        assert len(d["work_items"]) == 5
        assert len(d["gantt_tasks"]) == 22
        assert len(d["assignee_workload"]) >= 4
        assert len(d["s_curve"]) >= 10

        # Kiểm tra điểm tại as_of_date khớp KPI và các ngày tương lai có actual_pct=None
        as_of_pt = next(pt for pt in d["s_curve"] if pt["date"] == DEFAULT_AS_OF_DATE.isoformat())
        assert as_of_pt["planned_pct"] == d["planned_pct"]
        assert as_of_pt["actual_pct"] == d["actual_pct"]

        future_pts = [pt for pt in d["s_curve"] if pt["date"] > DEFAULT_AS_OF_DATE.isoformat()]
        assert len(future_pts) >= 5
        assert all(pt["actual_pct"] is None for pt in future_pts)


def test_dashboard_spa_and_static_assets_served() -> None:
    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "AI &amp; Dashboard Quản Lý Dự Án Xây Dựng" in r_root.text
        assert "scurve-canvas" in r_root.text

        for asset_path in (
            "/static/css/styles.css",
            "/static/js/api.js",
            "/static/js/charts.js",
            "/static/js/app.js",
        ):
            r = client.get(asset_path)
            assert r.status_code == 200, f"Thiếu asset tĩnh: {asset_path}"
            assert len(r.content) > 500


def test_docx_and_pdf_exports_reflect_draft_vs_approved_governance() -> None:
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")

        # Sinh báo cáo AI ở trạng thái DRAFT
        r_ai = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        assert r_ai.status_code == 200
        rep_id = r_ai.json()["id"]
        assert r_ai.json()["approval_status"] == "DRAFT"

        # 1. Xuất Word/PDF khi AI còn DRAFT -> phải gắn watermark/nhãn chưa phê duyệt
        r_docx_draft = client.get(
            f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        assert r_docx_draft.status_code == 200
        draft_text = _extract_docx_all_text(r_docx_draft.content)
        assert DRAFT_WATERMARK_TEXT in draft_text
        assert "DA-GT-2026-01" in draft_text
        assert "33.22%" in draft_text

        r_pdf_draft = client.get(
            f"/api/projects/{p1_id}/export/pdf?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        assert r_pdf_draft.status_code == 200
        assert r_pdf_draft.content.startswith(b"%PDF-1.")
        assert r_pdf_draft.content.rstrip().endswith(b"%%EOF")
        assert len(r_pdf_draft.content) > 3000

        # 2. MANAGER (user_id=2) phê duyệt báo cáo AI
        r_rev = client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={
                "approval_status": "APPROVED",
                "reviewer_user_id": 2,
                "manager_comment": "Đã đối chiếu khối lượng thực địa, đồng ý phát hành.",
            },
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["approval_status"] == "APPROVED"

        # 3. Xuất lại Word/PDF -> phải gắn dấu APPROVED và tên người duyệt
        r_docx_app = client.get(
            f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        assert r_docx_app.status_code == 200
        app_text = _extract_docx_all_text(r_docx_app.content)
        assert APPROVED_STAMP_TEXT in app_text
        assert "Nguyễn Hoàng Nam" in app_text
        assert DRAFT_WATERMARK_TEXT not in app_text

        r_pdf_app = client.get(
            f"/api/projects/{p1_id}/export/pdf?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2"
        )
        assert r_pdf_app.status_code == 200
        assert r_pdf_app.content.startswith(b"%PDF-1.")
        assert r_pdf_app.content.rstrip().endswith(b"%%EOF")

    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "EXPORT_DOCX").count() == 2
        assert db.query(AuditLog).filter(AuditLog.action == "EXPORT_PDF").count() == 2
