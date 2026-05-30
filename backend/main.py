from fastapi import FastAPI, HTTPException, UploadFile, File, Query, Form, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
import os
import sys
import shutil
import logging
from datetime import datetime

# Ensure parent directory is in sys.path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

# --- Core Services (existing) ---
from backend.services.tally_service import (
    is_tally_running, post_to_tally, fetch_active_company_name,
    get_ledger_export_xml, get_group_export_xml, get_stock_item_export_xml,
    get_stock_group_export_xml, get_unit_export_xml, get_godown_export_xml,
    get_vouchers_export_xml, get_report_export_xml, get_gst_report_xml
)
from backend.tally.xml_builder import build_ledger_xml, build_stock_item_xml, parse_tally_write_response
from backend.utils.xml_parser import parse_balance_sheet_xml, parse_tally_collection_xml
from backend.services.excel_service import generate_multi_report_excel
from backend.services.import_service import process_smart_import
from backend.services.log_service import (
    add_export_log, get_export_history, add_import_log, get_import_history
)

# --- New AI Modules ---
from backend.auth.auth_router import router as auth_router
from backend.auth.auth_service import get_current_user
from backend.ocr.ocr_service import scan_invoice
from backend.ai.chat_service import chat_with_ai, chat_with_ai_smart
from backend.analytics.analytics_service import (
    get_dashboard_kpis, get_sales_trend, get_top_customers,
    get_gst_summary, get_voucher_type_distribution,
    get_mom_comparison, get_yoy_comparison, get_expense_analysis,
    get_cash_flow_summary, get_full_business_summary
)
from backend.ai.prediction_engine import (
    predict_next_month_sales, predict_next_month_profit, predict_cash_flow_risk
)
from backend.sync.sync_service import (
    start_sync_scheduler, stop_sync_scheduler, get_sync_status, run_sync
)
from backend.bulk.bulk_service import submit_bulk_job, get_job_status, list_all_jobs

# Chat audit log (in-memory ring buffer, 500 entries)
_chat_audit_log: list[dict] = []
def _audit(user: str, intent: str, message: str):
    import datetime as _dt
    _chat_audit_log.append({
        "ts": _dt.datetime.now().isoformat(),
        "user": user, "intent": intent, "message": message[:120]
    })
    if len(_chat_audit_log) > 500:
        _chat_audit_log.pop(0)

# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# FASTAPI APP
# ─────────────────────────────────────────────
app = FastAPI(
    title="Tally AI Automation Suite",
    description="Next-generation AI-powered Tally ERP automation with OCR, Chat, Analytics, Sync, Bulk Import, and RBAC.",
    version="3.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Auth router
app.include_router(auth_router)

# ─────────────────────────────────────────────
# DIRECTORIES
# ─────────────────────────────────────────────
if getattr(sys, 'frozen', False):
    EXE_DIR = os.path.dirname(sys.executable)
    EXPORTS_DIR = os.path.join(EXE_DIR, "exports")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXPORTS_DIR = os.path.join(BASE_DIR, "exports")

FRONTEND_DIR = os.path.abspath(os.path.join(CURRENT_DIR, "..", "frontend"))

# Tally URL (overridable at runtime)
_tally_url_override = None


@app.on_event("startup")
def startup_event():
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    logger.info(f"Exports dir: {EXPORTS_DIR}")
    logger.info(f"Frontend dir: {FRONTEND_DIR}")
    # Start background sync (non-blocking, runs every 5 min)
    try:
        start_sync_scheduler()
        logger.info("Sync scheduler started.")
    except Exception as e:
        logger.warning(f"Sync scheduler startup warning: {e}")


@app.on_event("shutdown")
def shutdown_event():
    try:
        stop_sync_scheduler()
    except Exception:
        pass


# ─────────────────────────────────────────────
# HEALTH & STATUS
# ─────────────────────────────────────────────
@app.get("/health", tags=["System"])
def health_check():
    tally_online = is_tally_running()
    return {
        "status": "healthy",
        "version": "3.0.0",
        "tally_connection": tally_online,
        "tally_url": _tally_url_override or "http://localhost:9000",
        "message": "Tally connected!" if tally_online else "Tally offline — simulation mode active.",
        "features": ["OCR", "AI Chat", "Analytics", "Auto-Sync", "Bulk Import", "RBAC", "Export", "Import"]
    }


# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────
class TallyURLRequest(BaseModel):
    url: str
    sync_interval_minutes: Optional[int] = 5

@app.put("/settings/tally-url", tags=["Settings"])
def update_tally_url(request: TallyURLRequest):
    """Update the Tally server URL (supports ngrok or remote VPS)."""
    global _tally_url_override
    import backend.services.tally_service as ts
    _tally_url_override = request.url.rstrip("/")
    ts.TALLY_URL = _tally_url_override
    # Restart scheduler with new interval
    if request.sync_interval_minutes:
        start_sync_scheduler(request.sync_interval_minutes)
    return {"status": "updated", "tally_url": _tally_url_override, "sync_interval": request.sync_interval_minutes}

@app.get("/settings", tags=["Settings"])
def get_settings():
    import backend.services.tally_service as ts
    return {
        "tally_url": ts.TALLY_URL,
        "sync_interval_minutes": get_sync_status().get("interval_minutes", 5),
        "ai_provider": "gemini" if os.environ.get("GEMINI_API_KEY") else "rule-based"
    }


# ─────────────────────────────────────────────
# ANALYTICS
# ─────────────────────────────────────────────
@app.get("/analytics/dashboard", tags=["Analytics"])
def analytics_dashboard(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    """Return all KPIs, trends, and charts data for the dashboard."""
    return get_dashboard_kpis(startDate, endDate)

@app.get("/analytics/sales-trend", tags=["Analytics"])
def analytics_sales_trend(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_sales_trend(startDate, endDate)

@app.get("/analytics/top-customers", tags=["Analytics"])
def analytics_top_customers(
    limit: int = Query(5),
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_top_customers(limit, startDate, endDate)

@app.get("/analytics/gst-summary", tags=["Analytics"])
def analytics_gst_summary(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_gst_summary(startDate, endDate)

@app.get("/analytics/voucher-distribution", tags=["Analytics"])
def analytics_voucher_dist(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_voucher_type_distribution(startDate, endDate)

@app.get("/analytics/comparison", tags=["Analytics"])
def analytics_comparison(period: str = Query("mom")):
    """Month-over-month (mom) or year-over-year (yoy) KPI comparison."""
    if period.lower() == "yoy":
        return get_yoy_comparison()
    return get_mom_comparison()

@app.get("/analytics/expense-analysis", tags=["Analytics"])
def analytics_expense(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_expense_analysis(startDate, endDate)

@app.get("/analytics/cash-flow", tags=["Analytics"])
def analytics_cash_flow(
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531")
):
    return get_cash_flow_summary(startDate, endDate)

@app.get("/analytics/business-summary", tags=["Analytics"])
def analytics_business_summary():
    """Full business snapshot for CFO Assistant."""
    return get_full_business_summary()

@app.get("/analytics/predictions", tags=["Analytics"])
def analytics_predictions():
    """AI-powered next-month forecasts for sales, profit, and cash flow risk."""
    from datetime import datetime
    now = datetime.now()
    fy_year = now.year if now.month >= 4 else now.year - 1
    fy_start = f"{fy_year}0401"
    fy_end = now.strftime("%Y%m%d")
    sales  = get_sales_trend(fy_start, fy_end)
    purch  = get_sales_trend(fy_start, fy_end)   # use purchase_trend instead
    cash   = get_cash_flow_summary(fy_start, fy_end)

    sales_pred  = predict_next_month_sales(sales["values"])
    profit_pred = predict_next_month_profit(sales["values"], purch["values"])
    cash_risk   = predict_cash_flow_risk(
        cash["net_cash_flow"],
        sum(cash["monthly_payments"]) / max(len(cash["monthly_payments"]), 1)
    )
    return {
        "sales_forecast":  sales_pred,
        "profit_forecast": profit_pred,
        "cash_flow_risk":  cash_risk,
        "generated_at":    now.isoformat()
    }

# ─────────────────────────────────────────────
# OCR INVOICE SCANNER
# ─────────────────────────────────────────────
@app.post("/ocr/scan", tags=["OCR"])
async def ocr_scan_invoice(file: UploadFile = File(...)):
    """
    Upload a PDF or image invoice. Extract party name, date, amounts, GST details.
    Returns structured JSON ready for Tally import.
    """
    allowed_types = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(allowed_types)}"
        )
    file_bytes = await file.read()
    result = scan_invoice(file_bytes, file.filename)
    return result


# ─────────────────────────────────────────────
# AI CHAT ASSISTANT (legacy + smart)
# ─────────────────────────────────────────────
class TallyWriteRequest(BaseModel):
    action_type: str   # "create_ledger" | "create_stock_item"
    parameters: dict   # Extracted entities
    company_name: Optional[str] = None
    tally_xml: Optional[str] = None  # Pre-built XML (from chat service)

class ChatRequest(BaseModel):
    message: str
    company_name: Optional[str] = None

class SmartChatRequest(BaseModel):
    message: str
    company_name: Optional[str] = None
    history: Optional[list] = None   # Last N chat turns for context

class ChatExecuteRequest(BaseModel):
    tally_xml: str

@app.post("/chat", tags=["AI Chat"])
def chat(request: ChatRequest):
    """Legacy simple chat endpoint (backward compatible)."""
    company = request.company_name or fetch_active_company_name()
    response = chat_with_ai(request.message, company)
    return response

@app.post("/chat/smart", tags=["AI Chat"])
async def chat_smart(request: SmartChatRequest):
    """
    Smart CFO Chat — returns full rich payload:
    data, table, chart, alerts, prediction, tally_xml.
    Supports conversation history for multi-turn context.
    """
    import asyncio
    company = request.company_name or fetch_active_company_name()
    # Run in thread to avoid blocking the async loop for Tally XML calls
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(
        None,
        lambda: chat_with_ai_smart(request.message, company, request.history or [])
    )
    # Audit log
    _audit(
        user=company,
        intent=response.get("intent", "unknown"),
        message=request.message
    )
    return response

@app.post("/chat/execute", tags=["AI Chat"])
def chat_execute(request: ChatExecuteRequest):
    """Execute a Tally XML action generated by the AI chat."""
    if not request.tally_xml or len(request.tally_xml) < 10:
        raise HTTPException(status_code=400, detail="No valid Tally XML provided.")
    response_xml, is_mock = post_to_tally(request.tally_xml)
    success = "<STATUS>1</STATUS>" in response_xml or "<CREATED>1</CREATED>" in response_xml
    return {
        "status": "success" if success else "failed",
        "is_mock": is_mock,
        "tally_response": response_xml[:500]
    }

@app.post("/tally/write", tags=["Tally Write"])
def tally_write(request: TallyWriteRequest):
    """Execute a master creation write operation to Tally."""
    company = request.company_name or fetch_active_company_name()
    xml_payload = request.tally_xml
    
    if not xml_payload:
        if request.action_type == "create_ledger":
            xml_payload = build_ledger_xml(
                company,
                request.parameters.get("name", "New Ledger"),
                request.parameters.get("parent", "Sundry Debtors"),
                float(request.parameters.get("opening_balance", 0.0))
            )
        elif request.action_type == "create_stock_item":
            xml_payload = build_stock_item_xml(
                company,
                request.parameters.get("name", "New Item"),
                request.parameters.get("parent", "Primary"),
                request.parameters.get("base_units", "Nos"),
                float(request.parameters.get("opening_qty", 0.0)),
                float(request.parameters.get("opening_rate", 0.0))
            )
        else:
            raise HTTPException(status_code=400, detail="Invalid action_type")

    response_xml, is_mock = post_to_tally(xml_payload)
    parsed_result = parse_tally_write_response(response_xml)
    parsed_result["is_mock"] = is_mock
    
    return parsed_result

@app.get("/chat/audit", tags=["AI Chat"])
def chat_audit_log():
    """Return the last 100 chat audit entries."""
    return {"entries": _chat_audit_log[-100:], "total": len(_chat_audit_log)}


# ─────────────────────────────────────────────
# SYNC ENGINE
# ─────────────────────────────────────────────
@app.get("/sync/status", tags=["Sync"])
def sync_status():
    return get_sync_status()

@app.post("/sync/trigger", tags=["Sync"])
def sync_trigger(background_tasks: BackgroundTasks):
    """Manually trigger an immediate sync."""
    background_tasks.add_task(run_sync)
    return {"status": "triggered", "message": "Manual sync initiated in background."}


# ─────────────────────────────────────────────
# BULK IMPORT
# ─────────────────────────────────────────────
@app.post("/bulk/import", tags=["Bulk Import"])
async def bulk_import(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    company_name: str = Form(""),
    isDryRun: bool = Form(False),
    chunkSize: int = Form(100)
):
    """Submit a large file for background bulk import processing."""
    temp_filename = f"bulk_{datetime.now().strftime('%H%M%S%f')}_{file.filename}"
    temp_path = os.path.join(EXPORTS_DIR, temp_filename)
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return submit_bulk_job(
        file_path=temp_path,
        filename=file.filename,
        background_tasks=background_tasks,
        company_name=company_name,
        chunk_size=chunkSize,
        is_dry_run=isDryRun
    )

@app.get("/bulk/status/{job_id}", tags=["Bulk Import"])
def bulk_status(job_id: str):
    job = get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job

@app.get("/bulk/jobs", tags=["Bulk Import"])
def bulk_jobs_list():
    return list_all_jobs()


# ─────────────────────────────────────────────
# EXISTING: EXPORT HUB
# ─────────────────────────────────────────────
@app.get("/export-report", tags=["Export"])
def export_report(
    type: str = Query(...),
    reports: str = Query(...),
    startDate: str = Query("20260401"),
    endDate: str = Query("20260531"),
    layout: str = Query("single_sheet")
):
    try:
        report_names = [r.strip() for r in reports.split(",") if r.strip()]
        if not report_names:
            raise HTTPException(status_code=400, detail="No reports specified.")

        company_name = "Mock Offline Enterprises Ltd"
        is_mock_any = False
        reports_data = {}
        total_items = 0

        for r_name in report_names:
            xml_request = ""
            if type.lower() == "masters":
                if r_name.lower() == "ledger": xml_request = get_ledger_export_xml()
                elif r_name.lower() == "group": xml_request = get_group_export_xml()
                elif r_name.lower() == "stock items": xml_request = get_stock_item_export_xml()
                elif r_name.lower() == "stock groups": xml_request = get_stock_group_export_xml()
                elif r_name.lower() == "units": xml_request = get_unit_export_xml()
                elif r_name.lower() == "godowns": xml_request = get_godown_export_xml()
            elif type.lower() == "vouchers":
                vch_filter = "all"
                for kw, vf in [("sales","Sales"),("purchase","Purchase"),("receipt","Receipt"),
                                ("payment","Payment"),("contra","Contra"),("journal","Journal"),
                                ("debit","Debit Note"),("credit","Credit Note")]:
                    if kw in r_name.lower(): vch_filter = vf; break
                xml_request = get_vouchers_export_xml(vch_filter, startDate, endDate)
            elif type.lower() == "gst":
                xml_request = get_gst_report_xml(r_name, startDate, endDate)
            elif type.lower() == "financials":
                report_map = {
                    "balance sheet": "Balance Sheet",
                    "profit": "Profit & Loss",
                    "trial": "Trial Balance",
                    "day": "Day Book",
                    "cash": "Cash Book", "bank": "Cash Book"
                }
                for kw, rn in report_map.items():
                    if kw in r_name.lower(): xml_request = get_report_export_xml(rn, startDate, endDate); break
            if not xml_request:
                xml_request = get_report_export_xml(r_name, startDate, endDate)

            xml_content, is_mock = post_to_tally(xml_request)
            is_mock_any = is_mock_any or is_mock
            company_name = fetch_active_company_name(xml_content)

            if type.lower() == "financials" and any(k in r_name.lower() for k in ["balance sheet","profit","trial","cash","bank"]):
                _, parsed_rows = parse_balance_sheet_xml(xml_content)
            else:
                parsed_rows = parse_tally_collection_xml(xml_content)

            reports_data[r_name] = parsed_rows
            total_items += len(parsed_rows)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ext = "xlsx" if layout == "single_sheet" else "zip"
        filename = f"tally_export_{timestamp}.{ext}"
        file_path = os.path.join(EXPORTS_DIR, filename)
        compiled_path = generate_multi_report_excel(company_name, reports_data, layout, file_path)
        final_filename = os.path.basename(compiled_path)
        download_url = f"/download/{final_filename}"

        add_export_log(
            filename=final_filename, reports=report_names,
            company_name=company_name, item_count=total_items,
            is_mock=is_mock_any, download_url=download_url
        )
        return {
            "status": "success", "filename": final_filename,
            "downloadUrl": download_url, "companyName": company_name,
            "isMockData": is_mock_any, "itemCount": total_items,
            "generatedAt": datetime.now().isoformat()
        }
    except HTTPException as he:
        raise he
    except Exception as e:
        logger.exception("Export error")
        raise HTTPException(status_code=500, detail=f"Export error: {str(e)}")


# ─────────────────────────────────────────────
# EXISTING: SMART IMPORT
# ─────────────────────────────────────────────
@app.post("/smart-import", tags=["Import"])
async def smart_import(file: UploadFile = File(...), isDryRun: bool = Form(False)):
    temp_filename = f"uploaded_{datetime.now().strftime('%H%M%S%f')}_{file.filename}"
    temp_path = os.path.join(EXPORTS_DIR, temp_filename)
    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        result = process_smart_import(temp_path, is_dry_run=isDryRun)
        if os.path.exists(temp_path):
            os.remove(temp_path)
        return result
    except Exception as e:
        logger.exception("Smart import error")
        if os.path.exists(temp_path):
            try: os.remove(temp_path)
            except OSError: pass
        raise HTTPException(status_code=500, detail=f"Smart Import error: {str(e)}")


# ─────────────────────────────────────────────
# EXISTING: LOGS & DOWNLOAD
# ─────────────────────────────────────────────
@app.get("/export-history", tags=["Logs"])
def get_exports(): return get_export_history()

@app.get("/import-history", tags=["Logs"])
def get_imports(): return get_import_history()

@app.get("/download/{filename}", tags=["Export"])
def download_file(filename: str):
    safe_filename = os.path.basename(filename)
    file_path = os.path.join(EXPORTS_DIR, safe_filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found or expired.")
    media_type = "application/zip" if safe_filename.endswith(".zip") else \
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return FileResponse(path=file_path, media_type=media_type, filename=safe_filename)


# ─────────────────────────────────────────────
# API PLATFORM INFO
# ─────────────────────────────────────────────
@app.get("/api/platform", tags=["System"])
def api_platform():
    return {
        "name": "Tally AI Automation Suite API",
        "version": "3.0.0",
        "endpoints": {
            "health": "GET /health",
            "auth": ["POST /auth/login", "GET /auth/me", "GET /auth/users"],
            "ocr": ["POST /ocr/scan"],
            "chat": ["POST /chat", "POST /chat/execute"],
            "analytics": ["GET /analytics/dashboard", "GET /analytics/sales-trend",
                          "GET /analytics/top-customers", "GET /analytics/gst-summary"],
            "sync": ["GET /sync/status", "POST /sync/trigger"],
            "bulk": ["POST /bulk/import", "GET /bulk/status/{job_id}", "GET /bulk/jobs"],
            "export": ["GET /export-report", "GET /download/{filename}"],
            "import": ["POST /smart-import"],
            "logs": ["GET /export-history", "GET /import-history"],
            "settings": ["PUT /settings/tally-url", "GET /settings"]
        }
    }


# ─────────────────────────────────────────────
# STATIC FILES & ROOT
# ─────────────────────────────────────────────
if os.path.exists(FRONTEND_DIR):
    app.mount("/ui", StaticFiles(directory=FRONTEND_DIR, html=True), name="ui")

@app.get("/", include_in_schema=False)
def redirect_to_ui():
    return RedirectResponse(url="/ui/index.html")
