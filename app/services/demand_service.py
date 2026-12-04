from __future__ import annotations

from typing import Any

from app.models import Demand


def build_default_content(
    title: str,
    summary: str,
    enterprise_name: str,
    industry_name: str,
    budget_text: str,
    cycle_text: str,
    contacts: list[dict[str, Any]],
) -> dict:
    """没有使用编辑器时，生成一份最小可渲染文档，保证详情页有封面区与联系方式。"""
    return {
        "cover": "",
        "hero": {
            "title": title,
            "keys": summary,
            "org": enterprise_name,
            "field": industry_name,
            "budget": budget_text,
            "cycle": cycle_text,
        },
        "contacts": contacts,
        "els": [],
        "pageH": 820,
    }


ALLOWED_UPDATE_FIELDS = {
    "title",
    "summary",
    "content_json",
    "discipline_codes",
    "industry_code",
    "problem_desc",
    "current_loss",
    "expected_goals",
    "constraints",
    "cooperation",
    "publish_mode",
    "target_discipline_codes",
    "target_team_ids",
    "contact",
}


def apply_demand_payload(demand: Demand, changes: dict[str, Any]) -> None:
    for key, value in changes.items():
        if key not in ALLOWED_UPDATE_FIELDS:
            continue
        if key == "content_json" and not value:
            continue
        setattr(demand, key, value)

    # 同步最小文档的头部字段，避免详情页与列表不一致
    content = dict(demand.content_json or {})
    hero = dict(content.get("hero") or {})
    hero["title"] = demand.title
    hero["keys"] = demand.summary
    if demand.constraints:
        hero["budget"] = demand.constraints.get("budget_text", hero.get("budget", ""))
        hero["cycle"] = demand.constraints.get("cycle_text", hero.get("cycle", ""))
    content["hero"] = hero
    content["contacts"] = demand.contact or []
    demand.content_json = content
