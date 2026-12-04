from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import Notification, User
from app.schemas.common import MessageOut, Page
from app.schemas.interaction import NotificationOut, UnreadCountOut

router = APIRouter(prefix="/notifications", tags=["消息通知"])


@router.get("", response_model=Page[NotificationOut], summary="消息列表")
def list_notifications(
    unread_only: bool = False,
    pagination: Pagination = Depends(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[NotificationOut]:
    query = db.query(Notification).filter(Notification.user_id == user.id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    total = query.count()
    rows = (
        query.order_by(Notification.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[NotificationOut](
        items=[NotificationOut.model_validate(item) for item in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/unread-count", response_model=UnreadCountOut, summary="未读消息数")
def unread_count(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UnreadCountOut:
    count = (
        db.query(Notification)
        .filter(Notification.user_id == user.id, Notification.is_read.is_(False))
        .count()
    )
    return UnreadCountOut(unread=count)


@router.post("/{notification_id}/read", response_model=MessageOut, summary="标记已读")
def mark_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageOut:
    item = db.get(Notification, notification_id)
    if not item or item.user_id != user.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "消息不存在", 404)
    item.is_read = True
    db.commit()
    return MessageOut(message="已标记为已读")


@router.post("/read-all", response_model=MessageOut, summary="全部已读")
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MessageOut:
    db.query(Notification).filter(
        Notification.user_id == user.id, Notification.is_read.is_(False)
    ).update({Notification.is_read: True})
    db.commit()
    return MessageOut(message="全部消息已标记为已读")
