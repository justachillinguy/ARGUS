"""Public IP attribution and shared-infrastructure safeguards (e.g., Google LLC / Google Public DNS)."""
from __future__ import annotations

import ipaddress
from typing import Any


# Official published Google LLC & Google Public DNS IPv4/IPv6 ranges
GOOGLE_INFRA_CIDRS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "8.8.8.0/24",
        "8.8.4.0/24",
        "8.34.208.0/20",
        "8.35.192.0/20",
        "34.0.0.0/9",
        "35.184.0.0/13",
        "64.233.160.0/19",
        "66.102.0.0/20",
        "66.249.64.0/19",
        "72.14.192.0/18",
        "74.125.0.0/16",
        "108.177.0.0/17",
        "142.250.0.0/15",
        "172.217.0.0/16",
        "172.253.0.0/16",
        "173.194.0.0/16",
        "209.85.128.0/17",
        "216.58.192.0/19",
        "216.239.32.0/19",
        "2001:4860::/32",
        "2404:6800::/32",
        "2607:f8b0::/32",
        "2800:3f0::/32",
        "2a00:1450::/32",
        "2c0f:fb50::/32",
    )
)

GOOGLE_ASNS: frozenset[str] = frozenset({
    "AS15169",
    "AS19527",
    "AS36040",
    "AS139070",
    "AS139190",
    "AS396982",
    "AS45566",
})

GOOGLE_HOSTNAME_SUFFIXES: tuple[str, ...] = (
    "dns.google",
    ".dns.google",
    ".1e100.net",
    ".google.com",
    ".googleusercontent.com",
    ".goog",
    ".gvt1.com",
    ".gstatic.com",
)


def _norm_asn(raw: str | None) -> str:
    text = str(raw or "").strip().upper()
    if not text:
        return ""
    token = text.split()[0]
    if token.isdigit():
        return f"AS{token}"
    return token


def classify_public_ip(
    ip_str: str,
    *,
    org: str | None = None,
    isp: str | None = None,
    asn: str | None = None,
    as_name: str | None = None,
    rdap_name: str | None = None,
    hostnames: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Determine if a public IP is addressed to Google infrastructure where breach attribution is Non-Applicable."""
    reasons: list[str] = []

    try:
        ip_obj = ipaddress.ip_address(str(ip_str).strip())
        for net in GOOGLE_INFRA_CIDRS:
            if ip_obj.version == net.version and ip_obj in net:
                reasons.append(f"IP falls within published Google range {net}")
                break
    except ValueError:
        pass

    asn_code = _norm_asn(asn)
    if asn_code in GOOGLE_ASNS:
        reasons.append(f"ASN {asn_code} belongs to Google LLC / Google Cloud")

    for label, text in (("Org", org), ("ISP", isp), ("AS name", as_name), ("RDAP network", rdap_name)):
        low = str(text or "").strip().lower()
        if any(tok in low for tok in ("google", "1e100", "gogl")):
            reasons.append(f"{label} '{text}' attributes this IP block to Google")

    for host in hostnames or ():
        h = str(host or "").strip().rstrip(".").lower()
        if h and (h == "dns.google" or any(h.endswith(sfx) for sfx in GOOGLE_HOSTNAME_SUFFIXES)):
            reasons.append(f"Reverse/associated hostname '{h}' resolves to Google infrastructure")

    is_google = len(reasons) > 0
    return {
        "is_google_ip": is_google,
        "provider": "Google" if is_google else None,
        "breach_status": "non_applicable" if is_google else "applicable",
        "breach_status_label": "Non-Applicable (Google Public IP)" if is_google else None,
        "reasons": reasons,
    }
