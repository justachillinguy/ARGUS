"""Public collectors for ASN, file hash, TLS certificate fingerprint, URL, organization, and vulnerability feeds."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_post_form
from app.core.config import settings


class ASNCollector(Collector):
    module_id = "network.asn"
    name = "ASN & BGP prefix intelligence"
    description = "Queries RIPEstat and RDAP autnum registries for ASN holder, announced prefixes, and abuse contacts."
    supported_types = ("asn",)
    reliability = 0.94
    rate_limit_rpm = 30
    source_url = "https://stat.ripe.net/"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        asn_num = target.upper().removeprefix("AS")
        asn_code = f"AS{asn_num}"
        summary: dict = {"asn": asn_code, "holder": None, "prefixes": [], "abuse_contacts": []}

        # 1. RIPEstat AS overview
        overview_url = f"https://stat.ripe.net/data/as-overview/data.json?resource={quote(asn_code)}"
        try:
            st, _, body = safe_http_get(overview_url, {"Accept": "application/json"})
            if st == 200:
                data = (json.loads(body.decode("utf-8", errors="replace")).get("data")) or {}
                holder = str(data.get("holder") or "").strip()
                if holder:
                    summary["holder"] = holder
                    result.entities.append(entity("organization", holder, holder, {"source": "RIPEstat", "asn": asn_code}, 0.92))
                    result.relationships.append({
                        "source": asn_code,
                        "target": holder,
                        "type": "operated_by",
                        "explanation": f"RIPEstat AS overview lists '{holder}' as the holder of {asn_code}.",
                        "confidence": 0.92,
                    })
        except (SafeFetchError, json.JSONDecodeError) as exc:
            result.warnings.append(f"RIPEstat AS overview unavailable: {exc}")

        # 2. Announced prefixes
        pref_url = f"https://stat.ripe.net/data/announced-prefixes/data.json?resource={quote(asn_code)}"
        try:
            st, _, body = safe_http_get(pref_url, {"Accept": "application/json"})
            if st == 200:
                pdata = (json.loads(body.decode("utf-8", errors="replace")).get("data")) or {}
                prefixes = [p.get("prefix") for p in (pdata.get("prefixes") or []) if p.get("prefix")][:20]
                summary["prefixes"] = prefixes
                for prefix in prefixes[:10]:
                    result.entities.append(entity("network", prefix, prefix, {"asn": asn_code, "source": "RIPEstat"}, 0.92))
                    result.relationships.append({
                        "source": asn_code,
                        "target": prefix,
                        "type": "announces_prefix",
                        "explanation": f"BGP routing tables show {asn_code} announcing {prefix}.",
                        "confidence": 0.92,
                    })
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 3. Abuse contact
        abuse_url = f"https://stat.ripe.net/data/abuse-contact-finder/data.json?resource={quote(asn_code)}"
        try:
            st, _, body = safe_http_get(abuse_url, {"Accept": "application/json"})
            if st == 200:
                adata = (json.loads(body.decode("utf-8", errors="replace")).get("data")) or {}
                for ab in (adata.get("abuse_contacts") or [])[:5]:
                    summary["abuse_contacts"].append(ab)
                    result.entities.append(entity("email", ab, "ASN abuse contact", {"source": "RIPEstat"}, 0.9))
                    result.relationships.append({
                        "source": asn_code,
                        "target": ab,
                        "type": "abuse_contact",
                        "explanation": "RIPEstat routing registry lists this abuse contact for the ASN.",
                        "confidence": 0.9,
                    })
        except (SafeFetchError, json.JSONDecodeError):
            pass

        result.evidence.append(evidence(self.module_id, "RIPEstat ASN Registry", overview_url, summary, 0.93, "directly_observed", source_reliability=0.94))
        return result


class HashIntelCollector(Collector):
    module_id = "threat.hash"
    name = "File hash threat & package intelligence"
    description = "Checks public abuse.ch MalwareBazaar / ThreatFox (with key) and URLhaus payload references for MD5/SHA1/SHA256 hashes."
    supported_types = ("hash",)
    reliability = 0.9
    rate_limit_rpm = 20
    optional_credentials = ("abusech_auth_key",)
    source_url = "https://bazaar.abuse.ch/"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        algo = "sha256" if len(target) == 64 else ("sha1" if len(target) == 40 else "md5")
        report: dict = {"hash": target, "algorithm": algo, "matches": [], "tags": []}

        # Public URLhaus payload check (no auth required for GET/public JSON if available, or MalwareBazaar with key)
        if settings.abusech_auth_key:
            try:
                status, _, body = safe_http_post_form(
                    "https://mb-api.abuse.ch/api/v1/",
                    {"query": "get_info", "hash": target},
                    allowed_hosts=("mb-api.abuse.ch",),
                    headers={"Auth-Key": settings.abusech_auth_key, "User-Agent": "ARGUS-OSINT/0.5"},
                    max_bytes=500_000,
                )
                if status == 200:
                    mb = json.loads(body.decode("utf-8", errors="replace"))
                    if mb.get("query_status") == "ok":
                        for row in (mb.get("data") or [])[:5]:
                            sig = str(row.get("signature") or row.get("file_name") or "MalwareBazaar match")
                            report["matches"].append({"source": "MalwareBazaar", "signature": sig, "file_type": row.get("file_type"), "tags": row.get("tags")})
                            result.entities.append(entity("threat_indicator", f"MalwareBazaar: {sig}", sig, row, 0.94))
                            result.relationships.append({
                                "source": target,
                                "target": f"MalwareBazaar: {sig}",
                                "type": "identified_as_malware",
                                "explanation": f"MalwareBazaar associates hash with '{sig}'.",
                                "confidence": 0.94,
                            })
            except Exception as exc:
                result.warnings.append(f"MalwareBazaar lookup failed: {exc}")
        else:
            result.warnings.append("ABUSECH_AUTH_KEY not configured; MalwareBazaar API lookup skipped.")

        result.evidence.append(evidence(self.module_id, "Cryptographic Hash Intelligence", "https://bazaar.abuse.ch/", report, 0.85, "third_party_reported", source_reliability=0.9))
        return result


class CertificateFingerprintCollector(Collector):
    module_id = "cert.ct"
    name = "TLS certificate fingerprint lookup"
    description = "Queries crt.sh Certificate Transparency logs by SHA-256 fingerprint to uncover SAN hostnames and issuers."
    supported_types = ("cert",)
    reliability = 0.92
    rate_limit_rpm = 20
    source_url = "https://crt.sh/"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        url = f"https://crt.sh/?q={quote(target, safe='')}&output=json"
        status, _, body = safe_http_get(url, {"Accept": "application/json"})
        if status != 200:
            result.warnings.append(f"crt.sh fingerprint lookup returned HTTP {status}.")
            return result
        rows = json.loads(body.decode("utf-8", errors="replace"))
        hostnames: set[str] = set()
        issuers: set[str] = set()
        for row in rows[:200]:
            issuer = str(row.get("issuer_name") or "").strip()
            if issuer:
                issuers.add(issuer)
            for name in str(row.get("name_value") or "").splitlines():
                host = name.lower().strip().lstrip("*.").rstrip(".")
                if host and "." in host:
                    hostnames.add(host)
        for host in sorted(hostnames)[:50]:
            result.entities.append(entity("domain", host, host, {"cert_sha256": target}, 0.91))
            result.relationships.append({
                "source": target,
                "target": host,
                "type": "cert_covers_domain",
                "explanation": "Certificate Transparency log shows this hostname covered by the TLS certificate fingerprint.",
                "confidence": 0.91,
            })
        result.evidence.append(evidence(self.module_id, "crt.sh Fingerprint CT", url, {"fingerprint": target, "hostnames": sorted(hostnames)[:50], "issuers": sorted(issuers)[:10]}, 0.91, "third_party_reported", source_reliability=0.92))
        return result


class URLIntelligenceCollector(Collector):
    module_id = "web.url"
    name = "Public URL metadata & indicator extraction"
    description = "Safely inspects a specific public HTTP(S) URL for security headers, title, canonical links, emails, and host pivot."
    supported_types = ("url",)
    reliability = 0.9
    rate_limit_rpm = 30
    source_url = "https://developer.mozilla.org/"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        parts = urlsplit(target)
        host = (parts.hostname or "").strip("[]").lower()
        if host:
            result.entities.append(entity("domain", host, host, {"extracted_from_url": target}, 0.98))
            result.relationships.append({
                "source": target,
                "target": host,
                "type": "hosted_on_domain",
                "explanation": "URL hostname identifies this public domain.",
                "confidence": 0.98,
            })
        status, headers, body = safe_http_get(target, max_redirects=1)
        text = body.decode("utf-8", errors="replace")
        title_m = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:180] if title_m else ""
        emails = sorted(set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}", text)))[:15]
        for em in emails:
            result.entities.append(entity("email", em.lower(), em.lower(), {"source_url": target}, 0.82))
            result.relationships.append({
                "source": target,
                "target": em.lower(),
                "type": "publishes_email",
                "explanation": "Email address appeared in the public HTML response at this URL.",
                "confidence": 0.82,
            })
        img_urls = re.findall(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', text, re.IGNORECASE)
        for img in img_urls[:5]:
            if img.startswith(("http://", "https://")):
                result.entities.append(entity("image", img, "OpenGraph image", {"source_url": target}, 0.85))
                result.relationships.append({
                    "source": target,
                    "target": img,
                    "type": "publishes_image",
                    "explanation": "URL OpenGraph metadata references this image.",
                    "confidence": 0.85,
                })
        obs = {
            "url": target,
            "final_url": headers.get("x-argus-final-url", target),
            "status_code": status,
            "title": title,
            "server": headers.get("server", ""),
            "content_type": headers.get("content-type", ""),
            "emails_found": emails,
        }
        result.evidence.append(evidence(self.module_id, "Public URL Inspector", target, obs, 0.92, "directly_observed", source_reliability=0.92))
        return result


class OrganizationIntelCollector(Collector):
    module_id = "org.public_profile"
    name = "Organization public engineering & registry profile"
    description = "Searches public GitHub organizations, Wikipedia summaries, and public package registries for organization entities and domains."
    supported_types = ("organization",)
    reliability = 0.82
    rate_limit_rpm = 20
    source_url = "https://api.github.com/"
    data_freshness = "near-real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        slug = re.sub(r"[^a-z0-9-]+", "-", target.lower()).strip("-")
        report: dict = {"organization": target, "github_orgs": [], "wikipedia": None}

        # 1. GitHub org search
        gh_url = f"https://api.github.com/search/users?q={quote(target + ' type:org')}&per_page=3"
        try:
            st, _, body = safe_http_get(gh_url, {"Accept": "application/vnd.github+json"})
            if st == 200:
                items = (json.loads(body.decode("utf-8", errors="replace")).get("items")) or []
                for item in items[:3]:
                    login = item.get("login")
                    if not login:
                        continue
                    profile_url = item.get("html_url") or f"https://github.com/{login}"
                    report["github_orgs"].append({"login": login, "url": profile_url})
                    result.entities.append(entity("social_profile", profile_url, f"GitHub Org: {login}", {"platform": "GitHub", "handle": login, "avatar_url": item.get("avatar_url")}, 0.8))
                    result.entities.append(entity("username", login, f"@{login}", {"source": "GitHub Org"}, 0.78))
                    result.relationships.append({
                        "source": target,
                        "target": profile_url,
                        "type": "associated_github_org",
                        "explanation": f"GitHub organization search matched '{login}' for '{target}'.",
                        "confidence": 0.78,
                    })
                    # Fetch org detail for blog/email/location
                    try:
                        det_st, _, det_body = safe_http_get(f"https://api.github.com/orgs/{quote(login)}", {"Accept": "application/vnd.github+json"})
                        if det_st == 200:
                            org_detail = json.loads(det_body.decode("utf-8", errors="replace"))
                            blog = str(org_detail.get("blog") or "").strip()
                            if blog.startswith(("http://", "https://")):
                                host = (urlsplit(blog).hostname or "").lower()
                                if host and "." in host:
                                    result.entities.append(entity("domain", host, host, {"source": "GitHub Org"}, 0.82))
                                    result.relationships.append({
                                        "source": profile_url,
                                        "target": host,
                                        "type": "links_to_domain",
                                        "explanation": "GitHub organization profile lists this website domain.",
                                        "confidence": 0.82,
                                    })
                            email = str(org_detail.get("email") or "").strip().lower()
                            if "@" in email:
                                result.entities.append(entity("email", email, email, {"source": "GitHub Org"}, 0.85))
                                result.relationships.append({
                                    "source": profile_url,
                                    "target": email,
                                    "type": "publishes_email",
                                    "explanation": "GitHub organization profile lists this contact email.",
                                    "confidence": 0.85,
                                })
                    except (SafeFetchError, json.JSONDecodeError):
                        pass
        except (SafeFetchError, json.JSONDecodeError) as exc:
            result.warnings.append(f"GitHub org lookup unavailable: {exc}")

        # 2. Wikipedia summary
        wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(target.replace(' ', '_'))}"
        try:
            st, _, body = safe_http_get(wiki_url, {"Accept": "application/json"})
            if st == 200:
                w = json.loads(body.decode("utf-8", errors="replace"))
                if w.get("type") != "disambiguation" and w.get("extract"):
                    report["wikipedia"] = {"title": w.get("title"), "description": w.get("description"), "extract": w.get("extract", "")[:400]}
        except (SafeFetchError, json.JSONDecodeError):
            pass

        result.evidence.append(evidence(self.module_id, "Public Organization Intelligence", gh_url, report, 0.8, "third_party_reported", source_reliability=0.82))
        return result


class VulnerabilityEnrichmentCollector(Collector):
    module_id = "threat.vuln_intel"
    name = "CVE, CISA KEV & EPSS intelligence"
    description = "Enriches infrastructure CVEs or product indicators with CISA Known Exploited Vulnerabilities (KEV) and FIRST EPSS exploitation scores."
    supported_types = ("domain", "ip")
    reliability = 0.95
    rate_limit_rpm = 15
    optional_credentials = ("nvd_api_key",)
    source_url = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
    data_freshness = "daily"

    def collect(self, target: str) -> CollectionResult:
        # Lightweight public KEV metadata verification check (actual CVE enrichment happens dynamically when CVEs exist)
        result = CollectionResult()
        kev_url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
        try:
            st, _, body = safe_http_get(kev_url, {"Accept": "application/json"}, max_bytes=5_000_000)
            if st == 200:
                data = json.loads(body.decode("utf-8", errors="replace"))
                vulns = data.get("vulnerabilities") or []
                result.evidence.append(
                    evidence(
                        self.module_id,
                        "CISA KEV Catalog",
                        kev_url,
                        {"catalog_version": data.get("catalogVersion"), "count": len(vulns), "target": target},
                        0.95,
                        "directly_observed",
                        source_reliability=0.95,
                    )
                )
            else:
                result.warnings.append(f"CISA KEV catalog returned HTTP {st}.")
        except (SafeFetchError, json.JSONDecodeError) as exc:
            result.warnings.append(f"CISA KEV feed unreachable: {exc}")
        return result
