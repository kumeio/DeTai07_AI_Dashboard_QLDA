"""Tầng 3: Tích hợp AI (mặc định Google Gemini API, tùy chọn Ollama nội bộ & Offline Fallback).

Tuân thủ Mục X đề cương & Tiêu chí nghiệm thu VIII.4:
- Mặc định gọi Google Gemini API (`gemini-3.5-flash`, dự phòng `gemini-3.5-flash-lite`) qua header `x-goog-api-key`.
- 100% snapshot đầu vào được quét & che PII qua `redact_payload` trước khi gọi AI (Zero-Leakage).
- Mọi kết quả AI (Gemini, Ollama lẫn Offline Fallback) đều phải đi qua `verify_ai_output`
  để đối chiếu mã thực thể, cặp (thực thể | quy tắc) và số liệu với dữ liệu nguồn.
- Chỉ Người quản lý (`MANAGER` / `ADMIN`) mới có quyền phê duyệt hoặc từ chối (`APPROVED` / `REJECTED`),
  và không cho phép duyệt báo cáo bị `FAILED` nếu không có cờ xác nhận ghi đè kèm giải trình.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import AIReport, AuditLog, DiagnosticRun, Project, User, utc_now
from app.services.data_quality import redact_payload

DISCLAIMER_MD = (
    "> *Lưu ý tuân thủ: Nội dung tổng hợp có sự hỗ trợ của công cụ AI dựa trên dữ liệu chẩn đoán "
    "xác định; không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu và "
    "không thay thế kết luận chuyên môn cuối cùng khi chưa có xác nhận phê duyệt của Người quản lý.*"
)

OFFLINE_MODEL_NAME = "deterministic-narrative-v1"

SYSTEM_PROMPT_VI = """Bạn là trợ lý phân tích tiến độ dự án xây dựng của Công ty CP XD-GT-DV-TM Miền Nam.
QUY TẮC BẮT BUỘC (NẾU VI PHẠM HỆ THỐNG SẼ ĐÁNH DẤU ẢO GIÁC):
1. CHỈ sử dụng đúng mã và số liệu có trong JSON đầu vào. Tuyệt đối KHÔNG tự tạo thêm mã dự án (DA-...), mã hạng mục (HM-...), mã công việc (T-...) hay mã quy tắc (Rxx/DQxx) không có trong JSON.
2. Mọi cặp [entity_code | rule_code] trong `summary_md`, `attention_points`, và `citations` BẮT BUỘC phải tồn tại chính xác trong mảng `alerts` của JSON đầu vào. Nếu mảng `alerts` rỗng (0 cảnh báo), chỉ dùng rule_code = "INFO" và entity_code là mã dự án hoặc mã hạng mục có trong JSON.
3. Trong `summary_md`, BẮT BUỘC có đúng dòng chỉ số tổng hợp dự án sao chép chính xác từ `project` (giữ nguyên dấu chấm thập phân):
   "Tiến độ kế hoạch dự án: **<planned_pct>%** | Tiến độ thực tế dự án: **<actual_pct>%** | Độ lệch (SV): **<schedule_variance_pct>%** | SPI dự án: **<spi>** | Điểm sức khỏe: **<health_score>/100** | Tổng số cảnh báo: **<total_alerts>**"
4. Khi nhắc đến tiến độ % thực tế của một công việc hoặc SPI của bất kỳ hạng mục/công việc nào, PHẢI giữ chính xác giá trị trong JSON (không tự ước lượng hoặc làm tròn lệch).
5. Cuối `summary_md` phải kèm nguyên văn lưu ý tuân thủ:
   "> *Lưu ý tuân thủ: Nội dung tổng hợp có sự hỗ trợ của công cụ AI dựa trên dữ liệu chẩn đoán xác định; không dùng AI làm căn cứ duy nhất đánh giá nhà thầu, nhân sự hoặc nghiệm thu và không thay thế kết luận chuyên môn cuối cùng khi chưa có xác nhận phê duyệt của Người quản lý.*"
6. Trả về DUY NHẤT một đối tượng JSON hợp lệ có đúng 3 khóa:
   - "summary_md": chuỗi Markdown tiếng Việt súc tích, chuyên nghiệp (3 mục: Chỉ số tổng quan, Vấn đề trọng tâm, Tiến độ hạng mục).
   - "attention_points": danh sách object (tối đa 6 mục) gồm {priority, title, detail, action, entity_code, rule_code}.
   - "citations": danh sách object (tối đa 12 mục) gồm {entity_type, entity_code, rule_code, metric_evidence} — chỉ lấy từ `alerts` (hoặc `work_items`/`project` với rule_code="INFO" khi không có cảnh báo).
