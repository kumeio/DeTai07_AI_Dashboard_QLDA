"""Router API cung cấp dữ liệu cho Web Dashboard Quản trị (Giai đoạn 5)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import PortfolioOverviewOut, ProjectDashboardOut
from app.services.dashboard_service import build_portfolio_overview, build_project_dashboard

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard Quản trị"])


@router.get(
    "/portfolio",
    response_model=PortfolioOverviewOut,
    summary="Tổng quan sức khỏe & chỉ số tiến độ đa dự án",
)
def get_portfolio_dashboard(
    as_of_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PortfolioOverviewOut:
    return PortfolioOverviewOut(**build_portfolio_overview(db=db, as_of_date=as_of_date))


@router.get(
    "/projects/{project_id}",
    response_model=ProjectDashboardOut,
    summary="Dữ liệu Dashboard chi tiết dự án (KPI, S-Curve, WBS, Gantt, Workload, Cảnh báo & AI)",
)
def get_project_dashboard_data(
    project_id: int,
    as_of_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ProjectDashboardOut:
    try:
        data = build_project_dashboard(db=db, project_id=project_id, as_of_date=as_of_date)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ProjectDashboardOut(**data)
