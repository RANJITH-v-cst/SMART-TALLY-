from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import os
import sys
import logging
from datetime import datetime

# Ensure parent directory is in sys.path so backend package imports are always resolvable
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

# Import services and utilities
from backend.services.tally_service import fetch_balance_sheet_xml, is_tally_running, fetch_active_company_name
from backend.utils.xml_parser import parse_balance_sheet_xml
from backend.services.excel_service import generate_balance_sheet_excel


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# Initialize FastAPI App
app = FastAPI(
    title="Tally Balance Sheet Export API",
    description="Connects to Tally ERP, extracts balance sheet data, and generates professional formatted Excel sheets.",
    version="1.0.0"
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for local development ease
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Define directories
# If running as PyInstaller bundle, use the executable's directory. Otherwise use BASE_DIR.
if getattr(sys, 'frozen', False):
    EXE_DIR = os.path.dirname(sys.executable)
    EXPORTS_DIR = os.path.join(EXE_DIR, "exports")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXPORTS_DIR = os.path.join(BASE_DIR, "exports")

# Resolve frontend path relative to main.py
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.abspath(os.path.join(CURRENT_DIR, "..", "frontend"))

# Ensure the exports folder exists on startup
@app.on_event("startup")
def startup_event():
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    logger.info(f"Initialized exports directory at: {EXPORTS_DIR}")
    logger.info(f"Frontend static files directory: {FRONTEND_DIR}")


@app.get("/health")
def health_check():
    """
    Checks the status of this API and its connection to Tally ERP.
    """
    tally_online = is_tally_running()
    return {
        "status": "healthy",
        "tally_connection": tally_online,
        "tally_url": "http://localhost:9000",
        "message": "Tally ERP connected successfully!" if tally_online else "Tally ERP not running on port 9000. Fallback simulation active."
    }

@app.get("/export-balance-sheet")
def export_balance_sheet():
    """
    Fetches XML Balance Sheet from Tally, parses it, and exports a professionally formatted Excel.
    """
    try:
        # 1. Fetch data from Tally
        xml_content, is_mock = fetch_balance_sheet_xml()
        
        # 2. Extract company name directly from already-fetched XML (no extra network call)
        company_name = fetch_active_company_name(xml_content)
        
        # 3. Parse XML data
        _, items = parse_balance_sheet_xml(xml_content)
        
        if not items:
            logger.error("No data items were extracted from the Balance Sheet.")
            raise HTTPException(
                status_code=422,
                detail="Tally returned empty balance sheet data or layout structure is unrecognized."
            )
            
        # 4. Create unique filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"balance_sheet_{timestamp}.xlsx"
        file_path = os.path.join(EXPORTS_DIR, filename)
        
        # 5. Generate professional styled Excel sheet
        generate_balance_sheet_excel(company_name, items, file_path)
        
        # 6. Build response metadata
        download_url = f"/download/{filename}"
        
        return {
            "status": "success",
            "filename": filename,
            "downloadUrl": download_url,
            "companyName": company_name,
            "isMockData": is_mock,
            "itemCount": len(items),
            "generatedAt": datetime.now().isoformat()
        }
        
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.exception("Unexpected error occurred during balance sheet export process.")
        raise HTTPException(
            status_code=500,
            detail=f"Internal export engine error: {str(e)}"
        )

@app.get("/download/{filename}")
def download_file(filename: str):
    """
    Serves the generated Balance Sheet Excel files for download.
    """
    # Prevent directory traversal attacks
    safe_filename = os.path.basename(filename)
    file_path = os.path.join(EXPORTS_DIR, safe_filename)
    
    if not os.path.exists(file_path):
        logger.error(f"File not found for download: {safe_filename}")
        raise HTTPException(status_code=404, detail="Requested balance sheet export file not found.")
        
    logger.info(f"Serving file download: {safe_filename}")
    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=safe_filename
    )

# Mount frontend folder static files
# We mount this at /ui. When packaged, pywebview points to http://localhost:8000/ui/index.html
app.mount("/ui", StaticFiles(directory=FRONTEND_DIR), name="ui")

@app.get("/")
def redirect_to_ui():
    return RedirectResponse(url="/ui/index.html")

