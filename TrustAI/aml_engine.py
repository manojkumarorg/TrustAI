"""Basic AML rule checks for suspicious activity."""

from typing import Dict, List


def evaluate_aml(payload: Dict) -> Dict:
    reasons: List[str] = []
    score = 0

    amount = float(payload.get("transaction_amount", 0))
    recent_txn_count_10m = int(payload.get("recent_txn_count_10m", 0))
    failed_attempts_24h = int(payload.get("failed_attempts_24h", 0))
    location = str(payload.get("location", "")).lower()
    merchant_category = str(payload.get("merchant_category", "other")).lower()
    purpose = str(payload.get("transaction_purpose", "other")).lower()
    method = str(payload.get("transaction_method") or payload.get("channel", "upi")).lower()

    if amount >= 200000:
        score += 30
        reasons.append("High-value transaction exceeds AML threshold")

    if recent_txn_count_10m >= 6:
        score += 25
        reasons.append("Rapid transaction burst pattern detected")

    if failed_attempts_24h >= 5:
        score += 20
        reasons.append("Repeated failed attempts may indicate account takeover")

    high_risk_locations = {"unknown", "offshore"}
    if location in high_risk_locations:
        score += 15
        reasons.append("Location tagged as high AML risk")

    high_risk_merchant = {"crypto", "forex"}
    if merchant_category in high_risk_merchant:
        score += 10
        reasons.append("Merchant category requires enhanced AML diligence")

    if purpose == "travel" and amount >= 150000:
        score += 12
        reasons.append("High-value travel-tagged payment warrants source-of-funds review")

    if method == "mobile_banking" and amount >= 300000:
        score += 8
        reasons.append("Large mobile-banking transfer triggers additional monitoring")

    alert = score >= 35
    if not reasons:
        reasons.append("No AML anomalies detected")

    return {"aml_score": min(score, 100), "aml_alert": alert, "aml_reasons": reasons}
