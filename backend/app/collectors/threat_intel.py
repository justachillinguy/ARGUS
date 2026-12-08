import ipaddress
import json
from urllib.parse import quote
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_post_json
from app.core.config import settings
from app.services.ip_classification import classify_public_ip


class ThreatIntelCollector(Collector):
    module_id = "threat.intel"
    name = "Threat intelligence & IOC reputation"
    description = "Checks AlienVault OTX threat pulses, Feodo Tracker botnet C2s, Tor exit lists, RIPEstat abuse contacts and optional abuse.ch ThreatFox."
    supported_types = ("ip", "domain")

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        is_ip = False
        otx_type = "domain"
        try:
            parsed_ip = ipaddress.ip_address(target)
            is_ip = True
            otx_type = "IPv6" if parsed_ip.version == 6 else "IPv4"
        except ValueError:
            is_ip = False

        ip_class = classify_public_ip(target) if is_ip else {"is_google_ip": False, "breach_status": "applicable", "breach_status_label": None, "reasons": []}
        report: dict = {
            "target": target,
            "is_ip": is_ip,
            "breach_status": ip_class["breach_status"],
            "breach_status_label": ip_class["breach_status_label"],
            "pulses": [],
            "flags": [],
            "abuse_contacts": [],
        }

        if ip_class["is_google_ip"]:
            result.entities.append(entity("ip", target, target, {
                "breach_status": "non_applicable",
                "breach_status_label": ip_class["breach_status_label"],
                "infrastructure_provider": "Google",
                "reasons": ip_class["reasons"],
            }, 0.98))
            result.warnings.append(f"Public IP {target} is addressed to Google infrastructure; threat/breach exposure is marked Non-Applicable.")

        # 1. AlienVault OTX public threat pulses
        otx_url = f"https://otx.alienvault.com/api/v1/indicators/{otx_type}/{quote(target, safe=':.')}/general"
        if not ip_class["is_google_ip"]:
            try:
                headers = {"Accept": "application/json"}
                if settings.otx_api_key:
                    headers["X-OTX-API-KEY"] = settings.otx_api_key
                st, _, body = safe_http_get(otx_url, headers, max_bytes=2_500_000)
                if st == 200:
                    otx = json.loads(body.decode("utf-8", errors="replace"))
                    pulse_info = otx.get("pulse_info") or {}
                    pulses = pulse_info.get("pulses") or []
                    report["otx_pulse_count"] = int(pulse_info.get("count") or len(pulses))
                    report["reputation"] = otx.get("reputation")
                    for p in pulses[:12]:
                        pname = str(p.get("name") or "").strip()
                        if not pname:
                            continue
                        report["pulses"].append({"name": pname, "tags": (p.get("tags") or [])[:6], "created": p.get("created")})
                        result.entities.append(entity("threat_indicator", pname, f"OTX Pulse: {pname[:48]}", {"source": "AlienVault OTX", "tags": p.get("tags") or []}, 0.78))
                        result.relationships.append({
                            "source": target,
                            "target": pname,
                            "type": "listed_in_pulse",
                            "explanation": "AlienVault OTX community threat pulse references this indicator.",
                            "confidence": 0.78,
                        })
            except (SafeFetchError, json.JSONDecodeError):
                pass

        # 2. IP-specific threat feeds & RIPEstat abuse contacts
        if is_ip:
            # RIPEstat abuse contact finder
            try:
                ripe_url = f"https://stat.ripe.net/data/abuse-contact-finder/data.json?resource={quote(target, safe=':.')}"
                st, _, body = safe_http_get(ripe_url, {"Accept": "application/json"})
                if st == 200:
                    rdata = (json.loads(body.decode("utf-8", errors="replace")).get("data")) or {}
                    for ab in rdata.get("abuse_contacts") or []:
                        report["abuse_contacts"].append(ab)
                        result.entities.append(entity("email", ab, "Network abuse contact", {"source": "RIPEstat"}, 0.95))
                        result.relationships.append({
                            "source": target,
                            "target": ab,
                            "type": "abuse_contact",
                            "explanation": "RIPEstat authoritative routing registry lists this abuse contact for the IP prefix.",
                            "confidence": 0.95,
                        })
            except (SafeFetchError, json.JSONDecodeError):
                pass

            # Feodo Tracker botnet C2 check (skip non-applicable shared Google infra)
            if not ip_class["is_google_ip"]:
                try:
                    st, _, body = safe_http_get("https://feodotracker.abuse.ch/downloads/ipblocklist_recommended.json", {"Accept": "application/json"})
                    if st == 200:
                        rows = json.loads(body.decode("utf-8", errors="replace"))
                        for row in rows:
                            if row.get("ip_address") == target:
                                malware = row.get("malware") or "Botnet C2"
                                flag_val = f"FeodoTracker: {malware}"
                                report["flags"].append(flag_val)
                                result.entities.append(entity("threat_indicator", flag_val, flag_val, row, 0.95))
                                result.relationships.append({
                                    "source": target,
                                    "target": flag_val,
                                    "type": "flagged_as_c2",
                                    "explanation": f"abuse.ch Feodo Tracker lists this IP as a {malware} command-and-control server.",
                                    "confidence": 0.95,
                                })
                except (SafeFetchError, json.JSONDecodeError):
                    pass

                # Tor Project bulk exit node check
                try:
                    st, _, body = safe_http_get("https://check.torproject.org/torbulkexitlist")
                    if st == 200:
                        exits = set(body.decode("utf-8", errors="replace").splitlines())
                        if target in exits:
                            report["flags"].append("Tor Exit Node")
                            result.entities.append(entity("threat_indicator", "Tor Exit Node", "Tor Exit Node", {"source": "torproject.org"}, 0.98))
                            result.relationships.append({
                                "source": target,
                                "target": "Tor Exit Node",
                                "type": "observed_as",
                                "explanation": "The Tor Project public bulk exit list currently includes this IP address.",
                                "confidence": 0.98,
                            })
                except SafeFetchError:
                    pass

        # 3. Optional ThreatFox (abuse.ch) if AUTH key configured
        if settings.abusech_auth_key and not ip_class["is_google_ip"]:
            try:
                status, _, body = safe_http_post_json(
                    "https://threatfox-api.abuse.ch/api/v1/",
                    {"query": "search_ioc", "search_term": target},
                    allowed_hosts=("threatfox-api.abuse.ch",),
                    headers={"Auth-Key": settings.abusech_auth_key, "User-Agent": "ARGUS-OSINT/0.4"},
                    max_bytes=500_000,
                )
                if status == 200:
                    tfox = json.loads(body.decode("utf-8", errors="replace"))
                    for row in (tfox.get("data") or [])[:10]:
                        mal = row.get("malware_printable") or row.get("threat_type") or "ThreatFox IOC"
                        report["flags"].append(f"ThreatFox: {mal}")
                        result.entities.append(entity("threat_indicator", f"ThreatFox: {mal}", f"ThreatFox: {mal}", row, 0.92))
                        result.relationships.append({
                            "source": target,
                            "target": f"ThreatFox: {mal}",
                            "type": "flagged_in_threatfox",
                            "explanation": "abuse.ch ThreatFox matches this indicator.",
                            "confidence": 0.92,
                        })
            except Exception:
                pass

        result.evidence.append(evidence(self.module_id, "Threat intelligence & IOC feeds", otx_url, report, 0.9, "third_party_reported"))
        return result
