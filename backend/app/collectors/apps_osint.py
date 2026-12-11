"""Public App Store / Google Play discovery with honest, provenance-tracked confidence.

Design rules:

* Never attach a Google Play package to an Apple App Store record by list position.
  Cross-store identity is only asserted when a curated mapping, an exact
  catalog name + developer match, or a live listing match corroborates it.
* Every record carries ``store``, ``match_type``, ``verified``, ``confidence``,
  ``confidence_basis`` and ``provenance`` so callers can tell an exact live
  listing apart from a fuzzy catalog guess.
* Results that cannot be verified are returned with a low confidence and
  ``verified=False`` instead of being presented as fact.
* Search hits that are not relevant to the query are dropped rather than
  padded in to fill a result limit.
"""
from __future__ import annotations

import gzip
import html
from html.parser import HTMLParser
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import quote, urlsplit

from app.collectors.apps_catalog import IMPORTANT_APPS, KNOWN_SERVICE_ALIASES_EXPANDED
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

GPLAY_ID_RE = re.compile(r"/store/apps/details\?id=([A-Za-z0-9_.]+)")
MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})", re.I)
PACKAGE_RE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
_APP_BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
CATALOG_PATH = _APP_BASE_DIR / "data" / "play_packages_catalog.json.gz"

# Confidence bands. These are fixed, documented bands rather than per-call guesses.
CONF_EXACT_PACKAGE = 0.97
CONF_CURATED_MAPPING = 0.95
CONF_CROSS_STORE = 0.94
CONF_LIVE_LISTING = 0.90
CONF_CATALOG_EXACT_NAME = 0.90
CONF_CATALOG_TOKENS = 0.78
CONF_APPLE_ONLY = 0.76
CONF_CATALOG_PREFIX = 0.70
CONF_NAME_AND_DEV = 0.86
CONF_DEV_ONLY = 0.66
CONF_CATALOG_SECONDARY = 0.52
CONF_CATALOG_FUZZY = 0.44
CONF_DEVELOPER_FUZZY = 0.40
# Records below this band are not reported as investigation findings (browse-only).
MIN_REPORTABLE_CONFIDENCE = 0.68
CONF_UNVERIFIED_STUB = 0.35

_DEV_NOISE = {
    "inc", "llc", "ltd", "limited", "ab", "corp", "corporation", "co", "company",
    "gmbh", "plc", "pte", "pty", "technologies", "technology", "labs", "lab",
    "studio", "studios", "the", "and", "apps", "app", "mobile", "group",
    "holdings", "international", "software", "sa", "srl", "ag", "bv", "oy",
}

_CATALOG_CACHE: list[dict] | None = None
_CATALOG_BY_ID: dict[str, dict] = {}
_CATALOG_BY_NAME: dict[str, list[dict]] = {}

_LIVE_CACHE_TTL_SECONDS = 900.0
_LIVE_CACHE_MAX_ITEMS = 256
_LIVE_CACHE: dict[tuple, tuple[float, object, object]] = {}
_LIVE_CACHE_LOCK = threading.Lock()


def clear_app_lookup_cache() -> None:
    """Clear the in-memory bounded TTL cache for live app-store lookups."""
    with _LIVE_CACHE_LOCK:
        _LIVE_CACHE.clear()


def _cache_get(key: tuple, fetcher: object) -> tuple[bool, object]:
    now = time.monotonic()
    with _LIVE_CACHE_LOCK:
        entry = _LIVE_CACHE.get(key)
        if not entry:
            return False, None
        expires_at, cached_fetcher, value = entry
        if now > expires_at or cached_fetcher is not fetcher:
            _LIVE_CACHE.pop(key, None)
            return False, None
        return True, value


def _cache_set(key: tuple, fetcher: object, value: object) -> None:
    now = time.monotonic()
    with _LIVE_CACHE_LOCK:
        if len(_LIVE_CACHE) >= _LIVE_CACHE_MAX_ITEMS:
            oldest = min(_LIVE_CACHE.items(), key=lambda item: item[1][0])[0]
            _LIVE_CACHE.pop(oldest, None)
        _LIVE_CACHE[key] = (now + _LIVE_CACHE_TTL_SECONDS, fetcher, value)


