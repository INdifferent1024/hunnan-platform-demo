from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session, contains_eager

from app.core.config import settings
from app.core.errors import BusinessError, ErrorCode
from app.db.base import utcnow
from app.models import (
    CapabilityCard,
    CodeDict,
    Demand,
    DemandStatus,
    Dispatch,
    DispatchChannel,
    DispatchStatus,
    Docking,
    DockingLog,
    DockingStatus,
    Enterprise,
    PublishMode,
    Role,
    Team,
    User,
)
from app.services import code_service
from app.services.access import can_view_demand
from app.services.matching_features import INDUSTRY_RELATIONS, text_bigrams
from app.services.notification_service import notify, notify_admins

DISPATCHABLE_DEMAND_STATUSES = {
    DemandStatus.PENDING_DISPATCH.value,
    DemandStatus.DISPATCHED.value,
}
CAPABILITY_MATCH_WEIGHTS = {"discipline": 45, "industry": 30, "indicator": 25}

UNIT_TABLE: dict[str, tuple[str, float]] = {
    "mm": ("length", 1.0),
    "毫米": ("length", 1.0),
    "cm": ("length", 10.0),
    "厘米": ("length", 10.0),
    "m": ("length", 1000.0),
    "米": ("length", 1000.0),
    "um": ("length", 0.001),
    "μm": ("length", 0.001),
    "微米": ("length", 0.001),
    "nm": ("length", 0.000001),
    "纳米": ("length", 0.000001),
    "s": ("time", 1.0),
    "秒": ("time", 1.0),
    "min": ("time", 60.0),
    "分钟": ("time", 60.0),
    "h": ("time", 3600.0),
    "小时": ("time", 3600.0),
    "天": ("time", 86400.0),
    "日": ("time", 86400.0),
    "%": ("percent", 1.0),
    "％": ("percent", 1.0),
    "万元": ("money", 1.0),
    "万": ("money", 1.0),
    "元": ("money", 0.0001),
}

def _norm_unit(unit: str) -> tuple[str, float, str]:
    unit = (unit or "").strip()
    family, factor = UNIT_TABLE.get(unit, (unit.lower(), 1.0))
    return family, factor, unit


def _name_match(left: str, right: str) -> bool:
    left, right = (left or "").strip(), (right or "").strip()
    if not left or not right:
        return False
    if left in right or right in left:
        return True
    return any(left[i : i + 2] in right for i in range(max(0, len(left) - 1)))


def _compare_goal(goal: dict[str, Any], metric: dict[str, Any]) -> float | None:
    family_a, factor_a, _ = _norm_unit(str(goal.get("unit", "")))
    family_b, factor_b, _ = _norm_unit(str(metric.get("unit", "")))
    if family_a != family_b:
        return None
    if not _name_match(str(goal.get("name", "")), str(metric.get("name", ""))):
        return None
    try:
        goal_value = float(goal.get("value"))
        metric_value = float(metric.get("value"))
    except (TypeError, ValueError):
        return None
    goal_base = goal_value * factor_a
    metric_base = metric_value * factor_b
    direction = goal.get("direction") or metric.get("direction") or "equal"
    if direction == "auto":
        direction = "equal"
    if direction == "lower":
        return 1.0 if metric_base <= goal_base * 1.0001 else 0.0
    if direction == "higher":
        return 1.0 if metric_base >= goal_base * 0.9999 else 0.0
    if goal_base == 0:
        return 1.0 if metric_base == 0 else 0.0
    return 1.0 if abs(metric_base - goal_base) / abs(goal_base) <= 0.05 else 0.0


