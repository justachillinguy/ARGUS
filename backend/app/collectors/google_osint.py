"""GHunt-inspired Google Ecosystem OSINT: Play Games, Public Calendar, Drive/Docs, Digital Asset Links, YouTube & Play Store."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit

from app.collectors.apps_catalog import IMPORTANT_APPS
from app.collectors.apps_osint import fetch_live_play_app, lookup_public_app, search_all_play_store
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings

GPLAY_DEV_APP_RE = re.compile(r"/store/apps/details\?id=([A-Za-z0-9_.]+)")
DRIVE_ID_RE = re.compile(r"(?:/d/|id=|/folders/)([A-Za-z0-9_-]{18,})")
GAIA_NUM_RE = re.compile(r"\b(\d{18,22})\b")
BLOGGER_GAIA_RE = re.compile(r"blogger\.com/profile/(\d{18,22})")
MAPS_GAIA_RE = re.compile(r"google\.com/maps/contrib/(\d{18,22})")


def extract_gaia_id_from_text(text: str) -> str:
    for pat in (BLOGGER_GAIA_RE, MAPS_GAIA_RE, GAIA_NUM_RE):
        m = pat.search(text or "")
        if m:
            return m.group(1)
    return ""


def _correlate_gaia_and_play_profile(
    target: str,
    gaia_id: str,
    oauth_tok: str,
    result: CollectionResult,
    signals: dict,
) -> None:
    """Correlate a discovered or provided Google GAIA ID with Maps Contributor, Blogger, Play Games Profile & Apps."""
    if gaia_id:
        signals["gaia_id"] = gaia_id
        maps_url = f"https://www.google.com/maps/contrib/{gaia_id}"
        blogger_url = f"https://www.blogger.com/profile/{gaia_id}"
        play_dev_url = f"https://play.google.com/store/apps/dev?id={gaia_id}"
        result.entities.append(entity(
            "gaia",
            gaia_id,
            f"Google GAIA ID ({gaia_id})",
            {
                "gaia_id": gaia_id,
                "maps_contrib_url": maps_url,
                "blogger_profile_url": blogger_url,
                "play_dev_url": play_dev_url,
                "source": "google_gaia",
            },
            0.96,
        ))
        if target != gaia_id:
            result.relationships.append({
                "source": target,
                "target": gaia_id,
                "type": "has_gaia_id",
                "explanation": f"Resolved Google Account numeric GAIA ID {gaia_id}.",
                "confidence": 0.96,
            })

        # 1. Google Maps Contributor profile (public by GAIA ID)
        try:
            mst, _, mbody = safe_http_get(maps_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2)
            if mst == 200:
                mtxt = mbody.decode("utf-8", errors="replace")
                mtitle = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', mtxt, re.I)
                mimg = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', mtxt, re.I)
                if mtitle and "google maps" not in mtitle.group(1).lower():
                    cname = mtitle.group(1).replace("Contributions by ", "").strip()[:120]
                    signals["maps_contributor"] = {"name": cname, "url": maps_url}
                    result.entities.append(entity("social_profile", maps_url, f"Google Maps Contributor ({cname})", {"platform": "Google Maps", "gaia_id": gaia_id, "avatar_url": mimg.group(1).strip() if mimg else ""}, 0.92))
                    result.relationships.append({"source": gaia_id, "target": maps_url, "type": "maps_contributor_profile", "explanation": "GAIA ID maps directly to this public Google Maps Contributor profile.", "confidence": 0.92})
                    result.entities.append(entity("person", cname, f"{cname} (Google Maps)", {"source": "google_maps", "gaia_id": gaia_id}, 0.88))
                    result.relationships.append({"source": maps_url, "target": cname, "type": "possible_name", "explanation": "Public Google Maps profile displays this contributor name.", "confidence": 0.88})
        except SafeFetchError:
            pass

        # 2. Blogger profile (public by GAIA ID)
        try:
            bst, _, bbody = safe_http_get(blogger_url, max_redirects=2)
            if bst == 200:
                btxt = bbody.decode("utf-8", errors="replace")
                if "profile not available" not in btxt.lower():
                    bname_m = re.search(r"<h1[^>]*>(.*?)</h1>", btxt, re.I | re.S)
                    bname = re.sub(r"<[^>]+>", "", bname_m.group(1)).strip()[:120] if bname_m else f"Blogger ({gaia_id})"
                    signals["blogger_profile"] = {"name": bname, "url": blogger_url}
                    result.entities.append(entity("social_profile", blogger_url, f"Blogger Profile ({bname})", {"platform": "Blogger", "gaia_id": gaia_id}, 0.90))
                    result.relationships.append({"source": gaia_id, "target": blogger_url, "type": "blogger_profile", "explanation": "GAIA ID resolves to this public Blogger user profile.", "confidence": 0.90})
        except SafeFetchError:
            pass

        # 3. Google Play Store Developer ID page (all published apps linked to numeric ID)
        try:
            pst, _, pbody = safe_http_get(play_dev_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/2.0)"}, max_redirects=2)
            if pst == 200:
                pkgs = list(dict.fromkeys(GPLAY_DEV_APP_RE.findall(pbody.decode("utf-8", errors="replace"))))[:25]
                for pkg in pkgs:
                    app_info = fetch_live_play_app(pkg) or {"name": pkg, "play_package": pkg, "play_url": f"https://play.google.com/store/apps/details?id={pkg}", "source": "Google Play Developer"}
                    signals.setdefault("gaia_play_apps", []).append(app_info)
                    app_name = app_info.get("name") or pkg
                    result.entities.append(entity("app", app_name, f"{app_name} ({pkg})", {**app_info, "gaia_id": gaia_id, "matched_by": "gaia_play_dev"}, 0.92))
                    result.relationships.append({"source": gaia_id, "target": app_name, "type": "publishes_app", "explanation": f"Google Play Developer ID {gaia_id} publishes package '{pkg}'.", "confidence": 0.92})
        except SafeFetchError:
            pass

    # 4. Authorized Google Play Games user profile & played apps list (requires explicit user OAuth)
    if oauth_tok:
        try:
            played_st, _, played_body = safe_http_get(
                "https://games.googleapis.com/games/v1/players/me/applications/played",
                {"Authorization": f"Bearer {oauth_tok}", "Accept": "application/json"},
            )
            if played_st == 200:
                played_items = json.loads(played_body.decode("utf-8", errors="replace")).get("items") or []
                for gitem in played_items[:30]:
                    app_title = str(gitem.get("displayName") or gitem.get("applicationId") or "").strip()
                    pkg_hint = str(gitem.get("packageName") or "")
                    if not app_title:
                        continue
                    cat_matches = search_all_play_store(pkg_hint or app_title, limit=1)
                    enriched = cat_matches[0] if cat_matches else {}
                    final_name = enriched.get("name") or app_title
                    signals.setdefault("play_games_played_apps", []).append({
                        "name": final_name,
                        "application_id": gitem.get("applicationId"),
                        "play_package": enriched.get("play_package") or pkg_hint,
                        "play_url": enriched.get("play_url") or "",
                        "last_played": gitem.get("lastPlayedTimeMillis"),
                        "is_game": True,
                    })
                    result.entities.append(entity(
                        "app",
                        final_name,
                        final_name,
                        {
                            **enriched,
                            "service": final_name,
                            "application_id": gitem.get("applicationId"),
                            "play_package": enriched.get("play_package") or pkg_hint,
                            "is_game": True,
                            "registered": True,
                            "gaia_id": gaia_id,
                            "matched_by": "google_play_games_oauth",
                        },
                        0.96,
                    ))
                    src_node = gaia_id or target
                    result.relationships.append({
                        "source": src_node,
                        "target": final_name,
                        "type": "plays_app",
                        "explanation": "Authorized Google Play Games profile reports this played application.",
                        "confidence": 0.96,
                    })
        except (SafeFetchError, json.JSONDecodeError):
            pass


class GoogleEcosystemCollector(Collector):
    module_id = "apps.google_ecosystem"
    name = "Google GHunt-style Ecosystem, Play Games, Calendar & YouTube"
    description = (
        "Checks public Google Calendar ICS feeds, Play Store developer/game listings, YouTube, Blogger, "
        "Google Sites, Gmail/Workspace signals, and optional user-authorized Google OAuth / GHunt Play Games & People endpoints."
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
            "play_games_oauth_configured": bool(oauth_tok),
            "public_calendar_found": False,
            "youtube_found": False,
            "blogger_found": False,
            "google_sites_found": False,
            "play_store_matches": [],
            "gaming_catalog_highlights": [a["name"] for a in IMPORTANT_APPS if a["is_game"]][:20],
        }

        # 1. Optional authorized Google Play Games & People OAuth lookup (user consent only)
        if oauth_tok and is_email:
            try:
                st, _, body = safe_http_get(
                    "https://games.googleapis.com/games/v1/players/me",
                    {"Authorization": f"Bearer {oauth_tok}", "Accept": "application/json"},
                )
                if st == 200:
                    pdata = json.loads(body.decode("utf-8", errors="replace"))
                    gamer_tag = pdata.get("displayName") or pdata.get("playerId")
                    if gamer_tag:
                        signals["play_games_player"] = {
                            "player_id": pdata.get("playerId"),
                            "display_name": gamer_tag,
                            "title": pdata.get("title"),
                        }
                        result.entities.append(entity(
                            "app",
                            "Google Play Games",
                            f"Google Play Games ({gamer_tag})",
                            {
                                "service": "Google Play Games",
                                "play_package": "com.google.android.play.games",
                                "play_url": "https://play.google.com/store/apps/details?id=com.google.android.play.games",
                                "category": "Gaming / Platform",
                                "developer": "Google LLC",
                                "registered": True,
                                "is_game": True,
                                "gamer_tag": gamer_tag,
                                "email": target.lower(),
                                "matched_by": "google_oauth",
                            },
                            0.97,
                        ))
                        result.entities.append(entity("username", str(gamer_tag), f"Play Games Gamer Tag ({gamer_tag})", {"source": "google_play_games"}, 0.95))
            except (SafeFetchError, json.JSONDecodeError):
                pass

            # Optional Google People lookup when explicit GHunt OAuth token is provided
            try:
                pst, _, pbody = safe_http_get(
                    f"https://people.googleapis.com/v1/people:searchContacts?query={quote(target)}&readMask=names,emailAddresses,photos,metadata",
                    {"Authorization": f"Bearer {oauth_tok}", "Accept": "application/json"},
                )
                if pst == 200:
                    ppl = json.loads(pbody.decode("utf-8", errors="replace")).get("results") or []
                    for row in ppl[:3]:
                        person = row.get("person") or {}
                        res_name = ((person.get("names") or [{}])[0]).get("displayName")
                        gaia_res = person.get("resourceName")
                        discovered_gaia = extract_gaia_id_from_text(str(gaia_res or ""))
                        if not discovered_gaia:
                            for src in ((person.get("metadata") or {}).get("sources") or []):
                                discovered_gaia = extract_gaia_id_from_text(str(src.get("id") or ""))
                                if discovered_gaia:
                                    break
                        if gaia_res:
                            signals["gaia_resource"] = gaia_res
                        if discovered_gaia:
                            _correlate_gaia_and_play_profile(target, discovered_gaia, oauth_tok, result, signals)
                        if res_name:
                            result.entities.append(entity("person", res_name, f"{res_name} (Google Profile)", {"source": "google_oauth", "gaia_resource": gaia_res, "gaia_id": discovered_gaia}, 0.93))
                            result.relationships.append({"source": target, "target": res_name, "type": "google_profile_name", "explanation": "Authorized Google People API returned this display name.", "confidence": 0.93})
            except (SafeFetchError, json.JSONDecodeError):
                pass
            if "gaia_id" not in signals:
                _correlate_gaia_and_play_profile(target, "", oauth_tok, result, signals)

        # 2. Honest Google Play Games correlation if no OAuth hit
        if "play_games_player" not in signals:
            note = (
                "Google mailbox (@gmail/@googlemail) detected; Google Play Games Gamer ID, Gaia People profile, and game library require "
                "user-authorized Google OAuth / GHunt token or Google Takeout JSON. Public Calendar, YouTube, and Play Store apps are checked automatically."
                if is_google_mailbox else
                "Google Play Games Gamer ID and Gaia lookup by arbitrary email/handle require user-authorized Google OAuth; "
                "ARGUS cross-checks public Google Calendar, YouTube, Play Store developer/game listings, and major gaming networks."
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
                    "matched_by": "email_domain_signal" if is_google_mailbox else "platform_check",
                    "account_note": note,
                },
                0.78 if is_google_mailbox else 0.60,
            ))
            result.relationships.append({
                "source": target,
                "target": "Google Play Games",
                "type": "ecosystem_correlation",
                "explanation": note,
                "confidence": 0.78 if is_google_mailbox else 0.60,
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
                    pkg_ids = list(dict.fromkeys(GPLAY_DEV_APP_RE.findall(text)))[:4]
                    for pkg in pkg_ids:
                        matches = lookup_public_app(pkg, limit=1)
                        app_info = matches[0] if matches else {"name": pkg, "play_package": pkg, "play_url": f"https://play.google.com/store/apps/details?id={pkg}", "source": "Google Play Store"}
                        signals["play_store_matches"].append(app_info)
                        app_name = app_info.get("name") or pkg
                        result.entities.append(entity("app", app_name, f"{app_name} ({pkg})", {**app_info, "matched_by": "play_search"}, 0.72))
                        result.relationships.append({
                            "source": target,
                            "target": app_name,
                            "type": "associated_app",
                            "explanation": f"Google Play Store search for '{handle}' matched published package '{pkg}'.",
                            "confidence": 0.72,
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
    name = "Google GAIA ID -> Play User Profile & Apps Correlator"
    description = (
        "Resolves or takes a Google GAIA ID (18-22 digits, Maps/Blogger URL, or authorized People API), "
        "correlates Google Maps Contributor, Blogger profile, Play Developer published apps, and user-authorized Google Play Games played apps."
    )
    supported_types = ("gaia", "email", "url")
    reliability = 0.90
    rate_limit_rpm = 20
    source_url = "https://www.google.com/maps/contrib/"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        oauth_tok = settings.ghunt_oauth_token or settings.google_play_oauth_token
        gaia_id = extract_gaia_id_from_text(target)
        signals: dict = {"target": target, "gaia_id": gaia_id, "oauth_configured": bool(oauth_tok)}

        if not gaia_id and "@" in target and oauth_tok:
            try:
                pst, _, pbody = safe_http_get(
                    f"https://people.googleapis.com/v1/people:searchContacts?query={quote(target)}&readMask=names,emailAddresses,photos,metadata",
                    {"Authorization": f"Bearer {oauth_tok}", "Accept": "application/json"},
                )
                if pst == 200:
                    for row in (json.loads(pbody.decode("utf-8", errors="replace")).get("results") or [])[:3]:
                        person = row.get("person") or {}
                        gaia_id = extract_gaia_id_from_text(str(person.get("resourceName") or ""))
                        if gaia_id:
                            break
            except (SafeFetchError, json.JSONDecodeError):
                pass

        if gaia_id:
            if oauth_tok:
                # Optional People lookup by GAIA ID when OAuth token is present
                try:
                    pst, _, pbody = safe_http_get(
                        f"https://people.googleapis.com/v1/people/{gaia_id}?personFields=names,emailAddresses,photos,urls,metadata",
                        {"Authorization": f"Bearer {oauth_tok}", "Accept": "application/json"},
                    )
                    if pst == 200:
                        person = json.loads(pbody.decode("utf-8", errors="replace"))
                        pname = ((person.get("names") or [{}])[0]).get("displayName")
                        if pname:
                            signals["people_display_name"] = pname
                            result.entities.append(entity("person", pname, f"{pname} (GAIA {gaia_id})", {"gaia_id": gaia_id, "source": "google_people_oauth"}, 0.95))
                            result.relationships.append({"source": gaia_id, "target": pname, "type": "google_profile_name", "explanation": "Authorized Google People API returned this name for the GAIA ID.", "confidence": 0.95})
                except (SafeFetchError, json.JSONDecodeError):
                    pass
            _correlate_gaia_and_play_profile(target, gaia_id, oauth_tok, result, signals)
        elif "@" in target:
            result.warnings.append(
                "Converting an arbitrary email address to a private Google GAIA ID and reading private Google Play app/game history "
                "requires explicit user OAuth consent (GHUNT_OAUTH_TOKEN / GOOGLE_PLAY_OAUTH_TOKEN) or a supplied 21-digit GAIA ID."
            )

        if gaia_id or signals.get("play_games_played_apps"):
            result.evidence.append(evidence(
                self.module_id,
                "Google GAIA ID & Play Profile Correlator",
                f"https://www.google.com/maps/contrib/{gaia_id}" if gaia_id else "https://play.google.com/store/games",
                signals,
                0.92 if gaia_id else 0.85,
                "directly_observed",
            ))
        return result
