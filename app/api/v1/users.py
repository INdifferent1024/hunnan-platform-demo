from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import (
    Achievement,
    AuditStatus,
    CapabilityCard,
    Demand,
    Enterprise,
    Favorite,
    Like,
    Role,
    Team,
    User,
)
from app.schemas.achievement import AchievementOut
from app.schemas.capability import CapabilityOut
from app.schemas.demand import DemandOut
from app.schemas.user import UserOut, UserUpdateIn
from app.services.presenters import (
    serialize_achievement,
    serialize_capability,
    serialize_demand,
)

router = APIRouter(prefix="/users", tags=["用户与个人中心"])


@router.get("/me", response_model=UserOut, summary="当前用户资料")
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.put("/me", response_model=UserOut, summary="修改当前用户资料")
def update_me(
    payload: UserUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is not None:
            setattr(user, key, value)
    if user.role == Role.ENTERPRISE.value and "org_name" in changes:
        enterprise = db.query(Enterprise).filter(Enterprise.user_id == user.id).first()
        if enterprise and changes["org_name"]:
            enterprise.name = changes["org_name"]
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/me/publications", summary="我的发布（需求/能力卡/成果）")
def my_publications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    demands: list[DemandOut] = []
    capabilities: list[CapabilityOut] = []
    achievements: list[AchievementOut] = []

    if user.role == Role.ENTERPRISE.value:
        rows = db.query(Demand).filter(Demand.user_id == user.id).order_by(Demand.created_at.desc()).all()
        demands = [DemandOut.model_validate(serialize_demand(db, row, user)) for row in rows]
    elif user.role == Role.TEAM.value:
        team = db.query(Team).filter(Team.user_id == user.id).first()
        if team:
            cards = (
                db.query(CapabilityCard)
                .filter(CapabilityCard.team_id == team.id)
                .order_by(CapabilityCard.created_at.desc())
                .all()
            )
            capabilities = [
                CapabilityOut.model_validate(serialize_capability(db, card, user)) for card in cards
            ]
            results = (
                db.query(Achievement)
                .filter(Achievement.team_id == team.id)
                .order_by(Achievement.created_at.desc())
                .all()
            )
            achievements = [
                AchievementOut.model_validate(serialize_achievement(db, item, user)) for item in results
            ]

    return {
        "demands": demands,
        "capabilities": capabilities,
        "achievements": achievements,
        "counts": {
            "demands": len(demands),
            "capabilities": len(capabilities),
            "achievements": len(achievements),
        },
    }


@router.get("/me/stats", summary="个人中心统计")
def my_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    favorites = db.query(Favorite).filter(Favorite.user_id == user.id).count()
    likes = db.query(Like).filter(Like.user_id == user.id).count()

    published = 0
    approved = 0
    if user.role == Role.ENTERPRISE.value:
        published = db.query(Demand).filter(Demand.user_id == user.id).count()
        approved = (
            db.query(Demand)
            .filter(Demand.user_id == user.id, Demand.audit_status == AuditStatus.APPROVED.value)
            .count()
        )
    elif user.role == Role.TEAM.value:
        team = db.query(Team).filter(Team.user_id == user.id).first()
        if team:
            published = db.query(CapabilityCard).filter(CapabilityCard.team_id == team.id).count()
            approved = (
                db.query(CapabilityCard)
                .filter(
                    CapabilityCard.team_id == team.id,
                    CapabilityCard.audit_status == AuditStatus.APPROVED.value,
                )
                .count()
            )
    return {
        "favorites": favorites,
        "likes": likes,
        "published": published,
        "approved": approved,
    }
