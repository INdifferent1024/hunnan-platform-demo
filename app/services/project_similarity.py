from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, islice

from sqlalchemy import case
from sqlalchemy.orm import Query, Session, contains_eager

from app.db.base import utcnow
from app.models import Achievement, AuditStatus, CodeDict, Demand, Enterprise, Team, User
from app.schemas.similarity import MatchEdge, MatchEvidence, MatchNetwork, MatchNode
from app.services.access import PUBLISHED_DEMAND_STATUSES, can_view_demand, code_discipline
from app.services.code_service import get_code_map
from app.services.matching_features import INDUSTRY_RELATIONS, text_bigrams


WEIGHTS = {"discipline": 40, "industry": 25, "text": 35}
MINIMUM_SCORE = 24
MATCHES_PER_NODE = 5


@dataclass(frozen=True)
class Profile:
    node: MatchNode
    codes: frozenset[str]
    discipline_codes: frozenset[str]
    industry_code: str
    text: set[str]
    enterprise_id: int | None


def _ranked_query(query: Query, id_column, focus_id: int | None):
    if focus_id is not None:
        query = query.order_by(case((id_column == focus_id, 0), else_=1))
    return query.order_by(id_column.desc())


def _name(code: str, codes: dict[str, CodeDict]) -> str:
    return codes[code].name if code in codes else code


def _profile(row: Enterprise | Demand | Achievement, codes: dict[str, CodeDict]) -> Profile:
    industry = row.industry_code
    tags = [tag for tag in (row.discipline_codes or []) if isinstance(tag, str) and tag]
    disciplines = frozenset(code_discipline(tag, codes) for tag in tags)
    cross = frozenset(tag for tag in tags if tag in codes and codes[tag].dimension == "cross")
    if not industry:
        industry = next((codes[tag].industry_code for tag in tags if tag in codes and codes[tag].industry_code), "")
    if isinstance(row, Enterprise):
        kind = "enterprise"
        title = row.name
        summary = row.tech_directions or row.main_products or row.description
        organization = row.district
        text = [row.tech_directions, row.main_products, row.description]
        owner = row.id
    elif isinstance(row, Demand):
        kind = "demand"
        title = row.title
        summary = row.summary or row.problem_desc
        organization = row.enterprise.name
        goals = [
            str(goal.get("name", "")) for goal in (row.expected_goals or []) if isinstance(goal, dict)
        ]
        text = [title, row.summary, row.problem_desc, *goals]
        owner = row.enterprise_id
    else:
        kind = "achievement"
        title = row.title
        summary = row.summary
        organization = row.team.name
        text = [title, row.summary, row.keywords]
        owner = None

    return Profile(
        node=MatchNode(
            id=f"{kind}:{row.id}", entity_id=row.id, kind=kind, title=title,
            summary=summary[:300], organization=organization, industry=_name(industry, codes),
            disciplines=sorted({_name(tag, codes) for tag in disciplines}),
        ),
        codes=cross,
        discipline_codes=disciplines,
        industry_code=industry,
        text=text_bigrams(" ".join(part for part in text if part)[:2500]),
        enterprise_id=owner,
    )


def _compare(a: Profile, b: Profile, codes: dict[str, CodeDict], demand_id: str | None = None):
    shared_code = a.codes & b.codes
    shared_discipline = a.discipline_codes & b.discipline_codes
    discipline_factor = 1 if shared_code else 0.65 if shared_discipline else 0
    same_industry = bool(a.industry_code and a.industry_code == b.industry_code)
    industry_factor = 1 if same_industry else INDUSTRY_RELATIONS.get((a.industry_code, b.industry_code), 0.0)
    shared_bigrams = len(a.text & b.text)
    terms = len(a.text) + len(b.text)
    text_factor = 2 * shared_bigrams / terms if terms else 0
    evidence = MatchEvidence(
        discipline=round(WEIGHTS["discipline"] * discipline_factor),
        industry=round(WEIGHTS["industry"] * industry_factor),
        text=round(WEIGHTS["text"] * text_factor),
        shared_discipline=sorted(_name(tag, codes) for tag in shared_discipline),
        shared_code=sorted(_name(tag, codes) for tag in shared_code),
        industry_relation="same" if same_industry else "related" if industry_factor else "none",
        shared_bigrams=shared_bigrams,
        demand_id=demand_id,
    )
    return evidence.discipline + evidence.industry + evidence.text, evidence


def _rank(edge: MatchEdge):
    return (-(edge.score or 0), edge.source, edge.target)


