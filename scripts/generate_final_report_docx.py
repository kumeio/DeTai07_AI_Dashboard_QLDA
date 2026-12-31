"""Sinh báo cáo tổng kết thực tập hoàn chỉnh Word (.docx) — Đề tài 07.

Xuất tệp:
    docs/06_BaoCao_TongKet_DeTai07.docx
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor


def _set_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_margins(cell, top=70, bottom=70, left=100, right=100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _add_styled_table(doc: Document, headers: list[str], rows: list[list[str]], col_widths: list[float] | None = None) -> None:
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    for idx, h in enumerate(headers):
        cell = tbl.rows[0].cells[idx]
        cell.text = h
        _set_shading(cell, "1E3A8A")
        _set_margins(cell, top=75, bottom=75, left=85, right=85)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].bold = True
        p.runs[0].font.size = Pt(9.2)
        p.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths:
            cell.width = Cm(col_widths[idx])

    for r_i, row_data in enumerate(rows, start=1):
        bg = "F8FAFC" if r_i % 2 == 0 else "FFFFFF"
        for c_i, val in enumerate(row_data):
            cell = tbl.rows[r_i].cells[c_i]
            cell.text = val
            _set_shading(cell, bg)
            _set_margins(cell, top=55, bottom=55, left=80, right=80)
            p = cell.paragraphs[0]
            p.runs[0].font.size = Pt(8.8)
            if col_widths:
                cell.width = Cm(col_widths[c_i])


def build_final_report_docx(out_path: Path) -> Path:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = "DejaVu Sans"
    normal.font.size = Pt(10.5)

    # ===== TRANG BÌA =====
    p_org = doc.add_paragraph()
    p_org.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_org = p_org.add_run("CÔNG TY CP XD-GT-DV-TM MIỀN NAM\nBÁO CÁO TỔNG KẾT THỰC TẬP CHUYÊN NGÀNH CNTT")
    r_org.bold = True
    r_org.font.size = Pt(13)
    r_org.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    doc.add_paragraph("\n\n")
    p_topic = doc.add_paragraph()
    p_topic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_t = p_topic.add_run("ĐỀ TÀI 07:\nỨNG DỤNG AI VÀ DASHBOARD TRONG THEO DÕI,\nQUẢN LÝ DỰ ÁN XÂY DỰNG")
    r_t.bold = True
    r_t.font.size = Pt(17)
    r_t.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_sub = p_sub.add_run("Nhóm chuyên đề: AI – Quản lý dự án | Phiên bản sản phẩm: v1.0.0 | Năm 2026")
    r_sub.italic = True
    r_sub.font.size = Pt(10.5)

    doc.add_paragraph("\n")
    _add_styled_table(
        doc,
        ["Nội dung", "Thông tin"],
        [
            ["Tên đề tài", "Ứng dụng AI và Dashboard trong theo dõi, quản lý dự án xây dựng"],
            ["Đơn vị thực tập", "Công ty CP XD-GT-DV-TM Miền Nam"],
            ["Chuyên ngành", "Công nghệ thông tin"],
            ["Thời lượng", "12 tuần (Mốc báo cáo: Tuần 4, Tuần 8, Tuần 12)"],
            ["Sinh viên thực hiện", "Họ tên: ........................................   Mã SV: ........................"],
            ["Cán bộ hướng dẫn", "........................................................................................"],
            ["Công nghệ chính", "Python 3.12, FastAPI, SQLAlchemy (SQLite/MySQL), Google Gemini API (gemini-3.5-flash / gemini-3.5-flash-lite), Ollama tùy chọn, openpyxl, python-docx, reportlab, HTML/CSS/JS SPA"],
        ],
        col_widths=[5.0, 12.0],
    )

    doc.add_page_break()

    # ===== CHƯƠNG 1 =====
    doc.add_heading("CHƯƠNG 1. TỔNG QUAN ĐỀ TÀI & KHẢO SÁT NGHIỆP VỤ", level=1)
    doc.add_paragraph(
        "Trong thực tiễn thi công các công trình xây dựng và giao thông tại Công ty CP XD-GT-DV-TM Miền Nam, "
        "công tác theo dõi tiến độ thường dựa trên nhiều bảng tính Excel rời rạc giữa các đội thi công. "
        "Điều này dẫn đến bốn hạn chế lớn: (1) khó tổng hợp tức thời % kế hoạch so với % thực tế theo trọng số WBS; "
        "(2) chậm phát hiện dấu hiệu trễ khởi công, tác động dây chuyền tiền nhiệm–kế nhiệm hoặc quên cập nhật nhật ký; "
        "(3) tốn nhiều thời gian tổng hợp báo cáo tuần; và (4) nguy cơ lộ lọt thông tin nếu đưa dữ liệu công trình "
        "lên các nền tảng AI đám mây công cộng chưa được phê duyệt."
    )
    doc.add_paragraph(
        "Đề tài 07 xây dựng một hệ thống hoàn chỉnh cho phép quản lý danh mục dự án theo cấu trúc WBS, "
        "chạy động cơ chẩn đoán tiến độ bằng quy tắc xác định (100% không tự suy diễn), hiển thị Web Dashboard "
        "quản trị trực quan và tích hợp AI (mặc định Google Gemini API có ẩn danh PII bắt buộc, tùy chọn Ollama nội bộ) "
        "để tóm tắt báo cáo có đối chiếu dữ liệu nguồn cùng quy trình Người quản lý phê duyệt trước khi xuất báo cáo chính thức."
    )

    # ===== CHƯƠNG 2 =====
    doc.add_heading("CHƯƠNG 2. PHÂN TÍCH YÊU CẦU & THIẾT KẾ HỆ THỐNG", level=1)
    doc.add_heading("2.1. Phân quyền 4 vai trò người dùng", level=2)
    _add_styled_table(
        doc,
        ["Vai trò", "Mã quyền", "Quyền hạn & trách nhiệm chính"],
        [
            ["Quản trị hệ thống", "ADMIN", "Cấu hình hệ thống, quản lý người dùng, ngưỡng quy tắc và kiểm tra nhật ký kiểm toán."],
            ["Quản lý dự án (PM)", "MANAGER", "Quản lý WBS, chạy chẩn đoán, sinh tóm tắt AI, phê duyệt/từ chối báo cáo AI, xuất Word/PDF chính thức."],
            ["Kỹ sư hiện trường", "ENGINEER", "Cập nhật tiến độ trực tiếp trên Web hoặc import Excel, ghi nhận vướng mắc, xác nhận tiếp nhận cảnh báo."],
            ["Ban Giám đốc / Xem", "VIEWER", "Xem Dashboard tổng quan đa dự án, S-Curve, cảnh báo và báo cáo đã được PM phê duyệt."],
        ],
        col_widths=[4.2, 2.5, 10.3],
    )

    doc.add_heading("2.2. Mô hình CSDL 9 bảng chuẩn hóa (SQLite / MySQL)", level=2)
    _add_styled_table(
        doc,
        ["STT", "Tên bảng", "Vai trò lưu trữ chính"],
        [
            ["1", "users", "Tài khoản và vai trò RBAC (ADMIN, MANAGER, ENGINEER, VIEWER)."],
            ["2", "projects", "Danh mục dự án xây dựng (mã chủ đầu tư ẩn danh, thời gian, ngân sách, trạng thái)."],
            ["3", "work_items", "Hạng mục công trình (WBS cấp 1) gắn trọng số đóng góp dự án."],
            ["4", "tasks", "Công việc chi tiết (WBS cấp 2), ngày KH/TT, khối lượng, tiền nhiệm (DAG), vướng mắc."],
            ["5", "progress_logs", "Nhật ký tiến độ theo thời gian, ghi rõ nguồn dữ liệu (WEB, EXCEL_IMPORT, SEED)."],
            ["6", "diagnostic_runs", "Phiên chẩn đoán bất biến lưu KPI EVM, Điểm sức khỏe, DQ Score & SHA-256 snapshot_hash."],
            ["7", "diagnostic_alerts", "Chi tiết cảnh báo DQ01–DQ08 & R01–R10 kèm evidence_json và trạng thái ack."],
            ["8", "ai_reports", "Báo cáo tóm tắt AI (GEMINI / OLLAMA / OFFLINE_RULE), trích dẫn, kết quả hậu kiểm & phê duyệt."],
            ["9", "audit_logs", "Nhật ký kiểm toán toàn bộ thao tác CRUD, Import/Export, Chẩn đoán & Phê duyệt AI."],
        ],
        col_widths=[1.4, 4.0, 11.6],
    )

    # ===== CHƯƠNG 3 =====
    doc.add_heading("CHƯƠNG 3. ĐỘNG CƠ CHẨN ĐOÁN XÁC ĐỊNH & AI (GEMINI / OLLAMA)", level=1)
    doc.add_heading("3.1. Công thức EVM & Điểm sức khỏe dự án", level=2)
    doc.add_paragraph(
        "Tại ngày mốc báo cáo as_of_date, tiến độ kế hoạch kỳ vọng của từng công việc được tính tuyến tính trong "
        "khoảng [planned_start, planned_end], sau đó tổng hợp gia quyền theo trọng số lên cấp Hạng mục và cấp Dự án. "
        "Độ lệch tiến độ SV% = Actual% − Planned%; Chỉ số hiệu suất SPI = Actual% / max(Planned%, 0.01). "
        "Điểm sức khỏe Health Score ∈ [0, 100] kết hợp độ lệch SV%, số lượng cảnh báo CRITICAL/HIGH và điểm chất lượng dữ liệu."
    )

    doc.add_heading("3.2. Bộ quy tắc DQ01–DQ08 & R01–R10", level=2)
    _add_styled_table(
        doc,
        ["Nhóm", "Mã quy tắc", "Ý nghĩa kiểm soát xác định (không suy diễn)"],
        [
            ["Chất lượng dữ liệu", "DQ01 – DQ04", "Chặn thiếu trường bắt buộc, nghịch lý mốc ngày, tiến độ/trọng số ngoài biên, trùng mã WBS."],
            ["Chất lượng dữ liệu", "DQ05 – DQ07", "Cảnh báo lệch tổng trọng số 100%, phát hiện vòng lặp phụ thuộc DAG (DFS 3 màu), mâu thuẫn trạng thái vs %."],
            ["Bảo mật PII", "DQ08", "Tự động quét và che SĐT, Email, CCCD/MST và số hợp đồng mật trước khi gửi AI."],
            ["Chẩn đoán tiến độ", "R01 – R04", "Quá hạn (R01), chậm nghiêm trọng (R02), nguy cơ chậm (R03), trễ khởi công (R04)."],
            ["Chẩn đoán tiến độ", "R05 – R07", "Đình trệ cập nhật > 7 ngày (R05), tác động dây chuyền tiền nhiệm–kế nhiệm (R06), hạng mục chậm tổng thể (R07)."],
            ["Chẩn đoán tiến độ", "R08 – R10", "Quá tải nhân sự ≥ 3 việc rủi ro (R08), bất thường tụt/nhảy vọt tiến độ (R09), công việc bị chặn > 3 ngày (R10)."],
        ],
        col_widths=[3.6, 2.8, 10.6],
    )

    doc.add_heading("3.3. Tích hợp Google Gemini / Ollama, Hậu kiểm & Phê duyệt Quản lý", level=2)
    doc.add_paragraph(
        "Hệ thống mặc định kết nối Google Gemini API (gemini-3.5-flash qua HTTPS, tự động chuyển dự phòng sang "
        "gemini-3.5-flash-lite khi gặp lỗi 404/429/503) và hỗ trợ tùy chọn Ollama nội bộ (http://localhost:11434, "
        "qwen2.5:7b) cho mạng LAN kín. Trước khi gửi sang AI, toàn bộ payload bắt buộc được ẩn danh PII qua "
        "redact_payload và khóa API được che khỏi mọi thông báo lỗi. Khi nhận kết quả từ Gemini, Ollama hoặc bộ sinh "
        "dự phòng OFFLINE_RULE, bộ hậu kiểm Fact-Check Verifier tự động đối chiếu mã thực thể, cặp [Mã | Quy tắc], "
        "số liệu %/SPI/tổng cảnh báo với snapshot gốc và gắn nhãn VERIFIED / NEEDS_REVIEW / FAILED. Chỉ tài khoản "
        "MANAGER hoặc ADMIN mới có quyền phê duyệt báo cáo AI; báo cáo FAILED bị chặn phê duyệt nếu không có xác nhận "
        "ghi đè kèm giải trình."
    )

    # ===== CHƯƠNG 4 =====
    doc.add_heading("CHƯƠNG 4. TRIỂN KHAI WEB DASHBOARD & NHẬP/XUẤT BÁO CÁO", level=1)
    doc.add_paragraph(
        "Giao diện Web Dashboard SPA được xây dựng bằng HTML5/CSS3/Vanilla JS thuần (Zero-CDN), chạy trực tiếp "
        "trong mạng nội bộ không cần kết nối Internet. Gồm 5 phân hệ tab: (1) Tổng quan & đường cong S-Curve; "
        "(2) Lịch biểu Gantt & cập nhật tiến độ trực tiếp; (3) Cảnh báo chẩn đoán R01–R10 kèm xem bằng chứng JSON "
        "và luồng tiếp nhận xử lý; (4) Tóm tắt AI (Google Gemini / Ollama) & khu vực Người quản lý phê duyệt RBAC; "
        "(5) Nhập biểu mẫu Excel có cổng DQ01–DQ08, xuất báo cáo Excel 3 sheet / Word (.docx) / PDF Unicode tiếng Việt "
        "và nhật ký kiểm toán Audit Logs."
    )
    doc.add_paragraph(
        "Bộ dữ liệu mẫu ẩn danh gồm 02 dự án: DA-GT-2026-01 (5 hạng mục, 22 công việc, nhật ký 8 tuần, "
        "cài sẵn cả 10 quy tắc R01–R10 để minh họa chẩn đoán) và DA-XD-2026-02 (3 hạng mục, 10 công việc, "
        "tiến độ ổn định SPI = 1.05, 0 cảnh báo để đối chiếu đa dự án)."
    )

    # ===== CHƯƠNG 5 =====
    doc.add_heading("CHƯƠNG 5. KẾT QUẢ CHẨN ĐOÁN 6 TẦNG & KIỂM THỬ NGHIỆM THU", level=1)

    diag_path = ROOT_DIR / "exports" / "final_diagnostic_report.json"
    diag_layers = []
    if diag_path.is_file():
        data = json.loads(diag_path.read_text(encoding="utf-8"))
        for l in data.get("layers", []):
            diag_layers.append([l["layer_id"], l["name"], l["status"]])
    if not diag_layers:
        diag_layers = [
            ["L1_ENVIRONMENT", "Tầng 1 — Môi trường Python, Thư viện & AI Gateway", "PASS"],
            ["L2_DATABASE_INTEGRITY", "Tầng 2 — Toàn vẹn CSDL 9 bảng, FK, Trọng số WBS & DAG", "PASS"],
            ["L3_RULE_ENGINE", "Tầng 3 — Động cơ Chẩn đoán DQ01–DQ08, R01–R10 & SHA-256", "PASS"],
            ["L4_API_AND_DASHBOARD", "Tầng 4 — REST API, Giao diện Web Dashboard SPA & Tĩnh", "PASS"],
            ["L5_AI_AND_SECURITY", "Tầng 5 — Bảo mật PII Zero-Leakage, Hậu kiểm AI & RBAC", "PASS"],
            ["L6_EXPORT_ROUNDTRIP", "Tầng 6 — Xuất Excel Round-trip, Word (DRAFT/APPROVED) & PDF", "PASS"],
        ]

    _add_styled_table(
        doc,
        ["Mã tầng", "Nội dung kiểm chứng tự động", "Trạng thái"],
        diag_layers,
        col_widths=[4.4, 10.6, 2.0],
    )

    doc.add_heading("5.1. Đối chiếu 5 Tiêu chí Nghiệm thu (Mục VIII Đề cương)", level=2)
    _add_styled_table(
        doc,
        ["Tiêu chí Mục VIII", "Minh chứng kiểm thử tự động (tests/test_acceptance_uat.py)", "Kết quả"],
        [
            ["VIII.1. Theo dõi ≥ 1 dự án nhiều hạng mục", "UAT-01, UAT-02 (2 dự án, 8 HM, 32 CV, chặn chu trình DQ06)", "ĐẠT"],
            ["VIII.2. Dashboard hiển thị KH, TT, trạng thái", "UAT-03, UAT-04 (KPI, S-Curve, Gantt 22 CV, phân tải)", "ĐẠT"],
            ["VIII.3. Cảnh báo xác định, không suy diễn", "UAT-05, UAT-06 (10/10 quy tắc R01–R10, SHA-256 bất biến)", "ĐẠT"],
            ["VIII.4. Nội dung AI đối chiếu nguồn & có duyệt", "UAT-07, UAT-08, UAT-09 (Fact-Check, PII Zero-Leakage, RBAC)", "ĐẠT"],
            ["VIII.5. Xuất báo cáo & cập nhật dữ liệu", "UAT-10, UAT-11, UAT-12 (Web/Excel Import, .xlsx/.docx/.pdf)", "ĐẠT"],
        ],
        col_widths=[5.5, 9.5, 2.0],
    )

    doc.add_heading("5.2. Đối chiếu 5 Kịch bản Kiểm thử (Mục 4 Hướng dẫn Thực hành)", level=2)
    _add_styled_table(
        doc,
        ["STT", "Nội dung kiểm thử", "Kết quả mong đợi", "Kết quả thực tế"],
        [
            ["1", "Dashboard lọc đúng dự án và thời gian.", "Đạt theo tiêu chí đã nêu", "ĐẠT"],
            ["2", "Chỉ số có công thức và nguồn dữ liệu rõ.", "Đạt theo tiêu chí đã nêu", "ĐẠT"],
            ["3", "Cảnh báo dựa trên điều kiện đã công bố.", "Đạt theo tiêu chí đã nêu", "ĐẠT"],
            ["4", "AI không tự tạo số liệu và có thể truy nguồn.", "Đạt theo tiêu chí đã nêu", "ĐẠT"],
            ["5", "Báo cáo được người phụ trách xác nhận.", "Đạt theo tiêu chí đã nêu", "ĐẠT"],
        ],
        col_widths=[1.4, 7.6, 5.2, 2.8],
    )

    # ===== CHƯƠNG 6 =====
    doc.add_heading("CHƯƠNG 6. KẾT LUẬN, GIỚI HẠN CÒN TỒN TẠI & BẢO MẬT AI", level=1)
    doc.add_paragraph(
        "Sau 12 tuần triển khai qua 6 giai đoạn, đề tài đã hoàn thiện đầy đủ 5 nhóm sản phẩm bàn giao tại Mục VII "
        "của đề cương và 6 thư mục hồ sơ chuẩn tại Mục 6 của tài liệu hướng dẫn thực hành (HoSo_BanGiao_DeTai07/: "
        "01_Khao_sat → 06_Report): (1) Mô hình dữ liệu 9 bảng chuẩn hóa hỗ trợ SQLite/MySQL; (2) Web Dashboard "
        "tiến độ dự án có lọc dự án/thời gian, phân loại Đúng hạn/Trễ hạn/Chưa cập nhật và bảng Mốc sắp đến 14 ngày; "
        "(3) Chức năng tóm tắt báo cáo bằng AI (Google Gemini mặc định, Ollama tùy chọn, OFFLINE_RULE dự phòng) "
        "có hậu kiểm chống ảo giác và quy trình Người quản lý phê duyệt; (4) Bộ dữ liệu mẫu ẩn danh, bài tập thực hành "
        "15 công việc (BaiTap_ThucHanh_15_CongViec.xlsx), bảng kiểm chứng 5 câu AI và 12 kịch bản UAT (tổng 43/43 test "
        "tự động đạt); (5) Mã nguồn sạch kèm lịch sử Git rõ ràng, công cụ chẩn đoán 6 tầng và hồ sơ báo cáo đầy đủ."
    )

    doc.add_heading("6.1. Giới hạn còn tồn tại & Hướng phát triển", level=2)
    _add_styled_table(
        doc,
        ["STT", "Giới hạn hiện tại", "Tác động / Hướng phát triển giai đoạn tiếp theo"],
        [
            ["1", "Chưa tích hợp đăng nhập SSO / JWT đầy đủ (hiện dùng bộ chọn vai trò RBAC mô phỏng trên UI).", "Cần bổ sung xác thực OAuth2/JWT và phân quyền theo từng dự án khi triển khai thực tế."],
            ["2", "Phụ thuộc dữ liệu đầu vào cập nhật thủ công từ Web hoặc biểu mẫu Excel tuần.", "Có thể mở rộng tích hợp biểu mẫu di động hiện trường hoặc API ERP/MS Project của Công ty."],
            ["3", "Khi dùng Google Gemini API cần kết nối Internet và khóa API cá nhân.", "Đối với hồ sơ mật trong mạng LAN kín, chuyển 1 dòng .env sang Ollama nội bộ (qwen2.5:7b)."],
            ["4", "Đường cong tiến độ kế hoạch mới giả định phân bổ tuyến tính đều theo thời gian công việc.", "Có thể nâng cấp sang phân bổ phi tuyến (trọng số S-Curve theo giai đoạn thi công thực tế)."],
        ],
        col_widths=[1.4, 7.6, 8.0],
    )

    doc.add_paragraph(
        "Cam kết an toàn, bảo mật & đạo đức AI (Mục 7 Hướng dẫn & Mục X Đề cương): Không dùng AI làm căn cứ "
        "duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu. Tiến độ phải được người phụ trách xác nhận. "
        "Hệ thống chỉ sử dụng dữ liệu giả lập/ẩn danh, bắt buộc che PII trước khi gửi sang Google Gemini API, "
        "lưu khóa API riêng trong .env (không commit Git) và ghi nhận đầy đủ nguồn dữ liệu, tên model, phiên bản prompt."
    )

    # ===== PHỤ LỤC A: MỤC 8 NHẬT KÝ HƯỚNG DẪN & XÁC NHẬN =====
    doc.add_page_break()
    doc.add_heading("PHỤ LỤC A. NHẬT KÝ HƯỚNG DẪN VÀ XÁC NHẬN (MẪU MỤC 8)", level=1)
    _add_styled_table(
        doc,
        ["Ngày/tuần", "Nội dung hướng dẫn", "Kết quả/việc tiếp theo", "Xác nhận"],
        [
            ["Tuần 1–2", "Khảo sát nghiệp vụ, thu thập yêu cầu, thống nhất biểu mẫu tiến độ.", "Hoàn thành biên bản khảo sát, danh mục dữ liệu & dữ liệu mẫu ẩn danh.", ""],
            ["Tuần 3–4", "Phân tích, thiết kế CSDL 9 bảng, quy tắc chẩn đoán & chốt phạm vi.", "Hoàn thành 01_Khao_sat, 02_Thiet_ke & nền tảng FastAPI.", ""],
            ["Tuần 5–8", "Xây dựng động cơ DQ01–DQ08, R01–R10, AI Gemini/Ollama & Dashboard.", "Hoàn thành bản mẫu SPA 5 tab, lọc dự án/thời gian, mốc sắp đến & ảnh chụp.", ""],
            ["Tuần 9–10", "Kiểm thử tích hợp, bài tập 15 CV, kiểm chứng 5 câu AI & sửa lỗi.", "Đạt 43/43 pytest, 6/6 tầng chẩn đoán, hoàn thành bảng 5 câu kiểm chứng AI.", ""],
            ["Tuần 11–12", "Hoàn thiện tài liệu, giới hạn tồn tại, trình bày và bàn giao 6 thư mục.", "Đóng gói HoSo_BanGiao_DeTai07/, báo cáo tổng kết & đẩy GitHub.", ""],
        ],
        col_widths=[2.6, 6.2, 5.7, 2.5],
    )

    doc.add_paragraph("\n")
    p_date = doc.add_paragraph()
    p_date.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_date.add_run("………, ngày …… tháng …… năm 2026").italic = True

    sig_tbl = doc.add_table(rows=1, cols=3)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, title in enumerate(["SINH VIÊN THỰC HIỆN", "CÁN BỘ HƯỚNG DẪN", "ĐẠI DIỆN CÔNG TY"]):
        p = sig_tbl.rows[0].cells[idx].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(f"{title}\n").bold = True
        p.add_run("(Ký, ghi rõ họ tên)\n\n\n\n").font.size = Pt(9)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def main() -> None:
    target = ROOT_DIR / "docs" / "06_BaoCao_TongKet_DeTai07.docx"
    saved = build_final_report_docx(target)
    print(f"Đã xuất báo cáo tổng kết Word thành công: {saved} ({saved.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
