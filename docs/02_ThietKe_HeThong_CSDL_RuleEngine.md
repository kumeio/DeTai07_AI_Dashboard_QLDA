# 02. Thiết Kế Hệ Thống, CSDL 9 Bảng & Động Cơ Chẩn Đoán — Đề Tài 07

- **Đề tài:** Ứng dụng AI và Dashboard trong theo dõi, quản lý dự án xây dựng
- **Mốc tài liệu:** Mốc 1 (Tuần 4 — Thiết kế giải pháp tổng thể)

---

## 1. Kiến trúc tổng thể 4 tầng

```mermaid
flowchart TD
    UI["Tầng Giao diện (Web Dashboard SPA + Excel Template)"]
    API["Tầng API Nghiệp vụ (FastAPI REST + Pydantic v2)"]
    SVC["Tầng Dịch vụ & Chẩn đoán 3 Lớp"]
    DB[("Tầng Lưu trữ (SQLAlchemy 2.x: SQLite / MySQL)")]
    AI["Tầng AI (Google Gemini API mặc định / Ollama nội bộ / Offline Fallback)"]

    UI <--> API
    API --> SVC
    SVC <--> DB
    SVC <--> AI
```

### Tách biệt trách nhiệm các mô-đun trong `app/`
- `app/config.py`: Nạp `.env`, đường dẫn chuẩn hóa, cấu hình **Google Gemini** / **Ollama** và 13 tham số ngưỡng quy tắc `R01–R10`.
- `app/database.py`: Kết nối SQLAlchemy 2.x, bật `PRAGMA foreign_keys=ON` cho SQLite và `pool_pre_ping=True` cho MySQL.
- `app/models.py`: 9 bảng ORM chuẩn hóa kèm `CheckConstraint`, `UniqueConstraint`, `Index`.
- `app/services/data_quality.py` *(Giai đoạn 2)*: Kiểm định `DQ01–DQ08` & bộ lọc ẩn danh PII.
- `app/services/rule_engine.py` *(Giai đoạn 2)*: Tính toán EVM/SPI, `Health Score` và 10 quy tắc `R01–R10`.
- `app/services/excel_service.py` *(Giai đoạn 3)*: Đọc/ghi biểu mẫu Excel `.xlsx` bằng `openpyxl`.
- `app/services/ai_service.py` *(Giai đoạn 4)*: Gọi **Google Gemini API** (`gemini-3.5-flash` + tự động failover `gemini-3.5-flash-lite`) hoặc **Ollama** (`/api/chat`), ẩn danh PII trước khi gửi, tự động fallback `OFFLINE_RULE`, chạy `Fact-Check Verifier` đối chiếu mã công việc và con số.
- `app/services/dashboard_service.py` & `report_exporter.py` *(Giai đoạn 5)*: Tổng hợp dữ liệu S-Curve/Gantt và xuất báo cáo Word (`.docx`) / PDF (`.pdf`).

---

## 2. Từ điển dữ liệu 9 bảng chuẩn hóa (Khớp `app/models.py`)

| STT | Tên bảng | Mục đích lưu trữ | Khóa chính / Khóa ngoại & Ràng buộc chính |
| :---: | :--- | :--- | :--- |
| 1 | `users` | Tài khoản & vai trò người dùng | PK `id`, UK `username`, `role IN ('ADMIN','MANAGER','ENGINEER','VIEWER')`. |
| 2 | `projects` | Danh mục dự án xây dựng | PK `id`, UK `code`, `planned_end >= planned_start`, `budget_vnd >= 0`. |
| 3 | `work_items` | Hạng mục công trình (WBS cấp 1) | PK `id`, FK `project_id → projects.id`, UK `(project_id, code)`, `weight_pct ∈ (0, 100]`. |
| 4 | `tasks` | Công việc chi tiết (WBS cấp 2) | PK `id`, UK `code`, FK `work_item_id → work_items.id`, FK tự tham chiếu `predecessor_task_id → tasks.id`, `actual_progress_pct ∈ [0, 100]`, lưu `blocked_since`, `issue_note`. |
| 5 | `progress_logs` | Nhật ký cập nhật tiến độ theo ngày/tuần | PK `id`, FK `task_id → tasks.id`, FK `created_by → users.id`, lưu `source_type` (`WEB`/`EXCEL_IMPORT`/`SEED`) và `source_ref`. |
| 6 | `diagnostic_runs` | Phiên chạy chẩn đoán tiến độ | PK `id`, FK `project_id → projects.id`, lưu `as_of_date`, `planned_pct`, `actual_pct`, `schedule_variance_pct`, `spi`, `health_score`, `data_quality_score`, `snapshot_hash`. |
| 7 | `diagnostic_alerts` | Cảnh báo chi tiết xác định (`DQ/R`) | PK `id`, FK `run_id → diagnostic_runs.id`, lưu `rule_code`, `severity`, `entity_code`, `threshold_value`, `actual_value`, `evidence_json`, `ack_status`. |
| 8 | `ai_reports` | Báo cáo tóm tắt AI & phê duyệt | PK `id`, FK `run_id → diagnostic_runs.id`, FK `approved_by → users.id`, lưu `provider` (`GEMINI`/`OLLAMA`/`OFFLINE_RULE`), `model_name`, `prompt_version`, `fact_check_status`, `approval_status`, `manager_comment`. |
| 9 | `audit_logs` | Nhật ký kiểm toán hệ thống | PK `id`, FK `user_id → users.id`, lưu `action`, `target_type`, `target_id`, `detail_json`, `created_at`. |

