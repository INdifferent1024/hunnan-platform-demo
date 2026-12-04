from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import (
    Pagination,
    get_current_enterprise,
    get_current_user_optional,
    require_verified_enterprise,
)
from app.core.errors import BusinessError, ErrorCode
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    AuditStatus,
    CodeDict,
    Demand,
    DemandStatus,
    Dispatch,
    DispatchStatus,
    Docking,
    Enterprise,
    PublishMode,
    Role,
    TargetType,
    Team,
    User,
)
from app.schemas.common import Page
from app.schemas.demand import (
    DemandAuditIn,
    DemandCardOut,
    DemandContactOut,
    DemandCreateIn,
    DemandOut,
    DemandUpdateIn,
)
from app.schemas.dispatch import DispatchOut, TeamMatchCandidate, TeamMatchPreview
from app.schemas.docking import DockingOut
from app.services import code_service, dispatch_engine
from app.services.access import (
    PUBLISHED_DEMAND_STATUSES,
    can_view_demand,
    can_view_demand_contact,
    codes_match_discipline,
    user_team,
)
from app.services.audit_rules import extract_loss_metrics, validate_demand_payload
from app.services.demand_service import apply_demand_payload, build_default_content
from app.services.notification_service import notify_admins
from app.services.presenters import serialize_demand, serialize_demand_card, serialize_dispatch, serialize_docking

router = APIRouter(prefix="/demands", tags=["需求池"])


def _check_codes_and_industry(
    db: Session, discipline_codes: list[str], industry_code: str
) -> tuple[list[CodeDict], str]:
    codes = code_service.validate_codes(db, discipline_codes, dimension="cross", max_items=10)
    if industry_code:
        industry = db.query(CodeDict).filter(CodeDict.code == industry_code).first()
        if not industry or industry.dimension != "industry":
            raise BusinessError(ErrorCode.CODE_INVALID, "产业编码无效", 422, {"code": industry_code})
    else:
        industry_code = codes[0].industry_code if codes else ""
    return codes, industry_code


def _check_targets(
    db: Session,
    publish_mode: str,
    target_discipline_codes: list[str],
    target_team_ids: list[int],
) -> None:
    if publish_mode == PublishMode.DISCIPLINE.value:
        if not target_discipline_codes:
            raise BusinessError(ErrorCode.DEMAND_TARGET_REQUIRED, "定向学科发布需要选择目标学科", 422)
        rows = (
            db.query(CodeDict)
            .filter(CodeDict.code.in_(target_discipline_codes), CodeDict.dimension == "discipline")
            .all()
        )
        missing = [code for code in target_discipline_codes if code not in {row.code for row in rows}]
        if missing:
            raise BusinessError(
                ErrorCode.CODE_INVALID, "目标学科编码无效", 422, {"missing": missing}
            )
    if publish_mode == PublishMode.TEAM.value:
        if not target_team_ids:
            raise BusinessError(ErrorCode.DEMAND_TARGET_REQUIRED, "指定团队发布需要选择目标团队", 422)
        rows = db.query(Team.id).filter(Team.id.in_(target_team_ids)).all()
        found = {row[0] for row in rows}
        missing = [team_id for team_id in target_team_ids if team_id not in found]
        if missing:
            raise BusinessError(
                ErrorCode.VALIDATION_ERROR, "目标团队不存在", 422, {"missing": missing}
            )


