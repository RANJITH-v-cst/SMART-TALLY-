import requests
import logging
import xml.etree.ElementTree as ET

logger = logging.getLogger(__name__)

TALLY_URL = "http://localhost:9000"

TALLY_XML_REQUEST = """<ENVELOPE>
 <HEADER>
  <TALLYREQUEST>Export Data</TALLYREQUEST>
 </HEADER>
 <BODY>
  <EXPORTDATA>
   <REQUESTDESC>
    <REPORTNAME>Balance Sheet</REPORTNAME>
    <STATICVARIABLES>
     <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
     <EXPLODEFLAG>Yes</EXPLODEFLAG>
     <SVCURRENTCOMPANY>##SVCurrentCompany</SVCURRENTCOMPANY>
    </STATICVARIABLES>
   </REQUESTDESC>
  </EXPORTDATA>
 </BODY>
</ENVELOPE>"""

# Realistic Mock Balance sheet XML matching real Tally output for offline testing
MOCK_TALLY_RESPONSE = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <STATUS>1</STATUS>
  </HEADER>
  <BODY>
    <DATA>
      <CURRENTCOMPANY>Tally ERP Active Company</CURRENTCOMPANY>
      <COLLECTION>
        <!-- Sources of Funds -->
        <BSNAME><DSPACCNAME><DSPDISPNAME>Sources of Funds:</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Total</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <!-- Application of Funds -->
        <BSNAME><DSPACCNAME><DSPDISPNAME>Application of Funds:</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>Fixed Assets</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT>-12000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>    Building</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-6000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Building 1</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-1000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Building 2</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-2000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Building 3</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-3000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>    Land</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-6000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Land 2</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-6000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>            Land 2.1</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-1000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>            Land 2.2</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-2000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>            Land 2.3</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>-3000.00</BSSUBAMT></BSAMT>
        
        <!-- Working Capital -->
        <BSNAME><DSPACCNAME><DSPDISPNAME>Working Capital</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT>12000.00</BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>    Less :Current Liabilities</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Sundry Creditors</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>12000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>            Advent</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>12000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        </DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT>12000.00</BSSUBAMT></BSAMT>
        
        <BSNAME><DSPACCNAME><DSPDISPNAME>        Total</DSPDISPNAME></DSPACCNAME></BSNAME>
        <BSAMT><BSMAINAMT></BSMAINAMT><BSSUBAMT></BSSUBAMT></BSAMT>
      </COLLECTION>
    </DATA>
  </BODY>
</ENVELOPE>"""

def is_tally_running() -> bool:
    """
    Checks if Tally ERP is actively listening on localhost:9000.
    """
    try:
        # Send a simple quick test POST or GET with a very short timeout
        response = requests.post(TALLY_URL, data="<ENVELOPE></ENVELOPE>", timeout=1.0)
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False

def fetch_balance_sheet_xml() -> tuple[str, bool]:
    """
    Fetches the raw Balance Sheet XML from Tally ERP.
    If Tally is not running, falls back to mock XML data.
    
    Returns:
        tuple: (xml_content: str, is_mock: bool)
    """
    if not is_tally_running():
        logger.warning("Tally is not running on localhost:9000. Falling back to mock Balance Sheet XML.")
        return MOCK_TALLY_RESPONSE, True
        
    try:
        logger.info(f"Connecting to Tally ERP at {TALLY_URL}...")
        headers = {"Content-Type": "text/xml; charset=utf-8"}
        # Send POST request
        response = requests.post(TALLY_URL, data=TALLY_XML_REQUEST.encode('utf-8'), headers=headers, timeout=10.0)
        response.raise_for_status()
        
        xml_content = response.text
        logger.info("Successfully fetched Balance Sheet from Tally.")
        
        # Check if the response contains actual balance sheet data
        if "BSNAME" not in xml_content and "bsname" not in xml_content:
            logger.warning("Tally returned response, but no Balance Sheet tags (BSNAME) were found. Using mock fallback.")
            return MOCK_TALLY_RESPONSE, True
            
        return xml_content, False
        
    except Exception as e:
        logger.error(f"Error communicating with Tally: {e}. Falling back to mock data.")
        return MOCK_TALLY_RESPONSE, True

TALLY_COMPANY_COLLECTION_REQUEST = """<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>CompanyCollection</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="CompanyCollection">
            <TYPE>Company</TYPE>
            <FETCH>Name</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""

def fetch_active_company_name(xml_content: str) -> str:
    """
    Two-tier strategy to get the active Tally company name:
    1. Parse <CURRENTCOMPANY> from the already-fetched Balance Sheet XML.
    2. Fallback: Query Tally CompanyCollection and read the NAME attribute on <COMPANY>.
    """
    # Tier 1: Try parsing CURRENTCOMPANY from the balance sheet XML response
    try:
        root = ET.fromstring(xml_content.strip())
        for elem in root.iter():
            tag_clean = elem.tag.split("}")[-1].upper()
            if tag_clean == "CURRENTCOMPANY" and elem.text and elem.text.strip():
                name = elem.text.strip()
                logger.info(f"Active company from balance sheet XML: {name}")
                return name
    except Exception as e:
        logger.error(f"Error parsing company name from balance sheet XML: {e}")

    # Tier 2: Fallback — query CompanyCollection and read NAME attribute on <COMPANY ...>
    if not is_tally_running():
        return "Tally ERP Active Company"
    try:
        headers = {"Content-Type": "text/xml; charset=utf-8"}
        response = requests.post(
            TALLY_URL,
            data=TALLY_COMPANY_COLLECTION_REQUEST.encode('utf-8'),
            headers=headers,
            timeout=3.0
        )
        response.raise_for_status()
        root = ET.fromstring(response.text.strip())
        for elem in root.iter():
            tag_clean = elem.tag.split("}")[-1].upper()
            if tag_clean == "COMPANY":
                # Tally returns <COMPANY NAME="Martin"> — read the attribute
                name_attr = elem.get("NAME", "").strip()
                if name_attr:
                    logger.info(f"Active company from CompanyCollection NAME attribute: {name_attr}")
                    return name_attr
    except Exception as e:
        logger.error(f"Error fetching company name from CompanyCollection: {e}")

    return "Tally ERP Active Company"
