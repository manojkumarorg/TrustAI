"""Network time helpers (Google HTTP Date → local wall clock)."""

import email.utils
from datetime import datetime, timezone
from typing import Any, Dict

import requests


def fetch_google_synchronized_local_time() -> Dict[str, Any]:
    """
    Use Google's public time endpoints (HTTP Date header) and convert to local time.

    Tries time.google.com first, then www.google.com. Falls back to the device clock
    if the network is unavailable.
    """
    urls = (
        "https://time.google.com/",
        "https://www.google.com/",
    )
    for url in urls:
        try:
            response = requests.head(url, timeout=5, allow_redirects=True)
            date_header = response.headers.get("Date")
            if not date_header:
                continue
            dt_utc = email.utils.parsedate_to_datetime(date_header)
            if dt_utc.tzinfo is None:
                dt_utc = dt_utc.replace(tzinfo=timezone.utc)
            local = dt_utc.astimezone()
            return {
                "hour": int(local.hour),
                "local_iso": local.isoformat(timespec="seconds"),
                "utc_iso": dt_utc.astimezone(timezone.utc).isoformat(timespec="seconds"),
                "source": url,
            }
        except (requests.RequestException, TypeError, ValueError):
            continue

    now = datetime.now().astimezone()
    return {
        "hour": int(now.hour),
        "local_iso": now.isoformat(timespec="seconds"),
        "utc_iso": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "source": "device_local_clock",
    }
