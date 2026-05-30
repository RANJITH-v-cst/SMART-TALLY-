import openpyxl
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
import os
import zipfile
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# --- STYLING CONSTANTS ---
FONT_NAME = 'Segoe UI'

# Fonts
TITLE_FONT = Font(name=FONT_NAME, size=15, bold=True, color='1E293B')      # Slate 800
SUBTITLE_FONT = Font(name=FONT_NAME, size=10, italic=True, color='64748B')  # Slate 500
HDR_FONT = Font(name=FONT_NAME, size=11, bold=True, color='FFFFFF')          # White text
BOLD_FONT = Font(name=FONT_NAME, size=11, bold=True, color='0F172A')         # Slate 900
ITALIC_FONT = Font(name=FONT_NAME, size=10, italic=True, color='334155')     # Slate 700
REGULAR_FONT = Font(name=FONT_NAME, size=10, color='1E293B')

# Fills
HDR_FILL = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')      # Indigo 900
ZEBRA_FILL = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')    # Slate 50
TOTAL_FILL = PatternFill(start_color='F1F5F9', end_color='F1F5F9', fill_type='solid')    # Slate 100

# Borders
THIN_BOTTOM = Border(bottom=Side(style='thin', color='CBD5E1'))
DOUBLE_BOTTOM = Border(bottom=Side(style='double', color='0F172A'), top=Side(style='thin', color='CBD5E1'))
GRID_BORDER = Border(
    left=Side(style='thin', color='E2E8F0'),
    right=Side(style='thin', color='E2E8F0'),
    top=Side(style='thin', color='E2E8F0'),
    bottom=Side(style='thin', color='E2E8F0')
)
NO_BORDER = Border()

# Number formats
CURRENCY_FMT = '#,##0.00;[Red]-#,##0.00;"-";@'

def autofit_columns(ws, start_row=4):
    """Automatically sizes columns based on text length and indentation."""
    for col in ws.columns:
        col_letter = col[0].column_letter
        max_len = 0
        for cell in col:
            if cell.row < start_row:
                continue
            val_str = str(cell.value or '')
            indent_bonus = (cell.alignment.indent or 0) * 2.2
            total_len = len(val_str) + indent_bonus
            if total_len > max_len:
                max_len = total_len
        ws.column_dimensions[col_letter].width = max(max_len + 4, 15)

def apply_report_header(ws, company_name: str, report_title: str):
    """Applies a clean, unified brand header to any generated worksheet."""
    ws.views.sheetView[0].showGridLines = True
    
    # Row 1: Company Name
    ws.append([company_name])
    ws.cell(row=1, column=1).font = TITLE_FONT
    ws.row_dimensions[1].height = 28
    
    # Row 2: Subtitle
    ws.append([f"{report_title} | Generated: {datetime.now().strftime('%d-%b-%Y %H:%M:%S')}"])
    ws.cell(row=2, column=1).font = SUBTITLE_FONT
    ws.row_dimensions[2].height = 20
    
    # Row 3: Empty spacing
    ws.append([])
    ws.row_dimensions[3].height = 12

# --- CONCRETE WRITERS ---

