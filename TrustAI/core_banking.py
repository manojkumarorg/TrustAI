"""Mock core banking adapter."""

from typing import Dict, List


MOCK_ACCOUNTS = {
    "user01": {"account_id": "ACC1001", "balance": 350000.0, "currency": "INR"},
    "user02": {"account_id": "ACC1002", "balance": 125000.0, "currency": "INR"},
}


def fetch_account_profile(user_id: str) -> Dict:
    key = user_id.strip().lower()
    profile = MOCK_ACCOUNTS.get(key, {"account_id": "ACC-UNKNOWN", "balance": 0.0, "currency": "INR"})
    return {"user_id": user_id, **profile}


def list_recent_core_transactions(user_id: str) -> List[Dict]:
    # Static sample records to simulate core banking feed.
    return [
        {"txn_id": "CB001", "user_id": user_id, "amount": 1800.0, "status": "SUCCESS"},
        {"txn_id": "CB002", "user_id": user_id, "amount": 950.0, "status": "SUCCESS"},
    ]