"""

_BRACKET_CITATION_RE = re.compile(r"\[\s*([A-Z0-9\-]+)\s*\|\s*(R\d{2}|DQ\d{2})\s*\]")
_WBS_CODE_RE = re.compile(r"\b(?:DA-[A-Z0-9\-]+|HM-[A-Z0-9]+|T[A-Z]?-\d{2,4})\b")
_RULE_CODE_RE = re.compile(r"^(?:R\d{2}|DQ\d{2})$")
_TASK_CODE_RE = re.compile(r"\bT[A-Z]?-\d{2,4}\b")

_PROJ_PLANNED_RE = re.compile(
    r"tiến độ kế hoạch(?:\s+toàn)?\s+dự\s+án\s*(?:=|là|:|đạt)?\s*(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
_PROJ_ACTUAL_RE = re.compile(
    r"tiến độ thực tế(?:\s+toàn)?\s+dự\s+án\s*(?:=|là|:|đạt)?\s*(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
_PROJ_HEALTH_RE = re.compile(
    r"điểm sức khỏe(?:\s+dự\s+án)?\s*(?:=|là|:|đạt)?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_PROJ_ALERTS_RE = re.compile(
    r"tổng số cảnh báo\s*(?:=|là|:)?\s*(\d+)",
    re.IGNORECASE,
)
_PROJ_SPI_RE = re.compile(
    r"\bspi(?:\s+toàn)?\s+dự\s+án\s*(?:=|là|:|đạt)?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_GENERAL_SPI_RE = re.compile(
    r"\bspi\s*(?:=|là|:|đạt)\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_TASK_ACTUAL_RE = re.compile(
    r"(?:mới\s+đạt|thực\s+tế\s+đạt|tiến\s+độ\s+thực\s+tế|hiện\s+đạt)\s*(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)


def _sanitize_error_message(message: str) -> str:
    """Đảm bảo chuỗi lỗi không bao giờ chứa API key nhạy cảm."""
    safe = str(message)
    if settings.gemini_api_key:
        safe = safe.replace(settings.gemini_api_key, "[REDACTED_API_KEY]")
    return safe


def get_ai_status(timeout_seconds: float = 1.5) -> dict[str, Any]:
    """Kiểm tra trạng thái nền tảng AI đang cấu hình (Google Gemini / Ollama / Offline)."""
    provider = settings.ai_provider
    gemini_configured = bool(settings.gemini_api_key)

    if provider == "gemini":
        available = [settings.gemini_model]
        if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
            available.append(settings.gemini_fallback_model)
        return {
            "provider": "gemini",
            "gemini_configured": gemini_configured,
            "gemini_model": settings.gemini_model,
            "ollama_base_url": settings.ollama_base_url,
            "configured_model": settings.gemini_model,
            "service_online": gemini_configured,
            "available_models": available if gemini_configured else [],
            "offline_fallback_enabled": settings.ai_offline_fallback,
            "prompt_version": settings.ai_prompt_version,
        }

    if provider == "offline":
        return {
            "provider": "offline",
            "gemini_configured": gemini_configured,
            "gemini_model": settings.gemini_model,
            "ollama_base_url": settings.ollama_base_url,
            "configured_model": OFFLINE_MODEL_NAME,
            "service_online": True,
            "available_models": [OFFLINE_MODEL_NAME],
            "offline_fallback_enabled": True,
            "prompt_version": settings.ai_prompt_version,
        }

    # Trường hợp ai_provider == "ollama"
    service_online = False
    models: list[str] = []
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=timeout_seconds)
        if resp.status_code == 200:
            service_online = True
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        service_online = False
        models = []

    return {
        "provider": "ollama",
        "gemini_configured": gemini_configured,
        "gemini_model": settings.gemini_model,
        "ollama_base_url": settings.ollama_base_url,
        "configured_model": settings.ollama_model,
        "service_online": service_online,
        "available_models": models,
        "offline_fallback_enabled": settings.ai_offline_fallback,
        "prompt_version": settings.ai_prompt_version,
    }


# Giữ tên hàm tương thích ngược cho các script cũ
get_ollama_status = get_ai_status


def build_ai_input_snapshot(run: DiagnosticRun) -> tuple[dict[str, Any], int]:
    """Đóng gói snapshot phiên chẩn đoán và ẩn danh toàn bộ PII trước khi chuyển cho AI."""
    try:
        summary = json.loads(run.summary_json) if run.summary_json else {}
    except json.JSONDecodeError:
        summary = {}

    project_obj = run.project
    project_code = summary.get("project_code") or (project_obj.code if project_obj else f"PRJ-{run.project_id}")
    project_name = summary.get("project_name") or (project_obj.name if project_obj else "")

    alerts_sorted = sorted(
        run.alerts,
        key=lambda a: (
            {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "INFO": 3}.get(a.severity, 9),
            a.rule_code,
            a.entity_code,
            a.id,
        ),
    )

    alerts_payload: list[dict[str, Any]] = []
    task_issue_notes: dict[str, str] = {}
    for a in alerts_sorted:
        try:
            ev = json.loads(a.evidence_json) if a.evidence_json else {}
        except json.JSONDecodeError:
            ev = {}

        if isinstance(ev.get("issue_note"), str) and ev["issue_note"].strip():
            task_issue_notes[a.entity_code] = ev["issue_note"].strip()

        alerts_payload.append(
            {
                "alert_id": a.id,
                "rule_code": a.rule_code,
                "severity": a.severity,
                "entity_type": a.entity_type,
                "entity_code": a.entity_code,
                "metric_name": a.metric_name,
                "threshold_value": a.threshold_value,
                "actual_value": a.actual_value,
                "message": a.message,
                "recommendation": a.recommendation,
                "issue_note": ev.get("issue_note"),
            }
        )

    tasks_payload: list[dict[str, Any]] = []
    for tm in summary.get("task_metrics", []):
        t_item = dict(tm)
        if t_item.get("code") in task_issue_notes and not t_item.get("issue_note"):
            t_item["issue_note"] = task_issue_notes[t_item["code"]]
        tasks_payload.append(t_item)

    total_alerts = len(alerts_payload)
    health_status = summary.get("health_status")
    if not health_status:
        if run.health_score >= 80.0:
            health_status = "GOOD"
        elif run.health_score >= 60.0:
            health_status = "WARNING"
        else:
            health_status = "CRITICAL"

    raw_snapshot: dict[str, Any] = {
        "project": {
            "id": run.project_id,
            "code": project_code,
            "name": project_name,
            "as_of_date": run.as_of_date.isoformat(),
            "planned_pct": round(float(run.planned_pct), 2),
            "actual_pct": round(float(run.actual_pct), 2),
            "schedule_variance_pct": round(float(run.schedule_variance_pct), 2),
            "spi": round(float(run.spi), 2),
            "health_score": round(float(run.health_score), 2),
            "health_status": health_status,
            "data_quality_score": round(float(run.data_quality_score), 2),
            "total_alerts": total_alerts,
            "critical_count": int(run.critical_count),
            "high_count": int(run.high_count),
            "medium_count": int(run.medium_count),
            "info_count": int(run.info_count),
            "snapshot_hash": run.snapshot_hash,
        },
        "work_items": summary.get("work_item_metrics", []),
        "tasks": tasks_payload,
        "alerts": alerts_payload,
    }

    redacted_snapshot, redaction_count = redact_payload(raw_snapshot)
    return redacted_snapshot, redaction_count


def _strip_json_code_fence(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _normalize_ai_output(raw_obj: dict[str, Any]) -> dict[str, Any]:
    summary_md = str(raw_obj.get("summary_md") or "").strip()
    raw_points = raw_obj.get("attention_points")
    raw_citations = raw_obj.get("citations")

    points: list[dict[str, Any]] = []
    if isinstance(raw_points, list):
        for p in raw_points:
            if not isinstance(p, dict):
                continue
            points.append(
                {
                    "priority": str(p.get("priority") or "MEDIUM"),
                    "title": str(p.get("title") or ""),
                    "detail": str(p.get("detail") or ""),
                    "action": str(p.get("action") or ""),
                    "entity_code": str(p["entity_code"]) if p.get("entity_code") else None,
                    "rule_code": str(p["rule_code"]) if p.get("rule_code") else None,
                }
            )

    citations: list[dict[str, Any]] = []
    if isinstance(raw_citations, list):
        for c in raw_citations:
            if not isinstance(c, dict):
                continue
            citations.append(
                {
                    "entity_type": str(c.get("entity_type") or "TASK"),
                    "entity_code": str(c.get("entity_code") or ""),
                    "rule_code": str(c.get("rule_code") or "INFO"),
                    "metric_evidence": str(c.get("metric_evidence") or ""),
                }
            )

    return {
        "summary_md": summary_md,
        "attention_points": points,
        "citations": citations,
    }


def _call_ollama_chat(snapshot: dict[str, Any], model_name: str) -> dict[str, Any]:
    """Gửi payload JSON đã ẩn danh sang API /api/chat của Ollama nội bộ."""
    endpoint = f"{settings.ollama_base_url}/api/chat"
    body = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT_VI},
            {
                "role": "user",
                "content": (
                    "Hãy phân tích và tóm tắt điều hành bằng tiếng Việt dựa trên dữ liệu chẩn đoán "
                    "sau (chỉ sử dụng đúng số liệu và mã nguồn trong JSON):\n"
                    + json.dumps(snapshot, ensure_ascii=False)
                ),
            },
        ],
    }

    resp = httpx.post(endpoint, json=body, timeout=settings.ollama_timeout_seconds)
    resp.raise_for_status()
    data = resp.json()
    content = (data.get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Ollama trả về nội dung rỗng.")

    parsed = json.loads(_strip_json_code_fence(content))
    if not isinstance(parsed, dict):
        raise ValueError("Ollama không trả về đối tượng JSON hợp lệ.")
    return _normalize_ai_output(parsed)


def _call_gemini_chat(snapshot: dict[str, Any], model_name: str) -> tuple[dict[str, Any], str]:
    """Gửi payload JSON đã ẩn danh PII sang Google Gemini API (qua header x-goog-api-key)."""
    api_key = settings.gemini_api_key
    if not api_key:
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY trong tệp môi trường .env.")

    candidates: list[str] = [model_name.strip()]
    if settings.gemini_fallback_model and settings.gemini_fallback_model not in candidates:
        candidates.append(settings.gemini_fallback_model)

    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT_VI}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Hãy phân tích và tóm tắt điều hành bằng tiếng Việt dựa trên dữ liệu "
                            "chẩn đoán sau (TUYỆT ĐỐI chỉ dùng đúng mã và số liệu có trong JSON):\n"
                            + json.dumps(snapshot, ensure_ascii=False)
                        )
                    }
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    last_error: str = "Unknown error"
    for idx, candidate_model in enumerate(candidates):
        endpoint = f"{settings.gemini_api_base_url}/models/{candidate_model}:generateContent"
        try:
            resp = httpx.post(
                endpoint,
                headers=headers,
                json=body,
                timeout=settings.gemini_timeout_seconds,
            )
            if resp.status_code in {404, 429, 503} and idx + 1 < len(candidates):
                last_error = f"HTTP {resp.status_code} ({candidate_model})"
                continue
            resp.raise_for_status()
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                raise ValueError("Gemini không trả về candidates nào.")
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            text_parts = [
                str(p.get("text"))
                for p in parts
                if isinstance(p, dict) and p.get("text") and not p.get("thought")
            ]
            if not text_parts:
                text_parts = [
                    str(p.get("text")) for p in parts if isinstance(p, dict) and p.get("text")
                ]
            content = "\n".join(text_parts).strip()
            if not content:
                raise ValueError("Gemini trả về nội dung rỗng.")

            parsed = json.loads(_strip_json_code_fence(content))
            if not isinstance(parsed, dict):
                raise ValueError("Gemini không trả về đối tượng JSON hợp lệ.")
            return _normalize_ai_output(parsed), candidate_model
        except Exception as exc:
            last_error = _sanitize_error_message(str(exc))
            if idx + 1 < len(candidates):
                continue
            raise RuntimeError(f"Lỗi gọi Gemini API ({candidate_model}): {last_error}") from exc

    raise RuntimeError(f"Lỗi gọi Gemini API: {_sanitize_error_message(last_error)}")


def generate_offline_narrative(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Bộ sinh tóm tắt dự phòng xác định (Offline Rule-Narrative) khi Ollama chưa bật."""
    proj = snapshot["project"]
    work_items = snapshot.get("work_items", [])
    alerts = snapshot.get("alerts", [])

    header_metrics = (
        f"- Tiến độ kế hoạch dự án: **{proj['planned_pct']:.2f}%** | "
        f"Tiến độ thực tế dự án: **{proj['actual_pct']:.2f}%** | "
        f"Độ lệch (SV): **{proj['schedule_variance_pct']:+.2f}%** | "
        f"SPI dự án: **{proj['spi']:.2f}** | "
        f"Điểm sức khỏe: **{proj['health_score']:.2f}/100** ({proj['health_status']}) | "
        f"Tổng số cảnh báo: **{proj['total_alerts']}**"
    )

    lines = [
        f"### Báo cáo tóm tắt tình trạng dự án {proj['code']} — {proj['name']}",
        f"*Ngày mốc chẩn đoán: {proj['as_of_date']} | Điểm chất lượng dữ liệu: {proj['data_quality_score']:.2f}/100*",
        "",
        "#### 1. Chỉ số tổng quan",
        header_metrics,
        (
            f"- Phân loại cảnh báo: CRITICAL=**{proj['critical_count']}**, "
            f"HIGH=**{proj['high_count']}**, MEDIUM=**{proj['medium_count']}**, INFO=**{proj['info_count']}**."
        ),
        "",
    ]

    attention_points: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []

    if alerts:
        lines.append("#### 2. Các vấn đề trọng tâm cần chú ý")
        for a in alerts[:6]:
            lines.append(
                f"- **[{a['entity_code']} | {a['rule_code']}]** ({a['severity']}): {a['message']}"
            )
            attention_points.append(
                {
                    "priority": a["severity"],
                    "title": f"[{a['entity_code']} | {a['rule_code']}] {a['metric_name']}",
                    "detail": a["message"],
                    "action": a["recommendation"],
                    "entity_code": a["entity_code"],
                    "rule_code": a["rule_code"],
                }
            )

        for a in alerts[:12]:
            citations.append(
                {
                    "entity_type": a["entity_type"],
                    "entity_code": a["entity_code"],
                    "rule_code": a["rule_code"],
                    "metric_evidence": f"{a['metric_name']}: {a['actual_value']} (ngưỡng: {a['threshold_value']})",
                }
            )

        lines.append("")
        lines.append("#### 3. Tiến độ theo hạng mục (WBS cấp 1)")
        for wi in work_items:
            lines.append(
                f"- **{wi['code']}** ({wi['name']}): KH {wi['planned_pct']:.2f}% vs "
                f"TT {wi['actual_pct']:.2f}% (SV {wi['sv_pct']:+.2f}%, SPI: {wi['spi']:.2f})"
            )
    else:
        lines.append("#### 2. Đánh giá tổng thể")
        lines.append(
            f"- Dự án **{proj['code']}** đang triển khai ổn định, chưa ghi nhận cảnh báo chậm tiến độ "
            f"hay bất thường dữ liệu tại ngày {proj['as_of_date']}."
        )
        lines.append("")
        lines.append("#### 3. Tiến độ theo hạng mục (WBS cấp 1)")
        for wi in work_items:
            lines.append(
                f"- **{wi['code']}** ({wi['name']}): KH {wi['planned_pct']:.2f}% vs "
                f"TT {wi['actual_pct']:.2f}% (SV {wi['sv_pct']:+.2f}%, SPI: {wi['spi']:.2f})"
            )
            citations.append(
                {
                    "entity_type": "WORK_ITEM",
                    "entity_code": wi["code"],
                    "rule_code": "INFO",
                    "metric_evidence": f"KH {wi['planned_pct']:.2f}% vs TT {wi['actual_pct']:.2f}%, SPI={wi['spi']:.2f}",
                }
            )

        if not citations:
            citations.append(
                {
                    "entity_type": "PROJECT",
                    "entity_code": proj["code"],
                    "rule_code": "INFO",
                    "metric_evidence": (
                        f"KH {proj['planned_pct']:.2f}% vs TT {proj['actual_pct']:.2f}%, SPI={proj['spi']:.2f}"
                    ),
                }
            )

        attention_points.append(
            {
                "priority": "INFO",
                "title": f"[{proj['code']} | INFO] Duy trì nhịp độ thi công",
                "detail": (
                    f"Dự án đạt tiến độ thực tế {proj['actual_pct']:.2f}% so với kế hoạch "
                    f"{proj['planned_pct']:.2f}% (SV {proj['schedule_variance_pct']:+.2f}%, không có cảnh báo)."
                ),
                "action": "Tiếp tục cập nhật nhật ký công trường định kỳ hằng tuần để giữ vững tiến độ.",
                "entity_code": proj["code"],
                "rule_code": "INFO",
            }
        )

    lines.append("")
    lines.append(DISCLAIMER_MD)

    return {
        "summary_md": "\n".join(lines),
        "attention_points": attention_points,
        "citations": citations,
    }


