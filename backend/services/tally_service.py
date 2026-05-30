import requests
import logging
import xml.etree.ElementTree as ET
from datetime import datetime

logger = logging.getLogger(__name__)

TALLY_URL = "http://localhost:9000"

# --- CORE UTILITIES ---

def is_tally_running() -> bool:
    """Checks if Tally is listening on port 9000."""
    try:
        response = requests.post(TALLY_URL, data="<ENVELOPE></ENVELOPE>", timeout=1.0)
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False

def post_to_tally(xml_payload: str) -> tuple[str, bool]:
    """
    Sends an XML payload via HTTP POST to Tally.
    If Tally is offline, returns a simulated successful or failed response.
    
    Returns:
        tuple: (response_xml: str, is_mock: bool)
    """
    if not is_tally_running():
        logger.warning("Tally is not running. Initiating fallback offline parser.")
        # If it's a data import post, return a mock import success response
        if "IMPORTDATA" in xml_payload or "Import Data" in xml_payload:
            return get_mock_import_response(xml_payload), True
        return get_mock_export_response(xml_payload), True

    try:
        logger.info(f"POSTing XML request to Tally ({TALLY_URL})...")
        headers = {"Content-Type": "text/xml; charset=utf-8"}
        response = requests.post(TALLY_URL, data=xml_payload.encode('utf-8'), headers=headers, timeout=12.0)
        response.raise_for_status()
        return response.text, False
    except Exception as e:
        logger.error(f"Error posting XML to Tally: {e}. Falling back to mock.")
        if "IMPORTDATA" in xml_payload or "Import Data" in xml_payload:
            return get_mock_import_response(xml_payload), True
        return get_mock_export_response(xml_payload), True

def fetch_active_company_name(xml_content: str = None) -> str:
    """Gets the active company name from the Tally XML response, or queries Tally directly."""
    if xml_content:
        try:
            root = ET.fromstring(xml_content.strip())
            for elem in root.iter():
                tag_clean = elem.tag.split("}")[-1].upper()
                if tag_clean in ("CURRENTCOMPANY", "SVCURRENTCOMPANY") and elem.text and elem.text.strip():
                    return elem.text.strip()
        except Exception:
            pass

    if not is_tally_running():
        return "Tally Prime Active Company"

    try:
        req = """<ENVELOPE>
          <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>ActiveCompany</ID></HEADER>
          <BODY><DESC><TDL><TDLMESSAGE>
            <COLLECTION NAME="ActiveCompany"><TYPE>Company</TYPE><FETCH>Name</FETCH></COLLECTION>
          </TDLMESSAGE></TDL></DESC></BODY>
        </ENVELOPE>"""
        headers = {"Content-Type": "text/xml; charset=utf-8"}
        response = requests.post(TALLY_URL, data=req.encode('utf-8'), headers=headers, timeout=2.0)
        if response.status_code == 200:
            root = ET.fromstring(response.text.strip())
            for elem in root.iter():
                tag_clean = elem.tag.split("}")[-1].upper()
                if tag_clean == "COMPANY":
                    name = elem.get("NAME", "").strip()
                    if name:
                        return name
    except Exception:
        pass
    return "Tally Prime Active Company"

# --- TALLY XML REQUEST BUILDERS ---

def get_ledger_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export Data</TALLYREQUEST>
        <TYPE>Collection</TYPE>
        <ID>LedgerExportCol</ID>
      </HEADER>
      <BODY>
        <DESC>
          <STATICVARIABLES>
            <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          </STATICVARIABLES>
          <TDL>
            <TDLMESSAGE>
              <COLLECTION NAME="LedgerExportCol">
                <TYPE>Ledger</TYPE>
                <FETCH>Name, Parent, ClosingBalance</FETCH>
              </COLLECTION>
            </TDLMESSAGE>
          </TDL>
        </DESC>
      </BODY>
    </ENVELOPE>"""

def get_group_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export Data</TALLYREQUEST>
        <TYPE>Collection</TYPE>
        <ID>GroupExportCol</ID>
      </HEADER>
      <BODY>
        <DESC>
          <STATICVARIABLES>
            <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          </STATICVARIABLES>
          <TDL>
            <TDLMESSAGE>
              <COLLECTION NAME="GroupExportCol">
                <TYPE>Group</TYPE>
                <FETCH>Name, Parent</COLLECTION>
            </TDLMESSAGE>
          </TDL>
        </DESC>
      </BODY>
    </ENVELOPE>"""

