"""Dịch vụ xuất báo cáo quản trị dự án sang Word (.docx) và PDF (.pdf) chuẩn tiếng Việt (Giai đoạn 5).

Tuân thủ Mục VIII.4 & Mục X đề cương:
- Khi báo cáo AI đã được Người quản lý phê duyệt (`APPROVED`): đóng dấu xác nhận chính thức,
  ghi rõ họ tên người duyệt, thời điểm phê duyệt và nhận xét chuyên môn.
- Khi báo cáo AI chưa được phê duyệt (`DRAFT` / chưa có AI) hoặc bị từ chối (`REJECTED`):
  gắn băng trạng thái cảnh báo rõ ràng và watermark chéo trên từng trang PDF
  ("BẢN NHÁP AI – CHƯA PHÊ DUYỆT").
"""

from __future__ import annotations

import html
import io
import json
from datetime import date
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm as rl_cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import AIReport, DiagnosticRun, User
from app.services.ai_service import DISCLAIMER_MD
from app.services.rule_engine import evaluate_project_diagnostics, load_project_for_diagnostics

DRAFT_WATERMARK_TEXT = "BẢN NHÁP AI – CHƯA PHÊ DUYỆT"
APPROVED_STAMP_TEXT = "ĐÃ PHÊ DUYỆT CHÍNH THỨC (APPROVED)"
REJECTED_STAMP_TEXT = "BÁO CÁO AI ĐÃ BỊ TỪ CHỐI (REJECTED) — KHÔNG DÙNG BAN HÀNH"

_VIET_FONT_REGISTERED = False
_VIET_FONT_NAME = "VietSans"
_VIET_FONT_BOLD = "VietSans-Bold"

_FONT_CANDIDATES: list[tuple[str, str]] = [
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ),
]


def _ensure_vietnamese_pdf_fonts() -> None:
    """Đăng ký font TrueType Unicode tiếng Việt cho ReportLab (chỉ chạy 1 lần)."""
    global _VIET_FONT_REGISTERED
    if _VIET_FONT_REGISTERED:
        return

    for normal_path, bold_path in _FONT_CANDIDATES:
        if Path(normal_path).is_file() and Path(bold_path).is_file():
            pdfmetrics.registerFont(TTFont(_VIET_FONT_NAME, normal_path))
            pdfmetrics.registerFont(TTFont(_VIET_FONT_BOLD, bold_path))
            pdfmetrics.registerFontFamily(
                _VIET_FONT_NAME,
                normal=_VIET_FONT_NAME,
                bold=_VIET_FONT_BOLD,
                italic=_VIET_FONT_NAME,
                boldItalic=_VIET_FONT_BOLD,
            )
            _VIET_FONT_REGISTERED = True
            return

    raise RuntimeError(
        "Không tìm thấy font TrueType Unicode hỗ trợ tiếng Việt (DejaVuSans hoặc LiberationSans)."
    )


def _strip_md_inline(text: str) -> str:
    return (
        text.replace("**", "")
        .replace("*", "")
        .replace("`", "")
        .replace("### ", "")
        .replace("#### ", "")
        .lstrip("> ")
        .strip()
    )


