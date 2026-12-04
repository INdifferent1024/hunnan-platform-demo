from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user_optional, require_verified_team
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import Achievement, AuditStatus, CodeDict, Team, User
from app.schemas.achievement import (
    AchievementCardOut,
    AchievementCreateIn,
    AchievementOut,
    AchievementUpdateIn,
)
from app.schemas.common import Page
from app.services import code_service
from app.services.access import is_admin
from app.services.notification_service import notify_admins
from app.services.presenters import serialize_achievement, serialize_achievement_card

router = APIRouter(prefix="/achievements", tags=["成果库"])


def _check_codes(db: Session, codes: list[str], industry_code: str) -> str:
    code_service.validate_codes(db, codes, dimension="cross", max_items=10)
    if industry_code:
        item = db.query(CodeDict).filter(CodeDict.code == industry_code).first()
        if not item or item.dimension != "industry":
            raise BusinessError(ErrorCode.CODE_INVALID, "产业编码无效", 422, {"code": industry_code})
        return industry_code
    first = db.query(CodeDict).filter(CodeDict.code == codes[0]).first()
    return first.industry_code if first else ""


def _default_content(title: str, summary: str, team: Team, cover_url: str) -> dict:
    return {
        "cover": cover_url,
        "hero": {
            "title": title,
            "keys": summary,
            "org": f"{team.college} · {team.name}" if team.college else team.name,
            "field": "",
            "budget": "",
            "cycle": "",
        },
        "contacts": [],
        "els": [],
        "pageH": 820,
    }


@router.post("", response_model=AchievementOut, status_code=201, summary="发布团队成果/案例")
def create_achievement(
    payload: AchievementCreateIn,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> AchievementOut:
    industry_code = _check_codes(db, payload.discipline_codes, payload.industry_code)
    item = Achievement(
        team_id=team.id,
        title=payload.title,
        summary=payload.summary,
        content_json=payload.content_json or _default_content(payload.title, payload.summary, team, payload.cover_url),
        type=payload.type,
        discipline_codes=payload.discipline_codes,
        industry_code=industry_code,
        tech_status=payload.tech_status,
        ip_owner=payload.ip_owner,
        cover_url=payload.cover_url,
        keywords=payload.keywords or f"{payload.title} {payload.summary}",
        audit_status=AuditStatus.PENDING.value if payload.submit else AuditStatus.DRAFT.value,
    )
    db.add(item)
    db.flush()
    if payload.submit:
        notify_admins(
            db,
            "新的团队成果待审核",
            f"{team.name} 提交了「{item.title}」。",
            "audit",
            f"/admin/achievements/{item.id}",
        )
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(serialize_achievement(db, item, team.user))


@router.get("", response_model=Page[AchievementCardOut], summary="成果集市")
def list_achievements(
    keyword: str | None = None,
    discipline: str | None = None,
    industry: str | None = None,
    school: str | None = None,
    type: str | None = None,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
) -> Page[AchievementCardOut]:
    query = (
        db.query(Achievement, Team)
        .join(Team, Team.id == Achievement.team_id)
        .filter(Achievement.audit_status == AuditStatus.APPROVED.value, Team.status == "active")
    )
    if school:
        query = query.filter(Team.school == school)
    if type:
        query = query.filter(Achievement.type == type)
    if industry:
        query = query.filter(Achievement.industry_code == industry)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            or_(
                Achievement.title.like(like),
                Achievement.summary.like(like),
                Achievement.keywords.like(like),
            )
        )
    rows = query.order_by(Achievement.created_at.desc()).all()
    filtered = [
        (item, team)
        for item, team in rows
        if not discipline
        or discipline in (item.discipline_codes or [])
        or any(code.startswith(discipline) for code in (item.discipline_codes or []))
    ]
    total = len(filtered)
    page_rows = filtered[pagination.offset : pagination.offset + pagination.page_size]
    return Page[AchievementCardOut](
        items=[
            AchievementCardOut.model_validate(serialize_achievement_card(db, item)) for item, _ in page_rows
        ],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/mine", response_model=Page[AchievementOut], summary="我团队的成果")
def my_achievements(
    pagination: Pagination = Depends(),
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> Page[AchievementOut]:
    query = db.query(Achievement).filter(Achievement.team_id == team.id)
    total = query.count()
    rows = (
        query.order_by(Achievement.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[AchievementOut](
        items=[AchievementOut.model_validate(serialize_achievement(db, item, team.user)) for item in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{achievement_id}", response_model=AchievementOut, summary="成果详情")
def get_achievement(
    achievement_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> AchievementOut:
    item = db.get(Achievement, achievement_id)
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    team = db.get(Team, item.team_id)
    owner = bool(user and team and team.user_id == user.id)
    if item.audit_status != AuditStatus.APPROVED.value and not owner and not is_admin(user):
        raise BusinessError(ErrorCode.FORBIDDEN, "该成果尚未通过审核", 403)
    return AchievementOut.model_validate(serialize_achievement(db, item, user))


@router.put("/{achievement_id}", response_model=AchievementOut, summary="编辑成果")
def update_achievement(
    achievement_id: int,
    payload: AchievementUpdateIn,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> AchievementOut:
    item = db.get(Achievement, achievement_id)
    if not item or item.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    changes = payload.model_dump(exclude_unset=True)
    submit = changes.pop("submit", None)
    if "discipline_codes" in changes and changes["discipline_codes"]:
        changes["industry_code"] = _check_codes(
            db, changes["discipline_codes"], changes.get("industry_code", item.industry_code)
        )
    for key, value in changes.items():
        setattr(item, key, value)
    item.audit_status = AuditStatus.PENDING.value if submit is not False else AuditStatus.DRAFT.value
    item.audit_reason = ""
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(serialize_achievement(db, item, team.user))


@router.post("/{achievement_id}/submit", response_model=AchievementOut, summary="提交成果审核")
def submit_achievement(
    achievement_id: int,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> AchievementOut:
    item = db.get(Achievement, achievement_id)
    if not item or item.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    item.audit_status = AuditStatus.PENDING.value
    item.audit_reason = ""
    notify_admins(
        db, "成果待审核", f"{team.name} 提交了「{item.title}」。", "audit", f"/admin/achievements/{item.id}"
    )
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(serialize_achievement(db, item, team.user))


@router.delete("/{achievement_id}", response_model=AchievementOut, summary="下架成果")
def delete_achievement(
    achievement_id: int,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> AchievementOut:
    item = db.get(Achievement, achievement_id)
    if not item or item.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    item.audit_status = AuditStatus.REJECTED.value
    item.audit_reason = "团队主动下架"
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(serialize_achievement(db, item, team.user))
