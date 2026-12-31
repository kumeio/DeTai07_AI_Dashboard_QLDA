# Kết Quả Kiểm Thử Tự Động & Chẩn Đoán 6 Tầng (04_Test)

- **Tài liệu đối chiếu:** `03_KichBan_KiemThu_UAT.md` (5 kịch bản Mục 4 & 12 kịch bản UAT) và `07_BaiTap_ThucHanh_15CV_Va_KiemChung_5Cau_AI.md`.

- **Trạng thái chẩn đoán tổng thể 6 tầng:** **`PASS`** (`6/6 PASS`, `0 FAIL`).
- **Kiểm chứng AI trực tiếp:** `provider=GEMINI` | `model=gemini-3.5-flash-lite` | `fact_check=VERIFIED`.

| Mã tầng | Nội dung kiểm chứng | Trạng thái |
| :--- | :--- | :---: |
| `L1_ENVIRONMENT` | Tầng 1 — Môi trường Python, Thư viện, Quyền ghi & AI Gateway (Gemini/Ollama) | **PASS** |
| `L2_DATABASE_INTEGRITY` | Tầng 2 — Toàn vẹn CSDL 9 bảng, Seed Idempotent, FK, Trọng số WBS & DAG | **PASS** |
| `L3_RULE_ENGINE` | Tầng 3 — Động cơ Chẩn đoán Xác định (DQ01–DQ08, R01–R10 & SHA-256 Hash) | **PASS** |
| `L4_API_AND_DASHBOARD` | Tầng 4 — REST API, Giao diện Web Dashboard SPA & Tài nguyên tĩnh | **PASS** |
| `L5_AI_AND_SECURITY` | Tầng 5 — Bảo mật PII Zero-Leakage, Chống ảo giác AI & Phân quyền RBAC | **PASS** |
| `L6_EXPORT_ROUNDTRIP` | Tầng 6 — Xuất Báo cáo Excel Round-trip, Word (DRAFT/APPROVED) & PDF Unicode | **PASS** |

> **Kiểm toán bảo mật:** Không lưu hoặc in khóa `GEMINI_API_KEY` trong báo cáo kiểm thử và gói bàn giao.
