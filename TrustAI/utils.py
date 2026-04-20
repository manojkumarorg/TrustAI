"""Utility helpers for TrustAI app."""

import json
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional

import requests


def get_risk_badge(level: str) -> str:
    """Return colored HTML badge for risk level."""
    palette = {
        "LOW": "#22c55e",
        "MEDIUM": "#f59e0b",
        "HIGH": "#ef4444",
    }
    color = palette.get(level.upper(), "#6b7280")
    return (
        f"<span style='background:{color};color:white;padding:6px 12px;"
        "border-radius:999px;font-weight:600;'>"
        f"{level.upper()}</span>"
    )


def load_transactions(store_path: str) -> List[Dict]:
    """Load saved transactions from JSON store."""
    path = Path(store_path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, OSError):
        return []
    return []


def save_transactions(store_path: str, transactions: List[Dict]) -> None:
    """Persist transactions to JSON store."""
    path = Path(store_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(transactions, indent=2), encoding="utf-8")


def load_user_profiles(store_path: str) -> Dict[str, Dict]:
    """Load persisted user profile metadata (e.g., detected IP location)."""
    path = Path(store_path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, OSError):
        return {}
    return {}


def save_user_profiles(store_path: str, profiles: Dict[str, Dict]) -> None:
    """Persist user profile metadata to JSON store."""
    path = Path(store_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profiles, indent=2), encoding="utf-8")


def get_user_profile_from_history(transactions: List[Dict], user_id: str) -> Dict[str, Optional[float]]:
    """
    Build user baseline from real transaction history.

    Returns:
    - average_transaction_amount: mean historical amount, if available
    - usual_location: most frequent historical location, if available
    - tx_count: number of historical transactions found
    """
    user_rows = [
        tx for tx in transactions if str(tx.get("user_id", "")).strip().lower() == user_id.strip().lower()
    ]
    if not user_rows:
        return {"average_transaction_amount": None, "usual_location": None, "tx_count": 0}

    amounts = [float(tx.get("transaction_amount", 0)) for tx in user_rows if float(tx.get("transaction_amount", 0)) > 0]
    avg_amount = (sum(amounts) / len(amounts)) if amounts else None

    locations = [str(tx.get("location", "")).strip() for tx in user_rows if str(tx.get("location", "")).strip()]
    usual_location = Counter(locations).most_common(1)[0][0] if locations else None

    return {
        "average_transaction_amount": avg_amount,
        "usual_location": usual_location,
        "tx_count": len(user_rows),
    }


def fetch_ip_location() -> Dict[str, str]:
    """
    Resolve approximate location from public IP.

    Note: This is network-level geolocation, not exact device GPS.
    """
    providers = [
        {"name": "ipapi", "url": "https://ipapi.co/json/"},
        {"name": "ip-api", "url": "http://ip-api.com/json/"},
    ]
    for provider in providers:
        try:
            response = requests.get(provider["url"], timeout=2.5)
            response.raise_for_status()
            payload = response.json()

            city = str(payload.get("city", "")).strip()
            region = str(payload.get("region", "") or payload.get("regionName", "")).strip()
            country = str(payload.get("country_name", "") or payload.get("country", "")).strip()
            ip_addr = str(payload.get("ip", "") or payload.get("query", "")).strip()

            if city:
                return {
                    "city": city,
                    "region": region,
                    "country": country,
                    "ip": ip_addr,
                    "source": provider["name"],
                }
        except (requests.RequestException, ValueError):
            continue

    return {"city": "", "region": "", "country": "", "ip": "", "source": ""}


def fetch_location_from_public_ip(public_ip: str) -> Dict[str, str]:
    """
    Resolve approximate location for a specific public IP.

    Useful when user provides phone/public network IP manually.
    """
    ip = str(public_ip).strip()
    if not ip:
        return {"city": "", "region": "", "country": "", "ip": "", "source": ""}

    providers = [
        {"name": "ipapi", "url": f"https://ipapi.co/{ip}/json/"},
        {"name": "ip-api", "url": f"http://ip-api.com/json/{ip}"},
    ]
    for provider in providers:
        try:
            response = requests.get(provider["url"], timeout=2.5)
            response.raise_for_status()
            payload = response.json()

            city = str(payload.get("city", "")).strip()
            region = str(payload.get("region", "") or payload.get("regionName", "")).strip()
            country = str(payload.get("country_name", "") or payload.get("country", "")).strip()
            ip_addr = str(payload.get("ip", "") or payload.get("query", "") or ip).strip()

            if city:
                return {
                    "city": city,
                    "region": region,
                    "country": country,
                    "ip": ip_addr,
                    "source": provider["name"],
                }
        except (requests.RequestException, ValueError):
            continue

    return {"city": "", "region": "", "country": "", "ip": ip, "source": ""}


def build_risk_distribution(transactions: List[Dict]) -> Dict[str, int]:
    """Aggregate LOW/MEDIUM/HIGH counts for charting."""
    counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    for tx in transactions:
        level = str(tx.get("risk_level", "LOW")).upper()
        if level in counts:
            counts[level] += 1
    return counts
