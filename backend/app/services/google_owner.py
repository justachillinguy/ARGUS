"""Owner-authorized Google OAuth primitives and privacy-minimized collection helpers."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

from cryptography.fernet import Fernet, InvalidToken

from app.collectors.base import CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_post_form
from app.core.config import settings
from app.models import GoogleOAuthConnection

OAUTH_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
OIDC_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
OAUTH_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALENDAR_API = "https://www.googleapis.com/calendar/v3"
PLAY_GAMES_API = "https://games.googleapis.com/games/v1"
OIDC_OWNER_SCOPES = ("openid", "email", "profile")
CALENDAR_READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
PLAY_GAMES_SCOPE = "https://www.googleapis.com/auth/games"
WORKSPACE_CUSTOMER_SCOPE = "https://www.googleapis.com/auth/admin.directory.customer.readonly"
GOOGLE_OWNER_SCOPES = OIDC_OWNER_SCOPES
DIRECTORY_CUSTOMERS_API = "https://admin.googleapis.com/admin/directory/v1"


class GoogleOwnerError(ValueError):
    pass


class GoogleOwnerPersistAdapter:
    module_id = "google.owner_oauth"
    name = "Owner-authorized Google profile and Calendar"
    reliability = 0.99
    cache_ttl_seconds = 300


def oauth_configured() -> bool:
    return settings.google_owner_oauth_ready


def _fernet() -> Fernet:
    key = settings.google_oauth_token_encryption_key.strip().encode()
    if not key:
        raise GoogleOwnerError("GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key)
    except (ValueError, TypeError) as exc:
        raise GoogleOwnerError("GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode() if value else ""


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError, TypeError) as exc:
        raise GoogleOwnerError("Stored Google credential could not be decrypted; reconnect the account") from exc


def state_digest(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def create_pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorization_url(state: str, challenge: str, scopes: tuple[str, ...] = ()) -> str:
    granted_scope_request = tuple(dict.fromkeys((*OIDC_OWNER_SCOPES, *scopes)))
    params = {
        "client_id": settings.google_oauth_client_id,
        "redirect_uri": settings.google_oauth_redirect_uri,
        "response_type": "code",
        "scope": " ".join(granted_scope_request),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    return OAUTH_AUTHORIZE_URL + "?" + urlencode(params)


def _json_response(status: int, body: bytes, context: str) -> dict:
    if status < 200 or status >= 300:
        raise GoogleOwnerError(f"Google {context} returned HTTP {status}")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GoogleOwnerError(f"Google {context} returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise GoogleOwnerError(f"Google {context} returned an unexpected response")
    return payload


def exchange_authorization_code(code: str, verifier: str) -> dict:
    status, _, body = safe_http_post_form(OAUTH_TOKEN_URL, {
        "code": code,
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret,
        "redirect_uri": settings.google_oauth_redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }, max_bytes=128_000, allowed_hosts=("oauth2.googleapis.com",))
    return _json_response(status, body, "OAuth token exchange")


def fetch_userinfo(access_token: str) -> dict:
    status, _, body = safe_http_get(
        OIDC_USERINFO_URL,
        {"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        max_bytes=128_000,
    )
    return _json_response(status, body, "OpenID Connect userinfo")


def refresh_access_token(connection: GoogleOAuthConnection) -> str:
    expires_at = connection.access_token_expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at and expires_at > datetime.now(timezone.utc) + timedelta(seconds=60):
        return decrypt_secret(connection.encrypted_access_token)
    refresh_token = decrypt_secret(connection.encrypted_refresh_token)
    if not refresh_token:
        raise GoogleOwnerError("Google authorization expired; reconnect the owner account")
    status, _, body = safe_http_post_form(OAUTH_TOKEN_URL, {
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }, max_bytes=128_000, allowed_hosts=("oauth2.googleapis.com",))
    payload = _json_response(status, body, "OAuth token refresh")
    access_token = str(payload.get("access_token") or "")
    if not access_token:
        raise GoogleOwnerError("Google token refresh did not return an access token")
    connection.encrypted_access_token = encrypt_secret(access_token)
    connection.access_token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(payload.get("expires_in") or 3600))
    if payload.get("refresh_token"):
        connection.encrypted_refresh_token = encrypt_secret(str(payload["refresh_token"]))
    return access_token


def fetch_owner_profile(access_token: str) -> dict:
    """Retrieve the connected owner's OIDC profile only (never a supplied target)."""
    profile = fetch_userinfo(access_token)
    if not profile.get("sub") or not profile.get("email") or profile.get("email_verified") is not True:
        raise GoogleOwnerError("Google did not return a verified owner subject and email")
    return {
        "google_subject": str(profile["sub"]),
        "email": str(profile["email"]).lower(),
        "display_name": str(profile.get("name") or "")[:255],
        "profile_photo_url": str(profile.get("picture") or "")[:2000],
        "profile_photo_custom_status": "not_exposed_by_oidc_userinfo",
        "cover_photo_url": "",
        "cover_photo_status": "not_exposed_by_oidc_userinfo",
        "last_profile_edit_at": None,
        "account_user_types": None,
        "source": "Google OpenID Connect userinfo",
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }


def _google_get_json(url: str, access_token: str, context: str, max_bytes: int = 1_000_000) -> dict:
    status, _, body = safe_http_get(
        url,
        {"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        max_bytes=max_bytes,
    )
    return _json_response(status, body, context)


def fetch_play_games_owner_profile(access_token: str) -> dict:
    """Call the documented Play Games Services `players.get(me)` for the consenting owner."""
    player = _google_get_json(f"{PLAY_GAMES_API}/players/me", access_token, "Play Games player profile", 256_000)
    player_id = str(player.get("playerId") or "")
    if not player_id:
        raise GoogleOwnerError("Play Games API did not return an owner player ID")
    experience = player.get("experienceInfo") or {}
    return {
        "player_id": player_id,
        "game_player_id": str(player.get("gamePlayerId") or "")[:255],
        "original_player_id": str(player.get("originalPlayerId") or "")[:255],
        "id_namespace": "google_play_games_player_id",
        "display_name": str(player.get("displayName") or "")[:255],
        "name": {
            "given_name": str((player.get("name") or {}).get("givenName") or "")[:120],
            "family_name": str((player.get("name") or {}).get("familyName") or "")[:120],
        },
        "avatar_url": str(player.get("avatarImageUrl") or "")[:2000],
        "banner_landscape_url": str(player.get("bannerUrlLandscape") or "")[:2000],
        "banner_portrait_url": str(player.get("bannerUrlPortrait") or "")[:2000],
        "profile_visible": (player.get("profileSettings") or {}).get("profileVisible"),
        "player_title": str(player.get("title") or "")[:255],
        "experience": {
            "current_experience_points": experience.get("currentExperiencePoints"),
            "current_level": (experience.get("currentLevel") or {}).get("level"),
            "current_level_min_experience": (experience.get("currentLevel") or {}).get("minExperiencePoints"),
            "next_level": (experience.get("nextLevel") or {}).get("level"),
            "next_level_max_experience": (experience.get("nextLevel") or {}).get("maxExperiencePoints"),
            "last_level_up_at": experience.get("lastLevelUpTimestampMillis"),
        },
        "source": "Google Play Games Services players.get(me)",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "limitations": [
            "This profile is retrieved only for the OAuth-consenting owner (`me`), never by email, GAIA, or a supplied player ID.",
            "Display name is not necessarily a unique username; the Play Games player ID is a separate namespace.",
            "This supported API does not return a global played-games history or the owner's achievements across unrelated game developers.",
        ],
    }


def fetch_workspace_customer(access_token: str) -> dict:
    """Read only the Workspace customer record for the consenting Workspace administrator."""
    customer = _google_get_json(
        f"{DIRECTORY_CUSTOMERS_API}/customers/my_customer",
        access_token,
        "Workspace Admin Directory customer",
        256_000,
    )
    customer_id = str(customer.get("id") or "")
    if not customer_id:
        raise GoogleOwnerError("Admin Directory returned no Workspace customer ID")
    return {
        "customer_id": customer_id,
        "customer_domain": str(customer.get("customerDomain") or "")[:255],
        "customer_creation_time": str(customer.get("customerCreationTime") or "")[:80],
        "source": "Google Admin SDK Directory customers.get(my_customer)",
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "limitations": [
            "This is the Workspace customer record returned for the consenting Workspace administrator; it is not a Chat-specific entity type.",
            "No user directory, chat messages, memberships or other Workspace users were enumerated.",
        ],
    }


def revoke_token(token: str) -> bool:
    if not token:
        return True
    status, _, _ = safe_http_post_form(OAUTH_REVOKE_URL, {"token": token}, max_bytes=32_000, allowed_hosts=("oauth2.googleapis.com",), expected_response_type="")
    return status in {200, 400}


def revoke_connection(connection: GoogleOAuthConnection) -> bool:
    token = decrypt_secret(connection.encrypted_refresh_token) or decrypt_secret(connection.encrypted_access_token)
    return revoke_token(token)


def _is_google_image_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme == "https" and (host == "googleusercontent.com" or host.endswith(".googleusercontent.com"))
    except ValueError:
        return False


def _set_requested_field(summary: dict, field_id: str, status: str, reason: str | None = None) -> None:
    for field in summary.get("requested_fields", []):
        if field.get("id") == field_id:
            field["status"] = status
            if reason:
                field["reason"] = reason
            return


def collect_owner_data(
    connection: GoogleOAuthConnection,
    *,
    include_calendar_events: bool,
    include_play_games_profile: bool,
    include_workspace_customer_data: bool,
    max_events: int,
) -> CollectionResult:
    """Collect the connected owner's OIDC profile plus separately authorized PGS, Calendar, or admin-customer data."""
    access_token = refresh_access_token(connection)
    profile = fetch_owner_profile(access_token)
    if profile["google_subject"] != connection.google_subject or profile["email"] != connection.google_email.lower():
        raise GoogleOwnerError("Connected Google account identity changed; disconnect and reconnect before collection")

    result = CollectionResult()
    person_value = f"google-subject:{connection.google_subject}"
    result.entities.append(entity("person", person_value, profile["display_name"] or connection.google_email, {
        **profile,
        "identity_namespace": "google_oidc_sub_not_verified_gaia",
        "is_owner_authorized_data": True,
    }, 0.99))
    result.entities.append(entity("email", connection.google_email, connection.google_email, {
        "source": "verified_google_oidc_userinfo",
        "is_owner_authorized_data": True,
    }, 1.0))
    result.relationships.append({
        "source": person_value,
        "target": connection.google_email,
        "type": "verified_owner_google_email",
        "explanation": "Google OpenID Connect userinfo returned this verified email for the connected account subject. This subject is not asserted to be a GAIA ID.",
        "confidence": 0.99,
    })
    if _is_google_image_url(profile["profile_photo_url"]):
        result.entities.append(entity("image", profile["profile_photo_url"], "Google owner profile photo", {
            "image_url": profile["profile_photo_url"],
            "source": "Google OpenID Connect userinfo",
            "custom_or_default": "not exposed",
            "is_owner_authorized_data": True,
        }, 0.95))

    calendar_status = "requested" if include_calendar_events else "not_requested"
    play_games_status = "requested" if include_play_games_profile else "not_requested"
    workspace_admin_status = "requested" if include_workspace_customer_data else "not_requested"
    summary: dict = {
        "collection_scope": "owner_authorized_google_account",
        "connected_email": connection.google_email,
        "google_subject_namespace": "openid_connect_sub",
        "gaia_id_resolved": False,
        "profile": profile,
        "requested_fields": [
            {"id": "gaia_from_email", "status": "not_resolved", "reason": "OIDC sub is not asserted to be GAIA."},
            {"id": "profile_photos", "status": "partial", "reason": "OIDC profile photo URL is collected; cover photo and custom/default flag are not exposed."},
            {"id": "last_profile_edit", "status": "unavailable", "reason": "Not exposed by the OIDC userinfo response."},
            {"id": "account_user_types", "status": "unavailable", "reason": "Not exposed by the OIDC userinfo response."},
            {"id": "google_chat_extended_data", "status": workspace_admin_status, "reason": "Optional Admin SDK customers.get(my_customer) can return Workspace customer ID/domain/creation time for the consenting Workspace administrator. It does not expose Workspace account type, a Chat-specific entity type, or Chat users/messages."},
            {"id": "google_plus_extended_data", "status": "unavailable_discontinued_service", "reason": "Google+ is discontinued and this private data is not available."},
            {"id": "play_games_profile", "status": play_games_status, "reason": "When selected, the documented Play Games Services players.get(me) API returns the consenting owner's player ID, display name, avatar/banner URLs, visibility and available experience fields. It does not retrieve a target account or global played-games history."},
            {"id": "maps_review_statistics", "status": "manual_pivot_unverified", "reason": "Requires a directly verified public Maps contributor profile."},
            {"id": "public_calendar_events", "status": calendar_status, "reason": "Existing public email-to-ICS collection is separate and records feed metadata/event count. This OAuth option reads only the connected owner's primary calendar with explicit per-request confirmation."},
            {"id": "json_export", "status": "investigation_json_available", "reason": "Collected evidence is included in the authenticated investigation JSON report and export bundle."},
        ],
        "google_chat_customer_id": {"status": workspace_admin_status},
        "google_plus_extended_data": {"status": "unavailable_discontinued_service"},
        "play_games_profile": {"status": play_games_status}, 
        "maps_review_statistics": {"status": "requires_direct_public_contributor_profile_reference"},
        "calendar": {"status": "not_requested" if not include_calendar_events else "partial_primary_calendar_only"},
        "limits": [
            "Google OIDC sub is kept distinct from GAIA; ARGUS does not equate them.",
            "Profile photo custom/default state, cover photo, last profile edit time, and account user types are not exposed by this OIDC userinfo response.",
            "Only the connected account owner's primary calendar is queried, only after an explicit per-request confirmation, with a bounded event count.",
            "Play Games profile is queried only when separately requested and the games scope was granted; player IDs are never equated with GAIA or OIDC sub.",
            "Workspace customer metadata is fetched only with a separate Admin SDK scope from an authorized administrator; it is not Chat entity or activity data.",
        ],
    }

    if include_calendar_events:
        calendar_url = f"{CALENDAR_API}/calendars/primary/events?{urlencode({'maxResults': max_events, 'singleEvents': 'true', 'orderBy': 'startTime'})}"
        try:
            calendar = _google_get_json(calendar_url, access_token, "Calendar API")
            items = calendar.get("items") or []
            normalized_events: list[dict] = []
            for item in items[:max_events]:
                event_id = str(item.get("id") or "")
                if not event_id:
                    continue
                event = {
                    "event_id": event_id,
                    "summary": str(item.get("summary") or "")[:300],
                    "start": (item.get("start") or {}).get("dateTime") or (item.get("start") or {}).get("date"),
                    "end": (item.get("end") or {}).get("dateTime") or (item.get("end") or {}).get("date"),
                    "status": str(item.get("status") or "unknown"),
                    "html_link": str(item.get("htmlLink") or ""),
                    "visibility": str(item.get("visibility") or "default"),
                }
                normalized_events.append(event)
                event_value = f"google-calendar:{connection.google_subject}:{event_id}"
                result.entities.append(entity("calendar_event", event_value, event["summary"] or "Untitled calendar event", {
                    **event,
                    "calendar_id": "primary",
                    "is_owner_authorized_data": True,
                    "source": "Google Calendar API",
                }, 0.98))
                result.relationships.append({
                    "source": person_value,
                    "target": event_value,
                    "type": "owner_calendar_event",
                    "explanation": "Event returned by Google Calendar API for the connected account's primary calendar after explicit collection confirmation.",
                    "confidence": 0.98,
                })
            summary["calendar"] = {
                "status": "collected_primary_calendar",
                "calendar_id": "primary",
                "events_returned": len(normalized_events),
                "max_events": max_events,
                "has_more": bool(calendar.get("nextPageToken")),
                "events": normalized_events,
            }
            _set_requested_field(summary, "public_calendar_events", "collected_owner_primary_calendar", "The separate public ICS collector handles public feeds; this result is private owner-authorized primary-calendar data.")
            result.evidence.append(evidence(
                "google.owner_oauth",
                "Owner-authorized Google Calendar",
                f"{CALENDAR_API}/calendars/primary/events",
                summary["calendar"],
                0.98,
                "owner_authorized_provider_reported",
                source_reliability=0.99,
                observation_tier="owner_authorized_personal_data",
            ))
        except (SafeFetchError, GoogleOwnerError) as exc:
            result.warnings.append(f"Owner Calendar API request failed: {exc}")
            summary["calendar"] = {"status": "unavailable", "reason": str(exc)}
            _set_requested_field(summary, "public_calendar_events", "unavailable", str(exc))

    if include_play_games_profile:
        if PLAY_GAMES_SCOPE not in connection.granted_scopes.split():
            summary["play_games_profile"] = {"status": "scope_not_granted", "required_scope": PLAY_GAMES_SCOPE}
            _set_requested_field(summary, "play_games_profile", "scope_not_granted", "Reconnect and explicitly grant the Google Play Games games scope.")
            result.warnings.append("Play Games profile collection requires the owner to grant the Google Play Games games scope; reconnect with that scope enabled.")
        else:
            try:
                play_profile = fetch_play_games_owner_profile(access_token)
                summary["play_games_profile"] = {"status": "collected_owner_profile", **play_profile}
                _set_requested_field(summary, "play_games_profile", "collected_owner_profile", "Owner profile returned by the official Play Games Services players.get(me) endpoint; no target account was queried.")
                player_value = f"play-games-player:{play_profile['player_id']}"
                result.entities.append(entity("play_games_player", player_value, play_profile["display_name"] or "Google Play Games player", {
                    **play_profile,
                    "is_owner_authorized_data": True,
                }, 0.99))
                result.relationships.append({
                    "source": person_value,
                    "target": player_value,
                    "type": "owner_authorized_play_games_profile",
                    "explanation": "Google Play Games Services players.get(me) returned this profile for the connected owner. This player ID is not a GAIA ID or OIDC subject.",
                    "confidence": 0.99,
                })
                for label, image_url in (
                    ("Play Games avatar", play_profile["avatar_url"]),
                    ("Play Games landscape banner", play_profile["banner_landscape_url"]),
                    ("Play Games portrait banner", play_profile["banner_portrait_url"]),
                ):
                    if _is_google_image_url(image_url):
                        result.entities.append(entity("image", image_url, label, {
                            "image_url": image_url,
                            "source": "Google Play Games Services players.get(me)",
                            "play_games_player_id": play_profile["player_id"],
                            "is_owner_authorized_data": True,
                        }, 0.98))
                result.evidence.append(evidence(
                    "google.owner_oauth",
                    "Owner-authorized Google Play Games profile",
                    f"{PLAY_GAMES_API}/players/me",
                    play_profile,
                    0.99,
                    "owner_authorized_provider_reported",
                    source_reliability=0.99,
                    observation_tier="owner_authorized_personal_data",
                ))
            except (SafeFetchError, GoogleOwnerError) as exc:
                result.warnings.append(f"Owner Play Games profile request failed: {exc}")
                summary["play_games_profile"] = {"status": "unavailable", "reason": str(exc)}
                _set_requested_field(summary, "play_games_profile", "unavailable", str(exc))

    if include_workspace_customer_data:
        if WORKSPACE_CUSTOMER_SCOPE not in connection.granted_scopes.split():
            summary["google_chat_customer_id"] = {"status": "scope_not_granted", "required_scope": WORKSPACE_CUSTOMER_SCOPE}
            _set_requested_field(summary, "google_chat_extended_data", "scope_not_granted", "Reconnect and request the Admin SDK customer read-only scope as an authorized Workspace administrator.")
            result.warnings.append("Workspace customer lookup requires the owner to grant Admin SDK customer-read scope and have Workspace administrator privileges.")
        else:
            try:
                workspace_customer = fetch_workspace_customer(access_token)
                summary["google_chat_customer_id"] = {
                    "status": "workspace_customer_collected_not_chat_entity",
                    **workspace_customer,
                }
                _set_requested_field(summary, "google_chat_extended_data", "workspace_customer_collected_not_chat_entity", "Workspace customer ID/domain returned by Admin SDK; Workspace account type and Chat-specific entity type are not exposed by this response.")
                customer_value = f"workspace-customer:{workspace_customer['customer_id']}"
                result.entities.append(entity("workspace_customer", customer_value, workspace_customer["customer_domain"] or workspace_customer["customer_id"], {
                    **workspace_customer,
                    "is_owner_authorized_data": True,
                }, 0.99))
                result.relationships.append({
                    "source": person_value,
                    "target": customer_value,
                    "type": "authorized_workspace_admin_for_customer",
                    "explanation": "The connected owner authorized Admin SDK customers.get(my_customer); Google returned this Workspace customer. This does not assert Chat membership or entity type.",
                    "confidence": 0.99,
                })
                result.evidence.append(evidence(
                    "google.owner_oauth",
                    "Owner-authorized Workspace Admin Directory customer",
                    f"{DIRECTORY_CUSTOMERS_API}/customers/my_customer",
                    workspace_customer,
                    0.99,
                    "owner_authorized_provider_reported",
                    source_reliability=0.99,
                    observation_tier="owner_authorized_personal_data",
                ))
            except (SafeFetchError, GoogleOwnerError) as exc:
                result.warnings.append(f"Workspace customer API request failed: {exc}")
                summary["google_chat_customer_id"] = {"status": "unavailable", "reason": str(exc)}
                _set_requested_field(summary, "google_chat_extended_data", "unavailable", str(exc))

    result.evidence.append(evidence(
        "google.owner_oauth",
        "Owner-authorized Google OpenID Connect profile",
        OIDC_USERINFO_URL,
        summary,
        0.99,
        "owner_authorized_provider_reported",
        source_reliability=0.99,
        observation_tier="owner_authorized_personal_data",
    ))
    return result