def _indicator_score(demand: Demand, card: CapabilityCard) -> tuple[float, dict[str, Any]]:
    components: dict[str, float | None] = {}
    detail: dict[str, Any] = {}

    constraints = demand.constraints or {}
    undertaking = card.undertaking or {}

    # 周期区间
    demand_cycle = constraints.get("cycle_days")
    if demand_cycle is None:
        demand_cycle = None
    card_cycle = undertaking.get("cycle_days_max")
    if demand_cycle is not None and card_cycle is not None:
        components["cycle"] = 1.0 if float(card_cycle) >= float(demand_cycle) else 0.2
        detail["cycle"] = {"demand_days": demand_cycle, "card_days_max": card_cycle}
    else:
        components["cycle"] = 0.5
        detail["cycle"] = {"demand_days": demand_cycle, "card_days_max": card_cycle}

    # 预算区间（万元）
    demand_min = constraints.get("budget_min")
    demand_max = constraints.get("budget_max")
    card_min = undertaking.get("budget_min")
    card_max = undertaking.get("budget_max")
    budget_score: float | None
    if (demand_max is not None and card_min is not None and float(demand_max) < float(card_min)) or (
        demand_min is not None and card_max is not None and float(demand_min) > float(card_max)
    ):
        budget_score = 0.0
    elif demand_max is not None or demand_min is not None or card_min is not None or card_max is not None:
        budget_score = 1.0
    else:
        budget_score = 0.5
    components["budget"] = budget_score
    detail["budget"] = {
        "demand": [demand_min, demand_max],
        "card": [card_min, card_max],
        "score": budget_score,
    }

    # 技术指标区间
    goal_scores: list[float] = []
    comparisons: list[dict[str, Any]] = []
    for goal in demand.expected_goals or []:
        best: float | None = None
        best_metric = None
        for metric in card.metrics or []:
            result = _compare_goal(goal, metric)
            if result is not None and (best is None or result > best):
                best, best_metric = result, metric
        if best is not None and best_metric is not None:
            goal_scores.append(best)
            comparisons.append({
                "goal": goal,
                "metric": {key: best_metric.get(key) for key in ("name", "value", "unit")},
                "score": best,
            })
    tech_score = sum(goal_scores) / len(goal_scores) if goal_scores else 0.5
    components["technical"] = tech_score
    detail["technical"] = {"comparisons": comparisons, "matched": len(goal_scores), "score": tech_score}

    values = [value for value in components.values() if value is not None]
    total = sum(values) / len(values) if values else 0.5
    detail["components"] = components
    return round(total, 4), detail


def _disciplines(codes: list[str] | None, code_map: dict[str, CodeDict]) -> set[str]:
    return {
        code_map[code].discipline_code
        for code in (codes or [])
        if code in code_map and code_map[code].discipline_code
    }


def _discipline_and_industry_scores(
    demand: Demand, card: CapabilityCard, code_map: dict[str, CodeDict]
) -> tuple[float, float, dict[str, Any]]:
    demand_disciplines = _disciplines(demand.discipline_codes, code_map)
    card_disciplines = _disciplines(card.discipline_codes, code_map)
    exact = set(demand.discipline_codes or []) & set(card.discipline_codes or [])
    if exact:
        discipline_score = 1.0
    elif demand_disciplines & card_disciplines:
        discipline_score = 0.65
    else:
        discipline_score = 0.0

    demand_industry = demand.industry_code
    card_industries = set(card.industry_codes or [])
    for code in card.discipline_codes or []:
        item = code_map.get(code)
        if item and item.industry_code:
            card_industries.add(item.industry_code)
    if demand_industry and demand_industry in card_industries:
        industry_score = 1.0
    else:
        industry_score = max(
            [INDUSTRY_RELATIONS.get((demand_industry, item), 0.0) for item in card_industries] or [0.0]
        )
    return discipline_score, industry_score, {
        "exact_codes": sorted(exact),
        "demand_disciplines": sorted(demand_disciplines),
        "card_disciplines": sorted(card_disciplines),
        "demand_industry": demand_industry,
        "card_industries": sorted(card_industries),
    }


def score_capability(demand: Demand, card: CapabilityCard, code_map: dict[str, CodeDict]) -> tuple[float, dict[str, Any]]:
    discipline_score, industry_score, basis = _discipline_and_industry_scores(demand, card, code_map)
    indicator_score, indicator_detail = _indicator_score(demand, card)
    total = (
        CAPABILITY_MATCH_WEIGHTS["discipline"] * discipline_score
        + CAPABILITY_MATCH_WEIGHTS["industry"] * industry_score
        + CAPABILITY_MATCH_WEIGHTS["indicator"] * indicator_score
    ) / 100
    detail = {
        "discipline": round(discipline_score, 4),
        "industry": round(industry_score, 4),
        "indicator": round(indicator_score, 4),
        "total": round(total, 4),
        "basis": basis,
        "indicator_detail": indicator_detail,
    }
    return round(total, 4), detail


