"""GHunt-inspired Google Ecosystem OSINT: Play Games, Public Calendar, Drive/Docs, Digital Asset Links, YouTube & Play Store."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urlsplit

from app.collectors.apps_catalog import IMPORTANT_APPS
from app.collectors.apps_osint import lookup_public_app
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings

DRIVE_ID_RE = re.compile(r"(?:/d/|id=|/folders/)([A-Za-z0-9_-]{18,})")

# Capability truth table for the requested Google-account fields. A GAIA-shaped
# number is an identifier, not an authorization token or a universal Google ID.
GAIA_REQUESTED_FIELDS: tuple[dict[str, str], ...] = (
    {
        "id": "gaia_from_email",
        "label": "GAIA ID behind an email address",
        "status": "unavailable_from_email_or_gaia_alone",
        "reason": "An email address or numeric GAIA-shaped input does not expose or prove the private account mapping.",
    },
    {
        "id": "profile_photos",
        "label": "Profile and cover photo URLs; custom/default flags",
        "status": "credential_gated_partial",
        "reason": "The optional matching-owner OIDC flow returns a profile photo URL; cover-photo/custom-default fields are not exposed by that API and a GAIA number alone is not authorization.",
    },
    {
        "id": "last_profile_edit",
        "label": "Last profile edit timestamp",
        "status": "unavailable",
        "reason": "No supported public source is implemented for this account-internal timestamp.",
    },
    {
        "id": "account_user_types",
        "label": "Account user types",
        "status": "credential_gated_unavailable",
        "reason": "This is not exposed by a public GAIA lookup; no authorized account-owner API flow is implemented.",
    },
    {
        "id": "google_chat_extended_data",
        "label": "Google Chat entity type and customer ID",
        "status": "workspace_admin_gated",
        "reason": "Workspace customer/entity metadata requires an authorized Workspace administrator context and does not resolve from an arbitrary GAIA ID.",
    },
    {
        "id": "google_plus_extended_data",
        "label": "Google+ enterprise-user flag and activated services",
        "status": "unavailable_legacy_private_data",
        "reason": "Google+ was discontinued; private enterprise/service activation state is not a public GAIA lookup capability.",
    },
    {
        "id": "play_games_profile",
        "label": "Owner Play Games display name, player ID, avatar/banner and experience",
        "status": "owner_authorization_partial",
        "reason": "The optional owner flow calls documented Play Games Services players.get(me) after Games-scope consent. It cannot resolve an arbitrary email, GAIA, or supplied player ID and does not return global play history.",
    },
    {
        "id": "maps_review_statistics",
        "label": "Google Maps review statistics",
        "status": "manual_pivot_unverified",
        "reason": "Requires a directly verified public Maps contributor profile URL; ARGUS does not derive that profile by reusing the GAIA number.",
    },
    {
        "id": "public_calendar_events",
        "label": "Public Google Calendar and events",
        "status": "partial_requires_verified_calendar_reference",
        "reason": "The separate email collector can inspect a public ICS feed for an explicitly supplied email and currently records basic metadata/event count, not full event records; a GAIA ID alone does not identify or authorize a calendar.",
    },
    {
        "id": "json_export",
        "label": "JSON export for email, GAIA, Drive and geolocation evidence",
        "status": "partial_investigation_export",
        "reason": "Investigation JSON reports and portability bundles include collected evidence; a per-module filtered export is not implemented.",
    },
)


class _PlaySearchParser(HTMLParser):
    """Extract only app package/title pairs explicitly present in search-result anchors."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._active_package = ""
        self._active_text: list[str] = []
        self.results: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parts = urlsplit(href)
        package = parse_qs(parts.query).get("id", [""])[0]
        if package and re.fullmatch(r"[A-Za-z0-9_.]{3,160}", package):
            self._active_package = package
            self._active_text = []

    def handle_data(self, data: str) -> None:
        if self._active_package:
            self._active_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._active_package:
            title = re.sub(r"\s+", " ", " ".join(self._active_text)).strip()[:140]
            if title:
                self.results.append((self._active_package, title))
            self._active_package = ""
            self._active_text = []


