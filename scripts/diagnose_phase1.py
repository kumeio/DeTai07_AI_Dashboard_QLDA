"""Script chạy chẩn đoán tự động cho Giai đoạn 1 (Khởi tạo, CSDL 9 bảng, Seed, Ollama & API).

Chạy bằng lệnh:
    .venv/bin/python scripts/diagnose_phase1.py
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import Project, Task, WorkItem
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database

REQUIRED_FILES = [
    ".env.example",
    ".gitignore",
    "requirements.txt",
    "README.md",
    "app/config.py",
    "app/database.py",
    "app/models.py",
    "app/schemas.py",
    "app/main.py",
    "data/seed_data.py",
    "docs/01_KhaoSat_PhanTich_YeuCau.md",
    "docs/02_ThietKe_HeThong_CSDL_RuleEngine.md",
    "docs/05_NhatKy_ThucTap_12Tuan.md",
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


def check_structure_and_docs() -> dict:
    missing = [rel for rel in REQUIRED_FILES if not (ROOT_DIR / rel).is_file()]
    return {
        "check_id": "P1-01",
        "name": "Cấu trúc dự án & Tài liệu Mốc 1",
        "status": "PASS" if not missing else "FAIL",
        "details": {"required_count": len(REQUIRED_FILES), "missing_files": missing},
    }


def check_ai_provider_connection() -> dict:
    provider = settings.ai_provider.strip().lower()
    if provider == "gemini":
        key_configured = bool(settings.gemini_api_key.strip())
        service_online = False
        error_msg: str | None = None
        if key_configured:
            try:
                resp = httpx.get(
                    f"{settings.gemini_api_base_url.rstrip('/')}/models/{settings.gemini_model}",
                    headers={"x-goog-api-key": settings.gemini_api_key.strip()},
                    timeout=8.0,
                )
                if resp.status_code == 200:
                    service_online = True
                else:
                    error_msg = f"HTTP {resp.status_code}"
            except Exception as exc:
                error_msg = type(exc).__name__
        else:
            error_msg = "Thiếu GEMINI_API_KEY trong .env"

        if service_online:
            status = "PASS"
            note = (
                f"Google Gemini ({settings.gemini_model}, dự phòng {settings.gemini_fallback_model}) "
                "đã kết nối thành công qua HTTPS."
            )
        elif settings.ai_offline_fallback:
            status = "WARN"
            note = (
                f"Không kết nối được Gemini ({error_msg}); "
                "AI_OFFLINE_FALLBACK=true đã sẵn sàng cho chế độ dự phòng."
            )
        else:
            status = "FAIL"
            note = f"Không kết nối được Gemini ({error_msg}) và Offline Fallback đang tắt."

        return {
            "check_id": "P1-02",
            "name": "Kết nối AI (Google Gemini API)",
            "status": status,
            "details": {
                "provider": provider,
                "gemini_configured": key_configured,
                "configured_model": settings.gemini_model,
                "fallback_model": settings.gemini_fallback_model,
                "service_online": service_online,
                "offline_fallback_enabled": settings.ai_offline_fallback,
                "note": note,
            },
        }

    ollama_bin = shutil.which("ollama")
    service_online = False
    models: list[str] = []
    error_msg = None

    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=2.0)
        if resp.status_code == 200:
            service_online = True
            payload = resp.json()
            models = [m.get("name", "") for m in payload.get("models", [])]
        else:
            error_msg = f"HTTP {resp.status_code}"
    except Exception as exc:
        error_msg = str(exc)

    if service_online:
        status = "PASS"
        note = f"Ollama đang hoạt động với {len(models)} model khả dụng."
    elif settings.ai_offline_fallback:
        status = "WARN"
        note = (
            f"Ollama chưa bật trên máy hiện tại ({error_msg}); "
            "AI_OFFLINE_FALLBACK=true đã sẵn sàng cho chế độ dự phòng ở Giai đoạn 4."
        )
    else:
        status = "FAIL"
        note = f"Ollama không kết nối được ({error_msg}) và Offline Fallback đang tắt."

    return {
        "check_id": "P1-02",
        "name": "Kết nối AI nội bộ (Ollama)",
        "status": status,
        "details": {
            "provider": settings.ai_provider,
            "ollama_binary": ollama_bin or "chưa cài trên VM",
            "base_url": settings.ollama_base_url,
            "configured_model": settings.ollama_model,
            "service_online": service_online,
            "available_models": models,
            "offline_fallback_enabled": settings.ai_offline_fallback,
            "note": note,
        },
    }


def check_database_schema() -> dict:
    init_db(engine)
    inspector = inspect(engine)
    actual_tables = sorted(inspector.get_table_names())
    missing = sorted(EXPECTED_TABLES - set(actual_tables))
    return {
        "check_id": "P1-03",
        "name": "Khởi tạo CSDL 9 bảng chuẩn hóa",
        "status": "PASS" if not missing else "FAIL",
        "details": {
            "database_url": settings.database_url,
            "dialect": engine.dialect.name,
            "expected_tables": len(EXPECTED_TABLES),
            "actual_tables": actual_tables,
            "missing_tables": missing,
        },
    }


def check_seed_and_idempotency() -> dict:
    with SessionLocal() as db:
        counts_run1 = seed_database(db, reset=True)
    with SessionLocal() as db:
        counts_run2 = seed_database(db, reset=False)

    idempotent = counts_run1 == counts_run2
    enough_data = (
        counts_run1["projects"] >= 2
        and counts_run1["work_items"] >= 8
        and counts_run1["tasks"] >= 32
        and counts_run1["progress_logs"] >= 35
    )
    status = "PASS" if (idempotent and enough_data) else "FAIL"
    return {
        "check_id": "P1-04",
        "name": "Nạp dữ liệu mẫu xây dựng & Idempotency",
        "status": status,
        "details": {
            "default_as_of_date": DEFAULT_AS_OF_DATE.isoformat(),
            "counts_run1": counts_run1,
            "counts_run2": counts_run2,
            "idempotent": idempotent,
        },
    }


def check_foreign_keys() -> dict:
    violations: list = []
    fk_enabled = None
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar()
            violations = [list(r) for r in conn.execute(text("PRAGMA foreign_key_check")).fetchall()]
    status = "PASS" if (not violations and (engine.dialect.name != "sqlite" or fk_enabled == 1)) else "FAIL"
    return {
        "check_id": "P1-05",
        "name": "Kiểm tra toàn vẹn khóa ngoại (PRAGMA foreign_key_check)",
        "status": status,
        "details": {
            "sqlite_version": sqlite3.sqlite_version if engine.dialect.name == "sqlite" else None,
            "foreign_keys_pragma": fk_enabled,
            "violations": violations,
        },
    }


def check_wbs_weights_and_dag() -> dict:
    weight_issues: list[dict] = []
    cycles: list[list[str]] = []

    with SessionLocal() as db:
        projects = db.query(Project).all()
        for p in projects:
            wis = db.query(WorkItem).filter(WorkItem.project_id == p.id).all()
            total_wi_weight = round(sum(wi.weight_pct for wi in wis), 4)
            if abs(total_wi_weight - 100.0) > 0.01:
                weight_issues.append(
                    {"scope": f"Project {p.code}", "sum_weight_pct": total_wi_weight}
                )
            for wi in wis:
                tasks = db.query(Task).filter(Task.work_item_id == wi.id).all()
                total_t_weight = round(sum(t.weight_pct for t in tasks), 4)
                if abs(total_t_weight - 100.0) > 0.01:
                    weight_issues.append(
                        {"scope": f"WorkItem {p.code}/{wi.code}", "sum_weight_pct": total_t_weight}
                    )

        # Kiểm tra đồ thị tiền nhiệm (DAG) bằng DFS 3 màu
        all_tasks = db.query(Task).all()
        id_to_code = {t.id: t.code for t in all_tasks}
        graph: dict[int, list[int]] = defaultdict(list)
        for t in all_tasks:
            if t.predecessor_task_id is not None:
                graph[t.predecessor_task_id].append(t.id)

        state: dict[int, int] = {}  # 0=unvisited, 1=visiting, 2=done

        def dfs(node: int, path: list[int]) -> None:
            state[node] = 1
            for nxt in graph.get(node, []):
                if state.get(nxt, 0) == 1:
                    idx = path.index(nxt) if nxt in path else 0
                    cycles.append([id_to_code[i] for i in path[idx:] + [nxt]])
                elif state.get(nxt, 0) == 0:
                    dfs(nxt, path + [nxt])
            state[node] = 2

        for t in all_tasks:
            if state.get(t.id, 0) == 0:
                dfs(t.id, [t.id])

    status = "PASS" if (not weight_issues and not cycles) else "FAIL"
    return {
        "check_id": "P1-06",
        "name": "Toàn vẹn trọng số WBS (=100%) & Đồ thị phụ thuộc (DAG)",
        "status": status,
        "details": {
            "weight_issues": weight_issues,
            "acyclic": len(cycles) == 0,
            "cycles": cycles,
        },
    }


def check_phase1_api() -> dict:
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        r_users = client.get("/api/users")
        r_projects = client.get("/api/projects")
        project_list = r_projects.json() if r_projects.status_code == 200 else []
        first_id = project_list[0]["id"] if project_list else 1
        r_detail = client.get(f"/api/projects/{first_id}")

    all_ok = (
        r_health.status_code == 200
        and r_users.status_code == 200
        and r_projects.status_code == 200
        and r_detail.status_code == 200
        and r_health.json().get("database_ready") is True
        and len(project_list) >= 2
    )
    return {
        "check_id": "P1-07",
        "name": "Kiểm tra API nền tảng FastAPI (/api/health, /api/users, /api/projects)",
        "status": "PASS" if all_ok else "FAIL",
        "details": {
            "health_status_code": r_health.status_code,
            "users_count": len(r_users.json()) if r_users.status_code == 200 else 0,
            "projects_count": len(project_list),
            "first_project_work_items": (
                len(r_detail.json().get("work_items", [])) if r_detail.status_code == 200 else 0
            ),
        },
    }


def main() -> int:
    checks = [
        check_structure_and_docs(),
        check_ai_provider_connection(),
        check_database_schema(),
        check_seed_and_idempotency(),
        check_foreign_keys(),
        check_wbs_weights_and_dag(),
        check_phase1_api(),
    ]

    summary = {
        "pass": sum(1 for c in checks if c["status"] == "PASS"),
        "warn": sum(1 for c in checks if c["status"] == "WARN"),
        "fail": sum(1 for c in checks if c["status"] == "FAIL"),
    }
    if summary["fail"] > 0:
        overall = "FAIL"
    elif summary["warn"] > 0:
        overall = "PASS_WITH_WARNINGS"
    else:
        overall = "PASS"

    report = {
        "phase": "Giai đoạn 1 — Khởi tạo, CSDL 9 bảng, Dữ liệu mẫu, API nền tảng & Tài liệu Mốc 1",
        "overall_status": overall,
        "summary": summary,
        "checks": checks,
    }

    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    out_path = settings.exports_dir / "diagnostic_phase1_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 76)
    print(f"CHẨN ĐOÁN GIAI ĐOẠN 1 — TRẠNG THÁI CHUNG: {overall}")
    print("=" * 76)
    for c in checks:
        print(f"[{c['status']:4s}] {c['check_id']} | {c['name']}")
    print("-" * 76)
    print(f"Tổng hợp: PASS={summary['pass']} | WARN={summary['warn']} | FAIL={summary['fail']}")
    print(f"Báo cáo chi tiết đã lưu tại: {out_path}")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
