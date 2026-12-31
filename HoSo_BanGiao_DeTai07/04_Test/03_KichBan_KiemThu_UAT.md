# 03. Kịch Bản Kiểm Thử & Ma Trận Nghiệm Thu (12 Kịch Bản UAT) — Đề Tài 07

- **Đề tài:** Ứng dụng AI và Dashboard trong theo dõi, quản lý dự án xây dựng
- **Đơn vị tiếp nhận:** Công ty CP XD-GT-DV-TM Miền Nam
- **Phiên bản phần mềm kiểm thử:** `v1.0.0`
- **Tệp kiểm thử tự động:** `tests/test_acceptance_uat.py`

---

## 1. Hướng dẫn chạy kiểm thử tự động
```bash
# Chạy riêng 12 kịch bản nghiệm thu UAT
.venv/bin/pytest tests/test_acceptance_uat.py -v

# Chạy toàn bộ bộ kiểm thử (43 test case đơn vị + tích hợp + UAT + bàn giao)
.venv/bin/pytest -v

# Chạy chẩn đoán tổng thể 6 tầng xuất báo cáo JSON
.venv/bin/python scripts/run_diagnostics.py --mode full --output exports/final_diagnostic_report.json
```

---

## 2.1. Bảng 5 kịch bản kiểm thử theo Mục 4 Tài liệu Hướng dẫn Thực hành

| STT | Nội dung kiểm thử | Kết quả mong đợi | Kết quả thực tế | Minh chứng tự động |
| :---: | :--- | :--- | :---: | :--- |
| **1** | Dashboard lọc đúng dự án và thời gian. | Đạt theo tiêu chí đã nêu | **ĐẠT** | `UAT-03`, `UAT-04`, `test_dashboard_returns_task_breakdown_and_upcoming_milestones` |
| **2** | Chỉ số có công thức và nguồn dữ liệu rõ. | Đạt theo tiêu chí đã nêu | **ĐẠT** | `UAT-03`, `UAT-05`, `test_evm_and_health_score_formulas` |
| **3** | Cảnh báo dựa trên điều kiện đã công bố. | Đạt theo tiêu chí đã nêu | **ĐẠT** | `UAT-05`, `UAT-06`, `test_project1_triggers_all_10_deterministic_rules` |
| **4** | AI không tự tạo số liệu và có thể truy nguồn. | Đạt theo tiêu chí đã nêu | **ĐẠT** | `UAT-07`, `UAT-08`, `test_gemini_mode_pii_zero_leakage_and_fact_check`, `docs/07_*.md` |
| **5** | Báo cáo được người phụ trách xác nhận. | Đạt theo tiêu chí đã nêu | **ĐẠT** | `UAT-09`, `UAT-12`, `test_section7_safety_disclaimer_present_in_ai_and_exports` |

---

## 2.2. Ma trận truy vết 12 Kịch bản UAT mở rộng theo Mục VIII & Mục X Đề cương

