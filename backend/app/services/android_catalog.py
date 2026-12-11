"""Public status of the canonical server catalog on embedded Android."""
from app.collectors.registry import public_module_catalog

_PARITY = {
    "domain.dns": ("live", "Public A, AAAA, MX and TXT; no host is contacted."),
    "domain.rdap": ("limited", "Public .com, .net and .org registration metadata only; no contact records."),
    "network.rdap": ("limited", "Public IP registry status and allocation label; no contact records."),
    "github.deep": ("limited", "Public metadata for an explicit organization or repository; no people or secrets search."),
    "apps.store": ("limited", "Public US App Store listing by exact numeric ID; no account or developer search."),
    "google.assetlinks": ("limited", "Published HTTPS Android App Links and package names only."),
    "breach.universal": ("limited", "Exact public service-domain breach history from XposedOrNot; no individual account checks."),
    "email.dns": ("live", "MX, SPF and DMARC only. The mailbox is never sent or checked."),
    "network.asn": ("limited", "RIPEstat holder and route visibility; no bulk prefix expansion."),
    "org.public_profile": ("limited", "Exact registry name, or explicit GitHub organization or repository."),
    "web.url": ("limited", "Hostname DNS and archived homepage availability; no page fetch."),
    "threat.hash": ("limited", "CIRCL known-file MD5 or SHA-1 lookup; not a malware verdict."),
    "crypto.blockchain": ("limited", "Public Bitcoin mainnet confirmed totals only; no counterparties."),
    "image.metadata": ("offline", "Owned local upload properties and SHA-256; no reverse search."),
    "phone.intel": ("offline", "Numbering-plan metadata on device; no subscriber or location lookup."),
}
_SCOPE_RESTRICTED = {
    "ip.ports", "ip.internetdb", "threat.vuln_intel", "email.breaches",
    "email.platforms", "username.connections", "social.deep_extract", "name.identity",
    "google.gaia", "dorks.osint_search",
}
_EXTERNAL_PROVIDERS = {"apps.google_ecosystem", "threat.intel", "social.search",
                       "username.platforms", "github.deep", "google.drive", "web.mentions"}


def collector_coverage() -> list[dict]:
    coverage = []
    for row in public_module_catalog():
        ident = row["id"]
        if ident in _PARITY:
            status, details = _PARITY[ident]
        elif ident in _SCOPE_RESTRICTED:
            status, details = "unavailable", "Not part of the standalone target and source permissions."
        elif ident in _EXTERNAL_PROVIDERS:
            status, details = "unavailable", "No reviewed standalone provider integration for this module."
        else:
            status, details = "unavailable", "This server module is not integrated into the embedded worker."
        coverage.append({"id": ident, "name": row["name"], "targets": row["supported_types"],
                         "status": status, "details": details})
    return coverage
