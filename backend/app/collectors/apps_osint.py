import gzip
import html
import json
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
from app.collectors.apps_catalog import KNOWN_SERVICE_ALIASES_EXPANDED
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

GPLAY_ID_RE = re.compile(r"/store/apps/details\?id=([A-Za-z0-9_.]+)")
MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})", re.I)
CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "play_packages_catalog.json.gz"

_CATALOG_CACHE: list[dict] | None = None
_CATALOG_BY_ID: dict[str, dict] = {}
_CATALOG_BY_NAME: dict[str, list[dict]] = {}

# Well-known breach / platform canonical app search terms for clean correlation
KNOWN_SERVICE_ALIASES: dict[str, str] = {
    **KNOWN_SERVICE_ALIASES_EXPANDED,
    "entra": "Microsoft / Entra ID",
    "google play games": "Google Play Games",
    "play games": "Google Play Games",
    "com.google.android.play.games": "Google Play Games",
}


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


def search_play_catalog(query: str, limit: int = 25) -> list[dict]:
    """Search the 25,000+ verified Google Play Store package catalog by package ID, name, developer, or category."""
    rows = load_play_catalog()
    q = query.strip().lower()
    if not q:
        return rows[:limit]
    exact = _CATALOG_BY_ID.get(q)
    if exact:
        return [exact]

    exact_name_hits = _CATALOG_BY_NAME.get(q, [])
    if exact_name_hits:
        return exact_name_hits[:limit]

    prefix_hits: list[dict] = []
    substring_hits: list[dict] = []
    for row in rows:
        pkg = row["id"].lower()
        name = row["name"].lower()
        dev = str(row.get("developer") or "").lower()
        if name.startswith(q) or pkg.startswith(q):
            prefix_hits.append(row)
        elif q in name or q in pkg or q in dev:
            substring_hits.append(row)
        if len(prefix_hits) >= limit:
            break
    combined = (prefix_hits + substring_hits)[:limit]
    return combined


def _format_catalog_entry(row: dict) -> dict:
    pkg = row["id"]
    return {
        "name": row["name"],
        "play_package": pkg,
        "play_url": f"https://play.google.com/store/apps/details?id={pkg}",
        "developer": row.get("developer") or "",
        "developer_website": row.get("developer_website") or "",
        "developer_email": row.get("developer_email") or "",
        "category": row.get("category") or "",
        "installs": row.get("installs") or 0,
        "rating": row.get("rating"),
        "source": "Google Play Verified Catalog",
        "catalog_matched": True,
    }


