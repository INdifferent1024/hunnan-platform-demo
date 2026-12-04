from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user_optional
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import (
    Achievement,
    AuditStatus,
    Demand,
    DemandStatus,
    Enterprise,
    Team,
    User,
)
from app.schemas.common import Page
from app.schemas.project import ProjectCardOut, ProjectDetailOut
from app.schemas.similarity import MatchNetwork
from app.services import code_service
from app.services.access import (
    PUBLISHED_DEMAND_STATUSES,
    can_view_demand,
    codes_match_discipline,
)
from app.services.presenters import (
    serialize_achievement,
    serialize_achievement_card,
    serialize_demand,
    serialize_demand_card,
)
from app.services.project_similarity import build_match_network

router = APIRouter(prefix="/projects", tags=["项目中心（前端适配）"])


def _within(codes: list[str], discipline: str | None, code_map: dict) -> bool:
    if not discipline:
        return True
    return codes_match_discipline(codes, discipline, code_map)


@router.get("", response_model=Page[ProjectCardOut], summary="项目中心卡片流（需求 + 团队案例）")
def list_projects(
    project_type: str = Query(default="all", alias="type", pattern="^(all|demand|case)$"),
    keyword: str | None = None,
    discipline: str | None = None,
    industry: str | None = None,
    region: str | None = None,
    sort: str = Query(default="recommend", pattern="^(recommend|latest|hot)$"),
    pagination: Pagination = Depends(),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> Page[ProjectCardOut]:
    items: list[dict] = []
    code_map = code_service.get_code_map(db) if discipline else {}

    if project_type in ("all", "demand"):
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
        if keyword:
            like = f"%{keyword}%"
            query = query.filter(
                or_(Demand.title.like(like), Demand.summary.like(like), Demand.problem_desc.like(like))
            )
        for item in query.order_by(Demand.published_at.desc().nullslast()).all():
            if not can_view_demand(db, item, user):
                continue
            if not _within(item.discipline_codes or [], discipline, code_map):
                continue
            items.append(serialize_demand_card(db, item))

    if project_type in ("all", "case"):
        query = db.query(Achievement).join(Team, Team.id == Achievement.team_id).filter(
            Achievement.audit_status == AuditStatus.APPROVED.value,
            Team.status == "active",
        )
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
        for item in query.order_by(Achievement.created_at.desc()).all():
            if not _within(item.discipline_codes or [], discipline, code_map):
                continue
            items.append(serialize_achievement_card(db, item))

    if sort == "hot":
        items.sort(
            key=lambda row: (row["favorite_count"], row["like_count"], row["view_count"]), reverse=True
        )
    elif sort == "latest":
        items.sort(
            key=lambda row: row["published_at"].timestamp() if row["published_at"] else 0,
            reverse=True,
        )
    else:
        items.sort(
            key=lambda row: (
                row["favorite_count"] * 5 + row["like_count"] * 3 + row["view_count"] * 0.1
            ),
            reverse=True,
        )

    total = len(items)
    page_items = items[pagination.offset : pagination.offset + pagination.page_size]
    return Page[ProjectCardOut](
        items=[ProjectCardOut.model_validate(item) for item in page_items],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/recommend", response_model=list[ProjectCardOut], summary="首页推荐项目")
def recommend_projects(
    limit: int = Query(default=6, ge=1, le=20),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> list[ProjectCardOut]:
    page = list_projects(
        project_type="all",
        keyword=None,
        discipline=None,
        industry=None,
        region=None,
        sort="recommend",
        pagination=Pagination(page=1, page_size=limit),
        user=user,
        db=db,
    )
    return page.items


@router.get("/network", response_model=MatchNetwork, summary="校企匹配与项目相似度网络")
def matching_network(
    limit: int = Query(default=24, ge=1, le=40, description="每类参与匹配的记录上限"),
    focus: str | None = Query(default=None, pattern=r"^(enterprise|demand|achievement):[1-9][0-9]{0,9}$"),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> MatchNetwork:
    return build_match_network(db, user, limit, focus)


@router.get("/{project_type}/{project_id}", response_model=ProjectDetailOut, summary="项目/案例详情")
def project_detail(
    project_type: str,
    project_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> ProjectDetailOut:
    if project_type == "demand":
        item = db.get(Demand, project_id)
        if not item:
            raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
        if not can_view_demand(db, item, user):
            raise BusinessError(ErrorCode.FORBIDDEN, "无权查看该需求", 403)
        return ProjectDetailOut(project_type="demand", item=serialize_demand(db, item, user))
    if project_type in ("case", "achievement"):
        item = db.get(Achievement, project_id)
        if not item:
            raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
        team = db.get(Team, item.team_id)
        owner = bool(user and team and team.user_id == user.id)
        if item.audit_status != AuditStatus.APPROVED.value and not owner and not (user and user.role == "admin"):
            raise BusinessError(ErrorCode.FORBIDDEN, "该成果尚未通过审核", 403)
        return ProjectDetailOut(project_type="achievement", item=serialize_achievement(db, item, user))
    raise BusinessError(ErrorCode.VALIDATION_ERROR, "项目类型只支持 demand / case", 422)
