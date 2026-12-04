from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import Pagination, require_admin
from app.core.errors import BusinessError, ErrorCode
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    Achievement,
    AdminLog,
    AuditStatus,
    CapabilityCard,
    Demand,
    DemandStatus,
    Dispatch,
    DispatchStatus,
    Docking,
    DockingStatus,
    Enterprise,
    Role,
    Team,
    User,
    VerificationStatus,
)
from app.schemas.capability import AuditIn, CapabilityOut
from app.schemas.achievement import AchievementOut
from app.schemas.common import MessageOut, Page
from app.schemas.demand import DemandOut
from app.schemas.interaction import AdminUserUpdateIn, AuditLogOut
from app.schemas.stats import ConversionOut, CountItem, OverviewOut
from app.schemas.user import UserOut
from app.services import dispatch_engine
from app.services.notification_service import notify
from app.services.presenters import serialize_achievement, serialize_capability, serialize_demand

router = APIRouter(prefix="/admin", tags=["后台管理"])


def _log(db: Session, admin: User, action: str, target_type: str, target_id: int | None, detail: dict) -> None:
    db.add(
        AdminLog(
            operator_id=admin.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail,
        )
    )


@router.get("/demands", response_model=Page[DemandOut], summary="需求审核列表")
def admin_demands(
    audit_status: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[DemandOut]:
    query = db.query(Demand)
    if audit_status:
        query = query.filter(Demand.audit_status == audit_status)
    if status:
        query = query.filter(Demand.status == status)
    if keyword:
        query = query.filter(Demand.title.like(f"%{keyword}%"))
    total = query.count()
    rows = (
        query.order_by(Demand.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[DemandOut](
        items=[DemandOut.model_validate(serialize_demand(db, row, admin)) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/demands/{demand_id}/audit", response_model=DemandOut, summary="审核需求")
def audit_demand(
    demand_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DemandOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    if demand.audit_status == AuditStatus.APPROVED.value and not payload.approved:
        raise BusinessError(ErrorCode.AUDIT_STATE_INVALID, "已通过的需求请使用下架操作", 409)
    if payload.approved:
        demand.audit_status = AuditStatus.APPROVED.value
        demand.audit_reason = ""
        demand.published_at = demand.published_at or utcnow()
        demand.status = DemandStatus.PENDING_DISPATCH.value
        dispatch_result = dispatch_engine.publish_demand(db, demand)
        message = "需求已通过审核，" + dispatch_result["message"]
        notify(
            db,
            demand.user_id,
            "需求审核通过",
            f"「{demand.title}」已通过审核。{dispatch_result['message']}",
            "audit",
            f"/projects/demands/{demand.id}",
        )
    else:
        demand.audit_status = AuditStatus.REJECTED.value
        demand.status = DemandStatus.REJECTED.value
        demand.audit_reason = payload.reason or "字段不完整，请补充后重新提交"
        message = "需求已退回"
        notify(
            db,
            demand.user_id,
            "需求被退回",
            f"「{demand.title}」被退回：{demand.audit_reason}",
            "audit",
            f"/projects/demands/{demand.id}",
        )
    _log(
        db,
        admin,
        "demand_audit",
        "demand",
        demand.id,
        {"approved": payload.approved, "reason": payload.reason},
    )
    db.commit()
    db.refresh(demand)
    return DemandOut.model_validate(serialize_demand(db, demand, admin))


@router.post("/demands/{demand_id}/offline", response_model=MessageOut, summary="下架需求")
def offline_demand(
    demand_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MessageOut:
    demand = db.get(Demand, demand_id)
    if not demand:
        raise BusinessError(ErrorCode.NOT_FOUND, "需求不存在", 404)
    demand.status = DemandStatus.OFFLINE.value
    demand.audit_status = AuditStatus.REJECTED.value
    demand.audit_reason = payload.reason or "平台下架"
    db.query(Dispatch).filter(
        Dispatch.demand_id == demand.id, Dispatch.status == DispatchStatus.PENDING.value
    ).update(
        {
            Dispatch.status: DispatchStatus.CLOSED.value,
            Dispatch.reason: "需求已下架",
            Dispatch.responded_at: utcnow(),
        }
    )
    _log(db, admin, "demand_offline", "demand", demand.id, {"reason": demand.audit_reason})
    notify(db, demand.user_id, "需求已下架", f"「{demand.title}」：{demand.audit_reason}", "audit")
    db.commit()
    return MessageOut(message="需求已下架")


@router.get("/capabilities", response_model=Page[CapabilityOut], summary="能力卡审核列表")
def admin_capabilities(
    audit_status: str | None = None,
    keyword: str | None = None,
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[CapabilityOut]:
    query = db.query(CapabilityCard)
    if audit_status:
        query = query.filter(CapabilityCard.audit_status == audit_status)
    if keyword:
        query = query.filter(CapabilityCard.title.like(f"%{keyword}%"))
    total = query.count()
    rows = (
        query.order_by(CapabilityCard.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[CapabilityOut](
        items=[CapabilityOut.model_validate(serialize_capability(db, row, admin)) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/capabilities/{card_id}/audit", response_model=CapabilityOut, summary="审核能力卡")
def audit_capability(
    card_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    card = db.get(CapabilityCard, card_id)
    if not card:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    card.audit_status = AuditStatus.APPROVED.value if payload.approved else AuditStatus.REJECTED.value
    card.audit_reason = "" if payload.approved else (payload.reason or "指标未量化或字段不完整")
    team = db.get(Team, card.team_id)
    if team:
        notify(
            db,
            team.user_id,
            "能力卡审核通过" if payload.approved else "能力卡被退回",
            f"「{card.title}」{ '已上架，可参与派送' if payload.approved else '：' + card.audit_reason }",
            "audit",
            f"/capabilities/{card.id}",
        )
    _log(
        db,
        admin,
        "capability_audit",
        "capability",
        card.id,
        {"approved": payload.approved, "reason": payload.reason},
    )
    db.commit()
    db.refresh(card)
    return CapabilityOut.model_validate(serialize_capability(db, card, admin))


@router.post("/capabilities/{card_id}/offline", response_model=MessageOut, summary="下架能力卡")
def offline_capability(
    card_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MessageOut:
    card = db.get(CapabilityCard, card_id)
    if not card:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    card.is_active = False
    card.audit_reason = payload.reason or "平台下架"
    team = db.get(Team, card.team_id)
    if team:
        notify(db, team.user_id, "能力卡已下架", f"「{card.title}」：{card.audit_reason}", "audit")
    _log(db, admin, "capability_offline", "capability", card.id, {"reason": card.audit_reason})
    db.commit()
    return MessageOut(message="能力卡已下架")


@router.get("/achievements", response_model=Page[AchievementOut], summary="成果审核列表")
def admin_achievements(
    audit_status: str | None = None,
    keyword: str | None = None,
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[AchievementOut]:
    query = db.query(Achievement)
    if audit_status:
        query = query.filter(Achievement.audit_status == audit_status)
    if keyword:
        query = query.filter(Achievement.title.like(f"%{keyword}%"))
    total = query.count()
    rows = (
        query.order_by(Achievement.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[AchievementOut](
        items=[AchievementOut.model_validate(serialize_achievement(db, row, admin)) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/achievements/{achievement_id}/audit", response_model=AchievementOut, summary="审核成果")
def audit_achievement(
    achievement_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AchievementOut:
    item = db.get(Achievement, achievement_id)
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    item.audit_status = AuditStatus.APPROVED.value if payload.approved else AuditStatus.REJECTED.value
    item.audit_reason = "" if payload.approved else (payload.reason or "材料不完整")
    team = db.get(Team, item.team_id)
    if team:
        notify(
            db,
            team.user_id,
            "成果审核通过" if payload.approved else "成果被退回",
            f"「{item.title}」{ '已上架' if payload.approved else '：' + item.audit_reason }",
            "audit",
            f"/projects/achievements/{item.id}",
        )
    _log(
        db,
        admin,
        "achievement_audit",
        "achievement",
        item.id,
        {"approved": payload.approved, "reason": payload.reason},
    )
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(serialize_achievement(db, item, admin))


@router.post("/achievements/{achievement_id}/offline", response_model=MessageOut, summary="下架成果")
def offline_achievement(
    achievement_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MessageOut:
    item = db.get(Achievement, achievement_id)
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "成果不存在", 404)
    item.audit_status = AuditStatus.REJECTED.value
    item.audit_reason = payload.reason or "平台下架"
    _log(db, admin, "achievement_offline", "achievement", item.id, {"reason": item.audit_reason})
    db.commit()
    return MessageOut(message="成果已下架")


@router.get("/users", response_model=Page[UserOut], summary="用户管理")
def admin_users(
    role: str | None = Query(default=None, pattern="^(admin|enterprise|team)$"),
    verification_status: str | None = None,
    keyword: str | None = None,
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[UserOut]:
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if verification_status:
        query = query.filter(User.verification_status == verification_status)
    if keyword:
        query = query.filter(
            or_(User.name.like(f"%{keyword}%"), User.phone.like(f"%{keyword}%"), User.org_name.like(f"%{keyword}%"))
        )
    total = query.count()
    rows = (
        query.order_by(User.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[UserOut](
        items=[UserOut.model_validate(row) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.put("/users/{user_id}", response_model=UserOut, summary="修改用户状态")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise BusinessError(ErrorCode.NOT_FOUND, "用户不存在", 404)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is not None:
            setattr(user, key, value)
    _log(db, admin, "user_update", "user", user.id, changes)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/verifications", response_model=Page[UserOut], summary="机构认证待审列表")
def verifications(
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[UserOut]:
    query = db.query(User).filter(User.verification_status == VerificationStatus.PENDING.value)
    total = query.count()
    rows = (
        query.order_by(User.created_at.asc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[UserOut](
        items=[UserOut.model_validate(row) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post("/users/{user_id}/verify", response_model=UserOut, summary="审核机构认证")
def verify_user(
    user_id: int,
    payload: AuditIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if not user:
        raise BusinessError(ErrorCode.NOT_FOUND, "用户不存在", 404)
    user.verification_status = (
        VerificationStatus.VERIFIED.value if payload.approved else VerificationStatus.REJECTED.value
    )
    user.verification_note = payload.reason or ""
    if payload.approved:
        if user.role == Role.ENTERPRISE.value:
            enterprise = db.query(Enterprise).filter(Enterprise.user_id == user.id).first()
            if enterprise:
                enterprise.verified_at = utcnow()
        elif user.role == Role.TEAM.value:
            team = db.query(Team).filter(Team.user_id == user.id).first()
            if team:
                team.verified_at = utcnow()
    notify(
        db,
        user.id,
        "机构认证通过" if payload.approved else "机构认证被退回",
        "认证已完成，可发布内容。" if payload.approved else f"退回原因：{user.verification_note}",
        "verification",
    )
    _log(
        db,
        admin,
        "user_verify",
        "user",
        user.id,
        {"approved": payload.approved, "reason": payload.reason},
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/logs", response_model=Page[AuditLogOut], summary="管理操作日志")
def admin_logs(
    pagination: Pagination = Depends(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Page[AuditLogOut]:
    query = db.query(AdminLog)
    total = query.count()
    rows = (
        query.order_by(AdminLog.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[AuditLogOut](
        items=[AuditLogOut.model_validate(row) for row in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/stats/overview", response_model=OverviewOut, summary="后台基础统计")
def stats_overview(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> OverviewOut:
    demands_by_status = dict(db.query(Demand.status, func.count(Demand.id)).group_by(Demand.status).all())
    dispatches_by_status = dict(
        db.query(Dispatch.status, func.count(Dispatch.id)).group_by(Dispatch.status).all()
    )
    dispatches_by_channel = dict(
        db.query(Dispatch.channel, func.count(Dispatch.id)).group_by(Dispatch.channel).all()
    )
    dockings_by_status = dict(
        db.query(Docking.status, func.count(Docking.id)).group_by(Docking.status).all()
    )

    dispatched_teams = db.query(Dispatch).count()
    claimed_teams = db.query(Dispatch).filter(Dispatch.status == DispatchStatus.ACCEPTED.value).count()
    signed_teams = (
        db.query(Docking)
        .filter(Docking.status.in_([DockingStatus.SIGNED.value, DockingStatus.COMPLETED.value]))
        .count()
    )
    claimed_demands = (
        db.query(Demand)
        .filter(
            Demand.status.in_(
                [
                    DemandStatus.CLAIMED.value,
                    DemandStatus.NEGOTIATING.value,
                    DemandStatus.SIGNED.value,
                    DemandStatus.COMPLETED.value,
                ]
            )
        )
        .count()
    )
    signed_demands = (
        db.query(Demand)
        .filter(Demand.status.in_([DemandStatus.SIGNED.value, DemandStatus.COMPLETED.value]))
        .count()
    )

    # 学科热度：交叉编码归一到学科门类后统计
    from app.services.access import code_discipline
    from app.services.code_service import get_code_map

    code_map = get_code_map(db)
    discipline_counter: Counter[str] = Counter()
    for demand in db.query(Demand).filter(Demand.audit_status == AuditStatus.APPROVED.value).all():
        seen: set[str] = set()
        for code in demand.discipline_codes or []:
            normalized = code_discipline(code, code_map)
            if normalized in seen:
                continue
            seen.add(normalized)
            row = code_map.get(normalized)
            discipline_counter[row.name if row else normalized] += 1
    top_disciplines = [
        CountItem(name=name, value=value)
        for name, value in discipline_counter.most_common(8)
    ]

    return OverviewOut(
        users_total=db.query(User).count(),
        enterprises_total=db.query(Enterprise).count(),
        teams_total=db.query(Team).count(),
        capabilities_total=db.query(CapabilityCard).filter(
            CapabilityCard.audit_status == AuditStatus.APPROVED.value
        ).count(),
        demands_total=db.query(Demand).count(),
        achievements_total=db.query(Achievement).filter(
            Achievement.audit_status == AuditStatus.APPROVED.value
        ).count(),
        dispatches_total=dispatched_teams,
        dockings_total=db.query(Docking).count(),
        ai_pool_count=db.query(Demand).filter(Demand.in_ai_pool.is_(True)).count(),
        pending_audit={
            "demands": db.query(Demand).filter(Demand.audit_status == AuditStatus.PENDING.value).count(),
            "capabilities": db.query(CapabilityCard)
            .filter(CapabilityCard.audit_status == AuditStatus.PENDING.value)
            .count(),
            "achievements": db.query(Achievement)
            .filter(Achievement.audit_status == AuditStatus.PENDING.value)
            .count(),
            "verifications": db.query(User)
            .filter(User.verification_status == VerificationStatus.PENDING.value)
            .count(),
        },
        demands_by_status=demands_by_status,
        dispatches_by_status=dispatches_by_status,
        dispatches_by_channel=dispatches_by_channel,
        dockings_by_status=dockings_by_status,
        conversion=ConversionOut(
            dispatched_teams=dispatched_teams,
            claimed_teams=claimed_teams,
            signed_teams=signed_teams,
            dispatch_to_claim_rate=round(claimed_teams / dispatched_teams, 4) if dispatched_teams else 0.0,
            claim_to_sign_rate=round(signed_teams / claimed_teams, 4) if claimed_teams else 0.0,
            claim_to_sign_by_demand_rate=round(signed_demands / claimed_demands, 4)
            if claimed_demands
            else 0.0,
        ),
        top_disciplines=top_disciplines,
    )
