"""FastAPI backend for TrustAI."""

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from aml_engine import evaluate_aml
from audit_log import write_audit_event
from auth_service import UserSession, authenticate, create_token, get_session
from core_banking import fetch_account_profile, list_recent_core_transactions
from risk_engine import analyze_transaction
from transaction_generator import FEED_PATH, load_feed

app = FastAPI(title="TrustAI API", version="1.0.0")


class TransactionRequest(BaseModel):
    user_id: str = Field(..., example="U1001")
    transaction_amount: float = Field(..., ge=0, example=5400)
    location: str = Field(..., example="Delhi")
    transaction_hour: int = Field(..., ge=0, le=23, example=2)
    usual_location: str = Field(..., example="Chennai")
    average_transaction_amount: float = Field(..., ge=0, example=2500)
    merchant_category: str = Field(default="other", example="ecommerce")
    channel: str = Field(default="upi", example="upi")
    transaction_method: str = Field(
        default="upi",
        description="Customer rail: upi | netbanking | mobile_banking",
        example="upi",
    )
    transaction_purpose: str = Field(
        default="other",
        description="Declared purpose: travel | purchasing | other",
        example="purchasing",
    )
    is_new_payee: bool = Field(default=False, example=True)
    failed_attempts_24h: int = Field(default=0, ge=0, example=1)
    recent_txn_count_10m: int = Field(default=0, ge=0, example=2)


class LoginRequest(BaseModel):
    username: str
    password: str


def get_current_user(authorization: str = Header(default="")) -> UserSession:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")
    token = authorization.replace("Bearer ", "", 1).strip()
    session = get_session(token)
    if not session:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return session


def require_roles(user: UserSession, allowed_roles: set[str]) -> None:
    if user.role not in allowed_roles:
        raise HTTPException(status_code=403, detail="Forbidden for current role")


def enforce_user_scope(current_user: UserSession, target_user_id: str) -> None:
    """
    Customer users can access only their own user_id.
    Staff roles can access any user.
    """
    if current_user.role == "customer" and current_user.username.lower() != target_user_id.strip().lower():
        raise HTTPException(status_code=403, detail="Customers can only access their own data")


@app.get("/")
def root():
    """Convenience route for browsers."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/auth/login")
def login(payload: LoginRequest) -> dict:
    session = authenticate(payload.username, payload.password)
    if not session:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_token(session)
    return {"access_token": token, "token_type": "bearer", "role": session.role, "username": session.username}


@app.get("/core/profile/{user_id}")
def core_profile(user_id: str, current_user: UserSession = Depends(get_current_user)) -> dict:
    require_roles(current_user, {"analyst", "manager", "auditor", "customer"})
    enforce_user_scope(current_user, user_id)
    return fetch_account_profile(user_id)


@app.get("/core/transactions/{user_id}")
def core_transactions(user_id: str, current_user: UserSession = Depends(get_current_user)) -> dict:
    require_roles(current_user, {"analyst", "manager", "auditor", "customer"})
    enforce_user_scope(current_user, user_id)
    return {"user_id": user_id, "items": list_recent_core_transactions(user_id)}


@app.post("/analyze")
def analyze(payload: TransactionRequest, current_user: UserSession = Depends(get_current_user)) -> dict:
    require_roles(current_user, {"analyst", "manager", "auditor", "customer"})
    enforce_user_scope(current_user, payload.user_id)
    payload_dict = payload.model_dump()
    result = analyze_transaction(payload.model_dump())
    aml_result = evaluate_aml(payload_dict)

    response = {
        "user_id": result.user_id,
        "risk_score": result.risk_score,
        "risk_level": result.risk_level,
        "fraud_alert": result.fraud_alert,
        "decision": result.decision,
        "confidence": result.confidence,
        "reasons": result.reasons,
        "summary": result.summary,
        "aml_score": aml_result["aml_score"],
        "aml_alert": aml_result["aml_alert"],
        "aml_reasons": aml_result["aml_reasons"],
    }

    write_audit_event(
        {
            "actor": current_user.username,
            "role": current_user.role,
            "event": "transaction_analyzed",
            "user_id": result.user_id,
            "risk_level": result.risk_level,
            "decision": result.decision,
            "aml_alert": aml_result["aml_alert"],
        }
    )

    return response


@app.get("/transactions")
def transactions(current_user: UserSession = Depends(get_current_user)) -> dict:
    """Return the generated transaction feed (demo)."""
    require_roles(current_user, {"analyst", "manager", "auditor"})
    items = load_feed(FEED_PATH)
    return {"count": len(items), "items": items[-500:]}


@app.get("/audit/logs")
def audit_logs(current_user: UserSession = Depends(get_current_user)) -> dict:
    require_roles(current_user, {"auditor", "manager"})
    try:
        with open("data/audit_log.jsonl", "r", encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip()]
    except FileNotFoundError:
        lines = []
    return {"count": len(lines), "items": lines[-200:]}
