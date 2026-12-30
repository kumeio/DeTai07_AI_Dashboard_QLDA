"""Khởi tạo bộ dữ liệu mẫu giả lập (ẩn danh) ngành Xây dựng – Giao thông Miền Nam.

Đặc điểm bộ dữ liệu:
- Tuân thủ Mục X đề cương: 100% giả lập/ẩn danh, không dùng dữ liệu nội bộ thật.
- Gồm 05 người dùng (4 vai trò), 02 dự án mẫu (8 hạng mục, 32 công việc) và nhật ký 8 tuần.
- Dự án 1 (DA-GT-2026-01) gài sẵn đầy đủ kịch bản kiểm chứng cả 10 quy tắc R01–R10 tại ngày 2026-04-20.
- Dự án 2 (DA-XD-2026-02) có tiến độ tốt (SPI > 1.0) để đối chiếu đa dự án trên Dashboard.
- Có tính idempotent: chạy lại nhiều lần không nhân bản dữ liệu; hỗ trợ --reset để tạo mới hoàn toàn.
"""

from __future__ import annotations

import argparse
import json
from datetime import date

from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, SessionLocal, engine, init_db
from app.models import AuditLog, ProgressLog, Project, Task, User, WorkItem

DEFAULT_AS_OF_DATE = settings.default_as_of_date


def _get_or_create_users(db: Session) -> dict[str, User]:
    users_spec = [
        ("admin", "Quản trị Hệ thống", "ADMIN", "Phòng CNTT"),
        ("manager_nam", "Nguyễn Hoàng Nam", "MANAGER", "Phòng Quản lý Dự án"),
        ("eng_an", "KS. Nguyễn Minh An", "ENGINEER", "Đội Thi công Giao thông 01"),
        ("eng_binh", "KS. Trần Quốc Bình", "ENGINEER", "Đội Thi công Hạ tầng 02"),
        ("viewer_bgd", "Đại diện Ban Giám đốc", "VIEWER", "Ban Điều hành"),
    ]
    user_map: dict[str, User] = {}
    for username, full_name, role, dept in users_spec:
        u = db.query(User).filter(User.username == username).first()
        if not u:
            u = User(username=username, full_name=full_name, role=role, department=dept)
            db.add(u)
            db.flush()
        user_map[username] = u
    return user_map


