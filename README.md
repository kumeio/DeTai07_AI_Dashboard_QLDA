# Đề Tài 07: Ứng Dụng AI và Dashboard Trong Theo Dõi, Quản Lý Dự Án Xây Dựng

- **Đơn vị thực tập:** Công ty CP XD-GT-DV-TM Miền Nam
- **Chuyên ngành:** Công nghệ thông tin (Thời lượng 12 tuần)
- **Mục tiêu:** Xây dựng công cụ theo dõi tiến độ dự án xây dựng, dashboard quản trị, động cơ chẩn đoán chậm tiến độ theo quy tắc xác định (`DQ01–DQ08`, `R01–R10`) và tích hợp **AI nội bộ (Ollama)** để tóm tắt báo cáo có đối chiếu dữ liệu nguồn và quy trình người quản lý phê duyệt.

## Kiến trúc công nghệ
- **Backend API:** Python 3.12 + FastAPI + Pydantic v2
- **Cơ sở dữ liệu:** SQLAlchemy 2.x — mặc định **SQLite** (`data/qlda_detai07.db`), chuyển đổi 1 dòng `.env` sang **MySQL** (`PyMySQL`)
- **AI nội bộ (Bảo mật Mục X):** **Ollama** (`http://localhost:11434`, mặc định model `qwen2.5:7b`) + chế độ dự phòng `Offline Rule-Narrative` khi chưa chạy Ollama
- **Nhập/Xuất báo cáo:** Excel (`openpyxl`), Word (`python-docx`), PDF (`reportlab`)
- **Kiểm thử & Chẩn đoán:** `pytest` + bộ script chẩn đoán từng giai đoạn trong `scripts/`

## Cài đặt & Khởi chạy nhanh
```bash
# 1. Kích hoạt môi trường ảo (hoặc dùng trực tiếp .venv/bin/python)
source .venv/bin/activate

# 2. Tạo file cấu hình từ mẫu (nếu chưa có)
cp .env.example .env

# 3. Khởi tạo CSDL 9 bảng & nạp dữ liệu mẫu xây dựng (2 dự án, 8 hạng mục, 32 công việc)
.venv/bin/python -m data.seed_data --reset

# 4. Chạy chẩn đoán Giai đoạn 1 & kiểm thử đơn vị
.venv/bin/python scripts/diagnose_phase1.py
.venv/bin/pytest -v

# 5. Khởi chạy máy chủ API (Swagger UI tại /docs)
.venv/bin/uvicorn app.main:app --reload --port 8000
```

## Cấu hình Ollama nội bộ (khi triển khai tại máy cá nhân / máy chủ Công ty)
```bash
# Cài Ollama và tải model hỗ trợ tiếng Việt tốt:
ollama pull qwen2.5:7b
ollama serve
```
Khi Ollama đang chạy trên `http://localhost:11434`, hệ thống tự động sử dụng Ollama để sinh tóm tắt & điểm cần chú ý mà **không đưa bất kỳ dữ liệu công trình nào ra bên ngoài**. Nếu Ollama chưa chạy, hệ thống tự động bật chế độ `OFFLINE_RULE` dự phòng (vẫn giữ nguyên bộ hậu kiểm đối chiếu nguồn và luồng phê duyệt).

## Lộ trình phát triển theo 6 giai đoạn
1. **Giai đoạn 1 (Hoàn thành):** Khởi tạo cấu trúc dự án, CSDL 9 bảng chuẩn hóa, bộ dữ liệu mẫu 2 dự án xây dựng, API nền tảng, tài liệu phân tích/thiết kế Mốc 1 & chẩn đoán Giai đoạn 1.
2. **Giai đoạn 2:** Động cơ chẩn đoán chất lượng dữ liệu (`DQ01–DQ08`), ẩn danh PII và động cơ chẩn đoán tiến độ xác định (`R01–R10`, EVM/SPI, Health Score).
3. **Giai đoạn 3:** Hoàn thiện REST API nghiệp vụ CRUD & Nhập/Xuất biểu mẫu Excel chuẩn công trình (kèm file mẫu và file test lỗi).
4. **Giai đoạn 4:** Tích hợp Ollama Gateway + Bộ hậu kiểm chống ảo giác (`Fact-Check Verifier`) + Quy trình Người quản lý xác nhận (`DRAFT → APPROVED/REJECTED`).
5. **Giai đoạn 5:** Giao diện Web Dashboard quản trị (KPI, S-Curve, Gantt, bảng cảnh báo, duyệt AI) & Xuất báo cáo Word/PDF.
6. **Giai đoạn 6:** Bộ chạy chẩn đoán 6 tầng tổng thể (`scripts/run_diagnostics.py`), kiểm thử UAT 12 kịch bản, hoàn thiện HDSD & Báo cáo tổng kết `.docx`.
