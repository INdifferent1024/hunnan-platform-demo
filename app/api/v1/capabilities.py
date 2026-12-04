from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_user_optional, require_verified_team
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import (
    AuditStatus,
    CapabilityCard,
    Team,
    User,
)
from app.schemas.capability import CapabilityCreateIn, CapabilityOut, CapabilityUpdateIn
from app.schemas.common import Page
from app.schemas.dispatch import EnterpriseMatchCandidate, EnterpriseMatchPreview
from app.services import code_service, dispatch_engine
from app.services.access import codes_match_discipline, is_admin
from app.services.audit_rules import validate_capability_payload
from app.services.notification_service import notify_admins
from app.services.presenters import serialize_capability

router = APIRouter(prefix="/capabilities", tags=["团队能力卡"])


def _industry_codes(db: Session, codes: list[str]) -> list[str]:
    return code_service.industry_codes_of(db, codes)


def _build_keywords(payload: dict) -> str:
    parts: list[str] = [payload.get("title", ""), payload.get("capability_desc", "")]
    for metric in payload.get("metrics") or []:
        parts.append(str(metric.get("name", "")))
    for result in payload.get("existing_results") or []:
        parts.append(str(result.get("name", "")))
    return " ".join(part for part in parts if part)[:480]


@router.post("", response_model=CapabilityOut, status_code=201, summary="新建团队能力卡")
def create_capability(
    payload: CapabilityCreateIn,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    code_service.validate_codes(db, payload.discipline_codes, dimension="cross", max_items=3)
    data = payload.model_dump()
    if payload.submit:
        validate_capability_payload(data)

    card = CapabilityCard(
        team_id=team.id,
        title=payload.title,
        discipline_codes=payload.discipline_codes,
        industry_codes=_industry_codes(db, payload.discipline_codes),
        capability_desc=payload.capability_desc,
        metrics=[item.model_dump() for item in payload.metrics],
        existing_results=[item.model_dump() for item in payload.existing_results],
        undertaking=payload.undertaking.model_dump(),
        equipment=payload.equipment,
        contact=[item.model_dump() for item in payload.contact],
        keywords=payload.keywords or _build_keywords(data),
        audit_status=AuditStatus.PENDING.value if payload.submit else AuditStatus.DRAFT.value,
    )
    db.add(card)
    db.flush()
    if payload.submit:
        notify_admins(
            db,
            "新的团队能力卡待审核",
            f"{team.school} · {team.name} 提交了「{card.title}」。",
            "audit",
            f"/admin/capabilities/{card.id}",
        )
    db.commit()
    db.refresh(card)
    return CapabilityOut.model_validate(serialize_capability(db, card, team.user))


@router.get("", response_model=Page[CapabilityOut], summary="团队能力总目录")
def list_capabilities(
    keyword: str | None = None,
    discipline: str | None = None,
    industry: str | None = None,
    school: str | None = None,
    metric: str | None = Query(default=None, max_length=60, description="按能力指标名称筛选"),
    pagination: Pagination = Depends(),
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> Page[CapabilityOut]:
    query = (
        db.query(CapabilityCard, Team)
        .join(Team, Team.id == CapabilityCard.team_id)
        .filter(
            CapabilityCard.audit_status == AuditStatus.APPROVED.value,
            CapabilityCard.is_active.is_(True),
            Team.status == "active",
        )
    )
    if school:
        query = query.filter(Team.school == school)
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            CapabilityCard.title.like(like)
            | CapabilityCard.capability_desc.like(like)
            | CapabilityCard.keywords.like(like)
        )
    rows = query.order_by(CapabilityCard.created_at.desc()).all()
    code_map = code_service.get_code_map(db) if discipline else {}
    filtered: list[tuple[CapabilityCard, Team]] = []
    for card, team in rows:
        if discipline and not codes_match_discipline(card.discipline_codes or [], discipline, code_map):
            continue
        if industry and industry not in (card.industry_codes or []):
            continue
        if metric and not any(metric in str(row.get("name", "")) for row in (card.metrics or [])):
            continue
        filtered.append((card, team))

    total = len(filtered)
    page_rows = filtered[pagination.offset : pagination.offset + pagination.page_size]
    return Page[CapabilityOut](
        items=[
            CapabilityOut.model_validate(serialize_capability(db, card, user)) for card, _ in page_rows
        ],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/mine", response_model=Page[CapabilityOut], summary="我团队的能力卡")
def my_capabilities(
    pagination: Pagination = Depends(),
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> Page[CapabilityOut]:
    query = db.query(CapabilityCard).filter(CapabilityCard.team_id == team.id)
    total = query.count()
    rows = (
        query.order_by(CapabilityCard.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.page_size)
        .all()
    )
    return Page[CapabilityOut](
        items=[CapabilityOut.model_validate(serialize_capability(db, card, team.user)) for card in rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{card_id}", response_model=CapabilityOut, summary="能力卡详情")
def get_capability(
    card_id: int,
    user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    card = db.get(CapabilityCard, card_id)
    if not card:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    team = db.get(Team, card.team_id)
    owner = bool(user and team and team.user_id == user.id)
    admin = is_admin(user)
    if not card.is_active and not owner and not admin:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    if card.audit_status != AuditStatus.APPROVED.value and not owner and not admin:
        raise BusinessError(ErrorCode.FORBIDDEN, "该能力卡尚未通过审核", 403)
    return CapabilityOut.model_validate(serialize_capability(db, card, user))


@router.get("/{card_id}/enterprise-matches", response_model=EnterpriseMatchPreview, summary="为本团队能力卡匹配企业")
def preview_enterprise_matches(
    card_id: int,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> EnterpriseMatchPreview:
    card = db.get(CapabilityCard, card_id)
    if not card or card.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "未找到本团队的能力卡", 404)
    if card.audit_status != AuditStatus.APPROVED.value or not card.is_active or team.status != "active":
        raise BusinessError(ErrorCode.FORBIDDEN, "请选择已通过审核并启用的能力卡", 403)

    candidates = []
    for match in dispatch_engine.find_enterprise_matches(db, card, team.user):
        demand = match["demand"]
        candidates.append(EnterpriseMatchCandidate(
            enterprise_id=demand.enterprise_id,
            enterprise_name=demand.enterprise.name,
            district=demand.enterprise.district,
            demand_id=demand.id,
            demand_title=demand.title,
            goal_count=len(demand.expected_goals or []),
            score=match["score"],
            score_detail=match["detail"],
        ))
    return EnterpriseMatchPreview(
        capability_card_id=card.id,
        capability_title=card.title,
        weights=dispatch_engine.CAPABILITY_MATCH_WEIGHTS,
        candidates=candidates,
    )


@router.put("/{card_id}", response_model=CapabilityOut, summary="编辑能力卡")
def update_capability(
    card_id: int,
    payload: CapabilityUpdateIn,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    card = db.get(CapabilityCard, card_id)
    if not card or card.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    changes = payload.model_dump(exclude_unset=True)
    submit = changes.pop("submit", None)
    if "metrics" in changes and changes["metrics"] is not None:
        changes["metrics"] = [dict(item) if isinstance(item, dict) else item.model_dump() for item in changes["metrics"]]
    if "existing_results" in changes and changes["existing_results"] is not None:
        changes["existing_results"] = [
            dict(item) if isinstance(item, dict) else item.model_dump() for item in changes["existing_results"]
        ]
    if "contact" in changes and changes["contact"] is not None:
        changes["contact"] = [dict(item) if isinstance(item, dict) else item.model_dump() for item in changes["contact"]]
    for key, value in changes.items():
        if key == "discipline_codes":
            code_service.validate_codes(db, value, dimension="cross", max_items=3)
            card.industry_codes = _industry_codes(db, value)
        setattr(card, key, value)

    should_validate = submit is True or (submit is None and card.audit_status != AuditStatus.DRAFT.value)
    if should_validate:
        validate_capability_payload(
            {
                "metrics": card.metrics or [],
                "existing_results": card.existing_results or [],
                "contact": card.contact or [],
            }
        )
    card.keywords = card.keywords or _build_keywords({"title": card.title, "capability_desc": card.capability_desc})
    if submit is False:
        card.audit_status = AuditStatus.DRAFT.value
    elif submit is True or card.audit_status != AuditStatus.DRAFT.value:
        card.audit_status = AuditStatus.PENDING.value
    card.audit_reason = ""
    db.commit()
    db.refresh(card)
    return CapabilityOut.model_validate(serialize_capability(db, card, team.user))


@router.post("/{card_id}/submit", response_model=CapabilityOut, summary="提交能力卡审核")
def submit_capability(
    card_id: int,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    card = db.get(CapabilityCard, card_id)
    if not card or card.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    validate_capability_payload(
        {
            "metrics": card.metrics or [],
            "existing_results": card.existing_results or [],
            "contact": card.contact or [],
        }
    )
    card.audit_status = AuditStatus.PENDING.value
    card.audit_reason = ""
    notify_admins(
        db,
        "能力卡待审核",
        f"{team.name} 提交了「{card.title}」。",
        "audit",
        f"/admin/capabilities/{card.id}",
    )
    db.commit()
    db.refresh(card)
    return CapabilityOut.model_validate(serialize_capability(db, card, team.user))


@router.delete("/{card_id}", response_model=CapabilityOut, summary="下架能力卡")
def disable_capability(
    card_id: int,
    team: Team = Depends(require_verified_team),
    db: Session = Depends(get_db),
) -> CapabilityOut:
    card = db.get(CapabilityCard, card_id)
    if not card or card.team_id != team.id:
        raise BusinessError(ErrorCode.NOT_FOUND, "能力卡不存在", 404)
    card.is_active = False
    card.audit_status = AuditStatus.REJECTED.value
    card.audit_reason = "团队主动下架"
    db.commit()
    db.refresh(card)
    return CapabilityOut.model_validate(serialize_capability(db, card, team.user))
