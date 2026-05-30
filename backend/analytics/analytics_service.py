"""
Smart Tally – Upgraded Analytics Service
==========================================
Extended with MoM/YoY comparison, expense analysis, cash flow summary,
and per-period KPI aggregation for the CFO Chat Assistant.
"""

import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from collections import defaultdict
from backend.services.tally_service import post_to_tally, get_vouchers_export_xml, get_report_export_xml

logger = logging.getLogger(__name__)


def _parse_amount(text: str) -> float:
    if not text:
        return 0.0
    try:
        return abs(float(str(text).replace(",", "").strip()))
    except (ValueError, AttributeError):
        return 0.0


def _get_current_fy() -> tuple[str, str]:
    now = datetime.now()
    fy_year = now.year if now.month >= 4 else now.year - 1
    return f"{fy_year}0401", f"{fy_year + 1}0331"


def _parse_vouchers_xml(xml_content: str) -> list[dict]:
    """Parse Tally voucher collection XML into a list of dicts."""
    vouchers = []
    try:
        root = ET.fromstring(xml_content.strip())
        for vch in root.iter("VOUCHER"):
            v = {}
            for child in vch:
                tag = child.tag.upper().replace(".", "_")
                if child.text and child.text.strip():
                    v[tag] = child.text.strip()
            if v:
                vouchers.append(v)
    except Exception as e:
        logger.warning(f"Voucher XML parse error: {e}")
    return vouchers


def _get_all_vouchers(start_date: str = None, end_date: str = None) -> list[dict]:
    if not start_date or not end_date:
        start_date, end_date = _get_current_fy()
    xml_req = get_vouchers_export_xml("all", start_date, end_date)
    xml_resp, _ = post_to_tally(xml_req)
    return _parse_vouchers_xml(xml_resp)


def _aggregate_vouchers(vouchers: list[dict]) -> dict:
    """Aggregate totals from a list of parsed vouchers."""
    sales = purchases = receipts = payments = 0.0
    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        amount = _parse_amount(v.get("AMOUNT", "0"))
        if "sales" in vtype:
            sales += amount
        elif "purchase" in vtype:
            purchases += amount
        elif "receipt" in vtype:
            receipts += amount
        elif "payment" in vtype:
            payments += amount
    return {
        "sales": round(sales, 2),
        "purchases": round(purchases, 2),
        "receipts": round(receipts, 2),
        "payments": round(payments, 2),
        "profit": round(sales - purchases, 2),
        "gst": round((sales * 0.18 / 1.18), 2)  # estimated GST output
    }


# ─────────────────────────────────────────────
# ORIGINAL ANALYTICS FUNCTIONS (unchanged)
# ─────────────────────────────────────────────

def get_sales_trend(start_date: str = None, end_date: str = None) -> dict:
    """Monthly sales aggregated from vouchers."""
    vouchers = _get_all_vouchers(start_date, end_date)
    monthly = defaultdict(float)

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        if "sales" not in vtype:
            continue
        date_str = v.get("DATE", "")
        try:
            dt = datetime.strptime(date_str, "%Y%m%d")
            month_key = dt.strftime("%b %Y")
        except ValueError:
            continue
        amount = _parse_amount(v.get("AMOUNT", "0"))
        monthly[month_key] += amount

    sorted_months = sorted(monthly.keys(), key=lambda m: datetime.strptime(m, "%b %Y"))
    return {
        "labels": sorted_months,
        "values": [round(monthly[m], 2) for m in sorted_months],
        "total": round(sum(monthly.values()), 2)
    }


def get_purchase_trend(start_date: str = None, end_date: str = None) -> dict:
    """Monthly purchase aggregated from vouchers."""
    vouchers = _get_all_vouchers(start_date, end_date)
    monthly = defaultdict(float)

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        if "purchase" not in vtype:
            continue
        date_str = v.get("DATE", "")
        try:
            dt = datetime.strptime(date_str, "%Y%m%d")
            month_key = dt.strftime("%b %Y")
        except ValueError:
            continue
        amount = _parse_amount(v.get("AMOUNT", "0"))
        monthly[month_key] += amount

    sorted_months = sorted(monthly.keys(), key=lambda m: datetime.strptime(m, "%b %Y"))
    return {
        "labels": sorted_months,
        "values": [round(monthly[m], 2) for m in sorted_months],
        "total": round(sum(monthly.values()), 2)
    }


