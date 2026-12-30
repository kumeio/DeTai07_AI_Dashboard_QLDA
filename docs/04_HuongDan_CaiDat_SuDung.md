# 04. Hướng Dẫn Cài Đặt, Vận Hành & Bàn Giao — Đề Tài 07

- **Hệ thống:** AI & Dashboard Quản lý, Chẩn đoán Tiến độ Dự án Xây dựng (`v1.0.0`)
- **Đơn vị áp dụng:** Công ty CP XD-GT-DV-TM Miền Nam

---

## 1. Yêu cầu môi trường
- **Python:** 3.11+ (đã kiểm chứng trên `Python 3.12.16`).
- **Cơ sở dữ liệu:** Mặc định **SQLite** (không cần cài server riêng); tùy chọn **MySQL 8.0+** khi triển khai máy chủ nội bộ.
- **AI tóm tắt (Linh hoạt):** Mặc định **Google Gemini API** (`gemini-3.5-flash`, dự phòng `gemini-3.5-flash-lite`) qua khóa `GEMINI_API_KEY` trong `.env`. Tùy chọn **Ollama nội bộ** (`http://localhost:11434`, `qwen2.5:7b`) cho mạng LAN kín. Nếu chưa cấu hình AI hoặc mất kết nối, hệ thống tự động sử dụng chế độ dự phòng `OFFLINE_RULE`.
- **Trình duyệt web:** Chrome / Edge / Firefox bản mới (giao diện không phụ thuộc CDN ngoài, chạy tốt trong mạng LAN nội bộ không có Internet).

---

## 2. Cài đặt & Khởi chạy nhanh (Chế độ SQLite + Gemini / Offline Ready)

```bash
# Bước 1: Di chuyển vào thư mục dự án
cd DeTai07_AI_Dashboard_QLDA

# Bước 2: Tạo môi trường ảo (bỏ qua nếu đã có .venv) và cài thư viện
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Bước 3: Tạo tệp cấu hình môi trường .env (sau đó điền GEMINI_API_KEY nếu dùng Gemini)
cp .env.example .env

# Bước 4: Khởi tạo CSDL 9 bảng & nạp dữ liệu mẫu ẩn danh (2 dự án, 32 công việc)
.venv/bin/python -m data.seed_data --reset

# Bước 5: Chạy công cụ chẩn đoán 6 tầng tổng thể để xác nhận hệ thống đạt chuẩn
.venv/bin/python scripts/run_diagnostics.py --mode full --output exports/final_diagnostic_report.json

# Bước 6: Khởi chạy máy chủ Web Dashboard & REST API
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Sau khi khởi chạy:
- Giao diện Web Dashboard: `http://<địa-chỉ-máy-chủ>:8000/`
- Tài liệu Swagger API tự động: `http://<địa-chỉ-máy-chủ>:8000/docs`

---

## 3. Cấu hình AI (Google Gemini mặc định & Ollama nội bộ tùy chọn)

### 3.1. Google Gemini API (Mặc định)
Lấy API key từ Google AI Studio và cấu hình trong tệp `.env` (tuyệt đối **không** commit `.env` lên Git):
```dotenv
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash
GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite
GEMINI_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta
GEMINI_TIMEOUT_SECONDS=45
AI_OFFLINE_FALLBACK=true
```
Trên thanh header của Web Dashboard, chỉ báo trạng thái sẽ hiện xanh lá **`Gemini Online (gemini-3.5-flash)`**. Khi mô hình chính trả mã lỗi `404`/`429`/`503`, hệ thống tự động chuyển sang `gemini-3.5-flash-lite`; nếu vẫn không khả dụng, hệ thống chuyển sang **`OFFLINE_RULE`**. Trước khi gửi ra API, toàn bộ payload đều được **ẩn danh PII (`DQ08`)** và khóa API được che khỏi mọi thông báo lỗi.

### 3.2. Ollama nội bộ (Tùy chọn cho mạng LAN kín)
Để sử dụng mô hình ngôn ngữ lớn chạy 100% cục bộ trong Công ty (không gửi dữ liệu ra ngoài):
```bash
# 1. Cài đặt Ollama trên máy chủ nội bộ hoặc máy cá nhân (https://ollama.com/download)
# 2. Tải model hỗ trợ tiếng Việt tốt
ollama pull qwen2.5:7b
# 3. Khởi động dịch vụ Ollama (mặc định lắng nghe cổng 11434)
ollama serve
```
Cập nhật `.env`:
```dotenv
AI_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
AI_OFFLINE_FALLBACK=true
```

