"""Password login and server-side browser sessions for CampusConnect."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from typing import Annotated, Iterator

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

DATABASE_PATH = Path(os.getenv(
    "CAMPUSCONNECT_DB_PATH",
    str(Path(__file__).resolve().parent / "campusconnect.db"),
))
SESSION_COOKIE_NAME = "campusconnect_session"
CSRF_HEADER_NAME = "X-CSRF-Token"
router = APIRouter(tags=["authentication"])


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


@dataclass(frozen=True)
class AuthenticatedSession:
    session_id_hash: str
    csrf_token: str
    expires_at: int


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=30000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with _connect() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS auth_sessions (
                session_id_hash TEXT PRIMARY KEY,
                csrf_token TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry "
            "ON auth_sessions(expires_at)"
        )


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    """Create an scrypt password verifier suitable for local env configuration."""
    if not password:
        raise ValueError("Password must not be empty")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1,
        dklen=32, maxmem=64 * 1024 * 1024,
    )
    return f"scrypt$16384$8$1${_b64encode(salt)}${_b64encode(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    parsed = _parse_password_hash(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
            dklen=len(expected), maxmem=128 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError, MemoryError):
        return False


def _parse_password_hash(encoded: str) -> tuple[int, int, int, bytes, bytes] | None:
    try:
        algorithm, n_text, r_text, p_text, salt_text, digest_text = encoded.split("$", 5)
        if algorithm != "scrypt":
            return None
        n, r, p = int(n_text), int(r_text), int(p_text)
        salt, expected = _b64decode(salt_text), _b64decode(digest_text)
        if (
            n < 2**14 or n > 2**16 or n & (n - 1) or
            r < 1 or r > 16 or p < 1 or p > 4 or
            len(salt) < 16 or len(salt) > 64 or len(expected) != 32
        ):
            return None
        return n, r, p, salt, expected
    except (ValueError, TypeError, UnicodeError, MemoryError):
        return None


def session_ttl_seconds() -> int:
    raw = os.getenv("AUTH_SESSION_TTL_SECONDS", "28800")
    try:
        ttl = int(raw)
    except ValueError as error:
        raise RuntimeError("AUTH_SESSION_TTL_SECONDS must be a positive integer") from error
    if ttl < 60 or ttl > 30 * 24 * 60 * 60:
        raise RuntimeError("AUTH_SESSION_TTL_SECONDS must be between 60 and 2592000")
    return ttl


def cookie_secure() -> bool:
    raw = os.getenv("AUTH_COOKIE_SECURE")
    production_default = os.getenv("APP_ENV", "development").lower() in {"production", "prod"}
    if raw is None or not raw.strip():
        return production_default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        if production_default:
            raise RuntimeError("AUTH_COOKIE_SECURE cannot be disabled in production")
        return False
    raise RuntimeError("AUTH_COOKIE_SECURE must be a boolean value")


def configured_origins() -> list[str]:
    origins = [
        value.strip().rstrip("/")
        for value in os.getenv("FRONTEND_ORIGIN", "").split(",")
        if value.strip()
    ]
    production = os.getenv("APP_ENV", "development").lower() in {"production", "prod"}
    if not origins and not production:
        origins = ["http://localhost:5173"]
    if not production:
        origins.extend([
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ])
    return list(dict.fromkeys(origins))


def _validate_origin(request: Request) -> None:
    origin = request.headers.get("Origin", "").strip().rstrip("/")
    if not origin or origin not in configured_origins():
        raise HTTPException(status_code=403, detail="Request origin is not allowed.")


def _session_id_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("ascii")).hexdigest()


def _new_session() -> tuple[str, AuthenticatedSession]:
    now = int(datetime.now(timezone.utc).timestamp())
    ttl = session_ttl_seconds()
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    session = AuthenticatedSession(
        session_id_hash=_session_id_hash(session_id),
        csrf_token=csrf_token,
        expires_at=now + ttl,
    )
    with _connect() as connection:
        connection.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now,))
        connection.execute(
            "INSERT INTO auth_sessions(session_id_hash,csrf_token,created_at,expires_at) "
            "VALUES(?,?,?,?)",
            (session.session_id_hash, csrf_token, now, session.expires_at),
        )
    return session_id, session


def _get_session(session_id: str | None) -> AuthenticatedSession | None:
    if not session_id or len(session_id) > 128:
        return None
    now = int(datetime.now(timezone.utc).timestamp())
    session_hash = _session_id_hash(session_id)
    with _connect() as connection:
        row = connection.execute(
            "SELECT session_id_hash,csrf_token,expires_at FROM auth_sessions "
            "WHERE session_id_hash=?",
            (session_hash,),
        ).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= now:
            connection.execute(
                "DELETE FROM auth_sessions WHERE session_id_hash=?", (session_hash,)
            )
            return None
    return AuthenticatedSession(
        session_id_hash=row["session_id_hash"],
        csrf_token=row["csrf_token"],
        expires_at=row["expires_at"],
    )


def require_authenticated_session(
    request: Request,
    csrf_token: Annotated[str | None, Header(alias=CSRF_HEADER_NAME)] = None,
) -> AuthenticatedSession:
    session = _get_session(request.cookies.get(SESSION_COOKIE_NAME))
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    if request.method.upper() not in {"GET", "HEAD", "OPTIONS", "TRACE"}:
        _validate_origin(request)
        if not csrf_token or not hmac.compare_digest(csrf_token, session.csrf_token):
            raise HTTPException(status_code=403, detail="CSRF validation failed.")
    request.state.auth_session = session
    return session


def _set_session_cookie(response: Response, session_id: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=session_ttl_seconds(),
        path="/",
        secure=cookie_secure(),
        httponly=True,
        samesite=("none" if os.getenv("APP_ENV", "development").lower() in {"production", "prod"} else "strict"),
    )


@router.post("/api/auth/login")
def login(data: LoginRequest, request: Request, response: Response) -> dict[str, object]:
    _validate_origin(request)
    response.headers["Cache-Control"] = "no-store"
    encoded = os.getenv("CAMPUSCONNECT_ADMIN_PASSWORD_HASH", "").strip()
    if not encoded or _parse_password_hash(encoded) is None:
        raise HTTPException(status_code=503, detail="Administrator authentication is not configured.")
    if not verify_password(data.password, encoded):
        raise HTTPException(status_code=401, detail="Incorrect password.")

    session_id, session = _new_session()
    _set_session_cookie(response, session_id)
    return {
        "authenticated": True,
        "csrf_token": session.csrf_token,
        "expires_at": datetime.fromtimestamp(session.expires_at, timezone.utc).isoformat(),
    }


@router.get("/api/auth/session")
def get_session(
    response: Response,
    session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "authenticated": True,
        "csrf_token": session.csrf_token,
        "expires_at": datetime.fromtimestamp(session.expires_at, timezone.utc).isoformat(),
    }


@router.post("/api/auth/logout")
def logout(
    response: Response,
    session: Annotated[AuthenticatedSession, Depends(require_authenticated_session)],
) -> dict[str, bool]:
    with _connect() as connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE session_id_hash=?",
            (session.session_id_hash,),
        )
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=cookie_secure(),
        httponly=True,
        samesite=("none" if os.getenv("APP_ENV", "development").lower() in {"production", "prod"} else "strict"),
    )
    return {"success": True}


if __name__ == "__main__":
    password = getpass("New CampusConnect administrator password: ")
    confirm = getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("Passwords did not match.")
    print(hash_password(password))
