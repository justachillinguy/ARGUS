"""Advanced URL, defanged reference, redirect-parameter, and platform-identifier extraction."""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from app.collectors.safe_http import SafeFetchError, resolve_public, safe_http_get

STANDARD_URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]{}]+", re.I)
DEFANGED_URL_RE = re.compile(
    r"(?:hxxps?|hXXps?|fxp|http\[[:\]]*|https\[[:\]]*)://[^\s\"'<>()]+|"
    r"(?:[A-Za-z0-9-]+\[\.\])+[A-Za-z]{2,24}(?:/[^\s\"'<>()]*)?",
    re.I,
)
BARE_DOMAIN_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9@._-])(?:[a-zA-Z0-9-]{1,63}\.)+(?:com|org|net|io|dev|app|edu|gov|co|me|ai|gg|tv|sh|ch|uk|de|fr|ru|jp|br|pt)(?:/[^\s\"'<>()]*)?",
    re.I,
)
REDIRECT_PARAM_KEYS = frozenset({"url", "u", "uddg", "redirect", "redirect_url", "redirect_uri", "next", "target", "dest", "destination", "return", "return_to", "goto"})


def refang_url(raw: str) -> tuple[str, bool]:
    cleaned = raw.strip().rstrip(".,;:")
    was_defanged = False
    replacements = (
        (re.compile(r"^hxxps://", re.I), "https://"),
        (re.compile(r"^hxxp://", re.I), "http://"),
        (re.compile(r"\[[:\]]+"), ":"),
        (re.compile(r"\[\.\]|\(\.\)|\{\.\}"), "."),
        (re.compile(r"\[at\]", re.I), "@"),
        (re.compile(r"\\/"), "/"),
    )
    for pat, rep in replacements:
        nxt = pat.sub(rep, cleaned)
        if nxt != cleaned:
            was_defanged = True
            cleaned = nxt
    if not cleaned.lower().startswith(("http://", "https://")) and "." in cleaned:
        cleaned = "https://" + cleaned
    return cleaned, was_defanged


def _apex_domain(host: str) -> str:
    parts = [p for p in host.lower().rstrip(".").split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    if len(parts[-1]) == 2 and parts[-2] in {"co", "com", "org", "net", "gov", "edu", "ac"} and len(parts) >= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _classify_platform_identifier(url: str, host: str, path: str, query_dict: dict[str, list[str]]) -> dict[str, str]:
    h = host.lower().removeprefix("www.")
    if h == "play.google.com" and "/store/apps/details" in path and query_dict.get("id"):
        return {"platform": "Google Play Store", "identifier_type": "play_package", "identifier": query_dict["id"][0]}
    if h == "apps.apple.com":
        m = re.search(r"/id(\d+)", path)
        if m:
            return {"platform": "Apple App Store", "identifier_type": "app_store_id", "identifier": m.group(1)}
    if h == "github.com":
        segs = [s for s in path.split("/") if s]
        if len(segs) >= 2:
            return {"platform": "GitHub", "identifier_type": "github_repo", "identifier": f"{segs[0]}/{segs[1]}"}
        if len(segs) == 1:
            return {"platform": "GitHub", "identifier_type": "github_user", "identifier": segs[0]}
    if h in {"youtube.com", "m.youtube.com"}:
        segs = [s for s in path.split("/") if s]
        if segs and segs[0].startswith("@"):
            return {"platform": "YouTube", "identifier_type": "youtube_handle", "identifier": segs[0]}
        if len(segs) >= 2 and segs[0] == "channel":
            return {"platform": "YouTube", "identifier_type": "youtube_channel", "identifier": segs[1]}
    if h in {"x.com", "twitter.com"}:
        segs = [s for s in path.split("/") if s]
        if segs and segs[0] not in {"intent", "share", "search", "i"}:
            return {"platform": "X", "identifier_type": "x_handle", "identifier": segs[0].lstrip("@")}
    if h == "t.me":
        segs = [s for s in path.split("/") if s]
        if segs:
            return {"platform": "Telegram", "identifier_type": "telegram_handle", "identifier": segs[0]}
    if h in {"discord.gg", "discord.com"}:
        segs = [s for s in path.split("/") if s]
        if segs:
            return {"platform": "Discord", "identifier_type": "discord_invite", "identifier": segs[-1]}
    if h == "steamcommunity.com":
        segs = [s for s in path.split("/") if s]
        if len(segs) >= 2:
            return {"platform": "Steam", "identifier_type": f"steam_{segs[0]}", "identifier": segs[1]}
    return {"platform": h, "identifier_type": "web_path", "identifier": path or "/"}


def _is_public_hostname(host: str) -> bool:
    if not host or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid")):
        return False
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        return ip.is_global
    except ValueError:
        return "." in host


def extract_urls_and_references(text: str, *, decoded_texts: list[str] | None = None) -> list[dict[str, Any]]:
    """Extract standard, defanged, obfuscated, bare, and redirect-nested URL references."""
    sources: list[tuple[str, str]] = [("raw_content", text)]
    for idx, dtxt in enumerate(decoded_texts or []):
        sources.append((f"decoded_layer_{idx + 1}", dtxt))

    found: dict[str, dict[str, Any]] = {}

    def record_url(raw_token: str, origin: str, kind: str) -> None:
        normalized, was_defanged = refang_url(raw_token)
        if was_defanged:
            kind = "defanged_url"
        try:
            parts = urlsplit(normalized)
        except ValueError:
            return
        host = (parts.hostname or "").lower().strip("[]").rstrip(".")
        if not host or "." not in host:
            return
        if parts.username or parts.password:
            return
        if parts.port and parts.port not in {80, 443}:
            return
        qdict = parse_qs(parts.query)
        plat_info = _classify_platform_identifier(normalized, host, parts.path, qdict)
        apex = _apex_domain(host)
        sub = host if host != apex else ""
        safe_public = _is_public_hostname(host)

        existing = found.get(normalized)
        if not existing:
            found[normalized] = {
                "raw_reference": raw_token[:300],
                "normalized_url": normalized,
                "scheme": parts.scheme.lower(),
                "domain": apex,
                "hostname": host,
                "subdomain": sub,
                "path": parts.path or "/",
                "query_params": {k: v[:3] for k, v in qdict.items()},
                "is_defanged": was_defanged,
                "extraction_kind": kind,
                "origin": origin,
                "safe_public_host": safe_public,
                "platform": plat_info["platform"],
                "platform_identifier_type": plat_info["identifier_type"],
                "platform_identifier": plat_info["identifier"],
                "redirect_targets": [],
            }
        # Inspect redirect parameters
        for qk, qvals in qdict.items():
            if qk.lower() in REDIRECT_PARAM_KEYS:
                for qv in qvals[:2]:
                    nested = unquote(qv).strip()
                    if nested.lower().startswith(("http://", "https://", "hxxp://", "hxxps://")):
                        nested_norm, _ = refang_url(nested)
                        if nested_norm not in found[normalized]["redirect_targets"]:
                            found[normalized]["redirect_targets"].append(nested_norm)
                        record_url(nested_norm, origin, "redirect_query_param")

    for origin, blob in sources:
        unescaped = blob.replace("\\/", "/")
        for m in STANDARD_URL_RE.finditer(unescaped):
            record_url(m.group(0), origin, "standard_url")
        for m in DEFANGED_URL_RE.finditer(unescaped):
            record_url(m.group(0), origin, "defanged_url")
        for m in BARE_DOMAIN_PATH_RE.finditer(unescaped):
            tok = m.group(0)
            if not any(tok in u for u in found):
                record_url(tok, origin, "bare_domain_reference")

    return list(found.values())[:100]


def safely_enrich_url_reference(url: str) -> dict[str, Any]:
    """Explicitly opt-in safe DNS/redirect-chain inspection using ARGUS pinned-IP HTTP client."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().strip("[]")
    if not _is_public_hostname(host):
        return {"url": url, "status": "blocked_non_public", "error": "Private or non-public host refused."}
    out: dict[str, Any] = {"url": url, "hostname": host, "resolved_ips": [], "redirect_chain": [], "status_code": None}
    try:
        out["resolved_ips"] = resolve_public(host)
    except SafeFetchError as exc:
        out["dns_error"] = str(exc)
        return out
    try:
        st, hdrs, _ = safe_http_get(url, {"Accept": "text/html,application/json"}, max_redirects=3, max_bytes=250_000)
        out["status_code"] = st
        out["final_url"] = hdrs.get("x-argus-final-url", url)
        out["server"] = hdrs.get("server", "")
        out["content_type"] = hdrs.get("content-type", "")
    except SafeFetchError as exc:
        out["http_error"] = str(exc)
    return out