def _scope_codes(demand: Demand) -> list[str]:
    if demand.publish_mode == PublishMode.DISCIPLINE.value and demand.target_discipline_codes:
        return demand.target_discipline_codes
    return demand.discipline_codes


def _eligible_match(
    demand: Demand,
    card: CapabilityCard,
    code_map: dict[str, CodeDict],
    allow_low_score: bool = False,
) -> tuple[float, dict[str, Any]] | None:
    if demand.publish_mode == PublishMode.TEAM.value and demand.target_team_ids:
        if card.team_id not in demand.target_team_ids:
            return None
    if demand.publish_mode == PublishMode.DISCIPLINE.value and demand.target_discipline_codes:
        target = _disciplines(demand.target_discipline_codes, code_map)
        if not target.intersection(_disciplines(card.discipline_codes, code_map)):
            return None

    score, detail = score_capability(demand, card, code_map)
    if not allow_low_score and demand.publish_mode != PublishMode.TEAM.value:
        if score < settings.DISPATCH_MIN_SCORE or (detail["discipline"] <= 0 and detail["industry"] <= 0):
            return None
    return score, detail


def find_candidates(
    db: Session,
    demand: Demand,
    exclude_team_ids: set[int] | None = None,
    limit: int | None = None,
    allow_low_score: bool = False,
) -> list[dict[str, Any]]:
    exclude_team_ids = exclude_team_ids or set()
    code_map = code_service.get_code_map(db)
    query = (
        db.query(CapabilityCard, Team)
        .join(Team, Team.id == CapabilityCard.team_id)
        .join(User, User.id == Team.user_id)
        .filter(
            CapabilityCard.audit_status == "approved",
            CapabilityCard.is_active.is_(True),
            Team.status == "active",
            User.is_active.is_(True),
        )
    )
    if demand.publish_mode == PublishMode.TEAM.value and demand.target_team_ids:
        query = query.filter(Team.id.in_(demand.target_team_ids))

    best_by_team: dict[int, dict[str, Any]] = {}
    for card, team in query.all():
        if team.id in exclude_team_ids:
            continue
        match = _eligible_match(demand, card, code_map, allow_low_score)
        if match is None:
            continue
        score, detail = match
        current = best_by_team.get(team.id)
        if current is None or score > current["score"]:
            best_by_team[team.id] = {"team": team, "card": card, "score": score, "detail": detail}

    ranked = sorted(best_by_team.values(), key=lambda row: (-row["score"], row["team"].id))
    if limit:
        ranked = ranked[:limit]
    return ranked


def find_enterprise_matches(db: Session, card: CapabilityCard, user: User) -> list[dict[str, Any]]:
    """按能力卡给企业排序，每家企业保留最匹配的一条开放需求。"""
    code_map = code_service.get_code_map(db)
    demands = (
        db.query(Demand)
        .join(Demand.enterprise)
        .options(contains_eager(Demand.enterprise))
        .join(User, User.id == Enterprise.user_id)
        .filter(
            Demand.audit_status == "approved",
            Demand.status.in_(DISPATCHABLE_DEMAND_STATUSES),
            Enterprise.status == "active",
            User.is_active.is_(True),
        )
        .order_by(Demand.id.desc())
        .yield_per(100)
    )
    best_by_enterprise: dict[int, dict[str, Any]] = {}
    for demand in demands:
        if not can_view_demand(db, demand, user):
            continue
        match = _eligible_match(demand, card, code_map)
        if match is None:
            continue
        score, detail = match
        current = best_by_enterprise.get(demand.enterprise_id)
        if current is None or score > current["score"]:
            best_by_enterprise[demand.enterprise_id] = {"demand": demand, "score": score, "detail": detail}
    return sorted(best_by_enterprise.values(), key=lambda row: (-row["score"], row["demand"].enterprise_id))


