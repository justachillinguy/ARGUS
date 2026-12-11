import asyncio
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import time
from typing import Any
import uuid

from fastapi import BackgroundTasks, Body, Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.collectors.apps_catalog import important_app_categories, search_important_apps
from app.collectors.apps_osint import (
    annotate_catalog_row, fetch_live_play_app, lookup_local_app, lookup_public_app, play_catalog_stats,
    search_all_play_store, search_play_catalog,
)
from app.collectors.base import CollectionResult, entity as make_entity, evidence as make_evidence
from app.collectors.registry import COLLECTORS, public_module_catalog
from app.collectors.safe_http import SafeFetchError
from app.services.breach_intel import build_breach_remediation
from app.services.ip_classification import classify_public_ip
from app.services.probability import probability_assessment
from app.core.config import settings
from app.core.database import SessionLocal, engine, get_db
from app.core.logging import configure_logging, get_logger
from app.core.migrations import migrate_schema
from app.core.security import (
    CSRF_COOKIE_NAME, CSRF_HEADER_NAME, REFRESH_COOKIE_NAME,
    client_ip_for, create_access_token, create_auth_session, decode_access_token,
    enforce_rate_limit, ensure_utc, get_current_user, get_current_user_with_claims,
    hash_password, hash_refresh_token, require_admin_user, require_registered_user,
    resolve_bearer_user, revoke_user_sessions, rotate_auth_session, utcnow, verify_password,
)
from app.models import (
    AITaskPrompt, AnalystAnnotation, AuditLog, AuthSession, ChangeEvent, CollectionMember, Contradiction, Entity,
    EntityResolution, Evidence, ExtractedAttribute, Hypothesis, IntelligenceRecord, Investigation,
    InvestigationCollection, InvestigationSnapshot, InvestigationSummary, InvestigationTarget,
    EmbeddedCaseJob, InvestigationTask, ModuleRun, MonitoringSchedule, PluginManifest, Relationship, SavedSearch, User,
    GoogleOAuthConnection, GoogleOAuthState, InvestigationEvent, ProviderScoutCandidate, SearchFabricRun, UploadedMedia,
)
from app.schemas import (
    AIQuery, AIModeUpdateRequest, AITaskApproveRequest, AITaskExecuteRequest, AITaskPromptBuildRequest,
    AnnotationCreateRequest, CollectionCreateRequest, ContradictionUpdateRequest, CustomDorkBuildRequest,
    ContextualDorkRequest, DorkSearchRequest, GuestConvertRequest, GuestSessionRequest,
    HypothesisCreateRequest, HypothesisUpdateRequest, Image2LocationRequest,
    IntelligenceCorrelateRequest, IntelligenceIngestRequest, IntelligenceTextRequest, InvestigationCreate,
    InvestigationRunRequest, InvestigationUpdateRequest, LoginRequest, LogoutRequest, MapGeocodeRequest, MonitoringScheduleRequest,
    NLSearchRequest, PluginRegisterRequest, RefreshSessionRequest, RegisterRequest, ResolutionDecisionRequest,
    PasswordChangeRequest, SavedSearchCreateRequest, TargetAddRequest, GoogleOAuthCollectRequest, GoogleOAuthStartRequest,
    UsernameVariantsRequest, ProviderScoutSearchRequest, ProviderScoutReviewRequest, SearchFabricRequest,
)
from app.services.guest_lifecycle import (
    GuestConversionError, cleanup_expired_guests, delete_guest_workspace,
    guest_workspace_summary, transfer_guest_workspace,
)
from app.services.image_geolocation import analyze_image2location
from app.services.map_intelligence import (
    build_investigation_map_intelligence,
    generate_ai_geo_summary,
    geocode_unresolved_investigation_locations,
)
from app.services.palantir_fusion import build_palantir_fusion_dossier
from app.services.portability import MAX_BUNDLE_BYTES, duplicate_investigation, export_investigations_bundle, import_investigations_bundle
from app.services.ai_mode import (
    approve_task_actions, build_task_prompts, endpoint_configured, execute_task_prompt, serialize_task_prompt,
)
from app.services.decoding import analyze_encodings_and_obfuscation
from app.services.dorks import (
    build_custom_dork, compile_dorks_for_target, ghdb_categories,
)
from app.services.contextual_dorks import compile_contextual_dorks
from app.services.intelligence_engine import (
    analyze_content_preview, correlate_intelligence_record, ingest_intelligence_record,
    reprocess_intelligence_record, serialize_intelligence_record,
)
from app.services.analysis import answer_question, generate_hypotheses, refresh_investigation_summary, serialize_summary
from app.services.contradictions import detect_contradictions, serialize_contradiction
from app.services.correlation import persist_result
from app.services.events import event_bus, format_sse, recent_persisted_events
from app.services.graph_engine import build_filtered_graph, entity_drilldown, find_shortest_path
from app.services.plugins import execute_isolated_plugin, register_plugin
from app.services.reporting import build_report_data, render_csv_report, render_html_report
from app.services.resolution import run_entity_resolution, serialize_resolution
from app.services.runtime_capabilities import runtime_capabilities
from app.services.runner import (
    execute_investigation, pause_investigation_tasks, recover_interrupted_tasks,
    resume_investigation_tasks, schedule_module_runs,
)
from app.services.search_nl import filtered_search, natural_language_search
from app.services.username_variants import generate_username_variants
from app.services.provider_scout import discover as scout_discover, serialize_candidate as serialize_scout_candidate
from app.services.search_fabric import (SearchProviderError, provider_catalog as search_provider_catalog,
                                        run_search as run_search_fabric)
from app.services.targets import UPLOADS_DIR, detect_target_type, normalize_target, parse_universal_target, resolve_target_input
from app.services.temporal import build_timeline, upsert_monitoring_schedule
from app.services.google_owner import (
    CALENDAR_READ_SCOPE, GOOGLE_OWNER_SCOPES, PLAY_GAMES_SCOPE, WORKSPACE_CUSTOMER_SCOPE, GoogleOwnerError,
    authorization_url, collect_owner_data, create_pkce_pair, decrypt_secret, encrypt_secret,
    exchange_authorization_code, fetch_owner_profile, oauth_configured, revoke_token, state_digest,
)


_log = get_logger("api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    migrate_schema(engine)
    with SessionLocal() as db:
        if settings.argus_bootstrap_default_admin and db.query(User).filter(User.is_guest.is_(False)).count() == 0:
            bootstrap = User(email="argus@localhost", password_hash=hash_password("argus"),
                             display_name="ARGUS Administrator", role="admin", must_change_password=True)
            db.add(bootstrap)
            db.commit()
            db.refresh(bootstrap)
            audit(db, bootstrap, "auth.default_bootstrap", "user", bootstrap.id,
                  {"username": "argus", "password_change_required": True})
        purged = cleanup_expired_guests(db)
        if purged["purged_workspaces"]:
            _log.info("cleaned expired guest workspaces", extra={"structured": purged})
        recovered = recover_interrupted_tasks(db)
        if recovered:
            _log.info("recovered interrupted tasks on startup", extra={"structured": {"recovered": recovered}})
    embedded_worker = None
    if os.environ.get("ARGUS_EMBEDDED_ANDROID") == "1":
        from app.services.android_jobs import worker as embedded_worker
        embedded_worker.start()
    _log.info("ARGUS API ready", extra={"structured": {"environment": settings.environment}})
    try:
        yield
    finally:
        if embedded_worker is not None:
            embedded_worker.stop()


app = FastAPI(
    title=settings.app_name,
    version="0.2.12",
    description="Adaptive, evidence-bound OSINT intelligence platform",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
    lifespan=lifespan,
)
if os.environ.get("ARGUS_EMBEDDED_ANDROID") == "1":
    from app.services.android_runtime import router as android_runtime_router
    from app.services.android_jobs import router as android_jobs_router
    app.include_router(android_runtime_router)
    app.include_router(android_jobs_router)

_LOCAL_NATIVE_CORS_ORIGINS = (
    "https://localhost",
    "http://localhost",
    "capacitor://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
)
_effective_cors_origins = list(settings.cors_list)
if settings.environment != "production" and "*" not in _effective_cors_origins:
    for _origin in _LOCAL_NATIVE_CORS_ORIGINS:
        if _origin not in _effective_cors_origins:
            _effective_cors_origins.append(_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_effective_cors_origins,
    allow_credentials="*" not in _effective_cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Last-Event-ID", "X-ARGUS-CSRF", "X-ARGUS-Client", "X-Argus-Local-Key"],
)
if "*" not in settings.trusted_host_list:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_host_list)


@app.middleware("http")
async def security_headers(request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    if request.url.path.startswith("/api") and request.url.path != "/api/health":
        _log.info(
            "api request",
            extra={"structured": {"method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": duration_ms}},
        )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.environment == "production":
        response.headers["Content-Security-Policy"] = "default-src 'self'; base-uri 'self'; object-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return response


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def audit(db: Session, user: User | None, action: str, resource_type: str = "", resource_id: str = "", details: dict | None = None):
    db.add(AuditLog(user_id=user.id if user else None, action=action, resource_type=resource_type,
                    resource_id=str(resource_id), details=json.dumps(details or {}, ensure_ascii=False)))
    db.commit()


def owned_investigation(db: Session, user: User, investigation_id: int) -> Investigation:
    record = db.query(Investigation).filter_by(id=investigation_id, owner_id=user.id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return record


def serialize_entity(record: Entity) -> dict:
    data = _safe_json(record.data_json)
    if record.entity_type == "breach" and "remediation" not in data:
        data["remediation"] = build_breach_remediation({"name": record.value, **data})
    elif record.entity_type == "ip" and "breach_status" not in data:
        ip_cls = classify_public_ip(
            record.value,
            org=data.get("org"),
            isp=data.get("isp"),
            asn=data.get("asn"),
            rdap_name=data.get("name"),
        )
        if ip_cls["is_google_ip"]:
            data["breach_status"] = "non_applicable"
            data["breach_status_label"] = ip_cls["breach_status_label"]
            data["infrastructure_provider"] = "Google"
    prob = probability_assessment(record.confidence, source_count=record.source_count or 1)
    return {
        "id": record.id,
        "type": record.entity_type,
        "value": record.value,
        "label": record.label,
        "data": data,
        "confidence": record.confidence,
        **prob,
        "source_count": record.source_count or 1,
        "is_primary_target": bool(record.is_primary_target),
        "first_seen": record.first_seen.isoformat() if record.first_seen else None,
        "last_seen": record.last_seen.isoformat() if record.last_seen else None,
    }


def serialize_evidence(record: Evidence) -> dict:
    prob = probability_assessment(record.confidence, source_count=1, verification_status=record.verification_status)
    return {
        "id": record.id,
        "entity_id": record.entity_id,
        "module_id": record.module_id,
        "source_id": record.source_id or record.module_id,
        "source_name": record.source_name,
        "source_url": record.source_url,
        "collected_at": record.collected_at.isoformat() if record.collected_at else None,
        "retrieved_at": record.retrieved_at.isoformat() if record.retrieved_at else None,
        "publication_at": record.publication_at.isoformat() if record.publication_at else None,
        "evidence_hash": record.evidence_hash,
        "confidence": record.confidence,
        **prob,
        "source_reliability": record.source_reliability if record.source_reliability is not None else record.confidence,
        "verification_status": record.verification_status,
        "observation_tier": record.observation_tier or "normalized_fact",
        "freshness_status": record.freshness_status or "fresh",
        "version": record.version or 1,
        "data": _safe_json(record.normalized_json),
    }


def serialize_hypothesis(h: Hypothesis) -> dict:
    sup = _safe_list(h.supporting_evidence_ids_json)
    con = _safe_list(h.contradictory_evidence_ids_json)
    prob = probability_assessment(h.confidence, source_count=max(1, len(sup)), verification_status="inferred", contradictions_count=len(con))
    return {
        "id": h.id,
        "investigation_id": h.investigation_id,
        "title": h.title,
        "description": h.description,
        "hypothesis_type": h.hypothesis_type,
        "confidence": h.confidence,
        **prob,
        "supporting_evidence_ids": sup,
        "contradictory_evidence_ids": con,
        "assumptions": _safe_list(h.assumptions_json),
        "missing_evidence": _safe_list(h.missing_evidence_json),
        "recommended_steps": _safe_list(h.recommended_steps_json),
        "status": h.status,
        "generated_by": h.generated_by,
        "created_at": h.created_at.isoformat() if h.created_at else None,
        "updated_at": h.updated_at.isoformat() if h.updated_at else None,
    }


def serialize_investigation(record: Investigation, entities_count: int = 0, evidence_count: int = 0, runs_count: int = 0) -> dict:
    return {
        "id": record.id,
        "public_id": record.public_id,
        "title": record.title,
        "description": record.description,
        "target_type": record.target_type,
        "target": record.target,
        "status": record.status,
        "mode": record.mode or "standard",
        "ai_mode": getattr(record, "ai_mode", None) or "hybrid",
        "max_hops": record.max_hops if record.max_hops is not None else 2,
        "max_tasks": record.max_tasks if record.max_tasks is not None else 40,
        "scope": _safe_json(record.scope_json),
        "is_hidden": bool(getattr(record, "is_hidden", False)),
        "exclude_from_correlation": bool(getattr(record, "exclude_from_correlation", False)),
        "paused_at": record.paused_at.isoformat() if record.paused_at else None,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
        "entities_count": entities_count,
        "evidence_count": evidence_count,
        "runs_count": runs_count,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "argus-api", "name": settings.app_name, "version": app.version, "api_version": 1}


@app.post("/api/v1/internal/shutdown", include_in_schema=False)
def internal_shutdown(request: Request):
    expected = os.environ.get("ARGUS_LOCAL_HANDSHAKE", "")
    provided = request.headers.get("x-argus-handshake", "")
    client_host = request.client.host if request.client else ""
    if not expected or not provided or not hmac.compare_digest(expected, provided):
        raise HTTPException(status_code=403, detail="Forbidden")
    if client_host not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="Loopback only")
    server = getattr(app.state, "uvicorn_server", None)
    if server is not None:
        server.should_exit = True
    return {"shutting_down": True}


def _serialize_user(user: User, session: AuthSession | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "is_guest": bool(user.is_guest),
        "must_change_password": bool(user.must_change_password),
    }
    if user.is_guest and user.guest_expires_at:
        exp = ensure_utc(user.guest_expires_at)
        payload["guest_expires_at"] = exp.isoformat() if exp else None
    if session and session.expires_at:
        sexp = ensure_utc(session.expires_at)
        payload["session_expires_at"] = sexp.isoformat() if sexp else None
        payload["session_id"] = session.session_id
    return payload


def _cookie_secure(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return settings.environment.lower() == "production" or request.url.scheme == "https" or forwarded_proto == "https"


def _set_auth_cookies(response: Response, request: Request, raw_refresh: str, csrf_token: str, expires_at: datetime) -> None:
    max_age = max(60, int((ensure_utc(expires_at) - utcnow()).total_seconds())) if expires_at else settings.refresh_token_days * 86400
    secure = _cookie_secure(request)
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/api/v1/auth",
    )


def _clear_auth_cookies(response: Response, request: Request) -> None:
    secure = _cookie_secure(request)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth", httponly=True, samesite="lax", secure=secure)
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/api/v1/auth", httponly=False, samesite="lax", secure=secure)


def _issue_session_payload(
    request: Request,
    response: Response,
    db: Session,
    user: User,
    *,
    client_type: str,
    existing_session: AuthSession | None = None,
    raw_refresh: str | None = None,
    access_token: str | None = None,
) -> dict[str, Any]:
    if existing_session is None or raw_refresh is None or access_token is None:
        session, access_token, raw_refresh = create_auth_session(
            db,
            user,
            client_type=client_type,
            user_agent=request.headers.get("user-agent", ""),
        )
        db.commit()
    else:
        session = existing_session
    csrf_token = secrets.token_urlsafe(24)
    if client_type == "web":
        _set_auth_cookies(response, request, raw_refresh, csrf_token, session.expires_at)
    result: dict[str, Any] = {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "csrf_token": csrf_token,
        "user": _serialize_user(user, session),
    }
    if client_type in {"android", "windows", "cli"}:
        result["refresh_token"] = raw_refresh
    return result


def _validate_new_account_fields(email: str, password: str, display_name: str) -> str:
    cleaned_email = email.strip().lower()
    if "@" not in cleaned_email or "." not in cleaned_email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    if cleaned_email.endswith("@guest.argus.local"):
        raise HTTPException(status_code=422, detail="Reserved guest email domain cannot be registered")
    if len(display_name.strip()) < 2:
        raise HTTPException(status_code=422, detail="Display name must be at least 2 characters")
    if len(password) < 12 or not any(c.isdigit() for c in password) or not any(c.isalpha() for c in password):
        raise HTTPException(status_code=422, detail="Password must be at least 12 characters and include letters and numbers")
    return cleaned_email


@app.get("/api/v1/auth/status")
def auth_status(db: Session = Depends(get_db)):
    initialized = db.query(User).filter(User.is_guest.is_(False)).count() > 0
    bootstrap = (
        db.query(User).filter_by(email="argus@localhost", must_change_password=True, is_guest=False).first()
        if initialized else None
    )
    return {
        "initialized": initialized,
        "initial_setup_required": not initialized,
        "registration_open": (not initialized) or bool(settings.allow_public_registration),
        "public_registration_enabled": bool(settings.allow_public_registration),
        "guest_enabled": bool(settings.guest_enabled),
        "guest_retention_days": settings.guest_retention_days,
        "password_recovery_configured": False,
        "email_verification_configured": False,
        "default_login_available": bool(bootstrap),
        "default_username": "argus" if bootstrap else None,
    }


@app.post("/api/v1/auth/guest")
def create_guest_session(
    request: Request,
    response: Response,
    payload: GuestSessionRequest = Body(default=GuestSessionRequest()),
    db: Session = Depends(get_db),
):
    if not settings.guest_enabled:
        raise HTTPException(status_code=403, detail="Guest sessions are disabled on this server")
    enforce_rate_limit("guest_create", client_ip_for(request), settings.guest_create_rate_limit_per_minute)
    guest_email = f"guest-{uuid.uuid4().hex}@guest.argus.local"
    guest = User(
        email=guest_email,
        password_hash=f"!guest!{secrets.token_hex(32)}",
        display_name="Guest Investigator",
        role="guest",
        is_active=True,
        must_change_password=False,
        is_initial_admin=False,
        is_guest=True,
        guest_expires_at=utcnow() + timedelta(days=max(1, settings.guest_retention_days)),
    )
    db.add(guest)
    db.flush()
    out = _issue_session_payload(request, response, db, guest, client_type=payload.client_type)
    audit(db, guest, "auth.guest.create", "user", guest.id, {"client_type": payload.client_type})
    return out


@app.post("/api/v1/auth/register")
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce_rate_limit("auth", client_ip_for(request), settings.auth_rate_limit_per_minute)
    non_guest_count = db.query(User).filter(User.is_guest.is_(False)).count()
    is_first_admin = non_guest_count == 0
    if not is_first_admin and not settings.allow_public_registration:
        raise HTTPException(status_code=403, detail="Initial registration is closed. Ask an administrator to provision users.")
    email = _validate_new_account_fields(payload.email, payload.password, payload.display_name)
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
        role="admin" if is_first_admin else "analyst",
        is_initial_admin=is_first_admin,
        is_guest=False,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        # A partial unique index arbitrates concurrent first registrations, even
        # when requests use distinct email addresses.
        db.rollback()
        if is_first_admin and not settings.allow_public_registration:
            raise HTTPException(status_code=403, detail="Initial registration is closed. Ask an administrator to provision users.") from exc
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    db.refresh(user)
    out = _issue_session_payload(request, response, db, user, client_type=payload.client_type)
    audit(db, user, "auth.register", "user", user.id, {"role": user.role, "client_type": payload.client_type})
    return out


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce_rate_limit("auth", client_ip_for(request), settings.auth_rate_limit_per_minute)
    login_name = payload.email.strip().lower()
    lookup_email = "argus@localhost" if login_name == "argus" else login_name
    user = db.query(User).filter(func.lower(User.email) == lookup_email, User.is_guest.is_(False)).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username/email or password")
    out = _issue_session_payload(request, response, db, user, client_type=payload.client_type)
    audit(db, user, "auth.login", "user", user.id, {"client_type": payload.client_type})
    return out


@app.post("/api/v1/auth/refresh")
def refresh_session(
    request: Request,
    response: Response,
    payload: RefreshSessionRequest = Body(default=RefreshSessionRequest()),
    db: Session = Depends(get_db),
):
    enforce_rate_limit("auth", client_ip_for(request), settings.auth_rate_limit_per_minute)
    body_token = (payload.refresh_token or "").strip()
    cookie_token = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    using_cookie = not body_token and bool(cookie_token)
    raw_refresh = body_token or cookie_token
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="No refresh session available")
    if using_cookie:
        csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME) or ""
        csrf_header = request.headers.get(CSRF_HEADER_NAME) or ""
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(status_code=403, detail="Missing or invalid CSRF protection header")
    client_type = "web" if using_cookie else payload.client_type
    new_session, user, access_token, new_refresh = rotate_auth_session(
        db,
        raw_refresh,
        client_type=client_type,
        user_agent=request.headers.get("user-agent", ""),
    )
    return _issue_session_payload(
        request,
        response,
        db,
        user,
        client_type=client_type,
        existing_session=new_session,
        raw_refresh=new_refresh,
        access_token=access_token,
    )