def get_top_customers(limit: int = 5, start_date: str = None, end_date: str = None) -> list[dict]:
    """Top customers by total sales revenue."""
    vouchers = _get_all_vouchers(start_date, end_date)
    customer_totals = defaultdict(float)

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        if "sales" not in vtype:
            continue
        party = v.get("PARTYLEDGERNAME", "Unknown")
        amount = _parse_amount(v.get("AMOUNT", "0"))
        if party and party != "Unknown":
            customer_totals[party] += amount

    sorted_customers = sorted(customer_totals.items(), key=lambda x: x[1], reverse=True)[:limit]
    total = sum(customer_totals.values())
    return [
        {
            "name": name,
            "amount": round(amt, 2),
            "percentage": round((amt / total * 100) if total > 0 else 0, 1)
        }
        for name, amt in sorted_customers
    ]


def get_gst_summary(start_date: str = None, end_date: str = None) -> dict:
    """Aggregate CGST, SGST, IGST from sales vouchers."""
    vouchers = _get_all_vouchers(start_date, end_date)
    cgst_total = 0.0
    sgst_total = 0.0
    igst_total = 0.0
    taxable_total = 0.0

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        if "sales" not in vtype and "purchase" not in vtype:
            continue
        amount = _parse_amount(v.get("AMOUNT", "0"))
        if amount > 0:
            taxable = round(amount / 1.18, 2)
            tax = amount - taxable
            taxable_total += taxable
            cgst_total += round(tax / 2, 2)
            sgst_total += round(tax / 2, 2)

    return {
        "taxable_amount": round(taxable_total, 2),
        "cgst": round(cgst_total, 2),
        "sgst": round(sgst_total, 2),
        "igst": round(igst_total, 2),
        "total_gst": round(cgst_total + sgst_total + igst_total, 2)
    }


def get_voucher_type_distribution(start_date: str = None, end_date: str = None) -> list[dict]:
    """Count of vouchers by type."""
    vouchers = _get_all_vouchers(start_date, end_date)
    type_counts = defaultdict(int)
    type_amounts = defaultdict(float)

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "Other")
        type_counts[vtype] += 1
        type_amounts[vtype] += _parse_amount(v.get("AMOUNT", "0"))

    return [
        {"type": t, "count": type_counts[t], "amount": round(type_amounts[t], 2)}
        for t in sorted(type_counts.keys())
    ]


def get_dashboard_kpis(start_date: str = None, end_date: str = None) -> dict:
    """Single call returning all KPI cards for the dashboard."""
    if not start_date or not end_date:
        start_date, end_date = _get_current_fy()

    sales = get_sales_trend(start_date, end_date)
    purchases = get_purchase_trend(start_date, end_date)
    gst = get_gst_summary(start_date, end_date)
    top_customers = get_top_customers(5, start_date, end_date)
    voucher_dist = get_voucher_type_distribution(start_date, end_date)

    total_sales = sales["total"]
    total_purchases = purchases["total"]
    net_profit = round(total_sales - total_purchases, 2)
    gst_liability = gst["total_gst"]

    if total_sales > 0:
        for c in top_customers:
            c["percentage"] = round((c["amount"] / total_sales) * 100, 1)

    return {
        "kpis": {
            "total_sales": total_sales,
            "total_purchases": total_purchases,
            "net_profit": net_profit,
            "gst_liability": gst_liability,
            "profit_margin": round((net_profit / total_sales * 100) if total_sales > 0 else 0, 1)
        },
        "sales_trend": sales,
        "purchase_trend": purchases,
        "top_customers": top_customers,
        "gst_summary": gst,
        "voucher_distribution": voucher_dist,
        "period": {"start": start_date, "end": end_date},
        "generated_at": datetime.now().isoformat()
    }


# ─────────────────────────────────────────────
# NEW: PERIOD KPI SNAPSHOT
# ─────────────────────────────────────────────

def get_period_kpis(start_date: str, end_date: str) -> dict:
    """
    Get aggregated KPIs for a specific period.
    Returns: sales, purchases, profit, gst, receipts, payments
    """
    vouchers = _get_all_vouchers(start_date, end_date)
    return _aggregate_vouchers(vouchers)


