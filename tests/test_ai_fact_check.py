"""Kiểm thử tự động Giai đoạn 4: Ollama Gateway, Ẩn danh PII, Hậu kiểm Chống Ảo giác & Phê duyệt Quản lý."""

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import AuditLog, Project, Task
from app.services import ai_service
from app.services.rule_engine import run_and_persist_diagnostics
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database


@pytest.fixture(autouse=True)
def _reset_db() -> None:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)


def test_offline_generation_verified_for_both_projects() -> None:
    with TestClient(app) as client:
        r_status = client.get("/api/ai/status")
        assert r_status.status_code == 200
        assert r_status.json()["provider"] in {"gemini", "ollama", "offline"}
        assert r_status.json()["offline_fallback_enabled"] is True

        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        p2_id = next(p["id"] for p in projects if p["code"] == "DA-XD-2026-02")

        # Dự án 1 (có 20 cảnh báo R01-R10)
        r_p1 = client.post(
            f"/api/projects/{p1_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        assert r_p1.status_code == 200
        b1 = r_p1.json()
        assert b1["provider"] == "OFFLINE_RULE"
        assert b1["fact_check_status"] == "VERIFIED", b1["fact_check_details"]
        assert b1["approval_status"] == "DRAFT"
        assert len(b1["attention_points"]) >= 4
        assert len(b1["citations"]) >= 6

        # Dự án 2 (khỏe mạnh, 0 cảnh báo)
        r_p2 = client.post(
            f"/api/projects/{p2_id}/ai-summary",
            json={"mode": "offline", "as_of_date": DEFAULT_AS_OF_DATE.isoformat(), "user_id": 2},
        )
        assert r_p2.status_code == 200
        b2 = r_p2.json()
        assert b2["provider"] == "OFFLINE_RULE"
        assert b2["fact_check_status"] == "VERIFIED", b2["fact_check_details"]
        assert b2["approval_status"] == "DRAFT"
        assert len(b2["attention_points"]) >= 1
        assert len(b2["citations"]) >= 1


def test_auto_mode_falls_back_when_ollama_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(_snapshot, _model_name):
        raise ConnectionError("AI provider unreachable")

    monkeypatch.setattr(ai_service, "_call_gemini_chat", _boom)
    monkeypatch.setattr(ai_service, "_call_ollama_chat", _boom)

    with TestClient(app) as client:
        projects = client.get("/api/projects").json()
        p1_id = next(p["id"] for p in projects if p["code"] == "DA-GT-2026-01")
        r = client.post(f"/api/projects/{p1_id}/ai-summary", json={"mode": "auto", "user_id": 2})
        assert r.status_code == 200
        body = r.json()
        assert body["provider"] == "OFFLINE_RULE"
        assert body["fact_check_details"]["fallback_used"] is True
        assert body["fact_check_status"] == "VERIFIED"

        # Chế độ strict mode="gemini" và mode="ollama" phải trả 503 khi provider lỗi
        r_strict_gem = client.post(
            f"/api/projects/{p1_id}/ai-summary", json={"mode": "gemini", "user_id": 2}
        )
        assert r_strict_gem.status_code == 503

        r_strict_oll = client.post(
            f"/api/projects/{p1_id}/ai-summary", json={"mode": "ollama", "user_id": 2}
        )
        assert r_strict_oll.status_code == 503


def test_pii_zero_leakage_into_ollama_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_phone = "0909.555.666"
    raw_email = "secret@miennam.vn"
    raw_cccd = "079099123456"
    raw_contract = "HD-MAT-09"

    with SessionLocal() as db:
        t06 = db.query(Task).filter(Task.code == "T-06").one()
        t06.issue_note = (
            f"Liên hệ KS phụ trách SĐT {raw_phone}, email {raw_email}, "
            f"CCCD: {raw_cccd}, Hợp đồng số: {raw_contract}."
        )
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        db.commit()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_id = run.id
        planned = run.planned_pct
        actual = run.actual_pct
        spi = run.spi
        health = run.health_score
        total_alerts = len(run.alerts)

    captured: dict = {}

    def _spy_ollama(snapshot: dict, model_name: str) -> dict:
        captured["snapshot"] = snapshot
        captured["model_name"] = model_name
        return {
            "summary_md": (
                f"Tiến độ kế hoạch dự án: **{planned:.2f}%** | Tiến độ thực tế dự án: **{actual:.2f}%** | "
                f"SPI dự án: **{spi:.2f}** | Điểm sức khỏe: **{health:.2f}/100** | "
                f"Tổng số cảnh báo: **{total_alerts}**.\n"
                "- **[T-06 | R01]** quá hạn cần ưu tiên xử lý."
            ),
            "attention_points": [
                {
                    "priority": "CRITICAL",
                    "title": "[T-06 | R01] Xử lý quá hạn",
                    "detail": "Công việc [T-06 | R01] đang quá hạn 9 ngày.",
                    "action": "Bổ sung tổ đội cẩu lắp.",
                    "entity_code": "T-06",
                    "rule_code": "R01",
                }
            ],
            "citations": [
                {
                    "entity_type": "TASK",
                    "entity_code": "T-06",
                    "rule_code": "R01",
                    "metric_evidence": "overdue_days=9",
                }
            ],
        }

    monkeypatch.setattr(ai_service, "_call_ollama_chat", _spy_ollama)

    with TestClient(app) as client:
        r = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "ollama", "model_name": "qwen2.5:7b", "user_id": 2},
        )
        assert r.status_code == 200
        body = r.json()

    assert body["provider"] == "OLLAMA"
    assert body["model_name"] == "qwen2.5:7b"
    assert body["fact_check_status"] == "VERIFIED", body["fact_check_details"]
    assert body["redaction_count"] >= 4

    serialized_sent = json.dumps(captured["snapshot"], ensure_ascii=False)
    serialized_saved = json.dumps(body["input_snapshot"], ensure_ascii=False)
    for secret in (raw_phone, raw_email, raw_cccd, raw_contract):
        assert secret not in serialized_sent, f"Lộ PII sang Ollama: {secret}"
        assert secret not in serialized_saved, f"Lộ PII trong input_snapshot: {secret}"


