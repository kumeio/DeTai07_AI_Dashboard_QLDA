"""Đóng gói hồ sơ bàn giao chuẩn 6 thư mục (Mục 6 Hướng dẫn Thực hành Đề tài 07).

Cấu trúc đầu ra: HoSo_BanGiao_DeTai07/
- 01_Khao_sat/    : mô tả nghiệp vụ, yêu cầu, phạm vi & Biên bản khảo sát (.docx)
- 02_Thiet_ke/    : sơ đồ quy trình, giao diện, CSDL & giải pháp
- 03_Source/      : chỉ mục mã nguồn, liên kết GitHub & hướng dẫn cài đặt (KHÔNG sao chép .env/.venv)
- 04_Test/        : dữ liệu thử nghiệm (.xlsx), kịch bản UAT, bài tập 15 CV & kết quả chẩn đoán
- 05_User_Guide/  : hướng dẫn sử dụng chi tiết
- 06_Report/      : báo cáo tổng kết (.docx), nhật ký 12 tuần & biên bản bàn giao/xác nhận (.docx)

Chạy:
    .venv/bin/python scripts/package_handover_bundle.py
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Cm, Pt, RGBColor

BUNDLE_DIR = ROOT_DIR / "HoSo_BanGiao_DeTai07"


def _set_shading(cell, fill_hex: str) -> None:
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(headers):
        c = tbl.rows[0].cells[i]
        c.text = h
        _set_shading(c, "1E3A8A")
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].bold = True
        p.runs[0].font.size = Pt(9.2)
        p.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if widths:
            c.width = Cm(widths[i])
    for r_i, row in enumerate(rows, start=1):
        bg = "F8FAFC" if r_i % 2 == 0 else "FFFFFF"
        for c_i, val in enumerate(row):
            c = tbl.rows[r_i].cells[c_i]
            c.text = val
            _set_shading(c, bg)
            c.paragraphs[0].runs[0].font.size = Pt(8.8)
            if widths:
                c.width = Cm(widths[c_i])


def _new_doc() -> Document:
    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.0)
        sec.right_margin = Cm(2.0)
    doc.styles["Normal"].font.name = "DejaVu Sans"
    doc.styles["Normal"].font.size = Pt(10)
    return doc


def _write_survey_minute_docx(out_path: Path) -> None:
    doc = _new_doc()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("CÔNG TY CP XD-GT-DV-TM MIỀN NAM\nBIÊN BẢN KHẢO SÁT NGHIỆP VỤ & DANH MỤC DỮ LIỆU\n(Đề tài 07 — AI và Dashboard Quản lý Dự án Xây dựng)")
    r.bold = True
    r.font.size = Pt(12.5)
    r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    doc.add_paragraph(
        "Thời gian thực hiện: Tuần 1–2 (Mốc khảo sát nghiệp vụ). "
        "Mục đích: Xác định biểu mẫu tiến độ, cấu trúc phân cấp WBS (Dự án → Hạng mục → Công việc), "
        "quy tắc cảnh báo minh bạch và nguyên tắc bảo mật khi thử nghiệm AI tóm tắt báo cáo tuần."
    )

    doc.add_heading("1. Danh mục dữ liệu khảo sát & chuẩn hóa", level=2)
    _add_table(
        doc,
        ["Nhóm dữ liệu", "Các trường thông tin chính", "Nguồn cập nhật"],
        [
            ["Dự án", "Mã dự án, tên công trình, địa điểm, mã chủ đầu tư ẩn danh, ngày KH, ngân sách.", "Quản lý dự án (PM)"],
            ["Hạng mục (WBS 1)", "Mã HM, tên hạng mục, trọng số đóng góp dự án (%).", "Kế hoạch dự án"],
            ["Công việc (WBS 2)", "Mã CV, tên CV, người phụ trách, ngày KH/TT, % hoàn thành, khối lượng, tiền nhiệm, trạng thái, ghi chú.", "Kỹ sư hiện trường / Excel"],
            ["Nhật ký tiến độ", "Ngày báo cáo, % báo cáo, ghi chú thời tiết/vướng mắc, nguồn dữ liệu (WEB/EXCEL_IMPORT/SEED).", "Hệ thống Web / Import"],
            ["Cảnh báo & AI", "Mã quy tắc DQ01–DQ08/R01–R10, bằng chứng nguồn, tóm tắt AI, trạng thái hậu kiểm & phê duyệt.", "Rule Engine / Gemini / PM"],
        ],
        widths=[3.6, 9.4, 4.0],
    )

    doc.add_heading("2. Thống nhất phạm vi & yêu cầu an toàn (Mục 7)", level=2)
    doc.add_paragraph(
        "- Chỉ sử dụng dữ liệu giả lập/ẩn danh trong quá trình thực tập và kiểm thử.\n"
        "- Mọi thông tin PII (SĐT, Email, CCCD, số hợp đồng) được tự động ẩn danh trước khi gửi AI.\n"
        "- Không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu; tiến độ phải được người phụ trách xác nhận."
    )

    sig = doc.add_table(rows=1, cols=2)
    sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, label in enumerate(["SINH VIÊN THỰC HIỆN", "CÁN BỘ HƯỚNG DẪN / ĐƠN VỊ"]):
        sp = sig.rows[0].cells[idx].paragraphs[0]
        sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sp.add_run(f"{label}\n").bold = True
        sp.add_run("(Ký, ghi rõ họ tên)\n\n\n\n").font.size = Pt(9)

    doc.save(str(out_path))


def _write_guidance_and_handover_docx(out_path: Path) -> None:
    doc = _new_doc()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("CÔNG TY CP XD-GT-DV-TM MIỀN NAM\nNHẬT KÝ HƯỚNG DẪN & BIÊN BẢN BÀN GIAO SẢN PHẨM THỰC TẬP\nĐỀ TÀI 07: AI VÀ DASHBOARD QUẢN LÝ DỰ ÁN XÂY DỰNG")
    r.bold = True
    r.font.size = Pt(12.5)
    r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    doc.add_heading("1. Nhật ký hướng dẫn và xác nhận (Mẫu Mục 8)", level=2)
    _add_table(
        doc,
        ["Ngày/tuần", "Nội dung hướng dẫn", "Kết quả/việc tiếp theo", "Xác nhận"],
        [
            ["Tuần 1–2", "Khảo sát nghiệp vụ, thu thập yêu cầu, thống nhất dữ liệu mẫu.", "Biên bản khảo sát, danh mục dữ liệu & cấu trúc dự án.", ""],
            ["Tuần 3–4", "Phân tích, thiết kế CSDL 9 bảng, quy tắc cảnh báo & phạm vi.", "Tài liệu thiết kế, kiến trúc 4 tầng & nền tảng FastAPI.", ""],
            ["Tuần 5–8", "Xây dựng động cơ DQ01–DQ08/R01–R10, AI Gemini/Ollama & Dashboard.", "Web Dashboard SPA 5 tab, lọc dự án/thời gian, mốc sắp đến.", ""],
            ["Tuần 9–10", "Kiểm thử tích hợp, bài tập 15 CV, kiểm chứng 5 câu AI & sửa lỗi.", "43/43 pytest PASS, 6/6 tầng chẩn đoán PASS, bảng 5 câu AI.", ""],
            ["Tuần 11–12", "Hoàn thiện báo cáo, giới hạn tồn tại, hướng dẫn & bàn giao.", "Đóng gói đủ 6 thư mục HoSo_BanGiao_DeTai07/ & GitHub.", ""],
        ],
        widths=[2.6, 6.2, 5.7, 2.5],
    )

    doc.add_heading("2. Danh mục bàn giao 6 thư mục chuẩn (Mục 6)", level=2)
    _add_table(
        doc,
        ["Thư mục", "Nội dung bàn giao chính", "Tình trạng"],
        [
            ["01_Khao_sat", "01_KhaoSat_PhanTich_YeuCau.md, BienBan_KhaoSat_NghiepVu.docx", "Đầy đủ"],
            ["02_Thiet_ke", "02_ThietKe_HeThong_CSDL_RuleEngine.md (kiến trúc, ERD 9 bảng, công thức EVM/R01–R10)", "Đầy đủ"],
            ["03_Source", "README_MaNguon_Va_CaiDat.md (chỉ mục mã nguồn app/, scripts/, tests/, liên kết GitHub)", "Đầy đủ"],
            ["04_Test", "03_KichBan_KiemThu_UAT.md, 07_BaiTap_ThucHanh_15CV_*.md, 4 tệp .xlsx & KetQua_KiemThu_*.md", "Đầy đủ"],
            ["05_User_Guide", "04_HuongDan_CaiDat_SuDung.md (hướng dẫn Gemini/Ollama, SQLite/MySQL & 5 tab Dashboard)", "Đầy đủ"],
            ["06_Report", "06_BaoCao_TongKet_DeTai07.docx, 05_NhatKy_ThucTap_12Tuan.md & Biên bản này", "Đầy đủ"],
        ],
        widths=[3.2, 11.4, 2.4],
    )

    doc.add_paragraph(
        "\nCam kết Mục 7: Không sử dụng dữ liệu mật chưa được phép; không commit khóa API (.env) lên kho mã nguồn; "
        "không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu."
    )

    p_date = doc.add_paragraph()
    p_date.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_date.add_run("………, ngày …… tháng …… năm 2026").italic = True

    sig = doc.add_table(rows=1, cols=3)
    sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, label in enumerate(["SINH VIÊN BÀN GIAO", "CÁN BỘ HƯỚNG DẪN", "ĐẠI DIỆN CÔNG TY"]):
        sp = sig.rows[0].cells[idx].paragraphs[0]
        sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sp.add_run(f"{label}\n").bold = True
        sp.add_run("(Ký, ghi rõ họ tên)\n\n\n\n").font.size = Pt(9)

    doc.save(str(out_path))


def _write_source_index_md(out_path: Path) -> None:
    content = """# 03_Source — Chỉ Mục Mã Nguồn & Hướng Dẫn Cài Đặt (Đề Tài 07)

