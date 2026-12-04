from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user
from app.core.errors import BusinessError, ErrorCode
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    Achievement,
    CapabilityCard,
    Demand,
    Enterprise,
    Favorite,
    Like,
    TargetType,
    Team,
    User,
)
from app.schemas.common import Page
from app.schemas.interaction import FavoriteOut, FavoriteStateOut, LikeStateOut
from app.services.access import can_view_demand, is_admin

router = APIRouter(tags=["收藏与点赞"])


def _target(db: Session, target_type: str, target_id: int):
    if target_type == TargetType.DEMAND.value:
        item = db.get(Demand, target_id)
        if not item:
            raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
        return item, item.favorite_count, item.like_count
    if target_type == TargetType.ACHIEVEMENT.value:
        item = db.get(Achievement, target_id)
        if not item:
            raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
        return item, item.favorite_count, item.like_count
    if target_type == TargetType.CAPABILITY.value:
        item = db.get(CapabilityCard, target_id)
        if not item:
            raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
        return item, 0, 0
    raise BusinessError(ErrorCode.VALIDATION_ERROR, "不支持的收藏对象类型", 422)


def _meta(db: Session, target_type: str, target_id: int) -> tuple[str, str, str]:
    if target_type == TargetType.DEMAND.value:
        item = db.get(Demand, target_id)
        enterprise = db.get(Enterprise, item.enterprise_id) if item else None
        return (
            item.title if item else "需求已删除",
            enterprise.name if enterprise else "",
            f"/projects/demands/{target_id}",
        )
    if target_type == TargetType.ACHIEVEMENT.value:
        item = db.get(Achievement, target_id)
        team = db.get(Team, item.team_id) if item else None
        return (
            item.title if item else "成果已删除",
            team.name if team else "",
            f"/projects/achievements/{target_id}",
        )
    if target_type == TargetType.CAPABILITY.value:
        item = db.get(CapabilityCard, target_id)
        team = db.get(Team, item.team_id) if item else None
        return (
            item.title if item else "能力卡已删除",
            team.name if team else "",
            f"/capabilities/{target_id}",
        )
    return "", "", ""


def _favorite_count(db: Session, target_type: str, target_id: int) -> int:
    return (
        db.query(Favorite)
        .filter(Favorite.target_type == target_type, Favorite.target_id == target_id)
        .count()
    )


def _like_count(db: Session, target_type: str, target_id: int) -> int:
    return (
        db.query(Like)
        .filter(Like.target_type == target_type, Like.target_id == target_id)
        .count()
    )


