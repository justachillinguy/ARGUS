"""Small, fixed-source equivalents for desktop public app collectors."""
from __future__ import annotations

import re
from urllib.parse import urlencode

from fastapi import HTTPException

from app.services import android_runtime as runtime
from app.services.android_registry_adapters import _safe_text

_APPLE = "https://itunes.apple.com/lookup"
_GOOGLE = "https://digitalassetlinks.googleapis.com/v1/statements:list"
_RELATION = "delegate_permission/common.handle_all_urls"
_PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")


def apple_target(target: str) -> str | None:
    match = re.fullmatch(r"appstore:([1-9][0-9]{2,11})", target.strip(), re.IGNORECASE)
    return match[1] if match else None


def apple_listing(target: str) -> tuple[str, str, dict, bool]:
    app_id = apple_target(target)
    if not app_id:
        raise HTTPException(422, "Use appstore:<numeric App Store ID>.")
    params = {"id": app_id, "country": "us", "entity": "software"}
    data = runtime._provider_json(_APPLE, params, "application/json", max_body=96 * 1024)
    if not isinstance(data, dict) or type(data.get("resultCount")) is not int:
        raise runtime.ProviderUnavailable("invalid_provider_response")
    rows = data.get("results")
    if not isinstance(rows, list) or data["resultCount"] != len(rows) or len(rows) > 16:
        raise runtime.ProviderUnavailable("invalid_provider_response")
    source = _APPLE + "?" + urlencode(params)
    facts = {"App Store ID": app_id, "Storefront": "United States", "Software listing found": False}
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") != "software" or row.get("trackId") != int(app_id):
            continue
        facts["Software listing found"] = True
        for key, label in (("trackName", "App"), ("sellerName", "Listed publisher"), ("bundleId", "Bundle identifier"),
                           ("version", "Listed version"), ("primaryGenreName", "Category")):
            if value := _safe_text(row.get(key)):
                facts[label] = value
        facts["Listing"] = f"https://apps.apple.com/us/app/id{app_id}"
        break
    # Non-empty but mismatched results are not evidence of absence.
    if rows and not facts["Software listing found"]:
        facts["Note"] = "Provider returned records but none matched the exact software ID."
        return "Apple App Store", source, facts, True
    return "Apple App Store", source, facts, False


def asset_links(host: str) -> tuple[str, str, dict, bool]:
    host = runtime.public_domain(host)
    site = f"https://{host}"
    params = {"source.web.site": site, "relation": _RELATION}
    data = runtime._provider_json(_GOOGLE, params, "application/json", max_body=64 * 1024)
    if not isinstance(data, dict):
        raise runtime.ProviderUnavailable("invalid_provider_response")
    if data.get("errorCode") or data.get("error") or (data.get("debugString") and not data.get("statements")):
        raise runtime.ProviderUnavailable("provider_unavailable")
    rows = data.get("statements", [])
    if not isinstance(rows, list) or "statements" not in data and "maxAge" not in data:
        raise runtime.ProviderUnavailable("invalid_provider_response")
    packages = set()
    for row in rows[:128]:
        if not isinstance(row, dict) or row.get("relation") != _RELATION:
            continue
        source = row.get("source", {})
        web = source.get("web", {}) if isinstance(source, dict) else {}
        origin = web.get("site") if isinstance(web, dict) else None
        if not isinstance(origin, str) or origin.rstrip("/") not in {site, site + "."}:
            continue
        target = row.get("target", {})
        android = target.get("androidApp", {}) if isinstance(target, dict) else {}
        package = android.get("packageName") if isinstance(android, dict) else None
        if isinstance(package, str) and len(package) <= 200 and _PACKAGE.fullmatch(package):
            packages.add(package)
    if rows and not packages:
        # The provider may also return valid statements with web targets. Do
        # not treat mismatched or unsupported statements as verified absence.
        return "Google Digital Asset Links", _GOOGLE + "?" + urlencode(params), {
            "Website origin": site, "Android App Links packages": [], "Note": "No matching Android package in returned statements."
        }, True
    partial = len(rows) > 128 or len(packages) > 32
    facts = {"Website origin": site, "Android App Links packages": sorted(packages)[:32]}
    if partial:
        facts["Note"] = "Only a bounded subset of the returned statements/packages was examined or saved."
    return "Google Digital Asset Links", _GOOGLE + "?" + urlencode(params), facts, partial
