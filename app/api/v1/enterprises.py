from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Pagination, get_current_enterprise
from app.core.errors import BusinessError, ErrorCode
from app.db.session import get_db
from app.models import CodeDict, Enterprise
from app.schemas.common import Page
from app.schemas.user import EnterpriseOut, EnterpriseUpdateIn
from app.services import code_service
from app.services.access import codes_match_discipline

router = APIRouter(prefix="/enterprises", tags=["企业池"])


def _validate_codes(db: Session, codes: list[str]) -> None:
    if not codes:
        return
    if len(codes) > 10:
        raise BusinessError(ErrorCode.CODE_INVALID, "企业学科编码最多选择 10 个", 422)
    rows = db.query(CodeDict).filter(CodeDict.code.in_(codes)).all()
    found = {row.code for row in rows if row.dimension in ("discipline", "cross")}
    missing = [code for code in codes if code not in found]
    if missing:
        raise BusinessError(ErrorCode.CODE_INVALID, "存在无效的学科编码", 422, {"missing": missing})


def _out(db: Session, enterprise: Enterprise, include_contact: bool = False) -> EnterpriseOut:
    data = EnterpriseOut.model_validate(enterprise).model_dump()
    data["industry_name"] = code_service.industry_name(db, enterprise.industry_code)
    data["discipline_names"] = code_service.code_names(db, enterprise.discipline_codes or [])
    if not include_contact:
        data["contact_name"] = ""
        data["contact_phone"] = ""
        data["address"] = ""
    return EnterpriseOut.model_validate(data)


@router.get("", response_model=Page[EnterpriseOut], summary="企业池（不展示联系方式）")
def list_enterprises(
    keyword: str | None = None,
    industry: str | None = None,
    discipline: str | None = None,
    district: str | None = None,
    scale: str | None = None,
    pagination: Pagination = Depends(),
    db: Session = Depends(get_db),
) -> Page[EnterpriseOut]:
    query = db.query(Enterprise).filter(Enterprise.status == "active")
    if keyword:
        query = query.filter(Enterprise.name.like(f"%{keyword}%"))
    if industry:
        query = query.filter(Enterprise.industry_code == industry)
    if district:
        query = query.filter(Enterprise.district == district)
    if scale:
        query = query.filter(Enterprise.scale == scale)
    if discipline:
        code_map = code_service.get_code_map(db)
        rows = [
            item for item in query.order_by(Enterprise.created_at.desc()).all()
            if codes_match_discipline(item.discipline_codes or [], discipline, code_map)
        ]
        total = len(rows)
        page_rows = rows[pagination.offset : pagination.offset + pagination.page_size]
    else:
        total = query.count()
        page_rows = (
            query.order_by(Enterprise.created_at.desc())
            .offset(pagination.offset)
            .limit(pagination.page_size)
            .all()
        )
    return Page[EnterpriseOut](
        items=[_out(db, item) for item in page_rows],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/me", response_model=EnterpriseOut, summary="我的企业信息")
def my_enterprise(
    enterprise: Enterprise = Depends(get_current_enterprise),
    db: Session = Depends(get_db),
) -> EnterpriseOut:
    return _out(db, enterprise, include_contact=True)


@router.put("/me", response_model=EnterpriseOut, summary="修改企业信息")
def update_enterprise(
    payload: EnterpriseUpdateIn,
    enterprise: Enterprise = Depends(get_current_enterprise),
    db: Session = Depends(get_db),
) -> EnterpriseOut:
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("industry_code"):
        item = db.query(CodeDict).filter(CodeDict.code == changes["industry_code"]).first()
        if not item or item.dimension != "industry":
            raise BusinessError(ErrorCode.CODE_INVALID, "产业编码无效", 422)
    if "discipline_codes" in changes and changes["discipline_codes"] is not None:
        _validate_codes(db, changes["discipline_codes"])
    for key, value in changes.items():
        if value is not None:
            setattr(enterprise, key, value)
    if changes.get("name"):
        enterprise.user.org_name = changes["name"]
    db.commit()
    db.refresh(enterprise)
    return _out(db, enterprise, include_contact=True)


@router.get("/{enterprise_id}", response_model=EnterpriseOut, summary="企业详情")
def get_enterprise(enterprise_id: int, db: Session = Depends(get_db)) -> EnterpriseOut:
    enterprise = db.get(Enterprise, enterprise_id)
    if not enterprise or enterprise.status != "active":
        raise BusinessError(ErrorCode.NOT_FOUND, "企业不存在", 404)
    return _out(db, enterprise)