def write_financial_statement(ws, items: list[dict]):
    """Writes a deep indented financial statement (Balance Sheet, P&L, Trial Balance)."""
    # Headers
    ws.append(["Particulars", "", "Amount"])
    ws.row_dimensions[4].height = 24
    
    for col_idx in (1, 2, 3):
        cell = ws.cell(row=4, column=col_idx)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal='left' if col_idx == 1 else 'right', vertical='center')

    current_row = 5
    
    # Filter structural noise
    SKIP_NAMES = {"sources of funds:", "application of funds:"}
    visible_items = []
    for item in items:
        n = item.get("name", "").strip()
        nl = n.lower()
        if not n:
            continue
        if nl in SKIP_NAMES and item.get("amount", 0.0) == 0.0:
            continue
        visible_items.append(item)

    for i, item in enumerate(visible_items):
        name = item.get("name", "")
        amount = item.get("amount", 0.0)
        depth = item.get("depth", 0)
        
        next_item = visible_items[i + 1] if i < len(visible_items) - 1 else None
        next_depth = next_item.get("depth", -1) if next_item else -1
        
        has_children = next_item is not None and next_depth > depth
        is_last_in_group = (next_item is None) or (next_depth < depth)
        
        row_font = BOLD_FONT if depth == 0 else REGULAR_FONT
        if depth > 1:
            row_font = ITALIC_FONT
            
        val_b, val_c = "", ""
        if amount != 0.0:
            if depth == 0:
                val_c = amount
            else:
                val_b = amount

        ws.append([name, val_b, val_c])
        ws.row_dimensions[current_row].height = 20
        
        cell_a = ws.cell(row=current_row, column=1)
        cell_b = ws.cell(row=current_row, column=2)
        cell_c = ws.cell(row=current_row, column=3)
        
        for cell in (cell_a, cell_b, cell_c):
            cell.font = row_font
            cell.border = NO_BORDER
            
        # Border underlines for sub-amounts
        if val_b != "" and (has_children or is_last_in_group):
            cell_b.border = THIN_BOTTOM
        
        # Double underline for totals
        if name.lower() == "total" or (depth == 0 and name.lower().startswith("total")):
            cell_a.border = DOUBLE_BOTTOM
            cell_b.border = DOUBLE_BOTTOM
            cell_c.border = DOUBLE_BOTTOM
            cell_a.fill = TOTAL_FILL
            cell_b.fill = TOTAL_FILL
            cell_c.fill = TOTAL_FILL

        if val_b != "":
            cell_b.number_format = CURRENCY_FMT
        if val_c != "":
            cell_c.number_format = CURRENCY_FMT

        cell_a.alignment = Alignment(horizontal='left', indent=depth * 2, vertical='center')
        cell_b.alignment = Alignment(horizontal='right', vertical='center')
        cell_c.alignment = Alignment(horizontal='right', vertical='center')
        
        current_row += 1
        
        # Spacer rows for readability
        if (depth == 0 or name.lower() == "total") and next_item:
            ws.append([])
            ws.row_dimensions[current_row].height = 12
            current_row += 1

    autofit_columns(ws)

def write_flat_masters_report(ws, items: list[dict], report_name: str):
    """Writes a flat database list (Ledgers, StockItems, Groups) with zebra striping."""
    if not items:
        ws.append(["No records found."])
        return

    # Determine headers based on report type
    sample = items[0]
    keys = [k for k in sample.keys() if k not in ("depth", "is_group", "amount_type", "raw_name")]
    
    # Add Headers
    ws.append([k.replace("_", " ").title() for k in keys])
    ws.row_dimensions[4].height = 24
    
    for col_idx, key in enumerate(keys, start=1):
        cell = ws.cell(row=4, column=col_idx)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        align = 'right' if key.lower() in ("amount", "closingbalance", "openingbalance", "decimalplaces") else 'left'
        cell.alignment = Alignment(horizontal=align, vertical='center')

    current_row = 5
    for idx, item in enumerate(items):
        row_data = [item.get(k, "") for k in keys]
        ws.append(row_data)
        ws.row_dimensions[current_row].height = 20
        
        is_zebra = (idx % 2 == 1)
        for col_idx, key in enumerate(keys, start=1):
            cell = ws.cell(row=current_row, column=col_idx)
            cell.font = REGULAR_FONT
            cell.border = GRID_BORDER
            if is_zebra:
                cell.fill = ZEBRA_FILL
                
            # Formats
            if key.lower() in ("amount", "closingbalance", "openingbalance"):
                cell.number_format = CURRENCY_FMT
                cell.alignment = Alignment(horizontal='right', vertical='center')
            elif key.lower() in ("decimalplaces", "baseunits", "units"):
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                cell.alignment = Alignment(horizontal='left', vertical='center')
                
        current_row += 1

    autofit_columns(ws)