def _seed_project_1(db: Session, users: dict[str, User]) -> Project:
    """Dự án 1: Nâng cấp Tuyến đường Giao thông & Hệ thống Thoát nước Khu vực A (5 HM, 22 task)."""
    existing = db.query(Project).filter(Project.code == "DA-GT-2026-01").first()
    if existing:
        return existing

    project = Project(
        code="DA-GT-2026-01",
        name="Nâng cấp Tuyến đường Giao thông & Hệ thống Thoát nước Khu vực A",
        location="Khu vực A – Tuyến ĐH.07 (Dữ liệu giả lập)",
        client_code="CDT-MN-001",
        planned_start=date(2026, 2, 23),
        planned_end=date(2026, 6, 28),
        budget_vnd=18_500_000_000.0,
        status="DELAYED",
        description=(
            "Dự án giả lập phục vụ thực tập Đề tài 07: nâng cấp 2,4km tuyến đường giao thông "
            "kèm hệ thống cống hộp thoát nước, móng cấp phối đá dăm, bê tông nhựa và chiếu sáng."
        ),
    )
    db.add(project)
    db.flush()

    work_items_spec = [
        ("HM-01", "Chuẩn bị mặt bằng & Khảo sát địa hình", 10.0, 1),
        ("HM-02", "Đào đắp nền đường & Hệ thống cống thoát nước", 30.0, 2),
        ("HM-03", "Thi công móng cấp phối & Mặt đường bê tông nhựa", 35.0, 3),
        ("HM-04", "Hệ thống chiếu sáng, vỉa hè & An toàn giao thông", 15.0, 4),
        ("HM-05", "Kiểm định chất lượng, hoàn công & Nghiệm thu bàn giao", 10.0, 5),
    ]
    wi_map: dict[str, WorkItem] = {}
    for code, name, weight, order in work_items_spec:
        wi = WorkItem(
            project_id=project.id,
            code=code,
            name=name,
            weight_pct=weight,
            sort_order=order,
        )
        db.add(wi)
        db.flush()
        wi_map[code] = wi

    # Mỗi hạng mục có tổng trọng số công việc con = 100%
    tasks_spec = [
        # HM-01 (30 + 35 + 35 = 100)
        {
            "wi": "HM-01", "code": "T-01", "name": "Khảo sát đo đạc & cắm cọc tim tuyến",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 2, 23), "p_end": date(2026, 3, 2),
            "a_start": date(2026, 2, 23), "a_end": date(2026, 3, 2), "weight": 30.0, "pct": 100.0,
            "p_qty": 2400, "a_qty": 2400, "unit": "m", "p_cost": 320_000_000, "a_cost": 315_000_000,
            "pred": None, "status": "COMPLETED", "blocked": None, "note": "Hoàn thành đúng hạn.",
        },
        {
            "wi": "HM-01", "code": "T-02", "name": "Phát quang, dọn dẹp mặt bằng & lập lán trại",
            "assignee": "Đội Thi công số 1", "p_start": date(2026, 3, 2), "p_end": date(2026, 3, 10),
            "a_start": date(2026, 3, 2), "a_end": date(2026, 3, 10), "weight": 35.0, "pct": 100.0,
            "p_qty": 12000, "a_qty": 12000, "unit": "m2", "p_cost": 540_000_000, "a_cost": 530_000_000,
            "pred": "T-01", "status": "COMPLETED", "blocked": None, "note": "Bàn giao mặt bằng sạch.",
        },
        {
            "wi": "HM-01", "code": "T-03", "name": "Lắp đặt rào chắn, biển báo & phân luồng thi công",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 3, 6), "p_end": date(2026, 3, 14),
            "a_start": date(2026, 3, 6), "a_end": date(2026, 3, 13), "weight": 35.0, "pct": 100.0,
            "p_qty": 1, "a_qty": 1, "unit": "gói", "p_cost": 410_000_000, "a_cost": 405_000_000,
            "pred": "T-01", "status": "COMPLETED", "blocked": None, "note": "Vượt tiến độ 1 ngày.",
        },
        # HM-02 (15 + 15 + 25 + 15 + 15 + 15 = 100)
        {
            "wi": "HM-02", "code": "T-04", "name": "Đào bóc đất hữu cơ & khuôn đường",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 3, 9), "p_end": date(2026, 3, 25),
            "a_start": date(2026, 3, 9), "a_end": date(2026, 3, 25), "weight": 15.0, "pct": 100.0,
            "p_qty": 6800, "a_qty": 6800, "unit": "m3", "p_cost": 890_000_000, "a_cost": 900_000_000,
            "pred": "T-02", "status": "COMPLETED", "blocked": None, "note": "Đã nghiệm thu hố đào.",
        },
        {
            "wi": "HM-02", "code": "T-05", "name": "Đắp đất nền đường đạt độ chặt K95",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 3, 20), "p_end": date(2026, 4, 8),
            "a_start": date(2026, 3, 20), "a_end": date(2026, 4, 8), "weight": 15.0, "pct": 100.0,
            "p_qty": 5400, "a_qty": 5400, "unit": "m3", "p_cost": 1_120_000_000, "a_cost": 1_110_000_000,
            "pred": "T-04", "status": "COMPLETED", "blocked": None, "note": "Đạt thí nghiệm K95.",
        },
        {
            # R01 (Quá hạn 9 ngày) + R02 (SV=-28%) + nguồn gốc R06 cho T-09
            "wi": "HM-02", "code": "T-06", "name": "Lắp đặt tuyến cống hộp bê tông cốt thép D1200",
            "assignee": "KS. Trần Quốc Bình", "p_start": date(2026, 3, 23), "p_end": date(2026, 4, 11),
            "a_start": date(2026, 3, 25), "a_end": None, "weight": 25.0, "pct": 72.0,
            "p_qty": 950, "a_qty": 684, "unit": "md", "p_cost": 1_850_000_000, "a_cost": 1_480_000_000,
            "pred": "T-04", "status": "IN_PROGRESS", "blocked": None,
            "note": "Chậm do nhà cung cấp giao đốt cống đúc sẵn trễ và mưa lớn 2 ngày.",
        },
        {
            # R02 (SV nghiêm trọng ~ -40%)
            "wi": "HM-02", "code": "T-07", "name": "Xây dựng hố ga thu nước & đấu nối ngang đường",
            "assignee": "KS. Trần Quốc Bình", "p_start": date(2026, 4, 1), "p_end": date(2026, 4, 28),
            "a_start": date(2026, 4, 4), "a_end": None, "weight": 15.0, "pct": 30.0,
            "p_qty": 40, "a_qty": 12, "unit": "cái", "p_cost": 720_000_000, "a_cost": 260_000_000,
            "pred": "T-06", "status": "IN_PROGRESS", "blocked": None,
            "note": "Phụ thuộc tiến độ lắp cống D1200 đoạn Km0+800 - Km1+500.",
        },
        {
            # R09 (Bất thường giảm % từ 50% xuống 42%) + R02
            "wi": "HM-02", "code": "T-08", "name": "Gia cố taluy & đổ bê tông rãnh biên dọc tuyến",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 4, 2), "p_end": date(2026, 4, 29),
            "a_start": date(2026, 4, 3), "a_end": None, "weight": 15.0, "pct": 42.0,
            "p_qty": 1800, "a_qty": 756, "unit": "md", "p_cost": 680_000_000, "a_cost": 350_000_000,
            "pred": "T-05", "status": "IN_PROGRESS", "blocked": None,
            "note": "Điều chỉnh giảm khối lượng đạt do 140md bê tông rãnh biên cần xử lý lại mặt.",
        },
        {
            # R06 (Tác động dây chuyền: kế nhiệm của T-06, sắp khởi công sau 3 ngày)
            "wi": "HM-02", "code": "T-09", "name": "Lu lèn nền đường K98 & nghiệm thu chuyển bước",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 4, 23), "p_end": date(2026, 5, 8),
            "a_start": None, "a_end": None, "weight": 15.0, "pct": 0.0,
            "p_qty": 14400, "a_qty": 0, "unit": "m2", "p_cost": 640_000_000, "a_cost": 0,
            "pred": "T-06", "status": "NOT_STARTED", "blocked": None,
            "note": "Chờ hoàn tất lấp hoàn trả tuyến cống T-06 để lu lèn đại trà.",
        },
        # HM-03 (15 + 20 + 20 + 15 + 15 + 15 = 100)
        {
            # R04 (Trễ khởi công 6 ngày, 0%)
            "wi": "HM-03", "code": "T-10", "name": "Vận chuyển & tập kết đá dăm cấp phối về bãi",
            "assignee": "KS. Trần Quốc Bình", "p_start": date(2026, 4, 14), "p_end": date(2026, 4, 26),
            "a_start": None, "a_end": None, "weight": 15.0, "pct": 0.0,
            "p_qty": 4200, "a_qty": 0, "unit": "m3", "p_cost": 1_050_000_000, "a_cost": 0,
            "pred": "T-05", "status": "NOT_STARTED", "blocked": None,
            "note": "Chưa chốt lịch xe tải vận chuyển từ mỏ đá.",
        },
        {
            # R02 (SV = -25%, SPI = 0.50)
            "wi": "HM-03", "code": "T-11", "name": "Thi công lớp móng cấp phối đá dăm Dmax37.5",
            "assignee": "KS. Trần Quốc Bình", "p_start": date(2026, 4, 6), "p_end": date(2026, 5, 4),
            "a_start": date(2026, 4, 8), "a_end": None, "weight": 20.0, "pct": 25.0,
            "p_qty": 3600, "a_qty": 900, "unit": "m3", "p_cost": 1_620_000_000, "a_cost": 430_000_000,
            "pred": "T-05", "status": "IN_PROGRESS", "blocked": None,
            "note": "Thiếu 01 xe lu rung 16T nên năng suất rải đạt thấp hơn kế hoạch.",
        },
        {
            # R03 (Nguy cơ chậm SV=-9.5%) + R05 (Đình trệ cập nhật 11 ngày kể từ 2026-04-09)
            "wi": "HM-03", "code": "T-12", "name": "Thi công lớp móng cấp phối đá dăm loại 1",
            "assignee": "Đội Thi công số 1", "p_start": date(2026, 4, 8), "p_end": date(2026, 5, 10),
            "a_start": date(2026, 4, 9), "a_end": None, "weight": 20.0, "pct": 28.0,
            "p_qty": 2800, "a_qty": 784, "unit": "m3", "p_cost": 1_540_000_000, "a_cost": 450_000_000,
            "pred": "T-11", "status": "IN_PROGRESS", "blocked": None,
            "note": "Đang thi công phân đoạn Km0+000 - Km0+700.",
        },
        {
            # R10 (BLOCKED từ 2026-04-14, 6 ngày > 3 ngày) + góp phần R08 cho KS. Trần Quốc Bình
            "wi": "HM-03", "code": "T-13", "name": "Tưới nhựa thấm bám & hoàn thiện lề đường đoạn 1",
            "assignee": "KS. Trần Quốc Bình", "p_start": date(2026, 4, 10), "p_end": date(2026, 5, 12),
            "a_start": date(2026, 4, 10), "a_end": None, "weight": 15.0, "pct": 15.0,
            "p_qty": 12000, "a_qty": 1800, "unit": "m2", "p_cost": 880_000_000, "a_cost": 140_000_000,
            "pred": "T-11", "status": "BLOCKED", "blocked": date(2026, 4, 14),
            "note": "Vướng 02 trụ điện hạ thế chưa di dời tại Km1+200, đã gửi công văn điện lực.",
        },
        {
            "wi": "HM-03", "code": "T-14", "name": "Thảm bê tông nhựa nóng hạt thô C19 (dày 7cm)",
            "assignee": "Đội Thi công số 2", "p_start": date(2026, 5, 10), "p_end": date(2026, 5, 26),
            "a_start": None, "a_end": None, "weight": 15.0, "pct": 0.0,
            "p_qty": 14400, "a_qty": 0, "unit": "m2", "p_cost": 2_250_000_000, "a_cost": 0,
            "pred": "T-12", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        {
            "wi": "HM-03", "code": "T-15", "name": "Thảm bê tông nhựa nóng hạt mịn C12.5 (dày 5cm)",
            "assignee": "Đội Thi công số 2", "p_start": date(2026, 5, 27), "p_end": date(2026, 6, 8),
            "a_start": None, "a_end": None, "weight": 15.0, "pct": 0.0,
            "p_qty": 14400, "a_qty": 0, "unit": "m2", "p_cost": 1_820_000_000, "a_cost": 0,
            "pred": "T-14", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        # HM-04 (30 + 30 + 20 + 20 = 100)
        {
            # R03 (SV = -9.3%)
            "wi": "HM-04", "code": "T-16", "name": "Đào rãnh cáp ngầm & đúc móng trụ đèn chiếu sáng",
            "assignee": "KS. Lê Văn Cường", "p_start": date(2026, 4, 12), "p_end": date(2026, 5, 6),
            "a_start": date(2026, 4, 13), "a_end": None, "weight": 30.0, "pct": 24.0,
            "p_qty": 65, "a_qty": 16, "unit": "móng", "p_cost": 610_000_000, "a_cost": 155_000_000,
            "pred": "T-05", "status": "IN_PROGRESS", "blocked": None,
            "note": "Một số vị trí vướng cáp viễn thông ngầm phải đào thủ công.",
        },
        {
            "wi": "HM-04", "code": "T-17", "name": "Lắp đặt bó vỉa bê tông & lát gạch vỉa hè",
            "assignee": "Đội Thi công số 3", "p_start": date(2026, 5, 2), "p_end": date(2026, 5, 28),
            "a_start": None, "a_end": None, "weight": 30.0, "pct": 0.0,
            "p_qty": 3600, "a_qty": 0, "unit": "m2", "p_cost": 920_000_000, "a_cost": 0,
            "pred": "T-16", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        {
            "wi": "HM-04", "code": "T-18", "name": "Lắp dựng trụ đèn LED & đấu nối tủ điều khiển",
            "assignee": "KS. Lê Văn Cường", "p_start": date(2026, 5, 20), "p_end": date(2026, 6, 6),
            "a_start": None, "a_end": None, "weight": 20.0, "pct": 0.0,
            "p_qty": 65, "a_qty": 0, "unit": "trụ", "p_cost": 790_000_000, "a_cost": 0,
            "pred": "T-16", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        {
            "wi": "HM-04", "code": "T-19", "name": "Sơn vạch kẻ đường phản quang & lắp biển báo ATGT",
            "assignee": "Đội Thi công số 3", "p_start": date(2026, 6, 7), "p_end": date(2026, 6, 16),
            "a_start": None, "a_end": None, "weight": 20.0, "pct": 0.0,
            "p_qty": 1, "a_qty": 0, "unit": "gói", "p_cost": 340_000_000, "a_cost": 0,
            "pred": "T-15", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        # HM-05 (35 + 35 + 30 = 100)
        {
            "wi": "HM-05", "code": "T-20", "name": "Thí nghiệm kiểm định độ chặt & khoan mẫu bê tông nhựa",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 6, 9), "p_end": date(2026, 6, 18),
            "a_start": None, "a_end": None, "weight": 35.0, "pct": 0.0,
            "p_qty": 24, "a_qty": 0, "unit": "mẫu", "p_cost": 180_000_000, "a_cost": 0,
            "pred": "T-15", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        {
            "wi": "HM-05", "code": "T-21", "name": "Lập hồ sơ hoàn công & bản vẽ hoàn công toàn tuyến",
            "assignee": "KS. Nguyễn Minh An", "p_start": date(2026, 6, 15), "p_end": date(2026, 6, 24),
            "a_start": None, "a_end": None, "weight": 35.0, "pct": 0.0,
            "p_qty": 1, "a_qty": 0, "unit": "bộ", "p_cost": 150_000_000, "a_cost": 0,
            "pred": "T-20", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
        {
            "wi": "HM-05", "code": "T-22", "name": "Nghiệm thu tổng thể & bàn giao đưa vào sử dụng",
            "assignee": "Nguyễn Hoàng Nam", "p_start": date(2026, 6, 25), "p_end": date(2026, 6, 28),
            "a_start": None, "a_end": None, "weight": 30.0, "pct": 0.0,
            "p_qty": 1, "a_qty": 0, "unit": "hồ sơ", "p_cost": 120_000_000, "a_cost": 0,
            "pred": "T-21", "status": "NOT_STARTED", "blocked": None, "note": None,
        },
    ]

    task_map: dict[str, Task] = {}
    for item in tasks_spec:
        t = Task(
            work_item_id=wi_map[item["wi"]].id,
            code=item["code"],
            name=item["name"],
            assignee_name=item["assignee"],
            planned_start=item["p_start"],
            planned_end=item["p_end"],
            actual_start=item["a_start"],
            actual_end=item["a_end"],
            weight_pct=item["weight"],
            actual_progress_pct=item["pct"],
            planned_qty=float(item["p_qty"]),
            actual_qty=float(item["a_qty"]),
            unit=item["unit"],
            planned_cost_vnd=float(item["p_cost"]),
            actual_cost_vnd=float(item["a_cost"]),
            status=item["status"],
            blocked_since=item["blocked"],
            issue_note=item["note"],
        )
        db.add(t)
        db.flush()
        task_map[item["code"]] = t

    # Gán quan hệ tiền nhiệm sau khi tất cả task đã có ID
    for item in tasks_spec:
        if item["pred"]:
            task_map[item["code"]].predecessor_task_id = task_map[item["pred"]].id

    # Nhật ký tiến độ 8 tuần (2026-03-02 -> 2026-04-20) phục vụ S-Curve & quy tắc R05/R09
    eng_an = users["eng_an"].id
    eng_binh = users["eng_binh"].id
    logs_spec = [
        # Tuần 1-2: HM-01
        ("T-01", date(2026, 3, 2), 100.0, 2400, "Nắng ráo", "Hoàn thành cắm cọc.", eng_an),
        ("T-02", date(2026, 3, 6), 55.0, 6600, "Nắng ráo", "Phát quang 55% tuyến.", eng_an),
        ("T-02", date(2026, 3, 10), 100.0, 12000, "Nắng ráo", "Xong toàn bộ mặt bằng.", eng_an),
        ("T-03", date(2026, 3, 9), 50.0, 0.5, "Nắng ráo", "Đã lắp rào chắn đoạn đầu tuyến.", eng_an),
        ("T-03", date(2026, 3, 13), 100.0, 1.0, "Nắng ráo", "Hoàn tất phân luồng.", eng_an),
        # Tuần 3-5: T-04, T-05
        ("T-04", date(2026, 3, 16), 45.0, 3060, "Nắng ráo", "Đào khuôn đường thuận lợi.", eng_an),
        ("T-04", date(2026, 3, 23), 85.0, 5780, "Có mưa nhẹ", "Gần hoàn tất đoạn cuối.", eng_an),
        ("T-04", date(2026, 3, 25), 100.0, 6800, "Nắng ráo", "Nghiệm thu hố đào đạt.", eng_an),
        ("T-05", date(2026, 3, 23), 20.0, 1080, "Nắng ráo", "Đắp lớp 1 nền K95.", eng_an),
        ("T-05", date(2026, 3, 30), 58.0, 3132, "Nắng ráo", "Đạt tiến độ kế hoạch.", eng_an),
        ("T-05", date(2026, 4, 6), 92.0, 4968, "Nắng ráo", "Kiểm tra thí nghiệm K95.", eng_an),
        ("T-05", date(2026, 4, 8), 100.0, 5400, "Nắng ráo", "Hoàn thành đắp đất K95.", eng_an),
        # Tuần 5-8: T-06 (Quá hạn R01)
        ("T-06", date(2026, 3, 30), 22.0, 209, "Nắng ráo", "Bắt đầu hạ đốt cống đoạn đầu.", eng_binh),
        ("T-06", date(2026, 4, 6), 44.0, 418, "Mưa lớn chiều", "Chậm giao đốt cống đúc sẵn.", eng_binh),
        ("T-06", date(2026, 4, 13), 60.0, 570, "Có mưa rào", "Đã quá hạn kế hoạch 11/04.", eng_binh),
        ("T-06", date(2026, 4, 20), 72.0, 684, "Nắng ráo", "Tăng ca cẩu lắp bổ sung.", eng_binh),
        # T-07 (Chậm nghiêm trọng R02)
        ("T-07", date(2026, 4, 6), 10.0, 4, "Nắng ráo", "Thi công 4 hố ga đầu tuyến.", eng_binh),
        ("T-07", date(2026, 4, 13), 20.0, 8, "Mưa rào", "Chờ cống T-06 để đấu nối.", eng_binh),
        ("T-07", date(2026, 4, 20), 30.0, 12, "Nắng ráo", "Tiến độ chậm so với kế hoạch.", eng_binh),
        # T-08 (Bất thường giảm % R09: 50% -> 42%)
        ("T-08", date(2026, 4, 6), 22.0, 396, "Nắng ráo", "Đổ bê tông rãnh biên đoạn 1.", eng_an),
        ("T-08", date(2026, 4, 13), 50.0, 900, "Nắng ráo", "Hoàn thành 900md rãnh biên.", eng_an),
        ("T-08", date(2026, 4, 19), 42.0, 756, "Nắng ráo", "Giảm khối lượng đạt do 140md rãnh biên phải làm lại sau kiểm định.", eng_an),
        # T-11 (Chậm nghiêm trọng R02)
        ("T-11", date(2026, 4, 13), 14.0, 504, "Nắng ráo", "Rải cấp phối đoạn 1.", eng_binh),
        ("T-11", date(2026, 4, 20), 25.0, 900, "Nắng ráo", "Thiếu xe lu rung bổ sung.", eng_binh),
        # T-12 (Đình trệ cập nhật R05: log cuối từ 2026-04-09, cách 2026-04-20 đúng 11 ngày!)
        ("T-12", date(2026, 4, 9), 28.0, 784, "Nắng ráo", "Báo cáo đợt đầu, chưa cập nhật thêm.", eng_an),
        # T-13 (BLOCKED từ 2026-04-14 -> R10)
        ("T-13", date(2026, 4, 13), 15.0, 1800, "Nắng ráo", "Đã xử lý lề đoạn đầu.", eng_binh),
        ("T-13", date(2026, 4, 14), 15.0, 1800, "Nắng ráo", "Tạm dừng do vướng 02 trụ điện hạ thế tại Km1+200.", eng_binh),
        # T-16 (Nguy cơ chậm R03)
        ("T-16", date(2026, 4, 15), 12.0, 8, "Nắng ráo", "Đào móng 8 trụ đầu tuyến.", eng_an),
        ("T-16", date(2026, 4, 20), 24.0, 16, "Nắng ráo", "Gặp cáp ngầm viễn thông cần đào tay.", eng_an),
    ]
    for code, r_date, r_pct, r_qty, weather, issue, uid in logs_spec:
        db.add(
            ProgressLog(
                task_id=task_map[code].id,
                report_date=r_date,
                reported_pct=r_pct,
                reported_qty=float(r_qty),
                weather_note=weather,
                issue_note=issue,
                source_type="SEED",
                source_ref=f"seed_data:DA-GT-2026-01:{code}:{r_date.isoformat()}",
                created_by=uid,
            )
        )

    return project


def _seed_project_2(db: Session, users: dict[str, User]) -> Project:
    """Dự án 2: Cải tạo Nhà xưởng & Hạ tầng Kỹ thuật Lô B (3 HM, 10 task, tiến độ tốt)."""
    existing = db.query(Project).filter(Project.code == "DA-XD-2026-02").first()
    if existing:
        return existing

    project = Project(
        code="DA-XD-2026-02",
        name="Cải tạo Nhà xưởng & Hạ tầng Kỹ thuật Lô B",
        location="Khu công nghiệp Lô B (Dữ liệu giả lập)",
        client_code="CDT-MN-002",
        planned_start=date(2026, 3, 9),
        planned_end=date(2026, 5, 30),
        budget_vnd=9_200_000_000.0,
        status="ACTIVE",
        description="Dự án đối chiếu có tiến độ ổn định (SPI > 1.0) phục vụ so sánh đa dự án.",
    )
    db.add(project)
    db.flush()

    work_items_spec = [
        ("HM-B01", "Tháo dỡ, gia cố kết cấu móng & khung thép", 25.0, 1),
        ("HM-B02", "Cải tạo mái tôn, nền epoxy & hệ thống MEP", 45.0, 2),
        ("HM-B03", "Sân bãi nội bộ, PCCC & Nghiệm thu bàn giao", 30.0, 3),
    ]
    wi_map: dict[str, WorkItem] = {}
    for code, name, weight, order in work_items_spec:
        wi = WorkItem(
            project_id=project.id,
            code=code,
            name=name,
            weight_pct=weight,
            sort_order=order,
        )
        db.add(wi)
        db.flush()
        wi_map[code] = wi

    tasks_spec = [
        # HM-B01 (30 + 35 + 35 = 100)
        ("HM-B01", "TB-01", "Tháo dỡ mái cũ & vách ngăn xuống cấp", "KS. Phạm Đức Huy", date(2026, 3, 9), date(2026, 3, 18), date(2026, 3, 9), date(2026, 3, 17), 30.0, 100.0, None, "COMPLETED"),
        ("HM-B01", "TB-02", "Gia cố móng cột & bu lông neo", "KS. Phạm Đức Huy", date(2026, 3, 18), date(2026, 3, 30), date(2026, 3, 18), date(2026, 3, 29), 35.0, 100.0, "TB-01", "COMPLETED"),
        ("HM-B01", "TB-03", "Sơn chống rỉ & bổ sung xà gồ khung thép", "Đội Cơ khí 01", date(2026, 3, 28), date(2026, 4, 10), date(2026, 3, 28), date(2026, 4, 9), 35.0, 100.0, "TB-02", "COMPLETED"),
        # HM-B02 (25 + 25 + 25 + 25 = 100)
        ("HM-B02", "TB-04", "Lợp mái tôn cách nhiệt PU toàn xưởng", "Đội Cơ khí 01", date(2026, 4, 8), date(2026, 4, 24), date(2026, 4, 8), None, 25.0, 82.0, "TB-03", "IN_PROGRESS"),
        ("HM-B02", "TB-05", "Xử lý khe co giãn & mài phẳng nền bê tông", "KS. Phạm Đức Huy", date(2026, 4, 10), date(2026, 4, 28), date(2026, 4, 10), None, 25.0, 62.0, "TB-03", "IN_PROGRESS"),
        ("HM-B02", "TB-06", "Thi công sơn phủ nền Epoxy 3 lớp", "Đội Hoàn thiện 02", date(2026, 4, 26), date(2026, 5, 10), None, None, 25.0, 0.0, "TB-05", "NOT_STARTED"),
        ("HM-B02", "TB-07", "Cải tạo hệ thống điện động lực & thông gió", "KS. Lê Văn Cường", date(2026, 4, 12), date(2026, 5, 8), date(2026, 4, 12), None, 25.0, 38.0, "TB-03", "IN_PROGRESS"),
        # HM-B03 (35 + 35 + 30 = 100)
        ("HM-B03", "TB-08", "Bê tông hóa sân bãi & rãnh thu nước nội bộ", "Đội Hoàn thiện 02", date(2026, 5, 2), date(2026, 5, 18), None, None, 35.0, 0.0, "TB-04", "NOT_STARTED"),
        ("HM-B03", "TB-09", "Lắp đặt kiểm định hệ thống PCCC nhà xưởng", "KS. Lê Văn Cường", date(2026, 5, 9), date(2026, 5, 23), None, None, 35.0, 0.0, "TB-07", "NOT_STARTED"),
        ("HM-B03", "TB-10", "Vệ sinh công nghiệp & nghiệm thu bàn giao", "Nguyễn Hoàng Nam", date(2026, 5, 24), date(2026, 5, 30), None, None, 30.0, 0.0, "TB-09", "NOT_STARTED"),
    ]
    tmap: dict[str, Task] = {}
    for wi_code, code, name, assignee, ps, pe, a_s, a_e, w, pct, _pred, st in tasks_spec:
        t = Task(
            work_item_id=wi_map[wi_code].id,
            code=code,
            name=name,
            assignee_name=assignee,
            planned_start=ps,
            planned_end=pe,
            actual_start=a_s,
            actual_end=a_e,
            weight_pct=w,
            actual_progress_pct=pct,
            planned_qty=100.0,
            actual_qty=pct,
            unit="%",
            planned_cost_vnd=920_000_000.0,
            actual_cost_vnd=920_000_000.0 * (pct / 100.0),
            status=st,
        )
        db.add(t)
        db.flush()
        tmap[code] = t

    for item in tasks_spec:
        if item[10]:
            tmap[item[1]].predecessor_task_id = tmap[item[10]].id

    eng_an = users["eng_an"].id
    logs_p2 = [
        ("TB-01", date(2026, 3, 17), 100.0),
        ("TB-02", date(2026, 3, 23), 48.0),
        ("TB-02", date(2026, 3, 29), 100.0),
        ("TB-03", date(2026, 4, 6), 72.0),
        ("TB-03", date(2026, 4, 9), 100.0),
        ("TB-04", date(2026, 4, 13), 40.0),
        ("TB-04", date(2026, 4, 20), 82.0),
        ("TB-05", date(2026, 4, 13), 24.0),
        ("TB-05", date(2026, 4, 20), 62.0),
        ("TB-07", date(2026, 4, 16), 18.0),
        ("TB-07", date(2026, 4, 20), 38.0),
    ]
    for code, r_date, r_pct in logs_p2:
        db.add(
            ProgressLog(
                task_id=tmap[code].id,
                report_date=r_date,
                reported_pct=r_pct,
                reported_qty=r_pct,
                weather_note="Thuận lợi",
                issue_note="Thi công đúng/vượt tiến độ kế hoạch.",
                source_type="SEED",
                source_ref=f"seed_data:DA-XD-2026-02:{code}:{r_date.isoformat()}",
                created_by=eng_an,
            )
        )

    return project


def seed_database(db: Session, reset: bool = False) -> dict[str, int]:
    """Khởi tạo và nạp bộ dữ liệu mẫu (an toàn khi gọi lặp lại)."""
    if reset:
        Base.metadata.drop_all(bind=db.get_bind())
        init_db(db.get_bind())

    users = _get_or_create_users(db)
    existed_before = db.query(Project).count()

    _seed_project_1(db, users)
    _seed_project_2(db, users)

    if existed_before == 0:
        db.add(
            AuditLog(
                user_id=users["admin"].id,
                action="SEED_SAMPLE_DATA",
                target_type="SYSTEM",
                target_id=None,
                detail_json=json.dumps(
                    {
                        "projects": ["DA-GT-2026-01", "DA-XD-2026-02"],
                        "default_as_of_date": DEFAULT_AS_OF_DATE.isoformat(),
                        "anonymized": True,
                    },
                    ensure_ascii=False,
                ),
            )
        )

    db.commit()

    return {
        "users": db.query(User).count(),
        "projects": db.query(Project).count(),
        "work_items": db.query(WorkItem).count(),
        "tasks": db.query(Task).count(),
        "progress_logs": db.query(ProgressLog).count(),
        "audit_logs": db.query(AuditLog).count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Khởi tạo dữ liệu mẫu Đề tài 07")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Xóa trắng và tạo lại toàn bộ 9 bảng + dữ liệu mẫu từ đầu",
    )
    args = parser.parse_args()

    init_db(engine)
    with SessionLocal() as db:
        counts = seed_database(db, reset=args.reset)
    print("Đã nạp dữ liệu mẫu thành công:", json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
