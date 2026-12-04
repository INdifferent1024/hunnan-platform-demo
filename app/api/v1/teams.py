from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_team
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import Achievement, AuditStatus, CapabilityCard, CodeDict, Team
from app.schemas.achievement import AchievementCardOut
from app.schemas.capability import CapabilityOut
from app.schemas.common import Page
from app.schemas.user import TeamOut, TeamUpdateIn
from app.services import code_service
from app.services.access import codes_match_discipline
from app.services.presenters import serialize_achievement_card, serialize_capability

router = APIRouter(prefix="/teams", tags=["高校团队池"])


def _validate_team_codes(db: Session, codes: list[str]) -> None:
    if len(codes) > 10:
        raise BusinessError(ErrorCode.CODE_INVALID, "团队学科编码最多选择 10 个", 422)
    if not codes:
        return
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    found = {row.code for row in rows if row.dimension in ("discipline", "cross")}
    missing = [code for code in codes if code not in found]
    if missing:
        raise BusinessError(ErrorCode.CODE_INVALID, "存在无效的学科编码", 422, {"missing": missing})


@router.get("", response_model=Page[TeamOut], summary="团队池")
def list_teams(
    keyword: str | None = None,
    school: str | None = None,
    discipline: str | None = None,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
) -> Page[TeamOut]:
    query = db.query(Team).filter(Team.status == "active")
    if school:
        query = query.filter(Team.school == school)
    if keyword:
        query = query.filter(Team.name.like(f"%{keyword}%") | Team.intro.like(f"%{keyword}%"))
    rows = query.order_by(Team.created_at.desc()).all()
    if discipline:
        code_map = code_service.get_code_map(db)
        rows = [
            item
            for item in rows
            if codes_match_discipline(item.discipline_codes or [], discipline, code_map)
        ]
    total = len(rows)
    page_rows = rows[pagination.offset : pagination.offset + pagination.page_size]
    return Page[TeamOut](
        items=[TeamOut.model_validate(item) for item in page_rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/me", response_model=TeamOut, summary="我的团队信息")
def my_team(team: Team = Depends(get_current_team)) -> TeamOut:
    return TeamOut.model_validate(team)


@router.put("/me", response_model=TeamOut, summary="修改团队信息")
def update_team(
    payload: TeamUpdateIn,
    team: Team = Depends(get_current_team),
    db: Session = Depends(get_db),
) -> TeamOut:
    changes = payload.model_dump(exclude_unset=True)
    if "discipline_codes" in changes and changes["discipline_codes"] is not None:
        _validate_team_codes(db, changes["discipline_codes"])
    for key, value in changes.items():
        if value is not None:
            setattr(team, key, value)
    db.commit()
    db.refresh(team)
    return TeamOut.model_validate(team)


@router.get("/{team_id}", response_model=TeamOut, summary="团队详情")
def get_team(team_id: int, db: Session = Depends(get_db)) -> TeamOut:
    team = db.get(Team, team_id)
    if not team or team.status != "active":
        raise BusinessError(ErrorCode.NOT_FOUND, "团队不存在", 404)
    return TeamOut.model_validate(team)


@router.get("/{team_id}/capabilities", response_model=Page[CapabilityOut], summary="团队能力卡")
def team_capabilities(
    team_id: int,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
) -> Page[CapabilityOut]:
    team = db.get(Team, team_id)
    if not team:
        raise BusinessError(ErrorCode.NOT_FOUND, "团队不存在", 404)
    query = db.query(CapabilityCard).filter(
        CapabilityCard.team_id == team_id,
        CapabilityCard.audit_status == AuditStatus.APPROVED.value,
        CapabilityCard.is_active.is_(True),
    )
    total = query.count()
    rows = (
        query.order_by(CapabilityCard.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[CapabilityOut](
        items=[CapabilityOut.model_validate(serialize_capability(db, item)) for item in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{team_id}/achievements", response_model=Page[AchievementCardOut], summary="团队成果")
def team_achievements(
    team_id: int,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
) -> Page[AchievementCardOut]:
    team = db.get(Team, team_id)
    if not team:
        raise BusinessError(ErrorCode.NOT_FOUND, "团队不存在", 404)
    query = db.query(Achievement).filter(
        Achievement.team_id == team_id,
        Achievement.audit_status == AuditStatus.APPROVED.value,
    )
    total = query.count()
    rows = (
        query.order_by(Achievement.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[AchievementCardOut](
        items=[AchievementCardOut.model_validate(serialize_achievement_card(db, item)) for item in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
