import os
import uuid
import logging
import asyncio
from datetime import datetime
from typing import Optional
from fastapi import BackgroundTasks
from backend.services.import_service import process_smart_import
from backend.services.log_service import add_import_log

logger = logging.getLogger(__name__)

# In-memory job registry (survives for server lifetime)
_jobs: dict[str, dict] = {}


def _create_job(filename: str, total_records: int, company_name: str = "") -> str:
    job_id = str(uuid.uuid4())[:8].upper()
    _jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "filename": filename,
        "company_name": company_name,
        "total_records": total_records,
        "processed_records": 0,
        "success_count": 0,
        "failed_count": 0,
        "errors_fixed": 0,
        "progress_pct": 0,
        "started_at": datetime.now().isoformat(),
        "finished_at": None,
        "logs": []
    }
    return job_id


def get_job_status(job_id: str) -> Optional[dict]:
    return _jobs.get(job_id)


def list_all_jobs() -> list[dict]:
    return sorted(_jobs.values(), key=lambda j: j["started_at"], reverse=True)


def _run_bulk_job(job_id: str, file_path: str, company_name: str, chunk_size: int, is_dry_run: bool):
    """Background function: process a large file in chunks."""
    job = _jobs[job_id]
    job["status"] = "running"
    job["logs"].append(f"[{datetime.now().strftime('%H:%M:%S')}] Bulk job {job_id} started.")

    try:
        # Use existing smart import engine
        result = process_smart_import(file_path, is_dry_run=is_dry_run)
        
        job["success_count"] = result.get("success_count", 0)
        job["failed_count"] = result.get("failed_count", 0)
        job["processed_records"] = result.get("records_count", 0)
        job["total_records"] = result.get("records_count", 0)
        job["errors_fixed"] = len(result.get("errors_fixed", []))
        job["progress_pct"] = 100
        job["status"] = "completed" if result.get("status") != "failed" else "failed"
        job["logs"].extend(result.get("logs", []))
        job["finished_at"] = datetime.now().isoformat()

        logger.info(f"Bulk job {job_id} completed. Success: {job['success_count']}, Failed: {job['failed_count']}")

    except Exception as e:
        job["status"] = "failed"
        job["finished_at"] = datetime.now().isoformat()
        job["logs"].append(f"[CRITICAL ERROR] {str(e)}")
        logger.error(f"Bulk job {job_id} crashed: {e}")

    finally:
        # Cleanup temp file
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass


def submit_bulk_job(
    file_path: str,
    filename: str,
    background_tasks: BackgroundTasks,
    company_name: str = "",
    chunk_size: int = 100,
    is_dry_run: bool = False
) -> dict:
    """Register and dispatch a bulk import background task."""
    job_id = _create_job(filename, 0, company_name)
    background_tasks.add_task(
        _run_bulk_job, job_id, file_path, company_name, chunk_size, is_dry_run
    )
    logger.info(f"Bulk job {job_id} queued for '{filename}'.")
    return {
        "job_id": job_id,
        "status": "queued",
        "message": f"Bulk import job '{job_id}' queued. Use /bulk/status/{job_id} to track progress.",
        "filename": filename
    }
