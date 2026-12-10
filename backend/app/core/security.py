import base64
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
import threading
import time
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.models import AuthSession, User

bearer = HTTPBearer(auto_error=False)

JWT_ISSUER = "argus-api"
JWT_AUDIENCE = "argus-client"
REFRESH_COOKIE_NAME = "argus_refresh"
CSRF_COOKIE_NAME = "argus_csrf"
CSRF_HEADER_NAME = "x-argus-csrf"

_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LOCK = threading.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def clear_rate_limits() -> None:
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def enforce_rate_limit(bucket: str, client_key: str, max_requests: int, window_seconds: int = 60) -> None:
    if max_requests <= 0:
        return
    now = time.monotonic()
    cutoff = now - window_seconds
    composite = f"{bucket}:{client_key or 'unknown'}"
    with _RATE_LOCK:
        if len(_RATE_BUCKETS) > 10000:
            stale_keys = [k for k, q in _RATE_BUCKETS.items() if not q or q[-1] < cutoff]
            for k in stale_keys:
                _RATE_BUCKETS.pop(k, None)
        q = _RATE_BUCKETS[composite]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication attempts. Please wait a moment and try again.",
            )
        q.append(now)


def client_ip_for(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(digest_b64.encode())
        actual = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    return hmac.new(settings.secret_key.encode(), raw_token.encode(), hashlib.sha256).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def create_access_token(
    user_id: int,
    token_version: int = 0,
    *,
    session_id: str | None = None,
    is_guest: bool = False,
    ttl_minutes: int | None = None,
) -> str:
    now = int(time.time())
    minutes = ttl_minutes if ttl_minutes is not None else settings.access_token_minutes
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims: dict[str, object] = {
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "sub": str(user_id),
        "ver": token_version,
        "iat": now,
        "exp": now + max(1, minutes) * 60,
        "jti": secrets.token_urlsafe(12),
        "gst": bool(is_guest),
    }
    if session_id:
        claims["sid"] = session_id
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode())
    body = f"{header}.{payload}"
    signature = _b64(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def decode_access_token(token: str) -> dict:
    try:
        header_b64, payload, signature = token.split(".")
        header = json.loads(base64.urlsafe_b64decode(header_b64 + "=" * (-len(header_b64) % 4)))
        if header.get("alg") != "HS256" or header.get("typ") != "JWT":
            raise ValueError("Invalid token header")
        body = f"{header_b64}.{payload}"
        expected = _b64(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid signature")
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if decoded.get("iss") != JWT_ISSUER or decoded.get("aud") != JWT_AUDIENCE:
            raise ValueError("Invalid issuer or audience")
        if int(decoded.get("exp", 0)) < int(time.time()):
            raise ValueError("Expired token")
        return decoded
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session") from exc


def _validate_user_and_session(db: Session, payload: dict, request_path: str) -> User:
    user = db.query(User).filter(User.id == int(payload["sub"]), User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="User is not available")
    if int(payload.get("ver", 0)) != user.auth_token_version:
        raise HTTPException(status_code=401, detail="Session was rotated; sign in again")
    if user.is_guest:
        expires_at = ensure_utc(user.guest_expires_at)
        if expires_at is not None and expires_at < utcnow():
            raise HTTPException(status_code=401, detail="Guest workspace expired; start a new guest session or sign in")
    sid = payload.get("sid")
    if sid:
        session = db.query(AuthSession).filter_by(session_id=str(sid), user_id=user.id).first()
        if not session or session.is_revoked:
            raise HTTPException(status_code=401, detail="Session was revoked; sign in again")
        sess_exp = ensure_utc(session.expires_at)
        if sess_exp is not None and sess_exp < utcnow():
            raise HTTPException(status_code=401, detail="Session expired; refresh or sign in again")
    if user.must_change_password and request_path not in {
        "/api/v1/auth/change-password",
        "/api/v1/auth/me",
        "/api/v1/auth/logout",
        "/api/v1/auth/refresh",
    }:
        raise HTTPException(status_code=403, detail="Password change required before using ARGUS")
    return user


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    return _validate_user_and_session(db, payload, request.url.path)


def get_current_user_with_claims(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> tuple[User, dict]:
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = decode_access_token(credentials.credentials)
    user = _validate_user_and_session(db, payload, request.url.path)
    return user, payload


def resolve_bearer_user(db: Session, *, authorization: str | None = None, request_path: str = "") -> User:
    raw = ""
    if authorization and authorization.lower().startswith("bearer "):
        raw = authorization.split(" ", 1)[1].strip()
    if not raw:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = decode_access_token(raw)
    return _validate_user_and_session(db, payload, request_path)


def require_registered_user(user: User = Depends(get_current_user)) -> User:
    if user.is_guest or user.role == "guest":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This capability requires a registered ARGUS account. Create an account or sign in to continue.",
        )
    return user


def require_admin_user(user: User = Depends(get_current_user)) -> User:
    if user.is_guest or user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required")
    return user


def create_auth_session(
    db: Session,
    user: User,
    *,
    client_type: str = "web",
    user_agent: str = "",
    token_family: str | None = None,
    rotated_from_id: int | None = None,
) -> tuple[AuthSession, str, str]:
    now = utcnow()
    raw_refresh = generate_refresh_token()
    session_id = secrets.token_urlsafe(24)
    family = token_family or secrets.token_urlsafe(18)
    if user.is_guest:
        guest_exp = ensure_utc(user.guest_expires_at) or (now + timedelta(days=settings.guest_retention_days))
        max_refresh = now + timedelta(days=settings.refresh_token_days)
        expires_at = min(guest_exp, max_refresh)
    else:
        expires_at = now + timedelta(days=settings.refresh_token_days)

    row = AuthSession(
        session_id=session_id,
        user_id=user.id,
        token_family=family,
        refresh_token_hash=hash_refresh_token(raw_refresh),
        client_type=(client_type or "web")[:24],
        user_agent=(user_agent or "")[:255],
        is_revoked=False,
        rotated_from_id=rotated_from_id,
        expires_at=expires_at,
        last_used_at=now,
    )
    db.add(row)
    db.flush()
    access_token = create_access_token(
        user.id,
        user.auth_token_version,
        session_id=session_id,
        is_guest=bool(user.is_guest),
    )
    return row, access_token, raw_refresh


def rotate_auth_session(
    db: Session,
    raw_refresh_token: str,
    *,
    client_type: str = "web",
    user_agent: str = "",
) -> tuple[AuthSession, User, str, str]:
    if not raw_refresh_token or len(raw_refresh_token) < 16:
        raise HTTPException(status_code=401, detail="Invalid refresh credential")
    digest = hash_refresh_token(raw_refresh_token)
    existing = db.query(AuthSession).filter_by(refresh_token_hash=digest).first()
    if not existing:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh session")

    if existing.is_revoked:
        # Replay detection: if a rotated/revoked refresh token is presented again,
        # invalidate the entire token family immediately.
        db.query(AuthSession).filter(
            AuthSession.token_family == existing.token_family,
            AuthSession.is_revoked.is_(False),
        ).update({"is_revoked": True, "revoked_reason": "replay_detected"}, synchronize_session=False)
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; session family revoked")

    now = utcnow()
    exp = ensure_utc(existing.expires_at)
    if exp is not None and exp < now:
        existing.is_revoked = True
        existing.revoked_reason = "expired"
        db.commit()
        raise HTTPException(status_code=401, detail="Session expired; sign in again")

    user = db.query(User).filter(User.id == existing.user_id, User.is_active.is_(True)).first()
    if not user:
        existing.is_revoked = True
        existing.revoked_reason = "user_unavailable"
        db.commit()
        raise HTTPException(status_code=401, detail="User is not available")

    if user.is_guest:
        gexp = ensure_utc(user.guest_expires_at)
        if gexp is not None and gexp < now:
            existing.is_revoked = True
            existing.revoked_reason = "guest_expired"
            db.commit()
            raise HTTPException(status_code=401, detail="Guest workspace expired; start a new guest session or sign in")

    # Atomic single-use claim on this refresh row so concurrent refreshes cannot both succeed.
    claimed = (
        db.query(AuthSession)
        .filter(AuthSession.id == existing.id, AuthSession.is_revoked.is_(False))
        .update({"is_revoked": True, "revoked_reason": "rotated", "last_used_at": now}, synchronize_session=False)
    )
    if claimed == 0:
        db.query(AuthSession).filter(
            AuthSession.token_family == existing.token_family,
            AuthSession.is_revoked.is_(False),
        ).update({"is_revoked": True, "revoked_reason": "replay_detected"}, synchronize_session=False)
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token already rotated; sign in again")

    new_session, access_token, new_refresh = create_auth_session(
        db,
        user,
        client_type=client_type or existing.client_type,
        user_agent=user_agent or existing.user_agent,
        token_family=existing.token_family,
        rotated_from_id=existing.id,
    )
    db.commit()
    return new_session, user, access_token, new_refresh


def revoke_user_sessions(db: Session, user_id: int, reason: str = "logout") -> int:
    return (
        db.query(AuthSession)
        .filter(AuthSession.user_id == user_id, AuthSession.is_revoked.is_(False))
        .update({"is_revoked": True, "revoked_reason": reason}, synchronize_session=False)
    )
