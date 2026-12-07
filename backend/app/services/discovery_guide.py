"""Exact discovery provenance and manual reproduction instructions for double-clicked findings."""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.models import Entity, Evidence, Investigation, Relationship


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def build_how_to_find(ent: Entity, evidence_rows: list[Evidence], relationships: list[Relationship]) -> dict[str, Any]:
    """Build factual, verifiable steps and links explaining how this finding was found and how to reproduce it."""
    edata = _safe_json(ent.data_json)
    etype = ent.entity_type
    val = ent.value
    sources = list(edata.get("_sources") or [])
    for ev in evidence_rows:
        if ev.module_id and ev.module_id not in sources:
            sources.append(ev.module_id)

    verification_links: list[dict[str, str]] = []
    commands: list[str] = []
    steps: list[str] = []

    if etype in {"domain", "subdomain"}:
        verification_links.extend([
            {"label": "RDAP Registry Lookup", "url": f"https://rdap.org/domain/{quote(val, safe='.-')}"},
            {"label": "crt.sh Certificate Transparency", "url": f"https://crt.sh/?q={quote(val, safe='')}"},
            {"label": "Google Public DNS API", "url": f"https://dns.google/resolve?name={quote(val, safe='.-')}"},
        ])
        commands.extend([
            f"nslookup -type=ANY {val}",
            f"curl -s https://rdap.org/domain/{quote(val, safe='.-')}",
        ])
        steps.append("Query public DNS (A/AAAA/MX/NS/TXT/CAA), RDAP bootstrap, and crt.sh Certificate Transparency logs.")
    elif etype == "ip":
        verification_links.extend([
            {"label": "Shodan InternetDB", "url": f"https://internetdb.shodan.io/{quote(val, safe=':.')}"},
            {"label": "RDAP IP Lookup", "url": f"https://rdap.org/ip/{quote(val, safe=':.')}"},
            {"label": "RIPEstat Abuse & BGP", "url": f"https://stat.ripe.net/data/abuse-contact-finder/data.json?resource={quote(val, safe=':.')}"},
        ])
        commands.extend([
            f"curl -s https://internetdb.shodan.io/{val}",
            f"curl -s https://rdap.org/ip/{val}",
        ])
        steps.append("Query Shodan InternetDB, IP RDAP, reverse DNS (PTR), geolocation/ASN, and public threat feeds.")
    elif etype == "asn":
        verification_links.append({"label": "RIPEstat AS Overview", "url": f"https://stat.ripe.net/data/as-overview/data.json?resource={quote(val)}"})
        commands.append(f"curl -s \"https://stat.ripe.net/data/announced-prefixes/data.json?resource={val}\"")
        steps.append("Query RIPEstat AS overview and announced BGP prefixes for this Autonomous System Number.")
    elif etype == "email":
        dom = val.split("@", 1)[-1]
        verification_links.extend([
            {"label": "XposedOrNot Breach Analytics", "url": f"https://api.xposedornot.com/v1/breach-analytics?email={quote(val, safe='')}"},
            {"label": "Hudson Rock Cavalier", "url": f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-email?email={quote(val, safe='')}"},
        ])
        commands.append(f"nslookup -type=MX {dom}")
        steps.append("Check MX/SPF/DMARC DNS records on the mail domain, plus public breach/infostealer and platform endpoints.")
    elif etype == "breach":
        provider = str(edata.get("provider") or "public breach feed")
        if edata.get("domain"):
            verification_links.append({"label": f"Service Domain ({edata['domain']})", "url": f"https://{edata['domain']}"})
        if "xposedornot" in provider.lower():
            verification_links.append({"label": "XposedOrNot Public Breaches", "url": "https://xposedornot.com/"})
            commands.append(f"curl -s https://api.xposedornot.com/v1/breaches")
        elif "hudson rock" in provider.lower():
            verification_links.append({"label": "Hudson Rock Cavalier", "url": "https://www.hudsonrock.com/"})
        elif "have i been pwned" in provider.lower() or "hibp" in provider.lower():
            verification_links.append({"label": "Have I Been Pwned", "url": "https://haveibeenpwned.com/"})
        for ref in (edata.get("references") or [])[:3]:
            if isinstance(ref, str) and ref.startswith("http"):
                verification_links.append({"label": "Public Reference", "url": ref})
        steps.append(f"Reported by {provider} during email breach correlation.")
        if edata.get("domain"):
            steps.append(f"Cross-check breach details and password-reset policy on https://{edata['domain']}.")
    elif etype == "app":
        if edata.get("play_url"):
            verification_links.append({"label": "Google Play Store Listing", "url": str(edata["play_url"])})
        elif edata.get("play_package"):
            verification_links.append({"label": "Google Play Store Listing", "url": f"https://play.google.com/store/apps/details?id={quote(str(edata['play_package']))}"})
        if edata.get("store_url"):
            verification_links.append({"label": "Apple App Store Listing", "url": str(edata["store_url"])})
        steps.append("Matched against the local verified Google Play Store package catalog and public iTunes/Google Play search.")
    elif etype == "social_profile":
        if val.startswith("http"):
            verification_links.append({"label": "Direct Profile URL", "url": val})
        steps.append("Verified public HTTP profile endpoint or API response for the discovered handle/email.")
    elif etype == "username":
        verification_links.extend([
            {"label": "GitHub User API", "url": f"https://api.github.com/users/{quote(val)}"},
            {"label": "Keybase Lookup", "url": f"https://keybase.io/_/api/1.0/user/lookup.json?username={quote(val)}"},
        ])
        steps.append("Derived from email local-part, public profile metadata, or name-based username permutation.")
    elif etype == "cert":
        verification_links.append({"label": "crt.sh Fingerprint Log", "url": f"https://crt.sh/?q={quote(val)}"})
        steps.append("Looked up SHA-256 certificate fingerprint in Certificate Transparency logs.")
    elif etype == "image":
        if val.startswith(("http://", "https://")):
            verification_links.append({"label": "Direct Image URL", "url": val})
        for name, u in (edata.get("reverse_search") or {}).items():
            if isinstance(u, str) and u.startswith("http"):
                verification_links.append({"label": f"Reverse Search: {name}", "url": u})
        steps.append("Inspected image dimensions, EXIF/GPS tags, and computed MD5/SHA-256/perceptual dHash fingerprints.")
    elif etype == "crypto":
        for name, u in (edata.get("explorers") or {}).items():
            if isinstance(u, str) and u.startswith("http"):
                verification_links.append({"label": f"Explorer: {name}", "url": u})
        steps.append("Inspected public blockchain explorer APIs for balance, transactions, and counterparties.")
    elif etype == "url":
        verification_links.append({"label": "Target URL", "url": val})
        commands.append(f"curl -I \"{val}\"")
        steps.append("Fetched headers and public metadata via ARGUS pinned-IP HTTP client.")
    else:
        steps.append("Normalized from collected module evidence inside this investigation.")

    # Include direct HTTP evidence source URLs not already listed
    seen_urls = {lnk["url"] for lnk in verification_links}
    for ev in evidence_rows:
        if ev.source_url and ev.source_url.startswith(("http://", "https://")) and ev.source_url not in seen_urls:
            seen_urls.add(ev.source_url)
            verification_links.append({"label": f"Source: {ev.source_name or ev.module_id}", "url": ev.source_url})

    # Add recorded evidence trails
    ev_trails = [
        {
            "id": ev.id,
            "module_id": ev.module_id,
            "source_name": ev.source_name,
            "source_url": ev.source_url,
            "verification_status": ev.verification_status,
            "collected_at": ev.collected_at.isoformat() if ev.collected_at else None,
            "evidence_hash": ev.evidence_hash,
        }
        for ev in evidence_rows
    ]
    rel_trails = [
        {
            "type": r.relationship_type,
            "explanation": r.explanation,
            "confidence": r.confidence,
            "collection_source": r.collection_source,
            "evidence_ids": _safe_list(r.evidence_ids_json),
        }
        for r in relationships
    ]

    return {
        "entity_id": ent.id,
        "entity_type": etype,
        "value": val,
        "discovered_by_modules": sources,
        "steps": steps,
        "verification_links": verification_links,
        "commands": commands,
        "evidence_trail": ev_trails,
        "relationship_trail": rel_trails,
    }
