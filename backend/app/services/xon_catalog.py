"""Shared normalization for public XposedOrNot service breach history."""
from __future__ import annotations

import re

ENDPOINT = "https://api.xposedornot.com/v1/breaches"
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def canonical_domain(value: object) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("Invalid domain")
    domain = value.removesuffix(".").encode("idna").decode("ascii").lower()
    labels = domain.split(".")
    if len(domain) > 253 or len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels) or labels[-1].isdigit():
        raise ValueError("Invalid domain")
    return domain


def _text(value: object, max_len: int) -> str:
    return value.strip()[:max_len] if isinstance(value, str) else ""


def normalize_catalog(payload: object, domain: str) -> tuple[list[dict], bool]:
    """Return exact-domain records and an explicit partial-response flag."""
    target = canonical_domain(domain)
    if not isinstance(payload, dict) or payload.get("error") or payload.get("Error"):
        raise ValueError("Invalid catalog response")
    rows = payload.get("exposedBreaches")
    status = payload.get("status", "success")
    # The public endpoint returns HTTP 200 with a null list for an exact-domain miss.
    if (status == "Not Found" and "exposedBreaches" in payload and rows is None
            and payload.get("message") == "No breaches found for the provided criteria"):
        return [], False
    if status != "success":
        raise ValueError("Invalid catalog response")
    if not isinstance(rows, list):
        raise ValueError("Invalid catalog response")
    records: dict[str, dict] = {}
    partial = False
    for row in rows:
        if not isinstance(row, dict):
            partial = True
            continue
        try:
            actual = canonical_domain(row.get("domain"))
        except (ValueError, UnicodeError):
            partial = True
            continue
        if actual != target:
            partial = True
            continue
        identifier = _text(row.get("breachID"), 256)
        if not identifier:
            partial = True
            continue
        classes = row.get("exposedData", [])
        if isinstance(classes, str):
            classes = classes.split(";")
        if not isinstance(classes, list) or any(not isinstance(item, str) for item in classes):
            classes = []
            partial = True
        count = row.get("exposedRecords")
        count = count if type(count) is int and count >= 0 else None
        record = {
            "name": identifier, "breach_id": identifier, "domain": actual,
            "date": _text(row.get("breachedDate"), 64),
            "added_date": _text(row.get("addedDate"), 64),
            "industry": _text(row.get("industry"), 128),
            "data_classes": sorted({item.strip() for item in classes if item.strip()}),
            "xposed_records": count,
            "verified": row.get("verified") if type(row.get("verified")) is bool else None,
            "searchable": row.get("searchable") if type(row.get("searchable")) is bool else None,
            "is_sensitive": row.get("sensitive") if type(row.get("sensitive")) is bool else None,
            "provider": "XposedOrNot Directory",
            "scope": "public_service_breach_history",
        }
        key = identifier.casefold()
        if key in records:
            if records[key] != record:
                partial = True
            continue
        records[key] = record
    return sorted(records.values(), key=lambda row: row["breach_id"].casefold()), partial
