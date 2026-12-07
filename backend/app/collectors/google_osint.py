"""Google Play Games, Google ecosystem, and major gaming platform OSINT collector."""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from app.collectors.apps_catalog import IMPORTANT_APPS
from app.collectors.apps_osint import lookup_public_app
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings

GPLAY_DEV_APP_RE = re.compile(r"/store/apps/details\?id=([A-Za-z0-9_.]+)")


class GoogleEcosystemCollector(Collector):
    module_id = "apps.google_ecosystem"
    name = "Google Play Games, Google Ecosystem & Gaming Apps"
    description = (
        "Correlates Google Play Games, Play Store developer/game listings, YouTube, Blogger, "
        "Google Sites, Gmail/Workspace signals, and major gaming apps."
    )
    supported_types = ("email", "username", "name")
    reliability = 0.85
    rate_limit_rpm = 25
    source_url = "https://play.google.com/store/games"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        is_email = "@" in target
        handle = target.split("@", 1)[0].strip() if is_email else target.lstrip("@").strip()
        email_domain = target.split("@", 1)[1].lower() if is_email else ""
        is_google_mailbox = email_domain in {"gmail.com", "googlemail.com"}

        signals: dict = {
            "target": target,
            "handle": handle,
            "is_google_mailbox": is_google_mailbox,
            "play_games_oauth_configured": bool(settings.google_play_oauth_token),
            "youtube_found": False,
            "blogger_found": False,
            "google_sites_found": False,
            "play_store_matches": [],
            "gaming_catalog_highlights": [a["name"] for a in IMPORTANT_APPS if a["is_game"]][:20],
        }

        # 1. Optional authorized Google Play Games OAuth player lookup (first-party consent only)
        if settings.google_play_oauth_token and is_email:
            try:
                st, _, body = safe_http_get(
                    "https://games.googleapis.com/games/v1/players/me",
                    {"Authorization": f"Bearer {settings.google_play_oauth_token}", "Accept": "application/json"},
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

        # 2. Honest Google Play Games correlation if no OAuth hit
        if "play_games_player" not in signals:
            note = (
                "Google mailbox (@gmail/@googlemail) detected; Google Play Games profile & game library require "
                "Google OAuth or Google Takeout JSON, while public gamer handles, YouTube, and Play Store apps are checked below."
                if is_google_mailbox else
                "Google Play Games Gamer ID lookup by arbitrary email/handle is gated by Google OAuth; "
                "ARGUS cross-checks public YouTube, Play Store developer/game listings, and major gaming networks."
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

        clean_slug = re.sub(r"[^A-Za-z0-9._-]", "", handle)
        sub_slug = re.sub(r"[^a-z0-9-]", "", handle.lower())

        # 3. YouTube handle check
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

        # 4. Blogger & Google Sites public check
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

        # 5. Google Play Store game / developer search for handle or name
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
            "Google Play Games & Ecosystem OSINT",
            "https://play.google.com/store/games",
            signals,
            0.85,
            "third_party_reported",
        ))
        return result
