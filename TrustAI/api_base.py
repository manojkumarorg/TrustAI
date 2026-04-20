"""
TrustAI FastAPI base URL discovery.

Kept separate from ``utils`` so Streamlit can import it even if ``utils.py``
was reverted or synced from an older copy (common with WSL paths).

On WSL, the Windows host (from ``/etc/resolv.conf``) is tried **before**
``127.0.0.1``, because ``127.0.0.1`` inside Linux is not your Windows Uvicorn.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

import requests


def _api_health_ok(base_url: str, timeout: float = 2.5) -> bool:
    base = base_url.rstrip("/")
    try:
        response = requests.get(f"{base}/health", timeout=timeout)
        return response.status_code == 200
    except requests.RequestException:
        return False


def _wsl_windows_host_url() -> Optional[str]:
    """Return ``http://<windows-host>:8000`` when running under WSL2, else ``None``."""
    try:
        proc = Path("/proc/version")
        if not proc.exists():
            return None
        version_text = proc.read_text(encoding="utf-8", errors="ignore").lower()
        if "microsoft" not in version_text and "wsl" not in version_text:
            return None
        resolv = Path("/etc/resolv.conf")
        if not resolv.exists():
            return None
        for line in resolv.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.lower().startswith("nameserver "):
                parts = line.split()
                if len(parts) >= 2:
                    return f"http://{parts[1]}:8000"
                break
    except OSError:
        return None
    return None


def discover_trustai_api_base() -> str:
    """
    Find a reachable TrustAI FastAPI base URL.

    - Honors ``TRUSTAI_API_URL`` (no trailing slash) when set.
    - On **WSL**, probes the **Windows host** first, then localhost inside Linux.
    - Otherwise probes ``127.0.0.1`` and ``localhost``.
    """
    explicit = os.environ.get("TRUSTAI_API_URL", "").strip().rstrip("/")
    if explicit:
        return explicit

    local_hosts: List[str] = ["http://127.0.0.1:8000", "http://localhost:8000"]
    windows_host = _wsl_windows_host_url()

    if windows_host:
        candidates = [windows_host] + local_hosts
    else:
        candidates = list(local_hosts)

    for base in candidates:
        if _api_health_ok(base):
            return base

    # Nothing answered /health: prefer Windows host on WSL so the UI shows the URL
    # you should bind with ``uvicorn ... --host 0.0.0.0`` on Windows.
    return windows_host or candidates[0]