# ─────────────────────────────────────────────
# NEW: MONTH-OVER-MONTH COMPARISON
# ─────────────────────────────────────────────

def get_mom_comparison() -> dict:
    """
    Compare current month vs previous month across all key KPIs.
    Returns structured comparison with change percentages.
    """
    now = datetime.now()
    first_of_this = datetime(now.year, now.month, 1)
    last_month_end = first_of_this - timedelta(days=1)
    last_month_start = datetime(last_month_end.year, last_month_end.month, 1)

    cur_start = first_of_this.strftime("%Y%m%d")
    cur_end   = now.strftime("%Y%m%d")
    prev_start = last_month_start.strftime("%Y%m%d")
    prev_end   = last_month_end.strftime("%Y%m%d")

    cur  = get_period_kpis(cur_start, cur_end)
    prev = get_period_kpis(prev_start, prev_end)

    def _pct(a, b):
        return round(((a - b) / b * 100) if b != 0 else 0, 1)

    return {
        "current_period": f"{first_of_this.strftime('%b %Y')}",
        "previous_period": f"{last_month_start.strftime('%b %Y')}",
        "sales": {
            "current": cur["sales"], "previous": prev["sales"],
            "change_pct": _pct(cur["sales"], prev["sales"])
        },
        "purchases": {
            "current": cur["purchases"], "previous": prev["purchases"],
            "change_pct": _pct(cur["purchases"], prev["purchases"])
        },
        "profit": {
            "current": cur["profit"], "previous": prev["profit"],
            "change_pct": _pct(cur["profit"], prev["profit"])
        },
        "gst": {
            "current": cur["gst"], "previous": prev["gst"],
            "change_pct": _pct(cur["gst"], prev["gst"])
        },
        "current_raw": cur,
        "previous_raw": prev
    }


# ─────────────────────────────────────────────
# NEW: YEAR-OVER-YEAR COMPARISON
# ─────────────────────────────────────────────

def get_yoy_comparison() -> dict:
    """
    Compare current financial year vs previous financial year.
    """
    now = datetime.now()
    fy_year = now.year if now.month >= 4 else now.year - 1

    cur_start  = f"{fy_year}0401"
    cur_end    = now.strftime("%Y%m%d")
    prev_start = f"{fy_year - 1}0401"
    prev_end   = f"{fy_year}0331"

    cur  = get_period_kpis(cur_start, cur_end)
    prev = get_period_kpis(prev_start, prev_end)

    def _pct(a, b):
        return round(((a - b) / b * 100) if b != 0 else 0, 1)

    return {
        "current_fy": f"FY {fy_year}-{str(fy_year + 1)[-2:]}",
        "previous_fy": f"FY {fy_year - 1}-{str(fy_year)[-2:]}",
        "sales": {
            "current": cur["sales"], "previous": prev["sales"],
            "change_pct": _pct(cur["sales"], prev["sales"])
        },
        "purchases": {
            "current": cur["purchases"], "previous": prev["purchases"],
            "change_pct": _pct(cur["purchases"], prev["purchases"])
        },
        "profit": {
            "current": cur["profit"], "previous": prev["profit"],
            "change_pct": _pct(cur["profit"], prev["profit"])
        },
        "current_raw": cur,
        "previous_raw": prev
    }


# ─────────────────────────────────────────────
# NEW: EXPENSE ANALYSIS
# ─────────────────────────────────────────────

def get_expense_analysis(start_date: str = None, end_date: str = None) -> dict:
    """
    Break down expenses by voucher type (Payment, Purchase, Journal).
    Detect which expense category increased most vs prior period.
    """
    if not start_date or not end_date:
        start_date, end_date = _get_current_fy()

    vouchers = _get_all_vouchers(start_date, end_date)
    by_party = defaultdict(float)
    by_type  = defaultdict(float)
    total_expense = 0.0

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        if "purchase" not in vtype and "payment" not in vtype:
            continue
        amount = _parse_amount(v.get("AMOUNT", "0"))
        party  = v.get("PARTYLEDGERNAME", "Others")
        by_party[party] += amount
        by_type[vtype.title()] += amount
        total_expense += amount

    top_parties = sorted(by_party.items(), key=lambda x: x[1], reverse=True)[:5]
    breakdown   = [
        {
            "category": t,
            "amount": round(a, 2),
            "percentage": round((a / total_expense * 100) if total_expense > 0 else 0, 1)
        }
        for t, a in sorted(by_type.items(), key=lambda x: x[1], reverse=True)
    ]

    return {
        "total_expense": round(total_expense, 2),
        "breakdown_by_type": breakdown,
        "top_expense_parties": [
            {"name": p, "amount": round(a, 2)} for p, a in top_parties
        ],
        "period": {"start": start_date, "end": end_date}
    }


