import os
import json
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

# Resolve path safely relative to the application exports directory
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
EXPORTS_DIR = os.path.join(BACKEND_DIR, "exports")

EXPORT_HISTORY_FILE = os.path.join(EXPORTS_DIR, "export_history.json")
IMPORT_HISTORY_FILE = os.path.join(EXPORTS_DIR, "import_history.json")

def _init_history_files():
    """Ensures the history JSON files exist and are well-formed."""
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    
    if not os.path.exists(EXPORT_HISTORY_FILE):
        try:
            with open(EXPORT_HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump([], f, indent=4)
        except Exception as e:
            logger.error(f"Failed to initialize export history file: {e}")
            
    if not os.path.exists(IMPORT_HISTORY_FILE):
        try:
            with open(IMPORT_HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump([], f, indent=4)
        except Exception as e:
            logger.error(f"Failed to initialize import history file: {e}")

def add_export_log(filename: str, reports: list[str], company_name: str, item_count: int, is_mock: bool, download_url: str):
    """Appends a new export operation record to the log database."""
    _init_history_files()
    try:
        with open(EXPORT_HISTORY_FILE, "r+", encoding="utf-8") as f:
            data = json.load(f)
            
            new_entry = {
                "id": len(data) + 1,
                "filename": filename,
                "reports": reports,
                "company_name": company_name,
                "item_count": item_count,
                "is_mock": is_mock,
                "download_url": download_url,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            
            # Put latest entry first
            data.insert(0, new_entry)
            
            # Limit history to latest 100 entries
            data = data[:100]
            
            f.seek(0)
            json.dump(data, f, indent=4)
            f.truncate()
    except Exception as e:
        logger.error(f"Failed to append export log: {e}")

def get_export_history() -> list[dict]:
    """Retrieves all historical exports from the JSON log."""
    _init_history_files()
    try:
        with open(EXPORT_HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to read export history: {e}")
        return []

def add_import_log(filename: str, file_type: str, status: str, record_count: int, logs: list[str], errors_fixed: list[str]):
    """Appends a new import tracking entry containing full execution steps and self-healing fixes."""
    _init_history_files()
    try:
        with open(IMPORT_HISTORY_FILE, "r+", encoding="utf-8") as f:
            data = json.load(f)
            
            new_entry = {
                "id": len(data) + 1,
                "filename": filename,
                "file_type": file_type,
                "status": status,
                "record_count": record_count,
                "logs": logs,
                "errors_fixed": errors_fixed,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            
            data.insert(0, new_entry)
            data = data[:100] # Limit history to latest 100 entries
            
            f.seek(0)
            json.dump(data, f, indent=4)
            f.truncate()
    except Exception as e:
        logger.error(f"Failed to append import log: {e}")

def get_import_history() -> list[dict]:
    """Retrieves all historical imports from the database."""
    _init_history_files()
    try:
        with open(IMPORT_HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to read import history: {e}")
        return []
