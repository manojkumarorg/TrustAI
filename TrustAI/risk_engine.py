"""Risk analysis logic for TrustAI."""

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class RiskResult:
    """Structured output from the risk engine."""

    user_id: str
    risk_score: int
    risk_level: str
    fraud_alert: bool
    decision: str
    confidence: int
    reasons: List[str]
    summary: Dict[str, str]


def analyze_transaction(payload: Dict) -> RiskResult:
    """
    Analyze a transaction with simple, explainable rules.

    Rules:
    - Amount > 2x average amount adds risk
    - Location mismatch adds risk
    - Odd-hour transactions (00:00-05:59) add risk
    """
    user_id = str(payload.get("user_id", "unknown"))
    amount = float(payload.get("transaction_amount", 0))
    location = str(payload.get("location", "")).strip()
    hour = int(payload.get("transaction_hour", 0))
    usual_location = str(payload.get("usual_location", "")).strip()
    avg_amount = float(payload.get("average_transaction_amount", 1))
    merchant_category = str(payload.get("merchant_category", "other")).strip().lower()
    transaction_method = str(
        payload.get("transaction_method") or payload.get("channel", "upi")
    ).strip().lower()
    channel = transaction_method  # legacy field name in rules below
    transaction_purpose = str(payload.get("transaction_purpose", "other")).strip().lower()
    is_new_payee = bool(payload.get("is_new_payee", False))
    failed_attempts_24h = int(payload.get("failed_attempts_24h", 0))
    recent_txn_count_10m = int(payload.get("recent_txn_count_10m", 0))

    # Prevent division-like logic from behaving unexpectedly on zero averages.
    avg_amount = avg_amount if avg_amount > 0 else 1.0

    risk_score = 0
    reasons: List[str] = []

    if amount > 2 * avg_amount:
        risk_score += 45
        reasons.append("High amount compared to usual behavior")

    if location.lower() != usual_location.lower():
        risk_score += 35
        reasons.append("Transaction from unusual location")

    if 0 <= hour <= 5:
        risk_score += 25
        reasons.append("Transaction at odd hours (12 AM-5 AM)")

    if is_new_payee:
        risk_score += 20
        reasons.append("First transaction to a new payee")

    if failed_attempts_24h >= 3:
        risk_score += 15
        reasons.append("Multiple failed transaction attempts in last 24 hours")

    if recent_txn_count_10m >= 4:
        risk_score += 20
        reasons.append("High transaction velocity in last 10 minutes")

    high_risk_categories = {"crypto", "gift_cards", "gaming", "forex"}
    if merchant_category in high_risk_categories:
        risk_score += 15
        reasons.append("Merchant category has elevated fraud risk")

    if channel == "netbanking" and is_new_payee:
        risk_score += 5
        reasons.append("Netbanking transfer to new payee requires caution")

    if channel == "mobile_banking" and is_new_payee and amount > 25000:
        risk_score += 8
        reasons.append("High-value mobile banking payment to a new payee")

    if transaction_purpose == "travel" and amount > 3 * avg_amount:
        risk_score += 10
        reasons.append("Travel-purpose spend significantly above personal average")

    # Clamp score to 0-100 for dashboard readability.
    risk_score = max(0, min(100, risk_score))

    if risk_score >= 70:
        risk_level = "HIGH"
    elif risk_score >= 40:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    fraud_alert = risk_level == "HIGH"
    if risk_score >= 75:
        decision = "HOLD_REVIEW"
    elif risk_score >= 45:
        decision = "STEP_UP_OTP"
    else:
        decision = "ALLOW"
    confidence = max(55, min(98, 60 + risk_score // 2))

    purpose_label = {
        "travel": "Travel",
        "purchasing": "Purchasing",
        "other": "Other",
    }.get(transaction_purpose, transaction_purpose.title())

    method_label = {
        "upi": "UPI",
        "netbanking": "Net Banking",
        "mobile_banking": "Mobile Banking",
    }.get(channel, channel.replace("_", " ").title())

    summary = {
        "user_id": user_id,
        "transaction_amount": f"₹{amount:,.2f}",
        "average_amount": f"₹{avg_amount:,.2f}",
        "location": location,
        "usual_location": usual_location,
        "transaction_hour": f"{hour:02d}:00",
        "transaction_method": method_label,
        "transaction_purpose": purpose_label,
        "channel": method_label,
        "merchant_category": merchant_category.title(),
        "new_payee": "Yes" if is_new_payee else "No",
        "failed_attempts_24h": str(failed_attempts_24h),
        "recent_txn_count_10m": str(recent_txn_count_10m),
    }

    if not reasons:
        reasons.append("No significant anomaly detected")

    return RiskResult(
        user_id=user_id,
        risk_score=risk_score,
        risk_level=risk_level,
        fraud_alert=fraud_alert,
        decision=decision,
        confidence=confidence,
        reasons=reasons,
        summary=summary,
    )