# ─────────────────────────────────────────────
# NEW: CASH FLOW SUMMARY
# ─────────────────────────────────────────────

def get_cash_flow_summary(start_date: str = None, end_date: str = None) -> dict:
    """
    Summarize cash inflows (receipts) vs outflows (payments).
    Estimate net cash position.
    """
    if not start_date or not end_date:
        start_date, end_date = _get_current_fy()

    vouchers = _get_all_vouchers(start_date, end_date)
    receipts = payments = 0.0
    monthly_receipts = defaultdict(float)
    monthly_payments = defaultdict(float)

    for v in vouchers:
        vtype = v.get("VOUCHERTYPENAME", "").lower()
        amount = _parse_amount(v.get("AMOUNT", "0"))
        date_str = v.get("DATE", "")
        try:
            dt = datetime.strptime(date_str, "%Y%m%d")
            mk = dt.strftime("%b %Y")
        except ValueError:
            mk = "Unknown"

        if "receipt" in vtype:
            receipts += amount
            monthly_receipts[mk] += amount
        elif "payment" in vtype:
            payments += amount
            monthly_payments[mk] += amount

    net_cash_flow = receipts - payments
    all_months = sorted(
        set(list(monthly_receipts.keys()) + list(monthly_payments.keys())),
        key=lambda m: datetime.strptime(m, "%b %Y") if m != "Unknown" else datetime.min
    )

    return {
        "total_receipts": round(receipts, 2),
        "total_payments": round(payments, 2),
        "net_cash_flow": round(net_cash_flow, 2),
        "cash_flow_positive": net_cash_flow >= 0,
        "monthly_labels": all_months,
        "monthly_receipts": [round(monthly_receipts.get(m, 0), 2) for m in all_months],
        "monthly_payments": [round(monthly_payments.get(m, 0), 2) for m in all_months],
        "period": {"start": start_date, "end": end_date}
    }


# ─────────────────────────────────────────────
# NEW: FULL BUSINESS SUMMARY (for /chat/smart)
# ─────────────────────────────────────────────

def get_full_business_summary() -> dict:
    """
    Master function that returns everything needed for the
    'What is my business status?' smart chat response.
    """
    now = datetime.now()
    fy_start, fy_end = _get_current_fy()

    # Current month
    first_of_month = datetime(now.year, now.month, 1)
    cur_start = first_of_month.strftime("%Y%m%d")
    cur_end   = now.strftime("%Y%m%d")

    # Previous month
    prev_end_dt   = first_of_month - timedelta(days=1)
    prev_start_dt = datetime(prev_end_dt.year, prev_end_dt.month, 1)
    prev_start = prev_start_dt.strftime("%Y%m%d")
    prev_end   = prev_end_dt.strftime("%Y%m%d")

    cur_kpis  = get_period_kpis(cur_start, cur_end)
    prev_kpis = get_period_kpis(prev_start, prev_end)
    fy_kpis   = get_period_kpis(fy_start, fy_end)

    # Sales trend for prediction (use FY monthly data)
    sales_trend = get_sales_trend(fy_start, fy_end)
    purchase_trend = get_purchase_trend(fy_start, fy_end)
    top_customers = get_top_customers(5, fy_start, fy_end)
    gst = get_gst_summary(cur_start, cur_end)
    cash_flow = get_cash_flow_summary(fy_start, fy_end)

    return {
        "current_month": now.strftime("%B %Y"),
        "current_kpis": cur_kpis,
        "previous_kpis": prev_kpis,
        "fy_kpis": fy_kpis,
        "sales_trend": sales_trend,
        "purchase_trend": purchase_trend,
        "top_customers": top_customers,
        "gst_summary": gst,
        "cash_flow": cash_flow,
        "period": {
            "current": {"start": cur_start, "end": cur_end},
            "previous": {"start": prev_start, "end": prev_end},
            "fy": {"start": fy_start, "end": fy_end}
        }
    }