@app.post("/api/v1/auth/change-password")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(require_registered_user),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="Choose a new password different from the current password")
    if not any(char.isalpha() for char in payload.new_password) or not any(char.isdigit() for char in payload.new_password):
        raise HTTPException(status_code=422, detail="New password must contain letters and numbers")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.auth_token_version += 1
    revoke_user_sessions(db, user.id, reason="password_change")
    db.commit()
    client_type = "android" if request.headers.get("x-argus-client") == "android" else ("windows" if request.headers.get("x-argus-client") == "windows" else "web")
    out = _issue_session_payload(request, response, db, user, client_type=client_type)
    audit(db, user, "auth.password_change", "user", user.id)
    return {"ok": True, **out}


@app.get("/api/v1/auth/me")
def me(db: Session = Depends(get_db), current: tuple[User, dict] = Depends(get_current_user_with_claims)):
    user, claims = current
    session = None
    if claims.get("sid"):
        session = db.query(AuthSession).filter_by(session_id=str(claims["sid"]), user_id=user.id).first()
    return _serialize_user(user, session)


@app.post("/api/v1/auth/logout")
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest = Body(default=LogoutRequest()),
    db: Session = Depends(get_db),
):
    auth_header = request.headers.get("authorization")
    user: User | None = None
    claims: dict = {}
    if auth_header and auth_header.lower().startswith("bearer "):
        user = resolve_bearer_user(db, authorization=auth_header, request_path=request.url.path)
        claims = decode_access_token(auth_header.split(" ", 1)[1].strip())
    else:
        raw_refresh = (payload.refresh_token or "").strip() or (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
        if not raw_refresh:
            raise HTTPException(status_code=401, detail="Authentication required")
        if not payload.refresh_token:
            csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME) or ""
            csrf_header = request.headers.get(CSRF_HEADER_NAME) or ""
            if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
                raise HTTPException(status_code=403, detail="Missing or invalid CSRF protection header")
        sess = db.query(AuthSession).filter_by(refresh_token_hash=hash_refresh_token(raw_refresh)).first()
        if not sess:
            _clear_auth_cookies(response, request)
            return {"ok": True, "scope": "all_sessions"}
        user = db.query(User).filter_by(id=sess.user_id).first()

    if user is not None:
        if payload.all_sessions:
            # Token versions are account-wide: logout invalidates every bearer and refresh session.
            user.auth_token_version += 1
            revoke_user_sessions(db, user.id, reason="logout_all")
            db.commit()
            audit(db, user, "auth.logout_all_sessions", "user", user.id)
        else:
            sid = claims.get("sid")
            if sid:
                db.query(AuthSession).filter_by(session_id=str(sid), user_id=user.id).update(
                    {"is_revoked": True, "revoked_reason": "logout"}, synchronize_session=False
                )
            db.commit()
            audit(db, user, "auth.logout_session", "user", user.id)
    _clear_auth_cookies(response, request)
    return {"ok": True, "scope": "all_sessions" if payload.all_sessions else "session"}


@app.get("/api/v1/auth/guest/summary")
def guest_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not user.is_guest:
        raise HTTPException(status_code=403, detail="Only guest sessions have a transferable guest workspace")
    return guest_workspace_summary(db, user)