- **Kho mã nguồn GitHub:** https://github.com/kumeio/DeTai07_AI_Dashboard_QLDA
- **Phiên bản:** `v1.0.0` (FastAPI + SQLAlchemy SQLite/MySQL + Google Gemini AI / Ollama tùy chọn + Zero-CDN SPA Dashboard)

## Lưu ý bảo mật
Tệp `.env` (chứa khóa `GEMINI_API_KEY` cá nhân) và thư mục `.venv/` **không** được sao chép vào gói bàn giao hoặc đẩy lên Git. Người dùng tạo tệp `.env` từ `.env.example` tại thư mục gốc của kho mã nguồn.

## Cấu trúc mã nguồn tại thư mục gốc dự án
- `app/`: Backend FastAPI (`main.py`, `config.py`, `database.py`, `models.py`, `schemas.py`), routers (`projects.py`, `diagnostics.py`, `ai_reports.py`, `dashboard.py`, `io_reports.py`), services (`data_quality.py`, `rule_engine.py`, `excel_service.py`, `ai_service.py`, `dashboard_service.py`, `report_exporter.py`), và giao diện Web SPA `app/static/`.
- `data/`: `seed_data.py`, `templates/Mau_Nhap_TienDo_DuAn.xlsx`, `samples/` (`BaiTap_ThucHanh_15_CongViec.xlsx`, `CapNhat_TienDo_HopLe.xlsx`, `DuLieu_Loi_ChanDoan_DQ.xlsx`).
- `scripts/`: `run_diagnostics.py`, `diagnose_phase1..5.py`, `generate_practice_exercise.py`, `generate_final_report_docx.py`, `package_handover_bundle.py`.
- `tests/`: Bộ kiểm thử tự động `pytest` (43 test cases gồm 12 kịch bản UAT và bài tập 15 công việc).
- `requirements.txt` & `.env.example`: Danh sách phụ thuộc Python và mẫu cấu hình.

