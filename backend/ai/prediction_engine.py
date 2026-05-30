"""
Smart Tally – Prediction Engine
================================
Pure-stdlib prediction module. No numpy/scipy required.
Uses moving average + linear regression (OLS) for sales/profit forecasting
and rule-based anomaly detection for business alerts.
"""

import logging
import statistics
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# MATH HELPERS
# ─────────────────────────────────────────────

def _linear_regression(y_values: list[float]) -> tuple[float, float]:
    """
    Simple OLS linear regression on evenly-spaced x = 0,1,2,...,n-1.
    Returns (slope, intercept).
    """
    n = len(y_values)
    if n < 2:
        return 0.0, y_values[0] if y_values else 0.0

    x_values = list(range(n))
    x_mean = (n - 1) / 2.0
    y_mean = sum(y_values) / n

    numerator   = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, y_values))
    denominator = sum((x - x_mean) ** 2 for x in x_values)

    slope     = numerator / denominator if denominator != 0 else 0.0
    intercept = y_mean - slope * x_mean
    return slope, intercept


def _moving_average(values: list[float], window: int = 3) -> float:
    """Return the moving average of the last `window` values."""
    if not values:
        return 0.0
    tail = values[-window:]
    return sum(tail) / len(tail)


def _pct_change(current: float, previous: float) -> float:
    """Return % change between current and previous. Returns 0 if previous is 0."""
    if previous == 0:
        return 0.0
    return round(((current - previous) / previous) * 100, 1)


def _fmt_inr(amount: float) -> str:
    """Format number as Indian Rupee shorthand (L = lakh, K = thousand)."""
    if amount >= 100_000:
        return f"₹{amount / 100_000:.1f}L"
    elif amount >= 1_000:
        return f"₹{amount / 1_000:.0f}K"
    return f"₹{amount:.0f}"


# ─────────────────────────────────────────────
# PREDICTION FUNCTIONS
# ─────────────────────────────────────────────

def predict_next_month_sales(monthly_sales: list[float]) -> dict:
    """
    Predict next month's sales using both moving average and linear regression.
    Returns blended estimate (60% linear regression, 40% moving average).

    Args:
        monthly_sales: Chronological list of monthly sales amounts

    Returns:
        dict with keys: predicted_value, moving_avg, linear_forecast,
                        change_pct, confidence, label, formatted
    """
    if not monthly_sales or all(v == 0 for v in monthly_sales):
        return {
            "predicted_value": 0,
            "moving_avg": 0,
            "linear_forecast": 0,
            "change_pct": 0,
            "confidence": "low",
            "label": "Next Month Sales",
            "formatted": "₹0",
            "basis": "No historical data available."
        }

    n = len(monthly_sales)
    last_val = monthly_sales[-1]

    # Moving average (last 3 months)
    ma = _moving_average(monthly_sales, window=min(3, n))

    # Linear regression
    slope, intercept = _linear_regression(monthly_sales)
    lr_forecast = intercept + slope * n  # predict point n (next month)
    lr_forecast = max(0.0, lr_forecast)

    # Blended forecast
    if n >= 3:
        predicted = 0.6 * lr_forecast + 0.4 * ma
        confidence = "high" if n >= 6 else "medium"
    else:
        predicted = ma
        confidence = "low"

    predicted = round(predicted, 2)
    change_pct = _pct_change(predicted, last_val)

    trend_dir = "↑" if slope > 0 else "↓"
    basis = (
        f"Based on {n} months of data. Trend: {trend_dir}{abs(round(slope/1000,1))}K/mo."
        if n >= 2 else "Based on limited data — prediction may vary."
    )

    return {
        "predicted_value": predicted,
        "moving_avg": round(ma, 2),
        "linear_forecast": round(lr_forecast, 2),
        "change_pct": change_pct,
        "confidence": confidence,
        "label": "Next Month Sales",
        "formatted": _fmt_inr(predicted),
        "change_label": f"{'+' if change_pct >= 0 else ''}{change_pct}%",
        "basis": basis
    }


def predict_next_month_profit(
    monthly_sales: list[float],
    monthly_expenses: list[float]
) -> dict:
    """
    Predict next month's profit by forecasting both sales and expenses
    and computing the difference.
    """
    sales_pred   = predict_next_month_sales(monthly_sales)
    expense_pred = predict_next_month_sales(monthly_expenses)  # same logic

    predicted_profit = sales_pred["predicted_value"] - expense_pred["predicted_value"]
    last_profit = (monthly_sales[-1] if monthly_sales else 0) - (monthly_expenses[-1] if monthly_expenses else 0)
    change_pct = _pct_change(predicted_profit, last_profit)

    return {
        "predicted_value": round(predicted_profit, 2),
        "predicted_sales": sales_pred["predicted_value"],
        "predicted_expenses": expense_pred["predicted_value"],
        "change_pct": change_pct,
        "confidence": sales_pred["confidence"],
        "label": "Next Month Profit",
        "formatted": _fmt_inr(predicted_profit),
        "change_label": f"{'+' if change_pct >= 0 else ''}{change_pct}%",
        "basis": sales_pred["basis"]
    }


