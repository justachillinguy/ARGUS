"""Consent-gated, recommendation-only discovery of provider candidates.

Search results are untrusted metadata. This service never fetches candidate URLs,
loads code, registers adapters, or executes discovered providers.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ProviderScoutCandidate

TIMEOUT = (3.05, 12)
MAX_BODY_BYTES = 1_500_000


class ScoutError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _request_json(url: str, *, headers: dict, params: dict) -> dict:
    try:
        with requests.get(url, headers=headers, params=params, timeout=TIMEOUT, allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise ScoutError("upstream_error", f"Search provider returned HTTP {response.status_code}.")
            length = response.headers.get("content-length")
            if length and int(length) > MAX_BODY_BYTES:
                raise ScoutError("response_too_large", "Search response exceeded the 1.5 MB safety limit.")
            body = response.raw.read(MAX_BODY_BYTES + 1, decode_content=True)
            if len(body) > MAX_BODY_BYTES:
                raise ScoutError("response_too_large", "Search response exceeded the 1.5 MB safety limit.")
            return json.loads(body.decode("utf-8"))
    except ScoutError:
        raise
    except (requests.RequestException, ValueError, UnicodeDecodeError) as exc:
        raise ScoutError("search_failed", "Search provider request failed; no candidate was executed.") from exc


def _safe_web_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return None
        return value[:2000]
    except ValueError:
        return None


def _github_candidates(query: str) -> list[dict]:
    payload = _request_json(
        "https://api.github.com/search/repositories",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "ARGUS-Provider-Scout/1.0"},
        params={"q": query, "sort": "updated", "order": "desc", "per_page": 10},
    )
    candidates = []
    for repo in payload.get("items", [])[:10]:
        url = _safe_web_url(str(repo.get("html_url", "")))
        if not url or not url.startswith("https://github.com/"):
            continue
        license_info = repo.get("license") or {}
        metadata = {
            "stars": int(repo.get("stargazers_count") or 0),
            "forks": int(repo.get("forks_count") or 0),
            "open_issues": int(repo.get("open_issues_count") or 0),
            "pushed_at": str(repo.get("pushed_at") or "")[:40],
            "license_spdx": str(license_info.get("spdx_id") or "unknown")[:80],
            "archived": bool(repo.get("archived")),
            "topics": [str(x)[:80] for x in (repo.get("topics") or [])[:20]],
            "owner": str((repo.get("owner") or {}).get("login") or "")[:100],
        }
        score, signals = _github_score(metadata)
        candidates.append({
            "source": "github", "candidate_key": str(repo.get("full_name") or url)[:500],
            "title": str(repo.get("full_name") or "GitHub repository")[:500], "url": url,
            "summary": str(repo.get("description") or "")[:2000], "metadata": metadata,
            "assessment": {"metadata_signal_score": score, "signals": signals,
                           "limitations": ["Heuristic metadata only; not a quality, safety, legality, or terms approval.",
                                           "Review repository code, maintainer, license compatibility, platform terms, privacy, and supply-chain risk manually."]},
        })
    return candidates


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


def _web_candidates(query: str) -> list[dict]:
    if not settings.brave_search_api_key:
        raise ScoutError("credentials_missing", "Web discovery needs a backend BRAVE_SEARCH_API_KEY; no query was sent.", 424)
    payload = _request_json(
        "https://api.search.brave.com/res/v1/web/search",
        headers={"Accept": "application/json", "X-Subscription-Token": settings.brave_search_api_key,
                 "User-Agent": "ARGUS-Provider-Scout/1.0"},
        params={"q": query, "count": 10, "safesearch": "moderate"},
    )
    results = ((payload.get("web") or {}).get("results") or [])[:10]
    output = []
    for item in results:
        url = _safe_web_url(str(item.get("url") or ""))
        if not url:
            continue
        output.append({
            "source": "web", "candidate_key": hashlib.sha256(url.encode("utf-8")).hexdigest(),
            "title": str(item.get("title") or url)[:500], "url": url,
            "summary": str(item.get("description") or "")[:2000],
            "metadata": {"age": str(item.get("age") or "")[:80], "language": str(item.get("language") or "")[:32]},
            "assessment": {"metadata_signal_score": None, "signals": [],
                           "limitations": ["Search-index result only; source identity, currentness, trustworthiness, terms, and licensing are unverified."]},
        })
    return output


def discover(db: Session, owner_id: int, query: str, sources: list[str]) -> dict:
    outcomes: dict[str, dict] = {}
    found = 0
    for source in dict.fromkeys(sources):
        try:
            records = _github_candidates(query) if source == "github" else _web_candidates(query)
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