def parse_play_search_results(markup: str, limit: int = 4) -> list[tuple[str, str]]:
    """Parse visible app names only when directly paired with a package link."""
    parser = _PlaySearchParser()
    try:
        parser.feed(markup)
    except Exception:
        return []
    unique: dict[str, str] = {}
    for package, title in parser.results:
        unique.setdefault(package, title)
        if len(unique) >= limit:
            break
    return list(unique.items())


def parse_gaia_shaped_input(text: str) -> str:
    """Accept only an explicit bare GAIA-shaped numeric input, never other ID namespaces."""
    candidate = (text or "").strip()
    return candidate if re.fullmatch(r"\d{18,22}", candidate) else ""


def _record_unverified_gaia_input(
    gaia_id: str,
    oauth_tok: str,
    result: CollectionResult,
    signals: dict,
) -> None:
    """Record a user-supplied GAIA-shaped ID without conflating other Google IDs."""
    if gaia_id:
        signals["gaia_id"] = gaia_id
        signals["gaia_validation"] = "numeric_shape_only_unverified_namespace"
        result.entities.append(entity(
            "gaia",
            gaia_id,
            f"User-supplied Google GAIA-shaped ID ({gaia_id})",
            {
                "gaia_id": gaia_id,
                "identifier_namespace": "google_account_gaia_candidate",
                "verified": False,
                "match_type": "numeric_shape_only",
                "confidence_basis": "User-supplied numeric value passes the expected length check; number format alone does not verify that it is a GAIA ID.",
                "source": "user_input",
            },
            0.60,
        ))
        result.warnings.append(
            "Numeric Google identifiers are distinct namespaces. ARGUS does not infer that this value is a Maps, Blogger, Play Developer, Play Games, or channel ID; no cross-namespace mappings or private account data were claimed."
        )
    if oauth_tok:
        signals["oauth_status"] = "configured_but_not_used_without_explicit_owner_scope"
        result.warnings.append(
            "A Google OAuth token is configured, but this investigation has no verified owner binding/consent scope. Private People or Play Games data was not queried or attached to the target."
        )


