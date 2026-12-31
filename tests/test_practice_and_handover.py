"""Kiểm thử các hạng mục nâng cấp theo Tài liệu Hướng dẫn Thực hành Đề tài 07."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine, init_db
from app.main import app
from app.models import Project
from app.services.ai_service import DISCLAIMER_MD
from app.services.excel_service import parse_progress_excel
from app.services.data_quality import validate_import_rows
from app.services.report_exporter import export_project_docx
from data.seed_data import DEFAULT_AS_OF_DATE, seed_database

ROOT_DIR = Path(__file__).resolve().parent.parent


def _reset_and_get_project_ids() -> dict[str, int]:
    init_db(engine)
    with SessionLocal() as db:
        seed_database(db, reset=True)
        return {p.code: p.id for p in db.query(Project).all()}


def test_dashboard_returns_task_breakdown_and_upcoming_milestones() -> None:
    pids = _reset_and_get_project_ids()
    with TestClient(app) as client:
        r1 = client.get(
            f"/api/dashboard/projects/{pids['DA-GT-2026-01']}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        )
        r2 = client.get(
            f"/api/dashboard/projects/{pids['DA-XD-2026-02']}?as_of_date={DEFAULT_AS_OF_DATE.isoformat()}"
        )

    assert r1.status_code == 200
    assert r2.status_code == 200

    b1 = r1.json()
    bd1 = b1["task_status_breakdown"]
    assert bd1["total_tasks"] == 22
    assert bd1["total_tasks"] == bd1["on_track_count"] + bd1["delayed_count"]
    assert bd1["stale_unupdated_count"] >= 1
    assert bd1["delayed_count"] >= 1
    assert bd1["upcoming_milestones_count"] == len(b1["upcoming_milestones"])
    for ms in b1["upcoming_milestones"]:
        assert 0 <= ms["days_remaining"] <= 14
        assert ms["actual_pct"] < 100.0

    b2 = r2.json()
    bd2 = b2["task_status_breakdown"]
    assert bd2["total_tasks"] == 10
    assert bd2["delayed_count"] == 0
    assert bd2["on_track_count"] == 10


def test_section7_safety_disclaimer_present_in_ai_and_exports() -> None:
    expected = "không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu"
    assert expected in DISCLAIMER_MD

    pids = _reset_and_get_project_ids()
    with SessionLocal() as db:
        docx_bytes = export_project_docx(
            db, pids["DA-GT-2026-01"], as_of_date=DEFAULT_AS_OF_DATE
        )
    import io

    doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert expected in full_text


def test_practice_15_task_excel_valid_and_exact_count() -> None:
    xlsx_path = ROOT_DIR / "data" / "samples" / "BaiTap_ThucHanh_15_CongViec.xlsx"
    assert xlsx_path.is_file(), "Thiếu file BaiTap_ThucHanh_15_CongViec.xlsx"

    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, data_only=False)
    assert "TienDo_CongTrinh" in wb.sheetnames
    assert "ThongKe_15_CongViec" in wb.sheetnames

    raw = xlsx_path.read_bytes()
    rows, _meta = parse_progress_excel(raw)
    assert len(rows) == 15

    dq = validate_import_rows(rows)
    assert dq.passed_gate is True
    assert dq.score == 100.0


def test_handover_bundle_has_all_6_required_folders() -> None:
    bundle = ROOT_DIR / "HoSo_BanGiao_DeTai07"
    assert bundle.is_dir(), "Thiếu thư mục HoSo_BanGiao_DeTai07/"

    expected_folders = [
        "01_Khao_sat",
        "02_Thiet_ke",
        "03_Source",
        "04_Test",
        "05_User_Guide",
        "06_Report",
    ]
    for name in expected_folders:
        assert (bundle / name).is_dir(), f"Thiếu thư mục bàn giao {name}"

    assert (bundle / "01_Khao_sat" / "BienBan_KhaoSat_NghiepVu.docx").is_file()
    assert (bundle / "04_Test" / "BaiTap_ThucHanh_15_CongViec.xlsx").is_file()
    assert (bundle / "04_Test" / "07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md").is_file()
    assert (bundle / "06_Report" / "06_BaoCao_TongKet_DeTai07.docx").is_file()
    assert (bundle / "06_Report" / "NhatKy_HuongDan_Va_BienBan_BanGiao.docx").is_file()

    # Đảm bảo tuyệt đối không có file bí mật .env trong gói bàn giao
    env_matches = list(bundle.rglob(".env"))
    assert env_matches == []
