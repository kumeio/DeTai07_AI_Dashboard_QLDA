"""Kiểm thử tự động Tầng 2: Động cơ Chẩn đoán Xác định (R01–R10, EVM/SPI, Health Score & API)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog, ProgressLog, Project, Task, WorkItem
from app.services.rule_engine import (
    compute_health_score,
    compute_sv_and_spi,
    compute_task_planned_pct,
    evaluate_project_diagnostics,
    load_project_for_diagnostics,
    run_and_persist_diagnostics,
)
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


@pytest.fixture(autouse=True)
def _reset_seed_db() -> None:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)


def test_evm_and_health_score_formulas() -> None:
    # Trước ngày bắt đầu -> 0%, sau/tại ngày kết thúc -> 100%, giữa kỳ -> tuyến tính
    assert compute_task_planned_pct(date(2026, 4, 10), date(2026, 4, 20), date(2026, 4, 5)) == 0.0
    assert compute_task_planned_pct(date(2026, 4, 10), date(2026, 4, 20), date(2026, 4, 15)) == 50.0
    assert compute_task_planned_pct(date(2026, 4, 10), date(2026, 4, 20), date(2026, 4, 20)) == 100.0
    # Milestone cùng ngày (planned_start == planned_end)
    assert compute_task_planned_pct(date(2026, 4, 10), date(2026, 4, 10), date(2026, 4, 10)) == 100.0

    # SV% & SPI biên 0%
    assert compute_sv_and_spi(0.0, 0.0) == (0.0, 1.0)
    assert compute_sv_and_spi(50.0, 25.0) == (-25.0, 0.5)
    assert compute_sv_and_spi(40.0, 44.0) == (4.0, 1.1)

    # Phân hạng Health Score
    score_good, band_good = compute_health_score(2.0, 0, 0, 100.0)
    assert score_good == 100.0 and band_good == "GOOD"

    score_warn, band_warn = compute_health_score(-6.0, 1, 2, 100.0)
    assert 60.0 <= score_warn < 80.0 and band_warn == "WARNING"

    score_crit, band_crit = compute_health_score(-15.0, 4, 5, 90.0)
    assert score_crit < 60.0 and band_crit == "CRITICAL"


def test_project1_triggers_all_10_deterministic_rules() -> None:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        loaded = load_project_for_diagnostics(db, p1.id)
        assert loaded is not None
        ev = evaluate_project_diagnostics(loaded, as_of_date=DEFAULT_AS_OF_DATE)

    expected_rules = {f"R{i:02d}" for i in range(1, 11)}
    assert expected_rules == set(ev.rule_counts.keys()), (
        f"Thiếu hoặc thừa quy tắc: {set(ev.rule_counts.keys()) ^ expected_rules}"
    )
    assert ev.data_quality_score == 100.0
    assert ev.schedule_variance_pct < -5.0
    assert ev.spi < 0.85
    assert ev.health_status == "CRITICAL"

    # Kiểm chứng đích danh từng công việc / hạng mục theo thiết kế kịch bản mẫu
    by_rule_entities: dict[str, set[str]] = {}
    for a in ev.alerts:
        by_rule_entities.setdefault(a.rule_code, set()).add(a.entity_code)
        assert a.evidence, f"Cảnh báo {a.rule_code} thiếu bằng chứng nguồn"

    assert "T-06" in by_rule_entities["R01"]
    assert {"T-06", "T-07", "T-11"}.issubset(by_rule_entities["R02"])
    assert {"T-12", "T-16"}.issubset(by_rule_entities["R03"])
    assert "T-10" in by_rule_entities["R04"]
    assert "T-12" in by_rule_entities["R05"]
    assert "T-09" in by_rule_entities["R06"]
    assert {"HM-02", "HM-03"}.issubset(by_rule_entities["R07"])
    assert "DA-GT-2026-01" in by_rule_entities["R08"]
    assert "T-08" in by_rule_entities["R09"]
    assert "T-13" in by_rule_entities["R10"]


def test_project2_is_healthy_with_zero_alerts() -> None:
    with SessionLocal() as db:
        p2 = db.query(Project).filter(Project.code == "DA-XD-2026-02").one()
        loaded = load_project_for_diagnostics(db, p2.id)
        assert loaded is not None
        ev = evaluate_project_diagnostics(loaded, as_of_date=DEFAULT_AS_OF_DATE)

    assert ev.alerts == []
    assert ev.schedule_variance_pct > 0.0
    assert ev.spi > 1.0
    assert ev.health_score == 100.0
    assert ev.health_status == "GOOD"


def test_r09_unexplained_spike_detection() -> None:
    project = Project(
        id=99,
        code="DA-SPIKE",
        name="Dự án kiểm thử tăng đột biến",
        location="TP.HCM",
        client_code="CDT-99",
        planned_start=date(2026, 4, 1),
        planned_end=date(2026, 4, 30),
        budget_vnd=1_000_000_000.0,
        status="ACTIVE",
    )
    wi = WorkItem(id=99, project_id=99, code="HM-S1", name="Hạng mục 1", weight_pct=100.0, sort_order=1)
    task = Task(
        id=99,
        work_item_id=99,
        code="TS-01",
        name="Đổ bê tông sàn",
        assignee_name="KS. Test",
        planned_start=date(2026, 4, 1),
        planned_end=date(2026, 4, 30),
        weight_pct=100.0,
        actual_progress_pct=70.0,
        status="IN_PROGRESS",
    )
    task.progress_logs = [
        ProgressLog(id=1, task_id=99, report_date=date(2026, 4, 18), reported_pct=15.0, issue_note="Đợt 1"),
        ProgressLog(id=2, task_id=99, report_date=date(2026, 4, 19), reported_pct=70.0, issue_note=""),
    ]
    wi.tasks = [task]
    project.work_items = [wi]

    ev = evaluate_project_diagnostics(project, as_of_date=date(2026, 4, 20))
    r09 = [a for a in ev.alerts if a.rule_code == "R09"]
    assert len(r09) == 1
    assert r09[0].evidence["anomaly_type"] == "UNEXPLAINED_SPIKE"


def test_deterministic_snapshot_hash_and_diagnostics_api() -> None:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        p1_id = p1.id
        run_a = run_and_persist_diagnostics(db, p1_id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_b = run_and_persist_diagnostics(db, p1_id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        assert run_a.snapshot_hash == run_b.snapshot_hash
        assert len(run_a.alerts) == len(run_b.alerts)

    with TestClient(app) as client:
        # Chạy chẩn đoán qua REST API
        r_run = client.post(
            f"/api/projects/{p1_id}/diagnostics/run",
            json={"as_of_date": "2026-04-20", "user_id": 2},
        )
        assert r_run.status_code == 200
        body = r_run.json()
        assert body["snapshot_hash"] == run_a.snapshot_hash
        assert len(body["rule_counts"]) == 10
        run_id = body["id"]
        first_alert_id = body["alerts"][0]["id"]

        # Lấy bản mới nhất & lọc theo rule_code
        r_latest = client.get(f"/api/projects/{p1_id}/diagnostics/latest")
        assert r_latest.status_code == 200
        assert r_latest.json()["id"] == run_id

        r_filtered = client.get(f"/api/diagnostics/runs/{run_id}?rule_code=R01")
        assert r_filtered.status_code == 200
        assert all(a["rule_code"] == "R01" for a in r_filtered.json()["alerts"])

        # Xác nhận xử lý cảnh báo (OPEN -> ACKNOWLEDGED)
        r_ack = client.patch(
            f"/api/diagnostics/alerts/{first_alert_id}/ack",
            json={
                "ack_status": "ACKNOWLEDGED",
                "ack_note": "Đã yêu cầu nhà cung cấp giao bù đốt cống D1200 vào sáng 21/04.",
                "user_id": 2,
            },
        )
        assert r_ack.status_code == 200
        assert r_ack.json()["ack_status"] == "ACKNOWLEDGED"

        # Kiểm tra API ẩn danh PII và kiểm định lô dữ liệu
        r_redact = client.post(
            "/api/diagnostics/redact-preview",
            json={"text": "Gọi 0909123456 hoặc gửi mail a@b.vn"},
        )
        assert r_redact.status_code == 200
        assert r_redact.json()["total_redactions"] == 2

        r_val = client.post(
            "/api/diagnostics/validate-rows",
            json={"project_code": "TEST", "rows": [{"code": "", "name": ""}]},
        )
        assert r_val.status_code == 200
        assert r_val.json()["passed_gate"] is False

    with SessionLocal() as db:
        ack_logs = db.query(AuditLog).filter(AuditLog.action == "UPDATE_ALERT_ACK").count()
        assert ack_logs == 1