def test_fact_checker_catches_single_and_multiple_hallucinations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_id = run.id
        planned = run.planned_pct
        actual = run.actual_pct
        spi = run.spi
        health = run.health_score
        total_alerts = len(run.alerts)

    # Case 1: 1 lỗi ảo giác (mã T-99 không tồn tại) -> NEEDS_REVIEW
    def _single_hallucination(_snapshot, _model_name):
        return {
            "summary_md": (
                f"Tiến độ kế hoạch dự án: **{planned:.2f}%** | Tiến độ thực tế dự án: **{actual:.2f}%** | "
                f"SPI dự án: **{spi:.2f}** | Điểm sức khỏe: **{health:.2f}/100** | "
                f"Tổng số cảnh báo: **{total_alerts}**.\n"
                "- Lưu ý công việc [T-99] chưa hoàn tất."
            ),
            "attention_points": [],
            "citations": [
                {
                    "entity_type": "TASK",
                    "entity_code": "T-06",
                    "rule_code": "R01",
                    "metric_evidence": "overdue",
                }
            ],
        }

    monkeypatch.setattr(ai_service, "_call_ollama_chat", _single_hallucination)
    with TestClient(app) as client:
        r_single = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "ollama", "user_id": 2},
        )
        assert r_single.status_code == 200
        b_single = r_single.json()
        assert b_single["fact_check_status"] == "NEEDS_REVIEW"
        assert "T-99" in b_single["fact_check_details"]["unknown_entities"]

    # Case 2: nhiều lỗi ảo giác nghiêm trọng -> FAILED
    def _multi_hallucination(_snapshot, _model_name):
        return {
            "summary_md": (
                "Tiến độ thực tế dự án: **88.50%** | SPI dự án: **1.65** | Tổng số cảnh báo: **1**.\n"
                "- **[T-99 | R01]** bị trễ.\n"
                "- **[T-01 | R01]** cũng bị trễ."
            ),
            "attention_points": [
                {
                    "priority": "CRITICAL",
                    "title": "[T-99 | R01] Lỗi bịa",
                    "detail": "T-99 chậm",
                    "action": "Kiểm tra",
                    "entity_code": "T-99",
                    "rule_code": "R01",
                }
            ],
            "citations": [
                {
                    "entity_type": "TASK",
                    "entity_code": "T-01",
                    "rule_code": "R01",
                    "metric_evidence": "bịa đặt",
                }
            ],
        }

    monkeypatch.setattr(ai_service, "_call_ollama_chat", _multi_hallucination)
    with TestClient(app) as client:
        r_fail = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "ollama", "user_id": 2},
        )
        assert r_fail.status_code == 200
        b_fail = r_fail.json()
        assert b_fail["fact_check_status"] == "FAILED"
        fc = b_fail["fact_check_details"]
        assert "T-99" in fc["unknown_entities"]
        assert "T-01|R01" in fc["ungrounded_rule_pairs"]
        assert len(fc["numeric_mismatches"]) >= 2


