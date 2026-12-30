"""Router API Nhập/Xuất Biểu mẫu Excel Công trình (Giai đoạn 3)."""

from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import AuditLog, Project
from app.schemas import ExcelImportResultOut, ImportValidationOut
from app.services.excel_service import (
    build_template_workbook_bytes,
    export_project_excel,
    import_progress_excel,
)
from app.services.report_exporter import export_project_docx, export_project_pdf

router = APIRouter(prefix="/api", tags=["Nhập / Xuất Báo cáo"])

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MEDIA_TYPE = "application/pdf"


@router.get(
    "/templates/excel",
    summary="Tải biểu mẫu Excel chuẩn nhập tiến độ công trình (.xlsx)",
)
def download_excel_template(
    project_code: str = Query(default="DA-GT-2026-01"),
) -> Response:
    content = build_template_workbook_bytes(project_code=project_code)
    headers = {
        "Content-Disposition": 'attachment; filename="Mau_Nhap_TienDo_DuAn.xlsx"'
    }
    return Response(content=content, media_type=XLSX_MEDIA_TYPE, headers=headers)


@router.post(
    "/projects/{project_id}/import/excel",
    response_model=ExcelImportResultOut,
    summary="Import cập nhật tiến độ từ file Excel (.xlsx) có kiểm định cổng DQ01–DQ08",
)
async def upload_and_import_excel(
    project_id: int,
    file: UploadFile = File(...),
    dry_run: bool = Query(
        default=False,
        description="Nếu true: chỉ kiểm định chất lượng dữ liệu DQ01–DQ08, không ghi vào CSDL.",
    ),
    report_date: date | None = Query(default=None),
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ExcelImportResultOut:
    exists = db.query(Project.id).filter(Project.id == project_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    filename = file.filename or "upload.xlsx"
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="Chỉ chấp nhận tệp định dạng Excel chuẩn (.xlsx).",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Tệp tải lên rỗng.")

    try:
        res = import_progress_excel(
            db=db,
            project_id=project_id,
            file_bytes=raw_bytes,
            filename=filename,
            report_date=report_date,
            user_id=user_id,
            dry_run=dry_run,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ExcelImportResultOut(
        imported=res.imported,
        dry_run=res.dry_run,
        project_id=res.project_id,
        project_code=res.project_code,
        filename=res.filename,
        report_date=res.report_date,
        total_rows=res.total_rows,
        created_work_items=res.created_work_items,
        created_tasks=res.created_tasks,
        updated_tasks=res.updated_tasks,
        logs_created=res.logs_created,
        dq_report=ImportValidationOut(**res.dq_report.to_dict()),
    )


@router.get(
    "/projects/{project_id}/export/excel",
    summary="Xuất báo cáo tiến độ & chẩn đoán dự án ra Excel 3 sheet (.xlsx)",
)
def download_project_excel_report(
    project_id: int,
    as_of_date: date | None = Query(default=None),
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    eff_date = as_of_date or settings.default_as_of_date
    xlsx_bytes = export_project_excel(db=db, project_id=project_id, as_of_date=eff_date)

    db.add(
        AuditLog(
            user_id=user_id,
            action="EXPORT_EXCEL",
            target_type="PROJECT",
            target_id=project.id,
            detail_json=json.dumps(
                {"project_code": project.code, "as_of_date": eff_date.isoformat()},
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    fname = f"BaoCao_TienDo_{project.code}_{eff_date.isoformat()}.xlsx"
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'}
    return Response(content=xlsx_bytes, media_type=XLSX_MEDIA_TYPE, headers=headers)


@router.get(
    "/projects/{project_id}/export/docx",
    summary="Xuất báo cáo tiến độ, chẩn đoán & AI ra tệp Word (.docx)",
)
def download_project_docx_report(
    project_id: int,
    as_of_date: date | None = Query(default=None),
    ai_report_id: int | None = Query(default=None),
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    eff_date = as_of_date or settings.default_as_of_date
    try:
        docx_bytes = export_project_docx(
            db=db,
            project_id=project_id,
            as_of_date=eff_date,
            ai_report_id=ai_report_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.add(
        AuditLog(
            user_id=user_id,
            action="EXPORT_DOCX",
            target_type="PROJECT",
            target_id=project.id,
            detail_json=json.dumps(
                {
                    "project_code": project.code,
                    "as_of_date": eff_date.isoformat(),
                    "ai_report_id": ai_report_id,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    fname = f"BaoCao_TienDo_{project.code}_{eff_date.isoformat()}.docx"
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'}
    return Response(content=docx_bytes, media_type=DOCX_MEDIA_TYPE, headers=headers)


@router.get(
    "/projects/{project_id}/export/pdf",
    summary="Xuất báo cáo tiến độ, chẩn đoán & AI ra tệp PDF (.pdf) chuẩn Unicode tiếng Việt",
)
def download_project_pdf_report(
    project_id: int,
    as_of_date: date | None = Query(default=None),
    ai_report_id: int | None = Query(default=None),
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    eff_date = as_of_date or settings.default_as_of_date
    try:
        pdf_bytes = export_project_pdf(
            db=db,
            project_id=project_id,
            as_of_date=eff_date,
            ai_report_id=ai_report_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.add(
        AuditLog(
            user_id=user_id,
            action="EXPORT_PDF",
            target_type="PROJECT",
            target_id=project.id,
            detail_json=json.dumps(
                {
                    "project_code": project.code,
                    "as_of_date": eff_date.isoformat(),
                    "ai_report_id": ai_report_id,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    fname = f"BaoCao_TienDo_{project.code}_{eff_date.isoformat()}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'}
    return Response(content=pdf_bytes, media_type=PDF_MEDIA_TYPE, headers=headers)

