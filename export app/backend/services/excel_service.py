import openpyxl
from openpyxl.styles import Font, Alignment, Border, Side
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

def generate_balance_sheet_excel(company_name: str, items: list[dict], output_path: str) -> str:
    """
    Generates a professionally formatted Excel sheet matching the exact Tally
    Detailed Balance Sheet View layout (italic sub-items, bold main groups,
    blank rows between groups, thin sub-amount underlines).
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Balance Sheet"
    ws.views.sheetView[0].showGridLines = True

    # ── Fonts ──────────────────────────────────────────────────────────────
    title_font    = Font(name='Arial', size=14, bold=True,  color='000000')
    subtitle_font = Font(name='Arial', size=10, italic=True, color='555555')
    hdr_font      = Font(name='Arial', size=11, bold=True,  color='000000')
    bold_font     = Font(name='Arial', size=11, bold=True,  color='000000')
    italic_font   = Font(name='Arial', size=11, italic=True, color='000000')

    # ── Borders ────────────────────────────────────────────────────────────
    thin_bottom  = Border(bottom=Side(style='thin', color='000000'))
    no_border    = Border()

    # ── Row 1: Company name ────────────────────────────────────────────────
    ws.append([company_name])
    ws.cell(row=1, column=1).font = title_font
    ws.row_dimensions[1].height = 24

    # ── Row 2: Subtitle ────────────────────────────────────────────────────
    ws.append([f"Detailed Balance Sheet View | As on {datetime.now().strftime('%d-%b-%Y')}"])
    ws.cell(row=2, column=1).font = subtitle_font
    ws.row_dimensions[2].height = 18

    # ── Row 3: Empty spacer ────────────────────────────────────────────────
    ws.append([])
    ws.row_dimensions[3].height = 12

    # ── Row 4: Headers ─────────────────────────────────────────────────────
    ws.append(["Particulars", "", "Amount"])
    for col_idx in (1, 2, 3):
        cell = ws.cell(row=4, column=col_idx)
        cell.font   = hdr_font
        cell.border = thin_bottom
        cell.alignment = Alignment(
            horizontal='left'  if col_idx == 1 else 'right',
            vertical='center'
        )

    current_row = 5

    # ── Pre-filter: remove structural noise ─────────────────────────────────
    SKIP_NAMES = {"sources of funds:", "application of funds:"}
    visible = []
    for item in items:
        n  = item["name"].strip()
        nl = n.lower()
        if not n:
            continue
        if nl in SKIP_NAMES and item["amount"] == 0.0:
            continue
        if nl == "total" and item["amount"] == 0.0:
            continue
        visible.append(item)

    # ── Main render loop ────────────────────────────────────────────────────
    for vi, item in enumerate(visible):
        name   = item["name"]
        amount = item["amount"]
        depth  = item["depth"]

        next_item  = visible[vi + 1] if vi < len(visible) - 1 else None
        next_depth = next_item["depth"] if next_item else -1

        has_children    = next_item is not None and next_depth > depth
        is_last_in_group = (next_item is None) or (next_depth < depth)

        # ── Font: bold for depth-0, italic for everything else ──────────────
        row_font = bold_font if depth == 0 else italic_font

        # ── Amount columns ─────────────────────────────────────────────────
        val_b, val_c = "", ""
        if amount != 0.0:
            if depth == 0:
                val_c = amount          # main amount → col C
            else:
                val_b = amount          # sub amount  → col B

        # ── Write the data row ─────────────────────────────────────────────
        ws.append([name, val_b, val_c])
        ws.row_dimensions[current_row].height = 20

        cell_a = ws.cell(row=current_row, column=1)
        cell_b = ws.cell(row=current_row, column=2)
        cell_c = ws.cell(row=current_row, column=3)

        # Fonts
        cell_a.font = row_font
        cell_b.font = row_font
        cell_c.font = row_font

        # Thin bottom border on col B (sub-amount) for group subtotals & last children
        # — matches the classic accounting ledger underline style
        if val_b != "" and (has_children or is_last_in_group):
            cell_b.border = thin_bottom
        else:
            cell_b.border = no_border
        cell_a.border = no_border
        cell_c.border = no_border

        # Number format: positive black, negative red with minus sign
        num_fmt = '#,##0.00;[Red]-#,##0.00;"-";@'
        if val_b != "":
            cell_b.number_format = num_fmt
        if val_c != "":
            cell_c.number_format = num_fmt

        # Indentation (depth × 2 native Excel indent units)
        cell_a.alignment = Alignment(horizontal='left', indent=depth * 2, vertical='center')
        cell_b.alignment = Alignment(horizontal='right', vertical='center')
        cell_c.alignment = Alignment(horizontal='right', vertical='center')

        current_row += 1

        # ── Blank row rules ─────────────────────────────────────────────────
        # Add a blank row AFTER this item if:
        #   • it is a main group (depth 0) or a sub-group label (depth 1), OR
        #   • it is the last item before returning to a shallower hierarchy level
        add_blank = (depth <= 1) or is_last_in_group

        if add_blank:
            ws.append([])
            ws.row_dimensions[current_row].height = 12
            current_row += 1

    # ── Auto-fit column widths (skip title rows) ───────────────────────────
    for col in ws.columns:
        col_letter = col[0].column_letter
        max_len = 0
        for cell in col:
            if cell.row < 4:
                continue
            val_str = str(cell.value or '')
            indent_bonus = (cell.alignment.indent or 0) * 2.2
            total_len = len(val_str) + indent_bonus
            if total_len > max_len:
                max_len = total_len
        ws.column_dimensions[col_letter].width = max(max_len + 4, 16)

    wb.save(output_path)
    logger.info(f"Balance sheet saved: {output_path}")
    return output_path
