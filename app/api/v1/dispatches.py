from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import (
    Pagination,
    get_current_team,
    get_current_user,
    require_admin,
    require_team,
)
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import (
    Demand,
    DemandStatus,
    Dispatch,
    DispatchStatus,
    Role,
    Team,
    User,
)
from app.schemas.common import Page
from app.schemas.dispatch import (
    AcceptIn,
    AcceptResultOut,
    AIPoolRunOut,
    DeclineIn,
    DeclineResultOut,
    DispatchOut,
    DispatchRunOut,
)
from app.schemas.docking import DockingOut
from app.services import dispatch_engine
from app.services.access import user_team
from app.services.presenters import serialize_dispatch

router = APIRouter(prefix="/dispatch", tags=["派送引擎"])


def _dispatch_out(db: Session, row: Dispatch) -> DispatchOut:
    return DispatchOut.model_validate(serialize_dispatch(db, row))


@router.get("", response_model=Page[DispatchOut], summary="派送记录")
def list_dispatches(
    status: str | None = None,
    round: int | None = Query(default=None, ge=0),
    channel: str | None = Query(default=None, pattern="^(rule|ai)$"),
    demand_id: int | None = None,
    team_id: int | None = None,
    pagination: Pagination = Depends(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[DispatchOut]:
    query = db.query(Dispatch)
    if user.role == Role.ADMIN.value:
        pass
    elif user.role == Role.TEAM.value:
        team = user_team(db, user)
        if not team:
            raise BusinessError(ErrorCode.VERIFICATION_REQUIRED, "请先完善团队信息", 403)
        query = query.filter(Dispatch.team_id == team.id)
    elif user.role == Role.ENTERPRISE.value:
        query = query.join(Demand, Demand.id == Dispatch.demand_id).filter(Demand.user_id == user.id)
    else:
        raise BusinessError(ErrorCode.FORBIDDEN, "无权查看派送记录", 403)

    if status:
        query = query.filter(Dispatch.status == status)
    if round is not None:
        query = query.filter(Dispatch.round == round)
    if channel:
        query = query.filter(Dispatch.channel == channel)
    if demand_id:
        query = query.filter(Dispatch.demand_id == demand_id)
    if team_id:
        query = query.filter(Dispatch.team_id == team_id)

    total = query.count()
    rows = (
        query.order_by(Dispatch.sent_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[DispatchOut](
        items=[_dispatch_out(db, row) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/mine", response_model=Page[DispatchOut], summary="团队派送收件箱")
def my_dispatches(
    status: str | None = Query(default="pending", pattern="^(pending|accepted|declined|expired|closed)$"),
    pagination: Pagination = Depends(),
    team: Team = Depends(get_current_team),
    db: Session = Depends(get_db),
) -> Page[DispatchOut]:
    query = db.query(Dispatch).filter(Dispatch.team_id == team.id)
    if status:
        query = query.filter(Dispatch.status == status)
    total = query.count()
    rows = (
        query.order_by(Dispatch.sent_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[DispatchOut](
        items=[_dispatch_out(db, row) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/ai-pool", summary="AI 池需求列表（管理员）")
def ai_pool(
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(Demand).filter(Demand.in_ai_pool.is_(True))
    total = query.count()
    rows = (
        query.order_by(Demand.published_at.desc().nullslast())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return {
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "status": item.status,
                "dispatch_round": item.dispatch_round,
                "ai_pushed_at": item.ai_pushed_at,
                "published_at": item.published_at,
            }
            for item in rows
        ],
        "total": total,
        "page": pagination.page,
        "page_size": pagination.page_size,
    }


@router.get("/monitor", summary="派送监控（管理员）")
def monitor(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    by_status = dict(
        db.query(Dispatch.status, func.count(Dispatch.id)).group_by(Dispatch.status).all()
    )
    by_channel = dict(
        db.query(Dispatch.channel, func.count(Dispatch.id)).group_by(Dispatch.channel).all()
    )
    by_round = dict(db.query(Dispatch.round, func.count(Dispatch.id)).group_by(Dispatch.round).all())
    ai_pool_count = db.query(Demand).filter(Demand.in_ai_pool.is_(True)).count()
    pending = db.query(Dispatch).filter(Dispatch.status == DispatchStatus.PENDING.value).count()
    return {
        "dispatches_total": db.query(Dispatch).count(),
        "pending_total": pending,
        "ai_pool_demands": ai_pool_count,
        "by_status": by_status,
        "by_channel": by_channel,
        "by_round": {str(key): value for key, value in by_round.items()},
    }


@router.post("/run/{demand_id}", response_model=DispatchRunOut, summary="手动触发派送（管理员）")
def run_dispatch(
    demand_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DispatchRunOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if demand.audit_status != "approved" or demand.status not in (
        DemandStatus.PENDING_DISPATCH.value,
        DemandStatus.DISPATCHED.value,
    ):
        raise BusinessError(ErrorCode.DEMAND_STATE_INVALID, "只有待派送/已派送的需求可以触发派送", 409)

    if demand.status == DemandStatus.PENDING_DISPATCH.value and demand.dispatch_round == 0:
        result = dispatch_engine.publish_demand(db, demand)
    else:
        created = dispatch_engine.advance_round(db, demand)
        result = {
            "demand_id": demand.id,
            "status": demand.status,
            "status_label": "已派送" if created else "待派送",
            "round": demand.dispatch_round,
            "in_ai_pool": demand.in_ai_pool,
            "dispatched": len(created),
            "items": created,
            "message": f"进入第 {demand.dispatch_round} 轮派送" if created else "暂无新的匹配团队，已转入 AI 池",
        }
    db.commit()
    return DispatchRunOut(
        demand_id=result["demand_id"],
        status=result["status"],
        status_label=result["status_label"],
        round=result["round"],
        in_ai_pool=result["in_ai_pool"],
        dispatched=result["dispatched"],
        items=[_dispatch_out(db, item) for item in result["items"]],
        message=result["message"],
    )


@router.post("/ai-pool/run", response_model=AIPoolRunOut, summary="运行一次 AI 池推送（管理员）")
def run_ai_pool(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AIPoolRunOut:
    result = dispatch_engine.run_ai_pool(db)
    db.commit()
    details = [
        DispatchRunOut(
            demand_id=item["demand_id"],
            status=item["status"],
            status_label=item["status_label"],
            round=item["round"],
            in_ai_pool=item["in_ai_pool"],
            dispatched=item["dispatched"],
            items=[_dispatch_out(db, row) for row in item["items"]],
            message=item["message"],
        )
        for item in result["details"]
    ]
    return AIPoolRunOut(
        demands_processed=result["demands_processed"],
        dispatched=result["dispatched"],
        details=details,
    )


@router.post("/expire", summary="处理过期派送（管理员/定时任务）")
def expire_dispatches(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    count = dispatch_engine.expire_pending_dispatches(db)
    db.commit()
    return {"expired": count, "message": "已处理过期派送并自动推进轮次"}


@router.post("/{dispatch_id}/accept", response_model=AcceptResultOut, summary="团队认领需求")
def accept_dispatch(
    dispatch_id: int,
    payload: AcceptIn,
    user: User = Depends(require_team),
    db: Session = Depends(get_db),
) -> AcceptResultOut:
    dispatch = db.get(Dispatch, dispatch_id)
    if not dispatch:
        raise BusinessError(ErrorCode.NOT_FOUND, "派送记录不存在", 404)
    docking = dispatch_engine.accept_dispatch(db, dispatch, user, payload.note)
    db.commit()
    db.refresh(dispatch)
    db.refresh(docking)
    return AcceptResultOut(
        dispatch=_dispatch_out(db, dispatch),
        docking_id=docking.id,
        docking_status=docking.status,
        message="已认领，联系方式已开放，可进入对接工作区",
    )


@router.post("/{dispatch_id}/decline", response_model=DeclineResultOut, summary="团队拒绝派送")
def decline_dispatch(
    dispatch_id: int,
    payload: DeclineIn,
    user: User = Depends(require_team),
    db: Session = Depends(get_db),
) -> DeclineResultOut:
    dispatch = db.get(Dispatch, dispatch_id)
    if not dispatch:
        raise BusinessError(ErrorCode.NOT_FOUND, "派送记录不存在", 404)
    result = dispatch_engine.decline_dispatch(db, dispatch, user, payload.reason)
    db.commit()
    return DeclineResultOut(
        advanced=result["advanced"],
        next_round=result["next_round"],
        created=result["created"],
        message="已记录拒绝，系统将按规则推进下一轮" if result["advanced"] else "已记录拒绝",
    )
