from __future__ import annotations

from collections import Counter

from sqlalchemy.orm import Session

from app.core.cache import cache
from app.core.errors import BusinessError, ErrorCode
from app.models import CodeDict, CodeDimension


def get_code_map(db: Session) -> dict[str, CodeDict]:
    return {item.code: item for item in db.query(CodeDict).all()}


def get_code(db: Session, code: str) -> CodeDict | None:
    return db.query(CodeDict).filter(CodeDict.code == code).first()


def code_names(db: Session, codes: list[str]) -> list[str]:
    if not codes:
        return []
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    mapping = {row.code: row.name for row in rows}
    return [mapping.get(code, code) for code in codes]


def industry_name(db: Session, code: str) -> str:
    if not code:
        return ""
    item = db.query(CodeDict).filter(CodeDict.code == code).first()
    return item.name if item else code


def validate_codes(
    db: Session, codes: list[str], dimension: str = CodeDimension.CROSS, max_items: int | None = None
) -> list[CodeDict]:
    codes = [code for code in dict.fromkeys(codes or []) if code]
    if max_items is not None and len(codes) > max_items:
        raise BusinessError(
            ErrorCode.CODE_INVALID,
            f"编码最多选择 {max_items} 个",
            422,
            {"codes": codes, "max_items": max_items},
        )
    if not codes:
        raise BusinessError(ErrorCode.CODE_INVALID, "请至少选择一个编码", 422, {"codes": codes})
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes), CodeDict.dimension == dimension).all()
    found = {row.code for row in rows}
    missing = [code for code in codes if code not in found]
    if missing:
        raise BusinessError(
            ErrorCode.CODE_INVALID,
            "存在无效或已停用的编码",
            422,
            {"missing": missing, "dimension": dimension},
        )
    return rows


def discipline_codes_of(db: Session, codes: list[str]) -> set[str]:
    if not codes:
        return set()
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    return {row.discipline_code for row in rows if row.discipline_code}


def industry_codes_of(db: Session, codes: list[str]) -> list[str]:
    if not codes:
        return []
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    return list(dict.fromkeys(row.industry_code for row in rows if row.industry_code))


def resolve_cross_codes(db: Session, discipline_codes: list[str], industry_code: str) -> tuple[list[CodeDict], list[str]]:
    """把“学科编码 + 产业编码”解析成交叉编码；已是交叉编码的原样保留。"""
    all_codes = {item.code: item for item in db.query(CodeDict).filter(CodeDict.is_active.is_(True)).all()}
    result: list[CodeDict] = []
    missing: list[str] = []
    for code in dict.fromkeys(discipline_codes or []):
        item = all_codes.get(code)
        if not item:
            missing.append(code)
            continue
        if item.dimension == CodeDimension.CROSS:
            result.append(item)
            continue
        if item.dimension == CodeDimension.DISCIPLINE and industry_code:
            cross = next(
                (
                    candidate
                    for candidate in all_codes.values()
                    if candidate.dimension == CodeDimension.CROSS
                    and candidate.discipline_code == item.code
                    and candidate.industry_code == industry_code
                ),
                None,
            )
            if cross:
                result.append(cross)
            else:
                missing.append(code)
        else:
            missing.append(code)
    # 去重
    deduped: list[CodeDict] = []
    seen: set[str] = set()
    for item in result:
        if item.code not in seen:
            seen.add(item.code)
            deduped.append(item)
    return deduped, missing


def auto_tag(db: Session, text: str, industry_code: str = "") -> tuple[list[dict], list[CodeDict]]:
    """按学科关键词把需求自动派生到对应学科，避免企业不知道选哪个编码。"""
    disciplines = (
        db.query(CodeDict)
        .filter(CodeDict.dimension == CodeDimension.DISCIPLINE, CodeDict.is_active.is_(True))
        .all()
    )
    scored: list[tuple[float, CodeDict, list[str]]] = []
    lowered = (text or "").lower()
    for item in disciplines:
        hits: Counter[str] = Counter()
        for keyword in item.keywords or []:
            if not keyword:
                continue
            count = lowered.count(str(keyword).lower())
            if count:
                hits[str(keyword)] = count
        if hits:
            score = sum(len(keyword) * count for keyword, count in hits.items())
            scored.append((score, item, list(hits.keys())))

    scored.sort(key=lambda row: (-row[0], row[1].sort_order, row[1].code))
    top = scored[:3]
    tags = [{"code": item.code, "name": item.name, "hits": hits} for _, item, hits in top]
    cross_codes: list[CodeDict] = []
    if industry_code and top:
        resolved, _ = resolve_cross_codes(db, [item.code for _, item, _ in top], industry_code)
        cross_codes = resolved
    return tags, cross_codes


def code_tree(db: Session) -> tuple[list[dict], list[dict], list[CodeDict]]:
    items = db.query(CodeDict).filter(CodeDict.is_active.is_(True)).order_by(CodeDict.sort_order, CodeDict.code).all()
    disciplines = [item for item in items if item.dimension == CodeDimension.DISCIPLINE]
    industries = [item for item in items if item.dimension == CodeDimension.INDUSTRY]
    crosses = [item for item in items if item.dimension == CodeDimension.CROSS]

    cross_by_discipline: dict[str, list[CodeDict]] = {}
    for item in crosses:
        cross_by_discipline.setdefault(item.discipline_code, []).append(item)

    def to_node(item: CodeDict, children: list[CodeDict] | None = None) -> dict:
        return {
            "id": item.id,
            "code": item.code,
            "name": item.name,
            "dimension": item.dimension,
            "parent_code": item.parent_code,
            "discipline_code": item.discipline_code,
            "industry_code": item.industry_code,
            "keywords": item.keywords or [],
            "description": item.description,
            "sort_order": item.sort_order,
            "is_active": item.is_active,
            "children": [to_node(child) for child in (children or [])],
        }

    return (
        [to_node(item, cross_by_discipline.get(item.code, [])) for item in disciplines],
        [to_node(item) for item in industries],
        crosses,
    )
