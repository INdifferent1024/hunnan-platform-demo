from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.cache import cache
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import AdminLog, CodeDict, CodeDimension, User
from app.schemas.code import (
    AutoTagIn,
    AutoTagItem,
    AutoTagOut,
    CodeCreateIn,
    CodeOut,
    CodeTreeOut,
    CodeTreeNode,
    CodeUpdateIn,
    ResolveCodeIn,
    ResolveCodeOut,
)
from app.schemas.common import MessageOut
from app.services import code_service

router = APIRouter(prefix="/codes", tags=["编码字典"])


def _invalidate_codes() -> None:
    cache.delete_prefix("codes:")


@router.get("", response_model=list[CodeOut], summary="编码列表")
def list_codes(
    dimension: str | None = Query(default=None, pattern="^(discipline|industry|cross)$"),
    parent_code: str | None = None,
    keyword: str | None = None,
    active_only: bool = True,
    db: Session = Depends(get_db),
) -> list[CodeOut]:
    query = db.query(CodeDict)
    if dimension:
        query = query.filter(CodeDict.dimension == dimension)
    if parent_code:
        query = query.filter(CodeDict.parent_code == parent_code)
    if keyword:
        query = query.filter(CodeDict.name.contains(keyword) | CodeDict.code.contains(keyword))
    if active_only:
        query = query.filter(CodeDict.is_active.is_(True))
    rows = query.order_by(CodeDict.sort_order, CodeDict.code).all()
    return [CodeOut.model_validate(row) for row in rows]


@router.get("/tree", response_model=CodeTreeOut, summary="学科门类 × 浑南主导产业编码树")
def tree(db: Session = Depends(get_db)) -> CodeTreeOut:
    cached = cache.get_json("codes:tree")
    if cached:
        return CodeTreeOut.model_validate(cached)
    disciplines, industries, crosses = code_service.code_tree(db)
    payload = {
        "disciplines": disciplines,
        "industries": industries,
        "crosses": [CodeOut.model_validate(item).model_dump() for item in crosses],
    }
    cache.set_json("codes:tree", payload)
    return CodeTreeOut.model_validate(payload)


@router.post("/resolve", response_model=ResolveCodeOut, summary="学科 + 产业解析为交叉编码")
def resolve(payload: ResolveCodeIn, db: Session = Depends(get_db)) -> ResolveCodeOut:
    if not db.query(CodeDict.id).filter(CodeDict.code == payload.industry_code, CodeDict.is_active.is_(True)).first():
        raise BusinessError(ErrorCode.CODE_INVALID, "产业编码无效", 422, {"code": payload.industry_code})
    rows, missing = code_service.resolve_cross_codes(db, payload.discipline_codes, payload.industry_code)
    if missing:
        raise BusinessError(ErrorCode.CODE_INVALID, "存在无法解析的学科编码", 422, {"missing": missing})
    return ResolveCodeOut(
        cross_codes=[CodeOut.model_validate(row) for row in rows],
        missing=missing,
    )


@router.post("/auto-tag", response_model=AutoTagOut, summary="按学科关键词自动派生学科编码")
def auto_tag(payload: AutoTagIn, db: Session = Depends(get_db)) -> AutoTagOut:
    tags, cross_codes = code_service.auto_tag(db, payload.text, payload.industry_code)
    return AutoTagOut(
        discipline_codes=[AutoTagItem(**tag) for tag in tags],
        cross_codes=[CodeOut.model_validate(item) for item in cross_codes],
    )


@router.get("/{code}", response_model=CodeOut, summary="编码详情")
def get_code(code: str, db: Session = Depends(get_db)) -> CodeOut:
    item = db.query(CodeDict).filter(CodeDict.code == code).first()
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "编码不存在", 404)
    return CodeOut.model_validate(item)


@router.post("", response_model=CodeOut, status_code=201, summary="新增编码（管理员）")
def create_code(
    payload: CodeCreateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CodeOut:
    if db.query(CodeDict.id).filter(CodeDict.code == payload.code).first():
        raise BusinessError(ErrorCode.CODE_DUPLICATED, "编码已存在", 409)
    if payload.dimension == CodeDimension.CROSS:
        if not payload.discipline_code or not payload.industry_code:
            raise BusinessError(ErrorCode.CODE_INVALID, "交叉编码必须同时指定学科与产业", 422)
    if payload.parent_code and not db.query(CodeDict.id).filter(CodeDict.code == payload.parent_code).first():
        raise BusinessError(ErrorCode.CODE_INVALID, "父级编码不存在", 422, {"parent_code": payload.parent_code})

    data = payload.model_dump()
    if payload.dimension == CodeDimension.DISCIPLINE and not data.get("discipline_code"):
        data["discipline_code"] = payload.code
    item = CodeDict(**data)
    db.add(item)
    db.flush()
    db.add(
        AdminLog(
            operator_id=admin.id,
            action="code_create",
            target_type="code",
            target_id=item.id,
            detail={"code": item.code, "name": item.name},
        )
    )
    db.commit()
    db.refresh(item)
    _invalidate_codes()
    return CodeOut.model_validate(item)


@router.put("/{code}", response_model=CodeOut, summary="修改编码（管理员）")
def update_code(
    code: str,
    payload: CodeUpdateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CodeOut:
    item = db.query(CodeDict).filter(CodeDict.code == code).first()
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "编码不存在", 404)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(item, key, value)
    db.add(
        AdminLog(
            operator_id=admin.id,
            action="code_update",
            target_type="code",
            target_id=item.id,
            detail=changes,
        )
    )
    db.commit()
    db.refresh(item)
    _invalidate_codes()
    return CodeOut.model_validate(item)


@router.delete("/{code}", response_model=MessageOut, summary="停用编码（管理员）")
def disable_code(
    code: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MessageOut:
    item = db.query(CodeDict).filter(CodeDict.code == code).first()
    if not item:
        raise BusinessError(ErrorCode.NOT_FOUND, "编码不存在", 404)
    item.is_active = False
    db.add(
        AdminLog(
            operator_id=admin.id,
            action="code_disable",
            target_type="code",
            target_id=item.id,
            detail={"code": code},
        )
    )
    db.commit()
    _invalidate_codes()
    return MessageOut(message="编码已停用；历史数据保留原编码，不随停用失效")