class _PlayListingHTMLParser(HTMLParser):
    """Attribute-order-independent parser for Google Play HTML metadata, JSON-LD, and mailto links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self._in_title = False
        self._in_jsonld = False
        self._jsonld_parts: list[str] = []
        self.jsonld_blocks: list[dict] = []
        self.emails: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        if t == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or attr_map.get("itemprop") or "").strip().lower()
            content = attr_map.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif t == "title":
            self._in_title = True
        elif t == "script" and "ld+json" in attr_map.get("type", "").lower():
            self._in_jsonld = True
            self._jsonld_parts = []
        elif t == "a":
            href = attr_map.get("href", "")
            for match in MAILTO_RE.findall(href):
                if match.lower() not in self.emails:
                    self.emails.append(match.lower())

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "script" and self._in_jsonld:
            self._in_jsonld = False
            raw = "".join(self._jsonld_parts).strip()
            if raw:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        self.jsonld_blocks.append(parsed)
                    elif isinstance(parsed, list):
                        self.jsonld_blocks.extend(item for item in parsed if isinstance(item, dict))
                except json.JSONDecodeError:
                    pass

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_jsonld:
            self._jsonld_parts.append(data)

# Well-known breach / platform canonical app search terms for clean correlation
KNOWN_SERVICE_ALIASES: dict[str, str] = {
    **KNOWN_SERVICE_ALIASES_EXPANDED,
    "entra": "Microsoft / Entra ID",
    "google play games": "Google Play Games",
    "play games": "Google Play Games",
    "com.google.android.play.games": "Google Play Games",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _tokens(value: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (value or "").lower()) if len(t) >= 2}


def _norm_dev(value: str) -> str:
    return "".join(
        t for t in re.findall(r"[a-z0-9]+", (value or "").lower()) if t not in _DEV_NOISE
    )


def _name_similarity(left: str, right: str) -> float:
    """Return a 0..1 name similarity that never assumes identity from a shared token."""
    a, b = _norm_name(left), _norm_name(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = _tokens(left), _tokens(right)
    if ta and tb:
        if ta <= tb or tb <= ta:
            return 0.85
        overlap = len(ta & tb) / len(ta | tb)
        if overlap >= 0.6:
            return 0.75
        if ta & tb:
            return 0.45
    if min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)):
        return 0.6
    return 0.0


def _dev_similarity(left: str, right: str) -> float:
    a, b = _norm_dev(left), _norm_dev(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return 0.6
    return 0.0


def _cross_store_score(apple: dict, play: dict) -> float:
    """Corroboration score between an Apple record and a Play record (0..1)."""
    name_score = _name_similarity(apple.get("name", ""), play.get("name", ""))
    if name_score <= 0:
        return 0.0
    dev_score = _dev_similarity(apple.get("developer", ""), play.get("developer", ""))
    return round(name_score * 0.6 + dev_score * 0.4, 4)


def _curated_match(name: str, developer: str = "", bundle_id: str = "", package: str = "") -> dict | None:
    """Find a curated (human-verified) app entry for an Apple/Play record."""
    if bundle_id:
        for app in IMPORTANT_APPS:
            if app.get("bundle_id") and app["bundle_id"].lower() == bundle_id.lower():
                return app
    if package:
        for app in IMPORTANT_APPS:
            if app.get("play_package") and app["play_package"].lower() == package.lower():
                return app
    best: dict | None = None
    best_score = 0.0
    best_len = 0
    for app in IMPORTANT_APPS:
        score = _name_similarity(app["name"], name) * 0.7 + _dev_similarity(app.get("developer", ""), developer) * 0.3
        key_len = len(_norm_name(app["name"]))
        if score > best_score or (score == best_score and key_len > best_len):
            best, best_score, best_len = app, score, key_len
    return best if best_score >= 0.8 else None


def _looks_like_package(value: str) -> bool:
    return bool(PACKAGE_RE.fullmatch((value or "").strip()))


def _is_relevant(query: str, *fields: str) -> bool:
    """Reject search-engine noise that does not actually relate to the query."""
    q = (query or "").strip().lower()
    if not q:
        return True
    haystack = " ".join(str(f or "") for f in fields).lower()
    if not haystack:
        return False
    if _looks_like_package(q):
        return q in haystack
    hay_tokens = _tokens(haystack)
    query_tokens = [t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 2]
    if not query_tokens:
        return q in haystack
    return any(t in hay_tokens for t in query_tokens)


def _boundary_prefix(value: str, query: str) -> bool:
    """True when ``query`` is a whole leading token of ``value`` (not a partial word)."""
    value, query = (value or "").strip().lower(), (query or "").strip().lower()
    if not value or not query or not value.startswith(query):
        return False
    if len(value) == len(query):
        return True
    return not value[len(query)].isalnum()



def load_play_catalog() -> list[dict]:
    """Lazily load the verified 25,000+ Google Play package catalog into memory."""
    global _CATALOG_CACHE, _CATALOG_BY_ID, _CATALOG_BY_NAME
    if _CATALOG_CACHE is not None:
        return _CATALOG_CACHE
    if not CATALOG_PATH.is_file():
        _CATALOG_CACHE = []
        return _CATALOG_CACHE
    try:
        with gzip.open(CATALOG_PATH, "rt", encoding="utf-8") as fh:
            rows = json.load(fh)
        if not isinstance(rows, list):
            rows = []
    except (OSError, json.JSONDecodeError):
        rows = []

    by_id: dict[str, dict] = {}
    by_name: dict[str, list[dict]] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        pkg_id = str(row["id"]).strip()
        name = str(row.get("name") or pkg_id).strip()
        by_id[pkg_id.lower()] = row
        by_name.setdefault(name.lower(), []).append(row)

    _CATALOG_BY_ID = by_id
    _CATALOG_BY_NAME = by_name
    _CATALOG_CACHE = rows
    return _CATALOG_CACHE


def play_catalog_stats() -> dict:
    rows = load_play_catalog()
    return {"total_packages": len(rows), "catalog_available": len(rows) > 0}


def _relation_score(query: str, name: str, developer: str, package: str) -> tuple[float, str]:
    """Score how strongly a store record relates to a query (0..1) and label the match type."""
    q = (query or "").strip().lower()
    if not q:
        return CONF_CATALOG_EXACT_NAME, "browse"
    package = str(package or "").lower()
    name = str(name or "").lower()
    developer = str(developer or "").lower()
    if package == q:
        return CONF_EXACT_PACKAGE, "exact_package"
    if name == q:
        return CONF_CATALOG_EXACT_NAME, "exact_name"
    query_tokens = [t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 2]
    dev_tokens = _tokens(developer)
    name_tokens = _tokens(name)
    name_lead = _boundary_prefix(name, q)
    dev_match = bool(query_tokens) and all(t in dev_tokens for t in query_tokens)
    if name_lead and dev_match:
        # Both the app name and the publisher carry the query, e.g. "Signal Private Messenger" by "Signal Foundation".
        return CONF_NAME_AND_DEV, "name_and_developer"
    if name_lead:
        return CONF_CATALOG_PREFIX, "name_prefix"
    if dev_match:
        # Publisher-name match only: real evidence, but weak on its own.
        return CONF_DEV_ONLY, "developer_corroborated"
    if query_tokens and all(t in name_tokens for t in query_tokens):
        return CONF_CATALOG_SECONDARY, "name_token_secondary"
    if "." in q and _boundary_prefix(package, q):
        return CONF_CATALOG_PREFIX, "package_prefix"
    if q in name:
        return CONF_CATALOG_FUZZY, "name_substring"
    if q in package:
        return CONF_CATALOG_FUZZY, "package_substring"
    if developer == q:
        return CONF_DEVELOPER_FUZZY, "developer_exact"
    if q in developer:
        return CONF_DEVELOPER_FUZZY, "developer_substring"
    return 0.0, "no_match"


def _catalog_match(query: str, row: dict) -> tuple[float, str]:
    """Rank a catalog row against a query. Higher is a tighter, more verifiable match."""
    return _relation_score(
        query,
        str(row.get("name") or ""),
        str(row.get("developer") or ""),
        str(row.get("id") or ""),
    )


def annotate_catalog_row(query: str, row: dict) -> dict:
    """Return a catalog row annotated with its match quality against ``query`` (non-destructive)."""
    score, match_type = _relation_score(
        query,
        str(row.get("name") or ""),
        str(row.get("developer") or ""),
        str(row.get("id") or ""),
    )
    return {
        **row,
        "store": "Google Play",
        "verified": True,
        "match_type": match_type,
        "confidence": round(score, 3),
    }


def search_play_catalog(query: str, limit: int = 25) -> list[dict]:
    """Search the verified Google Play package catalog, ranked by match quality then installs."""
    rows = load_play_catalog()
    q = (query or "").strip().lower()
    if not q:
        return rows[:limit]
    scored: list[tuple[float, int, dict]] = []
    for row in rows:
        score, _match_type = _catalog_match(q, row)
        if score <= 0:
            continue
        scored.append((score, int(row.get("installs") or 0), row))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    return [row for _score, _installs, row in scored[:limit]]


def _format_catalog_entry(
    row: dict,
    *,
    match_type: str = "catalog",
    confidence: float = CONF_CATALOG_EXACT_NAME,
) -> dict:
    pkg = row["id"]
    return {
        "name": row.get("name") or pkg,
        "play_package": pkg,
        "play_url": f"https://play.google.com/store/apps/details?id={pkg}",
        "developer": row.get("developer") or "",
        "developer_website": row.get("developer_website") or "",
        "developer_email": row.get("developer_email") or "",
        "category": row.get("category") or "",
        "installs": row.get("installs") or 0,
        "rating": row.get("rating"),
        "store": "Google Play",
        "source": "Google Play Verified Catalog",
        "catalog_matched": True,
        "verified": True,
        "match_type": match_type,
        "confidence": confidence,
        "confidence_basis": (
            "Exact package ID present in the verified Google Play catalog snapshot."
            if match_type == "exact_package"
            else "Matched against the verified Google Play catalog snapshot; package metadata is factual, "
                 "but the match to the investigation target is a name search, not an identity assertion."
        ),
        "provenance": {
            "store": "google_play",
            "method": "catalog",
            "match_type": match_type,
            "source_url": "https://play.google.com/store/apps",
            "retrieved_at": _now(),
        },
    }


def _live_search_packages(term: str, limit: int = 6) -> list[str]:
    """Return package IDs from the public Play Store search page (no listing fetch)."""
    cache_key = ("play_search", term.strip().lower(), int(limit))
    hit, cached = _cache_get(cache_key, safe_http_get)
    if hit and isinstance(cached, list):
        return list(cached)
    try:
        url = f"https://play.google.com/store/search?q={quote(term)}&c=apps&hl=en&gl=US"
        status, _headers, body = safe_http_get(
            url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2
        )
        if status != 200:
            return []
        packages = list(dict.fromkeys(GPLAY_ID_RE.findall(body.decode("utf-8", errors="replace"))))[:limit]
        _cache_set(cache_key, safe_http_get, packages)
        return packages
    except SafeFetchError:
        return []


def _search_apple(term: str, limit: int) -> list[dict]:
    cache_key = ("apple_search", term.strip().lower(), int(limit))
    hit, cached = _cache_get(cache_key, safe_http_get)
    if hit and isinstance(cached, list):
        return [dict(item) for item in cached]
    results: list[dict] = []
    try:
        url = f"https://itunes.apple.com/search?term={quote(term)}&entity=software&limit={max(limit, 3)}"
        status, _headers, body = safe_http_get(url, {"Accept": "application/json"}, max_redirects=2)
        if status != 200:
            return results
        rows = (json.loads(body.decode("utf-8", errors="replace")).get("results")) or []
    except (SafeFetchError, json.JSONDecodeError, ValueError):
        return results
    for row in rows:
        name = row.get("trackName") or ""
        developer = row.get("sellerName") or row.get("artistName") or ""
        bundle_id = row.get("bundleId") or ""
        if not name:
            continue
        if not _is_relevant(term, name, developer, bundle_id):
            continue
        relation, relation_type = _relation_score(term, name, developer, bundle_id)
        if relation <= 0:
            continue
        results.append({
            "name": name,
            "bundle_id": bundle_id,
            "developer": developer,
            "category": row.get("primaryGenreName") or "",
            "icon_url": row.get("artworkUrl100") or row.get("artworkUrl60") or "",
            "store_url": row.get("trackViewUrl") or "",
            "seller_url": row.get("sellerUrl") or "",
            "rating": row.get("averageUserRating"),
            "store": "Apple App Store",
            "source": "Apple App Store",
            "verified": True,
            "match_type": "apple_search",
            "query_match": relation_type,
            "confidence": round(min(CONF_APPLE_ONLY, relation), 3),
            "confidence_basis": (
                f"Official Apple iTunes Search API result; relation to query '{term}' scored as "
                f"{relation_type} ({relation:.2f}). No Google Play package is asserted unless a separate "
                "mapping corroborates it."
            ),
            "provenance": {
                "store": "apple_app_store",
                "method": "itunes_search_api",
                "source_url": "https://itunes.apple.com/search",
                "retrieved_at": _now(),
            },
        })
        if len(results) >= limit:
            break
    _cache_set(cache_key, safe_http_get, results)
    return results


def _search_play(term: str, limit: int) -> list[dict]:
    results: list[dict] = []
    seen: set[str] = set()
    for row in search_play_catalog(term, limit=max(limit, 6)):
        score, match_type = _catalog_match(term, row)
        if score <= 0:
            continue
        if not _is_relevant(term, row.get("name") or "", row.get("developer") or "", row.get("id") or ""):
            continue
        package = str(row["id"]).lower()
        if package in seen:
            continue
        seen.add(package)
        results.append(_format_catalog_entry(row, match_type=match_type, confidence=score))
        if len(results) >= limit:
            return results
    # Bound live listing fan-out to avoid dozens of synchronous Play Store HTML fetches per query.
    live_cap = min(max(limit - len(results), 1), 3)
    for package in _live_search_packages(term, limit=live_cap):
        if package.lower() in seen:
            continue
        seen.add(package.lower())
        item = fetch_live_play_app(package)
        if not item:
            continue
        if not _is_relevant(term, item.get("name") or "", item.get("developer") or "", item.get("play_package") or ""):
            continue
        results.append(_apply_relation(item, term))
        if len(results) >= limit:
            break
    return results


def _apply_relation(item: dict, query: str) -> dict:
    """Cap a live listing's confidence by how strongly it actually relates to the query."""
    relation, relation_type = _relation_score(
        query,
        item.get("name") or "",
        item.get("developer") or "",
        item.get("play_package") or "",
    )
    listing_confidence = float(item.get("confidence") or CONF_LIVE_LISTING)
    item["query_match"] = relation_type
    item["confidence"] = round(min(listing_confidence, relation), 3)
    basis = str(item.get("confidence_basis") or "").strip()
    item["confidence_basis"] = (
        f"{basis} Relation to query '{query}' scored as {relation_type} ({relation:.2f}), "
        "which caps the overall confidence."
    ).strip()
    return item


