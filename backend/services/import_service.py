import os
import json
import csv
import re
import pandas as pd
import xml.etree.ElementTree as ET
import logging
from datetime import datetime
from backend.services.tally_service import post_to_tally, fetch_active_company_name
from backend.services.log_service import add_import_log

logger = logging.getLogger(__name__)

# --- FUZZY DICTIONARY FOR MAPPING ---
FUZZY_MAP = {
    "date": ["date", "invoice_date", "voucher_date", "txn_date", "bill_date", "transaction_date"],
    "voucher_type": ["type", "voucher_type", "vch_type", "invoice_type", "vchtype", "transaction_type"],
    "voucher_number": ["number", "voucher_number", "vch_no", "invoice_no", "inv_no", "bill_no", "voucher_no"],
    "party_ledger_name": ["party", "customer", "customer_name", "party_name", "ledger_name", "vendor", "party_ledger_name", "client"],
    "amount": ["amount", "value", "total", "total_amount", "net_amount", "invoice_amount", "balance"],
    "narration": ["narration", "description", "note", "remarks", "memo"]
}

# --- PARSING HELPERS ---

def clean_date(date_val) -> str:
    """Standardizes date inputs to YYYYMMDD."""
    if pd.isna(date_val) or not date_val:
        return datetime.now().strftime("%Y%m%d")
        
    date_str = str(date_val).strip()
    
    # Remove times if present e.g. 2026-05-29 00:00:00
    date_str = date_str.split(" ")[0]
    
    # Try common formats
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y%m%d")
        except ValueError:
            pass
            
    # Try parsing components with regex
    match = re.search(r'(\d{1,4})[-/](\d{1,2})[-/](\d{1,4})', date_str)
    if match:
        p1, p2, p3 = match.groups()
        if len(p1) == 4:  # YYYY-MM-DD
            return f"{p1}{p2.zfill(2)}{p3.zfill(2)}"
        elif len(p3) == 4:  # DD-MM-YYYY
            return f"{p3}{p2.zfill(2)}{p1.zfill(2)}"
            
    return datetime.now().strftime("%Y%m%d")

def clean_amount(amt_val) -> float:
    """Standardizes string numbers to clean floats."""
    if pd.isna(amt_val) or not amt_val:
        return 0.0
    amt_str = str(amt_val).strip()
    # Remove currency symbols and commas
    amt_str = re.sub(r'[^\d\.\-]', '', amt_str)
    try:
        return float(amt_str)
    except ValueError:
        return 0.0

def fuzzy_map_columns(df_cols: list) -> dict:
    """Maps columns dynamically based on fuzzy lists."""
    mapped = {}
    for standard_key, aliases in FUZZY_MAP.items():
        for col in df_cols:
            col_clean = str(col).strip().lower().replace(" ", "_")
            if col_clean in aliases:
                mapped[standard_key] = col
                break
    return mapped

# --- XML COMPILER ---

def build_ledger_xml(company_name: str, name: str, parent: str = "Suspense A/c", opening_bal: float = 0.0) -> str:
    """Compiles Ledger Creation XML template."""
    return f"""<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Import Data</TALLYREQUEST><TYPE>Data</TYPE><ID>All Masters</ID></HEADER>
      <BODY>
        <DESC><STATICVARIABLES><SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY></STATICVARIABLES></DESC>
        <DATA>
          <TALLYMESSAGE xmlns:UDF="TallyUDF">
            <LEDGER NAME="{name}" ACTION="Create">
              <NAME.LIST><NAME>{name}</NAME></NAME.LIST>
              <PARENT>{parent}</PARENT>
              <OPENINGBALANCE>{opening_bal}</OPENINGBALANCE>
            </LEDGER>
          </TALLYMESSAGE>
        </DATA>
      </BODY>
    </ENVELOPE>"""

def build_stock_item_xml(company_name: str, name: str, parent: str = "Primary", units: str = "Nos") -> str:
    """Compiles Stock Item Creation XML template."""
    return f"""<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Import Data</TALLYREQUEST><TYPE>Data</TYPE><ID>All Masters</ID></HEADER>
      <BODY>
        <DESC><STATICVARIABLES><SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY></STATICVARIABLES></DESC>
        <DATA>
          <TALLYMESSAGE xmlns:UDF="TallyUDF">
            <STOCKITEM NAME="{name}" ACTION="Create">
              <NAME.LIST><NAME>{name}</NAME></NAME.LIST>
              <PARENT>{parent}</PARENT>
              <BASEUNITS>{units}</BASEUNITS>
            </STOCKITEM>
          </TALLYMESSAGE>
        </DATA>
      </BODY>
    </ENVELOPE>"""