def _project_edges(projects: list[Profile], codes: dict[str, CodeDict]) -> list[MatchEdge]:
    by_project: dict[str, list[MatchEdge]] = defaultdict(list)
    for a, b in combinations(projects, 2):
        score, evidence = _compare(a, b, codes)
        if score < MINIMUM_SCORE:
            continue
        source, target = sorted((a.node.id, b.node.id))
        edge = MatchEdge(
            id=f"similar/{source}/{target}", source=source, target=target,
            kind="project_similarity", score=score, evidence=evidence,
        )
        by_project[source].append(edge)
        by_project[target].append(edge)
    kept = {
        edge.id: edge for matches in by_project.values() for edge in sorted(matches, key=_rank)[:MATCHES_PER_NODE]
    }
    return sorted(kept.values(), key=_rank)


def _enterprise_edges(
    companies: list[Profile], projects: list[Profile], codes: dict[str, CodeDict]
) -> list[MatchEdge]:
    by_owner: dict[int | None, list[Profile]] = defaultdict(list)
    for project in projects:
        if project.node.kind == "demand":
            by_owner[project.enterprise_id].append(project)
    result = []
    for company in companies:
        owned = by_owner[company.enterprise_id]
        current = []
        for project in projects:
            if project.enterprise_id == company.enterprise_id:
                continue
            score, evidence = max(
                (
                    _compare(demand, project, codes, demand.node.id)
                    for demand in owned
                ),
                key=lambda item: item[0],
                default=(0, None),
            )
            profile_score, profile_evidence = _compare(company, project, codes)
            if profile_score > score or evidence is None:
                score, evidence = profile_score, profile_evidence
            if score >= MINIMUM_SCORE:
                current.append(MatchEdge(
                    id=f"match/{company.node.id}/{project.node.id}",
                    source=company.node.id, target=project.node.id, kind="enterprise_match",
                    score=score, evidence=evidence,
                ))
        result.extend(sorted(current, key=_rank)[:MATCHES_PER_NODE])
    return sorted(result, key=_rank)


def build_match_network(db: Session, user: User | None, limit: int, focus: str | None) -> MatchNetwork:
    kind, _, raw_id = (focus or "").partition(":")
    focus_id = int(raw_id) if raw_id else None
    demand_query = (
        db.query(Demand).join(Demand.enterprise).options(contains_eager(Demand.enterprise))
        .filter(
            Enterprise.status == "active",
            Demand.audit_status == AuditStatus.APPROVED.value,
            Demand.status.in_(PUBLISHED_DEMAND_STATUSES),
        )
    )
    if user is None:
        demand_query = demand_query.filter(Demand.publish_mode == "public")
    demand_query = _ranked_query(demand_query, Demand.id, focus_id if kind == "demand" else None)
    demands = list(islice(
        (row for row in demand_query.yield_per(limit + 1) if can_view_demand(db, row, user)), limit + 1
    ))
    achievement_query = (
        db.query(Achievement).join(Achievement.team).options(contains_eager(Achievement.team))
        .filter(Team.status == "active", Achievement.audit_status == AuditStatus.APPROVED.value)
    )
    achievements = _ranked_query(
        achievement_query, Achievement.id, focus_id if kind == "achievement" else None
    ).limit(limit + 1).all()
    owner_ids = {row.enterprise_id for row in demands[:limit]}
    company_query = db.query(Enterprise).filter(Enterprise.status == "active")
    if kind == "enterprise":
        company_query = company_query.order_by(case((Enterprise.id == focus_id, 0), else_=1))
    if owner_ids:
        company_query = company_query.order_by(case((Enterprise.id.in_(owner_ids), 0), else_=1))
    company_limit = max(limit, len(owner_ids) + (1 if kind == "enterprise" and focus_id not in owner_ids else 0))
    companies = company_query.order_by(Enterprise.id.desc()).limit(company_limit + 1).all()

    codes = get_code_map(db)
    company_profiles = [_profile(row, codes) for row in companies[:company_limit]]
    projects = [_profile(row, codes) for row in [*demands[:limit], *achievements[:limit]]]
    graph_nodes = [profile.node for profile in [*company_profiles, *projects]]
    ownership = [
        MatchEdge(
            id=f"ownership/enterprise:{project.enterprise_id}/{project.node.id}",
            source=f"enterprise:{project.enterprise_id}", target=project.node.id, kind="ownership",
        )
        for project in projects if project.node.kind == "demand"
    ]
    return MatchNetwork(
        nodes=graph_nodes,
        edges=[
            *ownership, *_enterprise_edges(company_profiles, projects, codes), *_project_edges(projects, codes),
        ],
        weights=WEIGHTS,
        minimum_score=MINIMUM_SCORE,
        computed_at=utcnow(),
        sample_limited=len(demands) > limit or len(achievements) > limit or len(companies) > company_limit,
    )
