from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import (
    Achievement,
    CodeDict,
    Demand,
    DemandStatus,
    Dispatch,
    Docking,
    Enterprise,
    Favorite,
    Like,
    TargetType,
    Team,
    User,
)
from app.services.access import can_view_capability_contact, can_view_demand_contact
from app.services.code_service import code_names, industry_name


def _format_budget(constraints: dict) -> str:
    if not constraints:
        return ""
    if constraints.get("budget_text"):
        return str(constraints["budget_text"])
    low, high = constraints.get("budget_min"), constraints.get("budget_max")
    if low is None and high is None:
        return ""
    if low is not None and high is not None:
        return f"{low:g}–{high:g} 万"
    return f"{low or high:g} 万"


def _cover_of(content: dict | None) -> str:
    cover = str((content or {}).get("cover") or "")
    if cover.startswith(("http://", "https://", "/uploads/")):
        return cover
    return ""


def _is_favorited(db: Session, user: User | None, target_type: str, target_id: int) -> bool:
    if not user:
        return False
    return (
        db.query(Favorite.id)
        .filter(
            Favorite.user_id == user.id,
            Favorite.target_type == target_type,
            Favorite.target_id == target_id,
        )
        .first()
        is not None
    )


def _is_liked(db: Session, user: User | None, target_type: str, target_id: int) -> bool:
    if not user:
        return False
    return (
        db.query(Like.id)
        .filter(
            Like.user_id == user.id,
            Like.target_type == target_type,
            Like.target_id == target_id,
        )
        .first()
        is not None
    )


def serialize_demand(db: Session, demand: Demand, user: User | None = None) -> dict:
    enterprise = demand.enterprise or db.get(Enterprise, demand.enterprise_id)
    codes = code_names(db, demand.discipline_codes or [])
    contact_visible = can_view_demand_contact(db, demand, user)
    contact = demand.contact or []
    content = dict(demand.content_json or {})
    if not contact_visible:
        # 详情文档里的 contacts 属于联系方式，未认领时一并隐藏
        content["contacts"] = []
    return {
        "id": demand.id,
        "title": demand.title,
        "summary": demand.summary,
        "content_json": content,
        "enterprise_id": demand.enterprise_id,
        "enterprise_name": enterprise.name if enterprise else "",
        "enterprise_verified": bool(enterprise and enterprise.verified_at),
        "industry_code": demand.industry_code,
        "industry_name": industry_name(db, demand.industry_code),
        "discipline_codes": demand.discipline_codes or [],
        "discipline_names": codes,
        "problem_desc": demand.problem_desc,
        "current_loss": demand.current_loss,
        "loss_amount": demand.loss_amount,
        "loss_hours": demand.loss_hours,
        "expected_goals": demand.expected_goals or [],
        "constraints": demand.constraints or {},
        "cooperation": demand.cooperation or [],
        "publish_mode": demand.publish_mode,
        "target_discipline_codes": demand.target_discipline_codes or [],
        "target_team_ids": demand.target_team_ids or [],
        "contact": contact if contact_visible else [],
        "contact_visible": contact_visible,
        "status": demand.status,
        "audit_status": demand.audit_status,
        "audit_reason": demand.audit_reason,
        "dispatch_round": demand.dispatch_round,
        "in_ai_pool": demand.in_ai_pool,
        "published_at": demand.published_at,
        "view_count": demand.view_count,
        "favorite_count": demand.favorite_count,
        "like_count": demand.like_count,
        "is_favorited": _is_favorited(db, user, TargetType.DEMAND.value, demand.id),
        "is_liked": _is_liked(db, user, TargetType.DEMAND.value, demand.id),
        "created_at": demand.created_at,
        "updated_at": demand.updated_at,
    }


def serialize_demand_card(db: Session, demand: Demand) -> dict:
    enterprise = demand.enterprise or db.get(Enterprise, demand.enterprise_id)
    codes = code_names(db, demand.discipline_codes or [])
    category = industry_name(db, demand.industry_code) or (codes[0] if codes else "")
    status_label = {
        DemandStatus.PENDING_DISPATCH.value: "待派送",
        DemandStatus.DISPATCHED.value: "已派送",
        DemandStatus.CLAIMED.value: "已认领",
        DemandStatus.NEGOTIATING.value: "洽谈中",
        DemandStatus.SIGNED.value: "已签约",
        DemandStatus.COMPLETED.value: "已结题",
    }.get(demand.status, demand.status)
    return {
        "id": demand.id,
        "type": "demand",
        "title": demand.title,
        "summary": demand.summary,
        "cover_url": _cover_of(demand.content_json),
        "category": category,
        "org_name": enterprise.name if enterprise else "",
        "org_type": "企业",
        "budget_text": _format_budget(demand.constraints or {}),
        "tags": codes,
        "favorite_count": demand.favorite_count,
        "like_count": demand.like_count,
        "view_count": demand.view_count,
        "status": demand.status,
        "status_label": status_label,
        "in_ai_pool": demand.in_ai_pool,
        "published_at": demand.published_at or demand.created_at,
    }


