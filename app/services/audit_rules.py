from __future__ import annotations

import re
from typing import Any

from app.core.errors import BusinessError, ErrorCode

MONEY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(万元|万|元|块)")
HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(人月|人天|工时|小时|天|日|分钟|h|H|min)")

VAGUE_WORDS = (
    "水平较高",
    "较高",
    "国内领先",
    "国际领先",
    "行业领先",
    "领先",
    "一流",
    "先进水平",
    "优秀",
    "很强",
    "较强",
)

CYCLE_PATTERNS = (
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:周|星期)"), 7.0),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:个月|月)"), 30.0),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:天|日)"), 1.0),
)


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_loss_metrics(text: str) -> tuple[float | None, float | None]:
    """从“现状与损失”里抽取金额（万元）与工时，识别不了就返回 (None, None)。"""
    if not text:
        return None, None
    amount: float | None = None
    hours: float | None = None
    for raw, unit in MONEY_RE.findall(text):
        value = float(raw)
        if unit in ("万元", "万"):
            converted = value
        else:  # 元 / 块
            converted = value / 10000
        amount = converted if amount is None else max(amount, converted)
    for raw, unit in HOURS_RE.findall(text):
        value = float(raw)
        if unit == "人月":
            converted = value * 160
        elif unit == "人天":
            converted = value * 8
        elif unit in ("天", "日"):
            converted = value * 8
        elif unit in ("分钟", "min"):
            converted = value / 60
        else:  # 工时/小时/h
            converted = value
        hours = converted if hours is None else max(hours, converted)
    return amount, hours


def parse_cycle_days(text: str) -> int | None:
    if not text:
        return None
    for pattern, factor in CYCLE_PATTERNS:
        match = pattern.search(text)
        if match:
            return int(float(match.group(1)) * factor)
    return None


def parse_budget_range(text: str) -> tuple[float | None, float | None]:
    """解析“15–25 万”“20 万”“面议”等预算文案，返回万元区间。"""
    if not text:
        return None, None
    numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        return None, None
    if "万" in text:
        values = numbers
    elif "元" in text:
        values = [n / 10000 for n in numbers]
    else:
        values = numbers
    return min(values), max(values)


def _metric_fields(metric: Any) -> tuple[str, float | None, str]:
    if isinstance(metric, dict):
        return str(metric.get("name", "")), _to_float(metric.get("value")), str(metric.get("unit", ""))
    return str(getattr(metric, "name", "")), _to_float(getattr(metric, "value", None)), str(
        getattr(metric, "unit", "")
    )


def validate_demand_payload(data: dict[str, Any]) -> tuple[float | None, float | None]:
    """需求卡两个筛子：现状与损失必须写出钱或工时；期望目标至少两条可量化。"""
    current_loss = str(data.get("current_loss") or "").strip()
    amount, hours = extract_loss_metrics(current_loss)
    if amount is None and hours is None:
        raise BusinessError(
            ErrorCode.DEMAND_LOSS_NOT_QUANTIFIED,
            "「现状与损失」没有写出钱或工时，已按审核规则退回补充",
            422,
            {
                "field": "current_loss",
                "hint": "请写成“一年因此损失 120 万元”“每月多耗 60 工时”这类可核对的数字",
            },
        )

    goals = data.get("expected_goals") or []
    if len(goals) < 2:
        raise BusinessError(
            ErrorCode.DEMAND_GOALS_NOT_QUANTIFIED,
            "「期望目标」至少需要两条可量化指标",
            422,
            {"field": "expected_goals", "min_items": 2},
        )
    invalid_goals: list[int] = []
    for idx, goal in enumerate(goals):
        name, value, unit = _metric_fields(goal)
        if not name or value is None or not unit:
            invalid_goals.append(idx + 1)
    if invalid_goals:
        raise BusinessError(
            ErrorCode.DEMAND_GOALS_NOT_QUANTIFIED,
            "「期望目标」存在未量化的指标，请写成“指标名称 + 数值 + 单位”",
            422,
            {"field": "expected_goals", "invalid_items": invalid_goals},
        )

    problem_desc = str(data.get("problem_desc") or "")
    if len(problem_desc) > 200:
        raise BusinessError(
            ErrorCode.VALIDATION_ERROR,
            "「问题描述」须控制在 200 字以内",
            422,
            {"field": "problem_desc", "length": len(problem_desc)},
        )

    publish_mode = data.get("publish_mode") or "public"
    if publish_mode == "discipline" and not (data.get("target_discipline_codes") or []):
        raise BusinessError(
            ErrorCode.DEMAND_TARGET_REQUIRED,
            "定向学科发布需要至少选择一个目标学科",
            422,
            {"field": "target_discipline_codes"},
        )
    if publish_mode == "team" and not (data.get("target_team_ids") or []):
        raise BusinessError(
            ErrorCode.DEMAND_TARGET_REQUIRED,
            "指定团队发布需要至少选择一个团队",
            422,
            {"field": "target_team_ids"},
        )

    contact = data.get("contact") or []
    if not contact:
        raise BusinessError(
            ErrorCode.VALIDATION_ERROR, "请至少填写一条联系方式", 422, {"field": "contact"}
        )

    return amount, hours


def validate_capability_payload(data: dict[str, Any]) -> None:
    """能力卡筛子：至少两条可量化指标，禁止“水平较高/国内领先”式自我评价。"""
    metrics = data.get("metrics") or []
    if len(metrics) < 2:
        raise BusinessError(
            ErrorCode.CAPABILITY_METRICS_INVALID,
            "能力指标至少需要两条可量化指标",
            422,
            {"field": "metrics", "min_items": 2},
        )

    invalid: list[int] = []
    vague: list[int] = []
    for idx, metric in enumerate(metrics):
        name, value, unit = _metric_fields(metric)
        if not name or value is None or not unit:
            invalid.append(idx + 1)
            continue
        text = f"{name} {getattr(metric, 'note', '') if not isinstance(metric, dict) else metric.get('note', '')}"
        if any(word in text for word in VAGUE_WORDS):
            vague.append(idx + 1)

    if invalid:
        raise BusinessError(
            ErrorCode.CAPABILITY_METRICS_INVALID,
            "能力指标存在未量化的条目，请写成“指标名称 + 数值 + 单位”",
            422,
            {"field": "metrics", "invalid_items": invalid},
        )
    if vague:
        raise BusinessError(
            ErrorCode.CAPABILITY_METRICS_VAGUE,
            "能力指标不能写“水平较高”“国内领先”这类自我评价，请改成可核对的数字与单位",
            422,
            {"field": "metrics", "invalid_items": vague, "vague_words": list(VAGUE_WORDS)},
        )

    if not (data.get("existing_results") or []):
        raise BusinessError(
            ErrorCode.VALIDATION_ERROR,
            "「已有成果」至少填写一项，并标注专利/论文/样机/软件/产品及状态",
            422,
            {"field": "existing_results"},
        )
    if not (data.get("contact") or []):
        raise BusinessError(
            ErrorCode.VALIDATION_ERROR, "请至少填写一条联系方式", 422, {"field": "contact"}
        )