class GoogleEcosystemCollector(Collector):
    module_id = "apps.google_ecosystem"
    name = "Google Public Ecosystem, Calendar, Apps & YouTube"
    description = (
        "Checks public Google Calendar ICS feeds, Play Store search results, YouTube, Blogger, Google Sites, and public web signals. Private Google data is not queried without an explicit owner-bound authorization workflow."
    )
    supported_types = ("email", "username", "name")
    reliability = 0.87
    rate_limit_rpm = 25
    source_url = "https://play.google.com/store/games"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        is_email = "@" in target
        handle = target.split("@", 1)[0].strip() if is_email else target.lstrip("@").strip()
        email_domain = target.split("@", 1)[1].lower() if is_email else ""
        is_google_mailbox = email_domain in {"gmail.com", "googlemail.com"}
        oauth_tok = settings.ghunt_oauth_token or settings.google_play_oauth_token

        signals: dict = {
            "target": target,
            "handle": handle,
            "is_google_mailbox": is_google_mailbox,
            "operator_oauth_token_configured_but_inactive": bool(oauth_tok),
            "private_google_data_access_available": False,
            "public_calendar_found": False,
            "youtube_found": False,
            "blogger_found": False,
            "google_sites_found": False,
            "play_store_matches": [],
            "gaming_catalog_highlights": [a["name"] for a in IMPORTANT_APPS if a["is_game"]][:20],
        }

        # The configured OAuth token belongs to an operator account unless an
        # explicit owner-bound workflow proves otherwise. Do not query private
        # endpoints or attach the token owner's records to this target.
        if oauth_tok:
            signals["oauth_status"] = "configured_but_not_used_without_explicit_owner_scope"
            result.warnings.append(
                "Google OAuth is configured, but no verified target-owner binding/consent scope is available in this workflow. Private People and Play Games endpoints were not queried."
            )

        # 2. Honest Google Play Games correlation if no OAuth hit
        if "play_games_player" not in signals:
            note = (
                "This is a generic Google Play Games capability candidate for a Google mailbox, not evidence of an account, gamer ID, or played apps. Private Google data requires a separate owner-bound authorization workflow."
                if is_google_mailbox else
                "This is a generic platform candidate only; it does not establish an account or gameplay. ARGUS checks public Google Calendar, YouTube, Play Store search results, and other public gaming surfaces separately."
            )
            result.entities.append(entity(
                "app",
                "Google Play Games",
                "Google Play Games",
                {
                    "service": "Google Play Games",
                    "play_package": "com.google.android.play.games",
                    "play_url": "https://play.google.com/store/apps/details?id=com.google.android.play.games",
                    "category": "Gaming / Platform",
                    "developer": "Google LLC",
                    "registered": None,
                    "is_game": True,
                    "play_games_oauth_required": True,
                    "email": target.lower() if is_email else "",
                    "matched_by": "generic_platform_candidate",
                    "target_association_verified": False,
                    "account_note": note,
                },
                0.30,
            ))
            result.relationships.append({
                "source": target,
                "target": "Google Play Games",
                "type": "platform_candidate",
                "explanation": note,
                "confidence": 0.30,
            })

        # 3. Public Google Calendar ICS check (GHunt calendar module)
        if is_email:
            cal_url = f"https://calendar.google.com/calendar/ical/{quote(target.lower(), safe='')}/public/basic.ics"
            try:
                st, _, body = safe_http_get(cal_url, max_redirects=2, max_bytes=500_000)
                if st == 200 and b"BEGIN:VCALENDAR" in body:
                    ics_text = body.decode("utf-8", errors="replace")
                    cal_name_m = re.search(r"X-WR-CALNAME:(.+)", ics_text)
                    tz_m = re.search(r"X-WR-TIMEZONE:(.+)", ics_text)
                    ev_count = len(re.findall(r"BEGIN:VEVENT", ics_text))
                    cal_name = cal_name_m.group(1).strip() if cal_name_m else target
                    tz = tz_m.group(1).strip() if tz_m else ""
                    signals["public_calendar_found"] = True
                    signals["public_calendar"] = {"name": cal_name, "timezone": tz, "events_count": ev_count, "url": cal_url}
                    result.entities.append(entity(
                        "social_profile",
                        cal_url,
                        f"Google Calendar ({cal_name})",
                        {"platform": "Google Calendar", "email": target.lower(), "timezone": tz, "events_count": ev_count, "matched_by": "email"},
                        0.95,
                    ))
                    result.relationships.append({
                        "source": target,
                        "target": cal_url,
                        "type": "publishes_calendar",
                        "explanation": f"Public Google Calendar ICS feed exposed ({ev_count} events, timezone '{tz or 'unspecified'}').",
                        "confidence": 0.95,
                    })
                    if tz and "/" in tz:
                        result.entities.append(entity("location", tz, f"Calendar timezone ({tz})", {"source": "google_calendar"}, 0.72))
                        result.relationships.append({"source": cal_url, "target": tz, "type": "declares_timezone", "explanation": "Public Google Calendar declares this timezone.", "confidence": 0.72})
            except SafeFetchError:
                pass

        clean_slug = re.sub(r"[^A-Za-z0-9._-]", "", handle)
        sub_slug = re.sub(r"[^a-z0-9-]", "", handle.lower())

        # 4. YouTube handle check
        if len(clean_slug) >= 3:
            yt_url = f"https://www.youtube.com/@{quote(clean_slug, safe='._-')}"
            try:
                st, _, body = safe_http_get(yt_url, max_redirects=2)
                if st == 200:
                    text = body.decode("utf-8", errors="replace")
                    if "404 not found" not in text.lower() and "og:title" in text.lower():
                        title_m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
                        av_m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
                        yt_title = title_m.group(1).strip() if title_m else f"@{clean_slug}"
                        av = av_m.group(1).strip() if av_m else ""
                        signals["youtube_found"] = True
                        result.entities.append(entity(
                            "social_profile",
                            yt_url,
                            f"YouTube ({yt_title})",
                            {"platform": "YouTube", "handle": clean_slug, "display_name": yt_title, "avatar_url": av, "matched_by": "username"},
                            0.88,
                        ))
                        result.relationships.append({
                            "source": target,
                            "target": yt_url,
                            "type": "has_account_on",
                            "explanation": f"Public YouTube channel @{clean_slug} matched target handle.",
                            "confidence": 0.88,
                        })
                        if av.startswith(("http://", "https://")):
                            result.entities.append(entity("image", av, f"YouTube avatar (@{clean_slug})", {"image_url": av, "platform": "YouTube"}, 0.84))
                            result.relationships.append({"source": yt_url, "target": av, "type": "uses_avatar", "explanation": "YouTube channel avatar.", "confidence": 0.84})
            except SafeFetchError:
                pass

        # 5. Blogger & Google Sites public check
        if len(sub_slug) >= 3:
            for plat_name, g_url, marker, reject in (
                ("Blogger", f"https://{sub_slug}.blogspot.com/", "blogspot", "blog not found"),
                ("Google Sites", f"https://sites.google.com/view/{sub_slug}", "sites.google.com", "404"),
            ):
                try:
                    st, _, body = safe_http_get(g_url, max_redirects=2)
                    if st == 200:
                        txt = body.decode("utf-8", errors="replace").lower()
                        if marker in txt and reject not in txt:
                            if plat_name == "Blogger":
                                signals["blogger_found"] = True
                            else:
                                signals["google_sites_found"] = True
                            result.entities.append(entity("social_profile", g_url, f"{plat_name} ({sub_slug})", {"platform": plat_name, "handle": sub_slug}, 0.8))
                            result.relationships.append({"source": target, "target": g_url, "type": "publishes_site", "explanation": f"Public {plat_name} page exists for '{sub_slug}'.", "confidence": 0.8})
                except SafeFetchError:
                    pass

        # 6. Google Play Store game / developer search for handle or name
        if len(handle) >= 3:
            try:
                gp_url = f"https://play.google.com/store/search?q={quote(handle)}&c=apps&hl=en&gl=US"
                st, _, body = safe_http_get(gp_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2)
                if st == 200:
                    text = body.decode("utf-8", errors="replace")
                    pairs = parse_play_search_results(text, limit=4)
                    # Keep this as a search-result candidate: a handle/email text query does
                    # not establish that the target owns or publishes the returned app.
                    for pkg, app_name in pairs:
                        app_info = {
                            "name": app_name,
                            "play_package": pkg,
                            "play_url": f"https://play.google.com/store/apps/details?id={quote(pkg)}",
                            "store": "Google Play",
                            "source": "Google Play Search",
                            "verified": False,
                            "match_type": "public_search_result",
                            "confidence": 0.35,
                            "confidence_basis": "The app name and package were paired in a public Play Store search result; this does not establish any relationship between the target and publisher.",
                            "provenance": {"method": "public_search_result", "query": handle, "source_url": gp_url},
                            "matched_by": "play_search",
                        }
                        signals["play_store_matches"].append(app_info)
                        result.entities.append(entity("app", app_name, f"{app_name} ({pkg})", app_info, 0.35))
                        result.relationships.append({
                            "source": target,
                            "target": app_name,
                            "type": "returned_by_public_search",
                            "explanation": f"Public Play Store search for '{handle}' returned '{app_name}' ({pkg}); this is not evidence of target ownership or authorship.",
                            "confidence": 0.35,
                        })
            except SafeFetchError:
                pass

        result.evidence.append(evidence(
            self.module_id,
            "Google GHunt Ecosystem & Play Games OSINT",
            "https://play.google.com/store/games",
            signals,
            0.86,
            "third_party_reported",
        ))
        return result