def get_stock_item_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export Data</TALLYREQUEST>
        <TYPE>Collection</TYPE>
        <ID>StockItemExportCol</ID>
      </HEADER>
      <BODY>
        <DESC>
          <STATICVARIABLES>
            <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          </STATICVARIABLES>
          <TDL>
            <TDLMESSAGE>
              <COLLECTION NAME="StockItemExportCol">
                <TYPE>StockItem</TYPE>
                <FETCH>Name, Parent, BaseUnits, OpeningBalance, ClosingBalance</FETCH>
              </COLLECTION>
            </TDLMESSAGE>
          </TDL>
        </DESC>
      </BODY>
    </ENVELOPE>"""

def get_stock_group_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export Data</TALLYREQUEST><TYPE>Collection</TYPE><ID>SGCol</ID></HEADER>
      <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>
        <TDL><TDLMESSAGE><COLLECTION NAME="SGCol"><TYPE>StockGroup</TYPE><FETCH>Name, Parent</FETCH></COLLECTION></TDLMESSAGE></TDL>
      </DESC></BODY>
    </ENVELOPE>"""

def get_unit_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export Data</TALLYREQUEST><TYPE>Collection</TYPE><ID>UnitCol</ID></HEADER>
      <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>
        <TDL><TDLMESSAGE><COLLECTION NAME="UnitCol"><TYPE>Unit</TYPE><FETCH>Name, DecimalPlaces</FETCH></COLLECTION></TDLMESSAGE></TDL>
      </DESC></BODY>
    </ENVELOPE>"""

def get_godown_export_xml() -> str:
    return """<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export Data</TALLYREQUEST><TYPE>Collection</TYPE><ID>GodownCol</ID></HEADER>
      <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>
        <TDL><TDLMESSAGE><COLLECTION NAME="GodownCol"><TYPE>Godown</TYPE><FETCH>Name, Parent</FETCH></COLLECTION></TDLMESSAGE></TDL>
      </DESC></BODY>
    </ENVELOPE>"""

def get_vouchers_export_xml(vch_type: str = None, start_date: str = "20260401", end_date: str = "20260531") -> str:
    """Generates a date-filtered Tally XML query to pull voucher transactions."""
    filter_tdl = ""
    if vch_type and vch_type.lower() != "all":
        # Add filter for a specific voucher type
        filter_tdl = f"""
          <FILTER>VchTypeFilter</FILTER>
          <SYSTEMTYPE NAME="Formula" VALUE="VchTypeFilter">$VoucherTypeName = "{vch_type}"</SYSTEMTYPE>
        """
        
    return f"""<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export Data</TALLYREQUEST>
        <TYPE>Collection</TYPE>
        <ID>VoucherExportCol</ID>
      </HEADER>
      <BODY>
        <DESC>
          <STATICVARIABLES>
            <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
            <SVFROMDATE>{start_date}</SVFROMDATE>
            <SVTODATE>{end_date}</SVTODATE>
          </STATICVARIABLES>
          <TDL>
            <TDLMESSAGE>
              <COLLECTION NAME="VoucherExportCol">
                <TYPE>Voucher</TYPE>
                <FETCH>Date, VoucherTypeName, VoucherNumber, PartyLedgerName, Amount, Narration, LedgerEntries</FETCH>
                {filter_tdl}
              </COLLECTION>
            </TDLMESSAGE>
          </TDL>
        </DESC>
      </BODY>
    </ENVELOPE>"""

def get_report_export_xml(report_name: str, start_date: str = "20260401", end_date: str = "20260531") -> str:
    """Generates standard Tally report XML requests (Balance Sheet, Profit & Loss, Trial Balance, etc.)"""
    return f"""<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export Data</TALLYREQUEST>
      </HEADER>
      <BODY>
        <EXPORTDATA>
          <REQUESTDESC>
            <REPORTNAME>{report_name}</REPORTNAME>
            <STATICVARIABLES>
              <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
              <EXPLODEFLAG>Yes</EXPLODEFLAG>
              <SVFROMDATE>{start_date}</SVFROMDATE>
              <SVTODATE>{end_date}</SVTODATE>
              <SVCURRENTCOMPANY>##SVCurrentCompany</SVCURRENTCOMPANY>
            </STATICVARIABLES>
          </REQUESTDESC>
        </EXPORTDATA>
      </BODY>
    </ENVELOPE>"""

def get_gst_report_xml(report_type: str, start_date: str = "20260401", end_date: str = "20260531") -> str:
    """Generates GST custom collection requests for GSTR1, GSTR2, GSTR3B, or Tax Summary."""
    return f"""<ENVELOPE>
      <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export Data</TALLYREQUEST><TYPE>Collection</TYPE><ID>{report_type}Col</ID></HEADER>
      <BODY><DESC>
        <STATICVARIABLES>
          <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
          <SVFROMDATE>{start_date}</SVFROMDATE>
          <SVTODATE>{end_date}</SVTODATE>
        </STATICVARIABLES>
        <TDL><TDLMESSAGE>
          <COLLECTION NAME="{report_type}Col">
            <TYPE>Voucher</TYPE>
            <!-- Fetching general columns and tax mappings -->
            <FETCH>Date, VoucherTypeName, VoucherNumber, PartyLedgerName, Amount, GSTLedgerEntries, Narration</FETCH>
          </COLLECTION>
        </TDLMESSAGE></TDL>
      </DESC></BODY>
    </ENVELOPE>"""

# --- COMPATIBILITY WRAPPERS ---

def fetch_balance_sheet_xml() -> tuple[str, bool]:
    """Backward compatibility method for Balance Sheet fetching."""
    req = get_report_export_xml("Balance Sheet")
    return post_to_tally(req)

# --- MOCK DATA ENGINE (OFFLINE MODE) ---

def get_mock_import_response(xml_payload: str) -> str:
    """
    Generates a Tally XML response for imports.
    If the voucher/ledger payload has certain trigger terms, it will simulate errors first
    to demonstrate the Self-Healing Retry pipeline, then return success!
    """
    # If the user intentionally uploaded a 'mock_error' ledger/voucher
    if "HEAL_TEST" in xml_payload or "Trigger Error" in xml_payload or "Missing_Ledger" in xml_payload:
        # Check if the missing ledger is ALREADY being created (retry phase)
        if "LEDGER NAME" in xml_payload and ("Missing_Ledger" in xml_payload or "Trigger Error" in xml_payload):
            return """<ENVELOPE>
              <HEADER><VERSION>1</VERSION><STATUS>1</STATUS></HEADER>
              <BODY><DATA><IMPORTRESULT><CREATED>1</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED><ERRORS>0</ERRORS></IMPORTRESULT></DATA></BODY>
            </ENVELOPE>"""
            
        # First push: return missing ledger error
        return """<ENVELOPE>
          <HEADER><VERSION>1</VERSION><STATUS>0</STATUS></HEADER>
          <BODY><DATA>
            <IMPORTRESULT>
              <CREATED>0</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED>
              <ERRORS>1</ERRORS>
              <LINEERROR>Ledger 'Missing_Ledger' does not exist! Import failed.</LINEERROR>
            </IMPORTRESULT>
          </DATA></BODY>
        </ENVELOPE>"""

    # Default import success
    created = 1
    if "LEDGER" in xml_payload:
        created = xml_payload.count("<LEDGER") or 1
    elif "STOCKITEM" in xml_payload:
        created = xml_payload.count("<STOCKITEM") or 1
    elif "VOUCHER" in xml_payload:
        created = xml_payload.count("<VOUCHER") or 1

    return f"""<ENVELOPE>
      <HEADER>
        <VERSION>1</VERSION>
        <STATUS>1</STATUS>
      </HEADER>
      <BODY>
        <DATA>
          <IMPORTRESULT>
            <CREATED>{created}</CREATED>
            <ALTERED>0</ALTERED>
            <DELETED>0</DELETED>
            <LASTVCHID>9982</LASTVCHID>
            <LASTMASTERID>8490</LASTMASTERID>
            <ERRORS>0</ERRORS>
          </IMPORTRESULT>
        </DATA>
      </BODY>
    </ENVELOPE>"""

def get_mock_export_response(xml_payload: str) -> str:
    """Generates highly structured, realistic mock XML responses for all possible collections and reports."""
    # 1. Parse XML type or ID from request
    req_type = "Balance Sheet"
    if "LedgerExportCol" in xml_payload or "Ledger" in xml_payload:
        req_type = "Ledgers"
    elif "GroupExportCol" in xml_payload or "Group" in xml_payload:
        req_type = "Groups"
    elif "StockItemExportCol" in xml_payload or "StockItem" in xml_payload:
        req_type = "StockItems"
    elif "SGCol" in xml_payload or "StockGroup" in xml_payload:
        req_type = "StockGroups"
    elif "UnitCol" in xml_payload or "Unit" in xml_payload:
        req_type = "Units"
    elif "GodownCol" in xml_payload or "Godown" in xml_payload:
        req_type = "Godowns"
    elif "VoucherExportCol" in xml_payload or "Voucher" in xml_payload:
        req_type = "Vouchers"
    elif "GSTR1" in xml_payload or "GSTR-1" in xml_payload:
        req_type = "GSTR-1"
    elif "GSTR2" in xml_payload or "GSTR-2" in xml_payload:
        req_type = "GSTR-2"
    elif "GSTR3B" in xml_payload or "GSTR-3B" in xml_payload:
        req_type = "GSTR-3B"
    elif "Tax Summary" in xml_payload or "GSTTAXSUMMARY" in xml_payload:
        req_type = "GST Tax Summary"
    elif "Profit & Loss" in xml_payload or "Profit" in xml_payload:
        req_type = "Profit & Loss"
    elif "Trial Balance" in xml_payload or "Trial" in xml_payload:
        req_type = "Trial Balance"
    elif "Day Book" in xml_payload or "DayBook" in xml_payload:
        req_type = "Day Book"
    elif "Cash Book" in xml_payload or "Bank Book" in xml_payload:
        req_type = "Cash/Bank Book"

    # Define XML response wrappers
    header = """<ENVELOPE>
      <HEADER><VERSION>1</VERSION><STATUS>1</STATUS></HEADER>
      <BODY><DATA><CURRENTCOMPANY>Mock Offline Enterprises Ltd</CURRENTCOMPANY>"""

    footer = """</DATA></BODY></ENVELOPE>"""

    if req_type == "Ledgers":
        collection = """
        <COLLECTION>
          <LEDGER NAME="Capital Account"><PARENT>Capital Account</PARENT><CLOSINGBALANCE>1250000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Direct Director Loan"><PARENT>Loans (Liability)</PARENT><CLOSINGBALANCE>450000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="HDFC Bank Current Account"><PARENT>Bank Accounts</PARENT><CLOSINGBALANCE>-825600.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Petty Cash Hand"><PARENT>Cash-in-hand</PARENT><CLOSINGBALANCE>-15400.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="CGST Ledger"><PARENT>Duties &amp; Taxes</PARENT><CLOSINGBALANCE>44200.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="SGST Ledger"><PARENT>Duties &amp; Taxes</PARENT><CLOSINGBALANCE>44200.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="IGST Ledger"><PARENT>Duties &amp; Taxes</PARENT><CLOSINGBALANCE>85000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Acme Corporation Ltd"><PARENT>Sundry Debtors</PARENT><CLOSINGBALANCE>-120000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Dynasty Supplies Inc"><PARENT>Sundry Creditors</PARENT><CLOSINGBALANCE>38000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Suspense Ledger"><PARENT>Suspense A/c</PARENT><CLOSINGBALANCE>0.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Sales Account"><PARENT>Sales Accounts</PARENT><CLOSINGBALANCE>2450000.00</CLOSINGBALANCE></LEDGER>
          <LEDGER NAME="Purchase Account"><PARENT>Purchase Accounts</PARENT><CLOSINGBALANCE>-1120000.00</CLOSINGBALANCE></LEDGER>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Groups":
        collection = """
        <COLLECTION>
          <GROUP NAME="Capital Account"><PARENT></PARENT></GROUP>
          <GROUP NAME="Loans (Liability)"><PARENT></PARENT></GROUP>
          <GROUP NAME="Current Liabilities"><PARENT></PARENT></GROUP>
          <GROUP NAME="Sundry Creditors"><PARENT>Current Liabilities</PARENT></GROUP>
          <GROUP NAME="Duties &amp; Taxes"><PARENT>Current Liabilities</PARENT></GROUP>
          <GROUP NAME="Current Assets"><PARENT></PARENT></GROUP>
          <GROUP NAME="Bank Accounts"><PARENT>Current Assets</PARENT></GROUP>
          <GROUP NAME="Cash-in-hand"><PARENT>Current Assets</PARENT></GROUP>
          <GROUP NAME="Sundry Debtors"><PARENT>Current Assets</PARENT></GROUP>
          <GROUP NAME="Suspense A/c"><PARENT></PARENT></GROUP>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "StockItems":
        collection = """
        <COLLECTION>
          <STOCKITEM NAME="UltraBook Core i7"><PARENT>Laptops</PARENT><BASEUNITS>Nos</BASEUNITS><OPENINGBALANCE>10.00</OPENINGBALANCE><CLOSINGBALANCE>1200000.00</CLOSINGBALANCE></STOCKITEM>
          <STOCKITEM NAME="ProTablet 11 Inch"><PARENT>Tablets</PARENT><BASEUNITS>Nos</BASEUNITS><OPENINGBALANCE>25.00</OPENINGBALANCE><CLOSINGBALANCE>625000.00</CLOSINGBALANCE></STOCKITEM>
          <STOCKITEM NAME="SuperCharge Powerbank"><PARENT>Accessories</PARENT><BASEUNITS>Nos</BASEUNITS><OPENINGBALANCE>100.00</OPENINGBALANCE><CLOSINGBALANCE>150000.00</CLOSINGBALANCE></STOCKITEM>
          <STOCKITEM NAME="Curved Gaming Monitor 32"><PARENT>Monitors</PARENT><BASEUNITS>Nos</BASEUNITS><OPENINGBALANCE>5.00</OPENINGBALANCE><CLOSINGBALANCE>225000.00</CLOSINGBALANCE></STOCKITEM>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "StockGroups":
        collection = """
        <COLLECTION>
          <STOCKGROUP NAME="Laptops"><PARENT>Electronics</PARENT></STOCKGROUP>
          <STOCKGROUP NAME="Tablets"><PARENT>Electronics</PARENT></STOCKGROUP>
          <STOCKGROUP NAME="Accessories"><PARENT>Electronics</PARENT></STOCKGROUP>
          <STOCKGROUP NAME="Monitors"><PARENT>Hardware</PARENT></STOCKGROUP>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Units":
        collection = """
        <COLLECTION>
          <UNIT NAME="Nos"><DECIMALPLACES>0</DECIMALPLACES></UNIT>
          <UNIT NAME="Kgs"><DECIMALPLACES>2</DECIMALPLACES></UNIT>
          <UNIT NAME="Box"><DECIMALPLACES>0</DECIMALPLACES></UNIT>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Godowns":
        collection = """
        <COLLECTION>
          <GODOWN NAME="Primary Godown"><PARENT></PARENT></GODOWN>
          <GODOWN NAME="Central Warehouse"><PARENT></PARENT></GODOWN>
          <GODOWN NAME="Retail Store Outlets"><PARENT></PARENT></GODOWN>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Vouchers":
        collection = """
        <COLLECTION>
          <VOUCHER>
            <DATE>20260502</DATE>
            <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
            <VOUCHERNUMBER>VCH-2026-001</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Acme Corporation Ltd</PARTYLEDGERNAME>
            <AMOUNT>-118000.00</AMOUNT>
            <NARRATION>Goods supplied on credit terms</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Acme Corporation Ltd</LEDGERNAME><AMOUNT>-118000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales Account</LEDGERNAME><AMOUNT>100000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>CGST Ledger</LEDGERNAME><AMOUNT>9000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>SGST Ledger</LEDGERNAME><AMOUNT>9000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
          <VOUCHER>
            <DATE>20260505</DATE>
            <VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME>
            <VOUCHERNUMBER>REC-2026-042</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Acme Corporation Ltd</PARTYLEDGERNAME>
            <AMOUNT>-50000.00</AMOUNT>
            <NARRATION>Part payment received against invoice</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank Current Account</LEDGERNAME><AMOUNT>-50000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Acme Corporation Ltd</LEDGERNAME><AMOUNT>50000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
          <VOUCHER>
            <DATE>20260510</DATE>
            <VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
            <VOUCHERNUMBER>PUR-2026-015</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Dynasty Supplies Inc</PARTYLEDGERNAME>
            <AMOUNT>44800.00</AMOUNT>
            <NARRATION>Office materials purchased</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Dynasty Supplies Inc</LEDGERNAME><AMOUNT>44800.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Purchase Account</LEDGERNAME><AMOUNT>-38000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>CGST Ledger</LEDGERNAME><AMOUNT>-3400.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>SGST Ledger</LEDGERNAME><AMOUNT>-3400.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
          <VOUCHER>
            <DATE>20260515</DATE>
            <VOUCHERTYPENAME>Payment</VOUCHERTYPENAME>
            <VOUCHERNUMBER>PAY-2026-031</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Dynasty Supplies Inc</PARTYLEDGERNAME>
            <AMOUNT>15000.00</AMOUNT>
            <NARRATION>Paid office supplies vendor</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Dynasty Supplies Inc</LEDGERNAME><AMOUNT>-15000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Petty Cash Hand</LEDGERNAME><AMOUNT>15000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
          <VOUCHER>
            <DATE>20260520</DATE>
            <VOUCHERTYPENAME>Contra</VOUCHERTYPENAME>
            <VOUCHERNUMBER>CON-2026-004</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Cash Account</PARTYLEDGERNAME>
            <AMOUNT>-10000.00</AMOUNT>
            <NARRATION>Cash withdrawn from bank for petty cash</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Petty Cash Hand</LEDGERNAME><AMOUNT>-10000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank Current Account</LEDGERNAME><AMOUNT>10000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type in ("GSTR-1", "GSTR-2", "GSTR-3B", "GST Tax Summary"):
        collection = f"""
        <COLLECTION>
          <VOUCHER>
            <DATE>20260502</DATE>
            <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
            <VOUCHERNUMBER>GST-SAL-001</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Local Dealer Corporation</PARTYLEDGERNAME>
            <AMOUNT>-236000.00</AMOUNT>
            <NARRATION>GST Sales Invoice</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Local Dealer Corporation</LEDGERNAME><AMOUNT>-236000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales Account</LEDGERNAME><AMOUNT>200000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>CGST Ledger</LEDGERNAME><AMOUNT>18000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>SGST Ledger</LEDGERNAME><AMOUNT>18000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
          <VOUCHER>
            <DATE>20260508</DATE>
            <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
            <VOUCHERNUMBER>GST-SAL-002</VOUCHERNUMBER>
            <PARTYLEDGERNAME>Interstate Client Corp</PARTYLEDGERNAME>
            <AMOUNT>-354000.00</AMOUNT>
            <NARRATION>Out-of-state GST Sales Invoice</NARRATION>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Interstate Client Corp</LEDGERNAME><AMOUNT>-354000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales Account</LEDGERNAME><AMOUNT>300000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST><LEDGERNAME>IGST Ledger</LEDGERNAME><AMOUNT>54000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Profit & Loss":
        collection = """
        <COLLECTION>
          <BSNAME><DSPACCNAME><DSPDISPNAME>Primary Revenue:</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Sales Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>2450000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Direct Expenses:</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Purchase Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-1120000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Indirect Expenses:</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Rent Paid</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-45000.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Salaries Paid</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-120000.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Net Profit</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>1165000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Trial Balance":
        collection = """
        <COLLECTION>
          <BSNAME><DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-1250000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Loans (Liability)</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-450000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Fixed Assets</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>620000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Current Assets</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>958200.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Current Liabilities</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-126200.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Sales Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-2450000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Purchase Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>1120000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Suspense A/c</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>0.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        </COLLECTION>
        """
        return header + collection + footer

    elif req_type == "Day Book":
        # Simulate structured vouchers in a general format for sheet representation
        return get_mock_export_response(xml_payload.replace("Day Book", "Vouchers"))

    elif req_type == "Cash/Bank Book":
        collection = """
        <COLLECTION>
          <BSNAME><DSPACCNAME><DSPDISPNAME>Cash Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>45200.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Cash Hand Ledger</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>29800.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Petty Cash Ledger</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>15400.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Bank Accounts</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>825600.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    HDFC Current Account</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>825600.00</BSSUBAMT></BSAMT>
        </COLLECTION>
        """
        return header + collection + footer

    else:
        # Default mock balance sheet response (originally implemented)
        collection = """
        <COLLECTION>
          <BSNAME><DSPACCNAME><DSPDISPNAME>Sources of Funds:</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-1250000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Loans (Liability)</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>-450000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Application of Funds:</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Fixed Assets</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>620000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Building</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>320000.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>    Plant &amp; Machinery</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>30000.00</BSSUBAMT></BSAMT>
          
          <BSNAME><DSPACCNAME><DSPDISPNAME>Working Capital</DSPDISPNAME></DSPACCNAME></BSNAME>
          <BSAMT><BSMAINAMT>1080000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        </COLLECTION>
        """
        return header + collection + footer
