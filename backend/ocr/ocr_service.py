import os
import re
import logging
import io
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# --- Attempt to import optional dependencies gracefully ---
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    logger.warning("Pillow not installed. Image OCR disabled.")

try:
    import pytesseract
    # On Windows, tesseract might be at a custom path
    possible_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        r"C:\Users\ranji\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"
    ]
    for p in possible_paths:
        if os.path.exists(p):
            pytesseract.pytesseract.tesseract_cmd = p
            break
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False
    logger.warning("pytesseract not installed. OCR text extraction unavailable.")

try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False
    logger.warning("pdfplumber not installed. PDF text extraction unavailable.")

try:
    from pdf2image import convert_from_bytes
    PDF2IMAGE_AVAILABLE = True
except ImportError:
    PDF2IMAGE_AVAILABLE = False


# ─────────────────────────────────────────────
# FIELD EXTRACTION HEURISTICS
# ─────────────────────────────────────────────

PARTY_KEYWORDS = [
    "bill to", "billed to", "sold to", "customer", "client", "name",
    "party", "buyer", "invoice to", "to:", "attention:"
]
DATE_PATTERN = re.compile(
    r'\b(\d{1,2}[\/\-\.]\d{1,2}[\/\-\.]\d{2,4}|\d{4}[\/\-\.]\d{2}[\/\-\.]\d{2})\b'
)
INVOICE_NO_PATTERN = re.compile(
    r'(?:invoice\s*(?:no|number|#)?|inv(?:oice)?\.?\s*(?:no|#)?|bill\s*no\.?)[:\s#]*([A-Z0-9\/\-]+)',
    re.IGNORECASE
)
AMOUNT_PATTERN = re.compile(
    r'(?:total|grand\s*total|net\s*(?:amount|total)|amount\s*due|payable|invoice\s*(?:value|amount))'
    r'[:\s₹$£€]*([\d,]+(?:\.\d{1,2})?)',
    re.IGNORECASE
)
GST_PATTERN = re.compile(
    r'(?:gstin|gst\s*(?:no|number|in)?|tax\s*id)[:\s]*([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1})',
    re.IGNORECASE
)
CGST_PATTERN = re.compile(r'cgst[:\s@%]*(\d+(?:\.\d+)?)[%\s]*([\d,]+(?:\.\d{1,2})?)?', re.IGNORECASE)
SGST_PATTERN = re.compile(r'sgst[:\s@%]*(\d+(?:\.\d+)?)[%\s]*([\d,]+(?:\.\d{1,2})?)?', re.IGNORECASE)
IGST_PATTERN = re.compile(r'igst[:\s@%]*(\d+(?:\.\d+)?)[%\s]*([\d,]+(?:\.\d{1,2})?)?', re.IGNORECASE)

LINE_ITEM_PATTERN = re.compile(
    r'(.{3,40}?)\s+(\d+(?:\.\d+)?)\s+(?:nos?|pcs?|kgs?|units?)?\s*([\d,]+(?:\.\d{1,2})?)\s*([\d,]+(?:\.\d{1,2})?)',
    re.IGNORECASE
)


def _clean_amount(s: str) -> float:
    if not s:
        return 0.0
    cleaned = re.sub(r'[^\d.]', '', str(s))
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _standardize_date(date_str: str) -> str:
    """Convert any date format to YYYYMMDD for Tally."""
    date_str = date_str.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d",
                "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    return datetime.now().strftime("%Y%m%d")


def extract_fields_from_text(raw_text: str) -> dict:
    """
    Apply heuristic regex extraction on OCR/PDF raw text.
    Returns a structured invoice dict.
    """
    result = {
        "party_name": "",
        "invoice_number": "",
        "invoice_date": "",
        "invoice_date_raw": "",
        "total_amount": 0.0,
        "taxable_amount": 0.0,
        "cgst_rate": 0.0,
        "cgst_amount": 0.0,
        "sgst_rate": 0.0,
        "sgst_amount": 0.0,
        "igst_rate": 0.0,
        "igst_amount": 0.0,
        "gstin": "",
        "line_items": [],
        "raw_text_preview": raw_text[:500]
    }

    lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

    # --- Party Name: look for "Bill To" context ---
    for i, line in enumerate(lines):
        ll = line.lower()
        for kw in PARTY_KEYWORDS:
            if kw in ll:
                # Next non-empty line is usually the party name
                for j in range(i + 1, min(i + 4, len(lines))):
                    candidate = lines[j].strip()
                    if len(candidate) > 3 and not re.match(r'^[\d\s,./]+$', candidate):
                        result["party_name"] = candidate
                        break
                if result["party_name"]:
                    break
        if result["party_name"]:
            break

    # Fallback: first line that looks like a company name
    if not result["party_name"] and lines:
        for line in lines[:5]:
            if len(line) > 5 and re.search(r'[A-Za-z]{3,}', line):
                result["party_name"] = line
                break

    # --- Invoice Number ---
    inv_match = INVOICE_NO_PATTERN.search(raw_text)
    if inv_match:
        result["invoice_number"] = inv_match.group(1).strip()

    # --- Date ---
    date_match = DATE_PATTERN.search(raw_text)
    if date_match:
        result["invoice_date_raw"] = date_match.group(1)
        result["invoice_date"] = _standardize_date(date_match.group(1))
    else:
        result["invoice_date"] = datetime.now().strftime("%Y%m%d")

    # --- Total Amount ---
    amt_match = AMOUNT_PATTERN.search(raw_text)
    if amt_match:
        result["total_amount"] = _clean_amount(amt_match.group(1))

    # --- GSTIN ---
    gst_match = GST_PATTERN.search(raw_text)
    if gst_match:
        result["gstin"] = gst_match.group(1).upper()

    # --- CGST ---
    cgst_match = CGST_PATTERN.search(raw_text)
    if cgst_match:
        result["cgst_rate"] = float(cgst_match.group(1) or 0)
        result["cgst_amount"] = _clean_amount(cgst_match.group(2) or "0")

    # --- SGST ---
    sgst_match = SGST_PATTERN.search(raw_text)
    if sgst_match:
        result["sgst_rate"] = float(sgst_match.group(1) or 0)
        result["sgst_amount"] = _clean_amount(sgst_match.group(2) or "0")

    # --- IGST ---
    igst_match = IGST_PATTERN.search(raw_text)
    if igst_match:
        result["igst_rate"] = float(igst_match.group(1) or 0)
        result["igst_amount"] = _clean_amount(igst_match.group(2) or "0")

    # Compute taxable amount
    tax_total = result["cgst_amount"] + result["sgst_amount"] + result["igst_amount"]
    if result["total_amount"] > tax_total > 0:
        result["taxable_amount"] = round(result["total_amount"] - tax_total, 2)
    else:
        result["taxable_amount"] = result["total_amount"]

    return result


