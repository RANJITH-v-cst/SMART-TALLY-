import xml.etree.ElementTree as ET
import logging

logger = logging.getLogger(__name__)

def calculate_depth(raw_name: str) -> tuple[str, int]:
    """
    Calculates the indentation level dynamically based on leading spaces or non-breaking spaces.
    
    Each standard indent level in Tally is 4 spaces (or 2 non-breaking spaces).
    
    Returns:
        tuple: (cleaned_name, depth_level)
    """
    if not raw_name:
        return "", 0
        
    leading_spaces = 0
    for char in raw_name:
        if char in (' ', '\xa0', '\t'):
            leading_spaces += 1
        else:
            break
            
    cleaned_name = raw_name.strip()
    
    # Dynamic depth: 4 spaces per level
    if leading_spaces == 0:
        depth = 0
    else:
        depth = max(1, leading_spaces // 4)
        
    return cleaned_name, depth

def resolve_item_depths(items: list[dict]) -> list[dict]:
    """
    Intelligently reconstructs the parent-child depth hierarchy of a flat Tally XML Balance Sheet.
    Uses standard Tally group recognition, dynamic prefix matching, and context progression.
    """
    main_groups = {
        "sources of funds", "sources of funds:", "application of funds", "application of funds:",
        "capital account", "loans (liability)", "current liabilities", "working capital",
        "fixed assets", "investments", "current assets", "suspense a/c", "miscellaneous expenses (asset)"
    }
    
    sub_groups = {
        "reserves & surplus", "secured loans", "unsecured loans",
        "duties & taxes", "provisions",
        "stock-in-hand", "sundry debtors", "cash-in-hand", "bank accounts",
        "building", "land", "plant & machinery", "office equipments", "furniture & fixtures"
    }
    
    sub_sub_groups = {
        "sundry creditors", "mutual funds", "fixed deposits", "building 1", "building 2", "building 3"
    }
    
    active_parents = {0: "", 1: "", 2: "", 3: ""}
    
    for i, item in enumerate(items):
        name = item["name"].strip()
        name_lower = name.lower()
        
        resolved_depth = None
        
        # 1. Standard structural classification
        if name_lower in main_groups:
            resolved_depth = 0
        elif name_lower in sub_groups:
            resolved_depth = 1
        elif name_lower in sub_sub_groups:
            resolved_depth = 2
        elif name_lower.startswith("less :"):
            resolved_depth = 1
            
        # 2. Dynamic prefix match with active parents (e.g. Building 1 starts with Building)
        if resolved_depth is None:
            for d in (3, 2, 1):
                parent_name = active_parents.get(d, "")
                if parent_name and (name_lower.startswith(parent_name.lower() + " ") or name_lower.startswith(parent_name.lower() + ".")):
                    resolved_depth = d + 1
                    break
                    
        # 3. Contextual cascade (e.g. Advent following Sundry Creditors)
        if resolved_depth is None:
            if i > 0:
                prev_item = items[i - 1]
                prev_depth = prev_item["depth"]
                resolved_depth = prev_depth + 1
            else:
                resolved_depth = 0
                
        # Bind safely to levels
        resolved_depth = min(max(0, resolved_depth), 4)
        
        # Update trackers
        item["depth"] = resolved_depth
        item["is_group"] = resolved_depth < 2
        active_parents[resolved_depth] = name
        
    return items

def parse_balance_sheet_xml(xml_content: str) -> tuple[str, list[dict]]:
    """
    Parses Tally Balance Sheet XML content.
    
    Returns:
        tuple: (company_name, list of item dicts)
    """
    if not xml_content or not xml_content.strip():
        logger.warning("Empty XML content received.")
        return "Tally Active Company", []
        
    try:
        # Standardize XML and handle common entities if necessary
        cleaned_xml = xml_content.strip()
        root = ET.fromstring(cleaned_xml)
    except ET.ParseError as e:
        logger.error(f"Failed to parse XML: {e}")
        # Try a relaxed parse if there's any encoding or formatting hiccup
        try:
            # Let's try wrapping or stripping headers if there are any issues
            import re
            # Remove XML declaration if it causes issues
            cleaned_xml = re.sub(r'<\?xml.*?\?>', '', cleaned_xml)
            root = ET.fromstring(f"<ROOT>{cleaned_xml}</ROOT>")
        except Exception as inner_e:
            logger.error(f"Subsequent XML parse failed: {inner_e}")
            raise ValueError(f"Invalid XML content: {e}")

    # Extract company name
    company_name = "Tally ERP Active Company"
    
    # Find all elements recursively, extracting company name and BSNAME/BSAMT nodes namespace-agnostically
    bs_names = []
    bs_amts = []
    
    for elem in root.iter():
        tag_clean = elem.tag.split("}")[-1].upper()
        if tag_clean in ("CURRENTCOMPANY", "SVCURRENTCOMPANY") and elem.text:
            company_name = elem.text.strip()
        elif tag_clean == "BSNAME":
            bs_names.append(elem)
        elif tag_clean == "BSAMT":
            bs_amts.append(elem)
            
    min_len = min(len(bs_names), len(bs_amts))
    if min_len == 0:
        logger.warning("No Balance Sheet data items could be extracted.")
        return company_name, []
        
    if len(bs_names) != len(bs_amts):
        logger.warning(f"Mismatch in count: BSNAME ({len(bs_names)}) vs BSAMT ({len(bs_amts)})")

    items = []
    for i in range(min_len):
        name_node = bs_names[i]
        amt_node = bs_amts[i]
        
        # Get the display name namespace-agnostically and case-insensitively
        raw_name = ""
        for elem in name_node.iter():
            tag_clean = elem.tag.split("}")[-1].upper()
            if tag_clean == "DSPDISPNAME":
                if elem.text:
                    raw_name = elem.text
                    break
                    
        # Fallback if DSPDISPNAME is not found
        if not raw_name:
            text_nodes = list(name_node.iter())
            raw_name = text_nodes[-1].text if text_nodes and text_nodes[-1].text else ""

        if not raw_name or not raw_name.strip():
            continue

        cleaned_name, depth = calculate_depth(raw_name)
        
        # Extract amounts namespace-agnostically and case-insensitively
        main_amt_text = ""
        sub_amt_text = ""
        
        main_node = None
        sub_node = None
        for child in amt_node:
            tag_clean = child.tag.split("}")[-1].upper()
            if tag_clean == "BSMAINAMT":
                main_node = child
            elif tag_clean == "BSSUBAMT":
                sub_node = child
                
        if main_node is not None and main_node.text:
            main_amt_text = main_node.text.strip()
        if sub_node is not None and sub_node.text:
            sub_amt_text = sub_node.text.strip()
            
        amount = 0.0
        amount_type = "SUB"
        
        # Main amount takes precedence for level 0 groups, otherwise fallback to sub amount
        if main_amt_text:
            try:
                # Remove commas, spaces, and handle negative numbers (Tally often represents Cr as negative or Cr suffix)
                clean_val = main_amt_text.replace(",", "").strip()
                # If amount ends with Dr or Cr
                is_negative = False
                if clean_val.endswith("Cr") or clean_val.endswith("CR"):
                    is_negative = True
                    clean_val = clean_val[:-2].strip()
                elif clean_val.endswith("Dr") or clean_val.endswith("DR"):
                    clean_val = clean_val[:-2].strip()
                
                amount = float(clean_val)
                if is_negative:
                    amount = -amount
                amount_type = "MAIN"
            except ValueError:
                pass
        elif sub_amt_text:
            try:
                clean_val = sub_amt_text.replace(",", "").strip()
                is_negative = False
                if clean_val.endswith("Cr") or clean_val.endswith("CR"):
                    is_negative = True
                    clean_val = clean_val[:-2].strip()
                elif clean_val.endswith("Dr") or clean_val.endswith("DR"):
                    clean_val = clean_val[:-2].strip()
                
                amount = float(clean_val)
                if is_negative:
                    amount = -amount
                amount_type = "SUB"
            except ValueError:
                pass

        items.append({
            "name": cleaned_name,
            "raw_name": raw_name,
            "amount": amount,
            "depth": depth,
            "amount_type": amount_type,
            "is_group": depth < 2
        })
        
    # Dynamically resolve depths to establish tree hierarchy for flat Tally XML outputs
    items = resolve_item_depths(items)
    
    return company_name, items


def parse_tally_collection_xml(xml_content: str) -> list[dict]:
    """
    Parses any generic Tally collection XML response (Masters, Vouchers, GST)
    into a list of standardized dictionaries.
    """
    if not xml_content or not xml_content.strip():
        return []
        
    try:
        # Standardize XML well-formedness
        root = ET.fromstring(xml_content.strip())
        items = []
        
        # Look for standard Tally entities
        entity_tags = {"LEDGER", "GROUP", "STOCKITEM", "STOCKGROUP", "UNIT", "GODOWN", "VOUCHER", "BSNAME"}
        
        for elem in root.iter():
            tag_clean = elem.tag.split("}")[-1].upper()
            
            if tag_clean in entity_tags:
                item = {}
                # Extract explicit attributes e.g., NAME="Martin"
                for k, v in elem.attrib.items():
                    item[k.lower()] = v
                    
                # Extract child leaf tags
                for child in elem:
                    c_tag = child.tag.split("}")[-1].lower()
                    
                    # Handle ledger listings nested in vouchers
                    if c_tag in ("allledgerentries.list", "ledgerentries.list", "gstledgerentries.list"):
                        if "entries" not in item:
                            item["entries"] = []
                        entry = {}
                        for sub_child in child:
                            sc_tag = sub_child.tag.split("}")[-1].lower()
                            if sc_tag == "amount":
                                try:
                                    clean_val = sub_child.text.replace(",", "").strip() if sub_child.text else "0"
                                    entry[sc_tag] = float(clean_val)
                                except (ValueError, AttributeError):
                                    entry[sc_tag] = 0.0
                            else:
                                entry[sc_tag] = sub_child.text.strip() if sub_child.text else ""
                        item["entries"].append(entry)
                    else:
                        # General leaves
                        if child.text:
                            text_val = child.text.strip()
                            if c_tag in ("amount", "closingbalance", "openingbalance", "decimalplaces"):
                                try:
                                    clean_val = text_val.replace(",", "").strip()
                                    is_negative = False
                                    if clean_val.endswith("Cr") or clean_val.endswith("CR"):
                                        is_negative = True
                                        clean_val = clean_val[:-2].strip()
                                    elif clean_val.endswith("Dr") or clean_val.endswith("DR"):
                                        clean_val = clean_val[:-2].strip()
                                        
                                    val_float = float(clean_val)
                                    item[c_tag] = -val_float if is_negative else val_float
                                except ValueError:
                                    item[c_tag] = text_val
                            else:
                                item[c_tag] = text_val
                        else:
                            # Avoid over-writing dict keys with empty child nodes if already parsed
                            if c_tag not in item:
                                item[c_tag] = ""
                                
                if item:
                    items.append(item)
                    
        return items
    except Exception as e:
        logger.error(f"Error parsing XML collection: {e}")
        return []

