"""Fixed-provider public registration metadata for the standalone worker."""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import quote

from fastapi import HTTPException

from app.services import android_runtime as runtime
from app.services.local_case_analysis import split_web_url

_DOMAIN_REGISTRIES = {
    "com": ("Verisign RDAP", "https://rdap.verisign.com/com/v1/domain/"),
    "net": ("Verisign RDAP", "https://rdap.verisign.com/net/v1/domain/"),
    "org": ("Public Interest Registry RDAP", "https://rdap.publicinterestregistry.org/rdap/domain/"),
}
_IP_REGISTRIES = {
    "https://rdap.arin.net/registry/": "ARIN RDAP",
    "https://rdap.db.ripe.net/": "RIPE NCC RDAP",
    "https://rdap.apnic.net/": "APNIC RDAP",
    "https://rdap.afrinic.net/rdap/": "AFRINIC RDAP",
    "https://rdap.lacnic.net/rdap/": "LACNIC RDAP",
}
_GITHUB_REPO = re.compile(r"([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?)/([a-zA-Z0-9_.-]{1,100})")
_EVENT_TYPES = {"registration", "expiration", "last changed", "transfer"}


def domain_root(kind: str, target: str) -> str | None:
    try:
        host = runtime.public_domain(target if kind == "domain" else split_web_url(target).hostname)
    except HTTPException:
        return None
    labels = host.split(".")
    return ".".join(labels[-2:]) if labels[-1] in _DOMAIN_REGISTRIES else None


def _provider_invalid():
    return runtime.ProviderUnavailable("invalid_provider_response")


def _safe_text(value, max_length=128):
    if not isinstance(value, str):
        return None
    value = "".join(c for c in value if c.isprintable()).strip()
    return value[:max_length] or None


def _statuses(data: dict) -> list[str]:
    statuses = data.get("status", [])
    if not isinstance(statuses, list):
        return []
    return sorted({status for value in statuses[:16] if (status := _safe_text(value, 64))})


def domain_record(kind: str, target: str) -> tuple[str, str, dict, bool]:
    root = domain_root(kind, target)
    if not root:
        raise HTTPException(422, "Domain registration lookup is available for .com, .net and .org only.")
    source, base = _DOMAIN_REGISTRIES[root.rsplit(".", 1)[1]]
    endpoint = base + root
    data = runtime._provider_json(endpoint, {}, "application/rdap+json, application/json",
                                  allow_not_found=True, max_body=96 * 1024)
    if data is None:
        return source, endpoint, {"Registration applies to": root, "Registry returned a record": False}, False
    if not isinstance(data, dict) or data.get("objectClassName") != "domain" or str(data.get("ldhName")).lower() != root:
        raise _provider_invalid()
    result = {"Registration applies to": root, "Registry returned a record": True, "Status": _statuses(data)}
    events = data.get("events", [])
    if isinstance(events, list):
        for event in events[:24]:
            if isinstance(event, dict) and isinstance(event.get("eventAction"), str) and event["eventAction"] in _EVENT_TYPES:
                date = event.get("eventDate")
                if isinstance(date, str) and re.fullmatch(r"[0-9TZ: +.-]{10,50}", date):
                    result[event["eventAction"].capitalize()] = date
    # Deliberately omit contact cards, referral links and nameserver records.
    return source, endpoint, result, False


def _registries(data, ip) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("services"), list) or len(data["services"]) > 256:
        raise _provider_invalid()
    matches = []
    for row in data["services"]:
        if not isinstance(row, list) or len(row) != 2 or not all(isinstance(inner, list) for inner in row):
            raise _provider_invalid()
        ranges, endpoints = row
        pinned = [url for url in endpoints if isinstance(url, str) and url in _IP_REGISTRIES]
        for item in ranges[:1024]:
            try:
                network = ipaddress.ip_network(item)
            except (TypeError, ValueError):
                continue
            if ip in network:
                matches.append((network.prefixlen, pinned))
    return max(matches, key=lambda match: match[0])[1] if matches else []


def ip_record(target: str) -> tuple[str, str, dict, bool]:
    value = runtime._public_resource("ip", target)
    ip = ipaddress.ip_address(value)
    bootstrap = f"https://data.iana.org/rdap/ipv{ip.version}.json"
    registries = _registries(runtime._provider_json(bootstrap, {}, "application/json"), ip)
    if not registries:
        raise runtime.ProviderUnavailable("registry_unavailable")
    endpoint = registries[0] + "ip/" + quote(value, safe=":")
    data = runtime._provider_json(endpoint, {}, "application/rdap+json, application/json",
                                  allow_not_found=True, max_body=96 * 1024)
    source = _IP_REGISTRIES[registries[0]]
    if data is None:
        return source, endpoint, {"Registry returned a record": False}, False
    try:
        if not isinstance(data, dict) or data.get("objectClassName") != "ip network":
            raise ValueError
        start = ipaddress.ip_address(data.get("startAddress"))
        end = ipaddress.ip_address(data.get("endAddress"))
        if start.version != ip.version or end.version != ip.version or not start <= ip <= end:
            raise ValueError
    except (TypeError, ValueError):
        raise _provider_invalid() from None
    facts = {"Registry returned a record": True, "Status": _statuses(data)}
    for key, label in (("handle", "Network handle"), ("name", "Network name"), ("type", "Allocation type")):
        if text := _safe_text(data.get(key)):
            facts[label] = text
    # Registration is not geolocation. Do not retain contact or referral records.
    return source, endpoint, facts, False


def repository_record(target: str) -> tuple[str, str, dict, bool]:
    match = _GITHUB_REPO.fullmatch(target)
    if not match or match[2] in {".", ".."}:
        raise HTTPException(422, "Use github:owner/repository for a specific public GitHub repository.")
    name = "/".join(match.groups())
    endpoint = "https://api.github.com/repos/" + name
    data = runtime._provider_json(endpoint, {}, "application/vnd.github+json", allow_not_found=True)
    if data is None:
        return "GitHub", endpoint, {"Repository": name, "Public record found": False}, False
    if (not isinstance(data, dict) or data.get("private") is not False
            or data.get("visibility", "public") != "public"
            or str(data.get("full_name")).casefold() != name.casefold()):
        raise _provider_invalid()
    facts = {"Repository": data["full_name"], "Public record found": True}
    for key, label in (("stargazers_count", "Stars"), ("forks_count", "Forks")):
        value = data.get(key)
        if type(value) is int and 0 <= value < 2**53:
            facts[label] = value
    for key in ("archived", "fork"):
        value = data.get(key)
        if type(value) is bool:
            facts[key.capitalize()] = value
    license_info = data.get("license")
    spdx = license_info.get("spdx_id") if isinstance(license_info, dict) else None
    if isinstance(spdx, str) and re.fullmatch(r"[a-zA-Z0-9.+-]{1,80}", spdx):
        facts["License"] = spdx
    return "GitHub", endpoint, facts, False
