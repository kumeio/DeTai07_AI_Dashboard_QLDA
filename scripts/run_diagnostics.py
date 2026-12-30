"""Công cụ Chạy Chẩn đoán 6 Tầng Tổng thể — Đề tài 07 (Phiên bản bàn giao v1.0.0).

Cách dùng:
    .venv/bin/python scripts/run_diagnostics.py --mode full --output exports/final_diagnostic_report.json
"""

from __future__ import annotations

import argparse
import importlib
import io
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import inspect, text

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog, Project, Task, WorkItem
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

REQUIRED_MODULES = [
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pymysql",
    "pydantic",
    "openpyxl",
    "docx",
    "reportlab",
    "httpx",
    "pytest",
]
EXPECTED_TABLES = {
    "users",
    "projects",
    "work_items",
    "tasks",
    "progress_logs",
    "diagnostic_runs",
    "diagnostic_alerts",
    "ai_reports",
    "audit_logs",
}


def layer_1_environment() -> dict:
    py_ok = sys.version_info >= (3, 11)
    missing_pkgs = []
    for mod in REQUIRED_MODULES:
        try:
            importlib.import_module(mod)
        except ImportError:
            missing_pkgs.append(mod)

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    writable_ok = True
    for folder in (settings.data_dir, settings.exports_dir):
        probe = folder / ".write_probe"
        try:
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError:
            writable_ok = False

    env_example_ok = (ROOT_DIR / ".env.example").is_file()
    ai_st = ai_service.get_ai_status(timeout_seconds=1.5)
    gemini_reachable = False
    if ai_st["provider"] == "gemini" and ai_st.get("gemini_configured"):
        try:
            import httpx

            r_gem = httpx.get(
                f"{settings.gemini_api_base_url}/models/{settings.gemini_model}",
                headers={"x-goog-api-key": settings.gemini_api_key},
                timeout=5.0,
            )
            gemini_reachable = r_gem.status_code == 200
        except Exception:
            gemini_reachable = False

    ai_ready = (
        gemini_reachable
        if ai_st["provider"] == "gemini" and ai_st.get("gemini_configured")
        else (ai_st["service_online"] or ai_st["offline_fallback_enabled"])
    )

    ok = py_ok and not missing_pkgs and writable_ok and env_example_ok and ai_ready
    return {
        "layer_id": "L1_ENVIRONMENT",
        "name": "Tầng 1 — Môi trường Python, Thư viện, Quyền ghi & AI Gateway (Gemini/Ollama)",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "python_version": sys.version.split()[0],
            "missing_packages": missing_pkgs,
            "data_and_exports_writable": writable_ok,
            "env_example_present": env_example_ok,
            "ai_provider": ai_st["provider"],
            "gemini_configured": ai_st.get("gemini_configured", False),
            "gemini_reachable": gemini_reachable,
            "configured_model": ai_st["configured_model"],
            "offline_fallback_enabled": ai_st["offline_fallback_enabled"],
        },
    }


