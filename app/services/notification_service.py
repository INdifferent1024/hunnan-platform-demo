from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Notification, NotificationType, Role, User


def notify(
    db: Session,
    user_id: int | None,
    title: str,
    content: str = "",
    type: str = NotificationType.SYSTEM.value,
    link: str = "",
) -> Notification | None:
    if not user_id:
        return None
    item = Notification(user_id=user_id, type=type, title=title, content=content, link=link)
    db.add(item)
    return item


def notify_admins(
    db: Session,
    title: str,
    content: str = "",
    type: str = NotificationType.SYSTEM.value,
    link: str = "",
) -> int:
    admins = db.query(User).filter(User.role == Role.ADMIN.value, User.is_active.is_(True)).all()
    for admin in admins:
        notify(db, admin.id, title, content, type, link)
    return len(admins)
