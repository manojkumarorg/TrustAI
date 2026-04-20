"""
Start the TrustAI FastAPI server bound to all interfaces (needed for WSL → Windows).

Usage (from the TrustAI folder):

    python run_api.py
"""

from __future__ import annotations

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