def layer_2_database_integrity() -> dict:
    init_db(engine)
    tables = set(inspect(engine).get_table_names())
    missing_tables = sorted(EXPECTED_TABLES - tables)

    with SessionLocal() as db:
        c1 = seed_database(db, reset=True)
    with SessionLocal() as db:
        c2 = seed_database(db, reset=False)

    fk_ok = True
    fk_violations: list = []
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar()
            fk_violations = [list(r) for r in conn.execute(text("PRAGMA foreign_key_check")).fetchall()]
            fk_ok = fk_enabled == 1 and len(fk_violations) == 0

    weight_issues: list[str] = []
    cycles: list[list[str]] = []
    with SessionLocal() as db:
        for p in db.query(Project).all():
            wis = db.query(WorkItem).filter(WorkItem.project_id == p.id).all()
            if abs(sum(w.weight_pct for w in wis) - 100.0) > 0.01:
                weight_issues.append(f"Project {p.code}")
            for wi in wis:
                tasks = db.query(Task).filter(Task.work_item_id == wi.id).all()
                if abs(sum(t.weight_pct for t in tasks) - 100.0) > 0.01:
                    weight_issues.append(f"{p.code}/{wi.code}")

        all_tasks = db.query(Task).all()
        id_to_code = {t.id: t.code for t in all_tasks}
        graph: dict[int, list[int]] = defaultdict(list)
        for t in all_tasks:
            if t.predecessor_task_id is not None:
                graph[t.predecessor_task_id].append(t.id)
        state: dict[int, int] = {}

        def dfs(n: int, path: list[int]) -> None:
            state[n] = 1
            for nxt in graph.get(n, []):
                if state.get(nxt, 0) == 1:
                    cycles.append([id_to_code[i] for i in path + [nxt]])
                elif state.get(nxt, 0) == 0:
                    dfs(nxt, path + [nxt])
            state[n] = 2

        for t in all_tasks:
            if state.get(t.id, 0) == 0:
                dfs(t.id, [t.id])

    ok = (not missing_tables) and (c1 == c2) and fk_ok and (not weight_issues) and (not cycles)
    return {
        "layer_id": "L2_DATABASE_INTEGRITY",
        "name": "Tầng 2 — Toàn vẹn CSDL 9 bảng, Seed Idempotent, FK, Trọng số WBS & DAG",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "table_count": len(tables),
            "missing_tables": missing_tables,
            "seed_idempotent": c1 == c2,
            "seed_counts": c1,
            "fk_violations": fk_violations,
            "weight_issues": weight_issues,
            "cycles": cycles,
        },
    }


