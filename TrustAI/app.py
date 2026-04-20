"""TrustAI — realistic banking workflow UI (analyst/auditor view).

Key workflow change:
- Customers generate transactions outside the app (simulated here by a generator).
- Analysts/managers select from a transaction feed and analyze it.
- Auditors are read-only and can only view results/logs.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from aml_engine import evaluate_aml
from audit_log import write_audit_event
from auth_service import authenticate
from risk_engine import analyze_transaction
from transaction_generator import FEED_PATH, append_to_feed, generate_transactions, load_feed
from utils import build_risk_distribution, get_risk_badge, load_transactions, save_transactions

STORE_PATH = "data/transactions.json"  # analysis history
FEED_STORE_PATH = str(FEED_PATH)
AUDIT_LOG_PATH = Path("data/audit_log.jsonl")


def _role_can_generate(role: str) -> bool:
    return role == "analyst"


def _role_can_analyze(role: str) -> bool:
    return role in {"analyst", "manager"}


def _load_audit_events(limit: int = 100) -> List[Dict[str, Any]]:
    try:
        if not AUDIT_LOG_PATH.exists():
            return []
        raw_lines = [ln.strip() for ln in AUDIT_LOG_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
        events: List[Dict[str, Any]] = []
        for line in raw_lines[-limit:]:
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    events.append(obj)
            except json.JSONDecodeError:
                continue
        return events
    except OSError:
        return []


def _purpose_to_engine(purpose: str) -> str:
    mapping = {"Travel": "travel", "Shopping": "purchasing", "Other": "other"}
    return mapping.get(str(purpose).strip(), "other")


def _method_to_engine(method: str) -> str:
    mapping = {"UPI": "upi", "NetBanking": "netbanking", "MobileBanking": "mobile_banking"}
    return mapping.get(str(method).strip(), "upi")


def _merchant_from_purpose(purpose_engine: str) -> str:
    if purpose_engine == "travel":
        return "travel"
    if purpose_engine == "purchasing":
        return "ecommerce"
    return "other"


def build_payload_from_feed_item(item: Dict[str, Any]) -> Dict[str, Any]:
    method_engine = _method_to_engine(item.get("method", "UPI"))
    purpose_engine = _purpose_to_engine(item.get("purpose", "Other"))

    return {
        "user_id": str(item.get("user_id", "")).strip(),
        "transaction_amount": float(item.get("amount", 0.0)),
        "location": str(item.get("location", "")).strip(),
        "transaction_hour": int(item.get("time_hour", 12)),
        "usual_location": str(item.get("usual_location", "")).strip(),
        "average_transaction_amount": float(item.get("average_transaction_amount", 2000.0)),
        "transaction_method": method_engine,
        "transaction_purpose": purpose_engine,
        "channel": method_engine,
        "merchant_category": _merchant_from_purpose(purpose_engine),
        "is_new_payee": False,
        "failed_attempts_24h": 0,
        "recent_txn_count_10m": 1,
    }


st.set_page_config(page_title="TrustAI", layout="wide")

if "auth_role" not in st.session_state:
    st.session_state.auth_role = ""
if "auth_user" not in st.session_state:
    st.session_state.auth_user = ""
if "auth_token" not in st.session_state:
    st.session_state.auth_token = ""

if "feed_items" not in st.session_state:
    st.session_state.feed_items = load_feed(FEED_PATH)
if "selected_txn_id" not in st.session_state:
    st.session_state.selected_txn_id = ""

if "analysis_history" not in st.session_state:
    st.session_state.analysis_history = load_transactions(STORE_PATH)
if "latest_result" not in st.session_state:
    st.session_state.latest_result = None


st.title("TrustAI — Financial Risk & Fraud Detection")
st.caption("Simple workflow: pick a transaction from feed and analyze risk.")

left, right = st.columns([1, 1], gap="large")

with left:
    st.subheader("Login (RBAC)")
    login_user = st.text_input("Username", value=st.session_state.auth_user or "")
    login_pass = st.text_input("Password", type="password", value="")
    login_col, logout_col = st.columns(2)
    with login_col:
        login_clicked = st.button("Login", use_container_width=True)
    with logout_col:
        logout_clicked = st.button("Logout", use_container_width=True)

    if logout_clicked:
        st.session_state.auth_role = ""
        st.session_state.auth_user = ""
        st.session_state.auth_token = ""
        st.session_state.latest_result = None
        st.success("Logged out.")
        st.rerun()

    if login_clicked:
        session = authenticate(login_user, login_pass)
        if session:
            if session.role not in {"analyst", "manager", "auditor"}:
                st.error("Access denied for customers")
                st.stop()
            st.session_state.auth_role = session.role
            st.session_state.auth_user = session.username
            st.session_state.auth_token = "OFFLINE"
            st.success(f"Logged in as {session.username} ({session.role}).")
            st.rerun()
        else:
            st.error("Invalid credentials.")

    if not st.session_state.auth_token:
        st.stop()

    role = str(st.session_state.auth_role)
    st.caption(f"Active role: **{role}** | User: **{st.session_state.auth_user}**")
    st.divider()

    st.subheader("Incoming Transactions")

    st.caption("Controls")
    actions = st.columns([1, 1, 1])
    with actions[0]:
        refresh_clicked = st.button("Refresh Feed", use_container_width=True)
    with actions[1]:
        gen_count = st.number_input(
            "Transactions to generate",
            min_value=1,
            max_value=200,
            value=20,
            step=5,
            label_visibility="collapsed",
        )
    with actions[2]:
        generate_clicked = st.button(
            "Generate Transactions",
            use_container_width=True,
            disabled=not _role_can_generate(role),
        )

    if refresh_clicked:
        st.session_state.feed_items = load_feed(FEED_PATH)

    if generate_clicked:
        new_items = generate_transactions(n=int(gen_count))
        st.session_state.feed_items = append_to_feed(new_items, FEED_PATH)

    if role == "auditor":
        st.caption("Auditor mode is read-only: cannot generate or analyze transactions.")

    feed: List[Dict[str, Any]] = st.session_state.feed_items or []
    if role == "customer":
        current_user = st.session_state.auth_user.strip().lower()
        feed = [
            tx
            for tx in feed
            if str(tx.get("user_id", "")).strip().lower() == current_user
        ]

    if not feed:
        st.warning("No transactions in feed. Refresh or (analyst) generate new transactions.")
        st.stop()

    feed_df = pd.DataFrame(feed)
    show_cols = [
        "txn_id",
        "generated_at",
        "user_id",
        "amount",
        "location",
        "usual_location",
        "time_hour",
        "method",
        "purpose",
    ]
    visible_cols = [c for c in show_cols if c in feed_df.columns]
    table_df = feed_df[visible_cols].tail(50).copy()
    table_df = table_df.rename(
        columns={
            "txn_id": "Transaction ID",
            "generated_at": "Created At",
            "user_id": "User ID",
            "amount": "Amount",
            "location": "Location",
            "usual_location": "Usual Location",
            "time_hour": "Hour",
            "method": "Method",
            "purpose": "Purpose",
        }
    )
    table_df.insert(0, "Select", False)
    edited_df = st.data_editor(
        table_df,
        use_container_width=True,
        hide_index=True,
        disabled=[c for c in table_df.columns if c != "Select"],
        column_config={
            "Select": st.column_config.CheckboxColumn(
                "Select",
                help="Tick one transaction, then click Analyze Selected Transaction.",
                default=False,
            ),
        },
        key="incoming_feed_editor",
    )

    selected_item: Optional[Dict[str, Any]] = None
    selected_rows = edited_df[edited_df["Select"] == True]
    if len(selected_rows) > 1:
        st.warning("Please select only one transaction.")
    elif len(selected_rows) == 1:
        selected_txn_id = str(selected_rows.iloc[0]["Transaction ID"]).strip()
        st.session_state.selected_txn_id = selected_txn_id
        for tx in feed:
            if str(tx.get("txn_id", "")).strip() == selected_txn_id:
                selected_item = tx
                break

    if selected_item:
        with st.expander("Selected transaction details", expanded=False):
            st.write(selected_item)

    analyze_selected_clicked = False
    if role != "auditor":
        analyze_selected_clicked = st.button(
            "Analyze Selected Transaction",
            use_container_width=True,
            type="primary",
            disabled=not (_role_can_analyze(role) and bool(selected_item)),
        )

    if analyze_selected_clicked and selected_item:
        payload = build_payload_from_feed_item(selected_item)
        risk = analyze_transaction(payload)
        aml = evaluate_aml(payload)

        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        result: Dict[str, Any] = {
            "created_at": created_at,
            "txn_id": selected_item.get("txn_id", ""),
            "user_id": risk.user_id,
            "risk_score": risk.risk_score,
            "risk_level": risk.risk_level,
            "fraud_alert": risk.fraud_alert,
            "decision": risk.decision,
            "confidence": risk.confidence,
            "reasons": risk.reasons,
            "summary": risk.summary,
            "aml_score": aml["aml_score"],
            "aml_alert": aml["aml_alert"],
            "aml_reasons": aml["aml_reasons"],
            "transaction_amount": payload["transaction_amount"],
            "location": payload["location"],
            "transaction_hour": payload["transaction_hour"],
            "usual_location": payload["usual_location"],
            "average_transaction_amount": payload["average_transaction_amount"],
            "transaction_method": payload["transaction_method"],
            "transaction_purpose": payload["transaction_purpose"],
            "merchant_category": payload["merchant_category"],
        }

        st.session_state.analysis_history.insert(0, result)
        save_transactions(STORE_PATH, st.session_state.analysis_history)
        st.session_state.latest_result = dict(result)
        write_audit_event(
            {
                "actor": st.session_state.auth_user,
                "role": role,
                "event": "transaction_analyzed",
                "txn_id": selected_item.get("txn_id", ""),
                "user_id": risk.user_id,
                "risk_level": risk.risk_level,
                "decision": risk.decision,
                "aml_alert": aml["aml_alert"],
            }
        )

with right:
    role = str(st.session_state.auth_role)
    current_user = st.session_state.auth_user.strip().lower()

    latest = st.session_state.latest_result
    if role == "customer" and latest:
        latest_user = str(latest.get("user_id", "")).strip().lower()
        if latest_user != current_user:
            latest = None
    if not latest:
        if role != "auditor":
            st.info("Select a transaction and analyze it to view risk output.")
    else:
        st.caption(f"Latest: `{latest.get('txn_id', '')}` at {latest.get('created_at', '')}")
        st.markdown(get_risk_badge(latest["risk_level"]), unsafe_allow_html=True)

        m1, m2, m3 = st.columns(3)
        with m1:
            st.metric("Risk score", f'{latest.get("risk_score", 0)}/100')
        with m2:
            st.metric("Fraud alert", "YES" if latest.get("fraud_alert") else "NO")
        with m3:
            st.metric("Decision", latest.get("decision", "ALLOW"))

        m4, m5 = st.columns(2)
        with m4:
            st.metric("Confidence", f'{latest.get("confidence", 0)}%')
        with m5:
            st.metric("AML score", f'{latest.get("aml_score", 0)}/100')

        # Score explanation in simple key terms for demos.
        amount = float(latest.get("transaction_amount", 0.0))
        avg_amount = float(latest.get("average_transaction_amount", 1.0) or 1.0)
        hour = int(latest.get("transaction_hour", 12))
        location = str(latest.get("location", "")).strip().lower()
        usual_location = str(latest.get("usual_location", "")).strip().lower()
        points = []
        if amount > 2 * avg_amount:
            points.append(("Amount > 2x average", 45))
        if location and usual_location and location != usual_location:
            points.append(("Different location", 35))
        if 0 <= hour <= 5:
            points.append(("Odd hour (0-5)", 25))
        raw_total = sum(p for _, p in points)

        st.markdown("**Why this score? (Key terms)**")
        if points:
            for label, pts in points:
                st.write(f"- {label}: +{pts}")
            st.caption(f"Raw points: {raw_total} -> final score capped at {latest.get('risk_score', 0)}/100")
        else:
            st.write("- No primary anomaly rule triggered")

        st.markdown("**Risk reasons**")
        for reason in latest.get("reasons", []):
            st.write(f"- {reason}")

        st.markdown("**AML reasons**")
        for reason in latest.get("aml_reasons", []):
            st.write(f"- {reason}")

        st.markdown("**Transaction summary**")
        for k, v in (latest.get("summary") or {}).items():
            st.write(f"- {k.replace('_', ' ').title()}: {v}")

    st.divider()
    st.subheader("History & Trends")
    history = st.session_state.analysis_history
    if role == "customer":
        history = [
            row
            for row in history
            if str(row.get("user_id", "")).strip().lower() == current_user
        ]
    if history:
        df = pd.DataFrame(history)
        cols = [c for c in ["created_at", "txn_id", "user_id", "risk_level", "risk_score", "fraud_alert", "decision"] if c in df.columns]
        st.dataframe(df[cols].head(50), use_container_width=True, hide_index=True)

        dist = build_risk_distribution(history)
        st.caption("Risk distribution")
        st.bar_chart(pd.DataFrame({"Risk": list(dist.keys()), "Count": list(dist.values())}).set_index("Risk"))

        if role in {"manager", "analyst"}:
            st.markdown("**High-risk cases**")
            high_df = df[df["risk_level"].astype(str).str.upper() == "HIGH"]
            if len(high_df) == 0:
                st.info("No HIGH risk cases yet.")
            else:
                st.dataframe(high_df[cols].head(50), use_container_width=True, hide_index=True)
    else:
        st.info("No analysis history yet.")

    if role in {"auditor", "manager", "analyst"}:
        st.divider()
        st.subheader("Audit logs")
        st.caption("Created when Analyze Selected Transaction is clicked.")
        events = _load_audit_events(limit=200)
        if not events:
            st.caption("No audit logs found yet (`data/audit_log.jsonl`).")
        else:
            audit_df = pd.DataFrame(events)
            preferred_cols = [
                "timestamp",
                "actor",
                "role",
                "event",
                "txn_id",
                "user_id",
                "risk_level",
                "decision",
                "aml_alert",
            ]
            cols = [c for c in preferred_cols if c in audit_df.columns]
            st.dataframe(audit_df[cols].tail(100), use_container_width=True, hide_index=True)

# Stop executing the old legacy UI below (kept only to avoid partial edits).
raise SystemExit


if "transactions" not in st.session_state:
    st.session_state.transactions = load_transactions(STORE_PATH)
if "detected_location" not in st.session_state:
    st.session_state.detected_location = fetch_ip_location()
if "detected_location_by_user" not in st.session_state:
    st.session_state.detected_location_by_user = load_user_profiles(USER_PROFILE_STORE_PATH)
if "auth_token" not in st.session_state:
    st.session_state.auth_token = ""
if "auth_role" not in st.session_state:
    st.session_state.auth_role = ""
if "auth_user" not in st.session_state:
    st.session_state.auth_user = ""
if "time_sync_meta" not in st.session_state:
    st.session_state.time_sync_meta = fetch_google_synchronized_local_time()
if "use_api" not in st.session_state:
    st.session_state.use_api = True
if "latest_result" not in st.session_state:
    st.session_state.latest_result = None
if "feed_items" not in st.session_state:
    st.session_state.feed_items = load_feed(FEED_PATH)
if "feed_analysis" not in st.session_state:
    st.session_state.feed_analysis = []


def get_visible_transactions() -> list[Dict]:
    """Apply role-based visibility in UI lists/charts."""
    if st.session_state.auth_role == "customer":
        current_user = st.session_state.auth_user.strip().lower()
        return [
            tx
            for tx in st.session_state.transactions
            if str(tx.get("user_id", "")).strip().lower() == current_user
        ]
    return st.session_state.transactions


st.title("TrustAI - Financial Risk & Fraud Detection")
st.caption(
    "AI-assisted transaction screening demo for banking risk teams. "
    "Uses transparent rule-based logic for explainability."
)

left, right = st.columns([1, 1])

with left:
    st.subheader("RBAC Login")
    login_user = st.text_input("Username", value=st.session_state.auth_user or "")
    login_pass = st.text_input("Password", type="password", value="")
    login_col, logout_col = st.columns(2)
    with login_col:
        login_clicked = st.button("Login", use_container_width=True)
    with logout_col:
        logout_clicked = st.button("Logout", use_container_width=True)

    if logout_clicked:
        st.session_state.auth_token = ""
        st.session_state.auth_role = ""
        st.session_state.auth_user = ""
        st.session_state.use_api = True
        st.session_state.latest_result = None
        st.success("Logged out successfully.")
        st.rerun()

    if login_clicked:
        try:
            api_base = active_api_base(refresh=True)
            auth_data = do_login(login_user, login_pass, api_base)
            st.session_state.auth_token = auth_data["access_token"]
            st.session_state.auth_role = auth_data["role"]
            st.session_state.auth_user = auth_data["username"]
            st.session_state.use_api = True
            st.session_state.latest_result = None
            st.success(f"Logged in as {auth_data['username']} ({auth_data['role']}) — API session")
        except requests.RequestException:
            session = authenticate(login_user, login_pass)
            if session:
                st.session_state.auth_token = "OFFLINE"
                st.session_state.auth_role = session.role
                st.session_state.auth_user = session.username
                st.session_state.use_api = False
                st.session_state.latest_result = None
                st.warning(
                    "API unreachable — **offline demo login**. Risk scoring uses the same local engine; "
                    "start `uvicorn api:app` for full API + audit."
                )
            else:
                st.error("Invalid username or password (offline check failed).")

    if not st.session_state.auth_token:
        st.info("Login required to analyze transactions.")
        st.stop()

    if st.session_state.auth_token == "OFFLINE":
        st.caption("Mode: **Offline RBAC** (no FastAPI).")

    st.subheader("Transaction Input")
    is_customer_role = st.session_state.auth_role == "customer"
    default_user_id = st.session_state.auth_user if is_customer_role else "user01"
    user_id = st.text_input("User ID", value=default_user_id, disabled=is_customer_role).strip()
    if is_customer_role:
        user_id = st.session_state.auth_user
        st.caption("Customer accounts are restricted to their own User ID.")
    profile = get_user_profile_from_history(st.session_state.transactions, user_id)

    if st.button("Refresh My Current Location (IP-based)"):
        detected = fetch_ip_location()
        st.session_state.detected_location = detected
        if user_id:
            st.session_state.detected_location_by_user[user_id.lower()] = detected
            save_user_profiles(
                USER_PROFILE_STORE_PATH,
                st.session_state.detected_location_by_user,
            )

    user_detected = st.session_state.detected_location_by_user.get(user_id.lower(), {})
    if not user_detected and user_id:
        st.session_state.detected_location_by_user[user_id.lower()] = st.session_state.detected_location
        save_user_profiles(
            USER_PROFILE_STORE_PATH,
            st.session_state.detected_location_by_user,
        )
        user_detected = st.session_state.detected_location_by_user.get(user_id.lower(), {})
    active_detected = user_detected if user_detected else st.session_state.detected_location

    detected_city = active_detected.get("city", "")
    detected_ip = active_detected.get("ip", "")
    detected_source = active_detected.get("source", "")
    if detected_city:
        st.caption(
            "Detected from public IP "
            f"({detected_ip or 'N/A'}, source: {detected_source or 'N/A'}): {detected_city}"
        )
    else:
        st.caption("Could not auto-detect location from IP. Enter location manually.")

    transaction_amount = st.number_input(
        "Transaction Amount (INR)", min_value=0.0, value=0.0, step=100.0
    )
    location_default = detected_city
    location = st.text_input("Location", value=location_default)
    usual_location_default = profile.get("usual_location") or detected_city
    usual_location = st.text_input("Usual Location", value=usual_location_default)

    st.markdown("**Transaction method & purpose**")
    method_label = st.selectbox(
        "How is the customer paying?",
        options=list(METHOD_LABEL_TO_VALUE.keys()),
        help="UPI, Net Banking, or Mobile Banking",
    )
    purpose_label = st.selectbox(
        "Purpose of this transaction",
        options=list(PURPOSE_LABEL_TO_VALUE.keys()),
        help="Why the customer states they are sending money",
    )
    transaction_method = METHOD_LABEL_TO_VALUE[method_label]
    transaction_purpose = PURPOSE_LABEL_TO_VALUE[purpose_label]

    st.markdown("**Transaction time (Google-synchronized at initiation)**")
    meta = st.session_state.time_sync_meta
    st.caption(
        f"Last reference: **{meta.get('local_iso', '—')}** (hour **{meta.get('hour', '—')}**, "
        f"source: `{meta.get('source', '')}`). "
        "When you click **Analyze Transaction**, the engine re-fetches Google time and uses that hour."
    )
    sync_cols = st.columns([1, 1])
    with sync_cols[0]:
        if st.button("Refresh reference time (Google)", use_container_width=True):
            st.session_state.time_sync_meta = fetch_google_synchronized_local_time()
            st.rerun()
    with sync_cols[1]:
        preview_hour = int(st.session_state.time_sync_meta.get("hour", 12))
        st.metric("Reference hour (preview)", f"{preview_hour:02d}:00")

    historical_avg = profile.get("average_transaction_amount")
    average_transaction_amount = float(historical_avg) if historical_avg else float(transaction_amount)
    show_advanced_controls = st.session_state.auth_role in {"manager", "auditor"}
    if show_advanced_controls:
        merchant_category = st.selectbox(
            "Merchant Category (risk/AML)",
            options=["other", "ecommerce", "grocery", "travel", "forex", "gaming", "crypto", "gift_cards"],
        )
        is_new_payee = st.toggle("New Payee", value=False)
        failed_attempts_24h = st.number_input("Failed Attempts (last 24h)", min_value=0, max_value=20, value=0)
        recent_txn_count_10m = st.number_input("Transactions in last 10 min", min_value=0, max_value=50, value=1)
    else:
        merchant_category = "other"
        if transaction_purpose == "travel":
            merchant_category = "travel"
        elif transaction_purpose == "purchasing":
            merchant_category = "ecommerce"
        is_new_payee = False
        failed_attempts_24h = 0
        recent_txn_count_10m = 1

    st.caption(f"Historical transactions for {user_id or 'this user'}: {profile.get('tx_count', 0)}")
    if profile.get("tx_count", 0) > 0:
        st.caption(
            f"Auto baseline average (from your history): ₹{average_transaction_amount:,.2f}"
        )
    else:
        st.caption(
            "No past transactions yet. Baseline average is initialized from this first transaction."
        )

    analyze_clicked = st.button("Analyze Transaction", use_container_width=True)

    st.divider()
    st.subheader("Mock transaction pipeline")
    gen_cols = st.columns([1, 1, 1])
    with gen_cols[0]:
        gen_count = st.number_input("How many to generate?", min_value=1, max_value=200, value=25, step=5)
    with gen_cols[1]:
        normal_ratio = st.slider("Normal vs suspicious mix", min_value=0.5, max_value=0.9, value=0.7, step=0.05)
    with gen_cols[2]:
        seed = st.number_input("Seed (optional)", min_value=0, max_value=999999, value=42, step=1)

    generate_clicked = st.button("Generate Transactions", use_container_width=True)
    analyze_all_clicked = st.button("Analyze All Transactions", use_container_width=True)

# Hour used for display in form path — actual scoring hour is set again on analyze (Google sync).
transaction_hour = int(st.session_state.time_sync_meta.get("hour", 12))

payload = {
    "user_id": user_id,
    "transaction_amount": transaction_amount,
    "location": location,
    "transaction_hour": transaction_hour,
    "usual_location": usual_location,
    "average_transaction_amount": average_transaction_amount,
    "channel": transaction_method,
    "transaction_method": transaction_method,
    "transaction_purpose": transaction_purpose,
    "merchant_category": merchant_category,
    "is_new_payee": is_new_payee,
    "failed_attempts_24h": int(failed_attempts_24h),
    "recent_txn_count_10m": int(recent_txn_count_10m),
}

if analyze_clicked:
    if not user_id:
        st.error("User ID is required.")
    elif not location.strip():
        st.error("Location is required. Please enter it or refresh IP-based location.")
    elif not usual_location.strip():
        st.error("Usual Location is required.")
    else:
        time_snapshot = fetch_google_synchronized_local_time()
        st.session_state.time_sync_meta = time_snapshot
        payload["transaction_hour"] = int(time_snapshot["hour"])

        used_local_fallback = False
        offline = st.session_state.auth_token == "OFFLINE" or not st.session_state.get("use_api", True)
        if offline:
            result = build_api_response_from_local(payload)
            used_local_fallback = True
        else:
            try:
                api_base = active_api_base(refresh=True)
                response = requests.post(
                    f"{api_base.rstrip('/')}/analyze",
                    json=payload,
                    headers={"Authorization": f"Bearer {st.session_state.auth_token}"},
                    timeout=10,
                )
                response.raise_for_status()
                result = response.json()
            except (requests.RequestException, ValueError):
                # ValueError covers JSON decode issues if the server returns non-JSON.
                result = build_api_response_from_local(payload)
                used_local_fallback = True

        result["created_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        result["transaction_amount"] = transaction_amount
        result["location"] = location
        result["transaction_hour"] = payload["transaction_hour"]
        result["usual_location"] = usual_location
        result["average_transaction_amount"] = average_transaction_amount
        result["channel"] = transaction_method
        result["transaction_method"] = transaction_method
        result["transaction_purpose"] = transaction_purpose
        result["merchant_category"] = merchant_category
        result["is_new_payee"] = is_new_payee
        result["failed_attempts_24h"] = int(failed_attempts_24h)
        result["recent_txn_count_10m"] = int(recent_txn_count_10m)
        result["time_sync_local_iso"] = time_snapshot.get("local_iso", "")
        result["time_sync_source"] = time_snapshot.get("source", "")
        result["time_sync_utc_iso"] = time_snapshot.get("utc_iso", "")

        # Keep dashboard summary aligned with the submitted form (not a stale API-only summary).
        summary = dict(result.get("summary") or {})
        hour = int(payload["transaction_hour"])
        summary.update(
            {
                "transaction_amount": f"₹{float(transaction_amount):,.2f}",
                "average_amount": f"₹{float(average_transaction_amount):,.2f}",
                "location": location.strip(),
                "usual_location": usual_location.strip(),
                "transaction_hour": f"{hour:02d}:00",
            }
        )
        result["summary"] = summary

        st.session_state.transactions.insert(0, result)
        save_transactions(STORE_PATH, st.session_state.transactions)
        st.session_state.latest_result = dict(result)

        if used_local_fallback and not offline:
            st.info(
                "Backend not reached — **scored locally** with the same risk/AML rules. "
                f"API base tried: `{active_api_base()}`. "
                "Start the API from the `TrustAI` folder: **`python run_api.py`** "
                "(or set **`TRUSTAI_API_URL`** and reload this page)."
            )
        elif offline:
            st.info("Offline mode: results are computed locally.")
        st.success(
            f"Analysis used synchronized time **{payload['transaction_hour']:02d}:00** "
            f"(reference `{time_snapshot.get('source', '')}`)."
        )

if generate_clicked:
    new_items = generate_transactions(int(gen_count), normal_ratio=float(normal_ratio), seed=int(seed))
    st.session_state.feed_items = append_to_feed(new_items, FEED_PATH)
    st.success(f"Generated {len(new_items)} transactions into `{FEED_STORE_PATH}`.")

if analyze_all_clicked:
    feed = load_feed(FEED_PATH)
    if not feed:
        st.warning("No feed transactions found. Click **Generate Transactions** first.")
    else:
        analyzed_rows = []
        high_risk_count = 0
        for tx in feed:
            tx_method = str(tx.get("transaction_type", "UPI")).strip()
            tx_purpose = str(tx.get("purpose", "Other")).strip()

            method_map = {"UPI": "upi", "NetBanking": "netbanking"}
            purpose_map = {"Travel": "travel", "Shopping": "purchasing", "Other": "other"}

            transaction_method = method_map.get(tx_method, "upi")
            transaction_purpose = purpose_map.get(tx_purpose, "other")

            merchant_category = "other"
            if transaction_purpose == "travel":
                merchant_category = "travel"
            elif transaction_purpose == "purchasing":
                merchant_category = "ecommerce"

            payload_all = {
                "user_id": tx.get("user_id", ""),
                "transaction_amount": float(tx.get("amount", tx.get("transaction_amount", 0.0))),
                "location": str(tx.get("location", "")),
                "transaction_hour": int(tx.get("time_hour", tx.get("transaction_hour", 12))),
                "usual_location": str(tx.get("usual_location", "")),
                "average_transaction_amount": float(tx.get("average_transaction_amount", 2000.0)),
                "channel": transaction_method,
                "transaction_method": transaction_method,
                "transaction_purpose": transaction_purpose,
                "merchant_category": merchant_category,
                "is_new_payee": False,
                "failed_attempts_24h": 0,
                "recent_txn_count_10m": 1,
            }

            result = analyze_transaction(payload_all)
            aml = evaluate_aml(payload_all)
            risk_level = result.risk_level
            if risk_level == "HIGH":
                high_risk_count += 1

            analyzed_rows.append(
                {
                    "Tx ID": tx.get("id", ""),
                    "User": tx.get("user_id", ""),
                    "Amount (₹)": float(payload_all["transaction_amount"]),
                    "Location": payload_all["location"],
                    "Usual Location": payload_all["usual_location"],
                    "Hour": payload_all["transaction_hour"],
                    "Type": tx_method,
                    "Purpose": tx_purpose,
                    "Risk": risk_level,
                    "Score": result.risk_score,
                    "Fraud Alert": "YES" if result.fraud_alert else "NO",
                    "Top reasons": "; ".join(result.reasons[:2]),
                    "AML Alert": "YES" if aml.get("aml_alert") else "NO",
                }
            )

        st.session_state.feed_analysis = analyzed_rows
        st.session_state.feed_items = feed
        st.success(f"Analyzed {len(feed)} transactions. High-risk: {high_risk_count}.")

with right:
    st.subheader("Risk Output Dashboard")
    st.caption(f"Active role: {st.session_state.auth_role} | User: {st.session_state.auth_user}")
    if st.session_state.auth_token == "OFFLINE" or not st.session_state.get("use_api", True):
        core_profile = fetch_account_profile(user_id)
        st.write(
            "Core Profile (local mock): "
            f"Account `{core_profile.get('account_id', 'N/A')}` | "
            f"Balance: ₹{float(core_profile.get('balance', 0.0)):,.2f}"
        )
    else:
        try:
            core_profile = get_core_profile(user_id, st.session_state.auth_token, active_api_base())
            st.write(
                "Core Profile: "
                f"Account `{core_profile.get('account_id', 'N/A')}` | "
                f"Balance: ₹{float(core_profile.get('balance', 0.0)):,.2f}"
            )
        except requests.RequestException:
            core_profile = fetch_account_profile(user_id)
            st.warning("Core API unavailable — showing local mock core profile.")
            st.write(
                "Core Profile (local mock): "
                f"Account `{core_profile.get('account_id', 'N/A')}` | "
                f"Balance: ₹{float(core_profile.get('balance', 0.0)):,.2f}"
            )

    visible_transactions = get_visible_transactions()
    latest = st.session_state.latest_result
    if latest is None and visible_transactions:
        latest = visible_transactions[0]
    if latest is not None:
        st.caption(
            f"Showing **last submitted** analysis ({latest.get('created_at', '')}). "
            "Change the form and click **Analyze Transaction** again to refresh."
        )
        st.markdown(get_risk_badge(latest["risk_level"]), unsafe_allow_html=True)
        st.metric("Risk Score", f'{latest["risk_score"]}/100')
        st.metric("Fraud Alert", "YES" if latest["fraud_alert"] else "NO")
        st.metric("Decision", latest.get("decision", "ALLOW"))
        st.metric("Confidence", f'{latest.get("confidence", 0)}%')
        st.metric("AML Alert", "YES" if latest.get("aml_alert") else "NO")
        st.metric("AML Score", f'{latest.get("aml_score", 0)}/100')

        if latest.get("time_sync_local_iso"):
            st.caption(
                f"Initiation time reference: **{latest.get('time_sync_local_iso')}** "
                f"({latest.get('time_sync_source', '')})"
            )

        st.markdown("**Explainable AI Reasons**")
        for reason in latest["reasons"]:
            st.write(f"- {reason}")
        st.markdown("**AML Reasons**")
        for reason in latest.get("aml_reasons", []):
            st.write(f"- {reason}")

        st.markdown("**Transaction Summary**")
        for key, value in latest.get("summary", {}).items():
            st.write(f"- {key.replace('_', ' ').title()}: {value}")
    else:
        st.info("Submit a transaction to view risk analysis.")

st.divider()
st.subheader("Mock feed dashboard")
feed_items = st.session_state.feed_items or load_feed(FEED_PATH)
st.caption(f"Feed store: `{FEED_STORE_PATH}`")

summary_cols = st.columns(2)
with summary_cols[0]:
    st.metric("Total transactions (feed)", str(len(feed_items)))
with summary_cols[1]:
    high_count = 0
    for row in st.session_state.feed_analysis:
        if str(row.get("Risk", "")).upper() == "HIGH":
            high_count += 1
    st.metric("High-risk count (last batch)", str(high_count))

if feed_items:
    show_limit = min(50, len(feed_items))
    st.dataframe(pd.DataFrame(feed_items[-show_limit:]), use_container_width=True, hide_index=True)
else:
    st.info("No feed transactions yet. Use **Generate Transactions**.")

if st.session_state.feed_analysis:
    st.markdown("**Batch analysis results**")
    st.dataframe(pd.DataFrame(st.session_state.feed_analysis), use_container_width=True, hide_index=True)

st.subheader("Recent Transactions")
visible_transactions = get_visible_transactions()
if visible_transactions:
    table_rows = []
    for tx in visible_transactions[:10]:
        method = tx.get("transaction_method") or tx.get("channel", "")
        purpose = tx.get("transaction_purpose", "")
        table_rows.append(
            {
                "Time": tx["created_at"],
                "User ID": tx["user_id"],
                "Method": str(method).replace("_", " ").title(),
                "Purpose": str(purpose).title(),
                "Risk": tx["risk_level"],
                "Score": tx["risk_score"],
                "Fraud Alert": "YES" if tx["fraud_alert"] else "NO",
            }
        )
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)
else:
    st.write("No transactions yet.")

st.subheader("Risk Distribution")
distribution = build_risk_distribution(visible_transactions)
chart_df = pd.DataFrame(
    {"Risk Level": list(distribution.keys()), "Count": list(distribution.values())}
)
st.bar_chart(chart_df.set_index("Risk Level"))

st.subheader("Hour-wise Analytics")
if visible_transactions:
    hourly_rows = []
    for tx in visible_transactions:
        hour = int(tx.get("transaction_hour", 0))
        amount = float(tx.get("transaction_amount", 0.0))
        hourly_rows.append({"hour": hour, "amount": amount})

    hourly_df = pd.DataFrame(hourly_rows)
    count_by_hour = (
        hourly_df.groupby("hour")
        .size()
        .reindex(range(24), fill_value=0)
        .reset_index(name="transactions")
    )
    amount_by_hour = (
        hourly_df.groupby("hour")["amount"]
        .sum()
        .reindex(range(24), fill_value=0.0)
        .reset_index(name="total_amount_inr")
    )

    st.caption("Transaction count by hour (0-23) — hours reflect Google-synced initiation where stored")
    st.bar_chart(count_by_hour.set_index("hour"))

    st.caption("Total transaction amount by hour (INR)")
    st.bar_chart(amount_by_hour.set_index("hour"))

    selected_hour = st.slider("Inspect specific hour", min_value=0, max_value=23, value=12, key="inspect_hour")
    selected_count = int(count_by_hour.loc[count_by_hour["hour"] == selected_hour, "transactions"].iloc[0])
    selected_amount = float(
        amount_by_hour.loc[amount_by_hour["hour"] == selected_hour, "total_amount_inr"].iloc[0]
    )
    st.write(f"Transactions at {selected_hour:02d}:00 -> {selected_count}")
    st.write(f"Total amount at {selected_hour:02d}:00 -> ₹{selected_amount:,.2f}")
else:
    st.write("No transactions yet for hour-wise analytics.")
