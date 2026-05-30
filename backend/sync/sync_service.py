import os
import json
import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from backend.services.tally_service import (
    is_tally_running, post_to_tally,
    get_ledger_export_xml, get_vouchers_export_xml, get_stock_item_export_xml
)
from backend.utils.xml_parser import parse_tally_collection_xml

logger = logging.getLogger(__name__)

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache")
CACHE_FILE = os.path.join(CACHE_DIR, "tally_cache.json")

# Sync state
_sync_state = {
    "status": "idle",
    "last_sync": None,
    "last_error": None,
    "ledger_count": 0,
    "voucher_count": 0,
    "stock_count": 0,
    "interval_minutes": int(os.environ.get("SYNC_INTERVAL_MINUTES", "5"))
}

_scheduler: BackgroundScheduler = None


def _save_cache(data: dict):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def _load_cache() -> dict:
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def run_sync():
    """Core sync function: fetch and cache data from Tally."""
    global _sync_state
    _sync_state["status"] = "syncing"
    logger.info("Sync engine: Starting Tally data sync...")

    if not is_tally_running():
        _sync_state["status"] = "offline"
        _sync_state["last_error"] = "Tally not reachable on port 9000. Sync skipped."
        logger.warning("Sync skipped — Tally not running.")
        return

    cache = {}
    try:
        # Sync Ledgers
        xml, _ = post_to_tally(get_ledger_export_xml())
        ledgers = parse_tally_collection_xml(xml)
        cache["ledgers"] = ledgers
        _sync_state["ledger_count"] = len(ledgers)

        # Sync Vouchers (current FY)
        now = datetime.now()
        fy_year = now.year if now.month >= 4 else now.year - 1
        start = f"{fy_year}0401"
        end = f"{fy_year + 1}0331"
        xml, _ = post_to_tally(get_vouchers_export_xml("all", start, end))
        vouchers = parse_tally_collection_xml(xml)
        cache["vouchers"] = vouchers
        _sync_state["voucher_count"] = len(vouchers)

        # Sync Stock Items
        xml, _ = post_to_tally(get_stock_item_export_xml())
        stock = parse_tally_collection_xml(xml)
        cache["stock_items"] = stock
        _sync_state["stock_count"] = len(stock)

        cache["synced_at"] = datetime.now().isoformat()
        _save_cache(cache)

        _sync_state["status"] = "idle"
        _sync_state["last_sync"] = datetime.now().isoformat()
        _sync_state["last_error"] = None
        logger.info(f"Sync complete: {len(ledgers)} ledgers, {len(vouchers)} vouchers, {len(stock)} stock items.")

    except Exception as e:
        _sync_state["status"] = "error"
        _sync_state["last_error"] = str(e)
        logger.error(f"Sync failed: {e}")


def start_sync_scheduler(interval_minutes: int = None):
    """Start the background APScheduler sync job."""
    global _scheduler, _sync_state
    if interval_minutes:
        _sync_state["interval_minutes"] = interval_minutes

    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        run_sync,
        trigger=IntervalTrigger(minutes=_sync_state["interval_minutes"]),
        id="tally_sync",
        replace_existing=True,
        max_instances=1
    )
    _scheduler.start()
    logger.info(f"Sync scheduler started. Interval: {_sync_state['interval_minutes']} minutes.")
    # Run initial sync immediately
    run_sync()


def stop_sync_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Sync scheduler stopped.")


def get_sync_status() -> dict:
    return {
        **_sync_state,
        "scheduler_running": _scheduler is not None and _scheduler.running if _scheduler else False,
        "cache_exists": os.path.exists(CACHE_FILE)
    }


def get_cached_data(data_type: str = "all") -> dict:
    """Return cached Tally data from last sync."""
    cache = _load_cache()
    if data_type == "all":
        return cache
    return {data_type: cache.get(data_type, []), "synced_at": cache.get("synced_at")}