@router.post("", response_model=DemandOut, status_code=201, summary="发布企业需求（可存草稿）")
def create_demand(
    payload: DemandCreateIn,
    enterprise: Enterprise = Depends(require_verified_enterprise),
    db: Session = Depends(get_db),
) -> DemandOut:
    codes, industry_code = _check_codes_and_industry(db, payload.discipline_codes, payload.industry_code)
    if payload.submit:
        _check_targets(
            db, payload.publish_mode, payload.target_discipline_codes, payload.target_team_ids
        )
    data = payload.model_dump()
    data["industry_code"] = industry_code
    if payload.submit:
        loss_amount, loss_hours = validate_demand_payload(data)
    else:
        loss_amount, loss_hours = extract_loss_metrics(payload.current_loss)

    content = payload.content_json or build_default_content(
        title=payload.title,
        summary=payload.summary,
        enterprise_name=enterprise.name,
        industry_name=code_service.industry_name(db, industry_code),
        budget_text=(payload.constraints.budget_text if payload.constraints else ""),
        cycle_text=(payload.constraints.cycle_text if payload.constraints else ""),
        contacts=[item.model_dump() for item in payload.contact],
    )
    demand = Demand(
        enterprise_id=enterprise.id,
        user_id=enterprise.user_id,
        title=payload.title,
        summary=payload.summary,
        content_json=content,
        discipline_codes=payload.discipline_codes,
        industry_code=industry_code,
        problem_desc=payload.problem_desc,
        current_loss=payload.current_loss,
        loss_amount=loss_amount,
        loss_hours=loss_hours,
        expected_goals=[item.model_dump() for item in payload.expected_goals],
        constraints=payload.constraints.model_dump(),
        cooperation=payload.cooperation,
        contact=[item.model_dump() for item in payload.contact],
        publish_mode=payload.publish_mode,
        target_discipline_codes=payload.target_discipline_codes,
        target_team_ids=payload.target_team_ids,
        status=DemandStatus.PENDING_REVIEW.value if payload.submit else DemandStatus.DRAFT.value,
        audit_status=AuditStatus.PENDING.value if payload.submit else AuditStatus.DRAFT.value,
    )
    db.add(demand)
    db.flush()
    if payload.submit:
        notify_admins(
            db,
            "新需求待审核",
            f"{enterprise.name} 提交了需求「{demand.title}」。",
            "audit",
            f"/admin/demands/{demand.id}",
        )
    db.commit()
    db.refresh(demand)
    return DemandOut.model_validate(serialize_demand(db, demand, enterprise.user))