def lookup_public_app(term: str, limit: int = 2) -> list[dict]:
    """Look up public app metadata from Apple iTunes, Google Play Store, and the 25k+ verified Play catalog."""
    cleaned = term.strip()
    if len(cleaned) < 2:
        return []
    apps: list[dict] = []
    catalog_matches = [_format_catalog_entry(r) for r in search_play_catalog(cleaned, limit=limit)]

    # 1. Apple App Store official JSON API
    try:
        url = f"https://itunes.apple.com/search?term={quote(cleaned)}&entity=software&limit={limit}"
        st, _, body = safe_http_get(url, {"Accept": "application/json"}, max_redirects=2)
        if st == 200:
            rows = (json.loads(body.decode("utf-8", errors="replace")).get("results")) or []
            for row in rows[:limit]:
                apps.append({
                    "name": row.get("trackName") or cleaned,
                    "bundle_id": row.get("bundleId") or "",
                    "developer": row.get("sellerName") or row.get("artistName") or "",
                    "category": row.get("primaryGenreName") or "",
                    "icon_url": row.get("artworkUrl100") or row.get("artworkUrl60") or "",
                    "store_url": row.get("trackViewUrl") or "",
                    "seller_url": row.get("sellerUrl") or "",
                    "rating": row.get("averageUserRating"),
                    "source": "Apple App Store",
                })
    except (SafeFetchError, json.JSONDecodeError):
        pass

    # 2. Google Play Store public search (package ID match)
    try:
        gp_url = f"https://play.google.com/store/search?q={quote(cleaned)}&c=apps&hl=en&gl=US"
        st, _, body = safe_http_get(gp_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/0.4)"}, max_redirects=2)
        if st == 200:
            text = body.decode("utf-8", errors="replace")
            pkg_ids = list(dict.fromkeys(GPLAY_ID_RE.findall(text)))[:limit]
            for idx, pkg in enumerate(pkg_ids):
                play_link = f"https://play.google.com/store/apps/details?id={pkg}"
                cat_info = _CATALOG_BY_ID.get(pkg.lower())
                if idx < len(apps):
                    apps[idx]["play_package"] = pkg
                    apps[idx]["play_url"] = play_link
                    if cat_info:
                        apps[idx].setdefault("installs", cat_info.get("installs"))
                        apps[idx].setdefault("developer_email", cat_info.get("developer_email"))
                else:
                    apps.append(_format_catalog_entry(cat_info) if cat_info else {
                        "name": pkg,
                        "play_package": pkg,
                        "play_url": play_link,
                        "source": "Google Play Store",
                    })
    except SafeFetchError:
        pass

    # 3. Enrich or fall back to verified 25,000+ Google Play catalog
    for idx, cat in enumerate(catalog_matches):
        if idx < len(apps):
            if not apps[idx].get("play_package"):
                apps[idx]["play_package"] = cat["play_package"]
                apps[idx]["play_url"] = cat["play_url"]
            for field in ("installs", "developer_website", "developer_email"):
                if not apps[idx].get(field) and cat.get(field):
                    apps[idx][field] = cat[field]
        else:
            apps.append(cat)

    return apps[:limit]


def fetch_live_play_app(package_id: str) -> dict | None:
    """Fetch live public Google Play Store listing metadata for any package ID."""
    pkg = package_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.]{3,160}", pkg):
        return None
    play_url = f"https://play.google.com/store/apps/details?id={quote(pkg)}&hl=en&gl=US"
    load_play_catalog()
    cat_entry = _CATALOG_BY_ID.get(pkg.lower())
    base = _format_catalog_entry(cat_entry) if cat_entry else {
        "name": pkg,
        "play_package": pkg,
        "play_url": play_url,
        "developer": "",
        "developer_website": "",
        "developer_email": "",
        "category": "",
        "source": "Google Play Live",
    }
    try:
        st, _, body = safe_http_get(play_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2, max_bytes=1_500_000)
        if st != 200:
            return base if cat_entry else None
        text = body.decode("utf-8", errors="replace")
        title_m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        if not title_m:
            title_m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
        icon_m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        desc_m = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        emails = MAILTO_RE.findall(text)
        if title_m:
            clean_title = html.unescape(re.sub(r"\s*-\s*Apps on Google Play$", "", title_m.group(1))).strip()
            if clean_title:
                base["name"] = clean_title[:140]
        if icon_m:
            base["icon_url"] = icon_m.group(1).strip()
        if desc_m:
            base["description"] = html.unescape(desc_m.group(1)).strip()[:300]
        if emails and not base.get("developer_email"):
            base["developer_email"] = emails[0].lower()
        base["source"] = "Google Play Live"
        base["live_verified"] = True
        return base
    except SafeFetchError:
        return base if cat_entry else None