def _dedupe_apps(items: list[dict]) -> list[dict]:
    """Deduplicate by store package/bundle ID, keeping the highest-confidence record."""
    kept: dict[str, dict] = {}
    order: list[str] = []
    for item in items:
        key = (
            (item.get("play_package") or "").lower()
            or (item.get("bundle_id") or "").lower()
            or f"{item.get('store', '')}:{_norm_name(item.get('name', ''))}"
        )
        if key in kept:
            if float(item.get("confidence") or 0) > float(kept[key].get("confidence") or 0):
                kept[key] = item
            continue
        kept[key] = item
        order.append(key)
    return [kept[k] for k in order]


def lookup_local_app(term: str) -> dict | None:
    """Fast offline lookup against curated IMPORTANT_APPS and the verified Play catalog (no HTTP)."""
    cleaned = (term or "").strip()
    if len(cleaned) < 2:
        return None
    curated = _curated_match(cleaned)
    if curated:
        pkg = curated.get("play_package") or ""
        return {
            "name": curated["name"],
            "bundle_id": curated.get("bundle_id") or "",
            "play_package": pkg,
            "play_url": curated.get("play_url") or (f"https://play.google.com/store/apps/details?id={pkg}" if pkg else ""),
            "developer": curated.get("developer") or "",
            "category": curated.get("category") or "",
            "store": "Google Play" if pkg else "Curated Registry",
            "source": "ARGUS Curated App Registry",
            "verified": True,
            "match_type": "curated_mapping",
            "confidence": CONF_CURATED_MAPPING,
            "confidence_basis": "Matched an exact curated ARGUS application entry.",
        }
    rows = search_play_catalog(cleaned, limit=3)
    for row in rows:
        score, match_type = _catalog_match(cleaned, row)
        if score >= CONF_CATALOG_TOKENS:
            return _format_catalog_entry(row, match_type=match_type, confidence=score)
    return None


