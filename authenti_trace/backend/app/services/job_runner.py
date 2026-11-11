"""Background verification jobs.

shortcut: jobs run as asyncio tasks inside the API process. The enqueue() seam is the only place that
knows this. Swap it for a Celery task (Redis broker) when the API must run as several processes
or analysis must survive an API restart without recovery on startup.
"""
import asyncio
import logging
import os
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.database import SessionLocal
from app.models.ledger import VerificationJob, utcnow
from app.services.media_service import remove_file_quietly
from app.services.verification_service import process_verification

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = int(os.getenv("JOB_MAX_ATTEMPTS", "2"))
_running: set[asyncio.Task] = set()  # strong references so tasks are not garbage collected


async def _set(db: AsyncSession, job_id: str, **values) -> None:
    await db.execute(update(VerificationJob).where(VerificationJob.id == job_id).values(updated_at=utcnow(), **values))
    await db.commit()


async def run_job(job_id: str, session_factory: Callable[[], AsyncSession] = SessionLocal) -> None:
    """Run one job to done or failed. A failed job writes no ledger row."""
    async with session_factory() as db:
        job = (await db.execute(select(VerificationJob).where(VerificationJob.id == job_id))).scalars().first()
        if job is None or job.status in ("done", "failed"):
            return
        media_id, file_path, file_hash, attempts = job.media_id, job.file_path, job.file_hash, job.attempts

        if not os.path.exists(file_path):
            # Purged or lost media must not produce a verdict (and a ledger row) about nothing.
            await _set(db, job_id, status="failed", error="MEDIA_MISSING")
            return

        while attempts < MAX_ATTEMPTS:
            attempts += 1
            await _set(db, job_id, status="running", attempts=attempts)
            try:
                report = await process_verification(db, media_id, file_path, file_hash)
            except Exception:
                logger.exception("Job %s attempt %s failed", job_id, attempts)
                await db.rollback()
                continue
            await _set(db, job_id, status="done", report_id=report.id)
            return

        await _set(db, job_id, status="failed", error="VERIFICATION_FAILED")
        remove_file_quietly(file_path)


def enqueue(job_id: str) -> None:
    task = asyncio.get_running_loop().create_task(run_job(job_id))
    _running.add(task)
    task.add_done_callback(_running.discard)


async def recover_jobs() -> int:
    """After a restart, run again every job that was queued or running."""
    async with SessionLocal() as db:
        ids = (await db.execute(
            select(VerificationJob.id).where(VerificationJob.status.in_(("queued", "running")))
        )).scalars().all()
    for job_id in ids:
        enqueue(job_id)
    return len(ids)
