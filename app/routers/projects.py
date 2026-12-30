"""Router API Quản lý Danh mục Dự án, Hạng mục, Công việc, Nhật ký tiến độ & Kiểm toán (Giai đoạn 3)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import AuditLog, ProgressLog, Project, Task, WorkItem
from app.schemas import (
    AuditLogOut,
    ProgressLogOut,
    ProgressUpdateCreate,
    ProjectCreate,
    ProjectDetailOut,
    ProjectSummaryOut,
    ProjectUpdate,
    TaskCreate,
    TaskOut,
    TaskUpdate,
    WorkItemCreate,
    WorkItemOut,
    WorkItemUpdate,
)
from app.services.data_quality import detect_dependency_cycles

router = APIRouter(prefix="/api", tags=["Dự án & Tiến độ WBS"])


def _write_audit(
    db: Session,
    action: str,
    target_type: str,
    target_id: int | None,
    detail: dict,
    user_id: int | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail_json=json.dumps(detail, ensure_ascii=False),
        )
    )


def _check_project_task_dag(
    db: Session,
    project_id: int,
    subject_code: str,
    predecessor_task_id: int | None,
) -> None:
    """Đảm bảo công việc tiền nhiệm thuộc cùng dự án và không tạo chu trình (DQ06)."""
    if predecessor_task_id is None:
        return

    pred = (
        db.query(Task)
        .join(WorkItem, Task.work_item_id == WorkItem.id)
        .filter(Task.id == predecessor_task_id)
        .first()
    )
    if not pred:
        raise HTTPException(
            status_code=400,
            detail=f"Không tìm thấy công việc tiền nhiệm ID={predecessor_task_id}.",
        )
    pred_wi = db.query(WorkItem).filter(WorkItem.id == pred.work_item_id).one()
    if pred_wi.project_id != project_id:
        raise HTTPException(
            status_code=400,
            detail="Công việc tiền nhiệm phải thuộc cùng một dự án.",
        )
    if pred.code == subject_code:
        raise HTTPException(
            status_code=400,
            detail="Công việc không thể tự phụ thuộc vào chính nó (DQ06).",
        )

    project_tasks = (
        db.query(Task)
        .join(WorkItem, Task.work_item_id == WorkItem.id)
        .filter(WorkItem.project_id == project_id)
        .all()
    )
    id_to_code = {t.id: t.code for t in project_tasks}
    edges: dict[str, str | None] = {
        t.code: (id_to_code.get(t.predecessor_task_id) if t.predecessor_task_id else None)
        for t in project_tasks
    }
    edges[subject_code] = pred.code
    cycles = detect_dependency_cycles(edges)
    if cycles:
        cyc_str = " -> ".join(cycles[0])
        raise HTTPException(
            status_code=400,
            detail=f"Vi phạm quy tắc DQ06: Quan hệ phụ thuộc tạo vòng lặp ({cyc_str}).",
        )


# ==============================================================================
# 1. DỰ ÁN (PROJECTS)
# ==============================================================================


@router.get("/projects", response_model=list[ProjectSummaryOut])
def list_projects(db: Session = Depends(get_db)) -> list[ProjectSummaryOut]:
    """Liệt kê danh sách dự án kèm số lượng hạng mục và công việc."""
    projects = (
        db.query(Project)
        .options(selectinload(Project.work_items).selectinload(WorkItem.tasks))
        .order_by(Project.id)
        .all()
    )
    results: list[ProjectSummaryOut] = []
    for p in projects:
        task_total = sum(len(wi.tasks) for wi in p.work_items)
        results.append(
            ProjectSummaryOut(
                id=p.id,
                code=p.code,
                name=p.name,
                location=p.location,
                client_code=p.client_code,
                planned_start=p.planned_start,
                planned_end=p.planned_end,
                budget_vnd=p.budget_vnd,
                status=p.status,
                work_item_count=len(p.work_items),
                task_count=task_total,
            )
        )
    return results


@router.post("/projects", response_model=ProjectDetailOut, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> Project:
    """Tạo mới một dự án xây dựng."""
    if payload.planned_end < payload.planned_start:
        raise HTTPException(
            status_code=400,
            detail="Ngày kết thúc kế hoạch phải lớn hơn hoặc bằng ngày bắt đầu (DQ02).",
        )
    code = payload.code.strip().upper()
    if db.query(Project.id).filter(Project.code == code).first():
        raise HTTPException(status_code=409, detail=f"Mã dự án '{code}' đã tồn tại.")

    project = Project(
        code=code,
        name=payload.name.strip(),
        location=payload.location.strip(),
        client_code=payload.client_code.strip(),
        planned_start=payload.planned_start,
        planned_end=payload.planned_end,
        budget_vnd=payload.budget_vnd,
        status=payload.status,
        description=payload.description,
    )
    db.add(project)
    db.flush()
    _write_audit(
        db,
        action="CREATE_PROJECT",
        target_type="PROJECT",
        target_id=project.id,
        detail={"code": project.code, "name": project.name},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(project)
    return project


@router.get("/projects/{project_id}", response_model=ProjectDetailOut)
def get_project_detail(project_id: int, db: Session = Depends(get_db)) -> Project:
    """Xem chi tiết dự án kèm toàn bộ Hạng mục (WBS cấp 1) và Công việc (WBS cấp 2)."""
    project = (
        db.query(Project)
        .options(selectinload(Project.work_items).selectinload(WorkItem.tasks))
        .filter(Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")
    return project


@router.patch("/projects/{project_id}", response_model=ProjectDetailOut)
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
) -> Project:
    """Cập nhật thông tin chung hoặc trạng thái của dự án."""
    project = (
        db.query(Project)
        .options(selectinload(Project.work_items).selectinload(WorkItem.tasks))
        .filter(Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    new_start = payload.planned_start or project.planned_start
    new_end = payload.planned_end or project.planned_end
    if new_end < new_start:
        raise HTTPException(
            status_code=400,
            detail="Ngày kết thúc kế hoạch không được nhỏ hơn ngày bắt đầu (DQ02).",
        )

    updates = payload.model_dump(exclude_unset=True, exclude={"user_id"})
    for field_name, val in updates.items():
        setattr(project, field_name, val)

    _write_audit(
        db,
        action="UPDATE_PROJECT",
        target_type="PROJECT",
        target_id=project.id,
        detail={"code": project.code, "updated_fields": list(updates.keys())},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: int,
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> None:
    """Xóa dự án và các dữ liệu phụ thuộc."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")
    code = project.code
    db.delete(project)
    _write_audit(
        db,
        action="DELETE_PROJECT",
        target_type="PROJECT",
        target_id=project_id,
        detail={"code": code},
        user_id=user_id,
    )
    db.commit()


