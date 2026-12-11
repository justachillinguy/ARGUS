"""Small fixed-provider adapters for the embedded worker, never server dispatch."""
from __future__ import annotations

import re

from fastapi import HTTPException

from app.services import android_runtime as runtime
from app.services.xon_catalog import ENDPOINT as XON_CATALOG, normalize_catalog

_HASH_ROOT = "https://hashlookup.circl.lu/lookup/"
_HASH_DOCS = "https://www.circl.lu/services/hashlookup/"
_BTC_ROOT = "https://blockstream.info/api/address/"
_HEX = {32: ("md5", "MD5"), 40: ("sha1", "SHA-1")}
_BITCOIN = re.compile(r"(?:[13][1-9A-HJ-NP-Za-km-z]{25,34}|(?i:bc1[ac-hj-np-z02-9]{11,71}))")


def live_input(kind: str, target: str) -> bool:
    if kind == "hash":
        return len(target) in _HEX and bool(re.fullmatch(r"[a-fA-F0-9]+", target))
    if kind == "crypto":
        return bool(_BITCOIN.fullmatch(target)) and (
            not target.lower().startswith("bc1") or target == target.lower() or target == target.upper()
        )
    return True


def _match_mail_policy(rows: list[dict], prefix: str) -> list[str]:
    return sorted({row["value"] for row in rows
                   if row["value"].lstrip('"').lower().startswith(prefix)})[:8]


def _mail(domain: str):
    checks = [
        ("MX", domain, "MX", None),
        ("SPF", domain, "TXT", "v=spf1"),
        ("DMARC", "_dmarc." + domain, "TXT", "v=dmarc1"),
    ]
    values, failures = {}, {}
    for label, name, kind, prefix in checks:
        try:
            rows = runtime._query(name, kind)
            values[label] = _match_mail_policy(rows, prefix) if prefix else sorted({r["value"] for r in rows})[:8]
        except runtime.ProviderUnavailable as exc:
            failures[label] = exc.reason
    if len(failures) == len(checks):
        raise runtime.ProviderUnavailable(next(iter(failures.values())))
    return {"Domain": domain, **values, "Incomplete checks": failures,
            "Scope": "Domain policy only; mailbox existence and ownership were not checked."}, bool(failures)


def collect(step: str, target: str) -> tuple[str, str, dict, bool]:
    """Return source label, source URL, bounded evidence, and partial flag."""
    if step == "service_breach_history":
        host = runtime.public_domain(target)
        payload = runtime._provider_json(XON_CATALOG, {"domain": host}, "application/json", max_body=512 * 1024)
        try:
            records, partial = normalize_catalog(payload, host)
        except (ValueError, UnicodeError):
            raise runtime.ProviderUnavailable("invalid_provider_response") from None
        return "XposedOrNot", XON_CATALOG, {
            "Domain": host, "Breaches": records, "Reported records": len(records),
            "Scope": "Public service breach history only; no individual account or mailbox was checked.",
            "Coverage": "partial" if partial else "provider_response",
        }, partial

    if step == "mail_dns":
        local, sep, domain = target.rpartition("@")
        if not (local and sep and domain) or "@" in local:
            raise HTTPException(422, "Enter a valid case email address.")
        facts, partial = _mail(runtime.public_domain(domain))
        return "Cloudflare DNS", "https://cloudflare-dns.com/dns-query", facts, partial

    if step == "known_hash":
        if not live_input("hash", target):
            raise HTTPException(422, "The known-file lookup supports MD5 and SHA-1 only.")
        algorithm, field = _HEX[len(target)]
        value = target.lower()
        payload = runtime._provider_json(_HASH_ROOT + algorithm + "/" + value, {}, "application/json",
                                         allow_not_found=True)
        facts = {"Algorithm": field, "Known-file match": payload is not None,
                 "Scope": "A database match is not a safety verdict; no match is not proof of malware."}
        if payload is not None:
            reported = payload.get(field) if isinstance(payload, dict) else None
            if not isinstance(reported, str) or reported.lower() != value:
                raise runtime.ProviderUnavailable("invalid_provider_response")
            for key, label in (("FileName", "Reported name"), ("source", "Dataset")):
                attr = payload.get(key)
                if isinstance(attr, str):
                    facts[label] = "".join(c for c in attr if c.isprintable())[:240]
        return "CIRCL hashlookup", _HASH_DOCS, facts, False

    if step == "bitcoin_stats":
        if not live_input("crypto", target):
            raise HTTPException(422, "Only public Bitcoin mainnet address lookups are available.")
        value = target.lower() if target.lower().startswith("bc1") else target
        payload = runtime._provider_json(_BTC_ROOT + value, {}, "application/json")
        if not isinstance(payload, dict) or payload.get("address") != value:
            raise runtime.ProviderUnavailable("invalid_provider_response")
        stats = payload.get("chain_stats")
        fields = ("funded_txo_sum", "spent_txo_sum", "tx_count")
        if not isinstance(stats, dict) or any(type(stats.get(key)) is not int or
                                              not 0 <= stats[key] < 2**53 for key in fields):
            raise runtime.ProviderUnavailable("invalid_provider_response")
        if stats["spent_txo_sum"] > stats["funded_txo_sum"]:
            raise runtime.ProviderUnavailable("invalid_provider_response")
        return "Blockstream Esplora", "https://blockstream.info/", {
            "Confirmed transactions": stats["tx_count"],
            "Confirmed balance (sats)": stats["funded_txo_sum"] - stats["spent_txo_sum"],
            "Scope": "Public confirmed totals only; no counterparties, addresses or owner attribution.",
        }, False
    raise HTTPException(422, "Unsupported public lookup.")