def write_transaction_register(ws, items: list[dict]):
    """Writes a transaction grid register (Day Book, Sales Registers, GST reports)."""
    if not items:
        ws.append(["No transaction records found."])
        return

    headers = ["Date", "Voucher Type", "Voucher No.", "Particulars / Party", "Amount", "Narration"]
    ws.append(headers)
    ws.row_dimensions[4].height = 24
    
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=4, column=col_idx)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        align = 'right' if col_idx == 5 else ('center' if col_idx in (1, 2, 3) else 'left')
        cell.alignment = Alignment(horizontal=align, vertical='center')

    current_row = 5
    total_amount = 0.0
    
    for idx, txn in enumerate(items):
        date_str = txn.get("date", "")
        # Format date cleanly
        if len(date_str) == 8:
            try:
                date_str = datetime.strptime(date_str, "%Y%m%d").strftime("%d-%b-%Y")
            except ValueError:
                pass
                
        vch_type = txn.get("voucher_type", txn.get("type", ""))
        vch_no = txn.get("voucher_number", txn.get("number", ""))
        party = txn.get("party_ledger_name", txn.get("party", ""))
        amount = txn.get("amount", 0.0)
        narration = txn.get("narration", "")
        
        # Debits are stored as negative in Tally ledger totals, clean it for display
        display_amount = abs(amount)
        total_amount += display_amount

        ws.append([date_str, vch_type, vch_no, party, display_amount, narration])
        ws.row_dimensions[current_row].height = 22
        
        is_zebra = (idx % 2 == 1)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=current_row, column=col_idx)
            cell.font = REGULAR_FONT
            cell.border = GRID_BORDER
            if is_zebra:
                cell.fill = ZEBRA_FILL
                
            if col_idx == 5:
                cell.number_format = CURRENCY_FMT
                cell.alignment = Alignment(horizontal='right', vertical='center')
            elif col_idx in (1, 2, 3):
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                cell.alignment = Alignment(horizontal='left', vertical='center')
                
        current_row += 1

    # Totals Row
    ws.append(["Total Transactions", "", "", f"{len(items)} records", total_amount, ""])
    ws.row_dimensions[current_row].height = 24
    
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=current_row, column=col_idx)
        cell.font = BOLD_FONT
        cell.fill = TOTAL_FILL
        cell.border = DOUBLE_BOTTOM
        if col_idx == 5:
            cell.number_format = CURRENCY_FMT
            cell.alignment = Alignment(horizontal='right', vertical='center')
        elif col_idx in (1, 2, 3):
            cell.alignment = Alignment(horizontal='center', vertical='center')
        else:
            cell.alignment = Alignment(horizontal='left', vertical='center')

    autofit_columns(ws)

# --- PUBLIC EXPORTER ENGINE ---

def generate_multi_report_excel(company_name: str, reports_data: dict, layout_mode: str, output_path: str) -> str:
    """
    Core export processor: compiles reports into either a single workbook with
    multiple sheets or a compressed ZIP archive of separate excel files.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    if layout_mode == "single_sheet":
        # Create a single workbook containing all tabs
        wb = openpyxl.Workbook()
        
        # Remove default sheet
        default_sheet = wb.active
        wb.remove(default_sheet)
        
        for r_name, r_items in reports_data.items():
            # Clean worksheet name (max 31 chars, no special characters)
            sheet_title = r_name.replace("/", " ").replace("\\", " ")[:30]
            ws = wb.create_sheet(title=sheet_title)
            
            # Apply corporate header
            apply_report_header(ws, company_name, r_name)
            
            # Determine writer type
            if "Balance Sheet" in r_name or "Profit" in r_name or "Trial" in r_name or "Cash/Bank" in r_name:
                write_financial_statement(ws, r_items)
            elif "Voucher" in r_name or "Day" in r_name or "GSTR" in r_name or "Tax" in r_name:
                write_transaction_register(ws, r_items)
            else:
                write_flat_masters_report(ws, r_items, r_name)
                
        wb.save(output_path)
        logger.info(f"Multi-report workbook saved: {output_path}")
        return output_path

    else:
        # Layout mode is "multi_file": Compile separate files and compress them into a ZIP
        base_dir = os.path.dirname(output_path)
        temp_files = []
        
        for r_name, r_items in reports_data.items():
            wb = openpyxl.Workbook()
            ws = wb.active
            
            # Form clean filename
            safe_name = r_name.lower().replace(" ", "_").replace("/", "_").replace("&", "and")
            ws.title = r_name[:30]
            
            apply_report_header(ws, company_name, r_name)
            
            if "Balance Sheet" in r_name or "Profit" in r_name or "Trial" in r_name or "Cash/Bank" in r_name:
                write_financial_statement(ws, r_items)
            elif "Voucher" in r_name or "Day" in r_name or "GSTR" in r_name or "Tax" in r_name:
                write_transaction_register(ws, r_items)
            else:
                write_flat_masters_report(ws, r_items, r_name)
                
            temp_path = os.path.join(base_dir, f"{safe_name}.xlsx")
            wb.save(temp_path)
            temp_files.append((temp_path, f"{r_name.replace('/', '_')}.xlsx"))

        # Create ZIP archive
        zip_path = output_path.replace(".xlsx", ".zip")
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for file_path, archive_name in temp_files:
                zip_file.write(file_path, arcname=archive_name)
                
        # Clean up temporary individual excel files
        for file_path, _ in temp_files:
            try:
                os.remove(file_path)
            except OSError:
                pass
                
        logger.info(f"ZIP package generated at: {zip_path}")
        return zip_path

# Backward compatibility implementation
def generate_balance_sheet_excel(company_name: str, items: list[dict], output_path: str) -> str:
    """Fallback support for the original balance-sheet-only endpoint."""
    return generate_multi_report_excel(
        company_name=company_name,
        reports_data={"Balance Sheet": items},
        layout_mode="single_sheet",
        output_path=output_path
    )
