# 01. Khảo Sát Nghiệp Vụ & Phân Tích Yêu Cầu — Đề Tài 07

- **Đề tài:** Ứng dụng AI và Dashboard trong theo dõi, quản lý dự án xây dựng
- **Đơn vị thực tập:** Công ty CP XD-GT-DV-TM Miền Nam
- **Mốc tài liệu:** Mốc 1 (Tuần 1 – Tuần 4)

---

## 1. Bối cảnh & Khảo sát hiện trạng quản lý tiến độ công trình
Tại các doanh nghiệp thi công xây dựng – giao thông – hạ tầng, việc theo dõi tiến độ công trình thường gặp 4 vấn đề phổ biến:
1. **Dữ liệu phân tán trên nhiều bảng Excel:** Mỗi đội thi công hoặc kỹ sư hiện trường cập nhật tiến độ theo mẫu riêng, khó tổng hợp tức thời % kế hoạch so với % thực tế ở cấp hạng mục và toàn dự án.
2. **Phát hiện chậm tiến độ bị trễ:** Các dấu hiệu như trễ khởi công, công việc tiền nhiệm chậm kéo theo dây chuyền, hay kỹ sư bỏ quên cập nhật nhiều ngày chỉ được phát hiện khi họp giao ban tuần/tháng.
3. **Báo cáo tổng hợp tốn nhiều công sức:** Quản lý dự án phải tự lọc bảng tính, đối chiếu nhật ký thi công và viết báo cáo tóm tắt gửi Ban Giám đốc.
4. **Rủi ro bảo mật khi dùng công cụ AI đám mây công cộng:** Không được phép đưa hồ sơ công trình, nhân sự, hợp đồng hoặc bản vẽ nội bộ lên dịch vụ AI bên ngoài chưa phê duyệt (Mục X đề cương).

---

## 2. Mục tiêu & Phạm vi hệ thống
- Quản lý danh mục phân cấp **Dự án → Hạng mục (WBS cấp 1) → Công việc (WBS cấp 2)** gắn trọng số, mốc thời gian kế hoạch/thực tế, khối lượng, người phụ trách và quan hệ tiền nhiệm.
- Nhập tiến độ trực tiếp trên web hoặc **import từ biểu mẫu Excel chuẩn** kèm kiểm định chất lượng dữ liệu (`DQ01–DQ08`).
- Cung cấp **Dashboard quản trị** hiển thị trực quan: tiến độ kế hoạch vs thực tế, chỉ số `SV%`, `SPI`, điểm sức khỏe dự án, biểu đồ S-Curve, tiến độ theo hạng mục/Gantt và danh sách công việc trễ hạn.
- Chạy **Động cơ Chẩn đoán xác định (`R01–R10`)** dựa hoàn toàn trên công thức toán học và quy tắc rõ ràng (không tự suy diễn), kèm bằng chứng nguồn (`evidence_json`).
- Tích hợp **AI đa nhà cung cấp — mặc định Google Gemini API (`gemini-3.5-flash`, dự phòng `gemini-3.5-flash-lite`)** kèm tùy chọn **Ollama nội bộ** (ưu tiên trong mạng LAN kín) và chế độ dự phòng Offline để tóm tắt tình trạng và gợi ý điểm cần chú ý; **mọi payload gửi sang AI đều bắt buộc ẩn danh PII (`DQ08`), mọi kết quả AI bắt buộc qua lớp hậu kiểm đối chiếu số liệu và có Người quản lý xác nhận (`APPROVED`)**.
- Xuất báo cáo quản trị ra Excel (`.xlsx`), Word (`.docx`) và PDF (`.pdf`), lưu nhật ký kiểm toán (`audit_logs`).

---

## 3. Phân tích người dùng & Phân quyền (4 Vai trò)

| Vai trò | Mã quyền | Trách nhiệm chính trên hệ thống |
| :--- | :---: | :--- |
| **Quản trị hệ thống** | `ADMIN` | Cấu hình hệ thống, quản lý tài khoản, ngưỡng quy tắc chẩn đoán, kiểm tra nhật ký kiểm toán (`audit_logs`). |
| **Quản lý dự án (PM)** | `MANAGER` | Tạo/chỉnh sửa dự án, hạng mục, công việc; chạy chẩn đoán tiến độ; yêu cầu AI tóm tắt; **đối chiếu & phê duyệt/từ chối kết quả AI**; xuất báo cáo chính thức. |
| **Kỹ sư hiện trường** | `ENGINEER` | Cập nhật tiến độ công việc trực tiếp trên web hoặc import file Excel tiến độ tuần; ghi nhận vướng mắc/thời tiết/khối lượng hoàn thành; xác nhận đã tiếp nhận cảnh báo. |
| **Ban Giám đốc / Xem** | `VIEWER` | Xem Dashboard tổng quan đa dự án, đường cong S-Curve, danh sách cảnh báo và các báo cáo AI đã được PM phê duyệt. |

