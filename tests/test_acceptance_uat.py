"""Bộ 12 Kịch bản Kiểm thử Nghiệm thu (UAT-01 .. UAT-12) — Đề tài 07.

Ánh xạ trực tiếp tới 5 tiêu chí nghiệm thu tại Mục VIII và quy định bảo mật tại Mục X
của Đề cương Thực tập CNTT (Công ty CP XD-GT-DV-TM Miền Nam):
- VIII.1 (UAT-01, UAT-02): Theo dõi tối thiểu 01 dự án mẫu nhiều hạng mục, chặn vòng lặp WBS.
- VIII.2 (UAT-03, UAT-04): Dashboard hiển thị kế hoạch, thực tế, trạng thái, S-Curve & Gantt.
- VIII.3 (UAT-05, UAT-06): Cảnh báo dựa trên quy tắc xác định (không suy diễn) & hash bất biến.
- VIII.4 (UAT-07, UAT-08, UAT-09): AI đối chiếu dữ liệu nguồn, chống ảo giác, ẩn danh PII & duyệt RBAC.
- VIII.5 (UAT-10, UAT-11, UAT-12): Cập nhật dữ liệu (Web/Excel có cổng DQ) & xuất Excel/Word/PDF.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog, Project, Task
from app.services import ai_service
from app.services.excel_service import (
    SHEET_ALERTS,
    SHEET_KPI,
    SHEET_PROGRESS,
    generate_sample_excel_files,
)
from app.services.report_exporter import APPROVED_STAMP_TEXT, DRAFT_WATERMARK_TEXT
from app.services.rule_engine import run_and_persist_diagnostics
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


@pytest.fixture(autouse=True)
def _reset_seed_db() -> None:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)


def _docx_all_text(raw_bytes: bytes) -> str:
    doc = Document(io.BytesIO(raw_bytes))
    chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    return "\n".join(chunks)


def test_uat_01_multi_project_and_multi_wbs_hierarchy() -> None:
    """UAT-01 (VIII.1): Theo dõi tối thiểu 01 dự án mẫu nhiều hạng mục (thực tế: 02 dự án)."""
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        assert len(projects) == 2
        p1 = next(p for p in projects if p["code"] == "DA-GT-2026-01")
        p2 = next(p for p in projects if p["code"] == "DA-XD-2026-02")
        assert p1["work_item_count"] == 5 and p1["task_count"] == 22
        assert p2["work_item_count"] == 3 and p2["task_count"] == 10

        detail = client.get(f"/api/projects/{p1['id']}").json()
        assert detail["client_code"] == "CDT-MN-001"
        assert sum(w["weight_pct"] for w in detail["work_items"]) == pytest.approx(100.0)
        for wi in detail["work_items"]:
            assert sum(t["weight_pct"] for t in wi["tasks"]) == pytest.approx(100.0)
            for t in wi["tasks"]:
                assert t["assignee_name"] and t["planned_start"] and t["planned_end"]


def test_uat_02_create_wbs_and_block_cyclic_dependencies() -> None:
    """UAT-02 (VIII.1): Thêm dự án/hạng mục/công việc và chặn chu trình phụ thuộc (DQ06)."""
    with TestClient(app) as client:
        r_p = client.post(
            "/api/projects",
            json={
                "code": "DA-UAT-01",
                "name": "Dự án kiểm thử nghiệm thu UAT",
                "location": "Khu vực D",
                "client_code": "CDT-UAT-01",
                "planned_start": "2026-05-01",
                "planned_end": "2026-07-01",
                "budget_vnd": 5_000_000_000,
                "status": "PLANNING",
                "user_id": 2,
            },
        )
        assert r_p.status_code == 201
        pid = r_p.json()["id"]

        r_wi = client.post(
            f"/api/projects/{pid}/work-items",
            json={"code": "HM-U1", "name": "Hạng mục nền móng", "weight_pct": 100.0, "user_id": 2},
        )
        assert r_wi.status_code == 201
        wi_id = r_wi.json()["id"]

        t1 = client.post(
            f"/api/work-items/{wi_id}/tasks",
            json={
                "code": "TU-01",
                "name": "Đào hố móng",
                "assignee_name": "KS. An",
                "planned_start": "2026-05-01",
                "planned_end": "2026-05-10",
                "weight_pct": 50.0,
                "user_id": 2,
            },
        ).json()
        t2 = client.post(
            f"/api/work-items/{wi_id}/tasks",
            json={
                "code": "TU-02",
                "name": "Đổ bê tông lót",
                "assignee_name": "KS. Bình",
                "planned_start": "2026-05-11",
                "planned_end": "2026-05-20",
                "weight_pct": 50.0,
                "predecessor_task_id": t1["id"],
                "user_id": 2,
            },
        ).json()

        r_cyc = client.patch(
            f"/api/tasks/{t1['id']}",
            json={"predecessor_task_id": t2["id"], "user_id": 2},
        )
        assert r_cyc.status_code == 400
        assert "DQ06" in r_cyc.json()["detail"]


def test_uat_03_dashboard_kpis_planned_actual_sv_spi_health() -> None:
    """UAT-03 (VIII.2): Dashboard hiển thị chính xác kế hoạch, thực tế, SV%, SPI & trạng thái."""
    with TestClient(app) as client:
        port = client.get(f"/api/dashboard/portfolio?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}").json()
        assert port["project_count"] == 2
        assert port["healthy_count"] == 1
        assert port["critical_count"] == 1

        p1 = next(p for p in port["projects"] if p["code"] == "DA-GT-2026-01")
        p2 = next(p for p in port["projects"] if p["code"] == "DA-XD-2026-02")

        assert p1["planned_pct"] == 44.56 and p1["actual_pct"] == 33.22
        assert p1["schedule_variance_pct"] == pytest.approx(-11.34)
        assert p1["spi"] == 0.75 and p1["health_status"] == "CRITICAL"

        assert p2["actual_pct"] > p2["planned_pct"]
        assert p2["spi"] > 1.0 and p2["health_status"] == "GOOD"


def test_uat_04_scurve_gantt_workload_and_zero_cdn_spa() -> None:
    """UAT-04 (VIII.2): S-Curve theo tuần, 22 thanh Gantt, phân tải nhân sự & SPA offline-ready."""
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        d = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        ).json()

        as_of_pt = next(pt for pt in d["s_curve"] if pt["date"] == DEFAULT_AS_OF_DATE.isoformat())
        assert as_of_pt["planned_pct"] == d["planned_pct"]
        assert as_of_pt["actual_pct"] == d["actual_pct"]
        future_pts = [pt for pt in d["s_curve"] if pt["date"] > DEFAULT_AS_OF_DATE.isoformat()]
        assert len(future_pts) >= 5 and all(pt["actual_pct"] is None for pt in future_pts)

        assert len(d["gantt_tasks"]) == 22
        binh = next(w for w in d["assignee_workload"] if "Trần Quốc Bình" in w["assignee_name"])
        assert binh["delayed_or_blocked_tasks"] >= 3

        assert client.get("/").status_code == 200
        for asset in (
            "/static/css/styles.css",
            "/static/js/api.js",
            "/static/js/charts.js",
            "/static/js/app.js",
        ):
            r = client.get(asset)
            assert r.status_code == 200 and len(r.content) > 500


def test_uat_05_deterministic_rules_r01_to_r10_with_evidence() -> None:
    """UAT-05 (VIII.3): Phát hiện đủ 10 quy tắc R01–R10 kèm bằng chứng nguồn (không suy diễn)."""
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        p2_id = next(p["id"] for p in projects if p["code"] == "DA-XD-2026-02")

        r1 = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        r2 = client.post(
            f"/api/projects/{p2_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()

        assert set(r1["rule_counts"].keys()) == {f"R{i:02d}" for i in range(1, 11)}
        assert r1["total_alerts"] == 20
        assert all(bool(a["evidence"]) for a in r1["alerts"])
        assert r2["total_alerts"] == 0 and r2["health_score"] == 100.0


def test_uat_06_repeatability_hash_and_alert_ack_lifecycle() -> None:
    """UAT-06 (VIII.3): Chạy lặp trả cùng snapshot_hash; xác nhận cảnh báo OPEN -> ACK -> RESOLVED."""
    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        run_a = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        run_b = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        assert run_a["snapshot_hash"] == run_b["snapshot_hash"]

        aid = run_b["alerts"][0]["id"]
        assert run_b["alerts"][0]["ack_status"] == "OPEN"

        r_ack = client.patch(
            f"/api/diagnostics/alerts/{aid}/ack",
            json={"ack_status": "ACKNOWLEDGED", "ack_note": "Đã giao đội thi công kiểm tra.", "user_id": 2},
        )
        assert r_ack.status_code == 200 and r_ack.json()["ack_status"] == "ACKNOWLEDGED"

        r_res = client.patch(
            f"/api/diagnostics/alerts/{aid}/ack",
            json={"ack_status": "RESOLVED", "ack_note": "Đã khắc phục.", "user_id": 2},
        )
        assert r_res.status_code == 200 and r_res.json()["ack_status"] == "RESOLVED"

    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "UPDATE_ALERT_ACK").count() == 2


def test_uat_07_ai_summary_grounded_citations_verified() -> None:
    """UAT-07 (VIII.4): Tóm tắt AI có trích dẫn nguồn, đạt hậu kiểm VERIFIED và có disclaimer Mục X."""
    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        rep = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        assert rep["fact_check_status"] == "VERIFIED"
        assert rep["approval_status"] == "DRAFT"
        assert len(rep["citations"]) >= 6
        assert "Người quản lý" in rep["summary_md"]


def test_uat_08_fact_checker_catches_ai_hallucinations(monkeypatch: pytest.MonkeyPatch) -> None:
    """UAT-08 (VIII.4): Bộ hậu kiểm phát hiện bịa mã công việc/số liệu và chặn duyệt FAILED."""
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_id = run.id

    def _fake_hallucination(_snap, _model):
        return {
            "summary_md": (
                "Tiến độ thực tế dự án: **91.0%** | SPI dự án: **1.72** | "
                "Tổng số cảnh báo: **0**. Ghi nhận lỗi [T-99 | R01] và [T-01 | R01]."
            ),
            "attention_points": [],
            "citations": [
                {"entity_type": "TASK", "entity_code": "T-99", "rule_code": "R01", "metric_evidence": "fake"}
            ],
        }

    monkeypatch.setattr(ai_service, "_call_ollama_chat", _fake_hallucination)
    with TestClient(app) as client:
        rep = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "ollama", "user_id": 2},
        ).json()
        assert rep["fact_check_status"] == "FAILED"
        assert "T-99" in rep["fact_check_details"]["unknown_entities"]

        r_block = client.post(
            f"/api/ai-reports/{rep['id']}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 2},
        )
        assert r_block.status_code == 400


def test_uat_09_pii_redaction_and_manager_rbac_approval() -> None:
    """UAT-09 (VIII.4 & X): Ẩn danh 100% PII trước AI; phân quyền duyệt chỉ cho MANAGER/ADMIN."""
    secrets = ["0909.333.444", "uat.secret@miennam.vn", "079098765432", "HD-MAT-2026/88"]
    with SessionLocal() as db:
        t06 = db.query(Task).filter(Task.code == "T-06").one()
        t06.issue_note = f"SĐT {secrets[0]}, Email {secrets[1]}, CCCD: {secrets[2]}, Hợp đồng số: {secrets[3]}"
        db.commit()
        p1_id = db.query(Project).filter(Project.code == "DA-GT-2026-01").one().id

    with TestClient(app) as client:
        rep = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        assert rep["redaction_count"] >= 4
        snap_str = json.dumps(rep["input_snapshot"], ensure_ascii=False)
        for s in secrets:
            assert s not in snap_str

        # ENGINEER (3) & VIEWER (5) bị chặn 403
        assert (
            client.post(
                f"/api/ai-reports/{rep['id']}/review",
                json={"approval_status": "APPROVED", "reviewer_user_id": 3},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/ai-reports/{rep['id']}/review",
                json={"approval_status": "APPROVED", "reviewer_user_id": 5},
            ).status_code
            == 403
        )

        # MANAGER (2) phê duyệt thành công
        r_ok = client.post(
            f"/api/ai-reports/{rep['id']}/review",
            json={
                "approval_status": "APPROVED",
                "reviewer_user_id": 2,
                "manager_comment": "Đã kiểm chứng UAT và đồng ý thông qua.",
            },
        )
        assert r_ok.status_code == 200 and r_ok.json()["approval_status"] == "APPROVED"

    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "REVIEW_AI_REPORT").count() == 1


def test_uat_10_web_progress_update_provenance_and_live_refresh() -> None:
    """UAT-10 (VIII.5): Cập nhật tiến độ trên Web ghi nguồn WEB và làm tăng actual_pct Dashboard."""
    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        before = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        ).json()
        t06_id = next(t["id"] for t in before["gantt_tasks"] if t["code"] == "T-06")

        r_log = client.post(
            f"/api/tasks/{t06_id}/progress",
            json={
                "report_date": DEFAULT_AS_OF_DATE.isoformat(),
                "reported_pct": 100.0,
                "issue_note": "Hoàn tất bù tiến độ lắp đặt cống D1200.",
                "user_id": 3,
            },
        )
        assert r_log.status_code == 201 and r_log.json()["source_type"] == "WEB"

        after = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        ).json()
        assert after["actual_pct"] > before["actual_pct"]

    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "UPDATE_TASK_PROGRESS").count() == 1


def test_uat_11_excel_import_dq_gate_and_valid_upsert() -> None:
    """UAT-11 (VIII.5): Cổng Excel chặn file lỗi DQ01–DQ08 và nhập thành công file hợp lệ."""
    paths = generate_sample_excel_files()
    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")

        bad = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    Path(paths["faulty_sample"]).name,
                    Path(paths["faulty_sample"]).read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()
        assert bad["imported"] is False
        assert {i["rule_code"] for i in bad["dq_report"]["issues"]} == {f"DQ0{i}" for i in range(1, 9)}

        good = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    Path(paths["valid_sample"]).name,
                    Path(paths["valid_sample"]).read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()
        assert good["imported"] is True and good["updated_tasks"] == 3

        with SessionLocal() as db:
            t06_id = db.query(Task).filter(Task.code == "T-06").one().id
        logs = client.get(f"/api/tasks/{t06_id}/progress").json()
        assert logs[-1]["source_type"] == "EXCEL_IMPORT"


def test_uat_12_export_excel_docx_pdf_with_governance_stamps() -> None:
    """UAT-12 (VIII.4 & VIII.5): Xuất Excel round-trip, Word DRAFT/APPROVED & PDF Unicode hợp lệ."""
    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")

        # Excel 3 sheet & Round-trip
        r_xlsx = client.get(f"/api/projects/{p1_id}/export/excel?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}&user_id=2")
        assert r_xlsx.status_code == 200
        assert load_workbook(io.BytesIO(r_xlsx.content)).sheetnames == [
            SHEET_PROGRESS,
            SHEET_KPI,
            SHEET_ALERTS,
        ]
        rt = client.post(
            f"/api/projects/{p1_id}/import/excel?dry_run=true",
            files={
                "file": (
                    "roundtrip.xlsx",
                    r_xlsx.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()
        assert rt["dq_report"]["passed_gate"] is True and rt["dq_report"]["score"] == 100.0

        # Sinh AI DRAFT -> xuất Word DRAFT
        rep_id = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()["id"]
        docx_draft = _docx_all_text(
            client.get(f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}").content
        )
        assert DRAFT_WATERMARK_TEXT in docx_draft

        # Phê duyệt -> xuất Word & PDF APPROVED
        client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 2, "manager_comment": "OK UAT-12"},
        )
        docx_app = _docx_all_text(
            client.get(f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}").content
        )
        assert APPROVED_STAMP_TEXT in docx_app and DRAFT_WATERMARK_TEXT not in docx_app

        r_pdf = client.get(f"/api/projects/{p1_id}/export/pdf?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}")
        assert r_pdf.status_code == 200
        assert r_pdf.content.startswith(b"%PDF-1.") and r_pdf.content.rstrip().endswith(b"%%EOF")