def _clean_text_for_numeric_check(text: str) -> str:
    """Loại bỏ ký tự định dạng markdown (`*`, `` ` ``) và chuẩn hóa dấu phẩy thập phân."""
    cleaned = text.replace("*", "").replace("`", "")
    cleaned = re.sub(r"(\d),(\d)", r"\1.\2", cleaned)
    return cleaned


def verify_ai_output(
    ai_output: dict[str, Any],
    snapshot: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Hậu kiểm chống ảo giác: đối chiếu thực thể, quy tắc và số liệu đầu ra AI với snapshot nguồn."""
    proj = snapshot["project"]
    work_items = snapshot.get("work_items", [])
    tasks = snapshot.get("tasks", [])
    alerts = snapshot.get("alerts", [])

    valid_entity_codes: set[str] = {proj["code"]}
    valid_entity_codes.update(w["code"] for w in work_items if w.get("code"))
    valid_entity_codes.update(t["code"] for t in tasks if t.get("code"))

    triggered_rule_codes: set[str] = {a["rule_code"] for a in alerts if a.get("rule_code")}
    valid_alert_pairs: set[tuple[str, str]] = {
        (a["entity_code"], a["rule_code"]) for a in alerts
    }
    task_by_code: dict[str, dict[str, Any]] = {t["code"]: t for t in tasks if t.get("code")}

    all_valid_spis: set[float] = {round(float(proj["spi"]), 2)}
    all_valid_spis.update(round(float(w["spi"]), 2) for w in work_items if w.get("spi") is not None)
    all_valid_spis.update(round(float(t["spi"]), 2) for t in tasks if t.get("spi") is not None)

    summary_md = str(ai_output.get("summary_md") or "")
    attention_points = ai_output.get("attention_points") or []
    citations = ai_output.get("citations") or []

    unknown_entities: list[str] = []
    ungrounded_rule_pairs: list[str] = []
    numeric_mismatches: list[dict[str, Any]] = []
    checked_numeric_items = 0

    def _add_unique(target: list[str], item: str) -> None:
        if item and item not in target:
            target.append(item)

    # A. Kiểm tra cấu trúc attention_points & citations
    for item in list(attention_points) + list(citations):
        e_code = str(item.get("entity_code") or "").strip()
        r_code = str(item.get("rule_code") or "").strip().upper()
        if e_code and e_code not in valid_entity_codes:
            _add_unique(unknown_entities, e_code)
        if r_code and _RULE_CODE_RE.match(r_code):
            if r_code not in triggered_rule_codes:
                _add_unique(ungrounded_rule_pairs, f"{e_code or 'UNKNOWN'}|{r_code}")
            elif e_code and e_code in valid_entity_codes and (e_code, r_code) not in valid_alert_pairs:
                _add_unique(ungrounded_rule_pairs, f"{e_code}|{r_code}")

    # B. Kiểm tra thực thể & trích dẫn ngoặc vuông trong văn bản tự do
    combined_texts = [summary_md]
    for p in attention_points:
        combined_texts.append(str(p.get("title") or ""))
        combined_texts.append(str(p.get("detail") or ""))
    full_text = "\n".join(combined_texts)

    for e_code, r_code in _BRACKET_CITATION_RE.findall(full_text):
        if e_code not in valid_entity_codes:
            _add_unique(unknown_entities, e_code)
        if (e_code, r_code) not in valid_alert_pairs:
            _add_unique(ungrounded_rule_pairs, f"{e_code}|{r_code}")

    for token in _WBS_CODE_RE.findall(full_text):
        if token not in valid_entity_codes:
            _add_unique(unknown_entities, token)

    # C. Kiểm tra đối chiếu số liệu
    cleaned_text = _clean_text_for_numeric_check(full_text)

    def _check_labeled_float(
        pattern: re.Pattern[str],
        label: str,
        expected: float,
        tolerance: float,
    ) -> None:
        nonlocal checked_numeric_items
        for m in pattern.finditer(cleaned_text):
            checked_numeric_items += 1
            reported = float(m.group(1))
            if abs(reported - expected) > tolerance:
                numeric_mismatches.append(
                    {
                        "metric": label,
                        "reported": reported,
                        "expected": expected,
                        "tolerance": tolerance,
                    }
                )

    _check_labeled_float(_PROJ_PLANNED_RE, "project.planned_pct", float(proj["planned_pct"]), 0.5)
    _check_labeled_float(_PROJ_ACTUAL_RE, "project.actual_pct", float(proj["actual_pct"]), 0.5)
    _check_labeled_float(_PROJ_HEALTH_RE, "project.health_score", float(proj["health_score"]), 0.5)
    _check_labeled_float(_PROJ_SPI_RE, "project.spi", float(proj["spi"]), 0.05)

    for m in _PROJ_ALERTS_RE.finditer(cleaned_text):
        checked_numeric_items += 1
        reported_int = int(m.group(1))
        expected_int = int(proj["total_alerts"])
        if reported_int != expected_int:
            numeric_mismatches.append(
                {
                    "metric": "project.total_alerts",
                    "reported": reported_int,
                    "expected": expected_int,
                    "tolerance": 0,
                }
            )

    for m in _GENERAL_SPI_RE.finditer(cleaned_text):
        checked_numeric_items += 1
        reported_spi = float(m.group(1))
        if not any(abs(reported_spi - valid_spi) <= 0.05 for valid_spi in all_valid_spis):
            numeric_mismatches.append(
                {
                    "metric": "spi_mention",
                    "reported": reported_spi,
                    "expected_any_of": sorted(all_valid_spis),
                    "tolerance": 0.05,
                }
            )

    # Đối chiếu % thực tế khi câu chỉ nhắc duy nhất 1 mã công việc
    for line in cleaned_text.splitlines():
        codes_on_line = sorted(set(_TASK_CODE_RE.findall(line)))
        if len(codes_on_line) == 1 and codes_on_line[0] in task_by_code:
            t_code = codes_on_line[0]
            expected_pct = float(task_by_code[t_code]["actual_pct"])
            for m in _TASK_ACTUAL_RE.finditer(line):
                checked_numeric_items += 1
                reported_pct = float(m.group(1))
                if abs(reported_pct - expected_pct) > 0.5:
                    numeric_mismatches.append(
                        {
                            "metric": f"task.{t_code}.actual_pct",
                            "reported": reported_pct,
                            "expected": expected_pct,
                            "tolerance": 0.5,
                        }
                    )

    # D. Độ phủ trích dẫn
    citation_coverage_passed = (int(proj["total_alerts"]) == 0) or (len(citations) > 0)

    issue_total = (
        len(unknown_entities)
        + len(ungrounded_rule_pairs)
        + len(numeric_mismatches)
        + (0 if citation_coverage_passed else 1)
    )
    if not summary_md.strip() or issue_total >= 3:
        status = "FAILED"
    elif issue_total > 0:
        status = "NEEDS_REVIEW"
    else:
        status = "VERIFIED"

    details: dict[str, Any] = {
        "status": status,
        "issue_count": issue_total,
        "checked_numeric_items": checked_numeric_items,
        "citation_count": len(citations),
        "citation_coverage_passed": citation_coverage_passed,
        "unknown_entities": unknown_entities,
        "ungrounded_rule_pairs": ungrounded_rule_pairs,
        "numeric_mismatches": numeric_mismatches,
        "summary_non_empty": bool(summary_md.strip()),
    }
    return status, details


def generate_and_persist_ai_report(
    db: Session,
    run_id: int,
    mode: str = "auto",
    model_name: str | None = None,
    user_id: int | None = None,
) -> AIReport:
    """Sinh báo cáo tóm tắt AI (Gemini / Ollama / Offline Fallback), chạy hậu kiểm & lưu `AIReport`."""
    run = (
        db.query(DiagnosticRun)
        .options(selectinload(DiagnosticRun.alerts), selectinload(DiagnosticRun.project))
        .filter(DiagnosticRun.id == run_id)
        .first()
    )
    if not run:
        raise ValueError(f"Không tìm thấy phiên chẩn đoán ID={run_id}.")

    snapshot, redaction_count = build_ai_input_snapshot(run)
    mode_norm = (mode or "auto").strip().lower()

    fallback_used = False
    fallback_reason: str | None = None

    if mode_norm == "offline":
        ai_output = generate_offline_narrative(snapshot)
        provider_used = "OFFLINE_RULE"
        model_used = OFFLINE_MODEL_NAME
    elif mode_norm == "gemini":
        eff_model = (model_name or settings.gemini_model).strip()
        try:
            ai_output, model_used = _call_gemini_chat(snapshot, eff_model)
            provider_used = "GEMINI"
        except Exception as exc:
            raise RuntimeError(
                f"Không thể gọi Google Gemini API (model={eff_model}): {_sanitize_error_message(str(exc))}"
            ) from exc
    elif mode_norm == "ollama":
        eff_model = (model_name or settings.ollama_model).strip()
        try:
            ai_output = _call_ollama_chat(snapshot, eff_model)
            provider_used = "OLLAMA"
            model_used = eff_model
        except Exception as exc:
            raise RuntimeError(
                f"Không thể kết nối hoặc phân tích phản hồi từ Ollama ({settings.ollama_base_url}, model={eff_model}): {_sanitize_error_message(str(exc))}"
            ) from exc
    else:  # auto
        if settings.ai_provider == "offline":
            ai_output = generate_offline_narrative(snapshot)
            provider_used = "OFFLINE_RULE"
            model_used = OFFLINE_MODEL_NAME
        elif settings.ai_provider == "gemini":
            eff_model = (model_name or settings.gemini_model).strip()
            try:
                ai_output, model_used = _call_gemini_chat(snapshot, eff_model)
                provider_used = "GEMINI"
            except Exception as exc:
                safe_err = _sanitize_error_message(str(exc))
                if not settings.ai_offline_fallback:
                    raise RuntimeError(
                        f"Google Gemini không khả dụng ({safe_err}) và AI_OFFLINE_FALLBACK đang tắt."
                    ) from exc
                ai_output = generate_offline_narrative(snapshot)
                provider_used = "OFFLINE_RULE"
                model_used = OFFLINE_MODEL_NAME
                fallback_used = True
                fallback_reason = safe_err
        else:
            eff_model = (model_name or settings.ollama_model).strip()
            try:
                ai_output = _call_ollama_chat(snapshot, eff_model)
                provider_used = "OLLAMA"
                model_used = eff_model
            except Exception as exc:
                safe_err = _sanitize_error_message(str(exc))
                if not settings.ai_offline_fallback:
                    raise RuntimeError(
                        f"Ollama không khả dụng ({safe_err}) và AI_OFFLINE_FALLBACK đang tắt."
                    ) from exc
                ai_output = generate_offline_narrative(snapshot)
                provider_used = "OFFLINE_RULE"
                model_used = OFFLINE_MODEL_NAME
                fallback_used = True
                fallback_reason = safe_err

    fact_status, fact_details = verify_ai_output(ai_output, snapshot)
    fact_details["fallback_used"] = fallback_used
    fact_details["fallback_reason"] = fallback_reason

    report = AIReport(
        run_id=run.id,
        provider=provider_used,
        model_name=model_used,
        prompt_version=settings.ai_prompt_version,
        input_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
        redaction_count=redaction_count,
        summary_md=ai_output["summary_md"],
        attention_points_json=json.dumps(ai_output["attention_points"], ensure_ascii=False),
        citations_json=json.dumps(ai_output["citations"], ensure_ascii=False),
        fact_check_status=fact_status,
        fact_check_details_json=json.dumps(fact_details, ensure_ascii=False),
        approval_status="DRAFT",
    )
    db.add(report)
    db.flush()

    db.add(
        AuditLog(
            user_id=user_id,
            action="GENERATE_AI_REPORT",
            target_type="AI_REPORT",
            target_id=report.id,
            detail_json=json.dumps(
                {
                    "run_id": run.id,
                    "project_id": run.project_id,
                    "provider": provider_used,
                    "model_name": model_used,
                    "prompt_version": settings.ai_prompt_version,
                    "redaction_count": redaction_count,
                    "fact_check_status": fact_status,
                    "fallback_used": fallback_used,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()

    return (
        db.query(AIReport)
        .options(selectinload(AIReport.run))
        .filter(AIReport.id == report.id)
        .one()
    )


def review_ai_report(
    db: Session,
    report_id: int,
    approval_status: str,
    reviewer_user_id: int,
    manager_comment: str | None = None,
    override_failed_fact_check: bool = False,
) -> AIReport:
    """Phê duyệt hoặc từ chối báo cáo AI (chỉ cho phép MANAGER hoặc ADMIN)."""
    report = (
        db.query(AIReport)
        .options(selectinload(AIReport.run))
        .filter(AIReport.id == report_id)
        .first()
    )
    if not report:
        raise LookupError(f"Không tìm thấy báo cáo AI ID={report_id}.")

    user = db.query(User).filter(User.id == reviewer_user_id, User.is_active.is_(True)).first()
    if not user:
        raise LookupError(f"Không tìm thấy người duyệt hợp lệ ID={reviewer_user_id}.")

    if user.role not in {"ADMIN", "MANAGER"}:
        raise PermissionError(
            f"Vai trò '{user.role}' không có quyền phê duyệt báo cáo AI (chỉ MANAGER hoặc ADMIN)."
        )

    if approval_status == "APPROVED" and report.fact_check_status == "FAILED":
        if not override_failed_fact_check or not (manager_comment and manager_comment.strip()):
            raise ValueError(
                "Không thể phê duyệt báo cáo AI có trạng thái hậu kiểm FAILED nếu không bật "
                "cờ xác nhận ghi đè (override_failed_fact_check=true) và nhập lý do giải trình."
            )

    prev_status = report.approval_status
    report.approval_status = approval_status
    report.approved_by = user.id
    report.approved_at = utc_now()
    report.manager_comment = manager_comment

    db.add(
        AuditLog(
            user_id=user.id,
            action="REVIEW_AI_REPORT",
            target_type="AI_REPORT",
            target_id=report.id,
            detail_json=json.dumps(
                {
                    "report_id": report.id,
                    "run_id": report.run_id,
                    "reviewer_username": user.username,
                    "reviewer_role": user.role,
                    "previous_status": prev_status,
                    "new_status": approval_status,
                    "fact_check_status": report.fact_check_status,
                    "override_failed_fact_check": override_failed_fact_check,
                    "manager_comment": manager_comment,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.commit()
    db.refresh(report)
    return report