@router.get("", response_model=Page[DemandCardOut], summary="需求集市（多维筛选）")
def list_demands(
    keyword: str | None = None,
    discipline: str | None = Query(default=None, description="交叉编码或学科编码"),
    industry: str | None = None,
    region: str | None = None,
    budget_min: float | None = Query(default=None, ge=0),
    budget_max: float | None = Query(default=None, ge=0),
    cycle_max: int | None = Query(default=None, ge=0),
    metric: str | None = Query(default=None, max_length=60, description="按期望指标名称筛选"),
    status: str | None = None,
    sort: str = Query(default="recommend", pattern="^(recommend|latest|hot)$"),
    pagination: Pagination = Depends(),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> Page[DemandCardOut]:
    query = db.query(Demand).filter(Demand.audit_status == AuditStatus.APPROVED.value)
    if status:
        query = query.filter(Demand.status == status)
    else:
        query = query.filter(Demand.status.in_(list(PUBLISHED_DEMAND_STATUSES)))
    if industry:
        query = query.filter(Demand.industry_code == industry)
    if region:
        query = query.join(Enterprise, Enterprise.id == Demand.enterprise_id).filter(
            Enterprise.district == region
        )
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            or_(
                Demand.title.like(like),
                Demand.summary.like(like),
                Demand.problem_desc.like(like),
                Demand.current_loss.like(like),
            )
        )

    rows = query.order_by(Demand.published_at.desc().nullslast(), Demand.created_at.desc()).all()
    code_map = code_service.get_code_map(db) if discipline else {}
    filtered: list[Demand] = []
    for demand in rows:
        if not can_view_demand(db, demand, user):
            continue
        if discipline and not codes_match_discipline(demand.discipline_codes or [], discipline, code_map):
            continue
        if metric and not any(metric in str(goal.get("name", "")) for goal in (demand.expected_goals or [])):
            continue
        constraints = demand.constraints or {}
        if budget_min is not None:
            if constraints.get("budget_max") is None or constraints["budget_max"] < budget_min:
                continue
        if budget_max is not None:
            if constraints.get("budget_min") is None or constraints["budget_min"] > budget_max:
                continue
        if cycle_max is not None:
            if constraints.get("cycle_days") is None or constraints["cycle_days"] > cycle_max:
                continue
        filtered.append(demand)

    if sort == "hot":
        filtered.sort(key=lambda item: (item.favorite_count, item.like_count, item.view_count), reverse=True)
    elif sort == "latest":
        filtered.sort(key=lambda item: item.published_at or item.created_at, reverse=True)
    else:
        filtered.sort(
            key=lambda item: (
                item.favorite_count * 5
                + item.like_count * 3
                + item.view_count * 0.1
                + (10 if not item.in_ai_pool else 0)
            ),
            reverse=True,
        )

    total = len(filtered)
    page_items = filtered[pagination.offset : pagination.offset + pagination.page_size]
    return Page[DemandCardOut](
        items=[DemandCardOut.model_validate(serialize_demand_card(db, item)) for item in page_items],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/mine", response_model=Page[DemandOut], summary="我发布的需求")
def my_demands(
    status: str | None = None,
    pagination: Pagination = Depends(),
    enterprise: Enterprise = Depends(get_current_enterprise),
    db: Session = Depends(get_db),
) -> Page[DemandOut]:
    query = db.query(Demand).filter(Demand.enterprise_id == enterprise.id)
    if status:
        query = query.filter(Demand.status == status)
    total = query.count()
    rows = (
        query.order_by(Demand.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[DemandOut](
        items=[DemandOut.model_validate(serialize_demand(db, item, enterprise.user)) for item in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{demand_id}", response_model=DemandOut, summary="需求详情")
def get_demand(
    demand_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> DemandOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if not can_view_demand(db, demand, user):
        raise BusinessError(ErrorCode.FORBIDDEN, "该需求未公开或不在你的可见范围内", 403)
    return DemandOut.model_validate(serialize_demand(db, demand, user))


@router.put("/{demand_id}", response_model=DemandOut, summary="编辑需求")
def update_demand(
    demand_id: int,
    payload: DemandUpdateIn,
    enterprise: Enterprise = Depends(require_verified_enterprise),
    db: Session = Depends(get_db),
) -> DemandOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if demand.enterprise_id != enterprise.id:
        raise BusinessError(ErrorCode.FORBIDDEN, "只能编辑本企业发布的需求", 403)
    if demand.status in (
        DemandStatus.DISPATCHED.value,
        DemandStatus.CLAIMED.value,
        DemandStatus.NEGOTIATING.value,
        DemandStatus.SIGNED.value,
        DemandStatus.COMPLETED.value,
        DemandStatus.OFFLINE.value,
    ):
        raise BusinessError(ErrorCode.DEMAND_STATE_INVALID, "需求已进入派送或对接流程，不能再修改", 409)

    changes = payload.model_dump(exclude_unset=True)
    submit = changes.pop("submit", None)
    if "discipline_codes" in changes and changes["discipline_codes"]:
        _, industry_code = _check_codes_and_industry(
            db, changes["discipline_codes"], changes.get("industry_code", demand.industry_code)
        )
        changes["industry_code"] = industry_code
    apply_demand_payload(demand, changes)
    if submit or demand.status not in (DemandStatus.DRAFT.value, DemandStatus.REJECTED.value):
        _check_targets(
            db, demand.publish_mode, demand.target_discipline_codes or [], demand.target_team_ids or []
        )

    data = {
        "title": demand.title,
        "problem_desc": demand.problem_desc,
        "current_loss": demand.current_loss,
        "expected_goals": demand.expected_goals,
        "publish_mode": demand.publish_mode,
        "target_discipline_codes": demand.target_discipline_codes,
        "target_team_ids": demand.target_team_ids,
        "contact": demand.contact,
    }
    if submit or demand.status not in (DemandStatus.DRAFT.value, DemandStatus.REJECTED.value):
        demand.loss_amount, demand.loss_hours = validate_demand_payload(data)
    else:
        demand.loss_amount, demand.loss_hours = extract_loss_metrics(demand.current_loss)

    if submit:
        demand.audit_status = AuditStatus.PENDING.value
        demand.status = DemandStatus.PENDING_REVIEW.value
        demand.audit_reason = ""
        notify_admins(
            db,
            "需求修改后重新提交审核",
            f"「{demand.title}」已更新，请复核编码与字段。",
            "audit",
            f"/admin/demands/{demand.id}",
        )
    db.commit()
    db.refresh(demand)
    return DemandOut.model_validate(serialize_demand(db, demand, enterprise.user))


@router.post("/{demand_id}/submit", response_model=DemandOut, summary="提交审核")
def submit_demand(
    demand_id: int,
    enterprise: Enterprise = Depends(require_verified_enterprise),
    db: Session = Depends(get_db),
) -> DemandOut:
    demand = db.get(Demand, demand_id)
    if not demand or demand.enterprise_id != enterprise.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if demand.status not in (DemandStatus.DRAFT.value, DemandStatus.REJECTED.value):
        raise BusinessError(ErrorCode.DEMAND_STATE_INVALID, "当前状态不能提交审核", 409)
    validate_demand_payload(
        {
            "title": demand.title,
            "problem_desc": demand.problem_desc,
            "current_loss": demand.current_loss,
            "expected_goals": demand.expected_goals,
            "publish_mode": demand.publish_mode,
            "target_discipline_codes": demand.target_discipline_codes,
            "target_team_ids": demand.target_team_ids,
            "contact": demand.contact,
        }
    )
    _check_targets(
        db, demand.publish_mode, demand.target_discipline_codes or [], demand.target_team_ids or []
    )
    demand.audit_status = AuditStatus.PENDING.value
    demand.status = DemandStatus.PENDING_REVIEW.value
    demand.audit_reason = ""
    notify_admins(
        db, "新需求待审核", f"「{demand.title}」已提交审核。", "audit", f"/admin/demands/{demand.id}"
    )
    db.commit()
    db.refresh(demand)
    return DemandOut.model_validate(serialize_demand(db, demand, enterprise.user))


@router.delete("/{demand_id}", response_model=DemandOut, summary="下架需求")
def offline_demand(
    demand_id: int,
    enterprise: Enterprise = Depends(get_current_enterprise),
    db: Session = Depends(get_db),
) -> DemandOut:
    demand = db.get(Demand, demand_id)
    if not demand or demand.enterprise_id != enterprise.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if demand.status in (
        DemandStatus.CLAIMED.value,
        DemandStatus.NEGOTIATING.value,
        DemandStatus.SIGNED.value,
        DemandStatus.COMPLETED.value,
    ):
        raise BusinessError(ErrorCode.DEMAND_STATE_INVALID, "需求已进入对接流程，不能下架", 409)
    demand.status = DemandStatus.OFFLINE.value
    demand.audit_status = AuditStatus.REJECTED.value
    demand.audit_reason = "企业主动下架"
    db.query(Dispatch).filter(
        Dispatch.demand_id == demand.id, Dispatch.status == DispatchStatus.PENDING.value
    ).update(
        {
            Dispatch.status: DispatchStatus.CLOSED.value,
            Dispatch.reason: "需求已被企业下架",
            Dispatch.responded_at: utcnow(),
        }
    )
    db.commit()
    db.refresh(demand)
    return DemandOut.model_validate(serialize_demand(db, demand, enterprise.user))


@router.post("/{demand_id}/view", summary="记录一次浏览")
def record_view(demand_id: int, db: Session = Depends(get_db)) -> dict:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    demand.view_count += 1
    db.commit()
    return {"view_count": demand.view_count}


@router.get("/{demand_id}/contact", response_model=DemandContactOut, summary="查看需求联系方式")
def demand_contact(
    demand_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> DemandContactOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if not can_view_demand(db, demand, user):
        raise BusinessError(ErrorCode.FORBIDDEN, "无权查看该需求", 403)
    if not can_view_demand_contact(db, demand, user):
        return DemandContactOut(
            visible=False,
            items=[],
            message="联系方式在团队认领并由双方确认后可见；可先在站内留言沟通。",
        )
    return DemandContactOut(visible=True, items=demand.contact or [], message="")


@router.get("/{demand_id}/dispatches", response_model=list[DispatchOut], summary="需求派送记录")
def demand_dispatches(
    demand_id: int,
    user: User = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> list[DispatchOut]:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if not user or (user.role != Role.ADMIN.value and demand.user_id != user.id):
        raise BusinessError(ErrorCode.FORBIDDEN, "只有需求发布方或管理员可以查看派送记录", 403)
    rows = (
        db.query(Dispatch)
        .filter(Dispatch.demand_id == demand_id)
        .order_by(Dispatch.round.desc(), Dispatch.score.desc())
        .all()
    )
    return [DispatchOut.model_validate(serialize_dispatch(db, row)) for row in rows]


@router.get("/{demand_id}/team-matches", response_model=TeamMatchPreview, summary="为本企业需求预览匹配团队")
def preview_team_matches(
    demand_id: int,
    enterprise: Enterprise = Depends(get_current_enterprise),
    db: Session = Depends(get_db),
) -> TeamMatchPreview:
    demand = db.get(Demand, demand_id)
    if not demand or demand.enterprise_id != enterprise.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "未找到本企业的需求", 404)

    return TeamMatchPreview(
        demand_id=demand.id,
        demand_title=demand.title,
        weights=dispatch_engine.CAPABILITY_MATCH_WEIGHTS,
        candidates=[
            TeamMatchCandidate(
                team_id=result["team"].id,
                team_name=result["team"].name,
                school=result["team"].school,
                capability_card_id=result["card"].id,
                capability_title=result["card"].title,
                score=result["score"],
                score_detail=result["detail"],
            )
            for result in dispatch_engine.find_candidates(db, demand)
        ],
    )


@router.get("/{demand_id}/dockings", response_model=list[DockingOut], summary="需求对接记录")
def demand_dockings(
    demand_id: int,
    user: User = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> list[DockingOut]:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if not user or (user.role != Role.ADMIN.value and demand.user_id != user.id):
        raise BusinessError(ErrorCode.FORBIDDEN, "只有需求发布方或管理员可以查看对接记录", 403)
    rows = db.query(Docking).filter(Docking.demand_id == demand_id).order_by(Docking.created_at.desc()).all()
    return [DockingOut.model_validate(serialize_docking(db, row)) for row in rows]


@router.get("/{demand_id}/similar", response_model=list[DemandCardOut], summary="相似需求推荐")
def similar_demands(
    demand_id: int,
    limit: int = Query(default=6, ge=1, le=20),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> list[DemandCardOut]:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    query = db.query(Demand).filter(
        Demand.id != demand_id,
        Demand.audit_status == AuditStatus.APPROVED.value,
        Demand.status.in_(list(PUBLISHED_DEMAND_STATUSES)),
    )
    rows = []
    for item in query.order_by(Demand.published_at.desc()).limit(100).all():
        if set(item.discipline_codes or []) & set(demand.discipline_codes or []) or item.industry_code == demand.industry_code:
            if can_view_demand(db, item, user):
                rows.append(item)
        if len(rows) >= limit:
            break
    return [DemandCardOut.model_validate(serialize_demand_card(db, item)) for item in rows]
