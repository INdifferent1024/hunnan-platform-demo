from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.errors import BusinessError, ErrorCode
from app.db.base import utcnow
from app.models import (
    Appointment,
    AppointmentStatus,
    Demand,
    DemandStatus,
    Docking,
    DockingFile,
    DockingLog,
    DockingMessage,
    DockingStatus,
    Role,
    User,
)
from app.models.enums import DOCKING_STATUS_LABELS
from app.services.access import can_operate_docking, is_admin, user_team
from app.services.notification_service import notify

STATUS_ORDER = {
    DockingStatus.CLAIMED.value: 0,
    DockingStatus.NEGOTIATING.value: 1,
    DockingStatus.SIGNED.value: 2,
    DockingStatus.COMPLETED.value: 3,
}
DEMAND_BY_DOCKING = {
    DockingStatus.CLAIMED.value: DemandStatus.CLAIMED.value,
    DockingStatus.NEGOTIATING.value: DemandStatus.NEGOTIATING.value,
    DockingStatus.SIGNED.value: DemandStatus.SIGNED.value,
    DockingStatus.COMPLETED.value: DemandStatus.COMPLETED.value,
}


def require_participant(db: Session, docking: Docking, user: User) -> None:
    if not can_operate_docking(db, docking, user):
        raise BusinessError(ErrorCode.DOCKING_FORBIDDEN, "你不是该对接的参与方", 403)


def transition(db: Session, docking: Docking, to_status: str, note: str, user: User) -> Docking:
    require_participant(db, docking, user)
    if to_status not in STATUS_ORDER:
        raise BusinessError(ErrorCode.DOCKING_STATE_INVALID, "无效的对接状态", 422)

    current = STATUS_ORDER.get(docking.status, 0)
    target = STATUS_ORDER[to_status]
    if target == current:
        raise BusinessError(ErrorCode.DOCKING_STATE_INVALID, "对接已处于该状态", 409)
    if target < current:
        raise BusinessError(ErrorCode.DOCKING_STATE_INVALID, "对接状态只能向前流转，不能回退", 409)
    if target > current + 1 and not is_admin(user):
        raise BusinessError(
            ErrorCode.DOCKING_STATE_INVALID,
            "对接状态需按「已认领 → 洽谈中 → 已签约 → 已结题」逐级流转",
            409,
        )

    if to_status in (DockingStatus.SIGNED.value, DockingStatus.COMPLETED.value):
        demand = db.get(Demand, docking.demand_id)
        if user.role == Role.TEAM.value and not is_admin(user):
            raise BusinessError(ErrorCode.DOCKING_FORBIDDEN, "签约与结题需由企业方或科技园确认", 403)
        if not is_admin(user) and demand and demand.user_id != user.id:
            raise BusinessError(ErrorCode.DOCKING_FORBIDDEN, "签约与结题需由需求发布方确认", 403)

    now = utcnow()
    previous = docking.status
    docking.status = to_status
    docking.contact_exchanged = True
    docking.last_action = note or f"状态变更为{DOCKING_STATUS_LABELS.get(to_status, to_status)}"
    demand = db.get(Demand, docking.demand_id)
    if demand:
        demand.status = DEMAND_BY_DOCKING[to_status]

    db.add(
        DockingLog(
            docking_id=docking.id,
            from_status=previous,
            to_status=to_status,
            action="状态流转",
            note=note,
            operator_id=user.id,
            created_at=now,
        )
    )

    counterpart_id = None
    if demand:
        if user.id == demand.user_id:
            counterpart_id = docking.team.user_id if docking.team else None
        else:
            counterpart_id = demand.user_id
    notify(
        db,
        counterpart_id,
        "对接状态更新",
        f"「{demand.title if demand else ''}」对接状态变更为 {DockingStatus(to_status)}。",
        "docking",
        f"/dockings/{docking.id}",
    )
    db.flush()
    return docking


def add_message(db: Session, docking: Docking, user: User, content: str) -> DockingMessage:
    require_participant(db, docking, user)
    item = DockingMessage(
        docking_id=docking.id, sender_id=user.id, content=content, created_at=utcnow()
    )
    db.add(item)
    db.flush()
    return item


def add_file(
    db: Session,
    docking: Docking,
    user: User,
    filename: str,
    url: str,
    size: int,
    content_type: str,
) -> DockingFile:
    require_participant(db, docking, user)
    item = DockingFile(
        docking_id=docking.id,
        uploader_id=user.id,
        filename=filename,
        url=url,
        size=size,
        content_type=content_type,
        created_at=utcnow(),
    )
    db.add(item)
    db.flush()
    return item


def propose_appointment(
    db: Session,
    docking: Docking,
    user: User,
    scheduled_at: datetime,
    place: str,
    mode: str,
    note: str,
) -> Appointment:
    require_participant(db, docking, user)
    if scheduled_at.tzinfo is not None:
        scheduled_at = scheduled_at.replace(tzinfo=None)
    item = Appointment(
        docking_id=docking.id,
        proposer_id=user.id,
        scheduled_at=scheduled_at,
        place=place,
        mode=mode,
        status=AppointmentStatus.PROPOSED.value,
        note=note,
    )
    db.add(item)
    db.flush()
    return item


def set_appointment_status(
    db: Session, docking: Docking, appointment: Appointment, user: User, status: str
) -> Appointment:
    require_participant(db, docking, user)
    if appointment.docking_id != docking.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "约谈不存在", 404)
    if appointment.status in (AppointmentStatus.CANCELLED.value, AppointmentStatus.DONE.value):
        raise BusinessError(ErrorCode.DOCKING_STATE_INVALID, "该约谈已结束", 409)
    if status == AppointmentStatus.CONFIRMED.value:
        if appointment.proposer_id == user.id and not is_admin(user):
            raise BusinessError(ErrorCode.DOCKING_FORBIDDEN, "请由对接另一方确认约谈", 403)
        appointment.status = AppointmentStatus.CONFIRMED.value
    elif status == AppointmentStatus.CANCELLED.value:
        appointment.status = AppointmentStatus.CANCELLED.value
    elif status == AppointmentStatus.DONE.value:
        appointment.status = AppointmentStatus.DONE.value
    else:
        raise BusinessError(ErrorCode.DOCKING_STATE_INVALID, "无效的约谈状态", 422)
    db.flush()
    return appointment