def _create_dispatches(
    db: Session,
    demand: Demand,
    candidates: list[dict[str, Any]],
    round_no: int,
    channel: str = DispatchChannel.RULE.value,
) -> list[Dispatch]:
    now = utcnow()
    expires_at = now + timedelta(hours=settings.DISPATCH_EXPIRE_HOURS)
    created: list[Dispatch] = []
    pending_team_ids = {
        row[0]
        for row in db.query(Dispatch.team_id)
        .filter(Dispatch.demand_id == demand.id, Dispatch.status == DispatchStatus.PENDING.value)
        .all()
    }
    for candidate in candidates:
        team: Team = candidate["team"]
        if team.id in pending_team_ids:
            continue
        dispatch = Dispatch(
            demand_id=demand.id,
            team_id=team.id,
            capability_card_id=candidate["card"].id,
            round=round_no,
            channel=channel,
            score=candidate["score"],
            score_detail=candidate["detail"],
            status=DispatchStatus.PENDING.value,
            sent_at=now,
            expires_at=expires_at,
        )
        db.add(dispatch)
        db.flush()
        created.append(dispatch)
        notify(
            db,
            team.user_id,
            "收到一条新需求派送",
            f"「{demand.title}」与你团队的能力匹配，{settings.DISPATCH_EXPIRE_HOURS} 小时内可认领。",
            "dispatch",
            f"/projects/demands/{demand.id}",
        )
    return created


def publish_demand(db: Session, demand: Demand) -> dict[str, Any]:
    """审核通过后自动派生：第一轮按三维规则派送给最匹配的团队。"""
    candidates = find_candidates(db, demand, limit=settings.DISPATCH_BATCH_SIZE)
    if not candidates:
        demand.status = DemandStatus.PENDING_DISPATCH.value
        demand.in_ai_pool = True
        demand.dispatch_round = 0
        notify_admins(
            db,
            "需求暂无匹配团队，已转入 AI 池",
            f"「{demand.title}」首轮未找到匹配团队，AI 池将持续按贴合度推送。",
            "dispatch",
            f"/admin/demands/{demand.id}",
        )
        db.flush()
        return {
            "demand_id": demand.id,
            "status": demand.status,
            "status_label": "待派送",
            "round": 0,
            "in_ai_pool": True,
            "dispatched": 0,
            "items": [],
            "message": "暂无满足阈值的团队，已转入 AI 池持续匹配",
        }

    created = _create_dispatches(db, demand, candidates, 1)
    demand.status = DemandStatus.DISPATCHED.value
    demand.dispatch_round = 1
    demand.last_dispatched_at = utcnow()
    demand.in_ai_pool = False
    db.flush()
    return {
        "demand_id": demand.id,
        "status": demand.status,
        "status_label": "已派送",
        "round": 1,
        "in_ai_pool": False,
        "dispatched": len(created),
        "items": created,
        "message": f"已按学科、产业、指标三维规则派送至 {len(created)} 支团队",
    }


def _mark_ai_pool(db: Session, demand: Demand, reason: str) -> None:
    demand.in_ai_pool = True
    if demand.status not in DISPATCHABLE_DEMAND_STATUSES:
        demand.status = DemandStatus.DISPATCHED.value
    notify_admins(
        db,
        "需求三轮无人认领，转入 AI 池",
        f"「{demand.title}」{reason}",
        "dispatch",
        f"/admin/demands/{demand.id}",
    )


def advance_round(db: Session, demand: Demand) -> list[Dispatch]:
    """当前轮次无人认领时进入下一轮；超过三轮转入 AI 池。"""
    if demand.status not in DISPATCHABLE_DEMAND_STATUSES:
        return []
    current_round = demand.dispatch_round or 0
    if current_round >= settings.DISPATCH_MAX_ROUNDS:
        _mark_ai_pool(db, demand, f"已完成 {current_round} 轮派送")
        return []

    dispatched_team_ids = {
        row[0] for row in db.query(Dispatch.team_id).filter(Dispatch.demand_id == demand.id).all()
    }
    candidates = find_candidates(
        db, demand, exclude_team_ids=dispatched_team_ids, limit=settings.DISPATCH_BATCH_SIZE
    )
    if not candidates:
        _mark_ai_pool(db, demand, "后续轮次已无新的匹配团队")
        return []

    next_round = current_round + 1
    created = _create_dispatches(db, demand, candidates, next_round)
    demand.dispatch_round = next_round
    demand.last_dispatched_at = utcnow()
    demand.status = DemandStatus.DISPATCHED.value
    return created


