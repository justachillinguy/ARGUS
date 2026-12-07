from concurrent.futures import ThreadPoolExecutor, as_completed
import ipaddress
import json
import socket
from urllib.parse import quote
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.core.config import settings
from app.services.ip_classification import classify_public_ip

COMMON_SERVICE_PORTS: tuple[tuple[int, str], ...] = (
    (21, "ftp"),
    (22, "ssh"),
    (25, "smtp"),
    (53, "dns"),
    (80, "http"),
    (110, "pop3"),
    (143, "imap"),
    (443, "https"),
    (465, "smtps"),
    (587, "submission"),
    (993, "imaps"),
    (995, "pop3s"),
    (3306, "mysql"),
    (3389, "rdp"),
    (5432, "postgres"),
    (6379, "redis"),
    (8080, "http-alt"),
    (8443, "https-alt"),
)


class IPGeolocationCollector(Collector):
    module_id = "ip.geolocation"
    name = "IP geolocation & ASN"
    description = "Resolves geographic location, coordinates, ISP, organization and ASN for a public IP."
    supported_types = ("ip",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        geo: dict = {}
        source_url = ""
        try:
            url = (
                f"http://ip-api.com/json/{quote(target, safe=':.')}"
                "?fields=status,message,country,countryCode,region,regionName,city,zip,lat,lon,timezone,isp,org,as,asname,reverse,mobile,proxy,hosting,query"
            )
            status, _, body = safe_http_get(url, {"Accept": "application/json"})
            if status == 200:
                payload = json.loads(body.decode("utf-8", errors="replace"))
                if payload.get("status") == "success":
                    source_url = url
                    geo = {
                        "country": payload.get("country"),
                        "country_code": payload.get("countryCode"),
                        "region": payload.get("regionName") or payload.get("region"),
                        "city": payload.get("city"),
                        "postal": payload.get("zip"),
                        "lat": payload.get("lat"),
                        "lon": payload.get("lon"),
                        "timezone": payload.get("timezone"),
                        "isp": payload.get("isp"),
                        "org": payload.get("org"),
                        "asn": payload.get("as"),
                        "as_name": payload.get("asname"),
                        "reverse": payload.get("reverse"),
                        "mobile": bool(payload.get("mobile")),
                        "proxy": bool(payload.get("proxy")),
                        "hosting": bool(payload.get("hosting")),
                    }
        except (SafeFetchError, json.JSONDecodeError):
            geo = {}

        if not geo:
            fallback_url = f"https://ipwho.is/{quote(target, safe=':.')}"
            status, _, body = safe_http_get(fallback_url, {"Accept": "application/json"})
            if status != 200:
                result.warnings.append(f"Geolocation lookup returned HTTP {status}.")
                return result
            payload = json.loads(body.decode("utf-8", errors="replace"))
            if not payload.get("success", False):
                result.warnings.append(payload.get("message") or "Geolocation provider returned no match.")
                return result
            conn = payload.get("connection") or {}
            tz = payload.get("timezone") or {}
            source_url = fallback_url
            asn_val = f"AS{conn['asn']} {conn.get('org', '')}".strip() if conn.get("asn") else ""
            geo = {
                "country": payload.get("country"),
                "country_code": payload.get("country_code"),
                "region": payload.get("region"),
                "city": payload.get("city"),
                "postal": payload.get("postal"),
                "lat": payload.get("latitude"),
                "lon": payload.get("longitude"),
                "timezone": tz.get("id") if isinstance(tz, dict) else tz,
                "isp": conn.get("isp"),
                "org": conn.get("org"),
                "asn": asn_val,
                "as_name": conn.get("domain"),
                "mobile": False,
                "proxy": False,
                "hosting": False,
            }

        lat, lon = geo.get("lat"), geo.get("lon")
        if lat is not None and lon is not None:
            geo["map_url"] = f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=12/{lat}/{lon}"

        loc_parts = [part for part in (geo.get("city"), geo.get("region"), geo.get("country")) if part]
        if loc_parts:
            loc_label = ", ".join(loc_parts)
            result.entities.append(entity("location", loc_label, "IP geolocation", geo, 0.85))
            result.relationships.append({
                "source": target,
                "target": loc_label,
                "type": "located_in",
                "explanation": "MaxMind/GeoIP databases map this public IP to this approximate geographic region (city-level IP geolocation is approximate).",
                "confidence": 0.85,
            })

        if geo.get("asn"):
            asn_text = str(geo["asn"]).strip()
            result.entities.append(entity("asn", asn_text, "Autonomous system", {"as_name": geo.get("as_name")}, 0.95))
            result.relationships.append({
                "source": target,
                "target": asn_text,
                "type": "announced_by",
                "explanation": "BGP/GeoIP routing data associates this IP address with this Autonomous System.",
                "confidence": 0.95,
            })

        org_name = (geo.get("org") or geo.get("isp") or "").strip()
        if org_name:
            result.entities.append(entity("organization", org_name, "ISP / Network operator", {"isp": geo.get("isp"), "hosting": geo.get("hosting"), "proxy": geo.get("proxy")}, 0.9))
            result.relationships.append({
                "source": target,
                "target": org_name,
                "type": "operated_by",
                "explanation": "The IP address block is attributed to this ISP or hosting organization.",
                "confidence": 0.9,
            })

        ip_class = classify_public_ip(
            target,
            org=geo.get("org"),
            isp=geo.get("isp"),
            asn=geo.get("asn"),
            as_name=geo.get("as_name"),
            hostnames=[geo["reverse"]] if geo.get("reverse") else None,
        )
        if ip_class["is_google_ip"]:
            geo["breach_status"] = "non_applicable"
            geo["breach_status_label"] = ip_class["breach_status_label"]
            geo["infrastructure_provider"] = "Google"
            result.entities.append(entity("ip", target, target, {
                "breach_status": "non_applicable",
                "breach_status_label": ip_class["breach_status_label"],
                "infrastructure_provider": "Google",
                "reasons": ip_class["reasons"],
            }, 0.98))
            result.warnings.append(f"Public IP {target} is addressed to Google infrastructure; breach attribution is Non-Applicable.")

        result.evidence.append(evidence(self.module_id, "Public IP Geolocation", source_url, geo, 0.9, "third_party_reported"))
        return result


class IPInternetDBCollector(Collector):
    module_id = "ip.internetdb"
    name = "Passive ports & CVE enrichment (InternetDB)"
    description = "Queries Shodan InternetDB for passively observed open ports, hostnames, CPEs and CVEs."
    supported_types = ("ip",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        url = f"https://internetdb.shodan.io/{quote(target, safe=':.')}"
        status, _, body = safe_http_get(url, {"Accept": "application/json"})
        if status == 404:
            result.warnings.append("InternetDB has no indexed records for this IP address.")
            return result
        if status != 200:
            result.warnings.append(f"InternetDB returned HTTP {status}.")
            return result
        data = json.loads(body.decode("utf-8", errors="replace"))
        ports = data.get("ports") or []
        cpes = data.get("cpes") or []
        vulns = data.get("vulns") or []
        hostnames = data.get("hostnames") or []
        tags = data.get("tags") or []
        ip_class = classify_public_ip(target, hostnames=hostnames)

        if ip_class["is_google_ip"]:
            data["breach_status"] = "non_applicable"
            data["breach_status_label"] = ip_class["breach_status_label"]
            data["infrastructure_provider"] = "Google"
            result.entities.append(entity("ip", target, target, {
                "breach_status": "non_applicable",
                "breach_status_label": ip_class["breach_status_label"],
                "infrastructure_provider": "Google",
                "reasons": ip_class["reasons"],
            }, 0.98))

        for port in ports[:50]:
            port_val = f"{port}/tcp"
            result.entities.append(entity("port", port_val, f"Observed port {port_val}", {"port": port, "source": "internetdb", "tags": tags}, 0.9))
            result.relationships.append({
                "source": target,
                "target": port_val,
                "type": "exposes_port",
                "explanation": "Passive InternetDB telemetry observed this open TCP port on the target IP.",
                "confidence": 0.9,
            })

        for cpe in cpes[:25]:
            result.entities.append(entity("technology", cpe, "Detected CPE fingerprint", {"cpe": cpe}, 0.85))
            result.relationships.append({
                "source": target,
                "target": cpe,
                "type": "runs_software",
                "explanation": "InternetDB associates this Common Platform Enumeration (CPE) fingerprint with the IP.",
                "confidence": 0.85,
            })

        if not ip_class["is_google_ip"]:
            for cve in vulns[:30]:
                result.entities.append(entity("vulnerability", cve, f"Potential {cve}", {"cve": cve, "source": "internetdb"}, 0.7))
                result.relationships.append({
                    "source": target,
                    "target": cve,
                    "type": "associated_cve",
                    "explanation": "InternetDB lists this CVE based on banner/CPE inference; patch status is not actively verified.",
                    "confidence": 0.7,
                })
        elif vulns:
            result.warnings.append(f"Suppressed {len(vulns)} shared InternetDB CVE tag(s) because {target} is addressed to Google infrastructure (Non-Applicable for user breach attribution).")

        for host in hostnames[:25]:
            result.entities.append(entity("domain", host, "Associated hostname", {"source": "internetdb"}, 0.85))
            result.relationships.append({
                "source": target,
                "target": host,
                "type": "resolves_hostname",
                "explanation": "InternetDB recorded this hostname resolving to the IP address.",
                "confidence": 0.85,
            })

        result.evidence.append(evidence(self.module_id, "Shodan InternetDB", url, data, 0.9, "third_party_reported"))
        return result


def _probe_tcp_port(ip_str: str, port: int, service: str) -> dict | None:
    sock = None
    try:
        family = socket.AF_INET6 if ":" in ip_str else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(1.2)
        if sock.connect_ex((ip_str, port)) != 0:
            return None
        banner = ""
        try:
            sock.settimeout(0.8)
            if port in {80, 8080}:
                sock.sendall(f"HEAD / HTTP/1.0\r\nHost: {ip_str}\r\n\r\n".encode("ascii"))
                raw = sock.recv(256)
            elif port in {21, 22, 25, 110, 143, 587}:
                raw = sock.recv(200)
            else:
                raw = b""
            if raw:
                banner = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in raw.decode("utf-8", errors="replace")).strip()[:180]
        except OSError:
            banner = ""
        return {"port": port, "protocol": "tcp", "service": service, "banner": banner}
    except OSError:
        return None
    finally:
        if sock:
            try:
                sock.close()
            except OSError:
                pass


class IPOpenPortsCollector(Collector):
    module_id = "ip.ports"
    name = "Common open ports check"
    description = "Checks standard common TCP service ports on globally routable public IPs and records observed banners."
    supported_types = ("ip",)
    risk = "active_light"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        parsed = ipaddress.ip_address(target)
        if not parsed.is_global:
            raise ValueError("Refusing port check on a non-global IP address.")
        if not settings.enable_active_port_checks:
            result.warnings.append("Active port checks are disabled by server configuration.")
            return result

        open_ports: list[dict] = []
        with ThreadPoolExecutor(max_workers=9) as pool:
            futures = [pool.submit(_probe_tcp_port, str(parsed), port, svc) for port, svc in COMMON_SERVICE_PORTS]
            for fut in as_completed(futures):
                found = fut.result()
                if found:
                    open_ports.append(found)

        open_ports.sort(key=lambda item: item["port"])
        for item in open_ports:
            port_val = f"{item['port']}/tcp"
            label = f"Port {port_val} ({item['service']})"
            result.entities.append(entity("port", port_val, label, item, 0.98))
            result.relationships.append({
                "source": target,
                "target": port_val,
                "type": "open_port_observed",
                "explanation": f"TCP handshake succeeded on common port {item['port']} ({item['service']}).",
                "confidence": 0.98,
            })

        result.evidence.append(evidence(
            self.module_id,
            "TCP common-port check",
            f"tcp://{target}",
            {"checked_ports": [p for p, _ in COMMON_SERVICE_PORTS], "open_ports": open_ports},
            0.98,
        ))
        if not open_ports:
            result.warnings.append("No common TCP ports responded within timeout.")
        return result