def _safe_json_list(raw: str | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except json.JSONDecodeError:
        return []


def collect_export_context(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
    ai_report_id: int | None = None,
) -> dict[str, Any]:
    """Thu thập toàn bộ dữ liệu dự án, chẩn đoán và trạng thái phê duyệt AI để xuất Word/PDF."""
    project = load_project_for_diagnostics(db, project_id)
    if not project:
        raise LookupError(f"Không tìm thấy dự án ID={project_id}.")

    eff_date = as_of_date or settings.default_as_of_date
    ev = evaluate_project_diagnostics(project=project, as_of_date=eff_date)

    ai_report: AIReport | None = None
    if ai_report_id is not None:
        ai_report = (
            db.query(AIReport)
            .options(selectinload(AIReport.run))
            .filter(AIReport.id == ai_report_id)
            .first()
        )
        if not ai_report:
            raise LookupError(f"Không tìm thấy báo cáo AI ID={ai_report_id}.")
        if ai_report.run.project_id != project_id:
            raise ValueError(
                f"Báo cáo AI ID={ai_report_id} không thuộc dự án ID={project_id}."
            )
    else:
        # Ưu tiên bản AI mới nhất đã APPROVED; nếu chưa có thì lấy bản AI mới nhất
        ai_report = (
            db.query(AIReport)
            .join(DiagnosticRun, AIReport.run_id == DiagnosticRun.id)
            .options(selectinload(AIReport.run))
            .filter(
                DiagnosticRun.project_id == project_id,
                AIReport.approval_status == "APPROVED",
            )
            .order_by(AIReport.id.desc())
            .first()
        )
        if not ai_report:
            ai_report = (
                db.query(AIReport)
                .join(DiagnosticRun, AIReport.run_id == DiagnosticRun.id)
                .options(selectinload(AIReport.run))
                .filter(DiagnosticRun.project_id == project_id)
                .order_by(AIReport.id.desc())
                .first()
            )

    approver_name = "Chưa phê duyệt"
    approved_at_str = "—"
    if ai_report and ai_report.approved_by is not None:
        row = db.query(User.full_name).filter(User.id == ai_report.approved_by).first()
        if row:
            approver_name = row[0]
    if ai_report and ai_report.approved_at is not None:
        approved_at_str = ai_report.approved_at.strftime("%Y-%m-%d %H:%M UTC")

    if ai_report and ai_report.approval_status == "APPROVED":
        is_approved = True
        stamp_label = APPROVED_STAMP_TEXT
    elif ai_report and ai_report.approval_status == "REJECTED":
        is_approved = False
        stamp_label = REJECTED_STAMP_TEXT
    else:
        is_approved = False
        stamp_label = f"{DRAFT_WATERMARK_TEXT} (DRAFT)"

    return {
        "project": project,
        "as_of_date": eff_date,
        "evaluation": ev,
        "ai_report": ai_report,
        "is_approved": is_approved,
        "stamp_label": stamp_label,
        "approver_name": approver_name,
        "approved_at_str": approved_at_str,
        "attention_points": _safe_json_list(ai_report.attention_points_json) if ai_report else [],
        "citations": _safe_json_list(ai_report.citations_json) if ai_report else [],
    }


def _set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=80, bottom=80, left=110, right=110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _style_docx_table_header(row, bg_hex: str = "1E3A8A") -> None:
    for cell in row.cells:
        _set_cell_shading(cell, bg_hex)
        _set_cell_margins(cell)
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.bold = True
                run.font.size = Pt(9.5)
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


def export_project_docx(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
    ai_report_id: int | None = None,
) -> bytes:
    """Xuất báo cáo tiến độ, chẩn đoán & tóm tắt AI ra tệp Word (.docx)."""
    ctx = collect_export_context(db, project_id, as_of_date, ai_report_id)
    project = ctx["project"]
    ev = ctx["evaluation"]
    ai_report: AIReport | None = ctx["ai_report"]
    is_approved: bool = ctx["is_approved"]

    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(1.8)
        section.bottom_margin = Cm(1.8)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "DejaVu Sans"
    normal_style.font.size = Pt(10)

    # Tiêu đề quốc hiệu / công ty
    org_p = doc.add_paragraph()
    org_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_org = org_p.add_run("CÔNG TY CP XD-GT-DV-TM MIỀN NAM")
    r_org.bold = True
    r_org.font.size = Pt(12)
    r_org.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_title = title_p.add_run("BÁO CÁO TIẾN ĐỘ & CHẨN ĐOÁN DỰ ÁN XÂY DỰNG")
    r_title.bold = True
    r_title.font.size = Pt(15)
    r_title.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_p.add_run(
        f"Dự án: {project.code} — {project.name} | Ngày mốc báo cáo: {ctx['as_of_date'].isoformat()}"
    ).font.size = Pt(9.5)

    # Khung dấu phê duyệt quản trị (APPROVED vs DRAFT/REJECTED)
    stamp_tbl = doc.add_table(rows=1, cols=1)
    stamp_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sc = stamp_tbl.cell(0, 0)
    if is_approved:
        _set_cell_shading(sc, "DCFCE7")
        text_rgb = RGBColor(0x06, 0x5F, 0x46)
    elif ai_report and ai_report.approval_status == "REJECTED":
        _set_cell_shading(sc, "FEE2E2")
        text_rgb = RGBColor(0x99, 0x1B, 0x1B)
    else:
        _set_cell_shading(sc, "FEF3C7")
        text_rgb = RGBColor(0x92, 0x40, 0x0E)
    _set_cell_margins(sc, top=110, bottom=110, left=160, right=160)
    sp = sc.paragraphs[0]
    sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_st = sp.add_run(f"TRẠNG THÁI BÁO CÁO AI: {ctx['stamp_label']}")
    r_st.bold = True
    r_st.font.size = Pt(10.5)
    r_st.font.color.rgb = text_rgb

    if is_approved and ai_report:
        sp2 = sc.add_paragraph()
        sp2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_meta = sp2.add_run(
            f"Người duyệt: {ctx['approver_name']} | Thời điểm: {ctx['approved_at_str']} | "
            f"Nhận xét: {ai_report.manager_comment or 'Đồng ý thông qua.'}"
        )
        r_meta.font.size = Pt(9)
        r_meta.font.color.rgb = text_rgb

    doc.add_paragraph("")

    # Phần I: Thông tin chung & Chỉ số KPI EVM
    doc.add_heading("I. Thông tin chung & Chỉ số tiến độ (EVM)", level=2)
    kpi_rows = [
        ("Mã dự án", project.code, "Ngày mốc báo cáo", ctx["as_of_date"].isoformat()),
        ("Địa điểm", project.location, "Mã chủ đầu tư (ẩn danh)", project.client_code),
        ("Tiến độ Kế hoạch", f"{ev.planned_pct:.2f}%", "Tiến độ Thực tế", f"{ev.actual_pct:.2f}%"),
        ("Độ lệch tiến độ (SV)", f"{ev.schedule_variance_pct:+.2f}%", "Chỉ số SPI", f"{ev.spi:.2f}"),
        (
            "Điểm sức khỏe dự án",
            f"{ev.health_score:.2f}/100 ({ev.health_status})",
            "Điểm chất lượng dữ liệu",
            f"{ev.data_quality_score:.2f}/100",
        ),
        (
            "Tổng số cảnh báo",
            f"{len(ev.alerts)}",
            "Phân loại mức độ",
            f"CRITICAL={ev.critical_count}, HIGH={ev.high_count}, MEDIUM={ev.medium_count}",
        ),
    ]
    kpi_tbl = doc.add_table(rows=len(kpi_rows), cols=4)
    kpi_tbl.style = "Table Grid"
    for r_idx, (k1, v1, k2, v2) in enumerate(kpi_rows):
        cells = kpi_tbl.rows[r_idx].cells
        vals = [k1, v1, k2, v2]
        for c_idx, txt in enumerate(vals):
            cells[c_idx].text = txt
            _set_cell_margins(cells[c_idx], top=60, bottom=60, left=90, right=90)
            if c_idx in (0, 2):
                _set_cell_shading(cells[c_idx], "F1F5F9")
                cells[c_idx].paragraphs[0].runs[0].bold = True
            cells[c_idx].paragraphs[0].runs[0].font.size = Pt(9)

    doc.add_paragraph("")

    # Phần II: Tiến độ theo Hạng mục (WBS cấp 1)
    doc.add_heading("II. Tổng hợp tiến độ theo Hạng mục (WBS cấp 1)", level=2)
    wi_headers = ["Mã HM", "Tên hạng mục", "Trọng số", "KH (%)", "TT (%)", "SV (%)", "SPI"]
    wi_tbl = doc.add_table(rows=1 + len(ev.work_item_metrics), cols=len(wi_headers))
    wi_tbl.style = "Table Grid"
    for c_idx, h in enumerate(wi_headers):
        wi_tbl.rows[0].cells[c_idx].text = h
    _style_docx_table_header(wi_tbl.rows[0])

    for r_idx, wim in enumerate(ev.work_item_metrics, start=1):
        row_vals = [
            wim.code,
            wim.name,
            f"{wim.weight_pct:.1f}%",
            f"{wim.planned_pct:.2f}%",
            f"{wim.actual_pct:.2f}%",
            f"{wim.sv_pct:+.2f}%",
            f"{wim.spi:.2f}",
        ]
        for c_idx, v in enumerate(row_vals):
            cell = wi_tbl.rows[r_idx].cells[c_idx]
            cell.text = v
            _set_cell_margins(cell, top=55, bottom=55, left=80, right=80)
            cell.paragraphs[0].runs[0].font.size = Pt(9)

    doc.add_paragraph("")

    # Phần III: Cảnh báo chẩn đoán xác định (R01–R10 / DQ01–DQ08)
    doc.add_heading("III. Danh sách cảnh báo chẩn đoán xác định (Không tự suy diễn)", level=2)
    if ev.alerts:
        al_headers = ["Mã QT", "Mức độ", "Đối tượng", "Thực tế / Ngưỡng", "Nội dung & Khuyến nghị"]
        al_tbl = doc.add_table(rows=1 + len(ev.alerts), cols=len(al_headers))
        al_tbl.style = "Table Grid"
        for c_idx, h in enumerate(al_headers):
            al_tbl.rows[0].cells[c_idx].text = h
        _style_docx_table_header(al_tbl.rows[0])

        sev_bg = {"CRITICAL": "FEE2E2", "HIGH": "FFEDD5", "MEDIUM": "FEF9C3"}
        for r_idx, a in enumerate(ev.alerts, start=1):
            row_vals = [
                a.rule_code,
                a.severity,
                a.entity_code,
                f"Thực tế: {a.actual_value}\nNgưỡng: {a.threshold_value}",
                f"{a.message}\n→ Khuyến nghị: {a.recommendation}",
            ]
            for c_idx, v in enumerate(row_vals):
                cell = al_tbl.rows[r_idx].cells[c_idx]
                cell.text = v
                _set_cell_margins(cell, top=50, bottom=50, left=70, right=70)
                if c_idx == 1 and a.severity in sev_bg:
                    _set_cell_shading(cell, sev_bg[a.severity])
                cell.paragraphs[0].runs[0].font.size = Pt(8.5)
    else:
        doc.add_paragraph(
            "Không ghi nhận cảnh báo chậm tiến độ hay bất thường dữ liệu tại ngày mốc báo cáo."
        )

    doc.add_paragraph("")

    # Phần IV: Tóm tắt điều hành có AI hỗ trợ & Ký duyệt
    doc.add_heading("IV. Tóm tắt báo cáo có AI hỗ trợ & Đối chiếu nguồn", level=2)
    if ai_report:
        meta_p = doc.add_paragraph()
        r_m = meta_p.add_run(
            f"Nguồn AI: {ai_report.provider} | Model: {ai_report.model_name} | "
            f"Phiên bản prompt: {ai_report.prompt_version} | "
            f"Hậu kiểm số liệu: {ai_report.fact_check_status} | "
            f"Mẫu PII đã ẩn danh: {ai_report.redaction_count}"
        )
        r_m.italic = True
        r_m.font.size = Pt(9)

        for raw_line in ai_report.summary_md.splitlines():
            clean = _strip_md_inline(raw_line)
            if clean:
                p = doc.add_paragraph(clean)
                p.paragraph_format.space_after = Pt(3)
                for r in p.runs:
                    r.font.size = Pt(9.5)

        if ctx["citations"]:
            doc.add_paragraph("Bảng trích dẫn dữ liệu nguồn đối chiếu:").runs[0].bold = True
            cit_headers = ["Loại", "Mã nguồn", "Quy tắc", "Bằng chứng số liệu"]
            cit_tbl = doc.add_table(rows=1 + len(ctx["citations"]), cols=4)
            cit_tbl.style = "Table Grid"
            for c_idx, h in enumerate(cit_headers):
                cit_tbl.rows[0].cells[c_idx].text = h
            _style_docx_table_header(cit_tbl.rows[0], bg_hex="334155")
            for r_idx, cit in enumerate(ctx["citations"], start=1):
                vals = [
                    str(cit.get("entity_type") or ""),
                    str(cit.get("entity_code") or ""),
                    str(cit.get("rule_code") or ""),
                    str(cit.get("metric_evidence") or ""),
                ]
                for c_idx, v in enumerate(vals):
                    cell = cit_tbl.rows[r_idx].cells[c_idx]
                    cell.text = v
                    _set_cell_margins(cell, top=45, bottom=45, left=70, right=70)
                    cell.paragraphs[0].runs[0].font.size = Pt(8.5)
    else:
        doc.add_paragraph(
            f"{DRAFT_WATERMARK_TEXT}: Dự án chưa có bản tóm tắt AI nào. Vui lòng sinh tóm tắt AI "
            "và trình Người quản lý phê duyệt trước khi ban hành chính thức."
        )
        doc.add_paragraph(_strip_md_inline(DISCLAIMER_MD)).runs[0].italic = True

    doc.add_paragraph("")

    # Khung chữ ký 2 cột
    sig_tbl = doc.add_table(rows=1, cols=2)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    left_c, right_c = sig_tbl.rows[0].cells
    lp = left_c.paragraphs[0]
    lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    lp.add_run("NGƯỜI LẬP BÁO CÁO\n").bold = True
    lp.add_run("(Ký, ghi rõ họ tên)\n\n\nHệ thống QLDA – Đề tài 07").font.size = Pt(9)

    rp = right_c.paragraphs[0]
    rp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rp.add_run("NGƯỜI QUẢN LÝ PHÊ DUYỆT\n").bold = True
    sign_tail = (
        f"Đã xác nhận điện tử: {ctx['approver_name']}\n({ctx['approved_at_str']})"
        if is_approved
        else "(Chưa phê duyệt)"
    )
    rp.add_run(f"(Ký, ghi rõ họ tên)\n\n\n{sign_tail}").font.size = Pt(9)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def export_project_pdf(
    db: Session,
    project_id: int,
    as_of_date: date | None = None,
    ai_report_id: int | None = None,
) -> bytes:
    """Xuất báo cáo tiến độ, chẩn đoán & tóm tắt AI ra tệp PDF (.pdf) chuẩn Unicode tiếng Việt."""
    _ensure_vietnamese_pdf_fonts()
    ctx = collect_export_context(db, project_id, as_of_date, ai_report_id)
    project = ctx["project"]
    ev = ctx["evaluation"]
    ai_report: AIReport | None = ctx["ai_report"]
    is_approved: bool = ctx["is_approved"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.5 * rl_cm,
        rightMargin=1.5 * rl_cm,
        topMargin=2.0 * rl_cm,
        bottomMargin=1.8 * rl_cm,
        title=f"BaoCao_{project.code}_{ctx['as_of_date'].isoformat()}",
        author="Cong ty CP XD-GT-DV-TM Mien Nam - De Tai 07",
    )

    styles = getSampleStyleSheet()
    st_org = ParagraphStyle(
        "Org",
        parent=styles["Normal"],
        fontName=_VIET_FONT_BOLD,
        fontSize=10,
        textColor=colors.HexColor("#1E3A8A"),
        alignment=1,
        spaceAfter=4,
    )
    st_title = ParagraphStyle(
        "TitleVi",
        parent=styles["Normal"],
        fontName=_VIET_FONT_BOLD,
        fontSize=14,
        textColor=colors.HexColor("#0F172A"),
        alignment=1,
        spaceAfter=4,
    )
    st_sub = ParagraphStyle(
        "SubVi",
        parent=styles["Normal"],
        fontName=_VIET_FONT_NAME,
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        alignment=1,
        spaceAfter=10,
    )
    st_h2 = ParagraphStyle(
        "H2Vi",
        parent=styles["Normal"],
        fontName=_VIET_FONT_BOLD,
        fontSize=11,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10,
        spaceAfter=5,
    )
    st_body = ParagraphStyle(
        "BodyVi",
        parent=styles["Normal"],
        fontName=_VIET_FONT_NAME,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=3,
    )
    st_cell = ParagraphStyle(
        "CellVi",
        parent=styles["Normal"],
        fontName=_VIET_FONT_NAME,
        fontSize=7.8,
        leading=10.5,
        textColor=colors.HexColor("#0F172A"),
    )
    st_cell_bold = ParagraphStyle(
        "CellBoldVi",
        parent=st_cell,
        fontName=_VIET_FONT_BOLD,
    )
    st_cell_hdr = ParagraphStyle(
        "CellHdrVi",
        parent=st_cell_bold,
        textColor=colors.white,
        alignment=1,
    )

    def _p(val: Any, style: ParagraphStyle = st_cell) -> Paragraph:
        safe = html.escape(str(val)).replace("\n", "<br/>")
        return Paragraph(safe, style)

    def _decorate_page(canvas, _doc) -> None:
        page_w, page_h = A4
        canvas.saveState()
        # Header & Footer
        canvas.setFont(_VIET_FONT_NAME, 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(1.5 * rl_cm, page_h - 1.1 * rl_cm, "CÔNG TY CP XD-GT-DV-TM MIỀN NAM — ĐỀ TÀI 07")
        canvas.drawRightString(
            page_w - 1.5 * rl_cm,
            1.0 * rl_cm,
            f"Trang {canvas.getPageNumber()}",
        )
        canvas.drawString(
            1.5 * rl_cm,
            1.0 * rl_cm,
            f"Dự án: {project.code} | Ngày mốc: {ctx['as_of_date'].isoformat()}",
        )

        if not is_approved:
            canvas.saveState()
            canvas.translate(page_w / 2, page_h / 2)
            canvas.rotate(32)
            canvas.setFont(_VIET_FONT_BOLD, 30)
            canvas.setFillColor(colors.Color(0.75, 0.78, 0.82, alpha=0.35))
            canvas.drawCentredString(0, 0, DRAFT_WATERMARK_TEXT)
            canvas.restoreState()
        elif canvas.getPageNumber() == 1:
            canvas.setStrokeColor(colors.HexColor("#059669"))
            canvas.setLineWidth(1.2)
            canvas.rect(page_w - 6.8 * rl_cm, page_h - 1.55 * rl_cm, 5.3 * rl_cm, 0.7 * rl_cm)
            canvas.setFont(_VIET_FONT_BOLD, 7.5)
            canvas.setFillColor(colors.HexColor("#065F46"))
            canvas.drawCentredString(
                page_w - 4.15 * rl_cm,
                page_h - 1.32 * rl_cm,
                "ĐÃ PHÊ DUYỆT CHÍNH THỨC",
            )
        canvas.restoreState()

    story: list[Any] = [
        _p("CÔNG TY CP XD-GT-DV-TM MIỀN NAM", st_org),
        _p("BÁO CÁO TIẾN ĐỘ & CHẨN ĐOÁN DỰ ÁN XÂY DỰNG", st_title),
        _p(
            f"Dự án: {project.code} — {project.name} | Ngày mốc: {ctx['as_of_date'].isoformat()}",
            st_sub,
        ),
    ]

    # Banner trạng thái phê duyệt AI
    banner_bg = "#DCFCE7" if is_approved else (
        "#FEE2E2" if (ai_report and ai_report.approval_status == "REJECTED") else "#FEF3C7"
    )
    banner_fg = "#065F46" if is_approved else (
        "#991B1B" if (ai_report and ai_report.approval_status == "REJECTED") else "#92400E"
    )
    st_banner = ParagraphStyle(
        "BannerVi",
        parent=st_body,
        fontName=_VIET_FONT_BOLD,
        fontSize=9,
        textColor=colors.HexColor(banner_fg),
        alignment=1,
    )
    banner_text = f"TRẠNG THÁI BÁO CÁO AI: {ctx['stamp_label']}"
    if is_approved and ai_report:
        banner_text += (
            f" — Người duyệt: {ctx['approver_name']} ({ctx['approved_at_str']})"
        )
    banner_tbl = Table([[_p(banner_text, st_banner)]], colWidths=[18.0 * rl_cm])
    banner_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(banner_bg)),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor(banner_fg)),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(banner_tbl)
    story.append(Spacer(1, 8))

    # I. Thông tin chung & KPI
    story.append(_p("I. Thông tin chung & Chỉ số tiến độ (EVM)", st_h2))
    kpi_data = [
        [_p("Mã dự án", st_cell_bold), _p(project.code), _p("Địa điểm", st_cell_bold), _p(project.location)],
        [_p("Tiến độ Kế hoạch", st_cell_bold), _p(f"{ev.planned_pct:.2f}%"), _p("Tiến độ Thực tế", st_cell_bold), _p(f"{ev.actual_pct:.2f}%")],
        [_p("Độ lệch (SV)", st_cell_bold), _p(f"{ev.schedule_variance_pct:+.2f}%"), _p("Chỉ số SPI", st_cell_bold), _p(f"{ev.spi:.2f}")],
        [
            _p("Điểm sức khỏe", st_cell_bold),
            _p(f"{ev.health_score:.2f}/100 ({ev.health_status})"),
            _p("Chất lượng dữ liệu", st_cell_bold),
            _p(f"{ev.data_quality_score:.2f}/100"),
        ],
        [
            _p("Tổng cảnh báo", st_cell_bold),
            _p(len(ev.alerts)),
            _p("Phân loại", st_cell_bold),
            _p(f"CRIT={ev.critical_count}, HIGH={ev.high_count}, MED={ev.medium_count}"),
        ],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[3.3 * rl_cm, 5.7 * rl_cm, 3.3 * rl_cm, 5.7 * rl_cm])
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(kpi_tbl)

    # II. Hạng mục WBS cấp 1
    story.append(_p("II. Tiến độ theo Hạng mục (WBS cấp 1)", st_h2))
    wi_data = [
        [
            _p("Mã HM", st_cell_hdr),
            _p("Tên hạng mục", st_cell_hdr),
            _p("Trọng số", st_cell_hdr),
            _p("KH (%)", st_cell_hdr),
            _p("TT (%)", st_cell_hdr),
            _p("SV (%)", st_cell_hdr),
            _p("SPI", st_cell_hdr),
        ]
    ]
    for wim in ev.work_item_metrics:
        wi_data.append(
            [
                _p(wim.code, st_cell_bold),
                _p(wim.name),
                _p(f"{wim.weight_pct:.1f}%"),
                _p(f"{wim.planned_pct:.2f}%"),
                _p(f"{wim.actual_pct:.2f}%"),
                _p(f"{wim.sv_pct:+.2f}%"),
                _p(f"{wim.spi:.2f}"),
            ]
        )
    wi_tbl = Table(
        wi_data,
        colWidths=[1.8 * rl_cm, 7.6 * rl_cm, 1.8 * rl_cm, 1.8 * rl_cm, 1.8 * rl_cm, 1.8 * rl_cm, 1.4 * rl_cm],
        repeatRows=1,
    )
    wi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    story.append(wi_tbl)

    # III. Cảnh báo chẩn đoán xác định
    story.append(_p("III. Danh sách cảnh báo chẩn đoán xác định (R01–R10 / DQ01–DQ08)", st_h2))
    if ev.alerts:
        al_data = [
            [
                _p("QT", st_cell_hdr),
                _p("Mức", st_cell_hdr),
                _p("Đối tượng", st_cell_hdr),
                _p("Thực tế / Ngưỡng", st_cell_hdr),
                _p("Nội dung & Khuyến nghị", st_cell_hdr),
            ]
        ]
        for a in ev.alerts:
            al_data.append(
                [
                    _p(a.rule_code, st_cell_bold),
                    _p(a.severity),
                    _p(a.entity_code),
                    _p(f"{a.actual_value}\n(Ngưỡng: {a.threshold_value})"),
                    _p(f"{a.message}\n→ {a.recommendation}"),
                ]
            )
        al_tbl = Table(
            al_data,
            colWidths=[1.3 * rl_cm, 1.9 * rl_cm, 2.1 * rl_cm, 4.2 * rl_cm, 8.5 * rl_cm],
            repeatRows=1,
        )
        al_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(al_tbl)
    else:
        story.append(_p("Không phát sinh cảnh báo tại ngày mốc báo cáo.", st_body))

    # IV. Tóm tắt AI & Phê duyệt
    story.append(_p("IV. Tóm tắt điều hành có AI hỗ trợ & Đối chiếu nguồn", st_h2))
    if ai_report:
        story.append(
            _p(
                f"Nguồn AI: {ai_report.provider} | Model: {ai_report.model_name} | "
                f"Hậu kiểm: {ai_report.fact_check_status} | "
                f"PII đã ẩn danh: {ai_report.redaction_count}",
                st_cell_bold,
            )
        )
        story.append(Spacer(1, 3))
        for raw_line in ai_report.summary_md.splitlines():
            clean = _strip_md_inline(raw_line)
            if clean:
                story.append(_p(clean, st_body))
        if ctx["citations"]:
            story.append(Spacer(1, 4))
            cit_data = [
                [
                    _p("Loại", st_cell_hdr),
                    _p("Mã nguồn", st_cell_hdr),
                    _p("Quy tắc", st_cell_hdr),
                    _p("Bằng chứng số liệu", st_cell_hdr),
                ]
            ]
            for cit in ctx["citations"]:
                cit_data.append(
                    [
                        _p(cit.get("entity_type") or ""),
                        _p(cit.get("entity_code") or "", st_cell_bold),
                        _p(cit.get("rule_code") or ""),
                        _p(cit.get("metric_evidence") or ""),
                    ]
                )
            cit_tbl = Table(
                cit_data,
                colWidths=[2.3 * rl_cm, 2.5 * rl_cm, 2.0 * rl_cm, 11.2 * rl_cm],
                repeatRows=1,
            )
            cit_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                    ]
                )
            )
            story.append(cit_tbl)
    else:
        story.append(
            _p(
                f"{DRAFT_WATERMARK_TEXT}: Dự án chưa có bản tóm tắt AI nào được sinh.",
                st_body,
            )
        )
        story.append(_p(_strip_md_inline(DISCLAIMER_MD), st_body))

    story.append(Spacer(1, 16))
    sig_right = (
        f"NGƯỜI QUẢN LÝ PHÊ DUYỆT\n\n\n{ctx['approver_name']}\n({ctx['approved_at_str']})"
        if is_approved
        else "NGƯỜI QUẢN LÝ PHÊ DUYỆT\n(Chưa phê duyệt)\n\n\n..........................."
    )
    sig_tbl = Table(
        [
            [
                _p("NGƯỜI LẬP BÁO CÁO\n(Ký, ghi rõ họ tên)\n\n\nHệ thống QLDA – Đề tài 07", ParagraphStyle("SL", parent=st_cell_bold, alignment=1)),
                _p(sig_right, ParagraphStyle("SR", parent=st_cell_bold, alignment=1)),
            ]
        ],
        colWidths=[9.0 * rl_cm, 9.0 * rl_cm],
    )
    story.append(sig_tbl)

    doc.build(story, onFirstPage=_decorate_page, onLaterPages=_decorate_page)
    return buf.getvalue()
