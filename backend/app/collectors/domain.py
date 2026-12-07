import json
import re
import ipaddress
from datetime import datetime, timezone
from urllib.parse import quote, urljoin, urlsplit
import dns.resolver
import dns.reversename
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import safe_http_get, safe_tls_inspect, SafeFetchError
from app.services.ip_classification import classify_public_ip


def _dns_query(name: str, record_type: str) -> list[str]:
    try:
        answers = dns.resolver.resolve(name, record_type, lifetime=5)
        values = []
        for item in answers:
            if record_type.upper() == "TXT" and getattr(item, "strings", None):
                values.append(b"".join(item.strings).decode("utf-8", errors="replace"))
            else:
                values.append(str(item).rstrip("."))
        return values
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout):
        return []


class DNSCollector(Collector):
    module_id = "domain.dns"
    name = "DNS records"
    description = "Resolves public DNS records (A, AAAA, MX, NS, TXT, CAA)."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        records = {kind: _dns_query(target, kind) for kind in ("A", "AAAA", "MX", "NS", "TXT", "CAA")}
        records["A"] = sorted(set(records["A"]))
        records["AAAA"] = sorted(set(records["AAAA"]))
        for ip in records["A"] + records["AAAA"]:
            if not ipaddress.ip_address(ip).is_global:
                result.warnings.append("A non-public DNS answer was observed and omitted from entity expansion.")
                continue
            result.entities.append(entity("ip", ip, "Public IP address", {"discovered_by": self.module_id}, 0.99))
            result.relationships.append({"source": target, "target": ip, "type": "resolves_to", "explanation": "The domain returned this address in a DNS response. Shared hosting does not establish common ownership.", "confidence": 0.99})
        for ns in records["NS"]:
            result.entities.append(entity("nameserver", ns, "Nameserver", {}, 0.99))
            result.relationships.append({"source": target, "target": ns, "type": "uses_nameserver", "explanation": "The domain's authoritative NS record points to this nameserver.", "confidence": 0.99})
        if any(records.values()):
            result.evidence.append(evidence(self.module_id, "DNS resolution", "https://dns.google/", records, 0.99))
        else:
            result.warnings.append("No DNS records were returned by the configured resolver.")
        return result


class RDAPCollector(Collector):
    module_id = "domain.rdap"
    name = "Domain registration (RDAP)"
    description = "Queries the public RDAP bootstrap service for registration metadata."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        url = f"https://rdap.org/domain/{quote(target, safe='.-')}"
        status, headers, body = safe_http_get(url, {"Accept": "application/rdap+json, application/json"}, max_redirects=3)
        if status != 200:
            result.warnings.append(f"RDAP returned HTTP {status}.")
            return result
        data = json.loads(body.decode("utf-8", errors="replace"))
        nameservers = sorted({item.get("ldhName", "").lower().rstrip(".") for item in data.get("nameservers", []) if item.get("ldhName")})
        events = [{"action": item.get("eventAction"), "date": item.get("eventDate")} for item in data.get("events", [])]
        summary = {
            "handle": data.get("handle"),
            "status": data.get("status", []),
            "nameservers": nameservers,
            "events": events,
            "entities": [{"roles": item.get("roles", []), "handle": item.get("handle")} for item in data.get("entities", [])],
        }
        for ns in nameservers:
            result.entities.append(entity("nameserver", ns, "Nameserver", {}, 0.95))
            result.relationships.append({"source": target, "target": ns, "type": "registered_nameserver", "explanation": "RDAP lists this nameserver for the domain.", "confidence": 0.95})
        result.evidence.append(evidence(self.module_id, "RDAP", headers.get("x-argus-final-url", url), summary, 0.95))
        return result