def lookup_public_app(term: str, limit: int = 2) -> list[dict]:
    """Look up public app metadata from the Apple App Store, Google Play, and the verified catalog.

    Cross-store identity is only merged when corroborated; otherwise each store's
    record stands alone with its own confidence.
    """
    cleaned = (term or "").strip()
    if len(cleaned) < 2:
        return []
    budget = max(int(limit), 1)
    apple_results = _search_apple(cleaned, max(budget, 3))
    play_results = _search_play(cleaned, min(max(budget, 2), 4))

    merged: list[dict] = []
    used_play: set[int] = set()
    for apple in apple_results:
        record = dict(apple)
        curated = _curated_match(
            record.get("name", ""),
            record.get("developer", ""),
            record.get("bundle_id", ""),
            "",
        )
        if curated and curated.get("play_package"):
            record["play_package"] = curated["play_package"]
            record["play_url"] = curated.get("play_url") or (
                f"https://play.google.com/store/apps/details?id={curated['play_package']}"
            )
            if not record.get("developer"):
                record["developer"] = curated.get("developer", "")
            if not record.get("category"):
                record["category"] = curated.get("category", "")
            record["store_corroboration"] = ["apple_app_store", "google_play"]
            record["match_type"] = "curated_mapping"
            record["confidence"] = CONF_CURATED_MAPPING
            record["verified"] = True
            record["confidence_basis"] = (
                "Apple listing matched a curated ARGUS cross-store mapping (name/developer/bundle ID). "
                "The Play package is a maintained mapping, not a name-similarity guess."
            )
            record["provenance"] = {
                **record.get("provenance", {}),
                "stores": ["apple_app_store", "google_play"],
                "play_mapping": "curated",
            }
            merged.append(record)
            continue

        best_index: int | None = None
        best_score = 0.0
        for index, play in enumerate(play_results):
            if index in used_play:
                continue
            score = _cross_store_score(record, play)
            if score > best_score:
                best_index, best_score = index, score
        if best_index is not None and best_score >= 0.8:
            play = play_results[best_index]
            used_play.add(best_index)
            record["play_package"] = play.get("play_package", "")
            record["play_url"] = play.get("play_url") or (
                f"https://play.google.com/store/apps/details?id={record['play_package']}"
            )
            for field in ("installs", "developer_email", "developer_website", "rating"):
                if not record.get(field) and play.get(field):
                    record[field] = play[field]
            if not record.get("developer") and play.get("developer"):
                record["developer"] = play["developer"]
            record["store_corroboration"] = ["apple_app_store", "google_play"]
            record["match_type"] = "cross_store_corroborated"
            record["confidence"] = CONF_CROSS_STORE
            record["verified"] = True
            record["confidence_basis"] = (
                "Apple and Google Play records corroborate each other on both app name and developer "
                f"(similarity {best_score:.2f})."
            )
            record["provenance"] = {
                **record.get("provenance", {}),
                "stores": ["apple_app_store", "google_play"],
                "play_mapping": "name_and_developer_corroborated",
            }
        else:
            record["store_corroboration"] = ["apple_app_store"]
            record["match_type"] = "apple_search"
            record["confidence"] = CONF_APPLE_ONLY
            record["verified"] = True
            record["confidence_basis"] = (
                "Official Apple iTunes Search API result. No corroborated Google Play package was found, "
                "so no Play package is asserted for this app."
            )
        merged.append(record)

    for index, play in enumerate(play_results):
        if index not in used_play:
            merged.append(play)

    merged = _dedupe_apps(merged)
    merged.sort(key=lambda item: (-float(item.get("confidence") or 0.0), -int(item.get("installs") or 0)))
    reportable = [item for item in merged if float(item.get("confidence") or 0.0) >= MIN_REPORTABLE_CONFIDENCE]
    return reportable[:budget]