def layer_3_rule_engine() -> dict:
    paths = generate_sample_excel_files()
    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        p2_id = next(p["id"] for p in projects if p["code"] == "DA-XD-2026-02")

        bad_imp = client.post(
            f"/api/projects/{p1_id}/import/excel?user_id=3",
            files={
                "file": (
                    "DuLieu_Loi_ChanDoan_DQ.xlsx",
                    Path(paths["faulty_sample"]).read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()
        dq_rules = sorted({i["rule_code"] for i in bad_imp["dq_report"]["issues"]})

        run_a = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        run_b = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        run_p2 = client.post(
            f"/api/projects/{p2_id}/diagnostics/run",
            json={"as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()

    r_rules = sorted(run_a["rule_counts"].keys())
    deterministic = run_a["snapshot_hash"] == run_b["snapshot_hash"]
    ok = (
        not bad_imp["imported"]
        and dq_rules == [f"DQ0{i}" for i in range(1, 9)]
        and r_rules == [f"R{i:02d}" for i in range(1, 11)]
        and run_a["total_alerts"] == 20
        and deterministic
        and run_p2["total_alerts"] == 0
        and run_p2["health_score"] == 100.0
    )
    return {
        "layer_id": "L3_RULE_ENGINE",
        "name": "Tầng 3 — Động cơ Chẩn đoán Xác định (DQ01–DQ08, R01–R10 & SHA-256 Hash)",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "caught_dq_rules": dq_rules,
            "p1_triggered_rules": r_rules,
            "p1_total_alerts": run_a["total_alerts"],
            "p1_health_score": run_a["health_score"],
            "snapshot_hash_deterministic": deterministic,
            "p2_total_alerts": run_p2["total_alerts"],
            "p2_health_score": run_p2["health_score"],
        },
    }


def layer_4_api_and_dashboard() -> dict:
    endpoints = [
        "/api/health",
        "/api/users",
        "/api/projects",
        f"/api/dashboard/portfolio?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}",
        "/",
        "/static/css/styles.css",
        "/static/js/api.js",
        "/static/js/charts.js",
        "/static/js/app.js",
    ]
    statuses: dict[str, int] = {}
    with TestClient(app) as client:
        for ep in endpoints:
            statuses[ep] = client.get(ep).status_code
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        r_dash = client.get(
            f"/api/dashboard/projects/{p1_id}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        )
        statuses["project_dashboard"] = r_dash.status_code
        dash_body = r_dash.json()
        app_version = client.get("/openapi.json").json().get("info", {}).get("version")

    ok = (
        all(code == 200 for code in statuses.values())
        and len(dash_body.get("gantt_tasks", [])) == 22
        and len(dash_body.get("s_curve", [])) >= 10
        and app_version == "1.0.0"
    )
    return {
        "layer_id": "L4_API_AND_DASHBOARD",
        "name": "Tầng 4 — REST API, Giao diện Web Dashboard SPA & Tài nguyên tĩnh",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "app_version": app_version,
            "endpoint_statuses": statuses,
            "gantt_task_count": len(dash_body.get("gantt_tasks", [])),
            "s_curve_points": len(dash_body.get("s_curve", [])),
        },
    }


def layer_5_ai_and_security() -> dict:
    secrets = ["0908.111.999", "baomat@miennam.vn", "079099444555", "HD-MAT-2026/01"]
    with SessionLocal() as db:
        t06 = db.query(Task).filter(Task.code == "T-06").one()
        orig_note = t06.issue_note
        t06.issue_note = f"SĐT {secrets[0]}, Email {secrets[1]}, CCCD: {secrets[2]}, Hợp đồng số: {secrets[3]}"
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        db.commit()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        snap, red_count = ai_service.build_ai_input_snapshot(run)
        t06.issue_note = orig_note
        db.commit()

    leaked = [s for s in secrets if s in json.dumps(snap, ensure_ascii=False)]
    grounded = ai_service.generate_offline_narrative(snap)
    st_grounded, _ = ai_service.verify_ai_output(grounded, snap)
    hallucinated = {
        "summary_md": "Tiến độ thực tế dự án: **98.0%** | SPI dự án: **1.80** | [T-99 | R01] | [T-01 | R01]",
        "attention_points": [],
        "citations": [{"entity_type": "TASK", "entity_code": "T-99", "rule_code": "R01", "metric_evidence": "x"}],
    }
    st_hallucinated, _ = ai_service.verify_ai_output(hallucinated, snap)

    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        rep = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()
        r_eng = client.post(
            f"/api/ai-reports/{rep['id']}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 3},
        )
        r_view = client.post(
            f"/api/ai-reports/{rep['id']}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 5},
        )
        r_mgr = client.post(
            f"/api/ai-reports/{rep['id']}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 2, "manager_comment": "Xác nhận L5."},
        )

    with SessionLocal() as db:
        audit_reviews = db.query(AuditLog).filter(AuditLog.action == "REVIEW_AI_REPORT").count()

    ok = (
        not leaked
        and red_count >= 4
        and st_grounded == "VERIFIED"
        and st_hallucinated == "FAILED"
        and r_eng.status_code == 403
        and r_view.status_code == 403
        and r_mgr.status_code == 200
        and audit_reviews >= 1
    )
    return {
        "layer_id": "L5_AI_AND_SECURITY",
        "name": "Tầng 5 — Bảo mật PII Zero-Leakage, Chống ảo giác AI & Phân quyền RBAC",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "pii_redaction_count": red_count,
            "pii_leaked": leaked,
            "fact_check_grounded": st_grounded,
            "fact_check_hallucinated": st_hallucinated,
            "engineer_review_status": r_eng.status_code,
            "viewer_review_status": r_view.status_code,
            "manager_review_status": r_mgr.status_code,
            "audit_review_records": audit_reviews,
        },
    }


def _docx_text(raw: bytes) -> str:
    doc = Document(io.BytesIO(raw))
    out = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells:
                out.append(c.text)
    return "\n".join(out)


def layer_6_export_roundtrip() -> dict:
    with SessionLocal() as db:
        seed_database(db, reset=True)

    with TestClient(app) as client:
        p1_id = next(p["id"] for p in client.get("/api/projects").json() if p["code"] == "DA-GT-2026-01")
        r_xlsx = client.get(f"/api/projects/{p1_id}/export/excel?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}")
        wb = load_workbook(io.BytesIO(r_xlsx.content))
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

        rep_id = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        ).json()["id"]
        draft_txt = _docx_text(
            client.get(f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}").content
        )
        client.post(
            f"/api/ai-reports/{rep_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 2, "manager_comment": "Xác nhận L6."},
        )
        app_docx_bytes = client.get(
            f"/api/projects/{p1_id}/export/docx?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        ).content
        app_txt = _docx_text(app_docx_bytes)
        pdf_bytes = client.get(
            f"/api/projects/{p1_id}/export/pdf?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        ).content

    ok = (
        wb.sheetnames == [SHEET_PROGRESS, SHEET_KPI, SHEET_ALERTS]
        and rt["dq_report"]["passed_gate"] is True
        and rt["dq_report"]["score"] == 100.0
        and DRAFT_WATERMARK_TEXT in draft_txt
        and APPROVED_STAMP_TEXT in app_txt
        and DRAFT_WATERMARK_TEXT not in app_txt
        and pdf_bytes.startswith(b"%PDF-1.")
        and pdf_bytes.rstrip().endswith(b"%%EOF")
        and len(pdf_bytes) > 3000
    )
    return {
        "layer_id": "L6_EXPORT_ROUNDTRIP",
        "name": "Tầng 6 — Xuất Báo cáo Excel Round-trip, Word (DRAFT/APPROVED) & PDF Unicode",
        "status": "PASS" if ok else "FAIL",
        "details": {
            "excel_sheets": wb.sheetnames,
            "excel_roundtrip_dq_score": rt["dq_report"]["score"],
            "docx_draft_watermark_ok": DRAFT_WATERMARK_TEXT in draft_txt,
            "docx_approved_stamp_ok": APPROVED_STAMP_TEXT in app_txt and DRAFT_WATERMARK_TEXT not in app_txt,
            "pdf_size_bytes": len(pdf_bytes),
            "pdf_valid_signature": pdf_bytes.startswith(b"%PDF-1.") and pdf_bytes.rstrip().endswith(b"%%EOF"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Chạy chẩn đoán 6 tầng tổng thể — Đề tài 07")
    parser.add_argument("--mode", choices=["full", "quick"], default="full")
    parser.add_argument(
        "--output",
        default="exports/final_diagnostic_report.json",
        help="Đường dẫn tệp báo cáo JSON xuất ra",
    )
    args = parser.parse_args()

    runners = [
        layer_1_environment,
        layer_2_database_integrity,
        layer_3_rule_engine,
        layer_4_api_and_dashboard,
    ]
    if args.mode == "full":
        runners.extend([layer_5_ai_and_security, layer_6_export_roundtrip])

    layers = [fn() for fn in runners]

    # Khôi phục trạng thái demo sạch: Seed + 1 phiên chẩn đoán + 1 bản nháp AI (auto -> ưu tiên Gemini)
    demo_ai_meta = {}
    with SessionLocal() as db:
        seed_database(db, reset=True)
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        demo_rep = ai_service.generate_and_persist_ai_report(db, run.id, mode="auto", user_id=2)
        demo_ai_meta = {
            "provider": demo_rep.provider,
            "model_name": demo_rep.model_name,
            "fact_check_status": demo_rep.fact_check_status,
            "redaction_count": demo_rep.redaction_count,
            "report_id": demo_rep.id,
        }

    passed = sum(1 for l in layers if l["status"] == "PASS")
    failed = sum(1 for l in layers if l["status"] == "FAIL")
    overall = "PASS" if failed == 0 else "FAIL"

    report = {
        "project": "Đề tài 07 — Ứng dụng AI & Dashboard Quản lý Dự án Xây dựng (v1.0.0)",
        "mode": args.mode,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "summary": {
            "total_layers": len(layers),
            "pass": passed,
            "fail": failed,
            "demo_ai": demo_ai_meta,
        },
        "layers": layers,
    }

    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = ROOT_DIR / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 82)
    print(f"CHẨN ĐOÁN TỔNG THỂ 6 TẦNG ({args.mode.upper()}) — KẾT QUẢ CHUNG: {overall} ({passed}/{len(layers)} PASS)")
    print("=" * 82)
    for l in layers:
        print(f"[{l['status']:4s}] {l['layer_id']:22s} | {l['name']}")
    print("-" * 82)
    print(
        f"Demo AI Report #{demo_ai_meta['report_id']}: provider={demo_ai_meta['provider']} | "
        f"model={demo_ai_meta['model_name']} | fact_check={demo_ai_meta['fact_check_status']}"
    )
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