---

## 4. Chuyển đổi CSDL từ SQLite sang MySQL của Công ty
Chỉ cần tạo sẵn database trống UTF-8 trên MySQL và cập nhật 1 dòng trong `.env`:
```sql
CREATE DATABASE qlda_detai07 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
```dotenv
DATABASE_URL=mysql+pymysql://<tai_khoan>:<mat_khau>@127.0.0.1:3306/qlda_detai07?charset=utf8mb4
```
Sau đó chạy `.venv/bin/python -m data.seed_data` (nếu muốn tạo dữ liệu mẫu) hoặc khởi chạy server để SQLAlchemy tự tạo đủ 9 bảng chuẩn hóa.

---

## 5. Hướng dẫn sử dụng 5 Phân hệ trên Web Dashboard
1. **Thanh điều khiển trên cùng:** Chọn dự án (`DA-GT-2026-01` hoặc `DA-XD-2026-02`), chọn **Ngày mốc báo cáo**, chuyển **Phiên vai trò (RBAC)** (`MANAGER` / `ENGINEER` / `VIEWER` để thử phân quyền duyệt AI), xem trạng thái **AI (Gemini / Ollama / Offline)**, và nhấn **`Chạy Chẩn Đoán`**.
2. **Tab 1 — Tổng quan & S-Curve:** Xem danh mục dự án, 6 thẻ KPI (`KH%`, `TT%`, `SV%`, `SPI`, `Health Score`, `Tổng cảnh báo`), di chuột trên biểu đồ **S-Curve**, đối chiếu thanh tiến độ kép theo hạng mục và bảng phân tải nhân sự (tự đánh dấu quá tải `R08`).
3. **Tab 2 — Tiến độ Gantt & Cập nhật CV:** Lọc theo hạng mục/trạng thái; xem vạch đỏ ngày báo cáo và các quy tắc cảnh báo đang gắn trên từng công việc; nhấn **`Cập nhật %`** để nhập tiến độ trực tiếp (lưu nguồn `WEB` và `AuditLog`).
4. **Tab 3 — Cảnh báo Chẩn đoán (`R01–R10`):** Lọc theo mức độ/mã quy tắc; nhấn **`Xem bằng chứng nguồn`** để kiểm tra công thức + JSON dữ liệu gốc; nhấn **`Tiếp nhận`** hoặc **`Đã xử lý`** để cập nhật trạng thái cảnh báo.
5. **Tab 4 — Tóm tắt AI (Gemini / Ollama) & Phê duyệt:** Chọn chế độ (`auto` / `gemini` / `offline` / `ollama`), nhấn **`Sinh Tóm tắt AI`**. Xem song song nội dung AI, số mẫu PII đã ẩn danh, nhãn hậu kiểm (`VERIFIED` / `NEEDS_REVIEW` / `FAILED`) và bảng đối chiếu nguồn. Nhập nhận xét chuyên môn và nhấn **`Phê duyệt (APPROVE)`** hoặc **`Từ chối (REJECT)`** (chỉ `MANAGER`/`ADMIN` được phép).
6. **Tab 5 — Nhập / Xuất Báo cáo & Kiểm toán:** Tải biểu mẫu Excel chuẩn, upload `.xlsx` (hỗ trợ chế độ **Dry-run** kiểm định `DQ01–DQ08` trước khi ghi CSDL), xuất 1 chạm **Excel (`.xlsx`)**, **Word (`.docx`)**, **PDF (`.pdf`)** và theo dõi **Audit Logs**.

---

## 6. Kiểm tra & Bảo trì sau bàn giao (Checklist Mục X)
- [ ] Chạy `.venv/bin/python scripts/run_diagnostics.py --mode full` đạt `6/6 PASS`.
- [ ] Chạy `.venv/bin/pytest` đạt `39/39 PASSED`.
- [ ] Kiểm tra `.env` không bị commit lên kho mã nguồn Git (đã nằm trong `.gitignore`).
- [ ] Xóa/thu hồi khóa API thử nghiệm, dữ liệu tạm hoặc tài khoản thử nghiệm theo hướng dẫn bảo mật của Công ty khi kết thúc thực tập.