# ==============================================================================
# 2. HẠNG MỤC CÔNG TRÌNH — WBS CẤP 1 (WORK ITEMS)
# ==============================================================================


@router.post(
    "/projects/{project_id}/work-items",
    response_model=WorkItemOut,
    status_code=status.HTTP_201_CREATED,
)
def create_work_item(
    project_id: int,
    payload: WorkItemCreate,
    db: Session = Depends(get_db),
) -> WorkItem:
    """Thêm hạng mục công trình (WBS cấp 1) vào dự án."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dự án ID={project_id}")

    code = payload.code.strip().upper()
    dup = (
        db.query(WorkItem.id)
        .filter(WorkItem.project_id == project_id, WorkItem.code == code)
        .first()
    )
    if dup:
        raise HTTPException(
            status_code=409,
            detail=f"Mã hạng mục '{code}' đã tồn tại trong dự án {project.code}.",
        )

    wi = WorkItem(
        project_id=project_id,
        code=code,
        name=payload.name.strip(),
        weight_pct=payload.weight_pct,
        sort_order=payload.sort_order,
    )
    db.add(wi)
    db.flush()
    _write_audit(
        db,
        action="CREATE_WORK_ITEM",
        target_type="WORK_ITEM",
        target_id=wi.id,
        detail={"project_id": project_id, "code": wi.code, "weight_pct": wi.weight_pct},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(wi)
    return wi


@router.patch("/work-items/{work_item_id}", response_model=WorkItemOut)
def update_work_item(
    work_item_id: int,
    payload: WorkItemUpdate,
    db: Session = Depends(get_db),
) -> WorkItem:
    """Cập nhật tên, trọng số hoặc thứ tự hiển thị của hạng mục."""
    wi = (
        db.query(WorkItem)
        .options(selectinload(WorkItem.tasks))
        .filter(WorkItem.id == work_item_id)
        .first()
    )
    if not wi:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy hạng mục ID={work_item_id}")

    updates = payload.model_dump(exclude_unset=True, exclude={"user_id"})
    for k, v in updates.items():
        setattr(wi, k, v)

    _write_audit(
        db,
        action="UPDATE_WORK_ITEM",
        target_type="WORK_ITEM",
        target_id=wi.id,
        detail={"code": wi.code, "updated_fields": list(updates.keys())},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(wi)
    return wi


@router.delete("/work-items/{work_item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_work_item(
    work_item_id: int,
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> None:
    wi = db.query(WorkItem).filter(WorkItem.id == work_item_id).first()
    if not wi:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy hạng mục ID={work_item_id}")
    code = wi.code
    db.delete(wi)
    _write_audit(
        db,
        action="DELETE_WORK_ITEM",
        target_type="WORK_ITEM",
        target_id=work_item_id,
        detail={"code": code},
        user_id=user_id,
    )
    db.commit()


# ==============================================================================
# 3. CÔNG VIỆC CHI TIẾT — WBS CẤP 2 (TASKS) & NHẬT KÝ TIẾN ĐỘ (PROGRESS LOGS)
# ==============================================================================


@router.post(
    "/work-items/{work_item_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    work_item_id: int,
    payload: TaskCreate,
    db: Session = Depends(get_db),
) -> Task:
    """Thêm công việc chi tiết (WBS cấp 2) kèm kiểm tra ngày & đồ thị phụ thuộc DAG."""
    wi = db.query(WorkItem).filter(WorkItem.id == work_item_id).first()
    if not wi:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy hạng mục ID={work_item_id}")

    if payload.planned_end < payload.planned_start:
        raise HTTPException(
            status_code=400,
            detail="Ngày kết thúc kế hoạch không được nhỏ hơn ngày bắt đầu (DQ02).",
        )
    if payload.actual_start and payload.actual_end and payload.actual_end < payload.actual_start:
        raise HTTPException(
            status_code=400,
            detail="Ngày kết thúc thực tế không được nhỏ hơn ngày bắt đầu thực tế (DQ02).",
        )

    code = payload.code.strip().upper()
    if db.query(Task.id).filter(Task.code == code).first():
        raise HTTPException(status_code=409, detail=f"Mã công việc '{code}' đã tồn tại (DQ04).")

    _check_project_task_dag(
        db=db,
        project_id=wi.project_id,
        subject_code=code,
        predecessor_task_id=payload.predecessor_task_id,
    )

    task = Task(
        work_item_id=work_item_id,
        code=code,
        name=payload.name.strip(),
        assignee_name=payload.assignee_name.strip(),
        planned_start=payload.planned_start,
        planned_end=payload.planned_end,
        actual_start=payload.actual_start,
        actual_end=payload.actual_end,
        weight_pct=payload.weight_pct,
        actual_progress_pct=payload.actual_progress_pct,
        planned_qty=payload.planned_qty,
        actual_qty=payload.actual_qty,
        unit=payload.unit,
        planned_cost_vnd=payload.planned_cost_vnd,
        actual_cost_vnd=payload.actual_cost_vnd,
        predecessor_task_id=payload.predecessor_task_id,
        status=payload.status,
        blocked_since=payload.blocked_since,
        issue_note=payload.issue_note,
    )
    db.add(task)
    db.flush()
    _write_audit(
        db,
        action="CREATE_TASK",
        target_type="TASK",
        target_id=task.id,
        detail={"code": task.code, "work_item_id": work_item_id, "assignee": task.assignee_name},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(task)
    return task


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
) -> Task:
    """Chỉnh sửa thông tin công việc, thời hạn, người phụ trách hoặc quan hệ tiền nhiệm."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy công việc ID={task_id}")

    wi = db.query(WorkItem).filter(WorkItem.id == task.work_item_id).one()
    new_p_start = payload.planned_start or task.planned_start
    new_p_end = payload.planned_end or task.planned_end
    if new_p_end < new_p_start:
        raise HTTPException(status_code=400, detail="planned_end không được nhỏ hơn planned_start (DQ02).")

    if payload.clear_predecessor:
        new_pred_id = None
    elif payload.predecessor_task_id is not None:
        new_pred_id = payload.predecessor_task_id
    else:
        new_pred_id = task.predecessor_task_id

    _check_project_task_dag(
        db=db,
        project_id=wi.project_id,
        subject_code=task.code,
        predecessor_task_id=new_pred_id,
    )

    updates = payload.model_dump(
        exclude_unset=True,
        exclude={"user_id", "clear_predecessor", "predecessor_task_id"},
    )
    for k, v in updates.items():
        setattr(task, k, v)
    task.predecessor_task_id = new_pred_id

    _write_audit(
        db,
        action="UPDATE_TASK",
        target_type="TASK",
        target_id=task.id,
        detail={"code": task.code, "updated_fields": list(updates.keys())},
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(task)
    return task


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    user_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> None:
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy công việc ID={task_id}")
    code = task.code
    db.delete(task)
    _write_audit(
        db,
        action="DELETE_TASK",
        target_type="TASK",
        target_id=task_id,
        detail={"code": code},
        user_id=user_id,
    )
    db.commit()


@router.post(
    "/tasks/{task_id}/progress",
    response_model=ProgressLogOut,
    status_code=status.HTTP_201_CREATED,
    summary="Cập nhật tiến độ công việc trực tiếp trên Web (kèm lưu vết nguồn dữ liệu)",
)
def record_task_progress(
    task_id: int,
    payload: ProgressUpdateCreate,
    db: Session = Depends(get_db),
) -> ProgressLog:
    """Thêm nhật ký tiến độ mới và đồng bộ tức thời trạng thái/khối lượng của công việc."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy công việc ID={task_id}")

    prev_pct = task.actual_progress_pct
    new_pct = round(payload.reported_pct, 2)
    if payload.reported_qty is not None:
        new_qty = payload.reported_qty
    elif task.planned_qty > 0:
        new_qty = round(task.planned_qty * (new_pct / 100.0), 2)
    else:
        new_qty = new_pct

    task.actual_progress_pct = new_pct
    task.actual_qty = new_qty

    if new_pct > 0.0 and task.actual_start is None:
        task.actual_start = payload.report_date

    if payload.status is not None:
        new_status = payload.status
    elif new_pct >= 100.0:
        new_status = "COMPLETED"
    elif new_pct > 0.0:
        new_status = "IN_PROGRESS"
    else:
        new_status = "NOT_STARTED"

    if new_status == "COMPLETED":
        task.actual_end = payload.report_date
        task.blocked_since = None
    elif new_status == "BLOCKED":
        if task.blocked_since is None:
            task.blocked_since = payload.report_date
    else:
        task.blocked_since = None

    task.status = new_status
    if payload.issue_note is not None:
        task.issue_note = payload.issue_note

    source_ref = payload.source_ref or f"web_form:task_{task.code}:{payload.report_date.isoformat()}"
    log_entry = ProgressLog(
        task_id=task.id,
        report_date=payload.report_date,
        reported_pct=new_pct,
        reported_qty=new_qty,
        weather_note=payload.weather_note,
        issue_note=payload.issue_note,
        source_type="WEB",
        source_ref=source_ref,
        created_by=payload.user_id,
    )
    db.add(log_entry)
    db.flush()

    _write_audit(
        db,
        action="UPDATE_TASK_PROGRESS",
        target_type="TASK",
        target_id=task.id,
        detail={
            "task_code": task.code,
            "log_id": log_entry.id,
            "report_date": payload.report_date.isoformat(),
            "previous_pct": prev_pct,
            "new_pct": new_pct,
            "new_status": new_status,
            "source_type": "WEB",
            "source_ref": source_ref,
        },
        user_id=payload.user_id,
    )
    db.commit()
    db.refresh(log_entry)
    return log_entry


@router.get(
    "/tasks/{task_id}/progress",
    response_model=list[ProgressLogOut],
    summary="Xem lịch sử nhật ký tiến độ và nguồn dữ liệu của một công việc",
)
def list_task_progress_logs(task_id: int, db: Session = Depends(get_db)) -> list[ProgressLog]:
    exists = db.query(Task.id).filter(Task.id == task_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy công việc ID={task_id}")
    return (
        db.query(ProgressLog)
        .filter(ProgressLog.task_id == task_id)
        .order_by(ProgressLog.report_date.asc(), ProgressLog.id.asc())
        .all()
    )


# ==============================================================================
# 4. NHẬT KÝ KIỂM TOÁN & NGUỒN DỮ LIỆU (AUDIT LOGS)
# ==============================================================================


@router.get(
    "/system/history",
    response_model=list[AuditLogOut],
    include_in_schema=False,
)
@router.get(
    "/audit-logs",
    response_model=list[AuditLogOut],
    summary="Truy vết lịch sử thao tác, nguồn dữ liệu import, chẩn đoán và phê duyệt",
)
def list_audit_logs(
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    target_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action.upper())
    if target_type:
        q = q.filter(AuditLog.target_type == target_type.upper())
    if target_id is not None:
        q = q.filter(AuditLog.target_id == target_id)

    rows = q.order_by(AuditLog.id.desc()).limit(limit).all()
    out: list[AuditLogOut] = []
    for row in rows:
        try:
            detail = json.loads(row.detail_json) if row.detail_json else {}
        except json.JSONDecodeError:
            detail = {}
        out.append(
            AuditLogOut(
                id=row.id,
                user_id=row.user_id,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                detail=detail,
                created_at=row.created_at,
            )
        )
    return out