| Mã UAT | Tiêu chí Đề cương | Tên hàm kiểm thử (`tests/test_acceptance_uat.py`) | Dữ liệu & Thao tác kiểm chứng | Kết quả mong đợi |
| :---: | :---: | :--- | :--- | :--- |
| **UAT-01** | VIII.1 | `test_uat_01_multi_project_and_multi_wbs_hierarchy` | Gọi `GET /api/projects` & chi tiết `DA-GT-2026-01` | 02 dự án ẩn danh (`DA-GT-2026-01`: 5 HM / 22 CV; `DA-XD-2026-02`: 3 HM / 10 CV); tổng trọng số = 100%, đủ người phụ trách & thời hạn. |
| **UAT-02** | VIII.1 | `test_uat_02_create_wbs_and_block_cyclic_dependencies` | Tạo mới Dự án → HM → 2 CV `TU-01`, `TU-02`, sau đó gán ngược chu trình | Tạo thành công (`201`), gán vòng lặp `TU-01 -> TU-02 -> TU-01` bị chặn `HTTP 400 (DQ06)`. |
| **UAT-03** | VIII.2 | `test_uat_03_dashboard_kpis_planned_actual_sv_spi_health` | Gọi `GET /api/dashboard/portfolio?as_of_date=2026-04-20` | `DA-GT-2026-01`: KH `44.56%`, TT `33.22%`, SV `-11.34%`, SPI `0.75`, `CRITICAL`. `DA-XD-2026-02`: `GOOD`, SPI `> 1.0`. |
| **UAT-04** | VIII.2 | `test_uat_04_scurve_gantt_workload_and_zero_cdn_spa` | Gọi Dashboard chi tiết & tải `/`, `/static/*` | Điểm S-Curve tại `2026-04-20` khớp KPI, ngày tương lai có `actual_pct=None`; đủ 22 thanh Gantt; phát hiện quá tải `KS. Trần Quốc Bình`; `/` và 4 tệp tĩnh `HTTP 200`. |
| **UAT-05** | VIII.3 | `test_uat_05_deterministic_rules_r01_to_r10_with_evidence` | Chạy `POST /api/projects/{id}/diagnostics/run` | `DA-GT-2026-01` kích hoạt đủ **10/10 quy tắc `R01–R10`** (20 cảnh báo), mỗi cảnh báo có `evidence` nguồn đầy đủ. `DA-XD-2026-02`: 0 cảnh báo, `Health=100.0`. |
| **UAT-06** | VIII.3 | `test_uat_06_repeatability_hash_and_alert_ack_lifecycle` | Chạy chẩn đoán lặp 2 lần; gọi `PATCH /api/diagnostics/alerts/{id}/ack` | 2 lần chạy trả về **`snapshot_hash` SHA-256 giống hệt nhau**; cảnh báo chuyển `OPEN → ACKNOWLEDGED → RESOLVED` kèm 2 bản ghi `AuditLog`. |
| **UAT-07** | VIII.4 | `test_uat_07_ai_summary_grounded_citations_verified` | Gọi `POST /api/projects/{id}/ai-summary` | Trả bản nháp `DRAFT`, `fact_check_status=VERIFIED`, có `>= 6` trích dẫn `[Mã | Quy tắc]` và lưu ý tuân thủ Mục 7 & Mục X. |
| **UAT-08** | VIII.4 | `test_uat_08_fact_checker_catches_ai_hallucinations` | Giả lập AI bịa mã `T-99`, `[T-01 | R01]` và sai số `%`/`SPI` | Bộ hậu kiểm gắn `FAILED`, chỉ rõ `unknown_entities=["T-99"]`; chặn duyệt `APPROVED` (`HTTP 400`). |
| **UAT-09** | VIII.4 & X | `test_uat_09_pii_redaction_and_manager_rbac_approval` | Gài SĐT, Email, CCCD, Số HĐ vào ghi chú công việc; thử duyệt bằng 3 vai trò | 0 chuỗi PII lọt vào `input_snapshot` (`redaction_count >= 4`). `ENGINEER`/`VIEWER` bị chặn `HTTP 403`; `MANAGER` duyệt `APPROVED` (`HTTP 200`, ghi `AuditLog`). |
| **UAT-10** | VIII.5 | `test_uat_10_web_progress_update_provenance_and_live_refresh` | Gọi `POST /api/tasks/{T-06}/progress` nâng lên `100%` | Lưu `source_type="WEB"`, ghi `AuditLog`, và `actual_pct` toàn dự án trên Dashboard tăng ngay lập tức. |
| **UAT-11** | VIII.5 | `test_uat_11_excel_import_dq_gate_and_valid_upsert` | Upload `DuLieu_Loi_ChanDoan_DQ.xlsx` rồi `CapNhat_TienDo_HopLe.xlsx` | File lỗi bị chặn (`imported=False`), bắt đủ `DQ01–DQ08`. File hợp lệ cập nhật 3 công việc, gắn nguồn `EXCEL_IMPORT`. |
| **UAT-12** | VIII.4 & VIII.5 | `test_uat_12_export_excel_docx_pdf_with_governance_stamps` | Xuất `.xlsx`, `.docx` (trước/sau duyệt), `.pdf` | Excel 3 sheet re-import đạt `DQ=100`. Word khi `DRAFT` có nhãn `BẢN NHÁP AI – CHƯA PHÊ DUYỆT`, sau duyệt có dấu `ĐÃ PHÊ DUYỆT CHÍNH THỨC (APPROVED)`. PDF Unicode hợp lệ (`%PDF-1.` .. `%%EOF`). |

---

## 3. Bộ dữ liệu kiểm thử đi kèm
- `data/seed_data.py`: Khởi tạo 5 người dùng (4 vai trò), 2 dự án ẩn danh, 8 hạng mục, 32 công việc và 40 nhật ký tiến độ.
- `data/templates/Mau_Nhap_TienDo_DuAn.xlsx`: Biểu mẫu chuẩn 18 cột (2 sheet: `TienDo_CongTrinh`, `HuongDan`).
- `data/samples/BaiTap_ThucHanh_15_CongViec.xlsx`: Bài tập thực hành chuẩn 15 công việc (`BT-01` → `BT-15`, 3 sheet: `TienDo_CongTrinh`, `ThongKe_15_CongViec`, `HuongDan`).
- `data/samples/CapNhat_TienDo_HopLe.xlsx`: Bộ cập nhật tiến độ hợp lệ cho tuần tiếp theo (`2026-04-27`).
- `data/samples/DuLieu_Loi_ChanDoan_DQ.xlsx`: Bộ dữ liệu cố tình gài đủ 8 lỗi `DQ01–DQ08` để kiểm chứng cổng kiểm định đầu vào.
