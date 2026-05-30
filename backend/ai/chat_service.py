"""
Smart Tally – Upgraded AI Chat Service
=======================================
Transforms the AI Chat into a full CFO Assistant by enriching every
response with live Tally data, month-over-month comparisons, AI-predicted
forecasts, and smart business alerts — all returned in a single rich
JSON payload for inline rendering inside the chat bubble.
"""

import os
import re
import json
import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# GEMINI AI SETUP (optional)
# ─────────────────────────────────────────────
GEMINI_AVAILABLE = False
gemini_model = None

try:
    import google.generativeai as genai
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if api_key:
        genai.configure(api_key=api_key)
        gemini_model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            system_instruction="""You are Smart Tally — an expert AI-powered CFO Assistant for Tally ERP.
Your job is to understand accounting commands and either:
1. Answer analytical questions about business data
2. Convert natural language commands to structured JSON actions

Always respond in JSON format with this exact structure:
{
  "intent": "business_summary|gst_summary|sales_report|top_customers|prediction|comparison|expense_analysis|ledger_query|stock_query|cash_flow|create_voucher|create_ledger|create_stock_item|unknown",
  "message": "Human-readable response in markdown format",
  "action": {"type": "fetch_data|create_voucher|create_ledger|create_stock_item|none", "parameters": {}},
  "tally_xml": null
}

For voucher creation, extract: party name, amount, date, voucher type (Sales/Purchase/Receipt/Payment).
For ledger creation, extract: name, parent group, opening balance.
For stock item creation, extract: name, parent group, base units, opening qty, opening rate.
For reports, extract: report type, date range.

Use Indian number formatting (₹L for lakhs, ₹K for thousands).
Be concise, professional, and insightful."""
        )
        GEMINI_AVAILABLE = True
        logger.info("Gemini AI initialized successfully for Smart Tally CFO mode.")
    else:
        logger.info("GEMINI_API_KEY not set. Using Smart Rule-Based CFO engine.")
except Exception as e:
    logger.warning(f"Gemini AI init failed: {e}. Falling back to rule-based engine.")


# ─────────────────────────────────────────────
# PATTERN MATCHERS
# ─────────────────────────────────────────────

AMOUNT_PATTERN = re.compile(r'(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)', re.IGNORECASE)
PARTY_PATTERN  = re.compile(r'(?:for|to|from|with|by)\s+([A-Za-z][A-Za-z0-9\s&\-\.]{2,40}?)(?:\s+(?:of|worth|amount|rs|₹|\d)|$)', re.IGNORECASE)

INTENT_MAP = {
    "business_summary":  ["business status", "business summary", "how is my business", "company overview", "overall performance", "business health"],
    "gst_summary":       ["gst", "tax summary", "cgst", "sgst", "igst", "gstr", "tax filing"],
    "sales_report":      ["sales report", "sales trend", "revenue trend", "monthly sales", "show sales"],
    "top_customers":     ["top customer", "best customer", "highest buyer", "biggest client", "customer ranking", "top 5 customer"],
    "prediction":        ["predict", "forecast", "next month", "future", "projection", "will i have profit", "expected sales"],
    "comparison":        ["compare", "vs last month", "vs last year", "month over month", "year over year", "mom", "yoy", "this month vs"],
    "expense_analysis":  ["expense", "expenditure", "cost increase", "which cost", "spending", "payment breakdown"],
    "cash_flow":         ["cash flow", "cash position", "inflow outflow", "receipt vs payment", "liquidity"],
    "ledger_query":      ["ledger balance", "outstanding", "receivable", "payable", "account balance"],
    "stock_query":       ["stock", "inventory", "item", "product"],
    "create_voucher":    ["create", "add", "make", "post", "record", "book", "enter"],
    "create_ledger":     ["create ledger", "add ledger", "new ledger", "create party", "add party"],
    "create_stock_item": ["create stock item", "add stock item", "new stock item", "create item", "add item"],
}

VOUCHER_KEYWORDS = {
    "sales":    ["sale", "sold", "invoice", "billed", "supply"],
    "purchase": ["purchase", "bought", "buy", "procure", "vendor"],
    "receipt":  ["received", "receipt", "collect", "paid by"],
    "payment":  ["paid", "payment", "pay", "expense"],
    "journal":  ["journal", "adjust", "transfer"],
    "contra":   ["contra", "bank transfer", "withdraw", "deposit"]
}


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def _extract_amount(text: str) -> float:
    match = AMOUNT_PATTERN.search(text)
    if match:
        return float(match.group(1).replace(",", ""))
    return 0.0


