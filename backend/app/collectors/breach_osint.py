"""Exact-domain public service breach history from the XposedOrNot catalog."""
from __future__ import annotations

import json
from urllib.parse import quote, urlsplit

from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get
from app.services.breach_intel import build_breach_remediation
from app.services.xon_catalog import ENDPOINT as XON_CATALOG, canonical_domain, normalize_catalog


class UniversalBreachCollector(Collector):
    # Keep the existing ID for stored cases, reports, and portable bundles.
    module_id = "breach.universal"
    name = "Public service breach history"
    description = "Checks the public XposedOrNot catalog for historical incidents on the exact service domain."
    supported_types = ("domain", "url")
    reliability = 0.87
    rate_limit_rpm = 20
    source_url = XON_CATALOG
    data_freshness = "historical"
    cache_ttl_seconds = 0

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        clean = target.strip()
        is_url = clean.lower().startswith(("http://", "https://"))
        try:
            host = canonical_domain(urlsplit(clean).hostname if is_url else clean)
        except (ValueError, UnicodeError):
            result.warnings.append("Public service breach history requires a domain or website URL.")
            result.metadata["provider_outcome"] = "unsupported"
            return result

        url = f"{XON_CATALOG}?domain={quote(host, safe='')}"
        records = []
        try:
            status, _, body = safe_http_get(url, {"Accept": "application/json"}, max_bytes=3_000_000)
            if status == 200:
                records, partial = normalize_catalog(json.loads(body), host)
                outcome = "partial" if partial else ("matches_reported" if records else "no_match_reported")
            else:
                outcome = "rate_limited" if status == 429 else "provider_error"
        except (SafeFetchError, ValueError, UnicodeError):
            outcome = "provider_error"

        if outcome in {"partial", "rate_limited", "provider_error"}:
            result.warnings.append("XposedOrNot service catalog results were incomplete or unavailable.")
        result.metadata["provider_outcome"] = outcome
        for record in records:
            name = record["breach_id"]
            result.entities.append(entity("breach", name, name, {
                **record, "remediation": build_breach_remediation(record),
            }, 0.84))
            result.evidence.append(evidence(
                self.module_id, "XposedOrNot public service breach catalog", url,
                {**record, "matching_method": "exact_service_domain"},
                0.84, "third_party_reported", observation_tier="source_report",
                publication_at=record.get("added_date") or None,
            ))
            result.relationships.append({
                "source": clean,
                "source_type": "url" if is_url else "domain",
                "target": name,
                "target_type": "breach",
                "type": "platform_breach_history",
                "explanation": f"XposedOrNot reports a historical service incident for the exact domain {host}.",
                "confidence": 0.84,
                "verification_status": "third_party_reported",
                "evidence_indexes": [len(result.evidence) - 1],
            })

        result.evidence.append(evidence(
            self.module_id, "XposedOrNot public service breach catalog", url,
            {"target": host, "provider_outcome": outcome, "scope": "public_service_breach_history",
             "breaches_count": len(records)},
            0.84,
            "third_party_reported" if records or outcome == "no_match_reported" else "unverified",
            observation_tier="source_status",
        ))
        return result