class CertificateTransparencyCollector(Collector):
    module_id = "domain.ct"
    name = "Certificate transparency"
    description = "Looks up publicly logged TLS certificates at crt.sh."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        url = f"https://crt.sh/?q={quote('%.' + target, safe='')}&output=json"
        status, _, body = safe_http_get(url, {"Accept": "application/json"})
        if status != 200:
            result.warnings.append(f"Certificate transparency lookup returned HTTP {status}.")
            return result
        rows = json.loads(body.decode("utf-8", errors="replace"))
        hostnames = set()
        for row in rows[:500]:
            for hostname in str(row.get("name_value", "")).splitlines():
                hostname = hostname.lower().strip().lstrip("*.").rstrip(".")
                if hostname == target or hostname.endswith("." + target):
                    if len(hostnames) < 200:
                        hostnames.add(hostname)
        for hostname in sorted(hostnames):
            result.entities.append(entity("subdomain", hostname, "Certificate hostname", {"source": "certificate_transparency"}, 0.9))
            result.relationships.append({"source": target, "target": hostname, "type": "certificate_name", "explanation": "The hostname appeared in a publicly logged TLS certificate associated with this domain; this alone does not prove current control.", "confidence": 0.9})
        result.evidence.append(evidence(self.module_id, "crt.sh certificate transparency", url, {"matching_hostnames": sorted(hostnames), "rows_examined": min(len(rows), 500)}, 0.9, "third_party_reported"))
        return result


class TLSCollector(Collector):
    module_id = "domain.tls"
    name = "TLS certificate"
    description = "Inspects the public TLS certificate on port 443 without scanning."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        tls_result = safe_tls_inspect(target)
        cert_info = tls_result["certificate"]
        cipher = tls_result["cipher"]
        subject = [[f"{key}={value}" for key, value in group] for group in cert_info.get("subject", [])]
        issuer = [[f"{key}={value}" for key, value in group] for group in cert_info.get("issuer", [])]
        sans = [value for kind, value in cert_info.get("subjectAltName", []) if kind == "DNS"]
        summary = {
            "subject": subject,
            "issuer": issuer,
            "not_before": cert_info.get("notBefore"),
            "not_after": cert_info.get("notAfter"),
            "subject_alt_names": sans[:100],
            "cipher": cipher[0] if cipher else None,
            "tls_version": tls_result["tls_version"],
        }
        result.evidence.append(evidence(self.module_id, "Live TLS handshake", f"https://{target}/", summary, 0.99))
        for group in cert_info.get("subject", []):
            for key, value in group:
                if key == "organizationName" and value:
                    result.entities.append(entity("organization", value, "TLS certificate organization", {"source": "tls_subject"}, 0.92))
                    result.relationships.append({"source": target, "target": value, "type": "certified_for_org", "explanation": "The live TLS certificate Subject lists this organizationName.", "confidence": 0.92})
        for name in sans[:100]:
            clean = name.lower().lstrip("*.")
            if clean and clean != target:
                result.entities.append(entity("subdomain", clean, "TLS subject alternative name", {}, 0.9))
                result.relationships.append({"source": target, "target": clean, "type": "tls_san", "explanation": "The live TLS certificate presented by the target includes this Subject Alternative Name.", "confidence": 0.9})
        return result


class WebMetadataCollector(Collector):
    module_id = "web.metadata"
    name = "Website metadata & headers"
    description = "Fetches the public homepage once and records headers and basic metadata."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        status, headers, body = safe_http_get(f"https://{target}/")
        if status in {301, 302, 303, 307, 308}:
            result.warnings.append(f"Homepage redirects to {headers.get('location', '(location not supplied)')}; redirect was not followed.")
        text = body.decode("utf-8", errors="replace")
        meta = {}
        title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
        if title_match:
            meta["title"] = re.sub(r"\s+", " ", title_match.group(1)).strip()[:300]
        for key in ("description", "generator"):
            match = re.search(rf'<meta[^>]+name=["\']{key}["\'][^>]+content=["\']([^"\']*)', text, re.I)
            if match:
                meta[key] = match.group(1)[:500]
        security_headers = {key: headers.get(key) for key in (
            "strict-transport-security", "content-security-policy", "x-content-type-options",
            "x-frame-options", "referrer-policy", "permissions-policy", "server", "content-type"
        ) if headers.get(key)}
        normalized = {"http_status": status, "metadata": meta, "headers": security_headers, "bytes_read": len(body)}
        result.evidence.append(evidence(self.module_id, "Public website response", f"https://{target}/", normalized, 0.99))
        if meta.get("generator"):
            result.entities.append(entity("technology", meta["generator"], "Published generator metadata", {}, 0.75))
            result.relationships.append({"source": target, "target": meta["generator"], "type": "declares_technology", "explanation": "The homepage metadata declares this generator; it may be absent or misleading.", "confidence": 0.75})
        return result