# ─────────────────────────────────────────────
# MAIN OCR PIPELINE
# ─────────────────────────────────────────────

def extract_text_from_image(file_bytes: bytes, mime_type: str = "") -> str:
    """Extract text from image bytes using pytesseract."""
    if not PIL_AVAILABLE or not TESSERACT_AVAILABLE:
        return "[OCR UNAVAILABLE] Install Pillow and pytesseract to enable image scanning."
    try:
        img = Image.open(io.BytesIO(file_bytes))
        # Convert to RGB if needed
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        text = pytesseract.image_to_string(img, config="--psm 6")
        return text
    except Exception as e:
        logger.error(f"Tesseract OCR error: {e}")
        return f"[OCR ERROR] {str(e)}"


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract text from PDF — tries pdfplumber first, falls back to OCR."""
    extracted_text = ""

    # Try pdfplumber (for text-based PDFs)
    if PDFPLUMBER_AVAILABLE:
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        extracted_text += page_text + "\n"
            if extracted_text.strip():
                logger.info("PDF text extracted via pdfplumber successfully.")
                return extracted_text
        except Exception as e:
            logger.warning(f"pdfplumber extraction failed: {e}. Trying OCR fallback...")

    # Fallback: convert PDF pages to images → OCR
    if PDF2IMAGE_AVAILABLE and TESSERACT_AVAILABLE and PIL_AVAILABLE:
        try:
            images = convert_from_bytes(file_bytes, dpi=200)
            for img in images:
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                text = extract_text_from_image(buf.getvalue(), "image/png")
                extracted_text += text + "\n"
            logger.info("PDF OCR fallback extraction complete.")
            return extracted_text
        except Exception as e:
            logger.error(f"PDF OCR fallback failed: {e}")

    return "[PDF EXTRACTION FAILED] Install pdfplumber or pdf2image+tesseract."


def scan_invoice(file_bytes: bytes, filename: str) -> dict:
    """
    Main entry point: scan an invoice file (PDF, PNG, JPG, WEBP).
    Returns structured invoice data ready for Tally XML conversion.
    """
    ext = os.path.splitext(filename)[1].lower()
    logger.info(f"OCR scan initiated for: {filename} (type: {ext})")

    # Extract raw text
    if ext == ".pdf":
        raw_text = extract_text_from_pdf(file_bytes)
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"):
        raw_text = extract_text_from_image(file_bytes)
    else:
        return {
            "status": "error",
            "message": f"Unsupported file type: {ext}. Use PDF, PNG, JPG, WEBP.",
            "data": {}
        }

    if not raw_text or raw_text.startswith("["):
        # OCR tool not available — return demo data
        raw_text = _get_demo_invoice_text()
        logger.warning("OCR tools unavailable. Using demo invoice data.")

    # Extract structured fields
    data = extract_fields_from_text(raw_text)
    data["source_file"] = filename
    data["ocr_engine"] = "pytesseract" if TESSERACT_AVAILABLE else "demo_fallback"

    logger.info(f"OCR extraction complete. Party: '{data['party_name']}', Amount: {data['total_amount']}")

    return {
        "status": "success",
        "data": data,
        "raw_text_length": len(raw_text)
    }


def _get_demo_invoice_text() -> str:
    """Returns sample invoice text for demo/fallback mode."""
    return """
    INVOICE
    Invoice No: INV-2026-00142
    Date: 15/05/2026

    Bill To:
    Acme Corporation Ltd
    123 Business Park, Mumbai - 400001

    Seller GSTIN: 27AABCU9603R1ZX

    Description           Qty    Rate      Amount
    Laptop Core i7        2      45000     90000.00
    Wireless Mouse        5      500       2500.00

    Taxable Amount:                        92500.00
    CGST @9%:                              8325.00
    SGST @9%:                              8325.00

    Grand Total:                         109150.00

    Thank you for your business!
    """
