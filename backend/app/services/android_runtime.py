"""Embedded Android capability discovery and bounded, user-initiated public DNS."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import re
from time import monotonic
from threading import BoundedSemaphore, Lock
from typing import get_args

import requests
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import enforce_rate_limit, get_current_user
from app.models import AnalystAnnotation, Entity, Evidence, Investigation, ModuleRun, Relationship, User
from app.schemas import TARGET_TYPES
from app.services.local_case_analysis import describe, split_web_url

router = APIRouter(prefix="/api/v1/runtime", tags=["standalone"])
_RESOLVER = "https://cloudflare-dns.com/dns-query"
_TYPES = {"A": 1, "AAAA": 28, "MX": 15, "TXT": 16}
_MAX_BODY = 24 * 1024
_CASE_LOCK = Lock()
_ACTIVE_CASES: set[int] = set()
_SNAPSHOT = "local.domain_dns"
_REVIEW = "local.case_review"
_ROUTING = "local.public_routing"
_RIPE = {"ip": "https://stat.ripe.net/data/network-info/data.json",
         "asn": "https://stat.ripe.net/data/as-overview/data.json"}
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


def _provider_json(endpoint: str, params: dict[str, str], accept: str, *,
                   allow_not_found: bool = False, max_body: int = _MAX_BODY):
    # Only callers with fixed provider endpoints may use this helper.
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(
                endpoint, params=params, headers={"Accept": accept}, allow_redirects=False,
                timeout=(3, 3), stream=True,
            ) as response:
                if allow_not_found and response.status_code == 404:
                    return None
                if response.status_code == 429:
                    raise ProviderUnavailable("provider_rate_limited")
                if response.status_code != 200:
                    raise ProviderUnavailable("provider_unavailable")
                deadline = monotonic() + 5
                bounded = bytearray()
                for part in response.iter_content(chunk_size=1024):
                    bounded.extend(part)
                    if len(bounded) > max_body:
                        raise ProviderUnavailable("invalid_provider_response")
                    if monotonic() > deadline:
                        raise ProviderUnavailable("provider_timeout")
        return json.loads(bounded)
    except requests.exceptions.SSLError:
        raise ProviderUnavailable("tls_failure") from None
    except requests.exceptions.Timeout:
        raise ProviderUnavailable("provider_timeout") from None
    except (ValueError, RecursionError):
        raise ProviderUnavailable("invalid_provider_response") from None
    except (OSError, requests.exceptions.RequestException):
        raise ProviderUnavailable("provider_unavailable") from None


def _query(domain: str, kind: str) -> list[dict[str, str]]:
    payload = _provider_json(_RESOLVER, {"name": domain, "type": kind}, "application/dns-json")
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
                "url_case_dns": {"status": "available", "targets": ["url"],
                                 "requires_internet": True, "requires_credentials": False},
                "case_review": {"status": "available", "targets": list(get_args(TARGET_TYPES)),
                                "requires_internet": False, "requires_credentials": False},
                "public_routing": {"status": "available", "targets": ["ip", "asn"],
                                   "requires_internet": True, "requires_credentials": False,
                                   "provider": "RIPEstat"},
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


def _owned_case(db: Session, user_id: int, case_id: int) -> Investigation:
    item = db.query(Investigation).filter_by(id=case_id, owner_id=user_id).first()
    if not item:
        raise HTTPException(404, "Investigation not found.")
    return item


@contextmanager
def _reserve_case(case_id: int):
    with _CASE_LOCK:
        if case_id in _ACTIVE_CASES:
            raise HTTPException(409, "This case already has a local action in progress.")
        _ACTIVE_CASES.add(case_id)
    try:
        yield
    finally:
        with _CASE_LOCK:
            _ACTIVE_CASES.remove(case_id)


@router.post("/cases/{case_id}/review")
def review_case(case_id: int, response: Response, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    return _review_case(case_id, response, user, db, commit=True)


def _review_case(case_id: int, response: Response, user: User, db: Session, *, commit: bool):
    enforce_rate_limit("android_case_review", str(user.id), max_requests=12)
    with _reserve_case(case_id):
        item = _owned_case(db, user.id, case_id)
        started = datetime.now(timezone.utc)
        facts, limitation = describe(db, item)
        # Exclude our own reports so repeated reviews of unchanged data are idempotent.
        counts = {
            "Saved evidence": db.query(Evidence.id).filter(Evidence.investigation_id == case_id,
                                                           Evidence.module_id != _REVIEW).count(),
            "Entities": db.query(Entity.id).filter_by(investigation_id=case_id).count(),
            "Relationships": db.query(Relationship.id).filter_by(investigation_id=case_id).count(),
            "Analyst notes": db.query(AnalystAnnotation.id).filter_by(investigation_id=case_id,
                                                                     owner_id=user.id).count(),
        }
        snapshot = {"target_type": item.target_type, "facts": facts, "case_counts": counts, "limitation": limitation}
        encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=True)
        digest = hashlib.sha256(f"{item.target}\0{encoded}".encode()).hexdigest()
        existing = db.query(Evidence).filter_by(investigation_id=case_id, module_id=_REVIEW,
                                                evidence_hash=digest).first()
        observed = datetime.now(timezone.utc)
        if existing is None:
            seed = db.query(Entity.id).filter_by(investigation_id=case_id, is_primary_target=True).first()
            existing = Evidence(investigation_id=case_id, entity_id=seed.id if seed else None,
                                module_id=_REVIEW, source_id="argus_local", source_name="ARGUS on-device review",
                                collected_at=observed, retrieved_at=observed, normalized_json=encoded,
                                evidence_hash=digest)
            db.add(existing)
            db.flush()
        db.add(ModuleRun(investigation_id=case_id, module_id=_REVIEW, started_at=started, finished_at=observed,
                         status="completed", found_count=len(facts)))
        evidence_id = existing.id
        if commit:
            db.commit()
        response.headers["Cache-Control"] = "no-store"
        # A local data review is not the same as a live collection completing.
        return {**snapshot, "evidence_id": evidence_id, "observed_at": observed.isoformat()}


def _dns_case_domain(item: Investigation, kind: str) -> str:
    if item.target_type != kind:
        raise HTTPException(422, f"This lookup requires a {kind} case.")
    return public_domain(item.target if kind == "domain" else split_web_url(item.target).hostname)


def _save_case_run(db: Session, item: Investigation, outcome: dict, started: datetime, *, commit: bool) -> dict:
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
    status = "partially_completed" if outcome["errors"] else "completed"
    db.add(ModuleRun(investigation_id=item.id, module_id=_SNAPSHOT, target_value=outcome["domain"],
                     started_at=started, finished_at=observed, status=status, found_count=len(rows),
                     error_message=json.dumps(outcome["errors"], sort_keys=True)))
    if commit:
        item.status = status
        db.commit()
    return {**snapshot, "observed_at": outcome["observed_at"], "status": status, "evidence_id": existing.id}


@router.post("/domain-cases/{case_id}/run")
def run_domain_case(case_id: int, payload: CaseRunRequest, response: Response,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _run_dns_case(case_id, "domain", payload, response, user, db)


@router.post("/url-cases/{case_id}/run")
def run_url_case(case_id: int, payload: CaseRunRequest, response: Response,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _run_dns_case(case_id, "url", payload, response, user, db)


def _run_dns_case(case_id: int, kind: str, payload: CaseRunRequest, response: Response,
                  user: User, db: Session, *, commit: bool = True):
    owner_id = user.id
    item = _owned_case(db, owner_id, case_id)
    if not payload.authorized:
        raise HTTPException(403, "Confirm that you own this hostname or are authorized to assess it.")
    domain = _dns_case_domain(item, kind)
    original_target = item.target
    db.rollback()
    with _reserve_case(case_id):
        started = datetime.now(timezone.utc)
        try:
            result = _collect(domain, owner_id)
        except HTTPException as error:
            if commit and error.status_code == 503:
                failed = _owned_case(db, owner_id, case_id)
                if failed.target_type == kind and failed.target == original_target:
                    if failed.status not in {"completed", "partially_completed"}:
                        failed.status = "failed"
                    db.add(ModuleRun(investigation_id=case_id, module_id=_SNAPSHOT, target_value=domain,
                                     started_at=started, finished_at=datetime.now(timezone.utc), status="failed",
                                     error_message="Public DNS lookup did not complete."))
                    db.commit()
            raise
        item = _owned_case(db, owner_id, case_id)
        if item.target_type != kind or item.target != original_target:
            raise HTTPException(409, "The target changed during the lookup. Start a new run.")
        response.headers["Cache-Control"] = "no-store"
        return _save_case_run(db, item, result, started, commit=commit)


def _public_resource(kind: str, target: str) -> str:
    if kind == "ip":
        try:
            ip = ipaddress.ip_address(target)
            if ip.is_global and not ip.is_multicast and not ip.is_reserved and "%" not in target:
                return str(ip)
        except ValueError:
            pass
    if kind == "asn":
        match = re.fullmatch(r"(?:AS)?([0-9]{1,10})", target, re.I)
        number = int(match[1]) if match else 0
        if 0 < number < 4200000000 and not (64512 <= number <= 65535) and number != 23456:
            return f"AS{number}"
    raise HTTPException(422, "Public routing lookup requires a public unicast IP address or public ASN case.")


def _routing_facts(kind: str, resource: str) -> dict:
    reply = _provider_json(_RIPE[kind], {"resource": resource}, "application/json")
    data = reply.get("data") if isinstance(reply, dict) and reply.get("status") == "ok" else None
    if not isinstance(data, dict):
        raise ProviderUnavailable("invalid_provider_response")
    if kind == "asn":
        echoed, holder, announced = data.get("resource"), data.get("holder"), data.get("announced")
        if (str(echoed).upper().removeprefix("AS") != resource[2:]
                or (holder is not None and (not isinstance(holder, str) or len(holder) > 400))
                or type(announced) is not bool):
            raise ProviderUnavailable("invalid_provider_response")
        return {"Registry holder": holder, "Origin visible in RIPE RIS": announced}
    prefix, sources = data.get("prefix"), data.get("asns")
    if prefix is None and (sources is None or sources == []):
        return {"Covering prefix": None, "Origin ASNs": None}
    if not isinstance(prefix, str) or not isinstance(sources, list) or len(sources) > 32:
        raise ProviderUnavailable("invalid_provider_response")
    try:
        net = ipaddress.ip_network(prefix)
        if ipaddress.ip_address(resource) not in net:
            raise ValueError
        origins = sorted({_public_resource("asn", str(asn)) for asn in sources})
    except (ValueError, HTTPException):
        raise ProviderUnavailable("invalid_provider_response") from None
    return {"Covering prefix": str(net), "Origin ASNs": ", ".join(origins) or None}


@router.post("/cases/{case_id}/routing")
def public_routing(case_id: int, payload: CaseRunRequest, response: Response,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _public_routing(case_id, payload, response, user, db, commit=True)


def _public_routing(case_id: int, payload: CaseRunRequest, response: Response,
                    user: User, db: Session, *, commit: bool):
    owner = user.id
    item = _owned_case(db, owner, case_id)
    if not payload.authorized:
        raise HTTPException(403, "Confirm that you are authorized to look up this resource.")
    kind, original = item.target_type, item.target
    resource = _public_resource(kind, original)
    db.rollback()
    enforce_rate_limit("android_public_routing", str(owner), max_requests=6)
    with _reserve_case(case_id):
        if not _SLOTS.acquire(blocking=False):
            raise HTTPException(429, "Another public lookup is running. Try again shortly.")
        started = datetime.now(timezone.utc)
        try:
            facts = _routing_facts(kind, resource)
        except ProviderUnavailable as error:
            item = _owned_case(db, owner, case_id)
            if commit and (item.target_type, item.target) == (kind, original):
                db.add(ModuleRun(investigation_id=case_id, module_id=_ROUTING, target_value=resource,
                                 started_at=started, finished_at=datetime.now(timezone.utc), status="failed",
                                 error_message=error.reason))
                if error.reason != "provider_rate_limited" and item.status == "pending":
                    item.status = "failed"
                db.commit()
            raise HTTPException(429 if error.reason == "provider_rate_limited" else 503,
                                detail={"code": error.reason, "message": "RIPEstat lookup did not complete."}) from None
        finally:
            _SLOTS.release()
        item = _owned_case(db, owner, case_id)
        if (item.target_type, item.target) != (kind, original):
            raise HTTPException(409, "The target changed during the lookup. Start a new run.")
        observed = datetime.now(timezone.utc)
        snapshot = {"resource": resource, "facts": facts}
        encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=True)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        existing = db.query(Evidence).filter_by(investigation_id=case_id, module_id=_ROUTING,
                                                evidence_hash=digest).first()
        if existing is None:
            seed = db.query(Entity.id).filter_by(investigation_id=case_id, is_primary_target=True).first()
            existing = Evidence(investigation_id=case_id, entity_id=seed.id if seed else None,
                                module_id=_ROUTING, source_id="ripe_stat", source_name="RIPEstat",
                                source_url=_RIPE[kind], collected_at=observed, retrieved_at=observed,
                                normalized_json=encoded, evidence_hash=digest)
            db.add(existing)
            db.flush()
        db.add(ModuleRun(investigation_id=case_id, module_id=_ROUTING, target_value=resource,
                         started_at=started, finished_at=observed, status="completed",
                         found_count=sum(value is not None for value in facts.values())))
        evidence_id = existing.id
        if commit:
            item.status = "completed"
            db.commit()
        response.headers["Cache-Control"] = "no-store"
        return {**snapshot, "evidence_id": evidence_id, "observed_at": observed.isoformat()}
