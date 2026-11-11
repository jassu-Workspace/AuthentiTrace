from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select

from app.database.database import get_db
from app.models.ledger import VerificationRecord
from app.services.ledger_service import audit_chain

router = APIRouter()


@router.get("/metrics", summary="Get dashboard metrics")
async def get_dashboard_metrics(db: AsyncSession = Depends(get_db)):
    try:
        result = await db.execute(
            select(VerificationRecord.risk_category, func.count()).group_by(VerificationRecord.risk_category)
        )
        counts = {category: count for category, count in result.all()}

        risk_distribution = {k: counts.get(k, 0) for k in ("LOW_RISK", "MEDIUM_RISK", "HIGH_RISK")}
        return {
            "total_verifications": sum(counts.values()),
            "risk_distribution": risk_distribution,
        }
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@router.get("/audit", summary="Audit Tamper-Evident Ledger Integrity")
async def audit_ledger(db: AsyncSession = Depends(get_db)):
    """Walks the chain to ensure no database rows were changed, removed or reordered."""
    try:
        return await audit_chain(db)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")
