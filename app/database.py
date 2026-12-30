"""Thiết lập kết nối SQLAlchemy (hỗ trợ SQLite mặc định và MySQL qua PyMySQL)."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Lớp cơ sở chung cho toàn bộ các bảng ORM."""


def build_engine(database_url: str | None = None) -> Engine:
    """Tạo SQLAlchemy Engine với tùy chọn phù hợp SQLite hoặc MySQL."""
    url = database_url or settings.database_url
    is_sqlite = url.startswith("sqlite")

    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine_kwargs: dict = {
        "connect_args": connect_args,
        "future": True,
    }
    if not is_sqlite:
        engine_kwargs["pool_pre_ping"] = True

    eng = create_engine(url, **engine_kwargs)

    if is_sqlite:

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def init_db(target_engine: Engine | None = None) -> None:
    """Tạo toàn bộ 9 bảng trong CSDL nếu chưa tồn tại."""
    # Import models tại đây để đảm bảo metadata được đăng ký đầy đủ
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """Dependency cung cấp phiên làm việc CSDL cho FastAPI."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
