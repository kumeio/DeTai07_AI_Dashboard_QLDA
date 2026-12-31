# 03_Source — Chỉ Mục Mã Nguồn & Hướng Dẫn Cài Đặt (Đề Tài 07)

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
