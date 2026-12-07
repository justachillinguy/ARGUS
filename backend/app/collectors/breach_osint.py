"""Universal Breach & Infostealer Correlator across domains, usernames, organizations, IPs, URLs, phones & GAIA IDs."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit

from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.services.breach_intel import build_breach_remediation
from app.services.ip_classification import classify_public_ip

BROWSER_HDRS = {"Accept": "application/json", "User-Agent": "ARGUS-OSINT/2.0"}


def _emit_breach_entity(
    result: CollectionResult,
    source_target: str,
    bdata: dict,
    *,
    rel_type: str = "exposed_in_breach",
    confidence: float = 0.88,
    explanation: str = "",
) -> None:
    name = str(bdata.get("name") or "Unknown Breach").strip()
    if not name:
        return
    enriched = {**bdata, "remediation": build_breach_remediation(bdata)}
    result.entities.append(entity("breach", name, name, enriched, confidence))
    result.relationships.append({
        "source": source_target,
        "target": name,
        "type": rel_type,
        "explanation": explanation or f"Public breach / infostealer feed associates '{source_target}' with '{name}'.",
        "confidence": confidence,
    })
    dom = str(bdata.get("domain") or "").strip().lower()
    if dom and "." in dom and dom != source_target.lower():
        result.entities.append(entity("domain", dom, dom, {"source": bdata.get("provider", "breach")}, 0.80))
        result.relationships.append({
            "source": name,
            "target": dom,
            "type": "breach_for_domain",
            "explanation": f"Breach record '{name}' pertains to service domain '{dom}'.",
            "confidence": 0.80,
        })


class UniversalBreachCollector(Collector):
    module_id = "breach.universal"
    name = "Universal Breach & Infostealer Exposure (All Targets)"
    description = (
        "Checks public breach catalogs (HIBP v3 public directory, XposedOrNot breaches index) and "
        "Hudson Rock Cavalier infostealer telemetry across domains, usernames, organizations, IPs, URLs, and phone targets."
    )
    supported_types = ("domain", "username", "organization", "name", "phone", "ip", "url", "gaia")
    reliability = 0.87
    rate_limit_rpm = 20
    source_url = "https://cavalier.hudsonrock.com/"
    data_freshness = "near-real-time"

    def _query_hibp_domain_or_service(self, term: str, *, is_domain: bool) -> list[dict]:
        out: list[dict] = []
        url = (
            f"https://haveibeenpwned.com/api/v3/breaches?domain={quote(term)}"
            if is_domain else
            "https://haveibeenpwned.com/api/v3/breaches"
        )
        try:
            st, _, body = safe_http_get(url, BROWSER_HDRS, max_bytes=2_500_000)
            if st != 200:
                return out
            rows = json.loads(body.decode("utf-8", errors="replace"))
            if not isinstance(rows, list):
                return out
            t_low = term.lower().lstrip("@")
            for row in rows:
                title = str(row.get("Title") or row.get("Name") or "")
                dom = str(row.get("Domain") or "").lower()
                if is_domain or (len(t_low) >= 4 and (t_low in title.lower() or (dom and t_low in dom))):
                    desc = re.sub(r"<[^>]+>", "", str(row.get("Description") or ""))
                    out.append({
                        "name": title,
                        "date": str(row.get("BreachDate") or ""),
                        "domain": row.get("Domain") or "",
                        "pwn_count": row.get("PwnCount"),
                        "verified": bool(row.get("IsVerified", True)),
                        "is_sensitive": bool(row.get("IsSensitive", False)),
                        "data_classes": row.get("DataClasses") or [],
                        "details": desc[:1600],
                        "logo_url": row.get("LogoPath") or "",
                        "references": [f"https://haveibeenpwned.com/PwnedWebsites#{row.get('Name', '')}"],
                        "provider": "Have I Been Pwned Public Catalog",
                    })
                    if len(out) >= 25:
                        break
        except (SafeFetchError, json.JSONDecodeError):
            pass
        return out

    def _query_xon_service(self, term: str) -> list[dict]:
        out: list[dict] = []
        t_low = term.lower().lstrip("@")
        if len(t_low) < 4:
            return out
        try:
            st, _, body = safe_http_get("https://api.xposedornot.com/v1/breaches", BROWSER_HDRS, max_bytes=3_000_000)
            if st != 200:
                return out
            rows = json.loads(body.decode("utf-8", errors="replace")).get("exposedBreaches") or []
            for item in rows:
                bname = str(item.get("breachID") or item.get("breach") or "")
                dom = str(item.get("domain") or "").lower()
                if t_low in bname.lower() or (dom and t_low in dom):
                    dcs = [x.strip() for x in str(item.get("exposedData") or "").split(";") if x.strip()]
                    out.append({
                        "name": bname,
                        "date": str(item.get("breachedDate") or "")[:10],
                        "domain": item.get("domain") or "",
                        "industry": item.get("industry") or "",
                        "xposed_records": item.get("exposedRecords"),
                        "data_classes": dcs,
                        "details": str(item.get("exposureDescription") or "")[:1400],
                        "logo_url": item.get("logo") or "",
                        "references": [item.get("referenceURL")] if item.get("referenceURL") else [],
                        "provider": "XposedOrNot Directory",
                    })
                    if len(out) >= 20:
                        break
        except (SafeFetchError, json.JSONDecodeError):
            pass
        return out

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        clean = target.strip()
        is_url = clean.lower().startswith(("http://", "https://"))
        host = (urlsplit(clean).hostname or "").lower().removeprefix("www.") if is_url else clean
        is_ip = bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", clean)) or ":" in clean
        is_domain = (not is_ip and "." in host and " " not in host and not host.isdigit())
        is_phone = clean.startswith("+") or (re.sub(r"\D+", "", clean).isdigit() and 7 <= len(re.sub(r"\D+", "", clean)) <= 15)

        breaches_found: list[dict] = []
        seen_names: set[str] = set()
        sources_checked: list[str] = []

        def add_breach(item: dict, *, rel_type: str, conf: float, exp: str) -> None:
            key = f"{item['name'].lower()}::{item.get('provider', '').lower()}"
            if key in seen_names:
                return
            seen_names.add(key)
            breaches_found.append(item)
            _emit_breach_entity(result, clean, item, rel_type=rel_type, confidence=conf, explanation=exp)

        # 1. Domain / URL breach + Hudson Rock Cavalier Domain stealer check
        if is_domain:
            hr_url = f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-domain?domain={quote(host)}"
            try:
                st, _, body = safe_http_get(hr_url, BROWSER_HDRS)
                sources_checked.append(f"HudsonRock Domain ({st})")
                if st == 200:
                    hr = json.loads(body.decode("utf-8", errors="replace"))
                    emps = int(hr.get("employees") or 0)
                    users = int(hr.get("users") or 0)
                    stealers = hr.get("stealers") or []
                    if emps or users or stealers:
                        add_breach({
                            "name": f"Infostealer Exposure ({host})",
                            "domain": host,
                            "date": str(hr.get("last_employee_compromised") or hr.get("last_user_compromised") or ""),
                            "data_classes": ["infostealer_telemetry", "Passwords"],
                            "details": f"Hudson Rock Cavalier telemetry reports {emps} employee and {users} user compromised credentials associated with domain {host}.",
                            "top_logins": list((hr.get("data") or {}).get("all_urls") or [])[:10],
                            "references": ["https://cavalier.hudsonrock.com/"],
                            "provider": "Hudson Rock Cavalier",
                        }, rel_type="stealer_exposure_on", conf=0.88, exp=f"Hudson Rock domain telemetry detected {emps} employee and {users} user stealer exposures for {host}.")
            except (SafeFetchError, json.JSONDecodeError):
                pass

            for b in self._query_hibp_domain_or_service(host, is_domain=True):
                add_breach(b, rel_type="exposed_in_breach", conf=0.92, exp=f"HIBP public catalog lists historical breach '{b['name']}' for domain {host}.")
            for b in self._query_xon_service(host.split(".", 1)[0]):
                add_breach(b, rel_type="exposed_in_breach", conf=0.84, exp=f"XposedOrNot catalog lists breach '{b['name']}' matching {host}.")

        # 2. IP Address Hudson Rock Cavalier IP check (skipping generic shared Google IPs)
        elif is_ip:
            ip_cls = classify_public_ip(clean)
            if not ip_cls["is_google_ip"]:
                try:
                    st, _, body = safe_http_get(f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-ip?ip={quote(clean)}", BROWSER_HDRS)
                    sources_checked.append(f"HudsonRock IP ({st})")
                    if st == 200:
                        hr = json.loads(body.decode("utf-8", errors="replace"))
                        for idx, stl in enumerate((hr.get("stealers") or [])[:10]):
                            add_breach({
                                "name": f"Infostealer IP Log ({clean} #{idx + 1})",
                                "date": str(stl.get("date_compromised") or ""),
                                "stealer_family": stl.get("malware_path") or "",
                                "computer_name": stl.get("computer_name") or "",
                                "os": stl.get("operating_system") or "",
                                "data_classes": ["infostealer_telemetry", "IP addresses"],
                                "details": f"Public Cavalier IP telemetry linked stealer infection '{stl.get('computer_name') or 'host'}' to IP {clean}.",
                                "provider": "Hudson Rock Cavalier",
                            }, rel_type="stealer_exposure_on", conf=0.86, exp=f"Hudson Rock IP check observed stealer telemetry for {clean}.")
                except (SafeFetchError, json.JSONDecodeError):
                    pass

        # 3. Phone breach & carrier/SIM-swap context
        elif is_phone:
            digits = re.sub(r"\D+", "", clean)
            sources_checked.append("Phone Breach Directory Check")
            try:
                st, _, body = safe_http_get(f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-username?username={quote(digits)}", BROWSER_HDRS)
                sources_checked.append(f"HudsonRock Identifier ({st})")
                if st == 200:
                    for idx, stl in enumerate((json.loads(body.decode("utf-8", errors="replace")).get("stealers") or [])[:10]):
                        add_breach({
                            "name": f"Infostealer Identifier Match ({clean} #{idx + 1})",
                            "date": str(stl.get("date_compromised") or ""),
                            "stealer_family": stl.get("malware_path") or "",
                            "data_classes": ["infostealer_telemetry", "Phone numbers"],
                            "details": "Hudson Rock Cavalier matched identifier in public stealer index.",
                            "provider": "Hudson Rock Cavalier",
                        }, rel_type="stealer_exposure_on", conf=0.84, exp="Public Cavalier identifier telemetry matched digits of target phone.")
            except (SafeFetchError, json.JSONDecodeError):
                pass
            if not breaches_found:
                result.warnings.append(
                    "No public breach exposure directly returned for this phone digits lookup; note that most breach indexes key by email rather than raw phone number."
                )

        # 4. Username / Organization / Name / GAIA breach + Cavalier username telemetry
        else:
            handle = clean.lstrip("@").strip()
            try:
                st, _, body = safe_http_get(f"https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-username?username={quote(handle)}", BROWSER_HDRS)
                sources_checked.append(f"HudsonRock Username ({st})")
                if st == 200:
                    hr = json.loads(body.decode("utf-8", errors="replace"))
                    for idx, stl in enumerate((hr.get("stealers") or [])[:15]):
                        bname = f"Infostealer Username Log ({stl.get('computer_name') or stl.get('malware_path') or f'#{idx + 1}'})"
                        add_breach({
                            "name": bname,
                            "date": str(stl.get("date_compromised") or ""),
                            "stealer_family": stl.get("malware_path") or "",
                            "computer_name": stl.get("computer_name") or "",
                            "os": stl.get("operating_system") or "",
                            "top_logins": stl.get("top_logins") or [],
                            "data_classes": ["infostealer_telemetry", "Usernames", "Passwords"],
                            "details": f"Hudson Rock Cavalier matched handle '{handle}' in compromised stealer log.",
                            "provider": "Hudson Rock Cavalier",
                        }, rel_type="stealer_exposure_on", conf=0.86, exp=f"Hudson Rock Cavalier username lookup matched '{handle}'.")
            except (SafeFetchError, json.JSONDecodeError):
                pass

            for b in self._query_hibp_domain_or_service(handle, is_domain=False):
                add_breach(b, rel_type="platform_breach_history", conf=0.80, exp=f"HIBP directory lists platform breach '{b['name']}' matching '{handle}'.")
            for b in self._query_xon_service(handle):
                add_breach(b, rel_type="platform_breach_history", conf=0.78, exp=f"XposedOrNot directory lists platform breach '{b['name']}' matching '{handle}'.")

        result.evidence.append(evidence(
            self.module_id,
            "Universal Breach & Infostealer Correlator",
            "https://haveibeenpwned.com/api/v3/breaches",
            {
                "target": clean,
                "sources_checked": sources_checked,
                "breaches_count": len(breaches_found),
                "breaches": breaches_found,
            },
            0.88,
            "third_party_reported",
        ))
        return result
