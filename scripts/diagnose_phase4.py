"""Script chạy chẩn đoán tự động cho Giai đoạn 4 (Ollama Gateway, Ẩn danh PII, Fact-Check & Phê duyệt AI).

Chạy bằng lệnh:
    .venv/bin/python scripts/diagnose_phase4.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog, Project, Task
from app.services import ai_service
from app.services.rule_engine import run_and_persist_diagnostics
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


def check_ai_gateway_and_fallback() -> dict:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        p2 = db.query(Project).filter(Project.code == "DA-XD-2026-02").one()
        p1_id, p2_id = p1.id, p2.id

    with TestClient(app) as client:
        st = client.get("/api/ai/status").json()
        r1 = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "auto", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        r2 = client.post(
            f"/api/projects/{p2_id}/ai-summary",
            json={"mode": "auto", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )

    b1 = r1.json()
    b2 = r2.json()
    ok = (
        r1.status_code == 200
        and r2.status_code == 200
        and b1["fact_check_status"] == "VERIFIED"
        and b2["fact_check_status"] == "VERIFIED"
    )
    return {
        "check_id": "P4-01",
        "name": "Cổng AI (Google Gemini / Ollama) & Cơ chế dự phòng Offline Fallback",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "provider": st.get("provider"),
            "gemini_configured": st.get("gemini_configured"),
            "gemini_model": st.get("gemini_model"),
            "service_online": st["service_online"],
            "configured_model": st["configured_model"],
            "project_1_provider_used": b1["provider"],
            "project_1_model_used": b1["model_name"],
            "project_1_fact_check": b1["fact_check_status"],
            "project_2_provider_used": b2["provider"],
            "project_2_model_used": b2["model_name"],
            "project_2_fact_check": b2["fact_check_status"],
            "fallback_used": b1["fact_check_details"].get("fallback_used", False),
        },
    }


def check_pii_redaction_before_ai() -> dict:
    secrets = ["0908.777.666", "matkhau@miennam.vn", "079099654321", "HD-MAT-2026/07"]
    with SessionLocal() as db:
        t06 = db.query(Task).filter(Task.code == "T-06").one()
        t06.issue_note = (
            f"SĐT {secrets[0]}, email {secrets[1]}, CCCD: {secrets[2]}, Hợp đồng số: {secrets[3]}"
        )
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        db.commit()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        snap, red_count = ai_service.build_ai_input_snapshot(run)

    dumped = json.dumps(snap, ensure_ascii=False)
    leaked = [s for s in secrets if s in dumped]
    ok = (len(leaked) == 0) and (red_count >= 4)
    return {
        "check_id": "P4-02",
        "name": "Bảo mật ẩn danh PII trước khi chuyển dữ liệu sang AI (Zero-Leakage)",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "redaction_count": red_count,
            "leaked_secrets": leaked,
        },
    }


def check_fact_checker_hallucination_detection() -> dict:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        snap, _ = ai_service.build_ai_input_snapshot(run)

    grounded = ai_service.generate_offline_narrative(snap)
    st_ok, det_ok = ai_service.verify_ai_output(grounded, snap)

    hallucinated = {
        "summary_md": (
            "Tiến độ thực tế dự án: **99.0%** | SPI dự án: **1.95** | "
            "Tổng số cảnh báo: **0**. Lỗi ở [T-99 | R01] và [T-01 | R01]."
        ),
        "attention_points": [],
        "citations": [
            {"entity_type": "TASK", "entity_code": "T-99", "rule_code": "R01", "metric_evidence": "fake"}
        ],
    }
    st_bad, det_bad = ai_service.verify_ai_output(hallucinated, snap)

    ok = (
        st_ok == "VERIFIED"
        and st_bad == "FAILED"
        and "T-99" in det_bad["unknown_entities"]
        and "T-01|R01" in det_bad["ungrounded_rule_pairs"]
        and len(det_bad["numeric_mismatches"]) >= 2
    )
    return {
        "check_id": "P4-03",
        "name": "Bộ hậu kiểm chống ảo giác (Fact-Check Verifier: Chuẩn vs Bịa số liệu)",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "grounded_status": st_ok,
            "grounded_checked_numeric_items": det_ok["checked_numeric_items"],
            "hallucinated_status": st_bad,
            "caught_unknown_entities": det_bad["unknown_entities"],
            "caught_ungrounded_pairs": det_bad["ungrounded_rule_pairs"],
            "caught_numeric_mismatches": det_bad["numeric_mismatches"],
        },
    }


def check_manager_rbac_and_approval_audit() -> dict:
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        r_gen = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "user_id": 2},
        )
        rep_id = r_gen.json()["id"]

        r_eng_blocked = client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 3},
        )
        r_mgr_ok = client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={
                "approval_status": "APPROVED",
                "reviewer_user_id": 2,
                "manager_comment": "Xác nhận báo cáo hợp lệ.",
            },
        )

    with SessionLocal() as db:
        audit_cnt = db.query(AuditLog).filter(AuditLog.action == "REVIEW_AI_REPORT").count()

    ok = (
        r_eng_blocked.status_code == 403
        and r_mgr_ok.status_code == 200
        and r_mgr_ok.json()["approval_status"] == "APPROVED"
        and audit_cnt >= 1
    )
    return {
        "check_id": "P4-04",
        "name": "Phân quyền RBAC duyệt AI (ENGINEER bị chặn 403, MANAGER duyệt 200) & Audit Log",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "engineer_review_http": r_eng_blocked.status_code,
            "manager_review_http": r_mgr_ok.status_code,
            "final_approval_status": r_mgr_ok.json().get("approval_status"),
            "approved_by_name": r_mgr_ok.json().get("approved_by_name"),
            "review_audit_records": audit_cnt,
        },
    }


def main() -> int:
    checks = [
        check_ai_gateway_and_fallback(),
        check_pii_redaction_before_ai(),
        check_fact_checker_hallucination_detection(),
        check_manager_rbac_and_approval_audit(),
    ]

    # Khôi phục CSDL sạch sau khi chạy chẩn đoán
    with SessionLocal() as db:
        seed_database(db, reset=True)

    summary = {
        "pass": sum(1 for c in checks if c["status"] == "PASS"),
        "warn": sum(1 for c in checks if c["status"] == "WARN"),
        "fail": sum(1 for c in checks if c["status"] == "FAIL"),
    }
    overall = "PASS" if summary["fail"] == 0 else "FAIL"
    report = {
        "phase": "Giai đoạn 4 — Tích hợp AI (Google Gemini / Ollama), Ẩn danh PII, Hậu kiểm & Phê duyệt AI",
        "overall_status": overall,
        "summary": summary,
        "checks": checks,
    }
    out_path = settings.exports_dir / "diagnostic_phase4_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"CHẨN ĐOÁN GIAI ĐOẠN 4 — TRẠNG THÁI CHUNG: {overall}")
    print("=" * 76)
    for c in checks:
        print(f"[{c['status']:4s}] {c['check_id']} | {c['name']}")
    print("-" * 76)
    print(f"Tổng hợp: PASS={summary['pass']} | WARN={summary['warn']} | FAIL={summary['fail']}")
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
