"""
Smart Tally — Tally XML Builder (Write Operations)
===================================================
Generates TallyPrime-compliant XML payloads for master data creation.
These are IMPORT payloads (write to Tally), not EXPORT payloads (read from Tally).

All functions return raw XML strings ready to be POSTed to localhost:9000.

Supported operations
--------------------
* build_ledger_xml()      – Create / alter a Ledger master
* build_stock_item_xml()  – Create / alter a Stock Item master
* parse_tally_write_response() – Parse Tally's IMPORTRESULT into a clean dict
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# INTERNAL HELPERS
# ---------------------------------------------------------------------------

def _xml_escape(value: str) -> str:
    """Escape characters that are illegal inside Tally XML text nodes."""
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _tally_amount(value: float) -> str:
    """
    Format a Python float into Tally's preferred amount string.
    Tally uses positive values for Cr (liability/income) and negative for Dr (asset/expense).
    We store the raw numeric value here — the caller decides the sign convention.
    """
    return f"{value:.2f}"


# ---------------------------------------------------------------------------
# LEDGER CREATION
# ---------------------------------------------------------------------------

def build_ledger_xml(
    company_name: str,
    ledger_name: str,
    parent_group: str,
    opening_balance: float = 0.0,
    opening_balance_type: str = "Dr",   # "Dr" or "Cr"
    narration: str = "",
) -> str:
    """
    Generate a TallyPrime-compliant XML payload to CREATE a Ledger master.

    Parameters
    ----------
    company_name : str
        Active company name as it appears in Tally (used in SVCURRENTCOMPANY).
    ledger_name : str
        The full name of the new ledger (e.g., "Travel Expenses").
    parent_group : str
        The parent accounting group (e.g., "Indirect Expenses", "Sundry Debtors").
    opening_balance : float
        Opening balance in INR. Defaults to 0.
    opening_balance_type : str
        "Dr" for debit-nature (assets/expenses) or "Cr" for credit-nature
        (liabilities/income). Tally internally negates Cr balances.
    narration : str
        Optional remarks to store on the master record.

    Returns
    -------
    str
        Well-formed XML string ready for HTTP POST to Tally's port 9000.

    Notes
    -----
    Tally's import format for Masters uses REQUESTDESC > REPORTNAME = "All Masters".
    The LEDGER element uses the NAME attribute for the record key and ACTION="Create"
    to signal a new-record insert (vs "Alter" for updates).

    Tally sign convention for OPENINGBALANCE
    -----------------------------------------
    In Tally's internal XML:
    * A positive value stored in OPENINGBALANCE means a **Credit** balance.
    * A negative value means a **Debit** balance.
    For simplicity and UI clarity, we accept a sign-agnostic float + type string,
    then negate if the type is "Dr" so the value stored in XML is always the
    TallyPrime-expected sign.
    """
    safe_name    = _xml_escape(ledger_name)
    safe_parent  = _xml_escape(parent_group)
    safe_company = _xml_escape(company_name)
    safe_narr    = _xml_escape(narration or f"Created via Smart Tally CFO on {datetime.now().strftime('%d %b %Y')}")

    # Tally sign convention: positive XML value = Cr balance
    # So for a Dr (asset/expense) opening balance we store a negative value.
    tally_balance = opening_balance if opening_balance_type.upper() == "CR" else -opening_balance
    balance_str   = _tally_amount(tally_balance)

    xml = f"""<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Import Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>All Masters</REPORTNAME>
        <STATICVARIABLES>
          <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <LEDGER NAME="{safe_name}" ACTION="Create">
            <NAME>{safe_name}</NAME>
            <PARENT>{safe_parent}</PARENT>
            <OPENINGBALANCE>{balance_str}</OPENINGBALANCE>
            <NARRATION>{safe_narr}</NARRATION>
          </LEDGER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>"""

    logger.debug(f"[xml_builder] Built ledger XML for: {ledger_name} under {parent_group}")
    return xml


# ---------------------------------------------------------------------------
# STOCK ITEM CREATION
# ---------------------------------------------------------------------------

def build_stock_item_xml(
    company_name: str,
    item_name: str,
    parent_group: str,
    base_units: str = "Nos",
    opening_qty: float = 0.0,
    opening_rate: float = 0.0,
    gst_applicable: str = "Applicable",
    gst_rate: float = 0.0,
) -> str:
    """
    Generate a TallyPrime-compliant XML payload to CREATE a Stock Item master.

    Parameters
    ----------
    company_name : str
        Active company name as it appears in TallyPrime.
    item_name : str
        Name of the new stock item (e.g., "Office Chair Pro").
    parent_group : str
        Parent stock group (e.g., "Furniture", "Electronics"). Use "Primary"
        if no group hierarchy is required.
    base_units : str
        Unit of measurement symbol as defined in Tally (e.g., "Nos", "Kgs", "Box").
        The unit MUST already exist in Tally's Unit masters, or the import will fail.
        Defaults to "Nos".
    opening_qty : float
        Opening stock quantity in base units. Defaults to 0.
    opening_rate : float
        Rate per unit in INR for the opening stock valuation. Defaults to 0.
    gst_applicable : str
        "Applicable" or "Not Applicable". Defaults to "Applicable".
    gst_rate : float
        GST rate percentage (e.g., 18.0 for 18%). Defaults to 0.

    Returns
    -------
    str
        Well-formed XML string ready for HTTP POST to Tally's port 9000.

    Notes
    -----
    Tally calculates OPENINGVALUE as qty × rate. We compute and include it
    explicitly to avoid rounding discrepancies.

    The BATCHALLOCATIONS.LIST block is required for Tally to accept opening
    stock quantities. Without it, Tally ignores the OPENINGBALANCE fields.
    """
    safe_name    = _xml_escape(item_name)
    safe_parent  = _xml_escape(parent_group)
    safe_company = _xml_escape(company_name)
    safe_units   = _xml_escape(base_units)

    opening_value = opening_qty * opening_rate
    qty_str   = _tally_amount(opening_qty)
    rate_str  = _tally_amount(opening_rate)
    value_str = _tally_amount(opening_value)

    # Opening balance batch block — required for Tally to register opening stock
    batch_block = ""
    if opening_qty > 0:
        batch_block = f"""
            <BATCHALLOCATIONS.LIST>
              <GODOWNNAME>Main Location</GODOWNNAME>
              <BATCHNAME>Primary Batch</BATCHNAME>
              <AMOUNT>{value_str}</AMOUNT>
              <ACTUALQTY>{qty_str} {safe_units}</ACTUALQTY>
              <BILLEDQTY>{qty_str} {safe_units}</BILLEDQTY>
            </BATCHALLOCATIONS.LIST>"""

    # GST rate detail block
    gst_block = ""
    if gst_rate > 0:
        gst_block = f"""
            <GSTDETAILS.LIST>
              <APPLICABLEFROM>20230401</APPLICABLEFROM>
              <TAXABILITY>Taxable</TAXABILITY>
              <INTEGRATEDTAX>{gst_rate:.2f}</INTEGRATEDTAX>
              <CENTRALTAX>{gst_rate / 2:.2f}</CENTRALTAX>
              <STATECESSIONTAX>{gst_rate / 2:.2f}</STATECESSIONTAX>
              <CESS>0.00</CESS>
            </GSTDETAILS.LIST>"""

    xml = f"""<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Import Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>All Masters</REPORTNAME>
        <STATICVARIABLES>
          <SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY>
        </STATICVARIABLES>
      </REQUESTDESC>
      <REQUESTDATA>
        <TALLYMESSAGE xmlns:UDF="TallyUDF">
          <STOCKITEM NAME="{safe_name}" ACTION="Create">
            <NAME>{safe_name}</NAME>
            <PARENT>{safe_parent}</PARENT>
            <BASEUNITS>{safe_units}</BASEUNITS>
            <GSTAPPLICABLE>@@{gst_applicable}</GSTAPPLICABLE>
            <OPENINGBALANCE>{qty_str} {safe_units}</OPENINGBALANCE>
            <OPENINGRATE>{rate_str}/{safe_units}</OPENINGRATE>
            <OPENINGVALUE>{value_str}</OPENINGVALUE>
            {gst_block}
            {batch_block}
          </STOCKITEM>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>"""

    logger.debug(f"[xml_builder] Built stock item XML for: {item_name} under {parent_group}")
    return xml


# ---------------------------------------------------------------------------
# RESPONSE PARSER
# ---------------------------------------------------------------------------

def parse_tally_write_response(response_xml: str) -> dict:
    """
    Parse Tally's IMPORTRESULT XML into a clean, structured dictionary.

    Tally returns one of three shapes on a write operation:

    SUCCESS
    -------
    <ENVELOPE>
      <HEADER><STATUS>1</STATUS></HEADER>
      <BODY><DATA>
        <IMPORTRESULT>
          <CREATED>1</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED>
          <ERRORS>0</ERRORS>
        </IMPORTRESULT>
      </DATA></BODY>
    </ENVELOPE>

    FAILURE (record already exists or validation error)
    ---------------------------------------------------
    <ENVELOPE>
      <HEADER><STATUS>0</STATUS></HEADER>
      <BODY><DATA>
        <IMPORTRESULT>
          <CREATED>0</CREATED><ERRORS>1</ERRORS>
          <LINEERROR>Ledger 'X' already exists!</LINEERROR>
        </IMPORTRESULT>
      </DATA></BODY>
    </ENVELOPE>

    Returns
    -------
    dict with keys:
      status     : "success" | "failed" | "duplicate" | "altered"
      created    : int
      altered    : int
      errors     : int
      error_msg  : str or None
      is_duplicate : bool
      raw_xml    : str (first 400 chars for logging)
    """
    result = {
        "status":       "failed",
        "created":      0,
        "altered":      0,
        "deleted":      0,
        "errors":       1,
        "error_msg":    None,
        "is_duplicate": False,
        "raw_xml":      response_xml[:400] if response_xml else "",
    }

    if not response_xml or not response_xml.strip():
        result["error_msg"] = "Empty response from Tally."
        return result

    try:
        root = ET.fromstring(response_xml.strip())
    except ET.ParseError as e:
        logger.error(f"[xml_builder] Failed to parse Tally response XML: {e}")
        result["error_msg"] = f"Invalid XML response from Tally: {e}"
        return result

    def _find_text(tag: str) -> str:
        """Recursively search for a tag and return its text, case-insensitive."""
        for elem in root.iter():
            clean = elem.tag.split("}")[-1].upper()
            if clean == tag.upper() and elem.text:
                return elem.text.strip()
        return ""

    # Extract primary counters
    result["created"] = int(_find_text("CREATED") or 0)
    result["altered"] = int(_find_text("ALTERED") or 0)
    result["deleted"] = int(_find_text("DELETED") or 0)
    result["errors"]  = int(_find_text("ERRORS")  or 0)

    # Extract error line (Tally puts errors in LINEERROR or INTERNALERROR)
    line_error = _find_text("LINEERROR") or _find_text("INTERNALERROR")
    if line_error:
        result["error_msg"] = line_error

    # Duplicate detection — Tally uses various phrases
    dup_phrases = ["already exists", "duplicate", "exists already", "already created"]
    if line_error and any(p in line_error.lower() for p in dup_phrases):
        result["is_duplicate"] = True
        result["status"] = "duplicate"
        return result

    # Determine final status
    if result["created"] >= 1:
        result["status"] = "success"
        result["errors"] = 0
        result["error_msg"] = None
    elif result["altered"] >= 1:
        result["status"] = "altered"
        result["errors"] = 0
        result["error_msg"] = None
    elif result["errors"] >= 1 or result["created"] == 0:
        result["status"] = "failed"
    else:
        # STATUS tag check as fallback
        status_val = _find_text("STATUS")
        if status_val == "1":
            result["status"] = "success"
            result["errors"] = 0
        else:
            result["status"] = "failed"

    return result


# ---------------------------------------------------------------------------
# CONVENIENCE: HUMAN-FRIENDLY RESULT MESSAGE
# ---------------------------------------------------------------------------

def format_write_result_message(result: dict, entity_type: str, entity_name: str) -> dict:
    """
    Convert a parsed write result into a user-facing message and alert level.

    Parameters
    ----------
    result      : dict from parse_tally_write_response()
    entity_type : "Ledger" | "Stock Item"
    entity_name : The name that was created/attempted

    Returns
    -------
    dict with keys: status, level ("success"|"warning"|"error"), message, icon
    """
    status = result["status"]

    if status == "success":
        return {
            "status":  "success",
            "level":   "success",
            "icon":    "✅",
            "message": f"{entity_type} **'{entity_name}'** has been created successfully in TallyPrime.",
        }
    elif status == "altered":
        return {
            "status":  "altered",
            "level":   "info",
            "icon":    "🔄",
            "message": f"{entity_type} **'{entity_name}'** already existed and has been updated.",
        }
    elif status == "duplicate":
        return {
            "status":  "duplicate",
            "level":   "warning",
            "icon":    "⚠️",
            "message": (
                f"{entity_type} **'{entity_name}'** already exists in Tally. "
                f"No changes were made.\n\n"
                f"*Tally says:* {result['error_msg'] or 'Duplicate record.'}"
            ),
        }
    else:
        err = result.get("error_msg") or "Unknown error from Tally."
        return {
            "status":  "failed",
            "level":   "error",
            "icon":    "✗",
            "message": (
                f"Failed to create {entity_type} **'{entity_name}'**.\n\n"
                f"*Error:* {err}"
            ),
        }