def serialize_capability(db: Session, card, user: User | None = None) -> dict:
    team = card.team or db.get(Team, card.team_id)
    visible = can_view_capability_contact(db, card, user)
    return {
        "id": card.id,
        "team_id": card.team_id,
        "team_name": team.name if team else "",
        "school": team.school if team else "",
        "college": team.college if team else "",
        "leader": team.leader if team else "",
        "title": card.title,
        "discipline_codes": card.discipline_codes or [],
        "industry_codes": card.industry_codes or [],
        "capability_desc": card.capability_desc,
        "metrics": card.metrics or [],
        "existing_results": card.existing_results or [],
        "undertaking": card.undertaking or {},
        "equipment": card.equipment,
        "contact": (card.contact or []) if visible else [],
        "contact_visible": visible,
        "keywords": card.keywords,
        "audit_status": card.audit_status,
        "audit_reason": card.audit_reason,
        "is_active": card.is_active,
        "created_at": card.created_at,
        "updated_at": card.updated_at,
    }


def serialize_achievement(db: Session, achievement: Achievement, user: User | None = None) -> dict:
    team = achievement.team or db.get(Team, achievement.team_id)
    codes = code_names(db, achievement.discipline_codes or [])
    return {
        "id": achievement.id,
        "team_id": achievement.team_id,
        "team_name": team.name if team else "",
        "school": team.school if team else "",
        "college": team.college if team else "",
        "title": achievement.title,
        "summary": achievement.summary,
        "content_json": achievement.content_json or {},
        "type": achievement.type,
        "discipline_codes": achievement.discipline_codes or [],
        "discipline_names": codes,
        "industry_code": achievement.industry_code,
        "industry_name": industry_name(db, achievement.industry_code),
        "tech_status": achievement.tech_status,
        "ip_owner": achievement.ip_owner,
        "cover_url": achievement.cover_url,
        "keywords": achievement.keywords,
        "audit_status": achievement.audit_status,
        "audit_reason": achievement.audit_reason,
        "view_count": achievement.view_count,
        "favorite_count": achievement.favorite_count,
        "like_count": achievement.like_count,
        "is_favorited": _is_favorited(db, user, TargetType.ACHIEVEMENT.value, achievement.id),
        "is_liked": _is_liked(db, user, TargetType.ACHIEVEMENT.value, achievement.id),
        "created_at": achievement.created_at,
        "updated_at": achievement.updated_at,
    }


def serialize_achievement_card(db: Session, achievement: Achievement) -> dict:
    team = achievement.team or db.get(Team, achievement.team_id)
    codes = code_names(db, achievement.discipline_codes or [])
    category = industry_name(db, achievement.industry_code) or (codes[0] if codes else "")
    return {
        "id": achievement.id,
        "type": "achievement",
        "title": achievement.title,
        "summary": achievement.summary,
        "cover_url": achievement.cover_url or _cover_of(achievement.content_json),
        "category": category,
        "org_name": f"{team.college} · {team.name}" if team and team.college else (team.name if team else ""),
        "org_type": "校",
        "budget_text": achievement.tech_status,
        "tags": codes,
        "favorite_count": achievement.favorite_count,
        "like_count": achievement.like_count,
        "view_count": achievement.view_count,
        "status": achievement.audit_status,
        "status_label": "已上架" if achievement.audit_status == "approved" else "待审核",
        "published_at": achievement.created_at,
    }


def serialize_dispatch(db: Session, dispatch: Dispatch) -> dict:
    demand = dispatch.demand or db.get(Demand, dispatch.demand_id)
    team = dispatch.team or db.get(Team, dispatch.team_id)
    return {
        "id": dispatch.id,
        "demand_id": dispatch.demand_id,
        "demand_title": demand.title if demand else "",
        "team_id": dispatch.team_id,
        "team_name": team.name if team else "",
        "school": team.school if team else "",
        "capability_card_id": dispatch.capability_card_id,
        "round": dispatch.round,
        "channel": dispatch.channel,
        "score": dispatch.score,
        "score_detail": dispatch.score_detail or {},
        "status": dispatch.status,
        "reason": dispatch.reason,
        "sent_at": dispatch.sent_at,
        "expires_at": dispatch.expires_at,
        "responded_at": dispatch.responded_at,
    }


def serialize_docking(db: Session, docking: Docking) -> dict:
    demand = docking.demand or db.get(Demand, docking.demand_id)
    team = docking.team or db.get(Team, docking.team_id)
    enterprise = docking.enterprise or db.get(Enterprise, docking.enterprise_id)
    return {
        "id": docking.id,
        "demand_id": docking.demand_id,
        "demand_title": demand.title if demand else "",
        "demand_status": demand.status if demand else "",
        "team_id": docking.team_id,
        "team_name": team.name if team else "",
        "school": team.school if team else "",
        "enterprise_id": docking.enterprise_id,
        "enterprise_name": enterprise.name if enterprise else "",
        "dispatch_id": docking.dispatch_id,
        "status": docking.status,
        "contact_exchanged": docking.contact_exchanged,
        "last_action": docking.last_action,
        "created_at": docking.created_at,
        "updated_at": docking.updated_at,
    }


def code_options(db: Session) -> list[CodeDict]:
    return db.query(CodeDict).filter(CodeDict.is_active.is_(True)).all()
