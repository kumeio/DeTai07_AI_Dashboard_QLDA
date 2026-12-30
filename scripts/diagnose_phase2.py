"""Script chạy chẩn đoán tự động cho Giai đoạn 2 (Kiểm định DQ01–DQ08, PII Redactor & Rule Engine R01–R10).

Chạy bằng lệnh:
    .venv/bin/python scripts/diagnose_phase2.py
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
from app.models import Project
from app.services.data_quality import redact_pii_text, validate_import_rows
from app.services.rule_engine import run_and_persist_diagnostics
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


def check_dq_and_pii_guardrails() -> dict:
    faulty_rows = [
        {
            "work_item_code": "HM-01",
            "work_item_weight_pct": 85.0,  # DQ05 (project sum != 100)
            "code": "T-ERR-1",
            "name": "",  # DQ01
            "assignee_name": "KS. A (0908.111.222)",  # DQ08
            "planned_start": "2026-04-20",
            "planned_end": "2026-04-10",  # DQ02
            "weight_pct": 60.0,  # DQ05 (task sum != 100)
            "actual_progress_pct": 120.0,  # DQ03
            "status": "COMPLETED",
            "predecessor_code": "T-ERR-2",  # DQ06 cycle
            "issue_note": "Email: test@company.vn, CCCD: 079099888777",
        },
        {
            "work_item_code": "HM-01",
            "work_item_weight_pct": 85.0,
            "code": "T-ERR-2",
            "name": "Công việc 2",
            "assignee_name": "KS. B",
            "planned_start": "2026-04-01",
            "planned_end": "2026-04-15",
            "weight_pct": 20.0,
            "actual_progress_pct": 50.0,
            "status": "COMPLETED",  # DQ07 (COMPLETED nhưng 50%)
            "predecessor_code": "T-ERR-1",  # DQ06 cycle
        },
        {
            "work_item_code": "HM-01",
            "code": "T-ERR-2",  # DQ04 duplicate
            "name": "Bản sao trùng mã",
            "assignee_name": "KS. B",
            "planned_start": "2026-04-01",
            "planned_end": "2026-04-15",
            "weight_pct": 10.0,
            "actual_progress_pct": 0.0,
            "status": "NOT_STARTED",
        },
    ]
    report = validate_import_rows(faulty_rows, project_code="DA-FAULTY")
    triggered_dq = sorted({i.rule_code for i in report.issues})
    expected_dq = [f"DQ0{i}" for i in range(1, 9)]

    red = redact_pii_text("SĐT 0909123456, mail a@b.com, CCCD 079123456789, Hợp đồng số: HD-07/MN")
    all_ok = (triggered_dq == expected_dq) and (not report.passed_gate) and (red.total_redactions == 4)
    return {
        "check_id": "P2-01",
        "name": "Kiểm định đủ 8 quy tắc chất lượng dữ liệu (DQ01–DQ08) & Ẩn danh PII",
        "status": "PASS" if all_ok else "FAIL",
        "details": {
            "expected_dq_rules": expected_dq,
            "triggered_dq_rules": triggered_dq,
            "passed_gate_on_faulty_data": report.passed_gate,
            "pii_redactions_tested": red.total_redactions,
            "redacted_sample": red.redacted_text,
        },
    }


def check_rule_engine_coverage_and_determinism() -> dict:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        p2 = db.query(Project).filter(Project.code == "DA-XD-2026-02").one()

        run1_a = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run1_b = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run2 = run_and_persist_diagnostics(db, p2.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)

        p1_summary = json.loads(run1_a.summary_json)
        p1_rules = sorted(p1_summary["rule_counts"].keys())
        expected_r = [f"R{i:02d}" for i in range(1, 11)]
        deterministic = run1_a.snapshot_hash == run1_b.snapshot_hash

        ok = (
            p1_rules == expected_r
            and deterministic
            and len(run2.alerts) == 0
            and run2.health_score == 100.0
        )
        return {
            "check_id": "P2-02",
            "name": "Độ phủ 10 quy tắc R01–R10, Đối chiếu Dự án khỏe mạnh & Tính bất biến Hash",
            "status": "PASS" if ok else "FAIL",
            "details": {
                "as_of_date": DEFAULT_AS_OF_DATE.isoformat(),
                "project_1": {
                    "code": p1.code,
                    "planned_pct": run1_a.planned_pct,
                    "actual_pct": run1_a.actual_pct,
                    "sv_pct": run1_a.schedule_variance_pct,
                    "spi": run1_a.spi,
                    "health_score": run1_a.health_score,
                    "health_status": p1_summary["health_status"],
                    "triggered_rules": p1_summary["rule_counts"],
                    "total_alerts": len(run1_a.alerts),
                    "snapshot_hash": run1_a.snapshot_hash,
                    "deterministic_repeat_match": deterministic,
                },
                "project_2": {
                    "code": p2.code,
                    "planned_pct": run2.planned_pct,
                    "actual_pct": run2.actual_pct,
                    "sv_pct": run2.schedule_variance_pct,
                    "spi": run2.spi,
                    "health_score": run2.health_score,
                    "total_alerts": len(run2.alerts),
                },
            },
        }


def check_diagnostics_rest_api() -> dict:
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = projects[0]["id"]
        r_run = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        run_data = r_run.json()
        alert_id = run_data["alerts"][0]["id"]
        r_ack = client.patch(
            f"/api/diagnostics/alerts/{alert_id}/ack",
            json={"ack_status": "ACKNOWLEDGED", "ack_note": "Đã tiếp nhận xử lý", "user_id": 2},
        )
        r_latest = client.get(f"/api/projects/{p1_id}/diagnostics/latest")

    ok = (
        r_run.status_code == 200
        and r_ack.status_code == 200
        and r_ack.json()["ack_status"] == "ACKNOWLEDGED"
        and r_latest.status_code == 200
    )
    return {
        "check_id": "P2-03",
        "name": "Kiểm tra REST API Chẩn đoán & Luồng xác nhận cảnh báo (Alert Ack)",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "run_endpoint_status": r_run.status_code,
            "ack_endpoint_status": r_ack.status_code,
            "latest_endpoint_status": r_latest.status_code,
            "acknowledged_alert_id": alert_id,
        },
    }


def main() -> int:
    checks = [
        check_dq_and_pii_guardrails(),
        check_rule_engine_coverage_and_determinism(),
        check_diagnostics_rest_api(),
    ]
    summary = {
        "pass": sum(1 for c in checks if c["status"] == "PASS"),
        "warn": sum(1 for c in checks if c["status"] == "WARN"),
        "fail": sum(1 for c in checks if c["status"] == "FAIL"),
    }
    overall = "PASS" if summary["fail"] == 0 else "FAIL"
    report = {
        "phase": "Giai đoạn 2 — Động cơ Chẩn đoán (DQ01–DQ08, PII Redactor & R01–R10)",
        "overall_status": overall,
        "summary": summary,
        "checks": checks,
    }
    out_path = settings.exports_dir / "diagnostic_phase2_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"CHẨN ĐOÁN GIAI ĐOẠN 2 — TRẠNG THÁI CHUNG: {overall}")
    print("=" * 76)
    for c in checks:
        print(f"[{c['status']:4s}] {c['check_id']} | {c['name']}")
    p1_info = checks[1]["details"]["project_1"]
    p2_info = checks[1]["details"]["project_2"]
    print("-" * 76)
    print(
        f"  • {p1_info['code']}: Kế hoạch={p1_info['planned_pct']}% | Thực tế={p1_info['actual_pct']}% | "
        f"SV={p1_info['sv_pct']:+.2f}% | SPI={p1_info['spi']} | Health={p1_info['health_score']} ({p1_info['health_status']}) | "
        f"Cảnh báo={p1_info['total_alerts']} ({len(p1_info['triggered_rules'])}/10 quy tắc)"
    )
    print(
        f"  • {p2_info['code']}: Kế hoạch={p2_info['planned_pct']}% | Thực tế={p2_info['actual_pct']}% | "
        f"SV={p2_info['sv_pct']:+.2f}% | SPI={p2_info['spi']} | Health={p2_info['health_score']} (GOOD) | "
        f"Cảnh báo={p2_info['total_alerts']}"
    )
    print("-" * 76)
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