class GoogleSpiderDALCollector(Collector):
    module_id = "google.assetlinks"
    name = "Google Digital Asset Links (SpiderDAL: Domain <-> Android Apps)"
    description = (
        "GHunt SpiderDAL implementation: queries /.well-known/assetlinks.json and Google Digital Asset Links API "
        "to map domains to verified Android Google Play packages and APK signing SHA-256 fingerprints."
    )
    supported_types = ("domain",)
    reliability = 0.95
    rate_limit_rpm = 30
    source_url = "https://digitalassetlinks.googleapis.com/"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        packages: dict[str, dict] = {}
        sources_checked: list[str] = []

        # 1. Direct /.well-known/assetlinks.json
        well_known_url = f"https://{target}/.well-known/assetlinks.json"
        try:
            st, _, body = safe_http_get(well_known_url, {"Accept": "application/json"}, max_redirects=2)
            sources_checked.append(f"assetlinks.json ({st})")
            if st == 200:
                rows = json.loads(body.decode("utf-8", errors="replace"))
                if isinstance(rows, list):
                    for stmt in rows[:40]:
                        tgt = stmt.get("target") or {}
                        pkg = tgt.get("package_name")
                        if pkg:
                            entry = packages.setdefault(pkg, {"package_name": pkg, "sha256_cert_fingerprints": [], "relations": []})
                            entry["relations"].extend(stmt.get("relation") or [])
                            entry["sha256_cert_fingerprints"].extend(tgt.get("sha256_cert_fingerprints") or [])
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 2. Google Digital Asset Links public API
        dal_url = f"https://digitalassetlinks.googleapis.com/v1/statements:list?source.web.site=https://{quote(target)}&relation=delegate_permission/common.handle_all_urls"
        try:
            st, _, body = safe_http_get(dal_url, {"Accept": "application/json"})
            sources_checked.append(f"digitalassetlinks.googleapis.com ({st})")
            if st == 200:
                data = json.loads(body.decode("utf-8", errors="replace"))
                for stmt in (data.get("statements") or [])[:40]:
                    tgt = (stmt.get("target") or {}).get("androidApp") or {}
                    pkg = tgt.get("packageName")
                    if pkg:
                        entry = packages.setdefault(pkg, {"package_name": pkg, "sha256_cert_fingerprints": [], "relations": []})
                        cert_sha = ((tgt.get("certificate") or {}).get("sha256Fingerprint"))
                        if cert_sha:
                            entry["sha256_cert_fingerprints"].append(cert_sha)
                        if stmt.get("relation"):
                            entry["relations"].append(stmt["relation"])
        except (SafeFetchError, json.JSONDecodeError):
            pass

        for pkg, info in packages.items():
            info["sha256_cert_fingerprints"] = sorted(set(info["sha256_cert_fingerprints"]))
            info["relations"] = sorted(set(info["relations"]))
            app_matches = lookup_public_app(pkg, limit=1)
            app_meta = app_matches[0] if app_matches else {}
            app_name = app_meta.get("name") or pkg
            result.entities.append(entity(
                "app",
                app_name,
                f"{app_name} ({pkg})",
                {
                    **app_meta,
                    "service": app_name,
                    "play_package": pkg,
                    "play_url": f"https://play.google.com/store/apps/details?id={pkg}",
                    "android_cert_sha256": info["sha256_cert_fingerprints"],
                    "matched_by": "digital_asset_links",
                },
                0.96,
            ))
            result.relationships.append({
                "source": target,
                "target": app_name,
                "type": "verifies_android_app",
                "explanation": f"Digital Asset Links cryptographically binds '{target}' to Android package '{pkg}'.",
                "confidence": 0.96,
            })
            for fp in info["sha256_cert_fingerprints"][:3]:
                clean_fp = fp.replace(":", "").lower()
                if len(clean_fp) == 64:
                    result.entities.append(entity("hash", clean_fp, f"APK Signing Cert ({pkg})", {"package": pkg, "source": "assetlinks"}, 0.95))
                    result.relationships.append({"source": app_name, "target": clean_fp, "type": "signed_by_cert", "explanation": "Digital Asset Links declares this APK SHA-256 signing certificate.", "confidence": 0.95})

        if packages:
            result.evidence.append(evidence(
                self.module_id,
                "Google Digital Asset Links (SpiderDAL)",
                well_known_url,
                {"domain": target, "sources_checked": sources_checked, "packages": list(packages.values())},
                0.96,
                "directly_observed",
            ))
        else:
            result.warnings.append(f"No Digital Asset Links statements found for '{target}'.")
        return result