def _extract_party(text: str) -> str:
    match = PARTY_PATTERN.search(text)
    if match:
        return match.group(1).strip().title()
    return "Suspense Ledger"


def _extract_ledger_entities(text: str) -> dict:
    """Rule-based fallback for ledger entity extraction."""
    text_lower = text.lower()
    name = _extract_party(text)
    if name == "Suspense Ledger" and "ledger " in text_lower:
        parts = text_lower.split("ledger ", 1)
        if len(parts) > 1:
            name = parts[1].split(" under")[0].split(" with")[0].strip().title()
            
    parent = "Sundry Debtors"
    if "under " in text_lower:
        parts = text_lower.split("under ", 1)
        if len(parts) > 1:
            parent = parts[1].split(" with")[0].strip().title()
            
    amount = _extract_amount(text)
    
    return {
        "name": name,
        "parent": parent,
        "opening_balance": amount
    }


def _extract_stock_item_entities(text: str) -> dict:
    """Rule-based fallback for stock item entity extraction."""
    text_lower = text.lower()
    name = "New Item"
    if "item " in text_lower:
        parts = text_lower.split("item ", 1)
        if len(parts) > 1:
            name = parts[1].split(" under")[0].split(" with")[0].strip().title()
            
    parent = "Primary"
    if "under " in text_lower:
        parts = text_lower.split("under ", 1)
        if len(parts) > 1:
            parent = parts[1].split(" with")[0].strip().title()
            
    qty = 0.0
    rate = 0.0
    units = "Nos"
    
    qty_match = re.search(r'(\d+(?:\.\d+)?)\s*(nos|kgs|box|pcs)', text_lower)
    if qty_match:
        qty = float(qty_match.group(1))
        units = qty_match.group(2).title()
        
    rate_match = re.search(r'(?:at|₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)', text_lower)
    if rate_match:
        rate = float(rate_match.group(1).replace(",", ""))
    else:
        amount = _extract_amount(text)
        if amount and qty > 0 and amount != qty:
            rate = amount
        elif amount and qty == 0:
            rate = amount
            qty = 1.0

    return {
        "name": name,
        "parent": parent,
        "base_units": units,
        "opening_qty": qty,
        "opening_rate": rate
    }


def _detect_intent(text: str) -> str:
    text_lower = text.lower()
    for intent, keywords in INTENT_MAP.items():
        if any(kw in text_lower for kw in keywords):
            return intent
    return "unknown"


def _detect_voucher_type(text: str) -> str:
    text_lower = text.lower()
    for vtype, keywords in VOUCHER_KEYWORDS.items():
        if any(kw in text_lower for kw in keywords):
            return vtype.title()
    return "Sales"


def _get_date_range(text: str) -> tuple[str, str]:
    now = datetime.now()
    text_lower = text.lower()
    if "last month" in text_lower:
        from datetime import timedelta
        first_of_this = datetime(now.year, now.month, 1)
        prev_end = first_of_this - timedelta(days=1)
        prev_start = datetime(prev_end.year, prev_end.month, 1)
        return prev_start.strftime("%Y%m%d"), prev_end.strftime("%Y%m%d")
    elif "this month" in text_lower:
        start = datetime(now.year, now.month, 1)
        return start.strftime("%Y%m%d"), now.strftime("%Y%m%d")
    elif "last year" in text_lower:
        start = datetime(now.year - 1, 4, 1)
        end   = datetime(now.year, 3, 31)
        return start.strftime("%Y%m%d"), end.strftime("%Y%m%d")
    else:
        fy_year = now.year if now.month >= 4 else now.year - 1
        return f"{fy_year}0401", now.strftime("%Y%m%d")


def _fmt_inr(amount: float) -> str:
    if amount >= 100_000:
        return f"₹{amount / 100_000:.2f}L"
    elif amount >= 1_000:
        return f"₹{amount / 1_000:.0f}K"
    return f"₹{amount:,.0f}"


def _pct_label(pct: float) -> str:
    arrow = "↑" if pct >= 0 else "↓"
    return f"{arrow}{abs(pct):.1f}%"


# ─────────────────────────────────────────────
# VOUCHER XML BUILDER
# ─────────────────────────────────────────────

