"""Portable, bounded public-organization lookups for the embedded ARGUS engine.

Each action queries one official API using the user's original organization
target. Results never trigger additional lookups. No credentials are sent.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata

import requests


_GITHUB_API = "https://api.github.com/orgs/"
_ROR_API = "https://api.ror.org/v2/organizations"
_GITHUB_SLUG = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
_ROR_ID = re.compile(r"https://ror\.org/0[0-9a-hjkmnp-tv-z]{6}[0-9]{2}")
_COUNTRY_CODE = re.compile(r"[A-Z]{2}")
_CATEGORY = re.compile(r"[a-z][a-z-]{0,39}")
_ROR_SPECIAL = re.compile(r'([+\-=&|!(){}\[\]^"~*?:\\/])')
_MAX_BYTES = 512 * 1024
_REQUEST_TIMEOUT_SECONDS = 12.0


class OrganizationLookupError(Exception):
    """Stable public-facing lookup failure, without response bodies or credentials."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _get_json(url: str, *, params: dict[str, str] | None = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "ARGUS-Organization-Lookup"}
    if url.startswith(_GITHUB_API):
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"

    try:
        # No proxy, ambient credentials, cookies, redirect, or provider-supplied link.
        with requests.Session() as session:
            session.trust_env = False
            deadline = time.monotonic() + _REQUEST_TIMEOUT_SECONDS
            with session.get(url, params=params, headers=headers, allow_redirects=False,
                             timeout=(4, 4), stream=True) as response:
                if response.status_code == 404:
                    raise OrganizationLookupError("not_found")
                if response.status_code == 429 or (
                    response.status_code == 403
                    and (response.headers.get("X-RateLimit-Remaining") == "0"
                         or response.headers.get("Retry-After") is not None)
                ):
                    raise OrganizationLookupError("rate_limited")
                if response.status_code != 200:
                    raise OrganizationLookupError("provider_unavailable")
                media_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
                if media_type != "application/json" and not media_type.endswith("+json"):
                    raise OrganizationLookupError("invalid_response")
                raw = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    if time.monotonic() > deadline:
                        raise OrganizationLookupError("provider_timeout")
                    if len(chunk) + len(raw) > _MAX_BYTES:
                        raise OrganizationLookupError("invalid_response")
                    raw.extend(chunk)
                if time.monotonic() > deadline:
                    raise OrganizationLookupError("provider_timeout")
    except requests.Timeout as exc:
        raise OrganizationLookupError("provider_timeout") from exc
    except requests.RequestException as exc:
        raise OrganizationLookupError("provider_unavailable") from exc

    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise OrganizationLookupError("invalid_response") from exc
    if not isinstance(data, dict):
        raise OrganizationLookupError("invalid_response")
    return data


def _github(target: str) -> dict:
    if not _GITHUB_SLUG.fullmatch(target) or "--" in target:
        raise OrganizationLookupError("invalid_target")
    slug = target.lower()
    url = _GITHUB_API + slug
    data = _get_json(url)
    found_slug = data.get("login")
    if data.get("type") != "Organization":
        if data.get("type") == "User":
            raise OrganizationLookupError("not_found")
        raise OrganizationLookupError("invalid_response")
    identifier = data.get("id")
    public_repos = data.get("public_repos")
    if (not isinstance(found_slug, str) or found_slug.lower() != slug
            or type(identifier) is not int or not 1 <= identifier < 2**53
            or type(public_repos) is not int or not 0 <= public_repos < 2**31):
        raise OrganizationLookupError("invalid_response")
    facts = {
        "GitHub organization": found_slug,
        "GitHub organization ID": identifier,
        "Public repositories": public_repos,
    }
    if type(data.get("is_verified")) is bool:
        facts["GitHub verified"] = data["is_verified"]
    return {"source_id": "github_org", "source_name": "GitHub Organizations",
            "source_url": url, "facts": facts}


def _key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _ror_name_is_safe(value: object) -> bool:
    # Org names only: no URL, email, numeric account reference or search grammar.
    return (isinstance(value, str) and 2 <= len(value) <= 180
            and any(c.isalpha() for c in value)
            and all(c.isalnum() or unicodedata.category(c).startswith("M")
                    or c in " .,&-'’()/·" for c in value)
            and "://" not in value and not value.lower().startswith("www."))


def _ror(target: str) -> dict:
    target = unicodedata.normalize("NFKC", target)
    if not _ror_name_is_safe(target):
        raise OrganizationLookupError("invalid_target")
    # Quoted and escaped to avoid treating an organization name as search syntax.
    phrase = '"' + _ROR_SPECIAL.sub(lambda match: "\\" + match[0], target) + '"'
    data = _get_json(_ROR_API, params={"query": phrase})
    records = data.get("items")
    total = data.get("number_of_results")
    if (not isinstance(records, list) or type(total) is not int
            or not len(records) <= min(20, total) or (total and not records)):
        raise OrganizationLookupError("invalid_response")

    matches: dict[str, tuple[dict, str]] = {}
    wanted = _key(target)
    for record in records:
        if not isinstance(record, dict):
            raise OrganizationLookupError("invalid_response")
        identifier, names = record.get("id"), record.get("names")
        if (not isinstance(identifier, str) or not _ROR_ID.fullmatch(identifier)
                or not isinstance(names, list) or not names or len(names) > 250):
            raise OrganizationLookupError("invalid_response")
        if record.get("status") != "active":
            continue
        org_names = [name for name in names if isinstance(name, dict) and _ror_name_is_safe(name.get("value"))
                     and isinstance(name.get("types"), list)]
        # Matching is exact after normalization, never driven by provider ranking.
        if not any(_key(name["value"]) == wanted for name in org_names):
            continue
        displays = [name["value"] for name in org_names if "ror_display" in name["types"]]
        if len(displays) != 1:
            raise OrganizationLookupError("invalid_response")
        matches[identifier] = (record, displays[0])

    if len(matches) > 1:
        raise OrganizationLookupError("ambiguous_match")
    if total > len(records):
        # A match on a bounded first page does not prove uniqueness.
        raise OrganizationLookupError("query_too_broad")
    if not matches:
        raise OrganizationLookupError("no_exact_match")
    identifier, (record, display) = next(iter(matches.items()))
    facts: dict[str, str | int] = {"Research organization": display, "ROR ID": identifier.rsplit("/", 1)[-1],
                                   "Registry status": "active"}
    categories = record.get("types")
    if isinstance(categories, list):
        valid = sorted({item for item in categories[:20] if isinstance(item, str) and _CATEGORY.fullmatch(item)})
        if valid:
            facts["Organization types"] = ", ".join(valid)
    locations = record.get("locations")
    countries: set[str] = set()
    if isinstance(locations, list):
        for location in locations[:20]:
            details = location.get("geonames_details") if isinstance(location, dict) else None
            code = details.get("country_code") if isinstance(details, dict) else None
            if isinstance(code, str) and _COUNTRY_CODE.fullmatch(code):
                countries.add(code)
    if countries:
        facts["Registered countries"] = ", ".join(sorted(countries))
    return {"source_id": "ror_registry", "source_name": "Research Organization Registry",
            "source_url": identifier, "facts": facts}


def lookup_public_organization(target: str, source: str) -> dict:
    """Return bounded flat facts and official provenance for an explicit source."""
    if not isinstance(target, str) or not isinstance(source, str):
        raise OrganizationLookupError("invalid_target")
    target = target.strip()
    if source == "github":
        return _github(target)
    if source == "ror":
        return _ror(target)
    raise OrganizationLookupError("unsupported_source")
