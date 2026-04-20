"""Audit logging utilities for compliance trail."""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict

AUDIT_LOG_PATH = Path("data/audit_log.jsonl")


def write_audit_event(event: Dict) -> None:
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    event_with_ts = {"timestamp": datetime.utcnow().isoformat() + "Z", **event}
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as file:
        file.write(json.dumps(event_with_ts) + "\n")