class GoogleDrivePublicCollector(Collector):
    module_id = "google.drive"
    name = "Google Drive / Docs public link metadata"
    description = "GHunt Drive-style inspection of public Google Drive, Docs, Sheets, or Slides URLs for document titles and public metadata."
    supported_types = ("url",)
    reliability = 0.88
    rate_limit_rpm = 25
    source_url = "https://drive.google.com/"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        host = (urlsplit(target).hostname or "").lower()
        if host not in {"drive.google.com", "docs.google.com", "sheets.google.com", "slides.google.com"}:
            return result
        id_m = DRIVE_ID_RE.search(target)
        file_id = id_m.group(1) if id_m else ""
        try:
            st, hdrs, body = safe_http_get(target, max_redirects=2, max_bytes=800_000)
            text = body.decode("utf-8", errors="replace")
            title_m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
            title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:180] if title_m else ""
            og_desc_m = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
            desc = og_desc_m.group(1).strip()[:240] if og_desc_m else ""
            is_public = st == 200 and "sign in" not in title.lower() and "accounts.google.com" not in hdrs.get("x-argus-final-url", "").lower()
            meta = {"url": target, "file_id": file_id, "status_code": st, "title": title, "description": desc, "publicly_accessible": is_public}
            result.evidence.append(evidence(self.module_id, "Google Drive / Docs Public Inspector", target, meta, 0.88 if is_public else 0.7, "directly_observed"))
            if not is_public:
                result.warnings.append("Google Drive/Docs URL requires authentication or is restricted; private metadata was not accessed.")
        except SafeFetchError as exc:
            result.warnings.append(f"Could not inspect Google Drive URL: {exc}")
        return result


