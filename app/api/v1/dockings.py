from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import (
    Appointment,
    Docking,
    DockingFile,
    DockingLog,
    DockingMessage,
    Role,
    User,
)
from app.schemas.common import Page
from app.schemas.docking import (
    AppointmentIn,
    AppointmentOut,
    DockingDetailOut,
    DockingLogOut,
    DockingOut,
    FileOut,
    MessageIn,
    MessageOut,
    TransitionIn,
)
from app.services import docking_service, storage
from app.services.access import user_enterprise, user_team
from app.services.presenters import serialize_docking

router = APIRouter(prefix="/dockings", tags=["对接工作区"])


def _get_docking(db: Session, docking_id: int, user: User) -> Docking:
    docking = db.get(Docking, docking_id)
    if not docking:
        raise BusinessError(ErrorCode.NOT_FOUND, "对接记录不存在", 404)
    docking_service.require_participant(db, docking, user)
    return docking


def _message_out(db: Session, item: DockingMessage) -> MessageOut:
    sender = db.get(User, item.sender_id)
    return MessageOut(
        id=item.id,
        docking_id=item.docking_id,
        sender_id=item.sender_id,
        sender_name=sender.name if sender else "",
        content=item.content,
        created_at=item.created_at,
    )


@router.get("", response_model=Page[DockingOut], summary="我的对接列表")
def list_dockings(
    status: str | None = None,
    pagination: Pagination = Depends(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[DockingOut]:
    query = db.query(Docking)
    if user.role == Role.ADMIN.value:
        pass
    elif user.role == Role.ENTERPRISE.value:
        enterprise = user_enterprise(db, user)
        if not enterprise:
            raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善企业信息", 403)
        query = query.filter(Docking.enterprise_id == enterprise.id)
    elif user.role == Role.TEAM.value:
        team = user_team(db, user)
        if not team:
            raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善团队信息", 403)
        query = query.filter(Docking.team_id == team.id)
    else:
        raise BusinessError(ErrorCode.FORBIDDEN, "无权查看对接记录", 403)

    if status:
        query = query.filter(Docking.status == status)
    total = query.count()
    rows = (
        query.order_by(Docking.updated_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[DockingOut](
        items=[DockingOut.model_validate(serialize_docking(db, row)) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{docking_id}", response_model=DockingDetailOut, summary="对接详情（含留言/资料/约谈）")
def get_docking(
    docking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DockingDetailOut:
    docking = _get_docking(db, docking_id, user)
    data = serialize_docking(db, docking)
    logs = (
        db.query(DockingLog)
        .filter(DockingLog.docking_id == docking.id)
        .order_by(DockingLog.created_at.asc())
        .all()
    )
    messages = (
        db.query(DockingMessage)
        .filter(DockingMessage.docking_id == docking.id)
        .order_by(DockingMessage.created_at.asc())
        .all()
    )
    files = (
        db.query(DockingFile)
        .filter(DockingFile.docking_id == docking.id)
        .order_by(DockingFile.created_at.desc())
        .all()
    )
    appointments = (
        db.query(Appointment)
        .filter(Appointment.docking_id == docking.id)
        .order_by(Appointment.scheduled_at.asc())
        .all()
    )
    data.update(
        {
            "logs": [DockingLogOut.model_validate(item) for item in logs],
            "messages": [_message_out(db, item) for item in messages],
            "files": [FileOut.model_validate(item) for item in files],
            "appointments": [AppointmentOut.model_validate(item) for item in appointments],
        }
    )
    return DockingDetailOut.model_validate(data)


@router.post("/{docking_id}/transition", response_model=DockingOut, summary="推进对接状态")
def transition(
    docking_id: int,
    payload: TransitionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DockingOut:
    docking = _get_docking(db, docking_id, user)
    docking_service.transition(db, docking, payload.to_status, payload.note, user)
    db.commit()
    db.refresh(docking)
    return DockingOut.model_validate(serialize_docking(db, docking))


@router.get("/{docking_id}/logs", response_model=list[DockingLogOut], summary="对接过程记录")
def logs(
    docking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DockingLogOut]:
    docking = _get_docking(db, docking_id, user)
    rows = (
        db.query(DockingLog)
        .filter(DockingLog.docking_id == docking.id)
        .order_by(DockingLog.created_at.asc())
        .all()
    )
    return [DockingLogOut.model_validate(item) for item in rows]


@router.get("/{docking_id}/messages", response_model=list[MessageOut], summary="站内留言")
def list_messages(
    docking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    docking = _get_docking(db, docking_id, user)
    rows = (
        db.query(DockingMessage)
        .filter(DockingMessage.docking_id == docking.id)
        .order_by(DockingMessage.created_at.asc())
        .all()
    )
    return [_message_out(db, item) for item in rows]


@router.post("/{docking_id}/messages", response_model=MessageOut, status_code=201, summary="发送站内留言")
def create_message(
    docking_id: int,
    payload: MessageIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageOut:
    docking = _get_docking(db, docking_id, user)
    item = docking_service.add_message(db, docking, user, payload.content)
    db.commit()
    db.refresh(item)
    return _message_out(db, item)


@router.get("/{docking_id}/files", response_model=list[FileOut], summary="定向共享资料")
def list_files(
    docking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FileOut]:
    docking = _get_docking(db, docking_id, user)
    rows = (
        db.query(DockingFile)
        .filter(DockingFile.docking_id == docking.id)
        .order_by(DockingFile.created_at.desc())
        .all()
    )
    return [FileOut.model_validate(item) for item in rows]


@router.post("/{docking_id}/files", response_model=FileOut, status_code=201, summary="上传共享资料")
async def upload_file(
    docking_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileOut:
    docking = _get_docking(db, docking_id, user)
    data = await file.read()
    saved = storage.save_bytes(data, file.filename or "file", file.content_type or "")
    item = docking_service.add_file(
        db,
        docking,
        user,
        filename=file.filename or "file",
        url=saved["url"],
        size=saved["size"],
        content_type=file.content_type or "",
    )
    db.commit()
    db.refresh(item)
    return FileOut.model_validate(item)


@router.get("/{docking_id}/appointments", response_model=list[AppointmentOut], summary="约谈排期")
def list_appointments(
    docking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AppointmentOut]:
    docking = _get_docking(db, docking_id, user)
    rows = (
        db.query(Appointment)
        .filter(Appointment.docking_id == docking.id)
        .order_by(Appointment.scheduled_at.asc())
        .all()
    )
    return [AppointmentOut.model_validate(item) for item in rows]


@router.post("/{docking_id}/appointments", response_model=AppointmentOut, status_code=201, summary="发起约谈")
def create_appointment(
    docking_id: int,
    payload: AppointmentIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    docking = _get_docking(db, docking_id, user)
    item = docking_service.propose_appointment(
        db, docking, user, payload.scheduled_at, payload.place, payload.mode, payload.note
    )
    db.commit()
    db.refresh(item)
    return AppointmentOut.model_validate(item)


@router.post(
    "/{docking_id}/appointments/{appointment_id}/confirm",
    response_model=AppointmentOut,
    summary="确认约谈",
)
def confirm_appointment(
    docking_id: int,
    appointment_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    docking = _get_docking(db, docking_id, user)
    item = db.get(Appointment, appointment_id)
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "约谈不存在", 404)
    docking_service.set_appointment_status(db, docking, item, user, "confirmed")
    db.commit()
    db.refresh(item)
    return AppointmentOut.model_validate(item)


@router.post(
    "/{docking_id}/appointments/{appointment_id}/cancel",
    response_model=AppointmentOut,
    summary="取消约谈",
)
def cancel_appointment(
    docking_id: int,
    appointment_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AppointmentOut:
    docking = _get_docking(db, docking_id, user)
    item = db.get(Appointment, appointment_id)
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "约谈不存在", 404)
    docking_service.set_appointment_status(db, docking, item, user, "cancelled")
    db.commit()
    db.refresh(item)
    return AppointmentOut.model_validate(item)
