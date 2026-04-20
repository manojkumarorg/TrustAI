"""Mock banking transaction generator for TrustAI demos.

Generates a realistic mix of normal and suspicious patterns without using
real banking APIs or real customer data.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional


FEED_PATH = Path("data/transactions_feed.json")

METHODS = ["UPI", "NetBanking", "MobileBanking"]
PURPOSES = ["Travel", "Shopping", "Other"]


DEFAULT_USER_PROFILES = {
    "user01": {"usual_location": "Mumbai", "avg_amount": 2500.0},
    "user02": {"usual_location": "Coimbatore", "avg_amount": 2000.0},
    "user03": {"usual_location": "Delhi", "avg_amount": 3200.0},
    "user04": {"usual_location": "Bengaluru", "avg_amount": 2800.0},
    "user05": {"usual_location": "Chennai", "avg_amount": 2400.0},
}


@dataclass
class GeneratedTransaction:
    user_id: str
    amount: float
    location: str
    usual_location: str
    time_hour: int
    method: str
    purpose: str
    is_suspicious_seed: bool

    def to_dict(self) -> Dict:
        return {
            "txn_id": f"TXN-{random.randint(100000, 999999)}",
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "user_id": self.user_id,
            "amount": float(self.amount),
            "location": self.location,
            "usual_location": self.usual_location,
            "time_hour": int(self.time_hour),
            "method": self.method,
            "purpose": self.purpose,
            # internal marker for demo validation (not used by the engine)
            "is_suspicious_seed": bool(self.is_suspicious_seed),
        }


def _pick_user(rng: random.Random) -> str:
    return rng.choice(list(DEFAULT_USER_PROFILES.keys()))


def _random_normal_hour(rng: random.Random) -> int:
    # Normal banking hours: 6–22
    return int(rng.randint(6, 22))


def _random_odd_hour(rng: random.Random) -> int:
    return int(rng.randint(0, 5))


def generate_transactions(
    n: int = 20,
    *,
    seed: Optional[int] = None,
) -> List[Dict]:
    """Generate N transactions with 70% normal / 30% suspicious patterns."""
    rng = random.Random(seed)
    n = max(1, int(n))

    txs: List[Dict] = []
    for _ in range(n):
        user_id = _pick_user(rng)
        profile = DEFAULT_USER_PROFILES[user_id]
        usual_location = profile["usual_location"]
        avg_amount = float(profile["avg_amount"])

        is_suspicious = rng.random() < 0.30

        purpose = rng.choices(PURPOSES, weights=[2, 5, 3], k=1)[0]
        method = rng.choices(METHODS, weights=[7, 2, 1], k=1)[0]

        if not is_suspicious:
            # Normal: near baseline, usual location, normal hours (6–22)
            amount = max(50.0, rng.gauss(avg_amount, avg_amount * 0.30))
            location = usual_location
            time_hour = _random_normal_hour(rng)
        else:
            # Suspicious: high amount (>2× baseline), unusual location, odd hours (0–5)
            amount = max(avg_amount * rng.uniform(2.1, 6.5), avg_amount * 2.1)
            location = rng.choice(
                ["Kolkata", "Hyderabad", "Pune", "Jaipur", "Trichy", "Goa", "Unknown"]
            )
            time_hour = _random_odd_hour(rng)

        tx = GeneratedTransaction(
            user_id=user_id,
            amount=float(round(amount, 2)),
            location=location,
            usual_location=usual_location,
            time_hour=int(time_hour),
            method=method,
            purpose=purpose,
            is_suspicious_seed=is_suspicious,
        ).to_dict()

        # Also store fields aligned to the risk engine payload naming (for easy integration).
        tx["transaction_amount"] = tx["amount"]
        tx["transaction_hour"] = tx["time_hour"]
        tx["average_transaction_amount"] = avg_amount

        txs.append(tx)

    return txs


def load_feed(feed_path: Path = FEED_PATH) -> List[Dict]:
    if not feed_path.exists():
        return []
    try:
        payload = json.loads(feed_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def append_to_feed(new_items: List[Dict], feed_path: Path = FEED_PATH) -> List[Dict]:
    feed = load_feed(feed_path)
    feed.extend(new_items)
    feed_path.parent.mkdir(parents=True, exist_ok=True)
    feed_path.write_text(json.dumps(feed, indent=2), encoding="utf-8")
    return feed