@app.post("/api/v1/auth/guest/convert")
def convert_guest_account(
    payload: GuestConvertRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    enforce_rate_limit("auth", client_ip_for(request), settings.auth_rate_limit_per_minute)
    if not user.is_guest or user.role != "guest":
        raise HTTPException(status_code=403, detail="Only an active guest session can convert or claim a guest workspace")

    if payload.mode == "register":
        non_guest_count = db.query(User).filter(User.is_guest.is_(False)).count()
        is_first_admin = non_guest_count == 0
        if not is_first_admin and not settings.allow_public_registration:
            raise HTTPException(
                status_code=403,
                detail="Public registration is disabled on this server. Sign in to an existing account to transfer your guest work.",
            )
        email = _validate_new_account_fields(payload.email, payload.password, payload.display_name)
        if db.query(User).filter(func.lower(User.email) == email).first():
            raise HTTPException(status_code=409, detail="An account with this email already exists")
        dest_user = User(
            email=email,
            password_hash=hash_password(payload.password),
            display_name=payload.display_name.strip(),
            role="admin" if is_first_admin else "analyst",
            is_initial_admin=is_first_admin,
            is_guest=False,
        )
        try:
            db.add(dest_user)
            db.flush()
            transfer = transfer_guest_workspace(db, user, dest_user)
            new_session, access_token, raw_refresh = create_auth_session(
                db,
                dest_user,
                client_type=payload.client_type,
                user_agent=request.headers.get("user-agent", ""),
            )
            db.add(AuditLog(
                user_id=dest_user.id,
                action="auth.guest.converted_to_new_account",
                resource_type="user",
                resource_id=str(dest_user.id),
                details=json.dumps(transfer, ensure_ascii=False),
            ))
            db.commit()
        except GuestConversionError as exc:
            db.rollback()
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="Account creation conflicted with an existing user") from exc
        except Exception:
            db.rollback()
            raise
    else:
        login_name = payload.email.strip().lower()
        lookup_email = "argus@localhost" if login_name == "argus" else login_name
        dest_user = db.query(User).filter(func.lower(User.email) == lookup_email, User.is_guest.is_(False)).first()
        if not dest_user or not dest_user.is_active or not verify_password(payload.password, dest_user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid username/email or password")
        if not payload.confirm_transfer:
            return {
                "preview": True,
                "summary": guest_workspace_summary(db, user),
                "destination_user": _serialize_user(dest_user),
            }
        try:
            transfer = transfer_guest_workspace(db, user, dest_user)
            new_session, access_token, raw_refresh = create_auth_session(
                db,
                dest_user,
                client_type=payload.client_type,
                user_agent=request.headers.get("user-agent", ""),
            )
            db.add(AuditLog(
                user_id=dest_user.id,
                action="auth.guest.converted_to_existing_account",
                resource_type="user",
                resource_id=str(dest_user.id),
                details=json.dumps(transfer, ensure_ascii=False),
            ))
            db.commit()
        except GuestConversionError as exc:
            db.rollback()
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except Exception:
            db.rollback()
            raise

    out = _issue_session_payload(
        request,
        response,
        db,
        dest_user,
        client_type=payload.client_type,
        existing_session=new_session,
        raw_refresh=raw_refresh,
        access_token=access_token,
    )
    out["transfer"] = transfer
    return out


@app.delete("/api/v1/auth/guest")
def delete_own_guest_workspace(request: Request, response: Response, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not user.is_guest:
        raise HTTPException(status_code=403, detail="Only guest workspaces can be deleted with this endpoint")
    result = delete_guest_workspace(db, user)
    _clear_auth_cookies(response, request)
    return result


@app.post("/api/v1/admin/guests/cleanup")
def admin_cleanup_guests(db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    result = cleanup_expired_guests(db)
    audit(db, user, "admin.guests.cleanup", "user", str(user.id), result)
    return result


@app.get("/api/v1/google/oauth/status")
def google_oauth_status(db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    connection = db.query(GoogleOAuthConnection).filter_by(owner_id=user.id).first()
    return {
        "configured": oauth_configured(),
        "connected": bool(connection),
        "account_email": connection.google_email if connection else "",
        "display_name": connection.display_name if connection else "",
        "profile_photo_url": connection.profile_photo_url if connection else "",
        "granted_scopes": connection.granted_scopes.split() if connection else [],
        "owner_email_match_required": user.email,
        "play_games_profile_enabled": PLAY_GAMES_SCOPE in (connection.granted_scopes.split() if connection else []),
        "calendar_read_enabled": CALENDAR_READ_SCOPE in (connection.granted_scopes.split() if connection else []),
        "workspace_admin_scope_enabled": WORKSPACE_CUSTOMER_SCOPE in (connection.granted_scopes.split() if connection else []),
        "private_data_scope": "Connected account owner's OIDC profile; Play Games profile and primary Calendar require separate OAuth scope grants and per-collection confirmation.",
    }


@app.post("/api/v1/google/oauth/start")
def google_oauth_start(
    payload: GoogleOAuthStartRequest = Body(default=GoogleOAuthStartRequest()),
    db: Session = Depends(get_db),
    user: User = Depends(require_registered_user),
):
    if not oauth_configured():
        raise HTTPException(status_code=503, detail="Google OAuth client, redirect URI, and token encryption key must be configured server-side")
    requested_scopes = list(GOOGLE_OWNER_SCOPES)
    if payload.request_calendar_scope:
        requested_scopes.append(CALENDAR_READ_SCOPE)
    if payload.request_play_games_scope:
        requested_scopes.append(PLAY_GAMES_SCOPE)
    if payload.request_workspace_admin_scope:
        requested_scopes.append(WORKSPACE_CUSTOMER_SCOPE)
    now = datetime.now(timezone.utc)
    db.query(GoogleOAuthState).filter(GoogleOAuthState.expires_at < now).delete(synchronize_session=False)
    state = secrets.token_urlsafe(32)
    verifier, challenge = create_pkce_pair()
    row = GoogleOAuthState(
        state_hash=state_digest(state),
        owner_id=user.id,
        encrypted_code_verifier=encrypt_secret(verifier),
        requested_scopes=" ".join(requested_scopes),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.add(row)
    db.commit()
    audit(db, user, "google.oauth.start", "google_account", user.id, {"scopes": requested_scopes})
    return {
        "authorization_url": authorization_url(state, challenge, tuple(requested_scopes)),
        "expires_in_seconds": 600,
        "scopes": requested_scopes,
    }


@app.get("/api/v1/google/oauth/callback", response_class=HTMLResponse)
def google_oauth_callback(
    state: str = Query(default="", min_length=16, max_length=256),
    code: str = Query(default="", max_length=4096),
    error: str = Query(default="", max_length=256),
    db: Session = Depends(get_db),
):
    if not state:
        raise HTTPException(status_code=400, detail="Missing OAuth state")
    row = db.query(GoogleOAuthState).filter_by(state_hash=state_digest(state), consumed_at=None).first()
    if not row:
        raise HTTPException(status_code=400, detail="OAuth state is invalid or already used")
    expires_at = row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        row.consumed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=400, detail="OAuth state expired; restart account connection")
    owner = db.query(User).filter_by(id=row.owner_id, is_active=True).first()
    row.consumed_at = datetime.now(timezone.utc)
    db.commit()  # one-time state is consumed before any external request
    if not owner:
        raise HTTPException(status_code=400, detail="OAuth owner is no longer available")
    if error or not code:
        audit(db, owner, "google.oauth.cancelled", "google_account", owner.id)
        return HTMLResponse("<h1>Google connection not completed</h1><p>Authorization was cancelled. Return to ARGUS and try again if appropriate.</p>", status_code=200)
    token_data: dict = {}
    access_token = ""
    try:
        verifier = decrypt_secret(row.encrypted_code_verifier)
        token_data = exchange_authorization_code(code, verifier)
        access_token = str(token_data.get("access_token") or "")
        if not access_token:
            raise GoogleOwnerError("Google did not return an access token")
        profile = fetch_owner_profile(access_token)
    except (GoogleOwnerError, SafeFetchError) as exc:
        try:
            revoke_token(str(token_data.get("refresh_token") or access_token))
        except SafeFetchError:
            pass
        audit(db, owner, "google.oauth.failed", "google_account", owner.id, {"reason": str(exc)[:180]})
        raise HTTPException(status_code=502, detail="Google authorization could not be completed. Verify OAuth setup and retry.") from exc

    if profile["email"].casefold() != owner.email.casefold():
        try:
            revoke_token(str(token_data.get("refresh_token") or access_token))
        except SafeFetchError:
            pass
        audit(db, owner, "google.oauth.rejected", "google_account", owner.id, {"reason": "verified_email_mismatch"})
        raise HTTPException(status_code=403, detail="Connected Google email must match the signed-in ARGUS account. No token was stored.")

    scopes = str(token_data.get("scope") or row.requested_scopes or " ".join(GOOGLE_OWNER_SCOPES))
    prior = db.query(GoogleOAuthConnection).filter_by(owner_id=owner.id).first()
    refresh_token = str(token_data.get("refresh_token") or "")
    if not refresh_token and prior and prior.google_subject == profile["google_subject"]:
        refresh_token = decrypt_secret(prior.encrypted_refresh_token)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(token_data.get("expires_in") or 3600))
    if prior:
        if prior.google_subject != profile["google_subject"]:
            try:
                revoke_token(decrypt_secret(prior.encrypted_refresh_token) or decrypt_secret(prior.encrypted_access_token))
            except (GoogleOwnerError, SafeFetchError):
                pass
        db.delete(prior)
        db.flush()
    connection = GoogleOAuthConnection(
        owner_id=owner.id,
        google_subject=profile["google_subject"],
        google_email=profile["email"],
        display_name=profile["display_name"],
        profile_photo_url=profile["profile_photo_url"],
        granted_scopes=scopes,
        encrypted_access_token=encrypt_secret(access_token),
        encrypted_refresh_token=encrypt_secret(refresh_token),
        access_token_expires_at=expires_at,
    )
    db.add(connection)
    db.commit()
    audit(db, owner, "google.oauth.connected", "google_account", owner.id, {"email": profile["email"], "scopes": scopes.split()})
    return HTMLResponse("<h1>Google account connected</h1><p>Owner-authorized profile access is ready. Play Games profile and Calendar data are collected only when separately selected and explicitly confirmed in ARGUS.</p><p>You may close this window and return to ARGUS.</p>", status_code=200)


@app.delete("/api/v1/google/oauth/connection")
def google_oauth_disconnect(db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    connection = db.query(GoogleOAuthConnection).filter_by(owner_id=user.id).first()
    if not connection:
        return {"disconnected": True}
    try:
        from app.services.google_owner import revoke_connection
        revoke_connection(connection)
    except (GoogleOwnerError, SafeFetchError):
        pass
    db.delete(connection)
    db.commit()
    audit(db, user, "google.oauth.disconnected", "google_account", user.id)
    return {"disconnected": True}


@app.post("/api/v1/google/oauth/collect")
def google_oauth_collect(
    payload: GoogleOAuthCollectRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_registered_user),
):
    if not payload.confirm_owner_authorized:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required to collect data from the connected account owner")
    connection = db.query(GoogleOAuthConnection).filter_by(owner_id=user.id).first()
    if not connection:
        raise HTTPException(status_code=409, detail="Connect the matching owner Google account first")
    investigation = owned_investigation(db, user, payload.investigation_id)
    scope = _safe_json(investigation.scope_json)
    if investigation.target_type != "email" or investigation.target.strip().casefold() != connection.google_email.casefold():
        raise HTTPException(status_code=403, detail="Owner-authorized collection is limited to an email investigation matching the connected, verified Google account")
    if not scope.get("authorization_confirmed"):
        raise HTTPException(status_code=403, detail="The investigation must record authorization confirmation before owner data is collected")
    granted_scopes = connection.granted_scopes.split()
    if payload.include_primary_calendar_events and CALENDAR_READ_SCOPE not in granted_scopes:
        raise HTTPException(status_code=403, detail="Calendar read scope was not granted; reconnect and select the Calendar permission")
    if payload.include_play_games_profile and PLAY_GAMES_SCOPE not in granted_scopes:
        raise HTTPException(status_code=403, detail="Play Games scope was not granted; reconnect and select the Play Games permission")
    if payload.include_workspace_customer_data and WORKSPACE_CUSTOMER_SCOPE not in granted_scopes:
        raise HTTPException(status_code=403, detail="Workspace Admin SDK scope was not granted; reconnect and select the Workspace administrator permission")
    try:
        result = collect_owner_data(
            connection,
            include_calendar_events=payload.include_primary_calendar_events,
            include_play_games_profile=payload.include_play_games_profile,
            include_workspace_customer_data=payload.include_workspace_customer_data,
            max_events=payload.max_events,
        )
    except (GoogleOwnerError, SafeFetchError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    from app.services.google_owner import GoogleOwnerPersistAdapter
    entities_added, evidence_added = persist_result(db, investigation.id, GoogleOwnerPersistAdapter(), result)
    # Do not automatically send owner-authorized personal data to a configured LLM provider.
    audit(db, user, "google.oauth.collect", "investigation", investigation.id, {
        "include_primary_calendar_events": payload.include_primary_calendar_events,
        "include_play_games_profile": payload.include_play_games_profile,
        "include_workspace_customer_data": payload.include_workspace_customer_data,
        "max_events": payload.max_events if payload.include_primary_calendar_events else 0,
        "entities_added": entities_added,
        "evidence_added": evidence_added,
    })
    return {
        "collected": True,
        "entities_added": entities_added,
        "evidence_added": evidence_added,
        "warnings": result.warnings,
        "collection_scope": "connected_google_owner_only",
        "calendar_events_requested": payload.include_primary_calendar_events,
    }


@app.get("/api/v1/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    investigations = db.query(Investigation).filter(Investigation.owner_id == user.id, Investigation.is_hidden.is_(False))
    inv_rows = investigations.all()
    inv_by_id = {item.id: item for item in inv_rows}
    investigation_ids = list(inv_by_id.keys())
    ai_configured = bool(
        (settings.openai_compatible_base_url and settings.openai_compatible_model)
        or (settings.anthropic_api_key and settings.anthropic_model)
        or settings.ollama_model
    )
    source_summary = {
        "registered_collectors": len(COLLECTORS),
        "ai_configured": ai_configured,
        "google_oauth_ready": settings.google_owner_oauth_ready,
        "hibp_configured": bool(settings.hibp_api_key),
        "nvd_configured": bool(settings.nvd_api_key),
        "abusech_configured": bool(settings.abusech_auth_key),
        "searxng_configured": bool(settings.searxng_url),
    }
    if not investigation_ids:
        return {
            "active_investigations": 0, "running_investigations": 0, "completed_investigations": 0, "entities": 0, "evidence": 0,
            "relationships_count": 0,
            "high_confidence_relationships": 0, "unresolved_contradictions": 0, "change_events": 0,
            "active_hypotheses": 0, "pending_resolutions": 0, "recent_activity": [],
            "module_runs": {"completed": 0, "failed": 0, "running": 0},
            "task_queue": {"queued": 0, "running": 0, "failed": 0},
            "agent_activity": {"total_prompts": 0, "pending_prompts": 0, "executed_prompts": 0, "approved_prompts": 0, "recent_prompts": []},
            "recent_findings": [],
            "pending_resolution_items": [],
            "recent_failed_runs": [],
            "recent_graph_changes": [],
            "source_summary": source_summary,
        }
    active = investigations.filter(Investigation.status.in_(["pending", "running", "paused"])).count()
    completed = investigations.filter(Investigation.status == "completed").count()
    entities_count = db.query(Entity).filter(Entity.investigation_id.in_(investigation_ids)).count()
    evidence_count = db.query(Evidence).filter(Evidence.investigation_id.in_(investigation_ids)).count()
    relationships_count = db.query(Relationship).filter(Relationship.investigation_id.in_(investigation_ids)).count()
    high_conf_rels = db.query(Relationship).filter(Relationship.investigation_id.in_(investigation_ids), Relationship.confidence >= 0.8).count()
    unresolved_contras = db.query(Contradiction).filter(Contradiction.investigation_id.in_(investigation_ids), Contradiction.status == "unresolved").count()
    change_events_q = db.query(ChangeEvent).filter(ChangeEvent.investigation_id.in_(investigation_ids))
    change_events = change_events_q.count()
    active_hyps = db.query(Hypothesis).filter(Hypothesis.investigation_id.in_(investigation_ids), Hypothesis.status == "active").count()
    pending_res_q = db.query(EntityResolution).filter(EntityResolution.investigation_id.in_(investigation_ids), EntityResolution.decision_state == "proposed")
    pending_res = pending_res_q.count()
    runs = db.query(ModuleRun).filter(ModuleRun.investigation_id.in_(investigation_ids))
    run_stats = {status_name: runs.filter(ModuleRun.status == status_name).count() for status_name in ["completed", "failed", "running"]}
    tasks_q = db.query(InvestigationTask).filter(InvestigationTask.investigation_id.in_(investigation_ids))
    task_queue = {
        "queued": tasks_q.filter(InvestigationTask.status == "queued").count(),
        "running": tasks_q.filter(InvestigationTask.status == "running").count(),
        "failed": tasks_q.filter(InvestigationTask.status.in_(["failed", "dead_letter"])).count(),
    }
    prompts_q = db.query(AITaskPrompt).filter(AITaskPrompt.investigation_id.in_(investigation_ids))
    recent_prompts = [
        {
            "id": p.id,
            "investigation_id": p.investigation_id,
            "investigation_title": inv_by_id[p.investigation_id].title if p.investigation_id in inv_by_id else f"#{p.investigation_id}",
            "title": p.title,
            "status": p.status,
            "execution_mode": p.execution_mode,
            "executed_by": p.executed_by,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None,
        }
        for p in prompts_q.order_by(AITaskPrompt.updated_at.desc()).limit(6).all()
    ]
    agent_activity = {
        "total_prompts": prompts_q.count(),
        "pending_prompts": prompts_q.filter(AITaskPrompt.status == "pending").count(),
        "executed_prompts": prompts_q.filter(AITaskPrompt.status == "executed").count(),
        "approved_prompts": prompts_q.filter(AITaskPrompt.status == "approved").count(),
        "recent_prompts": recent_prompts,
    }
    recent_findings = [
        {
            "id": ent.id,
            "investigation_id": ent.investigation_id,
            "investigation_title": inv_by_id[ent.investigation_id].title if ent.investigation_id in inv_by_id else f"#{ent.investigation_id}",
            "type": ent.entity_type,
            "value": ent.value,
            "label": ent.label or ent.value,
            "confidence": ent.confidence,
            "source_count": ent.source_count or 1,
            "last_seen": ent.last_seen.isoformat() if ent.last_seen else None,
        }
        for ent in (
            db.query(Entity)
            .filter(Entity.investigation_id.in_(investigation_ids), Entity.is_primary_target.is_(False), Entity.confidence >= 0.75)
            .order_by(Entity.confidence.desc(), Entity.last_seen.desc())
            .limit(8)
            .all()
        )
    ]
    pending_res_rows = pending_res_q.order_by(EntityResolution.confidence.desc()).limit(6).all()
    res_entity_ids = {r.source_entity_id for r in pending_res_rows} | {r.target_entity_id for r in pending_res_rows}
    res_entities = {e.id: e for e in db.query(Entity).filter(Entity.id.in_(list(res_entity_ids))).all()} if res_entity_ids else {}
    pending_resolution_items = [
        {
            "id": r.id,
            "investigation_id": r.investigation_id,
            "investigation_title": inv_by_id[r.investigation_id].title if r.investigation_id in inv_by_id else f"#{r.investigation_id}",
            "classification": r.classification,
            "confidence": r.confidence,
            "source_value": res_entities[r.source_entity_id].value if r.source_entity_id in res_entities else "?",
            "target_value": res_entities[r.target_entity_id].value if r.target_entity_id in res_entities else "?",
        }
        for r in pending_res_rows
    ]
    recent_failed_runs = [
        {
            "id": r.id,
            "investigation_id": r.investigation_id,
            "investigation_title": inv_by_id[r.investigation_id].title if r.investigation_id in inv_by_id else f"#{r.investigation_id}",
            "module_id": r.module_id,
            "target_value": r.target_value,
            "error_message": r.error_message,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        }
        for r in runs.filter(ModuleRun.status == "failed").order_by(ModuleRun.id.desc()).limit(8).all()
    ]
    recent_graph_changes = [
        {
            "id": ch.id,
            "investigation_id": ch.investigation_id,
            "investigation_title": inv_by_id[ch.investigation_id].title if ch.investigation_id in inv_by_id else f"#{ch.investigation_id}",
            "change_type": ch.change_type,
            "severity": ch.severity,
            "summary": ch.summary,
            "detected_at": ch.detected_at.isoformat() if ch.detected_at else None,
        }
        for ch in change_events_q.order_by(ChangeEvent.detected_at.desc()).limit(8).all()
    ]
    recent = investigations.order_by(Investigation.updated_at.desc()).limit(6).all()
    activity = [{"id": r.id, "title": r.title, "target": r.target, "target_type": r.target_type, "status": r.status, "mode": r.mode, "updated_at": r.updated_at.isoformat() if r.updated_at else None} for r in recent]
    return {
        "active_investigations": active,
        "running_investigations": sum(item.status == "running" for item in inv_rows),
        "completed_investigations": completed,
        "entities": entities_count,
        "evidence": evidence_count,
        "relationships_count": relationships_count,
        "high_confidence_relationships": high_conf_rels,
        "unresolved_contradictions": unresolved_contras,
        "change_events": change_events,
        "active_hypotheses": active_hyps,
        "pending_resolutions": pending_res,
        "recent_activity": activity,
        "module_runs": run_stats,
        "task_queue": task_queue,
        "agent_activity": agent_activity,
        "recent_findings": recent_findings,
        "pending_resolution_items": pending_resolution_items,
        "recent_failed_runs": recent_failed_runs,
        "recent_graph_changes": recent_graph_changes,
        "source_summary": source_summary,
    }


@app.get("/api/v1/provider-scout/status")
def provider_scout_status(user: User = Depends(get_current_user)):
    return {"sources": [{"id": "github", "search_supported": True, "configured": True,
                          "runtime_health": "not_checked", "cost_note": "Public GitHub REST search; unauthenticated rate limits apply."},
                         {"id": "searxng", "search_supported": True, "configured": bool(settings.searxng_url),
                          "runtime_health": "not_checked", "cost_note": "Operator-configured SearXNG; upstream engine limits apply."},
                         {"id": "web", "search_supported": False, "configured": False,
                          "credential_present": bool(settings.brave_search_api_key), "runtime_health": "not_checked",
                          "cost_note": "Disabled until Search Fabric has enforceable per-user spend limits; no query will be sent."}],
            "requires_confirmation": True, "candidate_execution_enabled": False}


@app.post("/api/v1/provider-scout/search")
def provider_scout_search(request: ProviderScoutSearchRequest, db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    if not request.confirm_external_search:
        raise HTTPException(status_code=400, detail="Confirm that the search phrase will be sent to the selected external search provider(s). Do not include investigation targets or personal data unless separately authorized.")
    result = scout_discover(db, user.id, request.query.strip(), request.sources)
    audit(db, user, "provider_scout_search", "provider_scout", details={"sources": request.sources, "candidates_upserted": result["candidates_upserted"]})
    return result


@app.get("/api/v1/provider-scout/candidates")
def provider_scout_candidates(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(ProviderScoutCandidate).filter_by(owner_id=user.id).order_by(ProviderScoutCandidate.discovered_at.desc()).limit(300).all()
    return {"items": [serialize_scout_candidate(row) for row in rows], "total": len(rows), "execution_enabled": False}


@app.patch("/api/v1/provider-scout/candidates/{candidate_id}")
def provider_scout_review(candidate_id: int, request: ProviderScoutReviewRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(ProviderScoutCandidate).filter_by(id=candidate_id, owner_id=user.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Provider Scout candidate not found")
    row.review_state = request.decision
    row.review_note = request.note.strip()
    row.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, user, "provider_scout_candidate_review", "provider_scout_candidate", str(row.id), {"decision": request.decision})
    return serialize_scout_candidate(row)


@app.get("/api/v1/search-fabric/providers")
def search_fabric_providers(user: User = Depends(get_current_user)):
    return {"providers": search_provider_catalog(), "default_mode": "auto_free_only", "paid_auto_fallback": False,
            "health_note": "Configuration is reported; upstream availability is not probed."}


@app.post("/api/v1/search-fabric/search", status_code=201)
def search_fabric_search(request: SearchFabricRequest, db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    if not request.confirm_external_search:
        raise HTTPException(status_code=400, detail="Confirm that this query will be sent to the selected search provider(s). Search phrases may disclose investigation data.")
    if request.investigation_id is not None:
        owned_investigation(db, user, request.investigation_id)
    filters = {"query_kind": request.query_kind, "site_domains": request.site_domains, "language": request.language,
               "region": request.region, "time_range": request.time_range, "safe_search": request.safe_search,
               "page": request.page, "limit": request.limit}
    try:
        result = run_search_fabric(request.query, request.providers, filters)
    except SearchProviderError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
    completed = any(value.get("status") == "completed" for value in result["provider_outcomes"].values())
    run = SearchFabricRun(
        owner_id=user.id, investigation_id=request.investigation_id, query_text=request.query,
        query_kind=request.query_kind, status="completed" if completed else "unavailable",
        providers_json=json.dumps(result["selected_providers"]), plan_json=json.dumps(result["plan"], ensure_ascii=False),
        filters_json=json.dumps(filters, ensure_ascii=False), results_json=json.dumps(result["results"], ensure_ascii=False),
        failures_json=json.dumps(result["provider_outcomes"], ensure_ascii=False), result_count=result["result_count"],
    )
    db.add(run)
    db.commit()
    result["run_id"] = run.id
    result["created_at"] = run.created_at.isoformat()
    audit(db, user, "search_fabric_run", "search_fabric_run", str(run.id),
          {"providers": result["selected_providers"], "result_count": result["result_count"], "status": run.status})
    return result


@app.get("/api/v1/search-fabric/runs")
def search_fabric_runs(limit: int = Query(50, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(SearchFabricRun).filter_by(owner_id=user.id).order_by(SearchFabricRun.created_at.desc()).limit(limit).all()
    return {"items": [{"id": row.id, "investigation_id": row.investigation_id, "query": row.query_text,
                       "query_kind": row.query_kind, "status": row.status, "providers": _safe_list(row.providers_json),
                       "result_count": row.result_count, "created_at": row.created_at.isoformat(),
                       "verification_status": "search_index_reference"} for row in rows], "total": len(rows)}


@app.get("/api/v1/search-fabric/runs/{run_id}")
def search_fabric_run_detail(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(SearchFabricRun).filter_by(id=run_id, owner_id=user.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Search Fabric run not found")
    return {"id": row.id, "investigation_id": row.investigation_id, "query": row.query_text,
            "query_kind": row.query_kind, "status": row.status, "providers": _safe_list(row.providers_json),
            "plan": _safe_list(row.plan_json), "filters": _safe_json(row.filters_json),
            "results": _safe_list(row.results_json), "provider_outcomes": _safe_json(row.failures_json),
            "result_count": row.result_count, "created_at": row.created_at.isoformat(),
            "verification_status": "search_index_reference", "paid_spend_estimate_usd": row.estimated_cost_usd}


if os.environ.get("ARGUS_EMBEDDED_ANDROID") != "1":
    @app.get("/api/v1/runtime/capabilities")
    def list_runtime_capabilities(response: Response, user: User = Depends(get_current_user)):
        response.headers["Cache-Control"] = "no-store"
        return runtime_capabilities(embedded=False, ai_configured=endpoint_configured())


@app.get("/api/v1/modules")
def list_modules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    plugins = db.query(PluginManifest).order_by(PluginManifest.created_at.desc()).all()

    # Report observed runs separately from provider health. A recorded run is not
    # an active health probe and must never imply that an upstream is currently up.
    recent_runs = (
        db.query(ModuleRun)
        .join(Investigation, ModuleRun.investigation_id == Investigation.id)
        .filter(Investigation.owner_id == user.id)
        .order_by(ModuleRun.id.desc())
        .limit(500)
        .all()
    )
    run_windows: dict[str, list[ModuleRun]] = {}
    for run in recent_runs:
        run_windows.setdefault(run.module_id, []).append(run)

    modules = []
    for module in public_module_catalog():
        history = run_windows.get(module["id"], [])
        terminal = [run for run in history if run.status in {"completed", "failed"}]
        latest = history[0] if history else None
        module["recent_run_summary"] = {
            "last_status": latest.status if latest else None,
            "last_at": (latest.finished_at or latest.started_at).isoformat() if latest and (latest.finished_at or latest.started_at) else None,
            "sample_size": len(terminal),
            "success_rate": round(sum(run.status == "completed" for run in terminal) / len(terminal), 3) if terminal else None,
        }
        modules.append(module)

    provider_integrations = [
        {"id": "xon_catalog", "name": "XposedOrNot public breach catalog", "configured": True, "status": "public_feed", "scope": "Reports historical incidents for the exact service domain. Account-specific exposure checks require account-owner verification and are disabled."},
        {"id": "internetdb", "name": "Shodan InternetDB, GeoIP, OTX & RIPEstat", "configured": True, "status": "configured", "scope": "Built-in IP geolocation, ASN/BGP, open ports, CPEs, CVEs, AlienVault OTX pulses, Tor & Feodo feeds."},
        {"id": "nvd_kev", "name": "CISA KEV & NVD Vulnerability Feeds", "configured": True, "status": "configured" if settings.nvd_api_key else "public_feed", "scope": "Built-in CISA Known Exploited Vulnerabilities feed; optional NVD_API_KEY raises NVD lookup quota."},
        {"id": "abusech", "name": "abuse.ch ThreatFox, MalwareBazaar & Feodo", "configured": bool(settings.abusech_auth_key), "status": "configured" if settings.abusech_auth_key else "optional", "scope": "Optional ABUSECH_AUTH_KEY for ThreatFox and MalwareBazaar IOC lookups; Feodo Tracker runs without a key."},
        {"id": "google_owner_oauth", "name": "Google owner profile, Play Games & Calendar (OAuth)", "configured": settings.google_owner_oauth_ready, "status": "available_not_connected" if settings.google_owner_oauth_ready else "requires_oauth_client_and_encryption_key", "scope": "OAuth connects only the signed-in ARGUS user's matching, email-verified Google account. OIDC profile is baseline; Play Games `players.get(me)`, primary Calendar, and Workspace Admin customer lookup each require separate optional scope grants and per-collection confirmation. Chat messages/entity type, Google+, and GAIA mapping are not included."},
        {"id": "google_play_games_owner_api", "name": "Google Play Games Services (owner profile)", "configured": settings.google_owner_oauth_ready, "status": "owner_oauth_and_games_scope_required", "scope": "Uses documented Google Play Games Services players.get(me) only for the connected owner. Returns available profile, player ID, avatar/banner and experience fields; does not resolve arbitrary emails/GAIA/player IDs or return global play history. Legacy GHunt/operator tokens are not used."},
        {"id": "google_workspace_admin_customer", "name": "Google Workspace customer metadata (Admin SDK)", "configured": settings.google_owner_oauth_ready, "status": "owner_oauth_admin_scope_and_admin_role_required", "scope": "Optional customers.get(my_customer) query with separate admin.directory.customer.readonly consent. Returns Workspace customer fields only, not Chat-specific entity types, users or messages."},
        {"id": "google_play_games", "name": "Legacy GHunt / operator Play Games token", "configured": bool(settings.ghunt_oauth_token or settings.google_play_oauth_token), "status": "configured_but_not_used" if (settings.ghunt_oauth_token or settings.google_play_oauth_token) else "not_configured", "scope": "Legacy token presence is informational only. The undocumented `v1whitelisted` and first-party endpoints are not called."},
        {"id": "ai", "name": "OpenAI-compatible / Anthropic / Ollama LLM", "configured": bool((settings.openai_compatible_base_url and settings.openai_compatible_model) or (settings.anthropic_api_key and settings.anthropic_model) or settings.ollama_model), "status": "configured" if ((settings.openai_compatible_base_url and settings.openai_compatible_model) or (settings.anthropic_api_key and settings.anthropic_model) or settings.ollama_model) else "not_configured"},
    ]
    for provider in provider_integrations:
        provider["runtime_health"] = "not_checked"
        provider["health_checked_at"] = None

    return {
        "modules": modules,
        "provider_integrations": provider_integrations,
        "plugins": [
            {
                "id": p.plugin_id,
                "name": p.name,
                "version": p.version,
                "author": p.author,
                "description": p.description,
                "schema_version": p.schema_version,
                "permissions": _safe_list(p.permissions_json),
                "entrypoint": p.entrypoint,
                "enabled": p.enabled,
            }
            for p in plugins
        ],
    }


@app.get("/api/v1/apps/catalog")
def apps_catalog(
    q: str = Query("", max_length=120),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(get_current_user),
):
    warnings: list[str] = []
    try:
        stats = play_catalog_stats()
    except Exception as exc:  # pragma: no cover - defensive
        stats = {"total_packages": 0, "catalog_available": False}
        warnings.append(f"Play catalog statistics unavailable: {exc.__class__.__name__}")
    try:
        rows = search_play_catalog(q, limit=limit)
    except Exception as exc:  # pragma: no cover - defensive
        rows = []
        warnings.append(f"Play catalog search failed: {exc.__class__.__name__}")
    if not stats.get("catalog_available"):
        warnings.append("Verified Google Play catalog dataset is not available in this deployment.")
    items = [annotate_catalog_row(q, row) for row in rows]
    return {**stats, "items": items, "warnings": warnings}


@app.get("/api/v1/apps/important")
def important_apps(
    q: str = Query("", max_length=120),
    category: str = Query("", max_length=80),
    games_only: bool = Query(False),
    limit: int = Query(120, ge=1, le=200),
    user: User = Depends(get_current_user),
):
    try:
        items = search_important_apps(q, category=category, games_only=games_only, limit=limit)
        return {"total": len(items), "categories": important_app_categories(), "items": items, "warnings": []}
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "total": 0,
            "categories": [],
            "items": [],
            "warnings": [f"Important app registry lookup failed: {exc.__class__.__name__}"],
        }


@app.get("/api/v1/apps/play-live")
def apps_play_live(
    q: str = Query("", max_length=120),
    limit: int = Query(20, ge=1, le=50),
    user: User = Depends(get_current_user),
):
    warnings: list[str] = []
    try:
        stats = play_catalog_stats()
    except Exception as exc:  # pragma: no cover - defensive
        stats = {"total_packages": 0, "catalog_available": False}
        warnings.append(f"Play catalog statistics unavailable: {exc.__class__.__name__}")
    try:
        items = search_all_play_store(q, limit=limit)
    except Exception as exc:  # pragma: no cover - defensive
        items = []
        warnings.append(f"Live Play search failed: {exc.__class__.__name__}")
    live_app = None
    if "." in q and " " not in q:
        try:
            live_app = fetch_live_play_app(q)
        except Exception as exc:  # pragma: no cover - defensive
            warnings.append(f"Live Play listing lookup failed: {exc.__class__.__name__}")
    unverified = sum(1 for item in items if not item.get("verified", False))
    if unverified:
        warnings.append(f"{unverified} result(s) could not be live-verified and carry a reduced confidence.")
    return {
        "total": len(items),
        "catalog_size": stats["total_packages"],
        "live_app": live_app,
        "items": items,
        "unverified_count": unverified,
        "warnings": warnings,
    }


@app.post("/api/v1/dorks/contextual")
def contextual_dorks(payload: ContextualDorkRequest, user: User = Depends(get_current_user)):
    try:
        return compile_contextual_dorks(
            username=payload.username, platform=payload.platform, post_url=payload.post_url,
            phrase=payload.phrase, before=payload.before, after=payload.after,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/usernames/variants")
def username_variants(payload: UsernameVariantsRequest, user: User = Depends(get_current_user)):
    try:
        return generate_username_variants(payload.username, limit=payload.limit, aliases=payload.aliases)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/dorks")
def list_ghdb_dorks(
    target: str = Query("", max_length=255),
    target_type: str = Query("domain", max_length=32),
    category: str = Query("", max_length=80),
    q: str = Query("", max_length=120),
    user: User = Depends(get_current_user),
):
    items = compile_dorks_for_target(target, target_type=target_type, category=category, query=q)
    return {"categories": ghdb_categories(), "total": len(items), "items": items}


@app.post("/api/v1/dorks/build")
def build_dork(payload: CustomDorkBuildRequest, user: User = Depends(get_current_user)):
    return build_custom_dork(
        site=payload.site,
        inurl=payload.inurl,
        intitle=payload.intitle,
        intext=payload.intext,
        filetype=payload.filetype,
        exact=payload.exact,
        exclude=payload.exclude,
        raw=payload.raw,
    )


@app.post("/api/v1/dorks/search")
def search_dork_passive(payload: DorkSearchRequest, db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    fabric_request = SearchFabricRequest(query=payload.query, providers=["searxng"], query_kind="general",
                                         limit=payload.limit, confirm_external_search=payload.confirm_external_search)
    return search_fabric_search(fabric_request, db, user)


@app.get("/api/v1/investigations/{investigation_id}/dorks")
def investigation_ghdb_dorks(
    investigation_id: int,
    category: str = Query("", max_length=80),
    q: str = Query("", max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    items = compile_dorks_for_target(inv.target, target_type=inv.target_type, category=category, query=q)
    return {
        "investigation_id": inv.id,
        "target": inv.target,
        "target_type": inv.target_type,
        "categories": ghdb_categories(),
        "total": len(items),
        "items": items,
    }


@app.get("/api/v1/investigations/{investigation_id}/image2location")
def get_investigation_image2location(
    investigation_id: int,
    image_entity_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    return analyze_image2location(db, inv, image_entity_id=image_entity_id, run_external_lookups=False, save_hypotheses=False)


@app.post("/api/v1/investigations/{investigation_id}/image2location")
def run_investigation_image2location(
    investigation_id: int,
    payload: Image2LocationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    clues = {
        "landmark": payload.landmark,
        "sign_text": payload.sign_text,
        "city_hint": payload.city_hint,
        "country_hint": payload.country_hint,
        "captured_at_iso": payload.captured_at_iso,
        "shadow_azimuth_deg": payload.shadow_azimuth_deg,
        "shadow_ratio": payload.shadow_ratio,
    }
    return analyze_image2location(
        db,
        inv,
        image_entity_id=payload.image_entity_id,
        clues=clues,
        run_external_lookups=payload.run_external_lookups,
        save_hypotheses=payload.save_hypotheses,
    )


@app.get("/api/v1/investigations/{investigation_id}/palantir-fusion")
def investigation_palantir_fusion(
    investigation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    return build_palantir_fusion_dossier(db, inv)


@app.get("/api/v1/investigations/{investigation_id}/map")
def investigation_map_intelligence(
    investigation_id: int,
    min_score: int = Query(0, ge=0, le=100),
    confidence_level: str | None = Query(None),
    source_module: str | None = Query(None),
    entity_id: int | None = Query(None),
    precision_level: str | None = Query(None),
    verification: str | None = Query(None),
    location_role: str | None = Query(None),
    time_from: str | None = Query(None),
    time_to: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    return build_investigation_map_intelligence(
        db,
        inv,
        min_score=min_score,
        confidence_level=confidence_level,
        source_module=source_module,
        entity_id=entity_id,
        precision_level=precision_level,
        verification=verification,
        location_role=location_role,
        time_from=time_from,
        time_to=time_to,
    )


@app.post("/api/v1/investigations/{investigation_id}/map/geocode")
def investigation_map_geocode(
    investigation_id: int,
    payload: MapGeocodeRequest = Body(default=MapGeocodeRequest()),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    result = geocode_unresolved_investigation_locations(
        db,
        inv,
        max_lookups=payload.max_lookups,
        provider=payload.provider or None,
    )
    audit(
        db,
        user,
        "map.geocode",
        "investigation",
        inv.id,
        {"attempted": result["attempted"], "resolved_count": result["resolved_count"]},
    )
    return result


@app.post("/api/v1/investigations/{investigation_id}/map/summary")
def investigation_map_ai_summary(
    investigation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inv = owned_investigation(db, user, investigation_id)
    result = generate_ai_geo_summary(db, inv)
    audit(db, user, "map.ai_summary", "investigation", inv.id, {"provider": result.get("provider")})
    return result


@app.get("/api/v1/targets/detect")
def detect_target(q: str = Query(..., min_length=2, max_length=500), user: User = Depends(get_current_user)):
    try:
        return parse_universal_target(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/v1/investigations")
def list_investigations(
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    include_hidden: bool = Query(False),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    hidden_count = db.query(Investigation).filter(Investigation.owner_id == user.id, Investigation.is_hidden.is_(True)).count()
    base_q = db.query(Investigation).filter(Investigation.owner_id == user.id)
    if not include_hidden:
        base_q = base_q.filter(Investigation.is_hidden.is_(False))
    records = base_q.order_by(Investigation.updated_at.desc()).offset(offset).limit(limit).all()
    ids = [record.id for record in records]
    if not ids:
        return {"items": [], "total": 0, "hidden_count": hidden_count}
    entity_counts = dict(db.query(Entity.investigation_id, func.count(Entity.id)).filter(Entity.investigation_id.in_(ids)).group_by(Entity.investigation_id).all())
    evidence_counts = dict(db.query(Evidence.investigation_id, func.count(Evidence.id)).filter(Evidence.investigation_id.in_(ids)).group_by(Evidence.investigation_id).all())
    run_counts = dict(db.query(ModuleRun.investigation_id, func.count(ModuleRun.id)).filter(ModuleRun.investigation_id.in_(ids)).group_by(ModuleRun.investigation_id).all())
    total = base_q.count()
    return {
        "items": [serialize_investigation(r, entity_counts.get(r.id, 0), evidence_counts.get(r.id, 0), run_counts.get(r.id, 0)) for r in records],
        "total": total,
        "hidden_count": hidden_count,
    }


def _export_bundle_response(bundle: dict[str, Any], filename: str) -> Response:
    content = json.dumps(bundle, ensure_ascii=False, indent=2)
    if len(content.encode("utf-8")) > MAX_BUNDLE_BYTES:
        raise HTTPException(status_code=413, detail="Export exceeds the 50 MiB portability size limit")
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@app.get("/api/v1/investigations/export")
def export_all_investigations(
    include_hidden: bool = Query(True),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        bundle = export_investigations_bundle(db, user.id, include_hidden=include_hidden)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _export_bundle_response(bundle, "argus-investigations-export.json")


@app.get("/api/v1/investigations/{investigation_id}/export")
def export_one_investigation(
    investigation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        bundle = export_investigations_bundle(db, user.id, investigation_id=investigation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not bundle["investigations"]:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return _export_bundle_response(bundle, f"argus-investigation-{investigation_id}.json")


@app.post("/api/v1/investigations/{investigation_id}/duplicate", status_code=201)
def duplicate_investigation_route(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if record.status in {"running", "queued", "recovering"}:
        raise HTTPException(status_code=409, detail="Stop the current collection before copying this case.")
    if user.is_guest:
        count = db.query(Investigation).filter(Investigation.owner_id == user.id).count()
        if count >= settings.guest_max_investigations:
            raise HTTPException(status_code=403, detail="This guest workspace has reached its investigation limit.")
    try:
        copy = duplicate_investigation(db, user.id, record.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(db, user, "investigation.duplicate", "investigation", copy["id"], {"source_case_id": record.id})
    return copy


@app.post("/api/v1/investigations/import", status_code=201)
async def import_all_investigations(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BUNDLE_BYTES:
        raise HTTPException(status_code=413, detail="Import exceeds the 50 MiB portability size limit")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BUNDLE_BYTES:
            raise HTTPException(status_code=413, detail="Import exceeds the 50 MiB portability size limit")
        chunks.append(chunk)
    try:
        payload = json.loads(b"".join(chunks))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="Import file must contain valid, bounded JSON") from exc
    try:
        return import_investigations_bundle(db, user.id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/investigations", status_code=201)
def create_investigation(payload: InvestigationCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.is_guest:
        existing_count = db.query(Investigation).filter(Investigation.owner_id == user.id).count()
        if existing_count >= settings.guest_max_investigations:
            raise HTTPException(
                status_code=403,
                detail=f"Guest workspaces are limited to {settings.guest_max_investigations} investigations. Create an account or delete/export an older workspace.",
            )
    try:
        resolved_target_type, target = resolve_target_input(payload.target_type, payload.target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if resolved_target_type == "email" and not payload.authorization_confirmed:
        raise HTTPException(status_code=400, detail="Confirm that you own this address or are explicitly authorized to assess it.")

    normalized_secondaries = []
    for sec in payload.secondary_targets:
        try:
            sec_type, sec_norm = resolve_target_input(sec.target_type, sec.target)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Secondary target error ({sec.target}): {exc}") from exc
        if sec_type == "email" and not payload.authorization_confirmed:
            raise HTTPException(status_code=400, detail="Confirm email authorization before adding email targets.")
        normalized_secondaries.append((sec_type, sec_norm))

    effective_mode = "standard" if (user.is_guest and payload.mode == "monitoring") else payload.mode
    effective_max_hops = min(payload.max_hops, 2) if user.is_guest else payload.max_hops
    effective_max_tasks = min(payload.max_tasks, settings.guest_max_tasks_per_investigation) if user.is_guest else payload.max_tasks

    record = Investigation(
        public_id=str(uuid.uuid4()),
        owner_id=user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        target_type=resolved_target_type,
        target=target,
        status="pending",
        mode=effective_mode,
        ai_mode=payload.ai_mode,
        max_hops=effective_max_hops,
        max_tasks=effective_max_tasks,
        scope_json=json.dumps({"notes": payload.scope_notes, "authorization_confirmed": payload.authorization_confirmed}),
    )
    db.add(record)
    db.flush()

    # Persist the resolved type consistently: a domain input containing a path may
    # be safely promoted to a URL by resolve_target_input(). Keep the investigation,
    # primary target and seed entity in one transaction to avoid orphan workspaces.
    db.add(InvestigationTarget(investigation_id=record.id, target_type=resolved_target_type, target=target, normalized_target=target.lower(), is_primary=True))
    db.add(Entity(investigation_id=record.id, entity_type=resolved_target_type, value=target, normalized_value=target.lower(), label=target, data_json="{}", confidence=1.0, is_primary_target=True))

    seen_targets = {(resolved_target_type, target.lower())}
    entity_count = 1
    for stype, starget in normalized_secondaries:
        if (stype, starget.lower()) in seen_targets:
            continue
        seen_targets.add((stype, starget.lower()))
        db.add(InvestigationTarget(investigation_id=record.id, target_type=stype, target=starget, normalized_target=starget.lower(), is_primary=False))
        db.add(Entity(investigation_id=record.id, entity_type=stype, value=starget, normalized_value=starget.lower(), label=starget, data_json="{}", confidence=1.0, is_primary_target=True))
        entity_count += 1

    db.commit()
    audit(db, user, "investigation.create", "investigation", record.id, {"target_type": resolved_target_type, "mode": payload.mode, "targets_count": entity_count})
    return serialize_investigation(record, entity_count, 0, 0)


@app.post("/api/v1/investigations/{investigation_id}/targets", status_code=201)
def add_investigation_target(investigation_id: int, payload: TargetAddRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    try:
        if payload.target_type:
            ttype, norm = resolve_target_input(payload.target_type, payload.target)
        else:
            detected = detect_target_type(payload.target)
            ttype = detected["target_type"]
            norm = detected["normalized"]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = db.query(InvestigationTarget).filter_by(investigation_id=record.id, target_type=ttype, normalized_target=norm.lower()).first()
    if existing:
        return {"id": existing.id, "target_type": existing.target_type, "target": existing.target, "is_primary": existing.is_primary}
    trow = InvestigationTarget(investigation_id=record.id, target_type=ttype, target=norm, normalized_target=norm.lower(), is_primary=False)
    db.add(trow)
    if not db.query(Entity).filter_by(investigation_id=record.id, entity_type=ttype, normalized_value=norm.lower()).first():
        db.add(Entity(investigation_id=record.id, entity_type=ttype, value=norm, normalized_value=norm.lower(), label=norm, data_json="{}", confidence=1.0, is_primary_target=True))
    db.commit()
    db.refresh(trow)
    return {"id": trow.id, "target_type": trow.target_type, "target": trow.target, "is_primary": trow.is_primary}


ALLOWED_IMAGE_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "TIFF": "tiff"}
SAFE_FILENAME_RE = re.compile(r"^[a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif|tif|tiff)$")


@app.post("/api/v1/investigations/upload-image", status_code=201)
async def upload_investigation_image(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    raw = await file.read(settings.max_image_upload_bytes + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file uploaded")
    if len(raw) > settings.max_image_upload_bytes:
        raise HTTPException(status_code=413, detail=f"Image exceeds {settings.max_image_upload_bytes // (1024 * 1024)} MB limit")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            width, height = img.size
            if width < 1 or height < 1 or width * height > 40_000_000:
                raise HTTPException(status_code=413, detail="Image dimensions exceed the 40 megapixel safety limit")
            img.verify()
    except Image.DecompressionBombError as exc:
        raise HTTPException(status_code=413, detail="Image dimensions exceed the supported safety limit") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="File is not a supported valid image (JPEG, PNG, WebP, GIF, TIFF).") from exc
    ext = ALLOWED_IMAGE_FORMATS.get(fmt)
    if not ext:
        raise HTTPException(status_code=422, detail=f"Unsupported image format: {fmt or 'unknown'}")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{ext}"
    destination = UPLOADS_DIR / filename
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stored:
            stored.write(raw)
        db.add(UploadedMedia(filename=filename, owner_id=user.id))
        db.commit()
    except Exception:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    return {"target": f"upload://{filename}", "filename": filename, "original_name": file.filename or filename, "format": fmt, "width": width, "height": height, "size_bytes": len(raw)}


@app.get("/api/v1/media/{filename}")
def serve_uploaded_media(filename: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not SAFE_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=404, detail="Media not found")
    owned_upload = db.query(UploadedMedia.id).filter_by(filename=filename, owner_id=user.id).first()
    if not owned_upload:
        # Preserve access to legacy uploads already referenced by this user's
        # investigations; unowned/orphaned files fail closed.
        owned_reference = (db.query(Entity.id).join(Investigation, Entity.investigation_id == Investigation.id)
                           .filter(Investigation.owner_id == user.id, Entity.value == f"upload://{filename}")
                           .first())
        if not owned_reference:
            raise HTTPException(status_code=404, detail="Media not found")
    target_path = (UPLOADS_DIR / filename).resolve()
    if target_path.parent != UPLOADS_DIR.resolve() or not target_path.is_file():
        raise HTTPException(status_code=404, detail="Media not found")
    return FileResponse(target_path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/api/v1/investigations/{investigation_id}")
def investigation_detail(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    entities = db.query(Entity).filter_by(investigation_id=record.id).order_by(Entity.entity_type, Entity.value).all()
    evidence = db.query(Evidence).filter_by(investigation_id=record.id).order_by(Evidence.collected_at.desc()).all()
    relationships = db.query(Relationship).filter_by(investigation_id=record.id).all()
    runs = db.query(ModuleRun).filter_by(investigation_id=record.id).order_by(ModuleRun.id.desc()).all()
    tasks = db.query(InvestigationTask).filter_by(investigation_id=record.id).order_by(InvestigationTask.priority.desc(), InvestigationTask.id.asc()).all()
    targets = db.query(InvestigationTarget).filter_by(investigation_id=record.id).order_by(InvestigationTarget.is_primary.desc(), InvestigationTarget.id.asc()).all()
    contradictions = db.query(Contradiction).filter_by(investigation_id=record.id).order_by(Contradiction.detected_at.desc()).all()
    hypotheses = db.query(Hypothesis).filter_by(investigation_id=record.id).order_by(Hypothesis.confidence.desc()).all()
    annotations = db.query(AnalystAnnotation).filter_by(investigation_id=record.id).order_by(AnalystAnnotation.created_at.desc()).all()

    summary_record = db.query(InvestigationSummary).filter_by(investigation_id=record.id).first()
    if summary_record is None or summary_record.evidence_count != len(evidence):
        summary_data = refresh_investigation_summary(db, record)
    else:
        summary_data = serialize_summary(summary_record)
    entity_by_id = {e.id: e for e in entities}

    owner_invs = {inv.id: inv for inv in db.query(Investigation).filter_by(owner_id=user.id).all()}
    raw_resolutions = db.query(EntityResolution).filter_by(investigation_id=record.id).order_by(EntityResolution.confidence.desc()).all()
    if record.is_hidden or record.exclude_from_correlation:
        resolutions = [r for r in raw_resolutions if r.target_investigation_id == record.id]
    else:
        resolutions = [
            r for r in raw_resolutions
            if r.target_investigation_id == record.id or (
                r.target_investigation_id in owner_invs
                and not owner_invs[r.target_investigation_id].is_hidden
                and not owner_invs[r.target_investigation_id].exclude_from_correlation
            )
        ]
    all_owner_entities = {e.id: e for e in db.query(Entity).filter(Entity.investigation_id.in_(list(owner_invs.keys()))).all()} if owner_invs else entity_by_id
    timeline = build_timeline(db, record)
    monitor = db.query(MonitoringSchedule).filter_by(investigation_id=record.id).first()

    return {
        "investigation": serialize_investigation(record, len(entities), len(evidence), len(runs)),
        "targets": [{"id": t.id, "target_type": t.target_type, "target": t.target, "is_primary": t.is_primary, "status": t.status} for t in targets],
        "entities": [serialize_entity(item) for item in entities],
        "relationships": [
            {
                "id": r.id,
                "source_id": r.source_entity_id,
                "target_id": r.target_entity_id,
                "source": entity_by_id[r.source_entity_id].value if r.source_entity_id in entity_by_id else "?",
                "target": entity_by_id[r.target_entity_id].value if r.target_entity_id in entity_by_id else "?",
                "type": r.relationship_type,
                "explanation": r.explanation,
                "confidence": r.confidence,
                **probability_assessment(r.confidence, source_count=max(1, len(_safe_list(r.evidence_ids_json))), verification_status=r.verification_status or "directly_observed"),
                "verification_status": r.verification_status,
                "is_inferred": r.is_inferred,
                "evidence_ids": _safe_list(r.evidence_ids_json),
                "collection_source": r.collection_source,
            }
            for r in relationships
        ],
        "evidence": [serialize_evidence(item) for item in evidence],
        "ai_summary": summary_data,
        "contradictions": [serialize_contradiction(c) for c in contradictions],
        "hypotheses": [serialize_hypothesis(h) for h in hypotheses],
        "resolutions": [serialize_resolution(r, all_owner_entities, owner_invs) for r in resolutions],
        "timeline": timeline[:40],
        "annotations": [{"id": a.id, "target_kind": a.target_kind, "target_id": a.target_id, "note": a.note, "tags": _safe_list(a.tags_json), "created_at": a.created_at.isoformat() if a.created_at else None} for a in annotations],
        "monitoring": {"enabled": monitor.enabled, "interval_minutes": monitor.interval_minutes, "budget_tasks": monitor.budget_tasks, "next_run_at": monitor.next_run_at.isoformat() if monitor and monitor.next_run_at else None} if monitor else None,
        "tasks": [
            {
                "id": t.id, "module_id": t.module_id, "target_type": t.target_type, "target_value": t.target_value,
                "status": t.status, "priority": t.priority, "hop_depth": t.hop_depth, "retry_count": t.retry_count,
                "reason": t.reason, "error_message": t.error_message,
            }
            for t in tasks
        ],
        "module_runs": [
            {
                "id": r.id, "module_id": r.module_id, "status": r.status, "hop_depth": r.hop_depth,
                "priority": r.priority, "target_value": r.target_value, "cache_hit": r.cache_hit,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "found_count": r.found_count, "error_message": r.error_message,
            }
            for r in runs
        ],
    }


@app.patch("/api/v1/investigations/{investigation_id}")
def update_investigation(
    investigation_id: int,
    payload: InvestigationUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    if payload.title is not None:
        record.title = payload.title.strip()
    if payload.description is not None:
        record.description = payload.description.strip()
    visibility_changed = False
    if payload.is_hidden is not None and bool(payload.is_hidden) != bool(record.is_hidden):
        record.is_hidden = bool(payload.is_hidden)
        if payload.exclude_from_correlation is None:
            record.exclude_from_correlation = bool(payload.is_hidden)
        visibility_changed = True
    if payload.exclude_from_correlation is not None and bool(payload.exclude_from_correlation) != bool(record.exclude_from_correlation):
        record.exclude_from_correlation = bool(payload.exclude_from_correlation)
        visibility_changed = True
    db.commit()
    db.refresh(record)

    if visibility_changed:
        refresh_investigation_summary(db, record)
        siblings = (
            db.query(Investigation)
            .filter(Investigation.owner_id == user.id, Investigation.id != record.id, Investigation.is_hidden.is_(False))
            .order_by(Investigation.updated_at.desc())
            .limit(10)
            .all()
        )
        for sib in siblings:
            refresh_investigation_summary(db, sib)

    entities_count = db.query(Entity).filter_by(investigation_id=record.id).count()
    evidence_count = db.query(Evidence).filter_by(investigation_id=record.id).count()
    runs_count = db.query(ModuleRun).filter_by(investigation_id=record.id).count()
    audit(db, user, "investigation.update", "investigation", record.id, {
        "is_hidden": record.is_hidden,
        "exclude_from_correlation": record.exclude_from_correlation,
    })
    return serialize_investigation(record, entities_count, evidence_count, runs_count)


@app.delete("/api/v1/investigations/{investigation_id}")
def delete_investigation(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    target_summary = {"title": record.title, "target": record.target, "target_type": record.target_type}

    db.query(EntityResolution).filter(
        (EntityResolution.investigation_id == record.id) | (EntityResolution.target_investigation_id == record.id)
    ).delete(synchronize_session=False)
    for model in (
        ExtractedAttribute, IntelligenceRecord, AITaskPrompt, AnalystAnnotation, ChangeEvent,
        InvestigationSnapshot, Contradiction, Hypothesis, CollectionMember, MonitoringSchedule,
        InvestigationSummary, EmbeddedCaseJob, InvestigationTask, InvestigationEvent, ModuleRun, Evidence, Relationship, Entity, InvestigationTarget,
    ):
        db.query(model).filter_by(investigation_id=record.id).delete(synchronize_session=False)
    db.delete(record)
    db.commit()

    siblings = (
        db.query(Investigation)
        .filter(Investigation.owner_id == user.id, Investigation.is_hidden.is_(False))
        .order_by(Investigation.updated_at.desc())
        .limit(10)
        .all()
    )
    for sib in siblings:
        refresh_investigation_summary(db, sib)

    audit(db, user, "investigation.delete", "investigation", investigation_id, target_summary)
    return {"deleted": True, "id": investigation_id}


@app.post("/api/v1/investigations/{investigation_id}/run", status_code=202)
def run_investigation(
    investigation_id: int,
    background_tasks: BackgroundTasks,
    payload: InvestigationRunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    if record.status == "running":
        raise HTTPException(status_code=409, detail="Investigation is already running")
    if payload:
        if user.is_guest and payload.mode == "monitoring":
            raise HTTPException(status_code=403, detail="Scheduled monitoring requires a registered account")
        if user.is_guest and payload.module_ids:
            for mid in payload.module_ids:
                c = COLLECTORS.get(mid)
                if c and (c.risk != "passive" or bool(c.required_credentials)):
                    raise HTTPException(status_code=403, detail=f"Module '{mid}' requires a registered account")
        if payload.mode:
            record.mode = payload.mode
        if payload.max_hops is not None:
            record.max_hops = min(payload.max_hops, 2) if user.is_guest else payload.max_hops
        if payload.max_tasks is not None:
            record.max_tasks = min(payload.max_tasks, settings.guest_max_tasks_per_investigation) if user.is_guest else payload.max_tasks
        db.commit()
    try:
        run_ids = schedule_module_runs(db, record, payload.module_ids if payload else None)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record.status = "pending"
    db.commit()
    background_tasks.add_task(execute_investigation, record.id, payload.module_ids if payload else None)
    audit(db, user, "investigation.run", "investigation", record.id, {"module_count": len(run_ids), "mode": record.mode})
    return {"status": "queued", "mode": record.mode, "module_runs_created": len(run_ids)}


@app.post("/api/v1/investigations/{investigation_id}/modules/{module_id}/run", status_code=202)
def run_single_module(investigation_id: int, module_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if record.status == "running":
        raise HTTPException(status_code=409, detail="Investigation is already running")
    if user.is_guest:
        c = COLLECTORS.get(module_id)
        if c and (c.risk != "passive" or bool(c.required_credentials)):
            raise HTTPException(status_code=403, detail=f"Module '{module_id}' requires a registered account")
    try:
        run_ids = schedule_module_runs(db, record, [module_id])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record.status = "pending"
    db.commit()
    background_tasks.add_task(execute_investigation, record.id, [module_id])
    audit(db, user, "module.run", "investigation", record.id, {"module_id": module_id})
    return {"status": "queued", "module_run_id": run_ids[0] if run_ids else None}


@app.post("/api/v1/investigations/{investigation_id}/pause")
def pause_investigation(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if record.status not in {"running", "pending"}:
        raise HTTPException(status_code=409, detail="Only pending or running investigations can be paused")
    paused_count = pause_investigation_tasks(db, record)
    audit(db, user, "investigation.pause", "investigation", record.id, {"paused_tasks": paused_count})
    return {"status": "paused", "paused_tasks": paused_count}


@app.post("/api/v1/investigations/{investigation_id}/resume", status_code=202)
def resume_investigation(investigation_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if record.status != "paused":
        raise HTTPException(status_code=409, detail="Only paused investigations can be resumed")
    resumed_count = resume_investigation_tasks(db, record)
    background_tasks.add_task(execute_investigation, record.id, None)
    audit(db, user, "investigation.resume", "investigation", record.id, {"queued_tasks": resumed_count})
    return {"status": "queued", "queued_tasks": resumed_count}


@app.post("/api/v1/investigations/{investigation_id}/cancel")
def cancel_investigation(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if record.status not in {"running", "pending", "paused"}:
        raise HTTPException(status_code=409, detail="Only pending, running, or paused investigations can be cancelled")
    record.status = "cancelled"
    now = datetime.now(timezone.utc)
    db.query(ModuleRun).filter_by(investigation_id=record.id, status="pending").update({"status": "cancelled", "finished_at": now})
    db.query(InvestigationTask).filter(InvestigationTask.investigation_id == record.id, InvestigationTask.status.in_(["queued", "paused"])).update({"status": "cancelled", "finished_at": now})
    db.commit()
    audit(db, user, "investigation.cancel", "investigation", record.id)
    return {"status": "cancelled"}


@contextmanager
def _ephemeral_db():
    """Open a short-lived DB session (honoring get_db test overrides) without pinning pool slots across SSE lifetimes."""
    override = app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        db = next(gen)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
        return
    with SessionLocal() as db:
        yield db


@app.get("/api/v1/investigations/{investigation_id}/events")
async def stream_investigation_events(
    investigation_id: int,
    request: Request,
    authorization: str | None = Header(default=None),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after_id: int = Query(default=0, ge=0),
):
    # Validate bearer auth & ownership with a short-lived session so the SSE stream never pins a DB connection.
    with _ephemeral_db() as db:
        user = resolve_bearer_user(db, authorization=authorization, request_path=request.url.path)
        owned_investigation(db, user, investigation_id)
    try:
        header_cursor = int(last_event_id or 0)
        if header_cursor < 0:
            raise ValueError
        cursor = max(after_id, header_cursor)
    except ValueError:
        raise HTTPException(status_code=400, detail="Last-Event-ID must be a non-negative integer")
    loop = asyncio.get_running_loop()
    queue = event_bus.subscribe(investigation_id, loop)

    async def event_stream():
        nonlocal cursor
        try:
            while True:
                with _ephemeral_db() as replay_db:
                    replay = recent_persisted_events(replay_db, investigation_id, after_id=cursor, limit=200)
                if replay:
                    for past in replay:
                        cursor = max(cursor, int(past.get("id") or 0))
                        yield format_sse(past)
                    continue
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=5.0)
                    # Notifications can arrive out of order or be dropped. Only an
                    # ordered database read can advance the persisted cursor.
                    if event.get("id") is None:
                        yield format_sse(event)
                except asyncio.TimeoutError:
                    # Cross-process publishers have no local subscriber to wake.
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(investigation_id, queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/v1/investigations/{investigation_id}/graph")
def investigation_graph(
    investigation_id: int,
    mode: str = Query("standard"),
    min_confidence: float = Query(0.0, ge=0.0, le=1.0),
    entity_type: str | None = Query(None),
    source_module: str | None = Query(None),
    verification_status: str | None = Query(None),
    relationship_type: str | None = Query(None),
    relationship_family: str | None = Query(None),
    focus_entity_id: int | None = Query(None, ge=1),
    neighbor_depth: int = Query(1, ge=1, le=3),
    focus_direction: str = Query("both", pattern="^(both|incoming|outgoing)$"),
    limit: int = Query(250, ge=10, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    from app.services.analysis import correlate_intelligence
    corr = correlate_intelligence(db, record)
    type_list = [t.strip() for t in entity_type.split(",") if t.strip()] if entity_type else None
    return build_filtered_graph(
        db, record, corr,
        mode=mode,
        min_confidence=min_confidence,
        entity_types=type_list,
        source_module=source_module,
        verification_status=verification_status,
        relationship_types=[value.strip() for value in relationship_type.split(",") if value.strip()] if relationship_type else None,
        relationship_families=[value.strip() for value in relationship_family.split(",") if value.strip()] if relationship_family else None,
        focus_entity_id=focus_entity_id,
        neighbor_depth=neighbor_depth,
        focus_direction=focus_direction,
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/investigations/{investigation_id}/graph/path")
def investigation_graph_path(
    investigation_id: int,
    source_id: int = Query(...),
    target_id: int = Query(...),
    directed: bool = Query(False),
    relationship_type: str | None = Query(None),
    verification_status: str | None = Query(None),
    min_confidence: float = Query(0.0, ge=0.0, le=1.0),
    max_hops: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    return find_shortest_path(
        db, record, source_id, target_id, directed=directed,
        relationship_types=[value.strip() for value in relationship_type.split(",") if value.strip()] if relationship_type else None,
        verification_status=verification_status, min_confidence=min_confidence, max_hops=max_hops,
    )


@app.get("/api/v1/investigations/{investigation_id}/entities/{entity_id}")
def investigation_entity_detail(investigation_id: int, entity_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    result = entity_drilldown(db, record, entity_id)
    if not result:
        raise HTTPException(status_code=404, detail="Entity not found")
    return result


@app.get("/api/v1/investigations/{investigation_id}/evidence")
def investigation_evidence(investigation_id: int, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    query = db.query(Evidence).filter_by(investigation_id=record.id).order_by(Evidence.collected_at.desc())
    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return {"items": [serialize_evidence(item) for item in items], "total": total}


@app.get("/api/v1/investigations/{investigation_id}/resolutions")
def list_resolutions(investigation_id: int, refresh: bool = Query(False), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if refresh:
        run_entity_resolution(db, record)
    owner_invs = {inv.id: inv for inv in db.query(Investigation).filter_by(owner_id=user.id).all()}
    all_entities = {e.id: e for e in db.query(Entity).filter(Entity.investigation_id.in_(list(owner_invs.keys()))).all()}
    rows = db.query(EntityResolution).filter_by(investigation_id=record.id).order_by(EntityResolution.confidence.desc()).all()
    return {"items": [serialize_resolution(r, all_entities, owner_invs) for r in rows]}


@app.post("/api/v1/resolutions/{resolution_id}/decide")
def decide_resolution(resolution_id: int, payload: ResolutionDecisionRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(EntityResolution).filter_by(id=resolution_id, owner_id=user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Resolution proposal not found")
    row.decision_state = payload.decision
    row.decided_by = user.id
    row.decided_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, user, "resolution.decide", "entity_resolution", row.id, {"decision": payload.decision})
    return {"id": row.id, "decision_state": row.decision_state}


@app.get("/api/v1/investigations/{investigation_id}/contradictions")
def list_contradictions(investigation_id: int, refresh: bool = Query(False), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if refresh:
        detect_contradictions(db, record)
    rows = db.query(Contradiction).filter_by(investigation_id=record.id).order_by(Contradiction.detected_at.desc()).all()
    return {"items": [serialize_contradiction(c) for c in rows]}


@app.patch("/api/v1/contradictions/{contradiction_id}")
def update_contradiction(contradiction_id: int, payload: ContradictionUpdateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(Contradiction).filter_by(id=contradiction_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Contradiction not found")
    owned_investigation(db, user, row.investigation_id)
    row.status = payload.status
    row.resolution_note = payload.resolution_note.strip()
    db.commit()
    return serialize_contradiction(row)


@app.get("/api/v1/investigations/{investigation_id}/hypotheses")
def list_hypotheses(investigation_id: int, refresh: bool = Query(False), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    if refresh:
        generate_hypotheses(db, record)
    rows = db.query(Hypothesis).filter_by(investigation_id=record.id).order_by(Hypothesis.confidence.desc()).all()
    return {"items": [serialize_hypothesis(h) for h in rows]}


@app.post("/api/v1/investigations/{investigation_id}/hypotheses", status_code=201)
def create_hypothesis(investigation_id: int, payload: HypothesisCreateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    row = Hypothesis(
        investigation_id=record.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        hypothesis_type=payload.hypothesis_type,
        confidence=payload.confidence,
        supporting_evidence_ids_json=json.dumps(payload.supporting_evidence_ids),
        contradictory_evidence_ids_json=json.dumps(payload.contradictory_evidence_ids),
        assumptions_json=json.dumps(payload.assumptions),
        missing_evidence_json=json.dumps(payload.missing_evidence),
        recommended_steps_json=json.dumps(payload.recommended_steps),
        status="active",
        generated_by=f"analyst:{user.id}",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_hypothesis(row)


@app.patch("/api/v1/hypotheses/{hypothesis_id}")
def update_hypothesis(hypothesis_id: int, payload: HypothesisUpdateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(Hypothesis).filter_by(id=hypothesis_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Hypothesis not found")
    owned_investigation(db, user, row.investigation_id)
    if payload.status is not None:
        row.status = payload.status
    if payload.confidence is not None:
        row.confidence = payload.confidence
    db.commit()
    db.refresh(row)
    return serialize_hypothesis(row)


@app.get("/api/v1/investigations/{investigation_id}/timeline")
def investigation_timeline(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    snaps = db.query(InvestigationSnapshot).filter_by(investigation_id=record.id).order_by(InvestigationSnapshot.created_at.desc()).limit(20).all()
    return {
        "events": build_timeline(db, record),
        "snapshots": [
            {"id": s.id, "hash": s.snapshot_hash, "entities": s.entity_count, "relationships": s.relationship_count, "evidence": s.evidence_count, "created_at": s.created_at.isoformat() if s.created_at else None}
            for s in snaps
        ],
    }


@app.post("/api/v1/investigations/{investigation_id}/monitoring")
def configure_monitoring(investigation_id: int, payload: MonitoringScheduleRequest, db: Session = Depends(get_db), user: User = Depends(require_registered_user)):
    record = owned_investigation(db, user, investigation_id)
    row = upsert_monitoring_schedule(db, record, payload.interval_minutes, payload.budget_tasks, payload.enabled)
    audit(db, user, "monitoring.configure", "investigation", record.id, {"enabled": row.enabled, "interval_minutes": row.interval_minutes})
    return {"enabled": row.enabled, "interval_minutes": row.interval_minutes, "budget_tasks": row.budget_tasks, "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None}


@app.get("/api/v1/investigations/{investigation_id}/annotations")
def list_annotations(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    rows = db.query(AnalystAnnotation).filter_by(investigation_id=record.id).order_by(AnalystAnnotation.created_at.desc()).all()
    return {"items": [{"id": a.id, "target_kind": a.target_kind, "target_id": a.target_id, "note": a.note, "tags": _safe_list(a.tags_json), "created_at": a.created_at.isoformat() if a.created_at else None} for a in rows]}


@app.post("/api/v1/investigations/{investigation_id}/annotations", status_code=201)
def create_annotation(investigation_id: int, payload: AnnotationCreateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    row = AnalystAnnotation(
        investigation_id=record.id,
        owner_id=user.id,
        target_kind=payload.target_kind,
        target_id=payload.target_id,
        note=payload.note.strip(),
        tags_json=json.dumps([t.strip() for t in payload.tags if t.strip()]),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "target_kind": row.target_kind, "target_id": row.target_id, "note": row.note, "tags": _safe_list(row.tags_json), "created_at": row.created_at.isoformat() if row.created_at else None}


@app.get("/api/v1/collections")
def list_collections(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cols = db.query(InvestigationCollection).filter_by(owner_id=user.id).order_by(InvestigationCollection.created_at.desc()).all()
    result = []
    for c in cols:
        members = db.query(CollectionMember).filter_by(collection_id=c.id).all()
        result.append({"id": c.id, "name": c.name, "description": c.description, "investigation_ids": [m.investigation_id for m in members], "created_at": c.created_at.isoformat() if c.created_at else None})
    return {"items": result}


@app.post("/api/v1/collections", status_code=201)
def create_collection(payload: CollectionCreateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    owned_ids = {inv.id for inv in db.query(Investigation).filter_by(owner_id=user.id).all()}
    for iid in payload.investigation_ids:
        if iid not in owned_ids:
            raise HTTPException(status_code=404, detail=f"Investigation {iid} not found")
    col = InvestigationCollection(owner_id=user.id, name=payload.name.strip(), description=payload.description.strip())
    db.add(col)
    db.flush()
    for iid in dict.fromkeys(payload.investigation_ids):
        db.add(CollectionMember(collection_id=col.id, investigation_id=iid))
    db.commit()
    db.refresh(col)
    return {"id": col.id, "name": col.name, "description": col.description, "investigation_ids": list(dict.fromkeys(payload.investigation_ids))}


@app.get("/api/v1/collections/{collection_id}/compare")
def compare_collection(collection_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    col = db.query(InvestigationCollection).filter_by(id=collection_id, owner_id=user.id).first()
    if not col:
        raise HTTPException(status_code=404, detail="Collection not found")
    inv_ids = [m.investigation_id for m in db.query(CollectionMember).filter_by(collection_id=col.id).all()]
    invs = db.query(Investigation).filter(Investigation.id.in_(inv_ids), Investigation.owner_id == user.id).all() if inv_ids else []
    inv_map = {inv.id: inv for inv in invs}
    ents = db.query(Entity).filter(Entity.investigation_id.in_(list(inv_map.keys()))).all() if inv_map else []
    buckets: dict[tuple[str, str], list[Entity]] = {}
    for e in ents:
        buckets.setdefault((e.entity_type, e.normalized_value), []).append(e)
    shared = []
    for (etype, norm), rows in buckets.items():
        distinct_invs = sorted({r.investigation_id for r in rows})
        if len(distinct_invs) >= 2:
            shared.append({
                "entity_type": etype,
                "value": rows[0].value,
                "investigation_count": len(distinct_invs),
                "investigations": [{"id": iid, "title": inv_map[iid].title} for iid in distinct_invs],
            })
    return {
        "collection": {"id": col.id, "name": col.name, "description": col.description},
        "investigations": [{"id": inv.id, "title": inv.title, "target": inv.target, "target_type": inv.target_type, "status": inv.status} for inv in invs],
        "shared_indicators": shared,
    }


@app.get("/api/v1/search")
def global_search(
    q: str = Query("", max_length=200),
    entity_type: str | None = Query(None),
    source_module: str | None = Query(None),
    min_confidence: float = Query(0.0, ge=0.0, le=1.0),
    investigation_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not q.strip() and not entity_type and not source_module and investigation_id is None:
        raise HTTPException(status_code=422, detail="Provide a search query or at least one filter")
    return filtered_search(
        db, user.id, q=q, entity_type=entity_type, source_module=source_module,
        min_confidence=min_confidence, investigation_id=investigation_id,
    )


@app.post("/api/v1/search/nl")
def search_natural_language(payload: NLSearchRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return natural_language_search(db, user.id, payload.query)


@app.get("/api/v1/saved-searches")
def list_saved_searches(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(SavedSearch).filter_by(owner_id=user.id).order_by(SavedSearch.created_at.desc()).all()
    return {"items": [{"id": r.id, "name": r.name, "query_text": r.query_text, "filters": _safe_json(r.filters_json)} for r in rows]}


@app.post("/api/v1/saved-searches", status_code=201)
def create_saved_search(payload: SavedSearchCreateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = SavedSearch(owner_id=user.id, name=payload.name.strip(), query_text=payload.query_text.strip(), filters_json=json.dumps(payload.filters))
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "query_text": row.query_text, "filters": payload.filters}


@app.get("/api/v1/plugins")
def list_plugins(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(PluginManifest).order_by(PluginManifest.created_at.desc()).all()
    return {"items": [{"id": p.plugin_id, "name": p.name, "version": p.version, "schema_version": p.schema_version, "permissions": _safe_list(p.permissions_json), "entrypoint": p.entrypoint, "enabled": p.enabled} for p in rows]}


@app.post("/api/v1/plugins", status_code=201)
def register_plugin_route(payload: PluginRegisterRequest, db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    try:
        row = register_plugin(db, payload.manifest, payload.entrypoint, payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(db, user, "plugin.register", "plugin", row.plugin_id, {"version": row.version})
    return {"id": row.plugin_id, "name": row.name, "version": row.version, "enabled": row.enabled}


@app.post("/api/v1/plugins/{plugin_id}/execute")
def run_plugin_route(plugin_id: str, payload: TargetAddRequest, db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    plugin = db.query(PluginManifest).filter_by(plugin_id=plugin_id).first()
    if not plugin:
        raise HTTPException(status_code=404, detail="Plugin not found")
    try:
        output = execute_isolated_plugin(plugin, payload.target_type or "domain", payload.target)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, user, "plugin.execute", "plugin", plugin_id)
    return output


@app.post("/api/v1/investigations/{investigation_id}/import-play-apps")
def import_play_apps(
    investigation_id: int,
    payload: dict = Body(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Import Google Takeout Play Library JSON or a list of app names/package IDs and correlate with breaches."""
    record = owned_investigation(db, user, investigation_id)
    raw_items: list[str] = []
    if isinstance(payload.get("apps"), list):
        raw_items = [str(x).strip() for x in payload["apps"] if str(x).strip()]
    elif isinstance(payload.get("raw_text"), str):
        text = payload["raw_text"].strip()
        if text.startswith("[") or text.startswith("{"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    for entry in parsed:
                        if isinstance(entry, str):
                            raw_items.append(entry.strip())
                        elif isinstance(entry, dict):
                            doc = entry.get("doc") or entry.get("libraryDoc", {}).get("doc") or entry
                            title = doc.get("title") or doc.get("packageName") or doc.get("appName")
                            if title:
                                raw_items.append(str(title).strip())
                elif isinstance(parsed, dict):
                    for key in ("apps", "items", "library", "installs"):
                        if isinstance(parsed.get(key), list):
                            for entry in parsed[key]:
                                title = entry if isinstance(entry, str) else (entry.get("title") or entry.get("packageName") or entry.get("name"))
                                if title:
                                    raw_items.append(str(title).strip())
            except json.JSONDecodeError:
                raw_items = [line.strip() for line in text.splitlines() if line.strip()]
        else:
            raw_items = [line.strip() for line in text.splitlines() if line.strip()]

    unique_apps = list(dict.fromkeys(raw_items))[:60]
    if not unique_apps:
        raise HTTPException(status_code=422, detail="Provide at least one app name, package ID, or Google Takeout JSON list.")

    inv_entities = db.query(Entity).filter_by(investigation_id=record.id).all()
    existing_breaches = [e for e in inv_entities if e.entity_type == "breach"]
    existing_profiles = [e for e in inv_entities if e.entity_type == "social_profile"]
    known_emails = sorted({e.value for e in inv_entities if e.entity_type == "email"} | ({record.target} if record.target_type == "email" else set()))
    known_usernames = sorted({e.value for e in inv_entities if e.entity_type == "username"} | ({record.target} if record.target_type == "username" else set()))

    res = CollectionResult()
    imported: list[dict] = []
    live_lookup_count = 0
    for raw_name in unique_apps:
        local_hit = lookup_local_app(raw_name)
        if local_hit:
            info = local_hit
        elif live_lookup_count < 10:
            live_lookup_count += 1
            matches = lookup_public_app(raw_name, limit=1)
            info = matches[0] if matches else {"name": raw_name, "source": "Google Play Library Import"}
        else:
            info = {"name": raw_name, "source": "Google Play Library Import"}
        app_name = info.get("name") or raw_name
        if "." in raw_name and " " not in raw_name and not info.get("play_url"):
            info["play_package"] = raw_name
            info["play_url"] = f"https://play.google.com/store/apps/details?id={raw_name}"
        matched_breaches = [
            b.value for b in existing_breaches
            if b.value.lower() in app_name.lower() or app_name.lower() in b.value.lower() or raw_name.lower() in b.value.lower()
        ]
        matched_profiles = []
        for p in existing_profiles:
            pdata = _safe_json(p.data_json)
            plat = str(pdata.get("platform") or "").lower()
            if plat and (plat in app_name.lower() or app_name.lower() in plat or plat in raw_name.lower()):
                matched_profiles.append(p.value)
        is_game = "game" in str(info.get("category") or "").lower()
        app_data = {
            **info,
            "service": app_name,
            "registered": bool(matched_profiles) or True,
            "breached": bool(matched_breaches),
            "is_game": is_game,
            "imported_play_app": True,
            "matched_emails": known_emails if matched_profiles or record.target_type == "email" else [],
            "matched_usernames": known_usernames if matched_profiles else [],
            "matched_by": "play_import",
        }
        res.entities.append(make_entity("app", app_name, app_name, app_data, 0.95))
        res.relationships.append({"source": record.target, "target": app_name, "type": "signed_in_app", "explanation": "Imported from authorized Google Play / installed apps list and correlated to investigation target.", "confidence": 0.95})
        for pval in matched_profiles:
            res.relationships.append({"source": pval, "target": app_name, "type": "account_on_app", "explanation": f"Confirmed public account '{pval}' correlates to imported app '{app_name}'.", "confidence": 0.92})
        for bval in matched_breaches:
            res.relationships.append({"source": bval, "target": app_name, "type": "breach_of_app", "explanation": f"Imported app '{app_name}' matches breach '{bval}'.", "confidence": 0.9})
        if info.get("icon_url"):
            res.entities.append(make_entity("image", info["icon_url"], f"{app_name} app icon", {"image_url": info["icon_url"], "app": app_name}, 0.85))
            res.relationships.append({"source": app_name, "target": info["icon_url"], "type": "uses_icon", "explanation": "App icon from public store metadata.", "confidence": 0.85})
        imported.append(app_data)

    res.evidence.append(make_evidence("apps.play_import", "Google Play Library / Installed Apps Import", "https://play.google.com/apps", {"imported_count": len(imported), "apps": imported}, 0.95))

    class _ImportProxy:
        module_id = "apps.play_import"
        name = "Google Play Library Import"
        reliability = 0.95

    added, ev_cnt = persist_result(db, record.id, _ImportProxy(), res)
    summary_data = refresh_investigation_summary(db, record)
    audit(db, user, "investigation.import_play_apps", "investigation", record.id, {"imported": len(imported)})
    return {"imported_count": len(imported), "added_entities": added, "evidence_added": ev_cnt, "ai_summary": summary_data}


@app.post("/api/v1/investigations/{investigation_id}/summary")
def regenerate_summary(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    summary_data = refresh_investigation_summary(db, record)
    audit(db, user, "analyst.summary", "investigation", record.id, {"provider": summary_data.get("provider")})
    return summary_data


@app.post("/api/v1/investigations/{investigation_id}/analyst")
def analyst_query(investigation_id: int, payload: AIQuery, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    ai_mode = getattr(record, "ai_mode", None) or "hybrid"
    if ai_mode == "ai_only":
        raise HTTPException(
            status_code=400,
            detail="Full AI mode interacts through AI agents and task-specific prompts (use /ai-mode/prompts or 'argus ai'), not direct LLM endpoint queries.",
        )
    result = answer_question(db, record, payload.question)
    audit(db, user, "analyst.query", "investigation", record.id, {"provider": result.get("provider"), "ai_mode": ai_mode})
    return result


@app.get("/api/v1/investigations/{investigation_id}/ai-mode")
def get_ai_mode_workspace(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    prompts = db.query(AITaskPrompt).filter_by(investigation_id=record.id).order_by(AITaskPrompt.id.desc()).all()
    return {
        "investigation_id": record.id,
        "ai_mode": getattr(record, "ai_mode", None) or "hybrid",
        "endpoint_configured": endpoint_configured(),
        "endpoint_allowed": (getattr(record, "ai_mode", None) or "hybrid") == "hybrid",
        "cli_hint": f"argus ai build-prompts {record.id} && argus ai tasks {record.id}",
        "mcp_command": "argus mcp",
        "tasks": [serialize_task_prompt(p) for p in prompts],
    }


@app.patch("/api/v1/investigations/{investigation_id}/ai-mode")
def set_ai_mode(investigation_id: int, payload: AIModeUpdateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    record.ai_mode = payload.ai_mode
    db.commit()
    db.refresh(record)
    audit(db, user, "investigation.ai_mode", "investigation", record.id, {"ai_mode": payload.ai_mode})
    return {
        "investigation_id": record.id,
        "ai_mode": record.ai_mode,
        "endpoint_allowed": record.ai_mode == "hybrid",
    }


@app.post("/api/v1/investigations/{investigation_id}/ai-mode/prompts")
def build_ai_mode_prompts(investigation_id: int, payload: AITaskPromptBuildRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    rows = build_task_prompts(
        db,
        record,
        custom_goal=payload.task_goal,
        target_app=payload.target_app,
        task_keys=payload.task_keys or None,
    )
    audit(db, user, "ai_mode.build_prompts", "investigation", record.id, {"count": len(rows), "target_app": payload.target_app})
    return {"ai_mode": getattr(record, "ai_mode", None) or "hybrid", "tasks": [serialize_task_prompt(r) for r in rows]}


@app.post("/api/v1/investigations/{investigation_id}/ai-mode/tasks/{prompt_id}/execute")
def execute_ai_mode_task(
    investigation_id: int,
    prompt_id: int,
    payload: AITaskExecuteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    prompt_row = db.query(AITaskPrompt).filter_by(id=prompt_id, investigation_id=record.id).first()
    if not prompt_row:
        raise HTTPException(status_code=404, detail="AI task prompt not found")
    if user.is_guest and payload.via == "endpoint":
        raise HTTPException(status_code=403, detail="External LLM endpoint execution requires a registered account")
    try:
        res = execute_task_prompt(
            db,
            record,
            prompt_row,
            via=payload.via,
            agent_name=payload.agent_name,
            response_text=payload.response_text,
            proposed_actions=payload.proposed_actions or None,
            auto_apply=payload.auto_apply,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    queued_mods = [a["module_id"] for a in res.get("applied_actions", []) if a.get("action") == "run_module" and a.get("status") == "queued"]
    if queued_mods:
        background_tasks.add_task(execute_investigation, record.id, queued_mods)
    audit(db, user, "ai_mode.execute_task", "ai_task_prompt", prompt_row.id, {"via": payload.via, "ai_mode": record.ai_mode})
    return res


@app.post("/api/v1/investigations/{investigation_id}/ai-mode/tasks/{prompt_id}/approve")
def approve_ai_mode_task(
    investigation_id: int,
    prompt_id: int,
    payload: AITaskApproveRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = owned_investigation(db, user, investigation_id)
    prompt_row = db.query(AITaskPrompt).filter_by(id=prompt_id, investigation_id=record.id).first()
    if not prompt_row:
        raise HTTPException(status_code=404, detail="AI task prompt not found")
    if user.is_guest and payload.via == "endpoint":
        raise HTTPException(status_code=403, detail="External LLM endpoint execution requires a registered account")
    res = approve_task_actions(
        db,
        record,
        prompt_row,
        decision=payload.decision,
        action_indices=payload.action_indices,
        user_id=user.id,
    )
    queued_mods = [a["module_id"] for a in res.get("applied_actions", []) if a.get("action") == "run_module" and a.get("status") == "queued"]
    if queued_mods:
        background_tasks.add_task(execute_investigation, record.id, queued_mods)
    audit(db, user, "ai_mode.approve_task", "ai_task_prompt", prompt_row.id, {"decision": payload.decision})
    return res


# ---------------------------------------------------------------------------
# Universal Intelligence Extraction, Decoding & Correlation Engine endpoints
# ---------------------------------------------------------------------------

def _owned_record(db: Session, user: User, record_id: int) -> tuple[IntelligenceRecord, Investigation]:
    rec = db.query(IntelligenceRecord).filter_by(id=record_id, owner_id=user.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Intelligence record not found")
    inv = owned_investigation(db, user, rec.investigation_id)
    return rec, inv


@app.get("/api/v1/investigations/{investigation_id}/intelligence")
def list_investigation_intelligence(investigation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    rows = db.query(IntelligenceRecord).filter_by(investigation_id=record.id).order_by(IntelligenceRecord.id.desc()).all()
    return {"items": [serialize_intelligence_record(db, r, include_attributes=False) for r in rows]}


@app.post("/api/v1/intelligence/ingest", status_code=201)
@app.post("/api/intelligence/ingest", status_code=201, include_in_schema=False)
def intelligence_ingest(payload: IntelligenceIngestRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if os.environ.get("ARGUS_EMBEDDED_ANDROID") == "1":
        if payload.investigation_id is None:
            raise HTTPException(422, "Open or create a case before ingesting evidence on Android.")
        _embedded_intel_input(payload.raw_content)
        enforce_rate_limit("android_intelligence_ingest", str(user.id), max_requests=8)
    if payload.investigation_id is not None:
        inv = owned_investigation(db, user, payload.investigation_id)
    else:
        inv = Investigation(
            public_id=str(uuid.uuid4()),
            owner_id=user.id,
            title=f"Intel: {payload.title.strip()[:140]}",
            description="Auto-created workspace for ingested intelligence records.",
            target_type="organization",
            target=payload.source_platform.strip() or "Intelligence",
            status="completed",
            mode="standard",
            ai_mode="hybrid",
        )
        db.add(inv)
        db.commit()
        db.refresh(inv)

    rec = ingest_intelligence_record(
        db,
        owner_id=user.id,
        investigation=inv,
        title=payload.title,
        raw_content=payload.raw_content,
        content_format=payload.content_format,
        source_platform=payload.source_platform,
        source_url=payload.source_url,
        source_key=payload.source_key,
        source_timestamp=payload.source_timestamp,
        source_reliability=payload.source_reliability,
        correlate=payload.correlate,
    )
    if payload.correlate:
        refresh_investigation_summary(db, inv)
    audit(db, user, "intelligence.ingest", "intelligence_record", rec.id, {"investigation_id": inv.id, "format": rec.content_format})
    return serialize_intelligence_record(db, rec, include_attributes=True)


def _embedded_intel_input(content: str):
    if os.environ.get("ARGUS_EMBEDDED_ANDROID") != "1":
        return
    try:
        size = len(content.encode("utf-8"))
    except UnicodeEncodeError:
        raise HTTPException(422, "The text must be valid UTF-8.") from None
    if size > 256 * 1024:
        raise HTTPException(413, "On-device text analysis is limited to 256 KiB per record.")


@app.post("/api/v1/intelligence/analyze")
@app.post("/api/intelligence/analyze", include_in_schema=False)
def intelligence_analyze(payload: IntelligenceTextRequest, user: User = Depends(get_current_user)):
    _embedded_intel_input(payload.content)
    return analyze_content_preview(
        payload.content,
        content_format=payload.content_format,
        source_platform=payload.source_platform,
        source_url=payload.source_url,
        max_depth=payload.max_depth,
    )


@app.post("/api/v1/intelligence/decode")
@app.post("/api/intelligence/decode", include_in_schema=False)
def intelligence_decode(payload: IntelligenceTextRequest, user: User = Depends(get_current_user)):
    _embedded_intel_input(payload.content)
    return analyze_encodings_and_obfuscation(payload.content, max_depth=payload.max_depth)


@app.post("/api/v1/intelligence/extract")
@app.post("/api/intelligence/extract", include_in_schema=False)
def intelligence_extract(payload: IntelligenceTextRequest, user: User = Depends(get_current_user)):
    _embedded_intel_input(payload.content)
    preview = analyze_content_preview(
        payload.content,
        content_format=payload.content_format,
        source_platform=payload.source_platform,
        source_url=payload.source_url,
        max_depth=payload.max_depth,
    )
    return {
        "content_format": preview["content_format"],
        "language": preview["language"],
        "attributes": preview["attributes"],
        "extracted_urls": preview["extracted_urls"],
        "duplicate_count": preview["duplicate_count"],
        "internal_conflicts": preview["internal_conflicts"],
    }


@app.post("/api/v1/intelligence/correlate")
@app.post("/api/intelligence/correlate", include_in_schema=False)
def intelligence_correlate(payload: IntelligenceCorrelateRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned_investigation(db, user, payload.investigation_id)
    embedded = os.environ.get("ARGUS_EMBEDDED_ANDROID") == "1"
    if embedded and payload.enrich_urls:
        raise HTTPException(422, "On-device correlation does not fetch URLs.")
    if embedded and not 1 <= len(payload.record_ids) <= 16:
        raise HTTPException(422, "Select between 1 and 16 evidence records to correlate on-device.")
    query = db.query(IntelligenceRecord).filter_by(investigation_id=inv.id, owner_id=user.id)
    if payload.record_ids:
        query = query.filter(IntelligenceRecord.id.in_(payload.record_ids))
    records = query.all()
    if not records:
        raise HTTPException(status_code=404, detail="No matching intelligence records found to correlate")
    results = [correlate_intelligence_record(db, inv, rec, enrich_urls=payload.enrich_urls) for rec in records]
    summary = refresh_investigation_summary(db, inv)
    audit(db, user, "intelligence.correlate", "investigation", inv.id, {"records": [r.id for r in records]})
    return {"investigation_id": inv.id, "correlated": results, "ai_summary": summary}


@app.get("/api/v1/intelligence/{record_id}")
@app.get("/api/intelligence/{record_id}", include_in_schema=False)
def get_intelligence_record(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, _ = _owned_record(db, user, record_id)
    return serialize_intelligence_record(db, rec, include_attributes=True)


@app.get("/api/v1/intelligence/{record_id}/entities")
@app.get("/api/intelligence/{record_id}/entities", include_in_schema=False)
def get_intelligence_record_entities(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, inv = _owned_record(db, user, record_id)
    attrs = db.query(ExtractedAttribute).filter_by(record_id=rec.id).all()
    attr_vals = {a.normalized_value.lower() for a in attrs} | {a.original_value.strip().lower() for a in attrs}
    all_ents = db.query(Entity).filter_by(investigation_id=inv.id).all()
    matched = [
        serialize_entity(e) for e in all_ents
        if e.normalized_value in attr_vals or _safe_json(e.data_json).get("evidence_id") == rec.evidence_id
    ]
    return {"record_id": rec.id, "investigation_id": inv.id, "items": matched}


@app.get("/api/v1/intelligence/{record_id}/relationships")
@app.get("/api/intelligence/{record_id}/relationships", include_in_schema=False)
def get_intelligence_record_relationships(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, inv = _owned_record(db, user, record_id)
    entities = {e.id: e for e in db.query(Entity).filter_by(investigation_id=inv.id).all()}
    rels = db.query(Relationship).filter_by(investigation_id=inv.id).all()
    items = []
    for r in rels:
        ev_ids = _safe_list(r.evidence_ids_json)
        if rec.evidence_id and rec.evidence_id not in ev_ids and r.collection_source != "intelligence.ingest":
            continue
        items.append({
            "id": r.id,
            "source": entities[r.source_entity_id].value if r.source_entity_id in entities else "?",
            "target": entities[r.target_entity_id].value if r.target_entity_id in entities else "?",
            "type": r.relationship_type,
            "explanation": r.explanation,
            "confidence": r.confidence,
            "verification_status": r.verification_status,
            "is_inferred": r.is_inferred,
            "evidence_ids": ev_ids,
        })
    return {"record_id": rec.id, "investigation_id": inv.id, "items": items}


@app.get("/api/v1/intelligence/{record_id}/timeline")
@app.get("/api/intelligence/{record_id}/timeline", include_in_schema=False)
def get_intelligence_record_timeline(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, _ = _owned_record(db, user, record_id)
    history = (
        db.query(IntelligenceRecord)
        .filter_by(investigation_id=rec.investigation_id, source_key=rec.source_key)
        .order_by(IntelligenceRecord.id.asc())
        .all()
    )
    return {
        "record_id": rec.id,
        "source_key": rec.source_key,
        "historical_diff": _safe_json(rec.historical_diff_json),
        "versions": [
            {
                "id": h.id,
                "version": h.version,
                "title": h.title,
                "collection_timestamp": h.collection_timestamp.isoformat() if h.collection_timestamp else None,
                "source_timestamp": h.source_timestamp.isoformat() if h.source_timestamp else None,
                "raw_hash": h.raw_hash,
                "evidence_id": h.evidence_id,
                "diff": _safe_json(h.historical_diff_json),
            }
            for h in history
        ],
    }


@app.get("/api/v1/intelligence/{record_id}/evidence")
@app.get("/api/intelligence/{record_id}/evidence", include_in_schema=False)
def get_intelligence_record_evidence(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, _ = _owned_record(db, user, record_id)
    ev = db.query(Evidence).filter_by(id=rec.evidence_id).first() if rec.evidence_id else None
    attrs = db.query(ExtractedAttribute).filter_by(record_id=rec.id).all()
    return {
        "record_id": rec.id,
        "raw_hash": rec.raw_hash,
        "source_reliability": rec.source_reliability,
        "extraction_confidence": rec.extraction_confidence,
        "evidence": serialize_evidence(ev) if ev else None,
        "attribute_provenance_count": len(attrs),
    }


@app.post("/api/v1/intelligence/{record_id}/reprocess")
@app.post("/api/intelligence/{record_id}/reprocess", include_in_schema=False)
def reprocess_record_route(record_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec, inv = _owned_record(db, user, record_id)
    _embedded_intel_input(rec.raw_content)
    updated = reprocess_intelligence_record(db, inv, rec)
    refresh_investigation_summary(db, inv)
    audit(db, user, "intelligence.reprocess", "intelligence_record", updated.id)
    return serialize_intelligence_record(db, updated, include_attributes=True)


@app.get("/api/v1/investigations/{investigation_id}/report.json")
def report_json(investigation_id: int, redact: bool = Query(False), entity_type: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    content, _, _ = build_report_data(db, record, redact=redact, entity_type_filter=entity_type)
    return content


@app.get("/api/v1/investigations/{investigation_id}/report.csv")
def report_csv(investigation_id: int, redact: bool = Query(False), entity_type: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    content, _, _ = build_report_data(db, record, redact=redact, entity_type_filter=entity_type)
    filename = f"argus-{record.public_id}.csv"
    return Response(render_csv_report(content), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/v1/investigations/{investigation_id}/report.html", response_class=HTMLResponse)
def report_html(investigation_id: int, redact: bool = Query(False), entity_type: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    _, lines, _ = build_report_data(db, record, redact=redact, entity_type_filter=entity_type)
    return HTMLResponse(render_html_report(lines))


@app.get("/api/v1/investigations/{investigation_id}/report.md")
def report_markdown(investigation_id: int, redact: bool = Query(False), entity_type: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    _, _, md = build_report_data(db, record, redact=redact, entity_type_filter=entity_type)
    filename = f"argus-{record.public_id}.md"
    return Response(md, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def create_simple_pdf(lines: list[str]) -> bytes:
    """Minimal valid PDF writer, intentionally dependency-free for Termux compatibility."""
    def esc(text: str) -> str:
        return text.encode("ascii", "replace").decode("ascii").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    chunks = [lines[i:i + 48] for i in range(0, len(lines), 48)] or [[]]
    objects = []
    page_ids = []
    for idx, chunk in enumerate(chunks):
        page_id = 4 + idx * 2
        content_id = page_id + 1
        page_ids.append(page_id)
        text_ops = ["BT", "/F1 9 Tf", "45 800 Td", "12 TL"]
        for line in chunk:
            text_ops.append(f"({esc(line[:160])}) Tj")
            text_ops.append("T*")
        text_ops.append("ET")
        stream = "\n".join(text_ops).encode("ascii")
        objects.append((page_id, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode()))
        objects.append((content_id, b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"))
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    base_objects = [(1, b"<< /Type /Catalog /Pages 2 0 R >>"), (2, f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()), (3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")]
    all_objects = sorted(base_objects + objects, key=lambda x: x[0])
    output = bytearray(b"%PDF-1.4\n%ARGUS\n")
    offsets = {0: 0}
    for obj_id, content in all_objects:
        offsets[obj_id] = len(output)
        output.extend(f"{obj_id} 0 obj\n".encode() + content + b"\nendobj\n")
    xref_offset = len(output)
    max_id = max(offsets)
    output.extend(f"xref\n0 {max_id + 1}\n0000000000 65535 f \n".encode())
    for obj_id in range(1, max_id + 1):
        output.extend(f"{offsets.get(obj_id, 0):010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF".encode())
    return bytes(output)


@app.get("/api/v1/investigations/{investigation_id}/report.pdf")
def report_pdf(investigation_id: int, redact: bool = Query(False), entity_type: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    record = owned_investigation(db, user, investigation_id)
    _, lines, _ = build_report_data(db, record, redact=redact, entity_type_filter=entity_type)
    filename = f"argus-{record.public_id}.pdf"
    return Response(create_simple_pdf(lines), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/v1/entities")
def global_entities(
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    entity_type: str | None = Query(None),
    min_confidence: float = Query(0.0, ge=0.0, le=1.0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    owned_ids = [item.id for item in db.query(Investigation.id).filter_by(owner_id=user.id).all()]
    if not owned_ids:
        return {"items": [], "total": 0, "limit": limit, "offset": offset}
    query = db.query(Entity).filter(Entity.investigation_id.in_(owned_ids), Entity.confidence >= min_confidence)
    if entity_type:
        query = query.filter(Entity.entity_type == entity_type)
    query = query.order_by(Entity.last_seen.desc())
    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return {
        "items": [{**serialize_entity(item), "investigation_id": item.investigation_id} for item in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/v1/users")
def list_users(db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    records = db.query(User).order_by(User.created_at.asc()).all()
    return {"items": [{"id": item.id, "email": item.email, "display_name": item.display_name, "role": item.role, "is_guest": bool(item.is_guest), "is_active": item.is_active, "created_at": item.created_at.isoformat() if item.created_at else None} for item in records]}


@app.post("/api/v1/users", status_code=201)
def create_user(payload: RegisterRequest, db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    email = _validate_new_account_fields(payload.email, payload.password, payload.display_name)
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    record = User(email=email, password_hash=hash_password(payload.password), display_name=payload.display_name.strip(), role="analyst", is_guest=False)
    db.add(record)
    db.commit()
    db.refresh(record)
    audit(db, user, "user.create", "user", record.id)
    return {"id": record.id, "email": record.email, "display_name": record.display_name, "role": record.role, "is_active": record.is_active}


@app.get("/api/v1/audit-logs")
def audit_logs(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), user: User = Depends(require_admin_user)):
    records = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {"items": [{"id": r.id, "user_id": r.user_id, "action": r.action, "resource_type": r.resource_type,
                       "resource_id": r.resource_id, "details": _safe_json(r.details), "created_at": r.created_at.isoformat() if r.created_at else None} for r in records]}


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (frontend_dist / "assets").exists():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    _STATIC_ROOT_FILES = {
        "argus-mark.svg": "image/svg+xml",
        "argus-logo.svg": "image/svg+xml",
        "favicon.ico": "image/x-icon",
        "favicon-16x16.png": "image/png",
        "favicon-32x32.png": "image/png",
        "apple-touch-icon.png": "image/png",
        "icon-64.png": "image/png",
        "icon-128.png": "image/png",
        "icon-192.png": "image/png",
        "icon-256.png": "image/png",
        "icon-512.png": "image/png",
        "manifest.webmanifest": "application/manifest+json",
        "sw.js": "application/javascript",
        "offline.html": "text/html",
    }

    @app.get("/", include_in_schema=False)
    def frontend_index():
        return FileResponse(frontend_dist / "index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend_fallback(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("docs") or full_path.startswith("openapi.json"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path in _STATIC_ROOT_FILES:
            candidate = frontend_dist / full_path
            if candidate.is_file():
                return FileResponse(candidate, media_type=_STATIC_ROOT_FILES[full_path])
        return FileResponse(frontend_dist / "index.html")