def test_manager_review_rbac_and_failed_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    with SessionLocal() as db:
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_id = run.id

    with TestClient(app) as client:
        # Tạo báo cáo VERIFIED (offline)
        r_ok = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "offline", "user_id": 2},
        )
        verified_id = r_ok.json()["id"]

        # Tạo báo cáo FAILED (mock hallucination)
        def _bad(_snapshot, _model):
            return {
                "summary_md": "Tiến độ thực tế dự án: **95.0%** | SPI dự án: **1.90** | [T-99 | R01]",
                "attention_points": [],
                "citations": [],
            }

        monkeypatch.setattr(ai_service, "_call_ollama_chat", _bad)
        r_bad = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "ollama", "user_id": 2},
        )
        failed_id = r_bad.json()["id"]
        assert r_bad.json()["fact_check_status"] == "FAILED"

        # 1. ENGINEER (id=3) -> 403
        r_eng = client.post(
            f"/api/ai-reports/{verified_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 3},
        )
        assert r_eng.status_code == 403

        # 2. VIEWER (id=5) -> 403
        r_view = client.post(
            f"/api/ai-reports/{verified_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 5},
        )
        assert r_view.status_code == 403

        # 3. MANAGER (id=2) duyệt báo cáo FAILED mà không có override -> 400
        r_block = client.post(
            f"/api/ai-reports/{failed_id}/review",
            json={"approval_status": "APPROVED", "reviewer_user_id": 2},
        )
        assert r_block.status_code == 400

        # 4. MANAGER (id=2) duyệt báo cáo VERIFIED -> 200 APPROVED
        r_approve = client.post(
            f"/api/ai-reports/{verified_id}/review",
            json={
                "approval_status": "APPROVED",
                "reviewer_user_id": 2,
                "manager_comment": "Đã đối chiếu số liệu nguồn, thống nhất nội dung báo cáo tuần.",
            },
        )
        assert r_approve.status_code == 200
        ap = r_approve.json()
        assert ap["approval_status"] == "APPROVED"
        assert ap["approved_by"] == 2
        assert ap["approved_by_name"] == "Nguyễn Hoàng Nam"

        # 5. MANAGER (id=2) từ chối báo cáo FAILED -> 200 REJECTED
        r_reject = client.post(
            f"/api/ai-reports/{failed_id}/review",
            json={
                "approval_status": "REJECTED",
                "reviewer_user_id": 2,
                "manager_comment": "Số liệu sai lệch so với biên bản hiện trường.",
            },
        )
        assert r_reject.status_code == 200
        assert r_reject.json()["approval_status"] == "REJECTED"

        # Kiểm tra danh sách báo cáo & Audit Logs
        r_list = client.get(f"/api/diagnostics/runs/{run_id}/ai-reports")
        assert r_list.status_code == 200
        assert len(r_list.json()) == 2

    with SessionLocal() as db:
        reviews = db.query(AuditLog).filter(AuditLog.action == "REVIEW_AI_REPORT").count()
        assert reviews == 2


def test_gemini_mode_pii_zero_leakage_and_fact_check(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_phone = "0911.222.333"
    raw_email = "private@miennam.vn"
    raw_cccd = "079098111222"
    raw_contract = "HD-MAT-2026/12"

    with SessionLocal() as db:
        t06 = db.query(Task).filter(Task.code == "T-06").one()
        t06.issue_note = (
            f"SĐT {raw_phone}, email {raw_email}, CCCD: {raw_cccd}, Hợp đồng số: {raw_contract}."
        )
        p1 = db.query(Project).filter(Project.code == "DA-GT-2026-01").one()
        db.commit()
        run = run_and_persist_diagnostics(db, p1.id, as_of_date=DEFAULT_AS_OF_DATE, user_id=2)
        run_id = run.id
        planned, actual, spi, health, total_alerts = (
            run.planned_pct,
            run.actual_pct,
            run.spi,
            run.health_score,
            len(run.alerts),
        )

    captured: dict = {}

    def _spy_gemini(snapshot: dict, model_name: str) -> tuple[dict, str]:
        captured["snapshot"] = snapshot
        captured["model_name"] = model_name
        return (
            {
                "summary_md": (
                    f"Tiến độ kế hoạch dự án: **{planned:.2f}%** | Tiến độ thực tế dự án: **{actual:.2f}%** | "
                    f"SPI dự án: **{spi:.2f}** | Điểm sức khỏe: **{health:.2f}/100** | "
                    f"Tổng số cảnh báo: **{total_alerts}**.\n"
                    "- **[T-06 | R01]** đang quá hạn cần tăng cường nguồn lực."
                ),
                "attention_points": [
                    {
                        "priority": "CRITICAL",
                        "title": "[T-06 | R01] Xử lý quá hạn",
                        "detail": "Công việc [T-06 | R01] đang quá hạn.",
                        "action": "Bổ sung tổ đội cẩu lắp.",
                        "entity_code": "T-06",
                        "rule_code": "R01",
                    }
                ],
                "citations": [
                    {
                        "entity_type": "TASK",
                        "entity_code": "T-06",
                        "rule_code": "R01",
                        "metric_evidence": "overdue_days=9",
                    }
                ],
            },
            model_name,
        )

    monkeypatch.setattr(ai_service, "_call_gemini_chat", _spy_gemini)

    with TestClient(app) as client:
        r = client.post(
            f"/api/diagnostics/runs/{run_id}/ai-summary",
            json={"mode": "gemini", "model_name": "gemini-3.5-flash", "user_id": 2},
        )
        assert r.status_code == 200
        body = r.json()

    assert body["provider"] == "GEMINI"
    assert body["model_name"] == "gemini-3.5-flash"
    assert body["fact_check_status"] == "VERIFIED", body["fact_check_details"]
    assert body["redaction_count"] >= 4

    sent_dump = json.dumps(captured["snapshot"], ensure_ascii=False)
    for secret in (raw_phone, raw_email, raw_cccd, raw_contract):
        assert secret not in sent_dump, f"Lộ PII sang Gemini: {secret}"