class IPCatalogCollector(Collector):
    module_id = "network.rdap"
    name = "Public IP registration"
    description = "Looks up public IP allocation data via RDAP; performs no port scanning."
    supported_types = ("ip",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        url = f"https://rdap.org/ip/{quote(target, safe=':.')}"
        status, response_headers, body = safe_http_get(url, {"Accept": "application/rdap+json, application/json"}, max_redirects=3)
        if status != 200:
            result.warnings.append(f"IP RDAP returned HTTP {status}.")
            return result
        data = json.loads(body.decode("utf-8", errors="replace"))
        summary = {
            "name": data.get("name"),
            "handle": data.get("handle"),
            "country": data.get("country"),
            "start_address": data.get("startAddress"),
            "end_address": data.get("endAddress"),
            "type": data.get("type"),
            "status": data.get("status", []),
            "events": [{"action": e.get("eventAction"), "date": e.get("eventDate")} for e in data.get("events", [])],
        }
        if data.get("name"):
            result.entities.append(entity("network", data["name"], "Registered network", summary, 0.9))
            result.relationships.append({"source": target, "target": data["name"], "type": "allocated_within", "explanation": "RDAP places this IP within the returned registration range. This is registration attribution, not proof of a website operator's identity.", "confidence": 0.9})
        result.evidence.append(evidence(self.module_id, "IP RDAP", response_headers.get("x-argus-final-url", url), summary, 0.95))
        ptr_val = ""
        try:
            reverse_name = dns.reversename.from_address(target)
            ptr_records = _dns_query(str(reverse_name), "PTR")
            if ptr_records:
                ptr_val = ptr_records[0].rstrip(".")
                result.entities.append(entity("domain", ptr_val, "Reverse DNS name", {"record_type": "PTR"}, 0.8))
                result.relationships.append({"source": target, "target": ptr_val, "type": "reverse_dns", "explanation": "The IP's reverse DNS lookup returned this PTR hostname; it does not establish ownership.", "confidence": 0.8})
                result.evidence.append(evidence(self.module_id, "Reverse DNS", "https://dns.google/", {"ip": target, "ptr": ptr_val}, 0.8))
        except (ValueError, dns.exception.DNSException):
            pass

        ip_class = classify_public_ip(target, rdap_name=data.get("name"), hostnames=[ptr_val] if ptr_val else None)
        if ip_class["is_google_ip"]:
            result.entities.append(entity("ip", target, target, {
                "breach_status": "non_applicable",
                "breach_status_label": ip_class["breach_status_label"],
                "infrastructure_provider": "Google",
                "reasons": ip_class["reasons"],
            }, 0.98))
        return result


class EmailDNSCollector(Collector):
    module_id = "email.dns"
    name = "Email domain configuration"
    description = "Validates syntax and checks public MX, SPF and DMARC DNS records."
    supported_types = ("email",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        domain = target.rsplit("@", 1)[1].lower()
        records = {
            "MX": _dns_query(domain, "MX"),
            "SPF": [txt for txt in _dns_query(domain, "TXT") if txt.lower().startswith("v=spf1")],
            "DMARC": [txt for txt in _dns_query("_dmarc." + domain, "TXT") if txt.lower().startswith("v=dmarc1")],
        }
        result.entities.append(entity("domain", domain, "Email domain", {}, 1.0))
        result.relationships.append({"source": target, "target": domain, "type": "uses_email_domain", "explanation": "The email address syntax contains this domain; no mailbox ownership is verified.", "confidence": 1.0})
        result.evidence.append(evidence(self.module_id, "Public DNS", "https://dns.google/", records, 0.99))
        if not records["MX"]:
            result.warnings.append("No MX records found for the email domain.")
        return result


SOCIAL_URL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("github", re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/?$", re.I)),
    ("x", re.compile(r"^https?://(?:www\.)?(?:twitter\.com|x\.com)/([A-Za-z0-9_]{1,15})/?$", re.I)),
    ("linkedin", re.compile(r"^https?://(?:www\.)?linkedin\.com/(?:in|company)/([A-Za-z0-9._-]+)/?$", re.I)),
    ("instagram", re.compile(r"^https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{2,30})/?$", re.I)),
    ("facebook", re.compile(r"^https?://(?:www\.)?facebook\.com/([A-Za-z0-9.]{3,50})/?$", re.I)),
    ("youtube", re.compile(r"^https?://(?:www\.)?youtube\.com/(@?[A-Za-z0-9._-]{2,64})/?$", re.I)),
    ("tiktok", re.compile(r"^https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9._]{2,30})/?$", re.I)),
    ("telegram", re.compile(r"^https?://(?:www\.)?t\.me/([A-Za-z0-9_]{3,32})/?$", re.I)),
    ("bluesky", re.compile(r"^https?://(?:www\.)?bsky\.app/profile/([A-Za-z0-9.-]+)/?$", re.I)),
    ("threads", re.compile(r"^https?://(?:www\.)?threads\.net/@([A-Za-z0-9._]{2,30})/?$", re.I)),
    ("discord", re.compile(r"^https?://(?:www\.)?(?:discord\.gg|discord\.com/invite)/([A-Za-z0-9-]+)$", re.I)),
)
IGNORED_SOCIAL_HANDLES = {"intent", "share", "sharer", "home", "login", "signup", "explore", "search", "about", "privacy", "terms", "help", "watch", "channel"}
EMAIL_LINK_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})", re.I)