## Khởi chạy nhanh
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env  # Điền GEMINI_API_KEY của riêng bạn nếu dùng Gemini
.venv/bin/python -m data.seed_data --reset
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Mở trình duyệt tại `http://127.0.0.1:8000/` (Dashboard) hoặc `http://127.0.0.1:8000/docs` (Swagger API).
"""
    out_path.write_text(content, encoding="utf-8")


def _write_test_results_md(out_path: Path) -> None:
    diag_path = ROOT_DIR / "exports" / "final_diagnostic_report.json"
    summary_lines = [
        "# Kết Quả Kiểm Thử Tự Động & Chẩn Đoán 6 Tầng (04_Test)",
        "",
        "- **Tài liệu đối chiếu:** `03_KichBan_KiemThu_UAT.md` (5 kịch bản Mục 4 & 12 kịch bản UAT) và `07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md`.",
        "",
    ]
    if diag_path.is_file():
        diag = json.loads(diag_path.read_text(encoding="utf-8"))
        sm = diag.get("summary", {})
        demo_ai = sm.get("demo_ai", {})
        summary_lines.extend([
            f"- **Trạng thái chẩn đoán tổng thể 6 tầng:** **`{diag.get('overall_status')}`** (`{sm.get('pass')}/{sm.get('total_layers')} PASS`, `{sm.get('fail')} FAIL`).",
            f"- **Kiểm chứng AI trực tiếp:** `provider={demo_ai.get('provider')}` | `model={demo_ai.get('model_name')}` | `fact_check={demo_ai.get('fact_check_status')}`.",
            "",
            "| Mã tầng | Nội dung kiểm chứng | Trạng thái |",
            "| :--- | :--- | :---: |",
        ])
        for layer in diag.get("layers", []):
            summary_lines.append(f"| `{layer['layer_id']}` | {layer['name']} | **{layer['status']}** |")
    else:
        summary_lines.append("- Chưa tìm thấy `exports/final_diagnostic_report.json`; chạy `scripts/run_diagnostics.py --mode full` để tạo mới.")

    summary_lines.extend([
        "",
        "> **Kiểm toán bảo mật:** Không lưu hoặc in khóa `GEMINI_API_KEY` trong báo cáo kiểm thử và gói bàn giao.",
        "",
    ])
    out_path.write_text("\n".join(summary_lines), encoding="utf-8")


def main() -> int:
    if BUNDLE_DIR.exists():
        shutil.rmtree(BUNDLE_DIR)

    dirs = {
        "01": BUNDLE_DIR / "01_Khao_sat",
        "02": BUNDLE_DIR / "02_Thiet_ke",
        "03": BUNDLE_DIR / "03_Source",
        "04": BUNDLE_DIR / "04_Test",
        "05": BUNDLE_DIR / "05_User_Guide",
        "06": BUNDLE_DIR / "06_Report",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)

    # 01_Khao_sat
    shutil.copy2(ROOT_DIR / "docs" / "01_KhaoSat_PhanTich_YeuCau.md", dirs["01"] / "01_KhaoSat_PhanTich_YeuCau.md")
    _write_survey_minute_docx(dirs["01"] / "BienBan_KhaoSat_NghiepVu.docx")

    # 02_Thiet_ke
    shutil.copy2(ROOT_DIR / "docs" / "02_ThietKe_HeThong_CSDL_RuleEngine.md", dirs["02"] / "02_ThietKe_HeThong_CSDL_RuleEngine.md")

    # 03_Source
    _write_source_index_md(dirs["03"] / "README_MaNguon_Va_CaiDat.md")

    # 04_Test
    shutil.copy2(ROOT_DIR / "docs" / "03_KichBan_KiemThu_UAT.md", dirs["04"] / "03_KichBan_KiemThu_UAT.md")
    practice_md = ROOT_DIR / "docs" / "07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md"
    if practice_md.is_file():
        shutil.copy2(practice_md, dirs["04"] / practice_md.name)
    for rel in [
        "data/samples/BaiTap_ThucHanh_15_CongViec.xlsx",
        "data/samples/CapNhat_TienDo_HopLe.xlsx",
        "data/samples/DuLieu_Loi_ChanDoan_DQ.xlsx",
        "data/templates/Mau_Nhap_TienDo_DuAn.xlsx",
    ]:
        src = ROOT_DIR / rel
        if src.is_file():
            shutil.copy2(src, dirs["04"] / src.name)
    _write_test_results_md(dirs["04"] / "KetQua_KiemThu_Va_ChanDoan.md")

    # 05_User_Guide
    shutil.copy2(ROOT_DIR / "docs" / "04_HuongDan_CaiDat_SuDung.md", dirs["05"] / "04_HuongDan_CaiDat_SuDung.md")

    # 06_Report
    final_docx = ROOT_DIR / "docs" / "06_BaoCao_TongKet_DeTai07.docx"
    if final_docx.is_file():
        shutil.copy2(final_docx, dirs["06"] / final_docx.name)
    shutil.copy2(ROOT_DIR / "docs" / "05_NhatKy_ThucTap_12Tuan.md", dirs["06"] / "05_NhatKy_ThucTap_12Tuan.md")
    _write_guidance_and_handover_docx(dirs["06"] / "NhatKy_HuongDan_Va_BienBan_BanGiao.docx")

    total_files = sum(1 for p in BUNDLE_DIR.rglob("*") if p.is_file())
    print(f"Đã đóng gói hồ sơ bàn giao 6 thư mục tại: {BUNDLE_DIR} ({total_files} tệp)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
