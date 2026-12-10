"""Embedded Android capability discovery and bounded, user-initiated public DNS."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import json
import re
from time import monotonic
from threading import BoundedSemaphore

import requests
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.collectors.base import CollectionResult, Collector, entity, evidence
from app.core.database import get_db
from app.core.security import enforce_rate_limit, get_current_user
from app.models import Investigation, User
from app.services.correlation import persist_result

router = APIRouter(prefix="/api/v1/runtime", tags=["standalone"])
_RESOLVER = "https://cloudflare-dns.com/dns-query"
_TYPES = {"A": 1, "AAAA": 28, "MX": 15, "TXT": 16}
_MAX_BODY = 24 * 1024
_SLOTS = BoundedSemaphore(2)
_WORKERS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="argus-manual-dns")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_NONPUBLIC_TLDS = {"alt", "arpa", "corp", "home", "internal", "intranet", "invalid",
                   "lan", "local", "localhost", "localdomain", "onion", "private", "test"}


class LookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: str = Field(min_length=3, max_length=254)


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
                "case_dns": {"status": "available", "platforms": ["android"], "requires_internet": True,
                             "requires_credentials": False, "dependencies": ["requests", "CA certificates", "SQLite"],
                             "provider": "Cloudflare DNS"},
                "investigation_execution": {
                    "status": "unsupported_platform",
                    "reason": "Automated investigation execution is not available in the Android embedded backend.",
                },
            }}


@router.post("/dns-lookup")
def dns_lookup(payload: LookupRequest, response: Response, user: User = Depends(get_current_user)):
    domain = public_domain(payload.domain)
    response.headers["Cache-Control"] = "no-store"
    return lookup_records(domain, user.id)


def lookup_records(domain: str, user_id: int):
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


class CaseDns(Collector):
    module_id = "domain.android_public_dns"
    name = "Cloudflare public DNS"


@router.post("/investigations/{investigation_id}/dns")
def collect_case_dns(investigation_id: int, response: Response, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    owned = db.query(Investigation).filter_by(id=investigation_id, owner_id=user.id)
    case = owned.first()
    if case is None:
        raise HTTPException(404, "Investigation not found")
    if case.target_type != "domain":
        raise HTTPException(422, "Public DNS requires a domain investigation.")
    target = case.target
    domain = public_domain(target)
    owner_id = user.id
    db.rollback()  # Release the read transaction while the resolver is in flight.
    observation = lookup_records(domain, owner_id)
    # Acquire the SQLite writer before reading evidence hashes. Re-check the target
    # and owner in the same transaction in case the case changed during collection.
    if owned.filter_by(target_type="domain", target=target).update(
        {Investigation.updated_at: datetime.now(timezone.utc)}, synchronize_session=False
    ) != 1:
        raise HTTPException(409, "Investigation changed before the DNS results could be saved.")
    result = CollectionResult(entities=[entity("domain", domain)])
    for kind in _TYPES:
        if kind in observation["errors"]:
            continue
        values = sorted({r["value"] for r in observation["records"] if r["type"] == kind})
        source = f"{_RESOLVER}?name={domain}&type={kind}"
        result.evidence.append(evidence(CaseDns.module_id, CaseDns.name, source,
                                        {"domain": domain, "type": kind, "values": values}, 0.99))
        if kind in {"A", "AAAA"}:
            for value in values:
                result.entities.append(entity("ip", value, confidence=0.99))
                result.relationships.append({"source": domain, "target": value, "type": "resolves_to",
                                             "explanation": "Observed in a public DNS answer.", "confidence": 0.99})
    persist_result(db, investigation_id, CaseDns, result)
    return observation
