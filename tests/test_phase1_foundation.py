"""Bộ kiểm thử tự động (pytest) cho Giai đoạn 1 — Nền tảng CSDL, Seed & API."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import ProgressLog, Project, Task, User, WorkItem
from data.seed_data import seed_database


def test_database_has_all_9_tables() -> None:
    init_db(engine)
    tables = set(inspect(engine).get_table_names())
    expected = {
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
    assert expected.issubset(tables)


def test_seed_is_idempotent_and_valid() -> None:
    with SessionLocal() as db:
        first = seed_database(db, reset=True)
    with SessionLocal() as db:
        second = seed_database(db, reset=False)

    assert first == second
    assert first["users"] == 5
    assert first["projects"] == 2
    assert first["work_items"] == 8
    assert first["tasks"] == 32
    assert first["progress_logs"] >= 40


def test_sqlite_foreign_keys_and_wbs_weights() -> None:
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert conn.execute(text("PRAGMA foreign_key_check")).fetchall() == []

    with SessionLocal() as db:
        projects = db.query(Project).all()
        assert len(projects) == 2
        for p in projects:
            wis = db.query(WorkItem).filter(WorkItem.project_id == p.id).all()
            assert abs(sum(w.weight_pct for w in wis) - 100.0) < 0.01
            for wi in wis:
                tasks = db.query(Task).filter(Task.work_item_id == wi.id).all()
                assert abs(sum(t.weight_pct for t in tasks) - 100.0) < 0.01


def test_phase1_seed_contains_expected_scenarios() -> None:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").first()
        assert p1 is not None
        t06 = db.query(Task).filter(Task.code == "T-06").first()
        t08 = db.query(Task).filter(Task.code == "T-08").first()
        t09 = db.query(Task).filter(Task.code == "T-09").first()
        t13 = db.query(Task).filter(Task.code == "T-13").first()

        assert t06 is not None and t06.actual_progress_pct < 100.0
        assert t09 is not None and t09.predecessor_task_id == t06.id
        assert t13 is not None and t13.status == "BLOCKED" and t13.blocked_since is not None
        assert t08 is not None
        t08_logs = (
            db.query(ProgressLog)
            .filter(ProgressLog.task_id == t08.id)
            .order_by(ProgressLog.report_date)
            .all()
        )
        assert len(t08_logs) >= 2
        assert t08_logs[-1].reported_pct < t08_logs[-2].reported_pct


def test_phase1_api_endpoints() -> None:
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        body = r_health.json()
        assert body["database_ready"] is True
        assert body["ai_provider"] in {"gemini", "ollama"}
        assert body["offline_fallback_enabled"] is True

        r_users = client.get("/api/users")
        assert r_users.status_code == 200
        assert len(r_users.json()) == 5

        r_projects = client.get("/api/projects")
        assert r_projects.status_code == 200
        projects = r_projects.json()
        assert len(projects) == 2
        assert projects[0]["code"] == "DA-GT-2026-01"
        assert projects[0]["work_item_count"] == 5
        assert projects[0]["task_count"] == 22

        r_detail = client.get(f"/api/projects/{projects[0]['id']}")
        assert r_detail.status_code == 200
        assert len(r_detail.json()["work_items"]) == 5

        r_404 = client.get("/api/projects/99999")
        assert r_404.status_code == 404