@router.post("/favorites/{target_type}/{target_id}", response_model=FavoriteStateOut, summary="收藏")
def favorite(
    target_type: str,
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FavoriteStateOut:
    target, stored_count, _ = _target(db, target_type, target_id)
    if target_type == TargetType.DEMAND.value and not can_view_demand(db, target, user):
        raise BusinessError(ErrorCode.FORBIDDEN, "无权收藏该需求", 403)
    existing = (
        db.query(Favorite)
        .filter(
            Favorite.user_id == user.id,
            Favorite.target_type == target_type,
            Favorite.target_id == target_id,
        )
        .first()
    )
    if not existing:
        db.add(Favorite(user_id=user.id, target_type=target_type, target_id=target_id, created_at=utcnow()))
        if hasattr(target, "favorite_count"):
            target.favorite_count += 1
    count = (
        target.favorite_count
        if hasattr(target, "favorite_count")
        else _favorite_count(db, target_type, target_id)
    )
    db.commit()
    return FavoriteStateOut(
        target_type=target_type, target_id=target_id, favorited=True, favorite_count=count
    )


@router.delete("/favorites/{target_type}/{target_id}", response_model=FavoriteStateOut, summary="取消收藏")
def unfavorite(
    target_type: str,
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FavoriteStateOut:
    target, _, _ = _target(db, target_type, target_id)
    existing = (
        db.query(Favorite)
        .filter(
            Favorite.user_id == user.id,
            Favorite.target_type == target_type,
            Favorite.target_id == target_id,
        )
        .first()
    )
    if existing:
        db.delete(existing)
        if hasattr(target, "favorite_count"):
            target.favorite_count = max(0, target.favorite_count - 1)
    count = (
        target.favorite_count
        if hasattr(target, "favorite_count")
        else _favorite_count(db, target_type, target_id)
    )
    db.commit()
    return FavoriteStateOut(
        target_type=target_type, target_id=target_id, favorited=False, favorite_count=count
    )


@router.get("/favorites", response_model=Page[FavoriteOut], summary="我的收藏")
def list_favorites(
    target_type: str | None = None,
    pagination: Pagination = Depends(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[FavoriteOut]:
    query = db.query(Favorite).filter(Favorite.user_id == user.id)
    if target_type:
        query = query.filter(Favorite.target_type == target_type)
    total = query.count()
    rows = (
        query.order_by(Favorite.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    items = []
    for row in rows:
        title, subtitle, url = _meta(db, row.target_type, row.target_id)
        items.append(
            FavoriteOut(
                id=row.id,
                target_type=row.target_type,
                target_id=row.target_id,
                title=title,
                subtitle=subtitle,
                url=url,
                created_at=row.created_at,
            )
        )
    return Page[FavoriteOut](items=items, total=total, page=pagination.page, page_size=pagination.page_size)


@router.post("/likes/{target_type}/{target_id}", response_model=LikeStateOut, summary="点赞")
def like(
    target_type: str,
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LikeStateOut:
    target, _, _ = _target(db, target_type, target_id)
    if target_type == TargetType.DEMAND.value and not can_view_demand(db, target, user):
        raise BusinessError(ErrorCode.FORBIDDEN, "无权点赞该需求", 403)
    existing = (
        db.query(Like)
        .filter(
            Like.user_id == user.id,
            Like.target_type == target_type,
            Like.target_id == target_id,
        )
        .first()
    )
    if not existing:
        db.add(Like(user_id=user.id, target_type=target_type, target_id=target_id, created_at=utcnow()))
        if hasattr(target, "like_count"):
            target.like_count += 1
    count = target.like_count if hasattr(target, "like_count") else _like_count(db, target_type, target_id)
    db.commit()
    return LikeStateOut(target_type=target_type, target_id=target_id, liked=True, like_count=count)


@router.delete("/likes/{target_type}/{target_id}", response_model=LikeStateOut, summary="取消点赞")
def unlike(
    target_type: str,
    target_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LikeStateOut:
    target, _, _ = _target(db, target_type, target_id)
    existing = (
        db.query(Like)
        .filter(
            Like.user_id == user.id,
            Like.target_type == target_type,
            Like.target_id == target_id,
        )
        .first()
    )
    if existing:
        db.delete(existing)
        if hasattr(target, "like_count"):
            target.like_count = max(0, target.like_count - 1)
    count = target.like_count if hasattr(target, "like_count") else _like_count(db, target_type, target_id)
    db.commit()
    return LikeStateOut(target_type=target_type, target_id=target_id, liked=False, like_count=count)


@router.get("/likes", response_model=Page[FavoriteOut], summary="我的点赞")
def list_likes(
    target_type: str | None = None,
    pagination: Pagination = Depends(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[FavoriteOut]:
    query = db.query(Like).filter(Like.user_id == user.id)
    if target_type:
        query = query.filter(Like.target_type == target_type)
    total = query.count()
    rows = (
        query.order_by(Like.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    items = []
    for row in rows:
        title, subtitle, url = _meta(db, row.target_type, row.target_id)
        items.append(
            FavoriteOut(
                id=row.id,
                target_type=row.target_type,
                target_id=row.target_id,
                title=title,
                subtitle=subtitle,
                url=url,
                created_at=row.created_at,
            )
        )
    return Page[FavoriteOut](items=items, total=total, page=pagination.page, page_size=pagination.page_size)
