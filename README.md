# Đề Tài 07: Ứng Dụng AI và Dashboard Trong Theo Dõi, Quản Lý Dự Án Xây Dựng (`v1.0.0`)

- **Đơn vị thực tập:** Công ty CP XD-GT-DV-TM Miền Nam
- **Chuyên ngành:** Công nghệ thông tin (Thời lượng 12 tuần)
- **Trạng thái:** **Hoàn thành đủ 6/6 giai đoạn + Đầy đủ 8 mục Hướng dẫn thực hành** — Đạt `6/6` tầng chẩn đoán tổng thể & `43/43` kiểm thử tự động (`pytest`).

## Kiến trúc công nghệ
- **Backend API:** Python 3.12 + FastAPI + Pydantic v2 (`v1.0.0`)
- **Cơ sở dữ liệu:** SQLAlchemy 2.x — mặc định **SQLite** (`data/qlda_detai07.db`), chuyển đổi 1 dòng `.env` sang **MySQL** (`PyMySQL`)
- **AI tóm tắt & hậu kiểm (Bảo mật Mục X & Mục 7):** Mặc định **Google Gemini API** (`gemini-3.5-flash`, tự động dự phòng `gemini-3.5-flash-lite`) kèm lớp ẩn danh PII (`DQ08`) bắt buộc trước khi gửi; hỗ trợ tùy chọn **Ollama nội bộ** (`http://localhost:11434`, `qwen2.5:7b`) và chế độ dự phòng `OFFLINE_RULE` xác định
- **Giao diện Web Dashboard:** SPA tự chứa HTML5 / CSS3 / Vanilla JS / HiDPI Canvas (**Zero-CDN**, chạy 100% offline) — tích hợp bộ lọc dự án/thời gian, phân loại Đúng hạn/Trễ hạn/Chưa cập nhật & bảng Mốc sắp đến 14 ngày
- **Nhập/Xuất báo cáo:** Excel 3 sheet (`openpyxl`), Word (`python-docx`), PDF Unicode tiếng Việt (`reportlab`)
- **Kiểm thử & Chẩn đoán:** `pytest` (43 test case gồm 12 kịch bản UAT & bài tập 15 công việc) + công cụ chẩn đoán 6 tầng `scripts/run_diagnostics.py`

