"""Quản lý cấu hình hệ thống từ biến môi trường (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _resolve_database_url(raw_url: str) -> str:
    """Chuẩn hóa đường dẫn SQLite tương đối về đường dẫn tuyệt đối theo BASE_DIR."""
    if raw_url.startswith("sqlite:///./"):
        rel_path = raw_url.replace("sqlite:///./", "", 1)
        abs_path = (BASE_DIR / rel_path).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{abs_path}"
    return raw_url


def _get_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class DiagnosticThresholds:
    """Ngưỡng quy tắc xác định cho Động cơ Chẩn đoán (R01–R10)."""

    severe_sv_pct: float = float(os.getenv("RULE_SEVERE_SV_THRESHOLD", "-15.0"))
    severe_spi: float = float(os.getenv("RULE_SEVERE_SPI_THRESHOLD", "0.85"))
    at_risk_sv_pct: float = float(os.getenv("RULE_AT_RISK_SV_THRESHOLD", "-5.0"))
    upcoming_deadline_days: int = int(os.getenv("RULE_UPCOMING_DEADLINE_DAYS", "5"))
    upcoming_remaining_pct: float = float(os.getenv("RULE_UPCOMING_REMAINING_PCT", "30.0"))
    delayed_start_grace_days: int = int(os.getenv("RULE_DELAYED_START_GRACE_DAYS", "2"))
    stale_log_days: int = int(os.getenv("RULE_STALE_LOG_DAYS", "7"))
    cascade_window_days: int = int(os.getenv("RULE_CASCADE_WINDOW_DAYS", "7"))
    work_item_sv_pct: float = float(os.getenv("RULE_WORK_ITEM_SV_THRESHOLD", "-10.0"))
    work_item_spi: float = float(os.getenv("RULE_WORK_ITEM_SPI_THRESHOLD", "0.90"))
    overload_task_count: int = int(os.getenv("RULE_OVERLOAD_TASK_COUNT", "3"))
    anomaly_jump_pct: float = float(os.getenv("RULE_ANOMALY_JUMP_PCT", "40.0"))
    blocked_days: int = int(os.getenv("RULE_BLOCKED_DAYS", "3"))


@dataclass(frozen=True)
class Settings:
    """Cấu hình tổng thể của ứng dụng."""

    app_name: str = os.getenv(
        "APP_NAME", "Hệ thống AI & Dashboard Quản lý Dự án Xây dựng"
    )
    app_env: str = os.getenv("APP_ENV", "development")
    app_host: str = os.getenv("APP_HOST", "0.0.0.0")
    app_port: int = int(os.getenv("APP_PORT", "8000"))

    database_url: str = _resolve_database_url(
        os.getenv("DATABASE_URL", "sqlite:///./data/qlda_detai07.db")
    )

    # Cấu hình AI mặc định: Google Gemini API (hỗ trợ tùy chọn Ollama & Offline Fallback)
    ai_provider: str = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip()
    gemini_fallback_model: str = os.getenv(
        "GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite"
    ).strip()
    gemini_api_base_url: str = os.getenv(
        "GEMINI_API_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    gemini_timeout_seconds: float = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "45"))

    # Tùy chọn AI nội bộ (Ollama)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    ollama_timeout_seconds: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "45"))

    ai_offline_fallback: bool = _get_bool("AI_OFFLINE_FALLBACK", True)
    ai_prompt_version: str = os.getenv("AI_PROMPT_VERSION", "v1.1.0")

    default_as_of_date: date = date.fromisoformat(
        os.getenv("DEFAULT_AS_OF_DATE", "2026-04-20")
    )

    data_dir: Path = BASE_DIR / "data"
    exports_dir: Path = BASE_DIR / "exports"
    docs_dir: Path = BASE_DIR / "docs"
    thresholds: DiagnosticThresholds = DiagnosticThresholds()


settings = Settings()