def search_all_play_store(query: str, limit: int = 20) -> list[dict]:
    """Search across the 25,000+ Play Store catalog AND live Google Play Store for any app."""
    q = query.strip()
    if not q:
        return [_format_catalog_entry(r) for r in search_play_catalog("", limit=limit)]
    # If exact package ID looks valid, inspect live Play Store first
    results: list[dict] = []
    seen_pkgs: set[str] = set()
    if "." in q and " " not in q:
        live = fetch_live_play_app(q)
        if live:
            results.append(live)
            seen_pkgs.add(live["play_package"].lower())

    # Query live Play Store search too so apps outside the 25k dataset are always discoverable
    live_results: list[dict] = []
    try:
        gp_url = f"https://play.google.com/store/search?q={quote(q)}&c=apps&hl=en&gl=US"
        st, _, body = safe_http_get(gp_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2)
        if st == 200:
            pkg_ids = list(dict.fromkeys(GPLAY_ID_RE.findall(body.decode("utf-8", errors="replace"))))
            for pkg in pkg_ids[:10]:
                if pkg.lower() in seen_pkgs:
                    continue
                seen_pkgs.add(pkg.lower())
                live_item = fetch_live_play_app(pkg) if len(live_results) < 6 else None
                live_results.append(live_item or {
                    "name": pkg,
                    "play_package": pkg,
                    "play_url": f"https://play.google.com/store/apps/details?id={pkg}",
                    "source": "Google Play Store Live",
                })
    except SafeFetchError:
        pass

    # Merge exact package match + live search hits + curated 25k catalog
    catalog_results: list[dict] = []
    for r in search_play_catalog(q, limit=limit):
        pkg_l = r["id"].lower()
        if pkg_l not in seen_pkgs:
            seen_pkgs.add(pkg_l)
            catalog_results.append(_format_catalog_entry(r))

    combined = results + live_results + catalog_results
    return combined[:limit]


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
            domain_part = target.split("@", 1)[1]
            term = domain_part.split(".", 1)[0]
        elif "." in target and " " not in target:
            term = target.split(".", 1)[0]
        else:
            term = target

        if len(term) < 2:
            result.warnings.append("Target term too short for App Store search.")
            return result

        apps = lookup_public_app(term, limit=4)
        for app_info in apps:
            app_name = app_info["name"]
            pkg = app_info.get("bundle_id") or app_info.get("play_package") or app_name
            result.entities.append(entity("app", app_name, f"{app_name} ({pkg})", app_info, 0.80))
            result.relationships.append({
                "source": target,
                "target": app_name,
                "type": "associated_app",
                "explanation": f"App Store / Google Play catalog search for '{term}' matched published package '{pkg}'.",
                "confidence": 0.80,
            })
            if app_info.get("developer"):
                dev = str(app_info["developer"]).strip()
                result.entities.append(entity("organization", dev, "App developer / publisher", {"source": app_info.get("source")}, 0.8))
                result.relationships.append({
                    "source": app_name,
                    "target": dev,
                    "type": "published_by",
                    "explanation": "App Store listing identifies this developer/publisher.",
                    "confidence": 0.8,
                })
            if app_info.get("icon_url"):
                icon = app_info["icon_url"]
                result.entities.append(entity("image", icon, f"{app_name} app icon", {"image_url": icon, "app": app_name}, 0.8))
                result.relationships.append({
                    "source": app_name,
                    "target": icon,
                    "type": "uses_icon",
                    "explanation": "Public store listing publishes this application icon.",
                    "confidence": 0.8,
                })
            website = app_info.get("seller_url") or app_info.get("developer_website") or ""
            if website and website.startswith(("http://", "https://")):
                host = (urlsplit(website).hostname or "").lower().removeprefix("www.")
                if host and "." in host and host != target.lower():
                    result.entities.append(entity("domain", host, "App developer website", {"url": website}, 0.82))
                    result.relationships.append({
                        "source": app_name,
                        "target": host,
                        "type": "developer_website",
                        "explanation": "Store listing links to this developer support/homepage domain.",
                        "confidence": 0.82,
                    })

        if apps:
            result.evidence.append(evidence(
                self.module_id,
                "Apple App Store & Google Play Catalog",
                f"https://play.google.com/store/search?q={quote(term)}&c=apps",
                {"search_term": term, "apps_found": len(apps), "catalog_size": len(load_play_catalog()), "apps": apps},
                0.80,
                "third_party_reported",
            ))
        else:
            result.warnings.append(f"No public mobile apps matched '{term}' on Apple App Store or Google Play.")
        return result