---

## 4. Yêu cầu chức năng (Functional Requirements)

| Mã FR | Nhóm chức năng | Mô tả chi tiết | Ánh xạ Tiêu chí Mục VIII |
| :--- | :--- | :--- | :--- |
| `FR-01` | Quản lý danh mục WBS | CRUD Dự án, Hạng mục (có trọng số), Công việc (có ngày kế hoạch/thực tế, người phụ trách, công việc tiền nhiệm). | Tiêu chí VIII.1 |
| `FR-02` | Cập nhật tiến độ & Nhật ký | Cập nhật % hoàn thành, khối lượng, trạng thái, ghi chú vướng mắc; lưu nguồn dữ liệu (`WEB` / `EXCEL_IMPORT` / `SEED`). | Tiêu chí VIII.5 |
| `FR-03` | Nhập/Xuất Excel chuẩn | Tải biểu mẫu Excel chuẩn, kiểm định chất lượng `DQ01–DQ08` trước khi lưu, báo lỗi rõ dòng/cột, hỗ trợ xuất lại Excel tổng hợp. | Tiêu chí VIII.5 |
| `FR-04` | Chẩn đoán tiến độ xác định | Tính `Planned%`, `Actual%`, `SV%`, `SPI`, `Health Score`; chạy 10 quy tắc `R01–R10`; lưu snapshot bất biến (`snapshot_hash`) và bằng chứng `evidence_json`. | Tiêu chí VIII.3 |
| `FR-05` | Dashboard quản trị | Hiển thị thẻ KPI, biểu đồ S-Curve kế hoạch vs thực tế, tiến độ theo hạng mục, Gantt/Timeline, bộ lọc công việc trễ hạn & quá tải. | Tiêu chí VIII.2 |
| `FR-06` | Tóm tắt AI (Gemini / Ollama) & Hậu kiểm | Ẩn danh PII (`DQ08`), gửi gói snapshot sang Google Gemini API (mặc định) hoặc Ollama nội bộ sinh tóm tắt + điểm cần chú ý kèm trích dẫn `[T-xx | Rxx]`; tự động đối chiếu số liệu (`VERIFIED` / `NEEDS_REVIEW` / `FAILED`). | Tiêu chí VIII.4 |
| `FR-07` | Phê duyệt kết quả AI | Hàng đợi duyệt cho Quản lý (`DRAFT → APPROVED / REJECTED`), lưu người duyệt, thời điểm duyệt và nhận xét chuyên môn. | Tiêu chí VIII.4 |
| `FR-08` | Xuất báo cáo & Kiểm toán | Xuất báo cáo Word/PDF ghi rõ trạng thái phê duyệt AI; ghi log toàn bộ thao tác quan trọng vào `audit_logs`. | Tiêu chí VIII.5 |

---

## 5. Yêu cầu phi chức năng & Tuân thủ Mục X Đề cương
- **Tính xác định (Determinism):** Chạy chẩn đoán lặp lại trên cùng một tập dữ liệu tại cùng ngày `as_of_date` luôn trả về cùng một danh sách cảnh báo và `snapshot_hash`.
- **Bảo mật & Đạo đức AI (Gemini mặc định + Ollama nội bộ tùy chọn):** Mặc định sử dụng **Google Gemini API** (`gemini-3.5-flash`, dự phòng `gemini-3.5-flash-lite`) qua khóa lưu riêng trong `.env` (không commit Git) và **bắt buộc ẩn danh PII (`DQ08`) trước khi gửi**. Khi triển khai trong mạng LAN kín với hồ sơ mật, có thể chuyển 1 dòng cấu hình sang **Ollama nội bộ** (`localhost:11434`, `qwen2.5:7b`). Mọi báo cáo AI đều ghi rõ nhà cung cấp, tên model + phiên bản prompt và cảnh báo *"Kết quả AI không phải kết luận chuyên môn cuối cùng khi chưa có xác nhận của người quản lý"*.
- **Dữ liệu thử nghiệm:** 100% dữ liệu giả lập/ẩn danh (`DA-GT-2026-01`, `DA-XD-2026-02`, `CDT-MN-001/002`), không sử dụng hồ sơ thật nội bộ.
- **Khả năng bàn giao & di chuyển CSDL:** Chạy được ngay trên SQLite với 1 lệnh khởi động và có thể chuyển sang MySQL của Công ty chỉ bằng việc cập nhật `DATABASE_URL` trong `.env`.
