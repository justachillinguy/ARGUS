"""One persistent worker for a fixed set of embedded public-source workflows.

Never dispatches the server collector registry, uploaded code, URLs as
destinations, or graph-discovered targets.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from threading import Event, Lock, Thread

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.security import enforce_rate_limit, get_current_user
from app.models import EmbeddedCaseJob, Entity, Evidence, Investigation, ModuleRun, User
from app.services import android_listing_adapters as listings
from app.services import android_public_adapters as adapters
from app.services import android_registry_adapters as registries
from app.services import android_runtime as runtime
from app.services.public_organization import OrganizationLookupError, lookup_public_organization

router = APIRouter(prefix="/api/v1/runtime", tags=["standalone"])
_LIVE_STEPS = {"domain": ("dns", "archive", "domain_rdap", "asset_links", "service_breach_history"), "url": ("dns", "archive", "domain_rdap", "asset_links", "service_breach_history"), "ip": ("routing", "ip_rdap"), "asn": ("routing",),
               "organization": ("organization",), "email": ("mail_dns",),
               "hash": ("known_hash",), "crypto": ("bitcoin_stats",)}
_ACTION_NAMES = {"review": "Local case review", "dns": "Public DNS", "routing": "Public routing",
                 "organization": "Public organization record", "archive": "Wayback homepage capture",
                 "mail_dns": "Mail domain DNS", "known_hash": "Known-file hash lookup", "bitcoin_stats": "Public Bitcoin totals",
                 "domain_rdap": "Domain registration", "ip_rdap": "IP registry record",
                 "asset_links": "Published Android App Links", "app_store": "Apple App Store listing",
                 "service_breach_history": "XposedOrNot public service breach history"}
_ACTIVE = ("queued", "running", "recovering")
_MAX_ACTIVE = 8
_ARCHIVE_API = "https://archive.org/wayback/available"
_STATE_LOCK = Lock()


class StartJob(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_public_sources: StrictBool = False


def _now():
    return datetime.now(timezone.utc)


def _steps_for(item: Investigation) -> tuple[str, ...]:
    if item.target_type == "organization" and item.target.strip().lower().startswith("appstore:"):
        return ("app_store",) if listings.apple_target(item.target) else ()
    return tuple(
        step for step in _LIVE_STEPS.get(item.target_type, ())
        if step != "domain_rdap" or registries.domain_root(item.target_type, item.target)
    )


def _identity(item: Investigation) -> str:
    return hashlib.sha256(f"{item.public_id}\0{item.target_type}\0{item.target}".encode()).hexdigest()


def _job_status(job: EmbeddedCaseJob | None) -> dict:
    if job is None:
        return {"status": "created", "completed_steps": 0, "total_steps": 0,
                "saved_steps": 0, "step": None, "reason": "not_started", "can_cancel": False, "includes_public_sources": False}
    plan = json.loads(job.plan_json)
    active = job.status in _ACTIVE
    step = plan[job.cursor] if active and job.cursor < len(plan) else None
    return {"status": job.status, "completed_steps": job.cursor, "total_steps": len(plan),
            "saved_steps": job.saved_steps, "step": _ACTION_NAMES.get(step),
            "includes_public_sources": any(action != "review" for action in plan),
            "reason": "cancelling" if active and job.cancel_requested else job.reason,
            "can_cancel": active and not job.cancel_requested}


def _set_status(job: EmbeddedCaseJob, item: Investigation, status: str, reason: str = ""):
    job.status, job.reason = status, reason
    item.status = status


def _recover(db: Session):
    for job, item in db.query(EmbeddedCaseJob, Investigation).join(Investigation).filter(
        EmbeddedCaseJob.status == "running",
    ).all():
        status = "cancelled" if job.cancel_requested else "recovering"
        _set_status(job, item, status, "interrupted" if status == "recovering" else "cancelled")
        job.available_at = _now()
    db.commit()


def _check_owner(db: Session, item: Investigation) -> User | None:
    user = db.get(User, item.owner_id)
    if not user or not user.is_active:
        return None
    if user.is_guest and user.guest_expires_at:
        if user.guest_expires_at.replace(tzinfo=timezone.utc) <= _now():
            return None
    return user


def _organization(db: Session, item: Investigation) -> dict:
    case_id, owner, identity = item.id, item.owner_id, _identity(item)
    target = item.target.strip()
    source = "github" if target.lower().startswith("github:") else "ror"
    if source == "github":
        target = target.split(":", 1)[1].strip()
        if "/" in target:
            return _public_adapter(db, "github_repo", item)
    enforce_rate_limit("android_organization", str(owner), max_requests=4)
    db.rollback()
    started = _now()
    record = lookup_public_organization(target, source)
    current = runtime._owned_case(db, owner, case_id)
    if _identity(current) != identity:
        raise HTTPException(409, "The target changed during collection.")
    encoded = json.dumps(record["facts"], sort_keys=True, ensure_ascii=True)
    digest = hashlib.sha256(f"{record['source_id']}\0{record['source_url']}\0{encoded}".encode()).hexdigest()
    module = "local.public_organization"
    existing = db.query(Evidence.id).filter_by(investigation_id=case_id, module_id=module,
                                               evidence_hash=digest).first()
    observed = _now()
    if existing is None:
        seed = db.query(Entity.id).filter_by(investigation_id=case_id, is_primary_target=True).first()
        db.add(Evidence(investigation_id=case_id, entity_id=seed.id if seed else None,
                        module_id=module, source_id=record["source_id"], source_name=record["source_name"],
                        source_url=record["source_url"], collected_at=observed, retrieved_at=observed,
                        normalized_json=encoded, evidence_hash=digest))
    db.add(ModuleRun(investigation_id=case_id, module_id=module, started_at=started, finished_at=observed,
                     status="completed", found_count=len(record["facts"])))
    return {"status": "completed"}


def _archive(db: Session, item: Investigation) -> dict:
    """Check for an existing public capture; never visit or archive the website."""
    case_id, owner, identity = item.id, item.owner_id, _identity(item)
    hostname = runtime._dns_case_domain(item, item.target_type)
    homepage = f"https://{hostname}/"
    enforce_rate_limit("android_archive", str(owner), max_requests=4)
    db.rollback()
    started = _now()
    reply = runtime._provider_json(_ARCHIVE_API, {"url": homepage}, "application/json")
    entries = reply.get("archived_snapshots") if isinstance(reply, dict) and reply.get("url") == homepage else None
    if not isinstance(entries, dict):
        raise runtime.ProviderUnavailable("invalid_provider_response")
    closest = entries.get("closest")
    source_url = _ARCHIVE_API
    if closest is None and not entries:
        found = {"Homepage": homepage, "Capture reported": False}
    elif isinstance(closest, dict) and closest.get("available") is True and str(closest.get("status")) == "200":
        stamp = closest.get("timestamp")
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{14}", stamp):
            raise runtime.ProviderUnavailable("invalid_provider_response")
        # Accept only replay metadata for this exact public homepage. The
        # provider's URLs are never fetched; keep a canonical HTTPS source link.
        offered = closest.get("url")
        prefixes = (f"http://web.archive.org/web/{stamp}/", f"https://web.archive.org/web/{stamp}/")
        if not isinstance(offered, str) or offered not in {
            prefix + scheme + "://" + hostname + "/" for prefix in prefixes for scheme in ("http", "https")
        }:
            raise runtime.ProviderUnavailable("invalid_provider_response")
        try:
            captured = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            raise runtime.ProviderUnavailable("invalid_provider_response") from None
        replayed_homepage = offered.split(f"/web/{stamp}/", 1)[1]
        source_url = f"https://web.archive.org/web/{stamp}/{replayed_homepage}"
        found = {"Homepage": homepage, "Capture reported": True, "Capture time": captured.isoformat()}
    else:
        raise runtime.ProviderUnavailable("invalid_provider_response")
    current = runtime._owned_case(db, owner, case_id)
    if _identity(current) != identity:
        raise HTTPException(409, "The target changed during collection.")
    encoded = json.dumps(found, sort_keys=True, ensure_ascii=True)
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    module = "local.homepage_archive"
    existing = db.query(Evidence.id).filter_by(investigation_id=case_id, module_id=module, evidence_hash=digest).first()
    observed = _now()
    if existing is None:
        seed = db.query(Entity.id).filter_by(investigation_id=case_id, is_primary_target=True).first()
        db.add(Evidence(investigation_id=case_id, entity_id=seed.id if seed else None,
                        module_id=module, source_id="wayback_availability", source_name="Internet Archive",
                        source_url=source_url, collected_at=observed, retrieved_at=observed,
                        normalized_json=encoded, evidence_hash=digest))
    db.add(ModuleRun(investigation_id=case_id, module_id=module, started_at=started, finished_at=observed,
                     status="completed", found_count=int(found["Capture reported"])))
    return {"status": "completed"}


def _public_adapter(db: Session, step: str, item: Investigation) -> dict:
    case_id, owner, identity, target, target_type = item.id, item.owner_id, _identity(item), item.target, item.target_type
    enforce_rate_limit(f"android_{step}", str(owner), max_requests=4)
    db.rollback()
    started = _now()
    if step == "asset_links":
        source, source_url, facts, partial = listings.asset_links(runtime._dns_case_domain(item, target_type))
    elif step == "service_breach_history":
        source, source_url, facts, partial = adapters.collect(step, runtime._dns_case_domain(item, target_type))
    elif step == "app_store":
        source, source_url, facts, partial = listings.apple_listing(target)
    elif step == "domain_rdap":
        source, source_url, facts, partial = registries.domain_record(target_type, target)
    elif step == "ip_rdap":
        source, source_url, facts, partial = registries.ip_record(target)
    elif step == "github_repo":
        source, source_url, facts, partial = registries.repository_record(target.split(":", 1)[1].strip())
    else:
        source, source_url, facts, partial = adapters.collect(step, target)
    current = runtime._owned_case(db, owner, case_id)
    if _identity(current) != identity:
        raise HTTPException(409, "The target changed during collection.")
    encoded = json.dumps(facts, sort_keys=True, ensure_ascii=True)
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    module = f"local.{step}"
    evidence = db.query(Evidence.id).filter_by(investigation_id=case_id, module_id=module,
                                              evidence_hash=digest).first()
    observed = _now()
    if evidence is None:
        seed = db.query(Entity.id).filter_by(investigation_id=case_id, is_primary_target=True).first()
        db.add(Evidence(investigation_id=case_id, entity_id=seed.id if seed else None,
                        module_id=module, source_id=step, source_name=source, source_url=source_url,
                        collected_at=observed, retrieved_at=observed, normalized_json=encoded, evidence_hash=digest))
    status = "partially_completed" if partial else "completed"
    db.add(ModuleRun(investigation_id=case_id, module_id=module, started_at=started, finished_at=observed,
                     status=status, found_count=facts["Reported records"] if step == "service_breach_history" else len(facts)))
    return {"status": status}


def _stage(db: Session, case_id: int, step: str, item: Investigation, user: User) -> dict:
    if step == "review":
        return runtime._review_case(case_id, Response(), user, db, commit=False)
    if step not in _steps_for(item):
        raise HTTPException(422, "This operation is not supported for the case type.")
    approved = runtime.CaseRunRequest(authorized=True)
    if step == "dns":
        return runtime._run_dns_case(case_id, item.target_type, approved, Response(), user, db, commit=False)
    if step in {"mail_dns", "known_hash", "bitcoin_stats", "domain_rdap", "ip_rdap", "asset_links", "app_store", "service_breach_history"}:
        return _public_adapter(db, step, item)
    if step == "archive":
        return _archive(db, item)
    if step == "routing":
        return runtime._public_routing(case_id, approved, Response(), user, db, commit=False)
    if step == "organization":
        return _organization(db, item)
    raise HTTPException(422, "Unsupported operation.")


class AndroidWorker:
    def __init__(self, session_factory=SessionLocal, *, retry_after: float = 3):
        self.sessions = session_factory
        self.retry_after = retry_after
        self.wake = Event()
        self.stopping = Event()
        self.thread = None
        self.database_ready = False

    @property
    def status(self):
        if not self.thread or not self.thread.is_alive() or self.stopping.is_set():
            return "unavailable"
        return "ready" if self.database_ready else "recovering"

    def start(self):
        if self.thread and self.thread.is_alive():
            if self.stopping.is_set():
                raise RuntimeError("The previous Android investigation worker has not stopped")
            return
        with self.sessions() as db:
            _recover(db)
        self.stopping.clear()
        self.database_ready = True
        self.thread = Thread(target=self._loop, name="argus-case-worker", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=18)
            if self.thread.is_alive():
                raise RuntimeError("The Android investigation worker did not stop")

    def _loop(self):
        while not self.stopping.is_set():
            try:
                if not self.database_ready:
                    with self.sessions() as db:
                        _recover(db)
                self.database_ready = True
                if self.run_one():
                    continue
            except SQLAlchemyError:
                self.database_ready = False
            self.wake.wait(timeout=1)
            self.wake.clear()

    def run_one(self) -> bool:
        with self.sessions() as db:
            with _STATE_LOCK:
                selected = (db.query(EmbeddedCaseJob, Investigation).join(Investigation)
                            .filter(EmbeddedCaseJob.status.in_(("queued", "recovering")),
                                    EmbeddedCaseJob.available_at <= _now())
                            .order_by(EmbeddedCaseJob.available_at, EmbeddedCaseJob.investigation_id).first())
                if not selected:
                    return False
                job, item = selected
                case_id = item.id
                if job.cancel_requested:
                    _set_status(job, item, "cancelled", "cancelled")
                    db.commit()
                    return True
                plan = json.loads(job.plan_json)
                user = _check_owner(db, item)
                if job.target_digest != _identity(item) or not user or job.cursor >= len(plan):
                    _set_status(job, item, "failed", "case_changed")
                    db.commit()
                    return True
                step = plan[job.cursor]
                target_digest = job.target_digest
                _set_status(job, item, "running")
                db.commit()

            started = _now()
            detail, retryable, partial = "", False, False
            try:
                result = _stage(db, case_id, step, item, user)
                partial = result.get("status") == "partially_completed"
            except HTTPException as error:
                db.rollback()
                detail = (
                    "provider_unavailable" if error.status_code == 503 else
                    "rate_limited" if error.status_code == 429 else
                    "local_busy" if error.status_code == 409 else
                    "target_unavailable"
                )
                retryable = error.status_code in {503, 409}
            except runtime.ProviderUnavailable as error:
                db.rollback()
                detail = error.reason
                retryable = detail in {"provider_unavailable", "provider_timeout"}
            except OrganizationLookupError as error:
                db.rollback()
                detail = error.code
                retryable = detail in {"provider_unavailable", "provider_timeout"}
            except SQLAlchemyError:
                raise
            except Exception:
                db.rollback()
                detail = "step_failed"

            # Provider functions use this same transaction for the evidence and
            # checkpoint: a crash before commit cannot mark an unrecorded stage complete.
            item = db.get(Investigation, case_id, populate_existing=True)
            job = db.get(EmbeddedCaseJob, case_id, populate_existing=True)
            if not item or not job or job.target_digest != target_digest or _identity(item) != target_digest:
                db.rollback()
                return True
            if job.cancel_requested:
                # The in-flight result may have finished, but no later stage runs.
                if not detail:
                    job.saved_steps += 1
                    job.cursor += 1
                _set_status(job, item, "cancelled", "cancelled")
            elif retryable and job.retry_count == 0:
                job.retry_count = 1
                job.available_at = _now() + timedelta(seconds=self.retry_after)
                _set_status(job, item, "recovering", detail)
            else:
                job.cursor += 1
                job.retry_count = 0
                if detail:
                    job.failures += 1
                    db.add(ModuleRun(investigation_id=case_id, module_id=f"local.job.{step}",
                                     started_at=started, finished_at=_now(), status="failed", error_message=detail))
                else:
                    job.saved_steps += 1
                    if partial:
                        job.failures += 1
                failure = detail or ("partial_source" if partial else job.reason)
                if job.cursor < len(plan):
                    job.available_at = _now()
                    _set_status(job, item, "queued", failure or "waiting_for_worker")
                elif job.failures:
                    _set_status(job, item, "partially_completed" if job.saved_steps else "failed",
                                failure if failure and failure != "waiting_for_worker" else "step_failed")
                else:
                    _set_status(job, item, "completed")
            db.commit()
            return True


worker = AndroidWorker()


@router.get("/collector-coverage")
def get_collector_coverage(response: Response, user: User = Depends(get_current_user)):
    from app.services.android_catalog import collector_coverage

    response.headers["Cache-Control"] = "no-store"
    return {"collectors": collector_coverage()}


@router.get("/worker")
def worker_status(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    database = "ready"
    counts = {}
    try:
        db.execute(text("SELECT 1"))
        counts = dict(db.query(EmbeddedCaseJob.status, func.count()).join(Investigation)
                      .filter(Investigation.owner_id == user.id).group_by(EmbeddedCaseJob.status).all())
    except SQLAlchemyError:
        database = "unavailable"
    return {"worker": worker.status, "database": database, "counts": counts, "public_targets": list(_LIVE_STEPS)}


@router.get("/cases/{case_id}/job")
def get_job(case_id: int, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    runtime._owned_case(db, user.id, case_id)
    response.headers["Cache-Control"] = "no-store"
    return _job_status(db.get(EmbeddedCaseJob, case_id))


@router.post("/cases/{case_id}/job", status_code=202)
def start_job(case_id: int, request: StartJob, response: Response,
              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owner = user.id
    enforce_rate_limit("android_case_job", str(owner), max_requests=20)
    db.rollback()
    with _STATE_LOCK:
        item = runtime._owned_case(db, owner, case_id)
        if worker.status != "ready":
            raise HTTPException(503, "The local investigation worker is not ready.")
        job = db.get(EmbeddedCaseJob, case_id)
        if job is not None and job.status in _ACTIVE:
            response.headers["Cache-Control"] = "no-store"
            return _job_status(job)
        if db.query(EmbeddedCaseJob).filter(EmbeddedCaseJob.status.in_(_ACTIVE)).count() >= _MAX_ACTIVE:
            raise HTTPException(429, "The local queue is full. Try again after a case finishes.")
        extras = _steps_for(item) if request.include_public_sources else ()
        if request.include_public_sources and (not extras or not adapters.live_input(item.target_type, item.target)):
            raise HTTPException(422, "No live lookup is available for this target type or format.")
        if job is None:
            job = EmbeddedCaseJob(investigation_id=case_id)
            db.add(job)
        job.target_digest, job.plan_json = _identity(item), json.dumps(["review", *extras])
        job.cursor = job.saved_steps = job.failures = job.retry_count = 0
        job.available_at, job.cancel_requested = _now(), False
        _set_status(job, item, "queued", "waiting_for_worker")
        db.commit()
    worker.wake.set()
    response.headers["Cache-Control"] = "no-store"
    return _job_status(job)


@router.post("/cases/{case_id}/job/cancel")
def cancel_job(case_id: int, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owner = user.id
    db.rollback()
    with _STATE_LOCK:
        item = runtime._owned_case(db, owner, case_id)
        job = db.get(EmbeddedCaseJob, case_id)
        if job is None:
            raise HTTPException(404, "There is no run to cancel.")
        if job.status in _ACTIVE:
            job.cancel_requested = True
            if job.status != "running":
                _set_status(job, item, "cancelled", "cancelled")
            db.commit()
        response.headers["Cache-Control"] = "no-store"
        return _job_status(job)
