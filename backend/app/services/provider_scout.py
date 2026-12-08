"""Consent-gated, recommendation-only discovery of provider candidates.

Search results are untrusted metadata. This service never fetches candidate URLs,
loads code, registers adapters, or executes discovered providers.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import ProviderScoutCandidate
from app.services.search_fabric import run_search as run_search_fabric

class ScoutError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _github_candidates(query: str) -> list[dict]:
    result = run_search_fabric(query, ["github"], {"query_kind": "repository", "limit": 10, "page": 1})
    outcome = result["provider_outcomes"].get("github", {})
    if outcome.get("status") != "completed":
        raise ScoutError(outcome.get("code", "search_failed"), outcome.get("message", "GitHub repository search failed."))
    candidates = []
    for hit in result["results"][:10]:
        metadata = dict(hit.get("metadata") or {})
        metadata["pushed_at"] = hit.get("published_at") or ""
        metadata["stars"] = int(metadata.get("stars") or 0)
        metadata["license_spdx"] = str(metadata.get("license_spdx") or "unknown")
        metadata["archived"] = bool(metadata.get("archived"))
        score, signals = _github_score(metadata)
        candidates.append({
            "source": "github", "candidate_key": str(hit.get("title") or hit["canonical_url"])[:500],
            "title": str(hit.get("title") or "GitHub repository")[:500], "url": hit["url"],
            "summary": str(hit.get("description") or "")[:2000], "metadata": metadata,
            "assessment": {"metadata_signal_score": score, "signals": signals,
                           "limitations": ["Heuristic metadata only; not a quality, safety, legality, or terms approval.",
                                           "Review repository code, maintainer, license compatibility, platform terms, privacy, and supply-chain risk manually."]},
        })
    return candidates


def _searxng_candidates(query: str) -> list[dict]:
    result = run_search_fabric(query, ["searxng"], {"query_kind": "general", "limit": 10, "page": 1})
    outcome = result["provider_outcomes"].get("searxng", {})
    if outcome.get("status") != "completed":
        raise ScoutError(outcome.get("code", "search_failed"), outcome.get("message", "SearXNG search failed."))
    return [{
        "source": "searxng", "candidate_key": hashlib.sha256(hit["canonical_url"].encode("utf-8")).hexdigest(),
        "title": hit["title"], "url": hit["url"], "summary": hit["description"],
        "metadata": {"domain": hit["domain"], "indexed_by": hit["indexed_by_providers"],
                     "retrieved_at": hit["retrieved_at"], "verification_status": hit["verification_status"]},
        "assessment": {"metadata_signal_score": None, "signals": [],
                       "limitations": ["Search-index candidate only; source identity, currentness, trustworthiness, terms, and licensing remain unverified."]},
    } for hit in result["results"][:10]]


def _github_score(data: dict) -> tuple[int, list[str]]:
    score = 0
    signals: list[str] = []
    stars = data["stars"]
    if stars >= 100:
        score += 20; signals.append("100+ stars")
    elif stars >= 10:
        score += 10; signals.append("10+ stars")
    if data["pushed_at"]:
        try:
            pushed = datetime.fromisoformat(data["pushed_at"].replace("Z", "+00:00"))
            age_days = max(0, (datetime.now(timezone.utc) - pushed).days)
            if age_days <= 365:
                score += 20; signals.append("repository updated within 12 months")
            elif age_days <= 1095:
                score += 10; signals.append("repository updated within 3 years")
        except ValueError:
            pass
    if data["license_spdx"] not in {"", "unknown", "NOASSERTION"}:
        score += 10; signals.append("license identifier declared (compatibility still needs review)")
    if data["archived"]:
        score = max(0, score - 25); signals.append("repository is archived")
    return min(50, score), signals


def _web_candidates(_query: str) -> list[dict]:
    raise ScoutError(
        "paid_budget_controls_missing",
        "Brave web discovery is disabled until enforceable per-user paid-search spend limits are available; no query was sent.",
        424,
    )


def discover(db: Session, owner_id: int, query: str, sources: list[str]) -> dict:
    outcomes: dict[str, dict] = {}
    found = 0
    for source in dict.fromkeys(sources):
        try:
            if source == "github":
                records = _github_candidates(query)
            elif source == "searxng":
                records = _searxng_candidates(query)
            else:
                records = _web_candidates(query)
            for candidate in records:
                row = db.query(ProviderScoutCandidate).filter_by(
                    owner_id=owner_id, source=source, candidate_key=candidate["candidate_key"]
                ).first()
                if row is None:
                    row = ProviderScoutCandidate(owner_id=owner_id, source=source,
                                                 candidate_key=candidate["candidate_key"], url=candidate["url"])
                    db.add(row)
                row.title = candidate["title"]
                row.url = candidate["url"]
                row.summary = candidate["summary"]
                row.metadata_json = json.dumps(candidate["metadata"], ensure_ascii=False)
                row.assessment_json = json.dumps(candidate["assessment"], ensure_ascii=False)
                row.discovered_at = datetime.now(timezone.utc)
                found += 1
            outcomes[source] = {"status": "completed", "candidates": len(records)}
        except ScoutError as exc:
            outcomes[source] = {"status": "unavailable", "code": exc.code, "message": exc.message}
    db.commit()
    return {"outcomes": outcomes, "candidates_upserted": found,
            "execution": "none", "note": "Discovery results are recommendations only. No candidate URL was fetched and no provider code was run."}


def serialize_candidate(row: ProviderScoutCandidate) -> dict:
    return {"id": row.id, "source": row.source, "title": row.title, "url": row.url,
            "summary": row.summary, "metadata": json.loads(row.metadata_json or "{}"),
            "assessment": json.loads(row.assessment_json or "{}"), "review_state": row.review_state,
            "review_note": row.review_note, "discovered_at": row.discovered_at.isoformat(),
            "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            "execution_enabled": False}
