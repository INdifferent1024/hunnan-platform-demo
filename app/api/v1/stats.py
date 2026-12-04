from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    Achievement,
    AuditStatus,
    CapabilityCard,
    Demand,
    Dispatch,
    Docking,
    DockingStatus,
    Enterprise,
    Team,
)

router = APIRouter(prefix="/stats", tags=["公开统计"])


@router.get("/overview", summary="平台公开数据概览")
def overview(db: Session = Depends(get_db)) -> dict:
    approved_demands = (
        db.query(Demand).filter(Demand.audit_status == AuditStatus.APPROVED.value).all()
    )
    disciplines = {
        code for demand in approved_demands for code in (demand.discipline_codes or [])
    }
    return {
        "enterprises": db.query(Enterprise).filter(Enterprise.status == "active").count(),
        "teams": db.query(Team).filter(Team.status == "active").count(),
        "capabilities": db.query(CapabilityCard)
        .filter(CapabilityCard.audit_status == AuditStatus.APPROVED.value)
        .count(),
        "demands": len(approved_demands),
        "achievements": db.query(Achievement)
        .filter(Achievement.audit_status == AuditStatus.APPROVED.value)
        .count(),
        "dispatches": db.query(Dispatch).count(),
        "docked_cases": db.query(Docking)
        .filter(Docking.status.in_([DockingStatus.SIGNED.value, DockingStatus.COMPLETED.value]))
        .count(),
        "public_cases": db.query(Docking)
        .filter(Docking.status == DockingStatus.COMPLETED.value)
        .count(),
        "disciplines": len(disciplines),
        "last_updated": utcnow().isoformat() + "Z",
    }