class GoogleGaiaCollector(Collector):
    module_id = "google.gaia"
    name = "Google Numeric Identifier Validator"
    description = (
        "Accepts a bare 18-22 digit GAIA-shaped input as unverified user data. It does not equate GAIA IDs with Maps, Blogger, Play Developer, Play Games, or channel identifiers and does not access private account data."
    )
    supported_types = ("gaia", "email", "url")
    reliability = 0.60
    rate_limit_rpm = 20
    source_url = ""
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        oauth_tok = settings.ghunt_oauth_token or settings.google_play_oauth_token
        gaia_id = parse_gaia_shaped_input(target)
        signals: dict = {
            "target": target,
            "gaia_id": gaia_id,
            "gaia_id_verified": False,
            "oauth_token_configured_but_inactive": bool(oauth_tok),
            "private_google_data_access_available": False,
            "gaia_alone_can_retrieve_all_requested_fields": False,
            "mapping_status": "not_resolved",
            "private_data_accessed": False,
            "requested_fields": [dict(field) for field in GAIA_REQUESTED_FIELDS],
        }

        if gaia_id:
            _record_unverified_gaia_input(gaia_id, oauth_tok, result, signals)
        elif "@" in target:
            result.warnings.append(
                "ARGUS cannot derive a private Google GAIA ID from an email address. Google People/Play Games data is not queried without a separate verified owner-bound authorization workflow."
            )
        else:
            result.warnings.append(
                "Only a bare 18–22 digit input is accepted as a GAIA-shaped identifier. A Maps, Blogger, Play Developer, Play Games, or channel URL/ID is not interchangeable with GAIA."
            )

        result.evidence.append(evidence(
            self.module_id,
            "Google account data capability report",
            "",
            signals,
            0.0,
            "capability_report",
            source_reliability=0.0,
            observation_tier="availability_status",
        ))
        return result
