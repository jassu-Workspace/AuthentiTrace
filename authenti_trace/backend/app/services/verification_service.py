"""
Verification Service Orchestrator
---------------------------------
Acts as the central architectural bridge across the AuthentiTrace subsystems:
1. Ingestion: Receives media ID, disk path, and hash from FastAPI endpoints.
2. Forensic Analysis: Concurrently evaluates media across independent, stateless ISignalPlugin instances.
   (Note: Signal plugins have no database dependency and do not access AsyncSession).
3. Trust Scoring: Aggregates signal telemetry through the confidence-aware scoring engine.
4. Tamper-Evident Ledger: Persists results into SQLite sequential hash chain via commit_verification(db, ...).
"""

import asyncio
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Dict, Any

from app.schemas.verification import SignalResult, ReportResponse
from app.services.scoring_engine import calculate_trust_score
from app.services.ledger_service import commit_verification

# Pluggable Signals (Stateless, independent of AsyncSession)
from app.signals.base import ISignalPlugin
from app.signals.heuristic_signals import ContentSignal, RealitySignal, BehavioralSignal, NetworkSignal
from app.signals.integrity import IntegritySignal

logger = logging.getLogger(__name__)

# Active plugins
PLUGINS: List[ISignalPlugin] = [
    ContentSignal(),
    RealitySignal(),
    BehavioralSignal(),
    NetworkSignal(),
    IntegritySignal()
]

# Static weights for demonstration (Can be fetched dynamically from DB in Prod)
SIGNAL_WEIGHTS = {
    "ContentSignal": 1.5,
    "RealitySignal": 1.0,
    "BehavioralSignal": 1.2,
    "NetworkSignal": 0.8,
    "IntegritySignal": 1.3
}

async def process_verification(db: AsyncSession, media_id: str, file_path: str, file_hash: str) -> ReportResponse:
    """
    Central pipeline orchestrator:
    - Runs independent forensic plugins concurrently via asyncio.gather.
    - Computes confidence-weighted trust score via calculate_trust_score.
    - Persists verification outcomes into cryptographic ledger via commit_verification.
    - Returns serialized ReportResponse for frontend display.
    """
    
    # Run all signal plugins concurrently
    tasks = [plugin.analyze(media_path=file_path, file_hash=file_hash) for plugin in PLUGINS]
    gathered_results = await asyncio.gather(*tasks, return_exceptions=True)

    signal_results: List[SignalResult] = []
    for plugin, result in zip(PLUGINS, gathered_results):
        if isinstance(result, Exception):
            # A failed signal carries zero weight. Keep exception text out of the ledger and the API.
            logger.error("Signal %s failed", plugin.name, exc_info=result)
            signal_results.append(
                SignalResult(
                    plugin_name=plugin.name,
                    score=50.0,
                    confidence=0.0,
                    reasoning=f"Signal execution failed: {type(result).__name__}",
                    metadata={"error": type(result).__name__}
                )
            )
        else:
            signal_results.append(result)
    
    # Compile telemetry JSON directly from models
    telemetry: Dict[str, Any] = {
        result.plugin_name: result.model_dump()
        for result in signal_results
    }
    
    # Calculate weighted trust score
    scoring_result = calculate_trust_score(signal_results, SIGNAL_WEIGHTS)
    
    # Commit to Tamper-Evident Ledger
    ledger_record = await commit_verification(
        db=db,
        media_id=media_id,
        file_hash=file_hash,
        score=scoring_result.trust_score,
        risk=scoring_result.risk_category,
        action=scoring_result.enforcement_action,
        telemetry=telemetry
    )
    
    # Return Explainability Report JSON Wrapper
    return ReportResponse.model_validate(ledger_record)
