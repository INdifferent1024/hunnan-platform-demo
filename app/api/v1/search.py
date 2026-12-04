from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user_optional
from app.db.session import get_db
from app.models import (
    Achievement,
    AuditStatus,
    CapabilityCard,
    Demand,
    Enterprise,
    Team,
    User,
)
from app.schemas.common import Page
from app.schemas.search import SearchItemOut
from app.services.access import (
    PUBLISHED_DEMAND_STATUSES,
    can_view_demand,
    codes_match_discipline,
)
from app.services.code_service import code_names, get_code_map, industry_name

router = APIRouter(prefix="/search", tags=["检索"])


def _hit_score(keyword: str, title: str, summary: str, detail: str) -> float:
    if not keyword:
        return 0.0
    q = keyword.lower()
    score = 0.0
    if q in (title or "").lower():
        score += 5
    if q in (summary or "").lower():
        score += 3
    if q in (detail or "").lower():
        score += 1
    return score


@router.get("", response_model=Page[SearchItemOut], summary="全站检索（需求/成果/能力卡）")
def search(
    q: str = Query(min_length=1, max_length=100),
    type: str = Query(default="all", pattern="^(all|demand|achievement|capability)$"),
    discipline: str | None = None,
    industry: str | None = None,
    region: str | None = None,
    metric: str | None = Query(default=None, max_length=60, description="按技术指标名称筛选"),
    budget_min: float | None = Query(default=None, ge=0),
    budget_max: float | None = Query(default=None, ge=0),
    cycle_max: int | None = Query(default=None, ge=0),
    pagination: Pagination = Depends(),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> Page[SearchItemOut]:
    items: list[SearchItemOut] = []
    code_map = get_code_map(db) if discipline else {}

    if type in ("all", "demand"):
        query = db.query(Demand).filter(
            Demand.audit_status == AuditStatus.APPROVED.value,
            Demand.status.in_(list(PUBLISHED_DEMAND_STATUSES)),
        )
        if industry:
            query = query.filter(Demand.industry_code == industry)
        if region:
            query = query.join(Enterprise, Enterprise.id == Demand.enterprise_id).filter(
                Enterprise.district == region
            )
        if budget_min is not None:
            query = query.filter(Demand.constraints["budget_max"].as_float() >= budget_min)
        if budget_max is not None:
            query = query.filter(Demand.constraints["budget_min"].as_float() <= budget_max)
        if cycle_max is not None:
            query = query.filter(Demand.constraints["cycle_days"].as_float() <= cycle_max)
        like = f"%{q}%"
        query = query.filter(
            or_(
                Demand.title.like(like),
                Demand.summary.like(like),
                Demand.problem_desc.like(like),
                Demand.current_loss.like(like),
            )
        )
        for item in query.limit(500).all():
            if not can_view_demand(db, item, user):
                continue
            if discipline and not codes_match_discipline(item.discipline_codes or [], discipline, code_map):
                continue
            if metric and not any(metric in str(goal.get("name", "")) for goal in (item.expected_goals or [])):
                continue
            enterprise = db.get(Enterprise, item.enterprise_id)
            items.append(
                SearchItemOut(
                    type="demand",
                    id=item.id,
                    title=item.title,
                    summary=item.summary,
                    org_name=enterprise.name if enterprise else "",
                    category=industry_name(db, item.industry_code),
                    score=_hit_score(q, item.title, item.summary, item.problem_desc),
                    url=f"/projects/demands/{item.id}",
                    tags=code_names(db, item.discipline_codes or []),
                )
            )

    if type in ("all", "achievement"):
        like = f"%{q}%"
        query = db.query(Achievement).join(Team, Team.id == Achievement.team_id).filter(
            Achievement.audit_status == AuditStatus.APPROVED.value,
            Team.status == "active",
            or_(
                Achievement.title.like(like),
                Achievement.summary.like(like),
                Achievement.keywords.like(like),
            ),
        )
        if industry:
            query = query.filter(Achievement.industry_code == industry)
        for item in query.limit(500).all():
            if discipline and not codes_match_discipline(item.discipline_codes or [], discipline, code_map):
                continue
            team = db.get(Team, item.team_id)
            items.append(
                SearchItemOut(
                    type="achievement",
                    id=item.id,
                    title=item.title,
                    summary=item.summary,
                    org_name=team.name if team else "",
                    category=industry_name(db, item.industry_code),
                    score=_hit_score(q, item.title, item.summary, item.keywords),
                    url=f"/projects/achievements/{item.id}",
                    tags=code_names(db, item.discipline_codes or []),
                )
            )

    if type in ("all", "capability"):
        like = f"%{q}%"
        query = db.query(CapabilityCard).join(Team, Team.id == CapabilityCard.team_id).filter(
            CapabilityCard.audit_status == AuditStatus.APPROVED.value,
            CapabilityCard.is_active.is_(True),
            Team.status == "active",
            or_(
                CapabilityCard.title.like(like),
                CapabilityCard.capability_desc.like(like),
                CapabilityCard.keywords.like(like),
            ),
        )
        for item in query.limit(500).all():
            if discipline and not codes_match_discipline(item.discipline_codes or [], discipline, code_map):
                continue
            if industry and industry not in (item.industry_codes or []):
                continue
            if metric and not any(metric in str(row.get("name", "")) for row in (item.metrics or [])):
                continue
            team = db.get(Team, item.team_id)
            items.append(
                SearchItemOut(
                    type="capability",
                    id=item.id,
                    title=item.title,
                    summary=item.capability_desc[:120],
                    org_name=team.name if team else "",
                    category="团队能力",
                    score=_hit_score(q, item.title, item.capability_desc, item.keywords),
                    url=f"/capabilities/{item.id}",
                    tags=code_names(db, item.discipline_codes or []),
                )
            )

    items.sort(key=lambda row: row.score, reverse=True)
    total = len(items)
    page_items = items[pagination.offset : pagination.offset + pagination.page_size]
    return Page[SearchItemOut](
        items=page_items, total=total, page=pagination.page, page_size=pagination.page_size
    )
