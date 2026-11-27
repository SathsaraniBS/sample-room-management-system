import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.edit_window import describe_window, is_window_open
from app.models.user_model import User

# Reads server/app/.env first, then server/.env (neither overrides real env vars).
_APP_DIR = Path(__file__).resolve().parents[1]
load_dotenv(_APP_DIR / ".env")
load_dotenv(_APP_DIR.parent / ".env")

JWT_SECRET = os.getenv("JWT_SECRET", "")
if len(JWT_SECRET) < 32:
    raise RuntimeError(
        "JWT_SECRET is missing or too short. Add a line like JWT_SECRET=<64 hex chars> "
        "to server/app/.env (generate one with: "
        'python -c "import secrets; print(secrets.token_hex(32))").'
    )

JWT_ALGORITHM = "HS256"
COOKIE_NAME = "sr_token"
# Set COOKIE_SECURE=true in .env once the site is served over HTTPS.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
SHORT_SESSION = timedelta(hours=12)
LONG_SESSION = timedelta(days=7)

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# Used so a login for an unknown email takes the same time as a wrong password.
DUMMY_HASH = hash_password("not-a-real-password")


def create_token(user: User, remember: bool) -> tuple[str, int]:
    lifetime = LONG_SESSION if remember else SHORT_SESSION
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "iat": now, "exp": now + lifetime}
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token, int(lifetime.total_seconds())


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")

    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        )

    # Role and active flag are read from the database on every request,
    # so deactivating a user or changing a role takes effect immediately.
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found.")
    return user


def is_edit_window_open() -> bool:
    """Fridays 8:00 AM to 5:30 PM, Sri Lanka time.

    Single source of truth is app.core.edit_window, so the banner, the
    /permissions endpoint and the write guards can never disagree.
    """
    return is_window_open()


def enforce_friday_window(user: User = Depends(get_current_user)) -> User:
    if user.role == "admin":
        return user
    if not is_edit_window_open():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"System Closed: Editing is restricted to {describe_window()}.",
        )
    return user