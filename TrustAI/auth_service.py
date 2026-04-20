"""Simple RBAC auth service for demo use."""

from dataclasses import dataclass
from typing import Dict, Optional
from uuid import uuid4


@dataclass
class UserSession:
    username: str
    role: str


# Demo users (replace with DB/SSO in production).
USERS: Dict[str, Dict[str, str]] = {
    "analyst1": {"password": "analyst123", "role": "analyst"},
    "manager1": {"password": "manager123", "role": "manager"},
    "auditor1": {"password": "auditor123", "role": "auditor"},
    "user01": {"password": "user01123", "role": "customer"},
    "user02": {"password": "user02123", "role": "customer"},
}

TOKENS: Dict[str, UserSession] = {}


def authenticate(username: str, password: str) -> Optional[UserSession]:
    record = USERS.get(username)
    if not record:
        return None
    if record["password"] != password:
        return None
    return UserSession(username=username, role=record["role"])


def create_token(session: UserSession) -> str:
    token = str(uuid4())
    TOKENS[token] = session
    return token


def get_session(token: str) -> Optional[UserSession]:
    return TOKENS.get(token)