def accept_dispatch(db: Session, dispatch: Dispatch, user: User, note: str = "") -> Docking:
    if dispatch.status != DispatchStatus.PENDING.value:
        raise BusinessError(ErrorCode.DISPATCH_STATE_INVALID, "该派送已响应或已过期", 409)
    team = db.get(Team, dispatch.team_id)
    if not team or team.user_id != user.id:
        raise BusinessError(ErrorCode.DISPATCH_NOT_YOURS, "只能认领派送给本团队的需求", 403)
    if dispatch.expires_at < utcnow():
        dispatch.status = DispatchStatus.EXPIRED.value
        raise BusinessError(ErrorCode.DISPATCH_STATE_INVALID, "该派送已过期", 409)

    demand = db.get(Demand, dispatch.demand_id)
    if not demand or demand.status not in DISPATCHABLE_DEMAND_STATUSES:
        raise BusinessError(ErrorCode.DEMAND_STATE_INVALID, "该需求已被认领或已关闭", 409)

    now = utcnow()
    dispatch.status = DispatchStatus.ACCEPTED.value
    dispatch.responded_at = now

    # 同一需求其他待响应派送关闭
    others = (
        db.query(Dispatch)
        .filter(
            Dispatch.demand_id == demand.id,
            Dispatch.id != dispatch.id,
            Dispatch.status == DispatchStatus.PENDING.value,
        )
        .all()
    )
    for item in others:
        item.status = DispatchStatus.CLOSED.value
        item.reason = "需求已被其他团队认领"
        item.responded_at = now

    demand.status = DemandStatus.CLAIMED.value
    demand.in_ai_pool = False

    docking = (
        db.query(Docking)
        .filter(Docking.demand_id == demand.id, Docking.team_id == team.id)
        .first()
    )
    if not docking:
        docking = Docking(
            demand_id=demand.id,
            team_id=team.id,
            enterprise_id=demand.enterprise_id,
            dispatch_id=dispatch.id,
            status=DockingStatus.CLAIMED.value,
            contact_exchanged=True,
            last_action="团队已认领需求",
        )
        db.add(docking)
        db.flush()
    else:
        docking.dispatch_id = dispatch.id
        docking.status = DockingStatus.CLAIMED.value
        docking.contact_exchanged = True
        docking.last_action = "团队再次认领需求"

    db.add(
        DockingLog(
            docking_id=docking.id,
            from_status="",
            to_status=DockingStatus.CLAIMED.value,
            action="认领",
            note=note,
            operator_id=user.id,
            created_at=now,
        )
    )
    notify(
        db,
        demand.user_id,
        "你的需求已被团队认领",
        f"「{demand.title}」已被 {team.name} 认领，可进入对接工作区查看联系方式并安排洽谈。",
        "dispatch",
        f"/dockings/{docking.id}",
    )
    db.flush()
    return docking


def decline_dispatch(db: Session, dispatch: Dispatch, user: User, reason: str = "") -> dict[str, Any]:
    if dispatch.status != DispatchStatus.PENDING.value:
        raise BusinessError(ErrorCode.DISPATCH_STATE_INVALID, "该派送已响应或已过期", 409)
    team = db.get(Team, dispatch.team_id)
    if not team or team.user_id != user.id:
        raise BusinessError(ErrorCode.DISPATCH_NOT_YOURS, "只能处理派送给本团队的需求", 403)
    dispatch.status = DispatchStatus.DECLINED.value
    dispatch.responded_at = utcnow()
    dispatch.reason = reason or "团队暂不承接"
    db.flush()

    demand = db.get(Demand, dispatch.demand_id)
    pending_left = (
        db.query(Dispatch)
        .filter(
            Dispatch.demand_id == demand.id,
            Dispatch.status == DispatchStatus.PENDING.value,
        )
        .count()
    )
    accepted = (
        db.query(Dispatch)
        .filter(
            Dispatch.demand_id == demand.id,
            Dispatch.status == DispatchStatus.ACCEPTED.value,
        )
        .count()
    )
    next_round = 0
    if pending_left == 0 and accepted == 0 and demand.status in DISPATCHABLE_DEMAND_STATUSES:
        created = advance_round(db, demand)
        next_round = demand.dispatch_round
        db.flush()
        return {"advanced": bool(created), "next_round": next_round, "created": len(created)}
    return {"advanced": False, "next_round": demand.dispatch_round, "created": 0}