class WebSocialCollector(Collector):
    module_id = "web.social"
    name = "Website social links & images"
    description = "Extracts public social media links, contact emails, and published image assets from the target website."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        status, headers, body = safe_http_get(f"https://{target}/", max_redirects=2)
        final_url = headers.get("x-argus-final-url", f"https://{target}/")
        if status >= 400:
            result.warnings.append(f"Homepage returned HTTP {status}.")
            return result
        text = body.decode("utf-8", errors="replace")

        hrefs = re.findall(r'href=["\']([^"\']+)["\']', text, re.I)
        social_found: list[dict] = []
        seen_social: set[str] = set()
        for raw_href in hrefs:
            cleaned = raw_href.split("#", 1)[0].split("?", 1)[0].strip()
            for platform, pattern in SOCIAL_URL_PATTERNS:
                match = pattern.fullmatch(cleaned)
                if not match:
                    continue
                handle = match.group(1)
                if handle.lower() in IGNORED_SOCIAL_HANDLES:
                    continue
                canonical = f"{platform}:{handle.lower()}"
                if canonical in seen_social:
                    continue
                seen_social.add(canonical)
                social_found.append({"platform": platform, "handle": handle, "url": cleaned})
                result.entities.append(entity("social_profile", cleaned, f"{platform.title()} (@{handle})", {"platform": platform, "handle": handle, "url": cleaned}, 0.9))
                result.relationships.append({
                    "source": target,
                    "target": cleaned,
                    "type": "links_to_social",
                    "explanation": "The target website's public HTML links to this social media profile.",
                    "confidence": 0.9,
                })
                if len(social_found) >= 25:
                    break

        emails_found = sorted({m.lower() for m in EMAIL_LINK_RE.findall(text)})[:15]
        for addr in emails_found:
            result.entities.append(entity("email", addr, "Published contact email", {"source_url": final_url}, 0.95))
            result.relationships.append({
                "source": target,
                "target": addr,
                "type": "publishes_email",
                "explanation": "The target website publishes this mailto: contact email address.",
                "confidence": 0.95,
            })

        image_urls: list[str] = []
        for pattern in (
            r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
            r'<link[^>]+rel=["\'](?:icon|shortcut icon|apple-touch-icon)["\'][^>]+href=["\']([^"\']+)["\']',
            r'<img[^>]+src=["\']([^"\']+)["\']',
        ):
            for candidate in re.findall(pattern, text, re.I):
                resolved = urljoin(final_url, candidate.strip())
                parts = urlsplit(resolved)
                if parts.scheme in {"http", "https"} and resolved not in image_urls:
                    image_urls.append(resolved)
                if len(image_urls) >= 8:
                    break

        for img_url in image_urls[:8]:
            result.entities.append(entity("image", img_url, "Website image asset", {"image_url": img_url, "source_page": final_url}, 0.85))
            result.relationships.append({
                "source": target,
                "target": img_url,
                "type": "publishes_image",
                "explanation": "Public metadata or HTML on the target website references this image URL.",
                "confidence": 0.85,
            })

        result.evidence.append(evidence(
            self.module_id,
            "Website social & media extraction",
            final_url,
            {"social_profiles": social_found, "emails": emails_found, "images": image_urls[:8]},
            0.9,
        ))
        return result
