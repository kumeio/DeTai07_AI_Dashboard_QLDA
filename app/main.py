"""Điểm khởi chạy FastAPI cho hệ thống AI & Dashboard Quản lý Dự án Xây dựng (Đề tài 07)."""

from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import BASE_DIR, settings
from app.database import engine, get_db, init_db
from app.models import User
from app.routers import ai_reports, dashboard, diagnostics, io_reports, projects
from app.schemas import HealthOut, UserOut

STATIC_DIR = BASE_DIR / "app" / "static"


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
        "(DQ01–DQ08, R01–R10) và tóm tắt AI qua Google Gemini API (kèm tùy chọn Ollama / Offline) "
        "có ẩn danh PII, đối chiếu dữ liệu nguồn & phê duyệt quản lý."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(projects.router)
app.include_router(diagnostics.router)
app.include_router(ai_reports.router)
app.include_router(dashboard.router)
app.include_router(io_reports.router)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_dashboard_index() -> FileResponse:
    """Phục vụ giao diện Web Dashboard Quản trị tại đường dẫn gốc `/`."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health", response_model=HealthOut, tags=["Hệ thống"])
def health_check(db: Session = Depends(get_db)) -> HealthOut:
    """Kiểm tra sức khỏe CSDL và trạng thái cấu hình AI (Gemini / Ollama)."""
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
        gemini_configured=bool(settings.gemini_api_key),
        gemini_model=settings.gemini_model,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        ollama_reachable=(
            check_ollama_reachable() if settings.ai_provider == "ollama" else False
        ),
        offline_fallback_enabled=settings.ai_offline_fallback,
        default_as_of_date=settings.default_as_of_date,
    )


@app.get("/api/users", response_model=list[UserOut], tags=["Người dùng"])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    """Liệt kê danh sách người dùng và vai trò trong hệ thống."""
    return db.query(User).order_by(User.id).all()