def expire_pending_dispatches(db: Session) -> int:
    now = utcnow()
    expired = (
        db.query(Dispatch)
        .filter(Dispatch.status == DispatchStatus.PENDING.value, Dispatch.expires_at < now)
        .all()
    )
    if not expired:
        return 0
    demand_ids: set[int] = set()
    for item in expired:
        item.status = DispatchStatus.EXPIRED.value
        item.responded_at = now
        item.reason = "超过响应时限自动过期"
        demand_ids.add(item.demand_id)
    db.flush()
    for demand_id in demand_ids:
        demand = db.get(Demand, demand_id)
        if not demand or demand.status not in DISPATCHABLE_DEMAND_STATUSES:
            continue
        pending_left = (
            db.query(Dispatch)
            .filter(
                Dispatch.demand_id == demand.id,
                Dispatch.status == DispatchStatus.PENDING.value,
            )
            .count()
        )
        accepted = (
            db.query(Dispatch)
            .filter(
                Dispatch.demand_id == demand.id,
                Dispatch.status == DispatchStatus.ACCEPTED.value,
            )
            .count()
        )
        if pending_left == 0 and accepted == 0:
            advance_round(db, demand)
    return len(expired)


def _text_similarity(demand: Demand, card: CapabilityCard) -> float:
    demand_text = " ".join(
        [
            demand.title or "",
            demand.summary or "",
            demand.problem_desc or "",
            " ".join(str(goal.get("name", "")) for goal in (demand.expected_goals or [])),
        ]
    )
    card_text = " ".join(
        [
            card.title or "",
            card.capability_desc or "",
            card.keywords or "",
            " ".join(str(metric.get("name", "")) for metric in (card.metrics or [])),
        ]
    )
    a, b = text_bigrams(demand_text), text_bigrams(card_text)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def run_ai_pool(db: Session) -> dict[str, Any]:
    """AI 池：按团队技术贴合度定期、定点推送，不再受三轮限制。"""
    now = utcnow()
    demands = (
        db.query(Demand)
        .filter(
            Demand.in_ai_pool.is_(True),
            Demand.audit_status == "approved",
            Demand.status.in_(list(DISPATCHABLE_DEMAND_STATUSES)),
        )
        .all()
    )
    details: list[dict[str, Any]] = []
    total_dispatched = 0
    for demand in demands:
        if demand.ai_pushed_at and now - demand.ai_pushed_at < timedelta(days=settings.AI_POOL_COOLDOWN_DAYS):
            continue
        pending_team_ids = {
            row[0]
            for row in db.query(Dispatch.team_id)
            .filter(Dispatch.demand_id == demand.id, Dispatch.status == DispatchStatus.PENDING.value)
            .all()
        }
        candidates = find_candidates(db, demand, limit=max(settings.AI_POOL_BATCH_SIZE * 3, 15))
        for candidate in candidates:
            candidate["ai_score"] = round(
                0.75 * candidate["score"] + 0.25 * _text_similarity(demand, candidate["card"]), 4
            )
        candidates.sort(key=lambda row: (-row["ai_score"], row["team"].id))
        selected = [row for row in candidates if row["team"].id not in pending_team_ids][
            : settings.AI_POOL_BATCH_SIZE
        ]
        if not selected:
            continue
        for row in selected:
            row["score"] = row["ai_score"]
            row["detail"]["ai_text_similarity"] = round(_text_similarity(demand, row["card"]), 4)
            row["detail"]["total"] = row["score"]
        created = _create_dispatches(db, demand, selected, max(demand.dispatch_round, 1), DispatchChannel.AI.value)
        if created:
            demand.ai_pushed_at = now
            demand.status = DemandStatus.DISPATCHED.value
            total_dispatched += len(created)
            details.append(
                {
                    "demand_id": demand.id,
                    "status": demand.status,
                    "status_label": "已派送",
                    "round": demand.dispatch_round,
                    "in_ai_pool": True,
                    "dispatched": len(created),
                    "items": created,
                    "message": f"AI 池按贴合度推送 {len(created)} 支团队",
                }
            )
    db.flush()
    return {"demands_processed": len(details), "dispatched": total_dispatched, "details": details}
