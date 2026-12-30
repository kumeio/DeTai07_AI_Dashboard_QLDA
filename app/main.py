"""Điểm khởi chạy FastAPI cho hệ thống AI & Dashboard Quản lý Dự án Xây dựng (Đề tài 07)."""

from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import engine, get_db, init_db
from app.models import Project, User, WorkItem
from app.routers import diagnostics
from app.schemas import HealthOut, ProjectDetailOut, ProjectSummaryOut, UserOut


def check_ollama_reachable(timeout_seconds: float = 1.5) -> bool:
    """Kiểm tra nhanh dịch vụ Ollama nội bộ có đang hoạt động hay không."""
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=timeout_seconds)
        return resp.status_code == 200
    except Exception:
        return False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Tự động khởi tạo cấu trúc CSDL khi ứng dụng khởi động."""
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Công cụ theo dõi tiến độ dự án xây dựng, động cơ chẩn đoán theo quy tắc xác định "
        "(DQ01–DQ08, R01–R10) và tóm tắt AI nội bộ qua Ollama có đối chiếu dữ liệu nguồn & phê duyệt."
    ),
    version="0.2.0-phase2",
    lifespan=lifespan,
)

app.include_router(diagnostics.router)


@app.get("/api/health", response_model=HealthOut, tags=["Hệ thống"])
def health_check(db: Session = Depends(get_db)) -> HealthOut:
    """Kiểm tra sức khỏe CSDL và trạng thái kết nối Ollama."""
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    return HealthOut(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        database_dialect=engine.dialect.name,
        database_ready=db_ok,
        ai_provider=settings.ai_provider,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        ollama_reachable=check_ollama_reachable(),
        offline_fallback_enabled=settings.ai_offline_fallback,
        default_as_of_date=settings.default_as_of_date,
    )


@app.get("/api/users", response_model=list[UserOut], tags=["Người dùng"])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    """Liệt kê danh sách người dùng và vai trò trong hệ thống."""
    return db.query(User).order_by(User.id).all()


@app.get("/api/projects", response_model=list[ProjectSummaryOut], tags=["Dự án"])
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


@app.get("/api/projects/{project_id}", response_model=ProjectDetailOut, tags=["Dự án"])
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