def predict_cash_flow_risk(
    cash_balance: float,
    avg_monthly_expense: float
) -> dict:
    """Estimate months of cash runway and risk level."""
    if avg_monthly_expense <= 0:
        return {"risk": "low", "runway_months": 99, "message": "Expenses not tracked."}

    runway = cash_balance / avg_monthly_expense
    if runway < 1:
        risk = "critical"
        msg  = f"⚠️ Cash runway < 1 month! Immediate action required."
    elif runway < 2:
        risk = "high"
        msg  = f"Cash runway ~{runway:.1f} months. Consider collecting receivables."
    elif runway < 4:
        risk = "medium"
        msg  = f"Cash runway ~{runway:.1f} months. Monitor expenses closely."
    else:
        risk = "low"
        msg  = f"Healthy cash runway of ~{runway:.1f} months."

    return {
        "risk": risk,
        "runway_months": round(runway, 1),
        "message": msg,
        "cash_balance": cash_balance,
        "avg_monthly_expense": avg_monthly_expense
    }


# ─────────────────────────────────────────────
# ALERT DETECTION
# ─────────────────────────────────────────────

def detect_business_alerts(
    current_sales: float,
    prev_sales: float,
    current_expenses: float,
    prev_expenses: float,
    current_purchases: float,
    prev_purchases: float,
    cash_balance: float,
    avg_expense: float
) -> list[dict]:
    """
    Detect anomalies and produce structured alert objects.
    Each alert: { level: 'warning'|'danger'|'info', icon, text }
    """
    alerts = []

    # 1. Sales drop
    sales_drop = _pct_change(current_sales, prev_sales)
    if sales_drop <= -18:
        alerts.append({
            "level": "danger",
            "icon": "⚠️",
            "text": f"Sales dropped {abs(sales_drop):.0f}% compared to last month."
        })
    elif sales_drop <= -10:
        alerts.append({
            "level": "warning",
            "icon": "📉",
            "text": f"Sales down {abs(sales_drop):.0f}% vs last month — monitor closely."
        })
    elif sales_drop >= 15:
        alerts.append({
            "level": "info",
            "icon": "📈",
            "text": f"Excellent! Sales up {sales_drop:.0f}% compared to last month."
        })

    # 2. Expense spike
    exp_change = _pct_change(current_expenses, prev_expenses)
    if exp_change >= 25:
        alerts.append({
            "level": "danger",
            "icon": "🔴",
            "text": f"Expenses surged {exp_change:.0f}% — review cost centers immediately."
        })
    elif exp_change >= 15:
        alerts.append({
            "level": "warning",
            "icon": "⚡",
            "text": f"Expenses increased {exp_change:.0f}% vs last month."
        })

    # 3. Purchase cost increase
    pur_change = _pct_change(current_purchases, prev_purchases)
    if pur_change >= 20:
        alerts.append({
            "level": "warning",
            "icon": "🛒",
            "text": f"Purchase cost rising — up {pur_change:.0f}% vs last month."
        })

    # 4. Cash flow risk
    cash_risk = predict_cash_flow_risk(cash_balance, avg_expense)
    if cash_risk["risk"] in ("critical", "high"):
        alerts.append({
            "level": "danger" if cash_risk["risk"] == "critical" else "warning",
            "icon": "💸",
            "text": cash_risk["message"]
        })

    # 5. No alerts = healthy
    if not alerts:
        alerts.append({
            "level": "info",
            "icon": "✅",
            "text": "Business health looks good. No major alerts this period."
        })

    return alerts


# ─────────────────────────────────────────────
# COMPARISON HELPERS
# ─────────────────────────────────────────────

def build_mom_comparison(current: dict, previous: dict) -> dict:
    """
    Build a month-over-month comparison dict.
    Both `current` and `previous` must have keys: sales, purchases, profit, gst.
    """
    return {
        "sales": {
            "current": current.get("sales", 0),
            "previous": previous.get("sales", 0),
            "change_pct": _pct_change(current.get("sales", 0), previous.get("sales", 0))
        },
        "purchases": {
            "current": current.get("purchases", 0),
            "previous": previous.get("purchases", 0),
            "change_pct": _pct_change(current.get("purchases", 0), previous.get("purchases", 0))
        },
        "profit": {
            "current": current.get("profit", 0),
            "previous": previous.get("profit", 0),
            "change_pct": _pct_change(current.get("profit", 0), previous.get("profit", 0))
        },
        "gst": {
            "current": current.get("gst", 0),
            "previous": previous.get("gst", 0),
            "change_pct": _pct_change(current.get("gst", 0), previous.get("gst", 0))
        }
    }


def get_current_and_prev_month_dates() -> tuple[tuple[str, str], tuple[str, str]]:
    """Returns (current_month_start, current_month_end), (prev_month_start, prev_month_end) as YYYYMMDD strings."""
    import calendar
    now = datetime.now()

    # Current month
    cur_start = datetime(now.year, now.month, 1)
    cur_end   = now

    # Previous month
    first_of_this = datetime(now.year, now.month, 1)
    last_month_end = first_of_this - timedelta(days=1)
    last_month_start = datetime(last_month_end.year, last_month_end.month, 1)

    return (
        (cur_start.strftime("%Y%m%d"), cur_end.strftime("%Y%m%d")),
        (last_month_start.strftime("%Y%m%d"), last_month_end.strftime("%Y%m%d"))
    )


def get_current_and_prev_fy_dates() -> tuple[tuple[str, str], tuple[str, str]]:
    """Returns current FY and previous FY date ranges as YYYYMMDD strings."""
    now = datetime.now()
    fy_year = now.year if now.month >= 4 else now.year - 1

    cur_fy  = (f"{fy_year}0401", f"{fy_year + 1}0331")
    prev_fy = (f"{fy_year - 1}0401", f"{fy_year}0331")
    return cur_fy, prev_fy