def fetch_live_play_app(package_id: str) -> dict | None:
    """Fetch live public Google Play Store listing metadata for any package ID."""
    pkg = (package_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.]{3,160}", pkg):
        return None
    cache_key = ("play_live", pkg.lower())
    hit, cached = _cache_get(cache_key, safe_http_get)
    if hit:
        return dict(cached) if isinstance(cached, dict) else None
    play_url = f"https://play.google.com/store/apps/details?id={quote(pkg)}&hl=en&gl=US"
    load_play_catalog()
    cat_entry = _CATALOG_BY_ID.get(pkg.lower())
    retrieved_at = _now()
    if cat_entry:
        base = _format_catalog_entry(cat_entry, match_type="catalog_only", confidence=CONF_CATALOG_EXACT_NAME)
    else:
        base = {
            "name": pkg,
            "play_package": pkg,
            "play_url": play_url,
            "developer": "",
            "developer_website": "",
            "developer_email": "",
            "category": "",
            "store": "Google Play",
            "source": "Google Play Live",
            "verified": False,
            "match_type": "unverified",
            "confidence": CONF_UNVERIFIED_STUB,
            "confidence_basis": "Package ID only. No catalog entry and no live listing metadata were retrieved.",
            "provenance": {
                "store": "google_play",
                "method": "package_id",
                "source_url": play_url,
                "retrieved_at": retrieved_at,
            },
        }
    try:
        status, _headers, body = safe_http_get(
            play_url,
            {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"},
            max_redirects=2,
            max_bytes=1_500_000,
        )
        if status != 200:
            res = base if cat_entry else None
            _cache_set(cache_key, safe_http_get, res)
            return res
        text = body.decode("utf-8", errors="replace")
        parser = _PlayListingHTMLParser()
        try:
            parser.feed(text)
            parser.close()
        except Exception:
            pass
        ld_name = ""
        ld_author = ""
        ld_desc = ""
        for block in parser.jsonld_blocks:
            if not ld_name and isinstance(block.get("name"), str):
                ld_name = block["name"].strip()
            if not ld_desc and isinstance(block.get("description"), str):
                ld_desc = block["description"].strip()
            author = block.get("author")
            if not ld_author and isinstance(author, dict) and isinstance(author.get("name"), str):
                ld_author = author["name"].strip()
            elif not ld_author and isinstance(author, str):
                ld_author = author.strip()
        raw_title = (
            parser.meta.get("og:title")
            or parser.meta.get("twitter:title")
            or ld_name
            or "".join(parser.title_parts).strip()
        )
        if raw_title:
            clean_title = html.unescape(re.sub(r"\s*-\s*Apps on Google Play$", "", raw_title)).strip()
            if clean_title:
                base["name"] = clean_title[:140]
        if ld_author and not base.get("developer"):
            base["developer"] = html.unescape(ld_author).strip()[:120]
        icon_url = parser.meta.get("og:image") or parser.meta.get("twitter:image") or ""
        if icon_url:
            base["icon_url"] = icon_url.strip()
        desc = parser.meta.get("og:description") or parser.meta.get("description") or ld_desc
        if desc:
            base["description"] = html.unescape(desc).strip()[:300]
        emails = parser.emails or MAILTO_RE.findall(text)
        if emails and not base.get("developer_email"):
            base["developer_email"] = emails[0].lower()
        base["source"] = "Google Play Live"
        base["live_verified"] = True
        base["verified"] = True
        base["match_type"] = "live_listing"
        base["confidence"] = CONF_LIVE_LISTING
        base["confidence_basis"] = "Parsed directly from the live Google Play listing for this exact package ID."
        base["provenance"] = {
            "store": "google_play",
            "method": "live_listing",
            "source_url": play_url,
            "retrieved_at": _now(),
        }
        _cache_set(cache_key, safe_http_get, base)
        return base
    except SafeFetchError:
        return base if cat_entry else None


def search_all_play_store(query: str, limit: int = 20) -> list[dict]:
    """Search the verified Play catalog AND the live Google Play Store for any app."""
    q = (query or "").strip()
    if not q:
        return [
            _format_catalog_entry(row, match_type="browse", confidence=CONF_CATALOG_EXACT_NAME)
            for row in search_play_catalog("", limit=limit)
        ]

    results: list[dict] = []
    seen: set[str] = set()

    if _looks_like_package(q):
        live = fetch_live_play_app(q)
        if live:
            results.append(live)
            seen.add(str(live.get("play_package") or "").lower())

    for package in _live_search_packages(q, limit=8):
        if package.lower() in seen:
            continue
        seen.add(package.lower())
        item = fetch_live_play_app(package) if len(seen) <= 6 else None
        if item is None:
            item = {
                "name": package,
                "play_package": package,
                "play_url": f"https://play.google.com/store/apps/details?id={package}",
                "store": "Google Play",
                "source": "Google Play Store Live",
                "verified": False,
                "match_type": "live_search_stub",
                "confidence": CONF_UNVERIFIED_STUB,
                "confidence_basis": (
                    "Package ID appeared in the live Play search results, but listing metadata could not be "
                    "retrieved. The name shown is the package ID, not a verified app title."
                ),
                "provenance": {
                    "store": "google_play",
                    "method": "live_search_stub",
                    "source_url": f"https://play.google.com/store/search?q={quote(q)}&c=apps",
                    "retrieved_at": _now(),
                },
            }
        if _is_relevant(q, item.get("name") or "", item.get("developer") or "", item.get("play_package") or ""):
            results.append(_apply_relation(item, q))

    for row in search_play_catalog(q, limit=max(limit, 8)):
        package = str(row["id"]).lower()
        if package in seen:
            continue
        score, match_type = _catalog_match(q, row)
        if score <= 0:
            continue
        if not _is_relevant(q, row.get("name") or "", row.get("developer") or "", row.get("id") or ""):
            continue
        seen.add(package)
        results.append(_format_catalog_entry(row, match_type=match_type, confidence=score))

    results = _dedupe_apps(results)
    results.sort(key=lambda item: (-float(item.get("confidence") or 0.0), -int(item.get("installs") or 0)))
    return results[:limit]


class AppStoreCollector(Collector):
    module_id = "apps.store"
    name = "App Store & Google Play footprint"
    description = "Searches public Apple App Store, Google Play Store, and ARGUS's 25,000+ verified Google Play package catalog."
    supported_types = ("domain", "username", "name", "email", "organization")
    reliability = 0.84
    rate_limit_rpm = 30
    source_url = "https://play.google.com/store/apps"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        if "@" in target:
            # Consumer email domains do not establish developer identity or app usage.
            result.warnings.append("An email address is not an app-store publisher identifier. Use an official publisher website, package ID or authorized developer records instead.")
            return result
        elif "." in target and " " not in target:
            term = target.split(".", 1)[0]
        else:
            term = target

        if len(term) < 2:
            result.warnings.append("Target term too short for App Store search.")
            return result

        apps = lookup_public_app(term, limit=4)
        verified_count = 0
        for app_info in apps:
            app_name = app_info["name"]
            pkg = app_info.get("bundle_id") or app_info.get("play_package") or app_name
            listing_confidence = float(app_info.get("confidence") or CONF_UNVERIFIED_STUB)
            verified = bool(app_info.get("verified"))
            if verified:
                verified_count += 1

            # A store search hit proves a public listing, not that the queried
            # person/domain owns or is associated with it. Upgrade the target
            # relationship only when the store's own publisher website exactly
            # matches the investigated domain.
            target_domain = ""
            if "." in target and "@" not in target:
                target_domain = (urlsplit(target if "://" in target else f"https://{target}").hostname or "").lower().removeprefix("www.")
            publisher_url = str(app_info.get("seller_url") or app_info.get("developer_website") or "")
            publisher_domain = (urlsplit(publisher_url).hostname or "").lower().removeprefix("www.") if publisher_url else ""
            verified_target_link = bool(target_domain and publisher_domain == target_domain)
            target_confidence = min(listing_confidence, 0.9) if verified_target_link else 0.35
            app_record = {
                **app_info,
                "listing_confidence": round(listing_confidence, 3),
                "target_match_confidence": round(target_confidence, 3),
                "target_association_verified": verified_target_link,
                "target_match_method": "exact_publisher_website_domain" if verified_target_link else "store_search_candidate",
            }
            result.entities.append(entity("app", app_name, f"{app_name} ({pkg})", app_record, target_confidence))
            result.relationships.append({
                "source": target,
                "target": app_name,
                "type": "has_official_app" if verified_target_link else "returned_by_public_store_search",
                "explanation": (
                    f"Publisher website exactly matches investigated domain '{target_domain}'. "
                    if verified_target_link else
                    f"Public app-store search for '{term}' returned package '{pkg}'. This search result does not establish target ownership, account presence, or publisher identity. "
                ) + str(app_info.get("confidence_basis") or ""),
                "confidence": round(target_confidence, 3),
            })
            if app_info.get("developer"):
                dev = str(app_info["developer"]).strip()
                result.entities.append(entity(
                    "organization", dev, "App developer / publisher",
                    {"source": app_info.get("source"), "confidence": listing_confidence}, listing_confidence,
                ))
                result.relationships.append({
                    "source": app_name,
                    "target": dev,
                    "type": "published_by",
                    "explanation": "Public store listing identifies this developer/publisher.",
                    "confidence": round(listing_confidence * 0.9, 3),
                })
            if app_info.get("icon_url"):
                icon = app_info["icon_url"]
                result.entities.append(entity("image", icon, f"{app_name} app icon", {"image_url": icon, "app": app_name}, listing_confidence))
                result.relationships.append({
                    "source": app_name,
                    "target": icon,
                    "type": "uses_icon",
                    "explanation": "Public store listing publishes this application icon.",
                    "confidence": round(listing_confidence * 0.9, 3),
                })
            website = app_info.get("seller_url") or app_info.get("developer_website") or ""
            if website and website.startswith(("http://", "https://")):
                host = (urlsplit(website).hostname or "").lower().removeprefix("www.")
                if host and "." in host and host != target.lower():
                    result.entities.append(entity("domain", host, "App developer website", {"url": website}, round(listing_confidence * 0.95, 3)))
                    result.relationships.append({
                        "source": app_name,
                        "target": host,
                        "type": "developer_website",
                        "explanation": "Store listing links to this developer support/homepage domain.",
                        "confidence": round(listing_confidence * 0.95, 3),
                    })

        if apps:
            unverified = len(apps) - verified_count
            top_confidence = max(float(a.get("confidence") or 0.0) for a in apps)
            result.metadata["apps_verified"] = verified_count
            result.metadata["apps_unverified"] = unverified
            if unverified:
                result.warnings.append(
                    f"{unverified} of {len(apps)} app result(s) could not be live-verified; "
                    "their confidence was reduced and they should not be treated as confirmed."
                )
            result.evidence.append(evidence(
                self.module_id,
                "Apple App Store & Google Play",
                f"https://play.google.com/store/search?q={quote(term)}&c=apps",
                {
                    "search_term": term,
                    "apps_found": len(apps),
                    "apps_verified": verified_count,
                    "apps_unverified": unverified,
                    "catalog_size": len(load_play_catalog()),
                    "apps": apps,
                },
                round(top_confidence, 3),
                "directly_observed" if unverified == 0 else "third_party_reported",
            ))
        else:
            result.warnings.append(f"No relevant public mobile apps matched '{term}' on Apple App Store or Google Play.")
        return result