def _build_voucher_xml(company_name: str, vch_type: str, party: str, amount: float, date: str) -> str:
    entries = []
    if vch_type == "Sales":
        entries = [
            {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
            {"ledger_name": "Sales Account", "is_deemed_positive": "No", "amount": amount}
        ]
    elif vch_type == "Purchase":
        entries = [
            {"ledger_name": "Purchase Account", "is_deemed_positive": "Yes", "amount": -amount},
            {"ledger_name": party, "is_deemed_positive": "No", "amount": amount}
        ]
    elif vch_type == "Receipt":
        entries = [
            {"ledger_name": "HDFC Bank Current Account", "is_deemed_positive": "Yes", "amount": -amount},
            {"ledger_name": party, "is_deemed_positive": "No", "amount": amount}
        ]
    elif vch_type == "Payment":
        entries = [
            {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
            {"ledger_name": "Petty Cash Hand", "is_deemed_positive": "No", "amount": amount}
        ]
    else:
        entries = [
            {"ledger_name": party, "is_deemed_positive": "Yes", "amount": -amount},
            {"ledger_name": "Suspense Ledger", "is_deemed_positive": "No", "amount": amount}
        ]

    entries_xml = "".join([f"""
              <ALLLEDGERENTRIES.LIST>
                <LEDGERNAME>{e['ledger_name']}</LEDGERNAME>
                <ISDEEMEDPOSITIVE>{e['is_deemed_positive']}</ISDEEMEDPOSITIVE>
                <AMOUNT>{e['amount']:.2f}</AMOUNT>
              </ALLLEDGERENTRIES.LIST>""" for e in entries])

    vch_no = f"CHAT-{datetime.now().strftime('%H%M%S')}"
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
          <NARRATION>Created via Smart Tally CFO Assistant</NARRATION>
          {entries_xml}
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>"""


# ─────────────────────────────────────────────
# SMART INTENT HANDLERS (Rich Data Responses)
# ─────────────────────────────────────────────

def _handle_business_summary(company_name: str) -> dict:
    """Full business snapshot with KPIs, predictions, and alerts."""
    try:
        from backend.analytics.analytics_service import get_full_business_summary
        from backend.ai.prediction_engine import (
            predict_next_month_sales, predict_next_month_profit,
            detect_business_alerts, _pct_change, _fmt_inr
        )

        biz = get_full_business_summary()
        cur = biz["current_kpis"]
        prev = biz["previous_kpis"]
        sales_values = biz["sales_trend"]["values"]
        purchase_values = biz["purchase_trend"]["values"]

        # Predictions
        sales_pred  = predict_next_month_sales(sales_values)
        profit_pred = predict_next_month_profit(sales_values, purchase_values)

        # Alerts
        alerts = detect_business_alerts(
            current_sales=cur["sales"],       prev_sales=prev["sales"],
            current_expenses=cur["payments"], prev_expenses=prev["payments"],
            current_purchases=cur["purchases"], prev_purchases=prev["purchases"],
            cash_balance=biz["cash_flow"]["total_receipts"] - biz["cash_flow"]["total_payments"],
            avg_expense=prev["purchases"] or 1
        )

        sales_pct  = _pct_change(cur["sales"], prev["sales"])
        profit_pct = _pct_change(cur["profit"], prev["profit"])
        exp_pct    = _pct_change(cur["purchases"], prev["purchases"])

        month = biz["current_month"]
        msg = (
            f"**📊 Business Summary — {month}**\n\n"
            f"**Revenue:** {_fmt_inr(cur['sales'])} {_pct_label(sales_pct)}\n"
            f"**Expenses:** {_fmt_inr(cur['purchases'])} {_pct_label(exp_pct)}\n"
            f"**Net Profit:** {_fmt_inr(cur['profit'])} {_pct_label(profit_pct)}\n\n"
            f"**📈 Insight:** {'Profit improved due to controlled expenses.' if profit_pct >= 0 else 'Profit declined — review expense categories.'}\n\n"
            f"**🔮 Prediction:** Next month expected profit: {profit_pred['formatted']} ({profit_pred['change_label']})\n\n"
        )

        return {
            "intent": "business_summary",
            "message": msg,
            "data": {
                "sales": cur["sales"], "purchases": cur["purchases"],
                "profit": cur["profit"], "gst": cur["gst"],
                "sales_change": sales_pct, "profit_change": profit_pct,
                "expense_change": exp_pct,
                "month": month
            },
            "chart": {
                "type": "bar",
                "labels": biz["sales_trend"]["labels"][-6:],
                "values": biz["sales_trend"]["values"][-6:],
                "values2": biz["purchase_trend"]["values"][-6:],
                "label1": "Sales",
                "label2": "Purchases"
            },
            "table": [
                {"Metric": "Revenue", "Value": _fmt_inr(cur["sales"]), "vs Last Month": _pct_label(sales_pct)},
                {"Metric": "Expenses", "Value": _fmt_inr(cur["purchases"]), "vs Last Month": _pct_label(exp_pct)},
                {"Metric": "Net Profit", "Value": _fmt_inr(cur["profit"]), "vs Last Month": _pct_label(profit_pct)},
                {"Metric": "GST Liability", "Value": _fmt_inr(cur["gst"]), "vs Last Month": "—"},
            ],
            "alerts": alerts,
            "prediction": {
                "label": "Next Month Profit",
                "value": profit_pred["predicted_value"],
                "formatted": profit_pred["formatted"],
                "change_pct": profit_pred["change_pct"],
                "change_label": profit_pred["change_label"],
                "confidence": profit_pred["confidence"],
                "basis": profit_pred["basis"]
            },
            "action": {"type": "none", "parameters": {}},
            "tally_xml": None
        }
    except Exception as e:
        logger.error(f"Business summary error: {e}")
        return _error_response(f"Could not fetch business summary: {str(e)}")


def _handle_gst_summary(message: str) -> dict:
    """GST breakdown table in the chat bubble."""
    try:
        from backend.analytics.analytics_service import get_gst_summary
        start_date, end_date = _get_date_range(message)
        gst = get_gst_summary(start_date, end_date)

        total = gst["total_gst"]
        msg = (
            f"**📋 GST Summary**\n\n"
            f"Taxable Amount: **{_fmt_inr(gst['taxable_amount'])}**\n"
            f"Total GST Liability: **{_fmt_inr(total)}**\n"
            f"(CGST: {_fmt_inr(gst['cgst'])} · SGST: {_fmt_inr(gst['sgst'])} · IGST: {_fmt_inr(gst['igst'])})"
        )

        return {
            "intent": "gst_summary",
            "message": msg,
            "data": gst,
            "table": [
                {"Component": "Taxable Amount", "Amount": _fmt_inr(gst["taxable_amount"])},
                {"Component": "CGST (Output)", "Amount": _fmt_inr(gst["cgst"])},
                {"Component": "SGST (Output)", "Amount": _fmt_inr(gst["sgst"])},
                {"Component": "IGST (Output)", "Amount": _fmt_inr(gst["igst"])},
                {"Component": "Total GST Liability", "Amount": _fmt_inr(total)},
            ],
            "chart": {
                "type": "donut",
                "labels": ["CGST", "SGST", "IGST"],
                "values": [gst["cgst"], gst["sgst"], gst["igst"]]
            },
            "alerts": [{"level": "info", "icon": "📋", "text": f"Filing period: {start_date[:6]} → {end_date[:6]}. Ensure returns are filed on time."}],
            "prediction": None,
            "action": {"type": "fetch_data", "parameters": {"report": "gst_summary", "start_date": start_date, "end_date": end_date}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"GST fetch error: {str(e)}")


def _handle_sales_report(message: str) -> dict:
    """Monthly sales trend chart inline."""
    try:
        from backend.analytics.analytics_service import get_sales_trend, get_purchase_trend
        from backend.ai.prediction_engine import predict_next_month_sales
        start_date, end_date = _get_date_range(message)
        sales = get_sales_trend(start_date, end_date)
        purchases = get_purchase_trend(start_date, end_date)
        pred = predict_next_month_sales(sales["values"])

        table_rows = [
            {"Month": label, "Sales": _fmt_inr(val), "Purchases": _fmt_inr(purchases["values"][i] if i < len(purchases["values"]) else 0)}
            for i, (label, val) in enumerate(zip(sales["labels"], sales["values"]))
        ]

        return {
            "intent": "sales_report",
            "message": (
                f"**📈 Sales Trend Report**\n\n"
                f"Total Sales: **{_fmt_inr(sales['total'])}**\n"
                f"**🔮 Next Month Forecast:** {pred['formatted']} ({pred['change_label']})"
            ),
            "data": {"total_sales": sales["total"], "total_purchases": purchases["total"]},
            "table": table_rows,
            "chart": {
                "type": "line",
                "labels": sales["labels"],
                "values": sales["values"],
                "values2": purchases["values"],
                "label1": "Sales",
                "label2": "Purchases"
            },
            "alerts": [],
            "prediction": {
                "label": "Next Month Sales",
                "value": pred["predicted_value"],
                "formatted": pred["formatted"],
                "change_pct": pred["change_pct"],
                "change_label": pred["change_label"],
                "confidence": pred["confidence"],
                "basis": pred["basis"]
            },
            "action": {"type": "fetch_data", "parameters": {"report": "sales", "start_date": start_date}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Sales report error: {str(e)}")


def _handle_top_customers(message: str) -> dict:
    """Top customers table."""
    try:
        from backend.analytics.analytics_service import get_top_customers
        import re
        n_match = re.search(r'\d+', message)
        limit = int(n_match.group()) if n_match else 5
        limit = min(limit, 10)
        start_date, end_date = _get_date_range(message)
        customers = get_top_customers(limit, start_date, end_date)

        return {
            "intent": "top_customers",
            "message": f"**👥 Top {limit} Customers by Revenue**",
            "data": {"count": len(customers)},
            "table": [
                {"#": i + 1, "Customer": c["name"], "Revenue": _fmt_inr(c["amount"]), "Share": f"{c['percentage']}%"}
                for i, c in enumerate(customers)
            ],
            "chart": {
                "type": "donut",
                "labels": [c["name"].split()[0] for c in customers],
                "values": [c["amount"] for c in customers]
            },
            "alerts": [],
            "prediction": None,
            "action": {"type": "fetch_data", "parameters": {"report": "top_customers"}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Top customers error: {str(e)}")


def _handle_prediction(message: str) -> dict:
    """Predict next month sales, profit, and cash flow."""
    try:
        from backend.analytics.analytics_service import get_sales_trend, get_purchase_trend
        from backend.ai.prediction_engine import predict_next_month_sales, predict_next_month_profit

        now = datetime.now()
        fy_year = now.year if now.month >= 4 else now.year - 1
        fy_start = f"{fy_year}0401"
        fy_end = now.strftime("%Y%m%d")

        sales = get_sales_trend(fy_start, fy_end)
        purchases = get_purchase_trend(fy_start, fy_end)

        sales_pred  = predict_next_month_sales(sales["values"])
        profit_pred = predict_next_month_profit(sales["values"], purchases["values"])

        next_month = (datetime(now.year, now.month, 1) if now.month < 12
                      else datetime(now.year + 1, 1, 1))
        next_month_name = (datetime(now.year, now.month + 1, 1) if now.month < 12
                           else datetime(now.year + 1, 1, 1)).strftime("%B %Y")

        msg = (
            f"**🔮 AI Forecast — {next_month_name}**\n\n"
            f"Expected Sales: **{sales_pred['formatted']}** ({sales_pred['change_label']})\n"
            f"Expected Profit: **{profit_pred['formatted']}** ({profit_pred['change_label']})\n\n"
            f"Confidence: **{sales_pred['confidence'].title()}**\n"
            f"*{sales_pred['basis']}*"
        )

        return {
            "intent": "prediction",
            "message": msg,
            "data": {
                "predicted_sales": sales_pred["predicted_value"],
                "predicted_profit": profit_pred["predicted_value"]
            },
            "table": [
                {"Metric": "Expected Sales", "Value": sales_pred["formatted"], "Change": sales_pred["change_label"], "Confidence": sales_pred["confidence"].title()},
                {"Metric": "Expected Profit", "Value": profit_pred["formatted"], "Change": profit_pred["change_label"], "Confidence": profit_pred["confidence"].title()},
            ],
            "chart": {
                "type": "line",
                "labels": sales["labels"] + [next_month_name],
                "values": sales["values"] + [sales_pred["predicted_value"]],
                "label1": "Sales (Actual + Forecast)",
                "forecast_start_index": len(sales["values"])
            },
            "alerts": [{"level": "info", "icon": "🤖", "text": f"Prediction uses {len(sales['values'])} months of data via moving average + linear regression."}],
            "prediction": {
                "label": f"Next Month ({next_month_name}) Profit",
                "value": profit_pred["predicted_value"],
                "formatted": profit_pred["formatted"],
                "change_pct": profit_pred["change_pct"],
                "change_label": profit_pred["change_label"],
                "confidence": profit_pred["confidence"],
                "basis": profit_pred["basis"]
            },
            "action": {"type": "none", "parameters": {}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Prediction error: {str(e)}")


def _handle_comparison(message: str) -> dict:
    """Month-over-month or year-over-year comparison."""
    try:
        text_lower = message.lower()
        if "year" in text_lower:
            from backend.analytics.analytics_service import get_yoy_comparison
            comp = get_yoy_comparison()
            title = f"📅 YoY: {comp['previous_fy']} → {comp['current_fy']}"
        else:
            from backend.analytics.analytics_service import get_mom_comparison
            comp = get_mom_comparison()
            title = f"📅 MoM: {comp['previous_period']} → {comp['current_period']}"

        table_rows = [
            {"Metric": "Sales",
             "Previous": _fmt_inr(comp["sales"]["previous"]),
             "Current": _fmt_inr(comp["sales"]["current"]),
             "Change": _pct_label(comp["sales"]["change_pct"])},
            {"Metric": "Purchases",
             "Previous": _fmt_inr(comp["purchases"]["previous"]),
             "Current": _fmt_inr(comp["purchases"]["current"]),
             "Change": _pct_label(comp["purchases"]["change_pct"])},
            {"Metric": "Net Profit",
             "Previous": _fmt_inr(comp["profit"]["previous"]),
             "Current": _fmt_inr(comp["profit"]["current"]),
             "Change": _pct_label(comp["profit"]["change_pct"])},
        ]

        insight = []
        if comp["sales"]["change_pct"] >= 10:
            insight.append(f"Sales grew strongly by {comp['sales']['change_pct']}%.")
        elif comp["sales"]["change_pct"] <= -10:
            insight.append(f"Sales declined {abs(comp['sales']['change_pct'])}% — review pipeline.")
        if comp["profit"]["change_pct"] >= 0:
            insight.append("Profitability is improving.")
        else:
            insight.append("Profitability under pressure — control costs.")

        msg = f"**{title}**\n\n" + "\n".join(insight)

        return {
            "intent": "comparison",
            "message": msg,
            "data": comp,
            "table": table_rows,
            "chart": {
                "type": "bar",
                "labels": ["Sales", "Purchases", "Profit"],
                "values": [comp["sales"]["previous"], comp["purchases"]["previous"], comp["profit"]["previous"]],
                "values2": [comp["sales"]["current"], comp["purchases"]["current"], comp["profit"]["current"]],
                "label1": comp.get("previous_period", comp.get("previous_fy", "Previous")),
                "label2": comp.get("current_period", comp.get("current_fy", "Current"))
            },
            "alerts": [],
            "prediction": None,
            "action": {"type": "none", "parameters": {}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Comparison error: {str(e)}")


def _handle_expense_analysis(message: str) -> dict:
    """Expense breakdown and increase detection."""
    try:
        from backend.analytics.analytics_service import get_expense_analysis
        start_date, end_date = _get_date_range(message)
        exp = get_expense_analysis(start_date, end_date)

        biggest = exp["breakdown_by_type"][0] if exp["breakdown_by_type"] else None
        insight = f"Largest expense category: **{biggest['category']}** ({biggest['percentage']}%)" if biggest else ""

        table_rows = [
            {"Category": b["category"], "Amount": _fmt_inr(b["amount"]), "Share": f"{b['percentage']}%"}
            for b in exp["breakdown_by_type"]
        ] + [
            {"Category": "─── Top Vendors ───", "Amount": "", "Share": ""}
        ] + [
            {"Category": p["name"], "Amount": _fmt_inr(p["amount"]), "Share": ""}
            for p in exp["top_expense_parties"]
        ]

        return {
            "intent": "expense_analysis",
            "message": f"**💸 Expense Analysis**\n\nTotal: **{_fmt_inr(exp['total_expense'])}**\n{insight}",
            "data": exp,
            "table": [r for r in table_rows if r["Amount"] != ""],
            "chart": {
                "type": "donut",
                "labels": [b["category"] for b in exp["breakdown_by_type"]],
                "values": [b["amount"] for b in exp["breakdown_by_type"]]
            },
            "alerts": [
                {"level": "warning", "icon": "📊", "text": f"Top vendor: {exp['top_expense_parties'][0]['name']} — {_fmt_inr(exp['top_expense_parties'][0]['amount'])}"}
            ] if exp["top_expense_parties"] else [],
            "prediction": None,
            "action": {"type": "fetch_data", "parameters": {"report": "expense_analysis"}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Expense analysis error: {str(e)}")


def _handle_cash_flow(message: str) -> dict:
    """Cash flow summary."""
    try:
        from backend.analytics.analytics_service import get_cash_flow_summary
        start_date, end_date = _get_date_range(message)
        cf = get_cash_flow_summary(start_date, end_date)

        net = cf["net_cash_flow"]
        status = "positive 🟢" if net >= 0 else "negative 🔴"
        msg = (
            f"**💰 Cash Flow Summary**\n\n"
            f"Total Receipts: **{_fmt_inr(cf['total_receipts'])}**\n"
            f"Total Payments: **{_fmt_inr(cf['total_payments'])}**\n"
            f"Net Cash Flow: **{_fmt_inr(net)}** ({status})"
        )

        return {
            "intent": "cash_flow",
            "message": msg,
            "data": cf,
            "table": [
                {"Item": "Total Receipts (Inflow)", "Amount": _fmt_inr(cf["total_receipts"])},
                {"Item": "Total Payments (Outflow)", "Amount": _fmt_inr(cf["total_payments"])},
                {"Item": "Net Cash Flow", "Amount": _fmt_inr(net)},
            ],
            "chart": {
                "type": "bar",
                "labels": cf["monthly_labels"],
                "values": cf["monthly_receipts"],
                "values2": cf["monthly_payments"],
                "label1": "Receipts",
                "label2": "Payments"
            },
            "alerts": [
                {"level": "danger" if net < 0 else "info", "icon": "💸",
                 "text": f"Net cash flow is {'negative' if net < 0 else 'positive'}: {_fmt_inr(net)}"}
            ],
            "prediction": None,
            "action": {"type": "fetch_data", "parameters": {"report": "cash_flow"}},
            "tally_xml": None
        }
    except Exception as e:
        return _error_response(f"Cash flow error: {str(e)}")


def _handle_create_voucher(message: str, company_name: str) -> dict:
    vch_type = _detect_voucher_type(message)
    party    = _extract_party(message)
    amount   = _extract_amount(message)
    date     = datetime.now().strftime("%Y%m%d")

    if amount > 0:
        xml = _build_voucher_xml(company_name, vch_type, party, amount, date)
        return {
            "intent": "create_voucher",
            "message": f"✅ Ready to create a **{vch_type}** voucher for **{_fmt_inr(amount)}** against **{party}**.\nClick **Execute in Tally** to push.",
            "data": {"voucher_type": vch_type, "party": party, "amount": amount, "date": date},
            "table": [
                {"Field": "Type", "Value": vch_type},
                {"Field": "Party", "Value": party},
                {"Field": "Amount", "Value": _fmt_inr(amount)},
                {"Field": "Date", "Value": date},
            ],
            "chart": None,
            "alerts": [],
            "prediction": None,
            "action": {"type": "create_voucher", "parameters": {"voucher_type": vch_type, "party": party, "amount": amount, "date": date}},
            "tally_xml": xml
        }
    else:
        return {
            "intent": "create_voucher",
            "message": f"I see you want to create a **{vch_type}** voucher, but I couldn't find the amount.\nPlease specify (e.g., **₹5000** or **Rs 5000**).",
            "data": {}, "table": [], "chart": None, "alerts": [], "prediction": None,
            "action": {"type": "none", "parameters": {}}, "tally_xml": None
        }


def _handle_create_ledger(message: str, company_name: str, params: dict = None) -> dict:
    from backend.tally.xml_builder import build_ledger_xml
    
    if not params:
        params = _extract_ledger_entities(message)
        
    name = params.get("name", "New Ledger")
    parent = params.get("parent", "Sundry Debtors")
    ob = float(params.get("opening_balance", 0.0))
    
    xml = build_ledger_xml(company_name, name, parent, ob)
    
    return {
        "intent": "create_ledger",
        "message": f"Ready to create Ledger **'{name}'** under **'{parent}'**.",
        "data": {"name": name, "parent": parent, "opening_balance": ob},
        "table": [
            {"Field": "Ledger Name", "Value": name},
            {"Field": "Under Group", "Value": parent},
            {"Field": "Opening Balance", "Value": _fmt_inr(ob)}
        ],
        "chart": None,
        "alerts": [],
        "prediction": None,
        "action": {
            "type": "create_ledger",
            "parameters": {"name": name, "parent": parent, "opening_balance": ob}
        },
        "tally_xml": xml
    }


def _handle_create_stock_item(message: str, company_name: str, params: dict = None) -> dict:
    from backend.tally.xml_builder import build_stock_item_xml
    
    if not params:
        params = _extract_stock_item_entities(message)
        
    name = params.get("name", "New Item")
    parent = params.get("parent", "Primary")
    units = params.get("base_units", "Nos")
    qty = float(params.get("opening_qty", 0.0))
    rate = float(params.get("opening_rate", 0.0))
    
    xml = build_stock_item_xml(company_name, name, parent, units, qty, rate)
    
    return {
        "intent": "create_stock_item",
        "message": f"Ready to create Stock Item **'{name}'** under **'{parent}'**.",
        "data": {"name": name, "parent": parent, "base_units": units, "opening_qty": qty, "opening_rate": rate},
        "table": [
            {"Field": "Item Name", "Value": name},
            {"Field": "Under Group", "Value": parent},
            {"Field": "Base Units", "Value": units},
            {"Field": "Opening Qty", "Value": f"{qty} {units}"},
            {"Field": "Opening Rate", "Value": _fmt_inr(rate)}
        ],
        "chart": None,
        "alerts": [],
        "prediction": None,
        "action": {
            "type": "create_stock_item",
            "parameters": {"name": name, "parent": parent, "base_units": units, "opening_qty": qty, "opening_rate": rate}
        },
        "tally_xml": xml
    }


def _error_response(msg: str) -> dict:
    return {
        "intent": "error", "message": f"⚠️ {msg}",
        "data": {}, "table": [], "chart": None,
        "alerts": [{"level": "danger", "icon": "⚠️", "text": msg}],
        "prediction": None,
        "action": {"type": "none", "parameters": {}}, "tally_xml": None
    }


# ─────────────────────────────────────────────
# MAIN ENTRY POINTS
# ─────────────────────────────────────────────

def chat_with_ai(message: str, company_name: str = "Tally Prime Active Company",
                 history: list = None) -> dict:
    """
    Legacy entry point (backward compatible).
    Returns the original simple schema.
    """
    rich = chat_with_ai_smart(message, company_name, history)
    # Strip rich fields for legacy callers
    return {
        "intent":   rich.get("intent", "unknown"),
        "message":  rich.get("message", ""),
        "action":   rich.get("action", {"type": "none", "parameters": {}}),
        "tally_xml": rich.get("tally_xml")
    }


def chat_with_ai_smart(message: str, company_name: str = "Tally Prime Active Company",
                       history: list = None) -> dict:
    """
    Smart CFO Assistant entry point.
    Returns the full rich response schema with data, table, chart, alerts, prediction.
    """
    intent = _detect_intent(message)
    logger.info(f"Smart Chat intent detected: {intent} | Message: {message[:60]}")

    # Try Gemini first if available (for unknown intents or natural phrasing)
    if GEMINI_AVAILABLE and gemini_model and intent == "unknown":
        try:
            context = ""
            if history:
                context = "\n".join([f"{h['role']}: {h['content']}" for h in history[-5:]])

            prompt = f"""Company: {company_name}
Context: {context}
User message: {message}

Respond with JSON only (no markdown fences). Use the intent field to classify:
business_summary|gst_summary|sales_report|top_customers|prediction|comparison|expense_analysis|cash_flow|create_voucher|create_ledger|create_stock_item|unknown"""

            response = gemini_model.generate_content(prompt)
            raw = response.text.strip()
            raw = re.sub(r'^```(?:json)?\s*', '', raw)
            raw = re.sub(r'\s*```$', '', raw)
            parsed = json.loads(raw)
            intent = parsed.get("intent", "unknown")

            if intent == "create_voucher":
                p = parsed.get("action", {}).get("parameters", {})
                return _handle_create_voucher(
                    f"{p.get('voucher_type', 'sales')} {_fmt_inr(float(p.get('amount', 0)))} for {p.get('party', '')}",
                    company_name
                )
            elif intent == "create_ledger":
                return _handle_create_ledger(message, company_name, parsed.get("action", {}).get("parameters", {}))
            elif intent == "create_stock_item":
                return _handle_create_stock_item(message, company_name, parsed.get("action", {}).get("parameters", {}))
        except Exception as e:
            logger.warning(f"Gemini intent detection failed: {e}")

    # Route to the correct handler
    handler_map = {
        "business_summary": lambda: _handle_business_summary(company_name),
        "gst_summary":      lambda: _handle_gst_summary(message),
        "sales_report":     lambda: _handle_sales_report(message),
        "top_customers":    lambda: _handle_top_customers(message),
        "prediction":       lambda: _handle_prediction(message),
        "comparison":       lambda: _handle_comparison(message),
        "expense_analysis": lambda: _handle_expense_analysis(message),
        "cash_flow":        lambda: _handle_cash_flow(message),
        "create_voucher":   lambda: _handle_create_voucher(message, company_name),
        "create_ledger":    lambda: _handle_create_ledger(message, company_name),
        "create_stock_item": lambda: _handle_create_stock_item(message, company_name)
    }

    handler = handler_map.get(intent)
    if handler:
        return handler()

    # Fallback
    return {
        "intent": "unknown",
        "message": (
            "I'm your **Smart Tally CFO Assistant** 🤖 — try asking:\n\n"
            "• **Business status** — 'What is my business status?'\n"
            "• **GST** — 'Show GST summary this month'\n"
            "• **Sales** — 'Show sales trend'\n"
            "• **Compare** — 'Compare this month vs last month'\n"
            "• **Predict** — 'Will I have profit next month?'\n"
            "• **Expenses** — 'Which expense increased?'\n"
            "• **Voucher** — 'Create sales voucher ₹5000 for ABC Corp'\n"
            "• **Top customers** — 'Show top 5 customers'"
        ),
        "data": {}, "table": [], "chart": None, "alerts": [], "prediction": None,
        "action": {"type": "none", "parameters": {}},
        "tally_xml": None
    }
