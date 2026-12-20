import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import User

_ITERATIONS = 200_000
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"{salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$")
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), _ITERATIONS
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except ValueError:
        return False


def create_access_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode(
        {"sub": str(user_id), "exp": expire}, config.SECRET_KEY, algorithm="HS256"
    )


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid or missing token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        if config.ALLOW_ANONYMOUS_READS and request.method in {"GET", "HEAD"}:
            # Local dashboard preview only. Anonymous access is read-only and
            # production config rejects this setting.
            return User(id=0, name="Guest", email="guest@local", password_hash="", role="VIEWER")
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, config.SECRET_KEY, algorithms=["HS256"])
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    if user is None:
        raise unauthorized
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Reject mutations unless the authenticated account has the ADMIN role."""
    if user.id == 0 or str(user.role).upper() != "ADMIN":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access is required")
    return user


def require_device_key(x_api_key: str | None = Header(default=None)):
    """Protects endpoints used by the sensor node / camera."""
    if not x_api_key or not hmac.compare_digest(x_api_key, config.DEVICE_API_KEY):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device API key")


def require_device_key_for_device(device_id: str, x_api_key: str | None = Header(default=None)):
    """Prefer per-device credentials; legacy global key remains for compatibility."""
    expected = config.DEVICE_API_KEYS.get(device_id) or config.DEVICE_API_KEY
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device API key")