---

## 3. Thiết kế Động cơ Chẩn đoán Xác định (EVM + 10 Quy tắc)

### 3.1. Công thức tính toán chuẩn hóa
- **Tiến độ kế hoạch kỳ vọng của công việc $i$ tại ngày $t$:**
  $$\text{Planned\%}_i(t) = \text{clamp}\!\left(\frac{t - t_{\text{start},i}}{\max(t_{\text{end},i} - t_{\text{start},i},\ 1)} \times 100,\ 0,\ 100\right)$$
- **Tiến độ Hạng mục $k$:** bình quân gia quyền theo `task.weight_pct`.
- **Tiến độ Dự án:** bình quân gia quyền các hạng mục theo `work_item.weight_pct`.
- **Độ lệch tiến độ & Hiệu suất tiến độ:**
  $$\text{SV\%} = \text{Actual\%} - \text{Planned\%}, \qquad \text{SPI} = \frac{\text{Actual\%}}{\max(\text{Planned\%},\ 0.01)}$$
- **Điểm sức khỏe dự án (`Health Score`):**
  $$\text{HealthScore} = \text{clamp}\!\big(100 - \max(0, -\text{SV\%})\cdot 1.8 - 10 N_{\text{crit}} - 4 N_{\text{high}} - 0.15(100 - \text{DQScore}),\ 0,\ 100\big)$$

### 3.2. Danh mục quy tắc kiểm tra
- **Tầng 1 — Chất lượng dữ liệu (`DQ01–DQ08`):** Thiếu trường bắt buộc (`DQ01`), ngày kết thúc < ngày bắt đầu (`DQ02`), % ngoài `[0, 100]` (`DQ03`), trùng mã WBS (`DQ04`), tổng trọng số khác `100%` (`DQ05`), vòng lặp phụ thuộc DAG (`DQ06`), mâu thuẫn trạng thái & % (`DQ07`), phát hiện & che PII (`DQ08`).
- **Tầng 2 — Chẩn đoán tiến độ (`R01–R10`):** Quá hạn (`R01`), chậm nghiêm trọng (`R02`), nguy cơ chậm (`R03`), trễ khởi công (`R04`), đình trệ cập nhật > 7 ngày (`R05`), tác động dây chuyền tiền nhiệm–kế nhiệm (`R06`), hạng mục chậm tổng thể (`R07`), quá tải người phụ trách (`R08`), bất thường thụt lùi/nhảy vọt tiến độ (`R09`), công việc bị chặn > 3 ngày (`R10`).

---

## 4. Kiến trúc tích hợp AI (Google Gemini / Ollama) & Chống ảo giác
1. **Bảo vệ PII trước khi gửi:** Payload gửi sang **Google Gemini API** (`gemini-3.5-flash`, dự phòng tự động `gemini-3.5-flash-lite` khi lỗi `404/429/503`) hoặc **Ollama nội bộ** (`http://localhost:11434`, `qwen2.5:7b`) **chỉ chứa JSON snapshot đã ẩn danh PII (`DQ08`)** và danh sách cảnh báo đã tính sẵn bởi Rule Engine. Khóa `GEMINI_API_KEY` được truyền qua header `x-goog-api-key` và tự động che trong thông báo lỗi.
2. **Ràng buộc trích dẫn & JSON:** Prompt hệ thống yêu cầu đầu ra JSON chuẩn và mọi nhận định phải trích dẫn rõ `[Mã công việc | Mã quy tắc]` (ví dụ `[T-06 | R01]`), không suy đoán ngoài dữ liệu đầu vào.
3. **Hậu kiểm tự động (`Fact-Check Verifier`):** Đối chiếu tất cả mã công việc và các chỉ số `%`/`SPI` xuất hiện trong câu trả lời AI với `input_snapshot_json`. Nếu phát hiện mã không tồn tại hoặc số liệu sai lệch $> 0.5\%$ → tự động gắn nhãn `NEEDS_REVIEW` hoặc `FAILED` kèm danh sách sai lệch chi tiết.
4. **Cơ chế dự phòng Offline:** Nếu máy chạy demo không kết nối Internet / chưa có key Gemini hoặc chưa bật Ollama, hệ thống tự động sinh bản tóm tắt có cấu trúc bằng bộ tạo văn bản xác định (`OFFLINE_RULE`), vẫn đi qua đủ quy trình hậu kiểm & phê duyệt của Quản lý.