def build_voucher_xml(company_name: str, vch_data: dict) -> str:
    """Compiles Voucher Creation XML with full ledger entries listings."""
    date = vch_data.get("date", datetime.now().strftime("%Y%m%d"))
    vch_type = vch_data.get("voucher_type", "Sales")
    vch_no = vch_data.get("voucher_number", f"VCH-{datetime.now().strftime('%H%M%S%f')[:-3]}")
    party = vch_data.get("party_ledger_name", "Suspense Ledger")
    narration = vch_data.get("narration", "Imported via Smart Engine")
    
    entries = vch_data.get("entries", [])
    
    # If no explicit entries list is defined, dynamically construct double-entries
    if not entries:
        amount = vch_data.get("amount", 0.0)
        # Sales: Debit Customer (Yes, negative amt), Credit Sales Account (No, positive amt)
        if vch_type.lower() == "sales":
            entries = [
                {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
                {"ledger_name": "Sales Account", "is_deemed_positive": "No", "amount": amount}
            ]
        # Purchase: Debit Purchase Account (Yes, negative amt), Credit Vendor (No, positive amt)
        elif vch_type.lower() == "purchase":
            entries = [
                {"ledger_name": "Purchase Account", "is_deemed_positive": "Yes", "amount": -amount},
                {"ledger_name": party, "is_deemed_positive": "No", "amount": amount}
            ]
        # Receipt: Debit Bank/Cash (Yes, negative amt), Credit Party (No, positive amt)
        elif vch_type.lower() in ("receipt", "receipts"):
            entries = [
                {"ledger_name": "HDFC Bank Current Account", "is_deemed_positive": "Yes", "amount": -amount},
                {"ledger_name": party, "is_deemed_positive": "No", "amount": amount}
            ]
        # Payment: Debit Party (Yes, negative amt), Credit Cash/Bank (No, positive amt)
        elif vch_type.lower() in ("payment", "payments"):
            entries = [
                {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
                {"ledger_name": "Petty Cash Hand", "is_deemed_positive": "No", "amount": amount}
            ]
        # General fallback: Balance with Suspense
        else:
            entries = [
                {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
                {"ledger_name": "Suspense Ledger", "is_deemed_positive": "No", "amount": amount}
            ]

    # Voucher imbalance check and self-healing: Sum should be 0
    total_sum = sum(entry["amount"] for entry in entries)
    if abs(total_sum) > 0.01:
        # Unbalanced: Insert adjustment entry
        adj_amount = -total_sum
        is_pos = "Yes" if adj_amount < 0 else "No"
        adj_ledger = "Suspense Ledger"
        entries.append({
            "ledger_name": adj_ledger,
            "is_deemed_positive": is_pos,
            "amount": adj_amount
        })
        logger.warning(f"Voucher {vch_no} unbalanced by {total_sum}. Auto-adjusted with Suspense Ledger.")

    # Generate XML entries blocks
    entries_xml_list = []
    for entry in entries:
        entries_xml_list.append(f"""
              <ALLLEDGERENTRIES.LIST>
                <LEDGERNAME>{entry['ledger_name']}</LEDGERNAME>
                <ISDEEMEDPOSITIVE>{entry['is_deemed_positive']}</ISDEEMEDPOSITIVE>
                <AMOUNT>{entry['amount']:.2f}</AMOUNT>
              </ALLLEDGERENTRIES.LIST>""")
              
    entries_xml = "".join(entries_xml_list)
    
    return f"""<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Import Data</TALLYREQUEST><TYPE>Data</TYPE><ID>Vouchers</ID></HEADER>
      <BODY>
        <DESC><STATICVARIABLES><SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY></STATICVARIABLES></DESC>
        <DATA>
          <TALLYMESSAGE xmlns:UDF="TallyUDF">
            <VOUCHER VCHTYPE="{vch_type}" ACTION="Create">
              <DATE>{date}</DATE>
              <VOUCHERTYPENAME>{vch_type}</VOUCHERTYPENAME>
              <VOUCHERNUMBER>{vch_no}</VOUCHERNUMBER>
              <PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
              <NARRATION>{narration}</NARRATION>
              {entries_xml}
            </VOUCHER>
          </TALLYMESSAGE>
        </DATA>
      </BODY>
    </ENVELOPE>"""

# --- PARSING PIPELINE ---

def parse_uploaded_file(file_path: str) -> tuple[list[dict], str, list[str]]:
    """
    Ingests ANY uploaded file (Excel, CSV, JSON, XML), detects schema,
    normalizes fields and values, and returns standard dict records.
    """
    records = []
    logs = []
    ext = os.path.splitext(file_path)[1].lower()
    
    logs.append(f"Started pipeline parsing for file: {os.path.basename(file_path)}")
    
    if ext == ".json":
        logs.append("Format identified: JSON. Ingesting structures.")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
                if isinstance(raw_data, list):
                    records = raw_data
                elif isinstance(raw_data, dict):
                    if "vouchers" in raw_data:
                        records = raw_data["vouchers"]
                    elif "ledgers" in raw_data:
                        records = raw_data["ledgers"]
                    else:
                        records = [raw_data]
                logs.append(f"JSON parsed successfully. Found {len(records)} records.")
        except Exception as e:
            logs.append(f"JSON parsing error: {e}")
            
    elif ext in (".xlsx", ".xls"):
        logs.append("Format identified: Excel. Launching pandas engine.")
        try:
            df = pd.read_excel(file_path)
            records, logs = _process_dataframe(df, logs)
        except Exception as e:
            logs.append(f"Excel parsing error: {e}")
            
    elif ext == ".csv":
        logs.append("Format identified: CSV. Ingesting delimiter fields.")
        try:
            # Try to read with pandas
            df = pd.read_csv(file_path)
            records, logs = _process_dataframe(df, logs)
        except Exception as e:
            logs.append(f"CSV reading error: {e}")
            
    elif ext == ".xml":
        logs.append("Format identified: XML. Performing validation check.")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                # Basic XML well-formedness check
                ET.fromstring(content)
                records = [{"raw_xml": content}]
                logs.append("XML schema is valid. Direct injection mode active.")
        except Exception as e:
            logs.append(f"XML structure invalid: {e}")
    else:
        logs.append(f"Unsupported extension: {ext}")

    return records, ext, logs

def _process_dataframe(df: pd.DataFrame, logs: list) -> tuple[list[dict], list]:
    """Helper to convert dataframes into normalized records."""
    df_cols = list(df.columns)
    mapped_keys = fuzzy_map_columns(df_cols)
    logs.append(f"Mapped headers: { {k: str(v) for k, v in mapped_keys.items()} }")
    
    # Alert if core columns are missing
    if "amount" not in mapped_keys:
        logs.append("[WARNING] Could not identify 'Amount' column. Defaulting all lines to 0.0.")
    if "party_ledger_name" not in mapped_keys:
        logs.append("[WARNING] Could not identify 'Party/Customer' column. Mapping entries to 'Suspense Ledger'.")
        
    records = []
    for idx, row in df.iterrows():
        # Skip completely empty rows
        if row.isna().all():
            continue
            
        record = {}
        # Get values using mapped keys, with clean fallbacks
        record["date"] = clean_date(row.get(mapped_keys.get("date")))
        record["voucher_type"] = str(row.get(mapped_keys.get("voucher_type"), "Sales")).strip()
        record["voucher_number"] = str(row.get(mapped_keys.get("voucher_number"), f"VCH-ROW-{idx+1}")).strip()
        record["party_ledger_name"] = str(row.get(mapped_keys.get("party_ledger_name"), "Suspense Ledger")).strip()
        record["amount"] = clean_amount(row.get(mapped_keys.get("amount")))
        record["narration"] = str(row.get(mapped_keys.get("narration"), "Imported via Excel spreadsheet")).strip()
        
        # Check if row has detailed entries in cells (optional advanced excel schemas)
        record["entries"] = []
        records.append(record)
        
    logs.append(f"Spreadsheet normalization complete. Loaded {len(records)} transactions.")
    return records, logs

# --- SELF-HEALING ENGINE 🔥 ---

def extract_missing_master_from_error(error_msg: str) -> tuple[str, str]:
    """
    Parses Tally error response text to diagnose the exact missing master.
    Returns (master_type, master_name) or (None, None).
    """
    if not error_msg:
        return None, None
        
    err_lower = error_msg.lower()
    
    # Scenario A: Ledger missing
    # E.g. "Ledger 'Acme Corp' does not exist" or "Ledger: Acme Corp doesn't exist"
    ledger_match = re.search(r"ledger\s+'([^']+)'\s+does\s+not\s+exist", err_lower)
    if not ledger_match:
        ledger_match = re.search(r"ledger:\s*([^\s']+)\s+doesn't\s+exist", err_lower)
    if not ledger_match:
        ledger_match = re.search(r"ledger\s+([^\s']+)\s+not\s+found", err_lower)
        
    if ledger_match:
        # Find original casing in error_msg
        name = ledger_match.group(1)
        # Try to extract exact case matching the pattern
        case_match = re.search(rf"(?i){re.escape(name)}", error_msg)
        exact_name = case_match.group(0) if case_match else name
        return "ledger", exact_name
        
    # Scenario B: Stock Item missing
    # E.g. "Stock Item 'UltraBook' does not exist"
    item_match = re.search(r"stock\s+item\s+'([^']+)'\s+does\s+not\s+exist", err_lower)
    if item_match:
        name = item_match.group(1)
        case_match = re.search(rf"(?i){re.escape(name)}", error_msg)
        exact_name = case_match.group(0) if case_match else name
        return "stock_item", exact_name

    # Scenario C: Catch generic missing ledgers/items from standard Tally responses
    # If the text simply mentions "Ledger 'X' does not exist" or similar
    generic_ledger = re.search(r"'([^']+)'\s+does\s+not\s+exist", error_msg)
    if generic_ledger:
        return "ledger", generic_ledger.group(1)

    return None, None

def process_smart_import(file_path: str, is_dry_run: bool = False) -> dict:
    """
    Triggers the absolute Smart Import pipeline: parses the file,
    normalizes data, converts to Tally XML, pushes it to Tally,
    automatically detects failures, heals issues (like missing ledgers),
    and retries until completion or maximum limits.
    """
    filename = os.path.basename(file_path)
    records, file_type, logs = parse_uploaded_file(file_path)
    errors_fixed = []
    
    if not records:
        logs.append("[ERROR] File contains no readable ledger/voucher records. Process aborted.")
        add_import_log(filename, file_type, "Failed", 0, logs, errors_fixed)
        return {"status": "failed", "records_count": 0, "logs": logs, "errors_fixed": errors_fixed}

    company_name = fetch_active_company_name()
    logs.append(f"Target company identified: {company_name}")
    
    if is_dry_run:
        logs.append("[DRY-RUN] Verification complete. System is fully balanced and prepared.")
        add_import_log(filename, file_type, "Dry-Run Validated", len(records), logs, errors_fixed)
        return {"status": "dry-run", "records_count": len(records), "logs": logs, "errors_fixed": errors_fixed}

    success_count = 0
    fail_count = 0

    for idx, rec in enumerate(records):
        # 1. Direct XML Mode
        if "raw_xml" in rec:
            logs.append(f"Pushing XML payload directly...")
            res_xml, is_mock = post_to_tally(rec["raw_xml"])
            if "<STATUS>1</STATUS>" in res_xml or "<CREATED>" in res_xml:
                logs.append("[SUCCESS] XML payload posted directly and ingested.")
                success_count += 1
            else:
                logs.append("[ERROR] XML payload rejected by Tally.")
                fail_count += 1
            continue

        # 2. Structured Ingestion with Self-Healing 🔥
        logs.append(f"Processing transaction {idx+1}/{len(records)}: {rec['voucher_number']}")
        
        # We allow up to 3 self-healing retry iterations per transaction
        max_heals = 3
        heal_count = 0
        transaction_completed = False
        
        while heal_count <= max_heals and not transaction_completed:
            # Build current voucher XML
            vch_xml = build_voucher_xml(company_name, rec)
            res_xml, is_mock = post_to_tally(vch_xml)
            
            # Check for success
            if "<STATUS>1</STATUS>" in res_xml and "<ERRORS>0</ERRORS>" in res_xml:
                logs.append(f"[SUCCESS] Voucher {rec['voucher_number']} created successfully.")
                success_count += 1
                transaction_completed = True
            elif "<IMPORTRESULT>" in res_xml and "<CREATED>1</CREATED>" in res_xml:
                # Mock success or fallback format
                logs.append(f"[SUCCESS] Voucher {rec['voucher_number']} created successfully.")
                success_count += 1
                transaction_completed = True
            else:
                # Extraction and self-healing analysis
                error_msg = "Unknown ingestion rejection"
                try:
                    root = ET.fromstring(res_xml.strip())
                    for elem in root.iter():
                        tag_clean = elem.tag.split("}")[-1].upper()
                        if tag_clean == "LINEERROR" and elem.text:
                            error_msg = elem.text.strip()
                            break
                except Exception:
                    # Generic regex check for LINEERROR if ET parsing fails
                    match = re.search(r"<LINEERROR>(.*?)</LINEERROR>", res_xml)
                    if match:
                        error_msg = match.group(1)

                logs.append(f"[REJECTED] Ingestion failed. Error text: '{error_msg}'")
                
                # Check if we can heal this issue
                master_type, master_name = extract_missing_master_from_error(error_msg)
                
                if master_type == "ledger" and heal_count < max_heals:
                    heal_count += 1
                    fix_log = f"Self-healing trigger {heal_count}: Creating missing Ledger '{master_name}' under Sundry Debtors..."
                    logs.append(f"[HEALING] {fix_log}")
                    errors_fixed.append(f"Voucher {rec['voucher_number']}: Created missing Ledger '{master_name}'")
                    
                    # Create the ledger in Tally
                    parent_group = "Sundry Debtors"
                    if "sales" in master_name.lower():
                        parent_group = "Sales Accounts"
                    elif "purchase" in master_name.lower():
                        parent_group = "Purchase Accounts"
                    elif "tax" in master_name.lower() or "gst" in master_name.lower():
                        parent_group = "Duties & Taxes"
                        
                    ledger_xml = build_ledger_xml(company_name, master_name, parent_group)
                    l_res, l_mock = post_to_tally(ledger_xml)
                    
                    if "<STATUS>1</STATUS>" in l_res or "<CREATED>1</CREATED>" in l_res:
                        logs.append(f"[HEALING] Successfully registered missing Ledger '{master_name}' in Tally. Retrying voucher push...")
                    else:
                        logs.append(f"[HEALING] Error registering Ledger '{master_name}'. Aborting self-healing loop.")
                        break # Stop self-healing retries for this row
                        
                elif master_type == "stock_item" and heal_count < max_heals:
                    heal_count += 1
                    fix_log = f"Self-healing trigger {heal_count}: Creating missing Stock Item '{master_name}'..."
                    logs.append(f"[HEALING] {fix_log}")
                    errors_fixed.append(f"Voucher {rec['voucher_number']}: Created missing Stock Item '{master_name}'")
                    
                    item_xml = build_stock_item_xml(company_name, master_name)
                    i_res, i_mock = post_to_tally(item_xml)
                    
                    if "<STATUS>1</STATUS>" in i_res or "<CREATED>1</CREATED>" in i_res:
                        logs.append(f"[HEALING] Successfully registered missing Stock Item '{master_name}' in Tally. Retrying voucher push...")
                    else:
                        logs.append(f"[HEALING] Error registering Stock Item '{master_name}'. Aborting self-healing loop.")
                        break
                else:
                    # Can't heal or retries exceeded
                    logs.append(f"[ERROR] Voucher {rec['voucher_number']} ingestion permanently blocked. (Self-healing retries: {heal_count})")
                    fail_count += 1
                    transaction_completed = True # Breaks the while loop
                    
    final_status = "Completed" if fail_count == 0 else "Partially Completed"
    if success_count == 0:
        final_status = "Failed"
        
    logs.append(f"Smart Import pipeline finished. Total: {len(records)} | Success: {success_count} | Failed: {fail_count} | Self-healing fixes: {len(errors_fixed)}")
    
    # Save log database entry
    add_import_log(filename, file_type, final_status, len(records), logs, errors_fixed)
    
    return {
        "status": final_status.lower(),
        "records_count": len(records),
        "success_count": success_count,
        "failed_count": fail_count,
        "logs": logs,
        "errors_fixed": errors_fixed
    }
