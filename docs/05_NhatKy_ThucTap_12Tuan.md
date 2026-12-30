# 05. Nhật Ký Thực Tập Chuyên Ngành CNTT (12 Tuần) — Đề Tài 07

- **Đề tài:** Ứng dụng AI và Dashboard trong theo dõi, quản lý dự án xây dựng
- **Đơn vị tiếp nhận:** Công ty CP XD-GT-DV-TM Miền Nam
- **Sinh viên thực hiện:** ........................................ — **Mã SV:** ........................
- **Cán bộ hướng dẫn:** ........................................

---

| Tuần | Mốc | Nội dung công việc đã thực hiện | Kết quả / Minh chứng bàn giao | Trạng thái |
| :---: | :---: | :--- | :--- | :---: |
| **Tuần 1** | — | Tiếp nhận đề cương Đề tài 07; tìm hiểu đặc thù dự án XD–GT của Công ty; nghiên cứu quy định bảo mật dữ liệu (Mục X); khởi tạo Git repo & cấu trúc thư mục dự án. | `README.md`, `.gitignore`, `.env.example`, cấu trúc `DeTai07_AI_Dashboard_QLDA/`. | Hoàn thành |
| **Tuần 2** | — | Khảo sát quy trình lập tiến độ thi công, cơ cấu WBS (Dự án → Hạng mục → Công việc) và nhật ký công trường; xây dựng bộ dữ liệu giả lập/ẩn danh 2 dự án xây dựng mẫu (32 công việc, nhật ký 8 tuần). | `data/seed_data.py` (2 dự án mẫu ẩn danh `DA-GT-2026-01` & `DA-XD-2026-02`). | Hoàn thành |
| **Tuần 3** | — | Phân tích 4 vai trò người dùng, 8 nhóm yêu cầu chức năng (`FR-01..FR-08`), đặc tả 8 quy tắc chất lượng dữ liệu (`DQ01–DQ08`), 10 quy tắc chẩn đoán xác định (`R01–R10`) và phương án chọn **Ollama nội bộ** bảo mật dữ liệu. | `docs/01_KhaoSat_PhanTich_YeuCau.md`. | Hoàn thành |
| **Tuần 4** | **Mốc 1** | Thiết kế kiến trúc 4 tầng, ERD & CSDL 9 bảng chuẩn hóa (SQLite mặc định + hỗ trợ MySQL), cài đặt ORM `app/models.py`, API kiểm tra sức khỏe `/api/health`, chạy chẩn đoán & kiểm thử Giai đoạn 1. | `docs/02_ThietKe_HeThong_CSDL_RuleEngine.md`, `app/models.py`, `scripts/diagnose_phase1.py`, `exports/diagnostic_phase1_report.json`. | Hoàn thành |
| **Tuần 5** | — | Cài đặt Tầng 1 kiểm định dữ liệu (`DQ01–DQ08`) + bộ ẩn danh PII (SĐT/Email/CCCD/Hợp đồng) và Tầng 2 Động cơ chẩn đoán xác định (`R01–R10`, EVM/SPI, Health Score, SHA-256 `snapshot_hash`), API `/api/projects/{id}/diagnostics/run` & bộ `pytest`. | `app/services/data_quality.py`, `app/services/rule_engine.py`, `app/routers/diagnostics.py`, `scripts/diagnose_phase2.py`. | Hoàn thành |
| **Tuần 6** | — | Hoàn thiện REST API CRUD Dự án / Hạng mục / Công việc / Nhật ký tiến độ (chặn vòng lặp DAG & lưu vết nguồn `WEB` / `EXCEL_IMPORT` vào `audit_logs`); xây dựng `excel_service.py` nhập/xuất Excel 3 sheet bằng `openpyxl` + tạo bộ 3 file Excel mẫu/lỗi. | `app/routers/projects.py`, `app/routers/io_reports.py`, `app/services/excel_service.py`, `data/templates/`, `data/samples/`, `scripts/diagnose_phase3.py`. | Hoàn thành |
| **Tuần 7** | — | Tích hợp AI nội bộ qua **Ollama** (`/api/chat`, `format=json`) + chế độ dự phòng `OFFLINE_RULE`, lớp ẩn danh PII `redact_payload` chống rò rỉ, bộ hậu kiểm chống ảo giác (`Fact-Check Verifier`) & luồng Người quản lý phê duyệt có RBAC (`DRAFT → APPROVED/REJECTED`, lưu `AuditLog`). | `app/services/ai_service.py`, `app/routers/ai_reports.py`, `tests/test_ai_fact_check.py`, `scripts/diagnose_phase4.py`. | Hoàn thành |
| **Tuần 8** | **Mốc 2** | *(Dự kiến Giai đoạn 5)* Xây dựng Web Dashboard quản trị (KPI, S-Curve, Gantt, cảnh báo chẩn đoán, màn hình duyệt AI); tích hợp bản thử nghiệm giữa kỳ & trình diễn Mốc 2. | `app/static/`, `app/services/dashboard_service.py`, bản MVP giữa kỳ. | Chưa thực hiện |
| **Tuần 9** | — | *(Dự kiến Giai đoạn 5)* Bổ sung xuất báo cáo Word (`.docx`) & PDF (`.pdf`) có dấu xác nhận phê duyệt AI; xử lý lỗi và hoàn thiện góp ý sau Mốc 2. | `app/services/report_exporter.py`, bản Release Candidate. | Chưa thực hiện |
| **Tuần 10** | — | *(Dự kiến Giai đoạn 6)* Xây dựng công cụ chạy chẩn đoán 6 tầng `scripts/run_diagnostics.py`; thực thi 12 kịch bản kiểm thử nghiệm thu UAT & đánh giá bảo mật Mục X. | `scripts/run_diagnostics.py`, `docs/03_KichBan_KiemThu_UAT.md`. | Chưa thực hiện |
| **Tuần 11** | — | *(Dự kiến Giai đoạn 6)* Hoàn thiện tài liệu hướng dẫn cài đặt & sử dụng, cập nhật đủ nhật ký 12 tuần và biên soạn báo cáo tổng kết thực tập `.docx`. | `docs/04_HuongDan_CaiDat_SuDung.md`, `docs/06_BaoCao_TongKet_DeTai07.docx`. | Chưa thực hiện |
| **Tuần 12** | **Mốc 3** | Trình bày, demo trực tiếp, chạy chẩn đoán kiểm chứng, nghiệm thu, chỉnh sửa theo kết luận hội đồng và bàn giao toàn bộ hồ sơ sản phẩm. | Bộ bàn giao hoàn chỉnh + Biên bản nghiệm thu. | Chưa thực hiện |
