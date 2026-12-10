"""Embedded Android capability discovery and bounded, user-initiated public DNS."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import re
from time import monotonic
from threading import BoundedSemaphore, Lock

import requests
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import enforce_rate_limit, get_current_user
from app.models import Entity, Evidence, Investigation, ModuleRun, Relationship, User

router = APIRouter(prefix="/api/v1/runtime", tags=["standalone"])
_RESOLVER = "https://cloudflare-dns.com/dns-query"
_TYPES = {"A": 1, "AAAA": 28, "MX": 15, "TXT": 16}
_MAX_BODY = 24 * 1024
_CASE_LOCK = Lock()
_ACTIVE_CASES: set[int] = set()
_SNAPSHOT = "local.domain_dns"
_SLOTS = BoundedSemaphore(2)
_WORKERS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="argus-manual-dns")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_NONPUBLIC_TLDS = {"alt", "arpa", "corp", "home", "internal", "intranet", "invalid",
                   "lan", "local", "localhost", "localdomain", "onion", "private", "test"}


class LookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: str = Field(min_length=3, max_length=254)


class CaseRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: StrictBool


def public_domain(value: str) -> str:
    """Accept only a qualified DNS name, never a URL, IP, or mDNS name."""
    try:
        # Validate before IDNA conversion; no hidden whitespace or URL interpretation.
        if any(c.isspace() or c in "/\\:@?#%[]" for c in value):
            raise ValueError
        domain = value.removesuffix(".").encode("idna").decode("ascii").lower()
        labels = domain.split(".")
        if (len(domain) > 253 or not all(_LABEL.fullmatch(label) for label in labels)
                or len(labels) < 2 or labels[-1].isdigit() or labels[-1] in _NONPUBLIC_TLDS):
            raise ValueError
    except (ValueError, UnicodeError):
        raise HTTPException(422, "Enter a public domain name, without a URL, IP address or port.") from None
    return domain


class ProviderUnavailable(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason


def _query(domain: str, kind: str) -> list[dict[str, str]]:
    # No arbitrary outbound hosts or hops, environmental proxies, cookies or credentials.
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(
                _RESOLVER, params={"name": domain, "type": kind},
                headers={"Accept": "application/dns-json"}, allow_redirects=False,
                timeout=(3, 3), stream=True,
            ) as response:
                if response.status_code == 429:
                    raise ProviderUnavailable("provider_rate_limited")
                if response.status_code != 200:
                    raise ProviderUnavailable("provider_unavailable")
                deadline = monotonic() + 5
                bounded = bytearray()
                for part in response.iter_content(chunk_size=1024):
                    bounded.extend(part)
                    if len(bounded) > _MAX_BODY:
                        raise ProviderUnavailable("invalid_provider_response")
                    if monotonic() > deadline:
                        raise ProviderUnavailable("provider_timeout")
                body = bounded
        payload = json.loads(body)
        if not isinstance(payload, dict) or type(payload.get("Status")) is not int:
            raise ProviderUnavailable("invalid_provider_response")
        if payload["Status"] == 3:
            return []
        if payload["Status"] != 0:
            raise ProviderUnavailable("dns_failure")
        answers = payload.get("Answer", [])
        if not isinstance(answers, list):
            raise ProviderUnavailable("invalid_provider_response")
        results = []
        for record in answers[:48]:
            if not isinstance(record, dict) or record.get("type") != _TYPES[kind]:
                continue
            value = record.get("data")
            if not isinstance(value, str) or not value or len(value) > 1024:
                continue
            if kind in {"A", "AAAA"}:
                try:
                    address = ipaddress.ip_address(value)
                except ValueError:
                    continue
                if address.version != (4 if kind == "A" else 6):
                    continue
            results.append({"type": kind, "value": value})
        return results
    except requests.exceptions.SSLError:
        raise ProviderUnavailable("tls_failure") from None
    except requests.exceptions.Timeout:
        raise ProviderUnavailable("provider_timeout") from None
    except (ValueError, OSError, requests.exceptions.RequestException):
        raise ProviderUnavailable("provider_unavailable") from None


@router.get("/capabilities")
def capabilities(response: Response, user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"runtime": {"platform": "android", "workspace_mode": "local", "backend_status": "ready"},
            "capabilities": {
                "domain_dns": {"status": "available", "platforms": ["android"], "requires_internet": True,
                               "requires_credentials": False, "dependencies": ["requests", "CA certificates"],
                               "provider": "Cloudflare DNS"},
                "domain_case_run": {"status": "available", "targets": ["domain"],
                                    "requires_internet": True, "requires_credentials": False},
                "investigation_execution": {
                    "status": "unsupported_platform",
                    "reason": "Automated investigation execution is not available in the Android embedded backend.",
                },
            }}


@router.post("/dns-lookup")
def dns_lookup(payload: LookupRequest, response: Response, user: User = Depends(get_current_user)):
    domain = public_domain(payload.domain)
    response.headers["Cache-Control"] = "no-store"
    return _collect(domain, user.id)


def _collect(domain: str, user_id: int) -> dict:
    try:
        enforce_rate_limit("android_manual_dns", str(user_id), max_requests=6)
    except HTTPException:
        raise HTTPException(429, "DNS lookup limit reached. Try again in a minute.") from None
    if not _SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Another DNS lookup is in progress. Try again shortly.")
    try:
        futures = {kind: _WORKERS.submit(_query, domain, kind) for kind in _TYPES}
        records, errors = [], {}
        for kind, future in futures.items():
            try:
                records.extend(future.result())
            except ProviderUnavailable as error:
                errors[kind] = error.reason
        if len(errors) == len(_TYPES):
            failure = next(iter(errors.values()))
            raise HTTPException(429 if failure == "provider_rate_limited" else 503,
                                detail={"code": failure, "message": "Public DNS lookup did not complete."})
        return {"domain": domain, "records": records, "errors": errors,
                "observed_at": datetime.now(timezone.utc).isoformat()}
    finally:
        _SLOTS.release()


def _owned_domain_case(db: Session, user_id: int, case_id: int) -> Investigation:
    item = db.query(Investigation).filter_by(id=case_id, owner_id=user_id).first()
    if not item:
        raise HTTPException(404, "Investigation not found.")
    if item.target_type != "domain":
        raise HTTPException(422, "A local DNS run requires a domain case.")
    return item


def _save_case_run(db: Session, item: Investigation, outcome: dict, started: datetime) -> dict:
    # Preserve results and mark repeats without multiplying evidence or graph edges.
    observed = datetime.fromisoformat(outcome["observed_at"])
    unique = {(row["type"], row["value"]) for row in outcome["records"]}
    rows = [{"type": kind, "value": data} for kind, data in sorted(unique)]
    snapshot = {"domain": outcome["domain"], "records": rows, "errors": outcome["errors"]}
    encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=True)
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    existing = db.query(Evidence).filter_by(
        investigation_id=item.id, module_id=_SNAPSHOT, evidence_hash=digest
    ).first()
    seed = db.query(Entity).filter_by(investigation_id=item.id, entity_type="domain",
                                      normalized_value=item.target.lower()).first()
    if existing is None:
        existing = Evidence(investigation_id=item.id, entity_id=seed.id if seed else None,
                            module_id=_SNAPSHOT, source_id="cloudflare_dns", source_name="Cloudflare DNS",
                            source_url=_RESOLVER, collected_at=observed, retrieved_at=observed,
                            normalized_json=encoded, evidence_hash=digest)
        db.add(existing)
        db.flush()
        # The graph describes DNS observations, not network reachability. No
        # connection to an observed address is made, nor can it become a new target.
        addresses = set()
        for row in rows:
            if row["type"] not in {"A", "AAAA"} or not seed:
                continue
            address = ipaddress.ip_address(row["value"])
            if not address.is_global or str(address) in addresses:
                continue
            value = str(address)
            addresses.add(value)
            ip = db.query(Entity).filter_by(investigation_id=item.id, entity_type="ip", normalized_value=value).first()
            if ip is None:
                ip = Entity(investigation_id=item.id, entity_type="ip", value=value, normalized_value=value,
                            label=value, confidence=0.8, is_primary_target=False)
                db.add(ip)
                db.flush()
            edge = db.query(Relationship).filter_by(investigation_id=item.id, source_entity_id=seed.id,
                                                    target_entity_id=ip.id, relationship_type="resolves_to").first()
            if edge is None:
                db.add(Relationship(investigation_id=item.id, source_entity_id=seed.id, target_entity_id=ip.id,
                                    relationship_type="resolves_to", explanation="Public DNS observation",
                                    confidence=0.8, evidence_ids_json=json.dumps([existing.id]),
                                    collection_source=_SNAPSHOT))
            else:
                ids = json.loads(edge.evidence_ids_json)
                edge.evidence_ids_json = json.dumps([*ids, existing.id])
                edge.last_seen = observed
                edge.observation_count += 1
    item.status = "partially_completed" if outcome["errors"] else "completed"
    db.add(ModuleRun(investigation_id=item.id, module_id=_SNAPSHOT, target_value=outcome["domain"],
                     started_at=started, finished_at=observed, status=item.status, found_count=len(rows),
                     error_message=json.dumps(outcome["errors"], sort_keys=True)))
    db.commit()
    return {**snapshot, "observed_at": outcome["observed_at"], "status": item.status, "evidence_id": existing.id}


@router.post("/domain-cases/{case_id}/run")
def run_domain_case(case_id: int, payload: CaseRunRequest, response: Response,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = _owned_domain_case(db, user.id, case_id)
    if not payload.authorized:
        raise HTTPException(403, "Confirm that you own this domain or are authorized to assess it.")
    domain = public_domain(item.target)
    owner_id = user.id
    # Avoid holding a SQLite transaction open while waiting on remote DNS.
    db.rollback()
    with _CASE_LOCK:
        if case_id in _ACTIVE_CASES:
            raise HTTPException(409, "This domain case already has a lookup in progress.")
        _ACTIVE_CASES.add(case_id)
    try:
        started = datetime.now(timezone.utc)
        try:
            result = _collect(domain, owner_id)
        except HTTPException as error:
            if error.status_code == 503:
                failed = _owned_domain_case(db, owner_id, case_id)
                # Failed refreshes do not erase or devalue earlier evidence.
                if failed.status not in {"completed", "partially_completed"}:
                    failed.status = "failed"
                db.add(ModuleRun(investigation_id=case_id, module_id=_SNAPSHOT, target_value=domain,
                                 started_at=started, finished_at=datetime.now(timezone.utc), status="failed",
                                 error_message="Public DNS lookup did not complete."))
                db.commit()
            raise
        item = _owned_domain_case(db, owner_id, case_id)
        if public_domain(item.target) != domain:
            raise HTTPException(409, "The domain changed during the lookup. Start a new run.")
        response.headers["Cache-Control"] = "no-store"
        return _save_case_run(db, item, result, started)
    finally:
        with _CASE_LOCK:
            _ACTIVE_CASES.remove(case_id)
