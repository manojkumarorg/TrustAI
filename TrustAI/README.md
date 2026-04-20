# TrustAI - AI-Powered Financial Risk & Fraud Detection Demo

TrustAI is a simple full-stack demo that simulates how banks detect suspicious transactions and assign risk levels with explainable AI-style logic.

## Architecture

Input -> Processing Layer -> Risk Engine -> Explanation Layer -> UI Output

- `app.py`: Streamlit frontend dashboard
- `api_base.py`: discovers FastAPI URL (`TRUSTAI_API_URL`, localhost, WSL → Windows host)
- `time_sync.py`: Google HTTP `Date` → local hour for transaction initiation
- `api.py`: FastAPI backend (auth, risk, AML, core profile, audit APIs)
- `risk_engine.py`: core risk and fraud logic
- `utils.py`: helper functions (IP geolocation, transaction store, badges, chart aggregation)
- `auth_service.py`: demo RBAC login and token management
- `aml_engine.py`: AML pattern checks
- `core_banking.py`: mock core banking integration adapter
- `audit_log.py`: compliance event logging to JSONL

## Features

- Transaction input form (user, amount, location, user baseline data)
- **Transaction method**: UPI, Net Banking, or Mobile Banking
- **Purpose**: Travel, Purchasing, or Other (drives default merchant category for customers)
- **Time**: each **Analyze** call re-syncs against Google’s public time endpoints (`time.google.com` / `www.google.com` HTTP `Date` → local hour); optional local clock fallback
- **Mock transaction feed**: generate realistic transactions (70% normal / 30% suspicious) into `data/transactions_feed.json`, then batch-analyze them in the UI.
- Rule-based risk engine:
  - amount > 2x average
  - unusual location
  - odd hours (12 AM-5 AM)
- Explainable reasons for each flagged transaction
- Dashboard with risk score, fraud alert, decision (`ALLOW`/`STEP_UP_OTP`/`HOLD_REVIEW`), confidence, AML signals
- Recent transaction history persisted to `data/transactions.json`
- Risk distribution bar chart
- User baseline (usual location + average amount) derived from saved real history
- Current location auto-detected using IP geolocation APIs
- RBAC roles (`analyst`, `manager`, `auditor`, `customer`) with protected backend endpoints
- Audit logs in `data/audit_log.jsonl`

## Run Locally

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. (Recommended) Start backend API (from the `TrustAI` folder):

   ```bash
   python run_api.py
   ```

   This binds **`0.0.0.0:8000`**, which is required when Streamlit runs in **WSL** and the API on **Windows**. Equivalent:

   ```bash
   uvicorn api:app --reload --host 0.0.0.0 --port 8000
   ```

   The Streamlit app auto-picks **Windows’ IP from WSL** first when probing the API; override with **`TRUSTAI_API_URL`** if needed (e.g. `http://192.168.1.10:8000`).

4. Run Streamlit:

   ```bash
   streamlit run app.py
   ```

5. Login in Streamlit using demo credentials:

   If the API is **not** running, login still works (**offline demo RBAC**): the same usernames/passwords are checked locally and scoring uses the in-process engine.

   - `analyst1 / analyst123`
   - `manager1 / manager123`
   - `auditor1 / auditor123`
   - `user01 / user01123`
   - `user02 / user02123`

**Note:** `manager` and `auditor` see extra controls (channel, merchant category, velocity, etc.). Keep the API running on `http://127.0.0.1:8000` while using the app.

## Mock transaction generator (ideathon demo)

In the Streamlit UI:

- Click **Generate Transactions** to create a realistic feed under `data/transactions_feed.json`.
- Click **Analyze All Transactions** to run all feed items through `risk_engine.py` and show risk/fraud outputs in a table plus a summary (total + high-risk count).

Optional API (advanced):
- `GET /transactions` returns the latest generated feed for analyst/manager/auditor roles.