## Cài đặt & Khởi chạy nhanh
```bash
# 1. Cài đặt phụ thuộc (nếu chưa có .venv)
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Tạo file cấu hình từ mẫu (điền GEMINI_API_KEY của riêng bạn, KHÔNG commit .env)
cp .env.example .env

# 3. Khởi tạo CSDL 9 bảng & nạp dữ liệu mẫu ẩn danh (2 dự án, 8 hạng mục, 32 công việc)
.venv/bin/python -m data.seed_data --reset

# 4. Chạy chẩn đoán tổng thể 6 tầng & toàn bộ 43 bài test
.venv/bin/python scripts/run_diagnostics.py --mode full --output exports/final_diagnostic_report.json
.venv/bin/pytest -v

# 5. Khởi chạy máy chủ Web Dashboard (/) & Swagger API (/docs)
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Cấu hình AI (Google Gemini mặc định / Ollama nội bộ tùy chọn)
### Google Gemini API (mặc định)
Điền khóa API cá nhân trong `.env` (tệp này đã nằm trong `.gitignore`):
```dotenv
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash
GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite
AI_OFFLINE_FALLBACK=true
```
Hệ thống **luôn ẩn danh PII (`DQ08`) trước khi gửi dữ liệu ra API**, chạy hậu kiểm `Fact-Check Verifier` đối chiếu từng số liệu/mã công việc và yêu cầu Người quản lý phê duyệt (`APPROVED`). *Lưu ý (Mục 7): Không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu. Tiến độ phải được người phụ trách xác nhận.*

### Ollama nội bộ (tùy chọn khi triển khai mạng LAN kín)
```bash
ollama pull qwen2.5:7b
ollama serve
```
Đặt `AI_PROVIDER=ollama` trong `.env`.

## Lộ trình 6 giai đoạn (Đã hoàn thành 100%)
1. **Giai đoạn 1 (Hoàn thành):** Khởi tạo cấu trúc dự án, CSDL 9 bảng chuẩn hóa, bộ dữ liệu mẫu 2 dự án xây dựng, API nền tảng & tài liệu Mốc 1.
2. **Giai đoạn 2 (Hoàn thành):** Động cơ chẩn đoán chất lượng dữ liệu (`DQ01–DQ08`), ẩn danh PII & động cơ chẩn đoán tiến độ xác định (`R01–R10`, EVM/SPI, Health Score).
3. **Giai đoạn 3 (Hoàn thành):** REST API nghiệp vụ CRUD, truy vết nguồn `AuditLog` & Nhập/Xuất biểu mẫu Excel chuẩn công trình (kèm file mẫu và file test lỗi).
4. **Giai đoạn 4 (Hoàn thành):** Tích hợp AI Gateway (**Google Gemini** mặc định + **Ollama** tùy chọn + `OFFLINE_RULE` dự phòng) + Bộ hậu kiểm chống ảo giác (`Fact-Check Verifier`) + Quy trình Người quản lý phê duyệt RBAC (`DRAFT → APPROVED/REJECTED`).
5. **Giai đoạn 5 (Hoàn thành):** Giao diện Web Dashboard SPA (KPI, S-Curve, phân loại Đúng hạn/Trễ hạn/Chưa cập nhật, Mốc sắp đến 14 ngày, Gantt, lọc & xác nhận cảnh báo, màn hình duyệt AI) & Xuất báo cáo Word/PDF Unicode.
6. **Giai đoạn 6 (Hoàn thành):** Công cụ chẩn đoán 6 tầng tổng thể (`scripts/run_diagnostics.py`), 12 kịch bản UAT, bài tập thực hành 15 CV + kiểm chứng 5 câu AI, HDSD, nhật ký 12 tuần, báo cáo tổng kết `.docx` & gói 6 thư mục `HoSo_BanGiao_DeTai07/`.

## Danh mục Hồ sơ & Sản phẩm Bàn giao (Mục VII Đề cương & Mục 6 Hướng dẫn)

| Nhóm sản phẩm | Tệp / Thư mục chính | Mô tả |
| :--- | :--- | :--- |
| **Mã nguồn Backend & CSDL** | `app/models.py`, `app/database.py`, `app/config.py`, `app/main.py` | FastAPI `v1.0.0`, CSDL 9 bảng chuẩn hóa SQLite/MySQL. |
| **Động cơ Chẩn đoán & AI** | `app/services/data_quality.py`, `rule_engine.py`, `ai_service.py` | Kiểm định `DQ01–DQ08`, PII Redactor, `R01–R10`, Gemini/Ollama + Fact-Check. |
| **Dashboard & Xuất báo cáo** | `app/static/`, `dashboard_service.py`, `excel_service.py`, `report_exporter.py` | SPA 5 tab Zero-CDN, Mốc sắp đến 14 ngày, Excel 3 sheet, Word/PDF Unicode. |
| **Bộ dữ liệu & Bài tập 15 CV** | `data/seed_data.py`, `data/templates/`, `data/samples/` (`BaiTap_ThucHanh_15_CongViec.xlsx`) | 2 dự án ẩn danh, bài tập 15 CV, file hợp lệ & file lỗi DQ. |
| **Chẩn đoán & Kiểm thử** | `scripts/run_diagnostics.py`, `tests/` (7 tệp, 43 test case) | Chẩn đoán 6 tầng (L1–L6) + 5 kịch bản Mục 4 + 12 UAT + kiểm chứng bàn giao. |
| **Hồ sơ 6 thư mục chuẩn** | `HoSo_BanGiao_DeTai07/` (`01_Khao_sat` → `06_Report`) | Đầy đủ biên bản khảo sát, thiết kế, source index, test, HDSD, báo cáo & nhật ký Mục 8. |
| **Hồ sơ Tài liệu gốc** | `docs/01_*.md` → `docs/07_*.md`, `docs/06_BaoCao_TongKet_DeTai07.docx` | Phân tích, Thiết kế, UAT, HDSD, Nhật ký 12 tuần, Bài tập 15 CV & Báo cáo tổng kết Word. |
