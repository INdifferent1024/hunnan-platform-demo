from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import (
    CodeDict,
    Demand,
    DemandStatus,
    Dispatch,
    DispatchStatus,
    Docking,
    Enterprise,
    Role,
    Team,
    User,
)

PUBLISHED_DEMAND_STATUSES = {
    DemandStatus.PENDING_DISPATCH.value,
    DemandStatus.DISPATCHED.value,
    DemandStatus.CLAIMED.value,
    DemandStatus.NEGOTIATING.value,
    DemandStatus.SIGNED.value,
    DemandStatus.COMPLETED.value,
}


def is_admin(user: User | None) -> bool:
    return bool(user and user.role == Role.ADMIN.value)


def user_team(db: Session, user: User | None) -> Team | None:
    if not user or user.role != Role.TEAM.value:
        return None
    return db.query(Team).filter(Team.user_id == user.id).first()


def user_enterprise(db: Session, user: User | None) -> Enterprise | None:
    if not user or user.role != Role.ENTERPRISE.value:
        return None
    return db.query(Enterprise).filter(Enterprise.user_id == user.id).first()


def code_discipline(code: str, code_map: dict[str, CodeDict]) -> str:
    """把学科门类编码或交叉编码统一归一到 DISC-* 学科编码。

    编码字典里学科门类行没有 discipline_code（它就是学科本身），
    交叉编码行才有 discipline_code；不能简单按 "-" 截断，否则
    DISC-JX 和 DISC-JSJ 都会被归成 "DISC"，导致跨学科误匹配。
    """
    item = code_map.get(code)
    if item:
        if item.dimension == "discipline":
            return item.code
        if item.discipline_code:
            return item.discipline_code
    if code.startswith("DISC-"):
        return code
    # 兼容只传 "JX-ZZ" 而字典尚未加载到该行的情况
    prefix = code.split("-")[0]
    for candidate in code_map.values():
        if candidate.dimension == "discipline" and candidate.code.split("-")[-1] == prefix:
            return candidate.code
    return prefix


def code_matches_discipline(code: str, discipline: str, code_map: dict[str, CodeDict]) -> bool:
    """支持 DISC-JX / JX / JX-ZZ 三种写法互相匹配。"""
    target = (discipline or "").strip()
    if not target:
        return True
    if code == target:
        return True
    normalized = code_discipline(code, code_map)
    if normalized == target:
        return True
    if target == normalized.split("-")[-1]:
        return True
    if target.startswith("DISC-") and code.split("-")[0] == target.split("-")[-1]:
        return True
    return False


def codes_match_discipline(codes: list[str], discipline: str, code_map: dict[str, CodeDict]) -> bool:
    if not discipline:
        return True
    return any(code_matches_discipline(code, discipline, code_map) for code in (codes or []))


def can_view_demand(db: Session, demand: Demand, user: User | None) -> bool:
    if is_admin(user):
        return True
    if user and demand.user_id == user.id:
        return True
    if demand.audit_status != "approved" or demand.status not in PUBLISHED_DEMAND_STATUSES:
        return False
    if demand.publish_mode == "public":
        return True
    if not user or user.role != Role.TEAM.value:
        return False

    team = user_team(db, user)
    if not team:
        return False

    if demand.publish_mode == "team":
        if team.id in (demand.target_team_ids or []):
            return True
    if demand.publish_mode == "discipline":
        codes = {c.code: c for c in db.query(CodeDict).filter(CodeDict.dimension == "cross").all()}
        demand_disciplines = {code_discipline(c, codes) for c in (demand.target_discipline_codes or [])}
        team_disciplines = {code_discipline(c, codes) for c in (team.discipline_codes or [])}
        if demand_disciplines & team_disciplines:
            return True

    # 已派送到的团队始终可以查看
    dispatched = (
        db.query(Dispatch)
        .filter(Dispatch.demand_id == demand.id, Dispatch.team_id == team.id)
        .first()
    )
    return dispatched is not None


def can_view_demand_contact(db: Session, demand: Demand, user: User | None) -> bool:
    if is_admin(user):
        return True
    if user and demand.user_id == user.id:
        return True
    if not user or user.role != Role.TEAM.value:
        return False
    team = user_team(db, user)
    if not team:
        return False
    docking = (
        db.query(Docking)
        .filter(Docking.demand_id == demand.id, Docking.team_id == team.id, Docking.contact_exchanged.is_(True))
        .first()
    )
    if docking:
        return True
    dispatch = (
        db.query(Dispatch)
        .filter(
            Dispatch.demand_id == demand.id,
            Dispatch.team_id == team.id,
            Dispatch.status == DispatchStatus.ACCEPTED.value,
        )
        .first()
    )
    return dispatch is not None


def can_view_capability_contact(db: Session, card, user: User | None) -> bool:
    if is_admin(user):
        return True
    if not user:
        return False
    team = user_team(db, user)
    if team and team.id == card.team_id:
        return True
    enterprise = user_enterprise(db, user)
    if not enterprise:
        return False
    return (
        db.query(Dispatch)
        .join(Demand, Demand.id == Dispatch.demand_id)
        .filter(Demand.enterprise_id == enterprise.id, Dispatch.team_id == card.team_id)
        .first()
        is not None
    )


def can_operate_docking(db: Session, docking: Docking, user: User | None) -> bool:
    if not user:
        return False
    if is_admin(user):
        return True
    if dockings_enterprise_user_id(db, docking) == user.id:
        return True
    team = user_team(db, user)
    return bool(team and team.id == docking.team_id)


def dockings_enterprise_user_id(db: Session, docking: Docking) -> int | None:
    enterprise = db.get(Enterprise, docking.enterprise_id)
    return enterprise.user_id if enterprise else None
