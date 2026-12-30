"""Kiểm thử tự động Tầng 1: Chất lượng dữ liệu (DQ01–DQ08) & Bộ ẩn danh PII."""

from __future__ import annotations

from app.services.data_quality import (
    detect_dependency_cycles,
    redact_payload,
    redact_pii_text,
    validate_import_rows,
)


def _valid_base_rows() -> list[dict]:
    return [
        {
            "work_item_code": "HM-01",
            "work_item_weight_pct": 100.0,
            "code": "T-01",
            "name": "Khảo sát hiện trạng",
            "assignee_name": "KS. Nguyễn Minh An",
            "planned_start": "2026-03-01",
            "planned_end": "2026-03-10",
            "weight_pct": 50.0,
            "actual_progress_pct": 100.0,
            "status": "COMPLETED",
            "predecessor_code": None,
            "issue_note": "Đạt yêu cầu kỹ thuật.",
        },
        {
            "work_item_code": "HM-01",
            "work_item_weight_pct": 100.0,
            "code": "T-02",
            "name": "San lấp mặt bằng",
            "assignee_name": "Đội Thi công số 1",
            "planned_start": "2026-03-11",
            "planned_end": "2026-03-25",
            "weight_pct": 50.0,
            "actual_progress_pct": 45.0,
            "status": "IN_PROGRESS",
            "predecessor_code": "T-01",
            "issue_note": "Thời tiết thuận lợi.",
        },
    ]


def test_clean_rows_pass_with_perfect_score() -> None:
    report = validate_import_rows(_valid_base_rows(), project_code="DA-TEST")
    assert report.passed_gate is True
    assert report.score == 100.0
    assert report.blocking_count == 0
    assert report.issues == []


def test_dq01_to_dq04_blocking_errors() -> None:
    rows = _valid_base_rows()
    # DQ01: thiếu assignee_name
    rows[0]["assignee_name"] = "   "
    # DQ02: planned_end < planned_start
    rows[0]["planned_start"] = "2026-03-20"
    rows[0]["planned_end"] = "2026-03-10"
    # DQ03: tiến độ > 100%
    rows[1]["actual_progress_pct"] = 135.0
    # DQ04: trùng mã công việc
    rows[1]["code"] = "T-01"

    report = validate_import_rows(rows)
    codes = {i.rule_code for i in report.issues}
    assert report.passed_gate is False
    assert {"DQ01", "DQ02", "DQ03", "DQ04"}.issubset(codes)
    assert report.blocking_count >= 4


def test_dq05_weight_sum_warning_non_blocking() -> None:
    rows = _valid_base_rows()
    rows[1]["weight_pct"] = 30.0  # Tổng = 80% != 100%
    report = validate_import_rows(rows)
    assert report.passed_gate is True
    assert any(i.rule_code == "DQ05" and not i.blocking for i in report.issues)
    assert report.score < 100.0


def test_dq06_dependency_cycle_and_missing_predecessor() -> None:
    cycles = detect_dependency_cycles({"A": "C", "B": "A", "C": "B"})
    assert len(cycles) >= 1

    rows = _valid_base_rows()
    rows[0]["predecessor_code"] = "T-02"
    rows[1]["predecessor_code"] = "T-01"
    report = validate_import_rows(rows)
    assert report.passed_gate is False
    assert any(i.rule_code == "DQ06" for i in report.issues)

    rows2 = _valid_base_rows()
    rows2[1]["predecessor_code"] = "T-KHONG-TON-TAI"
    report2 = validate_import_rows(rows2)
    assert report2.passed_gate is False
    assert any(i.rule_code == "DQ06" for i in report2.issues)


def test_dq07_status_and_progress_contradictions() -> None:
    rows = _valid_base_rows()
    rows[0]["status"] = "COMPLETED"
    rows[0]["actual_progress_pct"] = 80.0
    rows[1]["status"] = "NOT_STARTED"
    rows[1]["actual_progress_pct"] = 25.0

    report = validate_import_rows(rows)
    assert report.passed_gate is True
    dq07_issues = [i for i in report.issues if i.rule_code == "DQ07"]
    assert len(dq07_issues) == 2


def test_dq08_pii_detection_and_nested_redaction() -> None:
    raw_note = (
        "Liên hệ kỹ sư phụ trách SĐT 0909.123.456 hoặc +84 912 345 678, "
        "email ks.an@miennam-corp.vn, CCCD: 079099123456, Hợp đồng số: HD-2026/07-MN."
    )
    red = redact_pii_text(raw_note)
    assert red.total_redactions >= 5
    assert "0909.123.456" not in red.redacted_text
    assert "912 345 678" not in red.redacted_text
    assert "ks.an@miennam-corp.vn" not in red.redacted_text
    assert "079099123456" not in red.redacted_text
    assert "HD-2026/07-MN" not in red.redacted_text
    assert "[REDACTED_PHONE]" in red.redacted_text
    assert "[REDACTED_EMAIL]" in red.redacted_text
    assert "[REDACTED_ID]" in red.redacted_text
    assert "[REDACTED_CONTRACT]" in red.redacted_text

    # Kiểm tra đệ quy trên payload gửi AI
    payload = {"tasks": [{"code": "T-01", "note": raw_note}], "meta": {"clean": 123}}
    clean_payload, count = redact_payload(payload)
    assert count == red.total_redactions
    assert "0909.123.456" not in clean_payload["tasks"][0]["note"]

    # Kiểm tra DQ08 sinh cảnh báo khi validate rows
    rows = _valid_base_rows()
    rows[1]["issue_note"] = raw_note
    report = validate_import_rows(rows)
    assert any(i.rule_code == "DQ08" for i in report.issues)
