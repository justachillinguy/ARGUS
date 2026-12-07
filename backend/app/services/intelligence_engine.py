"""Universal Intelligence Extraction, Semantic Content Analysis, Correlation & Historical Diffing Engine."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import html
import io
import json
import re
from typing import Any
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from sqlalchemy.orm import Session

from app.collectors.base import CollectionResult, entity as make_entity, evidence as make_evidence
from app.models import (
    Contradiction, Entity, Evidence, ExtractedAttribute, IntelligenceRecord, Investigation, Relationship,
)
from app.services.contradictions import detect_contradictions
from app.services.correlation import persist_result
from app.services.decoding import analyze_encodings_and_obfuscation
from app.services.resolution import run_entity_resolution
from app.services.temporal import capture_snapshot
from app.services.url_intel import extract_urls_and_references, safely_enrich_url_reference

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\b")
IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
PHONE_RE = re.compile(r"(?<!\w)\+\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)")
ISO_DT_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b")
HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@([A-Za-z0-9][A-Za-z0-9._-]{1,48})\b")
PKG_ID_RE = re.compile(r"\b(?:com|org|net|io|app|tv|me|dev)\.[a-z][a-z0-9_]*(?:\.[a-z0-9_]+){1,4}\b")
COORD_RE = re.compile(r"\b(-?(?:[1-8]?\d(?:\.\d{2,6})|90(?:\.0+)?))\s*,\s*(-?(?:1[0-7]\d(?:\.\d{2,6})|[1-9]?\d(?:\.\d{2,6})|180(?:\.0+)?))\b")

# Semantic field classification keeping distinct roles strictly separated!
FIELD_ROLE_MAP: dict[str, tuple[str, str]] = {
    "developer": ("developer_name", "developer"),
    "developer_name": ("developer_name", "developer"),
    "dev": ("developer_name", "developer"),
    "creator": ("creator_name", "creator"),
    "created_by": ("creator_name", "creator"),
    "author": ("author_name", "author"),
    "author_name": ("author_name", "author"),
    "publisher": ("publisher_name", "publisher"),
    "seller": ("publisher_name", "publisher"),
    "sellername": ("publisher_name", "publisher"),
    "owner": ("owner_name", "owner"),
    "holder": ("owner_name", "owner"),
    "maintainer": ("maintainer_name", "maintainer"),
    "username": ("username", "username"),
    "handle": ("username", "username"),
    "login": ("username", "username"),
    "screen_name": ("username", "username"),
    "display_name": ("display_name", "display_name"),
    "name": ("display_name", "display_name"),
    "full_name": ("display_name", "display_name"),
    "fullname": ("display_name", "display_name"),
    "title": ("display_name", "title"),
    "email": ("email", "email"),
    "developer_email": ("email", "developer_email"),
    "contact_email": ("email", "contact_email"),
    "domain": ("domain", "domain"),
    "host": ("domain", "domain"),
    "hostname": ("domain", "domain"),
    "url": ("url", "url"),
    "website": ("url", "website"),
    "homepage": ("url", "website"),
    "blog": ("url", "website"),
    "profile_url": ("url", "profile_url"),
    "source_url": ("url", "source_url"),
    "ip": ("ip", "ip_address"),
    "ip_address": ("ip", "ip_address"),
    "id": ("public_id", "identifier"),
    "uid": ("public_id", "identifier"),
    "player_id": ("public_id", "gamer_id"),
    "gamer_tag": ("username", "gamer_tag"),
    "package": ("app_id", "package_id"),
    "package_name": ("app_id", "package_id"),
    "packagename": ("app_id", "package_id"),
    "bundle_id": ("app_id", "bundle_id"),
    "bundleid": ("app_id", "bundle_id"),
    "app_id": ("app_id", "app_id"),
    "store_id": ("store_id", "store_id"),
    "store_url": ("url", "store_url"),
    "play_url": ("url", "play_store_url"),
    "phone": ("phone", "phone"),
    "telephone": ("phone", "phone"),
    "created_at": ("timestamp", "created_at"),
    "updated_at": ("timestamp", "updated_at"),
    "last_updated": ("timestamp", "last_updated"),
    "published_at": ("timestamp", "published_at"),
    "timestamp": ("timestamp", "timestamp"),
    "date": ("timestamp", "date"),
    "location": ("geo_reference", "location"),
    "country": ("geo_reference", "country"),
    "city": ("geo_reference", "city"),
    "region": ("geo_reference", "region"),
    "address": ("geo_reference", "address"),
    "organization": ("organization", "organization"),
    "org": ("organization", "organization"),
    "company": ("organization", "organization"),
    "platform": ("platform", "platform"),
    "service": ("platform", "platform"),
    "store": ("store_id", "store"),
    "description": ("description", "description"),
    "bio": ("description", "description"),
    "summary": ("description", "description"),
    "about": ("description", "description"),
    "notes": ("description", "description"),
}

LANG_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset({"the", "and", "with", "from", "this", "that", "for", "account", "developer", "public", "profile", "app"}),
    "pt": frozenset({"com", "para", "uma", "que", "dos", "das", "perfil", "conta", "aplicativo", "desenvolvedor", "dados"}),
    "es": frozenset({"con", "para", "una", "que", "los", "las", "perfil", "cuenta", "aplicacion", "desarrollador", "datos"}),
    "fr": frozenset({"avec", "pour", "une", "les", "des", "dans", "profil", "compte", "application", "donnees"}),
    "de": frozenset({"und", "mit", "fur", "eine", "der", "die", "das", "profil", "konto", "daten"}),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _safe_list(raw: str | None) -> list:
    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _parse_timestamp(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    val = raw.strip()
    if not val:
        return None
    for candidate in (val, val.replace("Z", "+00:00")):
        try:
            dt = datetime.fromisoformat(candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(val[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def detect_language(text: str) -> str:
    if not text.strip():
        return "unknown"
    if re.search(r"[\u0400-\u04ff]", text):
        return "ru"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "zh"
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\u0600-\u06ff]", text):
        return "ar"
    words = set(re.findall(r"[a-z]{2,}", text.lower()))
    if not words:
        return "unknown"
    best_lang = "unknown"
    best_hits = 0
    for code, sw in LANG_STOPWORDS.items():
        hits = len(words & sw)
        if hits > best_hits:
            best_hits = hits
            best_lang = code
    return best_lang if best_hits >= 1 else "en"


def detect_content_format(raw_content: str, hint: str = "auto") -> str:
    if hint != "auto":
        return hint
    s = raw_content.strip()
    if not s:
        return "text"
    if s[0] in "{[":
        try:
            json.loads(s)
            return "json"
        except json.JSONDecodeError:
            pass
    low = s.lower()
    if low.startswith("<!doctype html") or "<html" in low or ("<meta" in low and "<" in s):
        return "html"
    if s.startswith("<") and ">" in s and not low.startswith("<html"):
        try:
            ET.fromstring(s)
            return "xml"
        except ET.ParseError:
            if "<" in s and "</" in s:
                return "html"
    lines = [ln for ln in s.splitlines() if ln.strip()]
    if len(lines) >= 2 and "," in lines[0]:
        comma_counts = {ln.count(",") for ln in lines[:5]}
        if len(comma_counts) == 1 and next(iter(comma_counts)) >= 1:
            return "csv"
    if any(ln.lstrip().startswith(("# ", "## ", "- ", "* ")) for ln in lines[:10]) or re.search(r"\[[^\]]+\]\(https?://", s):
        return "markdown"
    return "text"


def _normalize_field_name(field_name: str) -> str:
    leaf = field_name.split(".")[-1].split("[")[0]
    cleaned = re.sub(r"[^a-z0-9]+", "_", leaf.strip().lower()).strip("_")
    return cleaned or "attribute"


def _classify_field(original_field: str, value: str) -> tuple[str, str, float]:
    """Semantically classify field + value while preserving distinct roles (developer != creator != publisher)."""
    norm_key = _normalize_field_name(original_field)
    val = value.strip()

    # Value-level deterministic overrides for high-precision types
    if EMAIL_RE.fullmatch(val):
        return "email", norm_key, 0.96
    if IPV4_RE.fullmatch(val):
        return "ip", norm_key, 0.95
    if val.lower().startswith(("http://", "https://", "hxxp://", "hxxps://")):
        return "url", norm_key, 0.95
    if PHONE_RE.fullmatch(val):
        return "phone", norm_key, 0.90

    if norm_key in FIELD_ROLE_MAP:
        sem_type, canonical_field = FIELD_ROLE_MAP[norm_key]
        return sem_type, canonical_field, 0.92

    # Partial keyword inference (keeping role boundaries distinct!)
    for kw, (sem_type, canonical_field) in (
        ("developer", ("developer_name", "developer")),
        ("creator", ("creator_name", "creator")),
        ("author", ("author_name", "author")),
        ("publisher", ("publisher_name", "publisher")),
        ("maintainer", ("maintainer_name", "maintainer")),
        ("owner", ("owner_name", "owner")),
        ("user", ("username", "username")),
        ("handle", ("username", "username")),
        ("mail", ("email", "email")),
        ("domain", ("domain", "domain")),
        ("url", ("url", "url")),
        ("link", ("url", "url")),
        ("package", ("app_id", "package_id")),
        ("bundle", ("app_id", "bundle_id")),
        ("date", ("timestamp", "date")),
        ("time", ("timestamp", "timestamp")),
        ("loc", ("geo_reference", "location")),
        ("country", ("geo_reference", "country")),
        ("city", ("geo_reference", "city")),
        ("org", ("organization", "organization")),
        ("company", ("organization", "organization")),
        ("desc", ("description", "description")),
    ):
        if kw in norm_key:
            return sem_type, canonical_field, 0.84

    if PKG_ID_RE.fullmatch(val):
        return "app_id", norm_key, 0.88
    if _parse_timestamp(val):
        return "timestamp", norm_key, 0.85
    if COORD_RE.fullmatch(val):
        return "geo_reference", norm_key, 0.88

    return "attribute", norm_key, 0.72


def _normalize_value(sem_type: str, raw_val: str) -> str:
    val = raw_val.strip()
    if sem_type in {"email", "domain", "app_id"}:
        return val.lower().rstrip(".")
    if sem_type == "username":
        return val.lstrip("@").strip().lower()
    if sem_type == "timestamp":
        dt = _parse_timestamp(val)
        return dt.isoformat() if dt else val
    return re.sub(r"\s+", " ", val)


def _segment_text(raw_content: str) -> dict[str, Any]:
    lines = [ln for ln in raw_content.splitlines() if ln.strip()]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", raw_content.strip()) if p.strip()]
    kv_lines = [ln for ln in lines if ":" in ln and not ln.strip().startswith(("http://", "https://"))]
    return {
        "line_count": len(lines),
        "paragraph_count": len(paragraphs),
        "kv_line_count": len(kv_lines),
        "char_count": len(raw_content),
    }


def _extract_structured_pairs(raw_content: str, fmt: str) -> list[tuple[str, str, str]]:
    """Return list of (original_field_name, original_value, extraction_method)."""
    pairs: list[tuple[str, str, str]] = []

    if fmt == "json":
        try:
            obj = json.loads(raw_content)
        except json.JSONDecodeError:
            obj = None
        if obj is not None:
            def walk(node: Any, path: str) -> None:
                if len(pairs) >= 400:
                    return
                if isinstance(node, dict):
                    for k, v in node.items():
                        nxt = f"{path}.{k}" if path else str(k)
                        walk(v, nxt)
                elif isinstance(node, list):
                    for idx, item in enumerate(node[:50]):
                        walk(item, f"{path}[{idx}]")
                elif node is not None and str(node).strip():
                    pairs.append((path or "value", str(node).strip(), "json_path"))

            walk(obj, "")
            return pairs

    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(raw_content))
        for r_idx, row in enumerate(reader):
            if r_idx >= 50:
                break
            for k, v in row.items():
                if k and v and str(v).strip():
                    pairs.append((f"row[{r_idx}].{k.strip()}", str(v).strip(), "csv_column"))
        if pairs:
            return pairs

    if fmt == "xml":
        try:
            root = ET.fromstring(raw_content)

            def walk_xml(el: ET.Element, path: str) -> None:
                if len(pairs) >= 400:
                    return
                tag = el.tag.split("}")[-1]
                cur = f"{path}.{tag}" if path else tag
                for ak, av in el.attrib.items():
                    if str(av).strip():
                        pairs.append((f"{cur}.@{ak}", str(av).strip(), "xml_attribute"))
                if el.text and el.text.strip():
                    pairs.append((cur, el.text.strip(), "xml_tag"))
                for child in list(el)[:60]:
                    walk_xml(child, cur)

            walk_xml(root, "")
            if pairs:
                return pairs
        except ET.ParseError:
            pass

    if fmt == "html":
        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_content, re.I | re.S)
        if title_m:
            pairs.append(("html.title", html.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip(), "html_title"))
        for m in re.finditer(r'<meta[^>]+(?:name|property)=["\']([^"\']+)["\'][^>]+content=["\']([^"\']+)["\']', raw_content, re.I):
            pairs.append((f"meta.{m.group(1).strip()}", html.unescape(m.group(2)).strip(), "html_meta"))
        for m in re.finditer(r'href=["\'](https?://[^"\']+)["\']', raw_content, re.I):
            pairs.append(("html.link", m.group(1).strip(), "html_href"))
        # Also parse stripped text lines for key: value pairs
        plain = html.unescape(re.sub(r"<[^>]+>", "\n", raw_content))
        for ln in plain.splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                if 2 <= len(k.strip()) <= 50 and v.strip():
                    pairs.append((k.strip(), v.strip(), "html_text_kv"))
        return pairs[:400]

    # Markdown or plain text: extract Key: Value lines and Markdown links
    for ln in raw_content.splitlines()[:300]:
        s = ln.strip().lstrip("-* ").strip()
        if not s:
            continue
        m_kv = re.match(r"^\*{0,2}([A-Za-z0-9 _.-]{2,48})\*{0,2}\s*:\s*(.+)$", s)
        if m_kv and not s.lower().startswith(("http://", "https://", "hxxp://", "hxxps://")):
            k, v = m_kv.group(1).strip(), m_kv.group(2).strip()
            if v:
                pairs.append((k, v, "kv_line"))
    return pairs[:400]


def _extract_ner_and_patterns(text: str, origin: str = "text_ner") -> list[tuple[str, str, str, str, float]]:
    """Return (field_name, sem_type, original_value, method, confidence) from unstructured text."""
    hits: list[tuple[str, str, str, str, float]] = []
    for em in EMAIL_RE.findall(text):
        hits.append(("extracted_email", "email", em, origin, 0.94))
    for ip in IPV4_RE.findall(text):
        hits.append(("extracted_ip", "ip", ip, origin, 0.90))
    for ph in PHONE_RE.findall(text):
        hits.append(("extracted_phone", "phone", ph.strip(), origin, 0.84))
    for dt in ISO_DT_RE.findall(text):
        hits.append(("extracted_timestamp", "timestamp", dt, origin, 0.88))
    for h in HANDLE_RE.findall(text):
        hits.append(("extracted_handle", "username", f"@{h}", origin, 0.82))
    for pkg in PKG_ID_RE.findall(text):
        hits.append(("extracted_package", "app_id", pkg, origin, 0.86))
    for lat, lon in COORD_RE.findall(text):
        hits.append(("extracted_coordinates", "geo_reference", f"{lat}, {lon}", origin, 0.86))
    # Simple capitalized organization NER cues (e.g. "Acme Corp", "Google LLC")
    for org_m in re.findall(r"\b([A-Z][A-Za-z0-9&-]{1,30}(?:\s+[A-Z][A-Za-z0-9&-]{1,30}){0,3}\s+(?:Inc\.?|LLC|Ltd\.?|Corp\.?|Corporation|GmbH|Labs|Systems|Foundation|Technologies))\b", text):
        hits.append(("extracted_organization", "organization", org_m.strip(), origin, 0.78))
    return hits[:120]


def _extract_attributes_pipeline(
    raw_content: str,
    fmt: str,
    *,
    source_platform: str,
    source_url: str,
    collection_ts: datetime,
    source_ts: datetime | None,
    decoded_candidates: list[dict[str, Any]],
    extracted_urls: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Run deterministic structured + NER + decoded-layer extraction, duplicate & internal contradiction checks."""
    lang = detect_language(raw_content)
    attrs: list[dict[str, Any]] = []
    seen_exact: set[tuple[str, str]] = set()

    def push_attr(
        orig_field: str,
        norm_field: str,
        sem_type: str,
        orig_val: str,
        method: str,
        conf: float,
        meta: dict | None = None,
    ) -> None:
        val_clean = orig_val.strip()
        if not val_clean:
            return
        norm_val = _normalize_value(sem_type, val_clean)
        dup_key = (norm_field, norm_val.lower())
        is_dup = dup_key in seen_exact
        seen_exact.add(dup_key)
        attrs.append({
            "original_field_name": orig_field[:200],
            "normalized_field_name": norm_field[:200],
            "semantic_type": sem_type,
            "original_value": val_clean[:4000],
            "normalized_value": norm_val[:4000],
            "source_platform": source_platform,
            "source_url": source_url,
            "collection_timestamp": collection_ts.isoformat(),
            "source_timestamp": source_ts.isoformat() if source_ts else None,
            "extraction_method": method,
            "confidence": round(max(0.0, min(1.0, conf)), 3),
            "language": lang,
            "is_duplicate": is_dup,
            "metadata": meta or {},
        })

    # 1. Structured fields (JSON / XML / HTML / CSV / KV)
    for orig_field, orig_val, method in _extract_structured_pairs(raw_content, fmt):
        sem_type, norm_field, conf = _classify_field(orig_field, orig_val)
        push_attr(orig_field, norm_field, sem_type, orig_val, method, conf)
        # Also run NER inside rich string/description values
        if len(orig_val) >= 12 and sem_type in {"description", "attribute"}:
            for nf, st, ov, nm, nc in _extract_ner_and_patterns(orig_val, f"{method}+ner"):
                push_attr(f"{orig_field}->{nf}", nf.replace("extracted_", ""), st, ov, nm, nc)

    # 2. Unstructured text NER on raw content
    for nf, st, ov, nm, nc in _extract_ner_and_patterns(raw_content, "text_ner"):
        push_attr(nf, nf.replace("extracted_", ""), st, ov, nm, nc)

    # 3. Decoded layer NER (always tagged with decoded_layer:<transformation> and never overwriting raw!)
    for cand in decoded_candidates[:15]:
        dec_txt = str(cand.get("candidate_decoded_text") or "")
        if len(dec_txt) < 4:
            continue
        tname = "+".join(cand.get("transformation_chain") or [cand.get("transformation", "decoded")])
        base_conf = float(cand.get("confidence", 0.7))
        for nf, st, ov, _, nc in _extract_ner_and_patterns(dec_txt, f"decoded:{tname}"):
            push_attr(
                f"decoded[{tname}].{nf}",
                nf.replace("extracted_", ""),
                st,
                ov,
                f"decoded_layer:{tname}",
                min(nc, base_conf),
                {"transformation": tname, "validation_status": cand.get("validation_status")},
            )

    # 4. Extracted URLs -> url, domain, and platform_identifier attributes
    for u in extracted_urls:
        push_attr(
            "extracted_url",
            "url",
            "url",
            u["normalized_url"],
            u["extraction_kind"],
            0.94 if not u["is_defanged"] else 0.88,
            {"is_defanged": u["is_defanged"], "origin": u["origin"], "platform": u["platform"]},
        )
        push_attr("extracted_domain", "domain", "domain", u["hostname"], "url_parse", 0.92)
        if u["platform_identifier_type"] != "web_path" and u["platform_identifier"]:
            pid_type = "app_id" if u["platform_identifier_type"] in {"play_package", "app_store_id"} else "public_id"
            push_attr(
                u["platform_identifier_type"],
                u["platform_identifier_type"],
                pid_type,
                u["platform_identifier"],
                "url_platform_id",
                0.9,
                {"platform": u["platform"]},
            )

    # 5. Internal duplicate & contradiction checks
    duplicates = [a for a in attrs if a["is_duplicate"]]
    by_norm_field: dict[str, set[str]] = {}
    for a in attrs:
        if a["semantic_type"] in {"developer_name", "creator_name", "author_name", "publisher_name", "owner_name", "email", "app_id", "timestamp"}:
            by_norm_field.setdefault(a["normalized_field_name"], set()).add(a["normalized_value"])
    internal_conflicts: list[dict[str, Any]] = []
    for fname, vals in by_norm_field.items():
        if len(vals) > 1 and fname not in {"extracted_email", "email", "timestamp", "date"}:
            internal_conflicts.append({
                "field": fname,
                "distinct_values": sorted(vals)[:8],
                "explanation": f"Multiple non-identical values observed for semantic field '{fname}' within the same record.",
            })

    return attrs, duplicates, internal_conflicts


def _classify_relationship_tier(conf: float) -> str:
    if conf >= 0.88:
        return "confirmed_relationship"
    if conf >= 0.72:
        return "strong_candidate"
    if conf >= 0.50:
        return "possible_relationship"
    if conf >= 0.30:
        return "weak_similarity"
    return "unrelated"


def _map_attributes_to_entities(
    record: IntelligenceRecord,
    attrs: list[dict[str, Any]],
    extracted_urls: list[dict[str, Any]],
    evidence_id: int,
) -> CollectionResult:
    """Convert universal normalized attributes into ARGUS entities and tiered relationships."""
    res = CollectionResult()
    anchor = record.source_key or f"record:{record.id}:{record.title[:40]}"
    res.entities.append(make_entity(
        "intel_record",
        anchor,
        record.title,
        {
            "record_id": record.id,
            "source_platform": record.source_platform,
            "source_url": record.source_url,
            "collection_timestamp": record.collection_timestamp.isoformat() if record.collection_timestamp else None,
            "source_timestamp": record.source_timestamp.isoformat() if record.source_timestamp else None,
            "raw_hash": record.raw_hash,
        },
        0.95,
    ))

    sem_to_entity_type = {
        "username": "username",
        "display_name": "person",
        "developer_name": "organization",
        "creator_name": "person",
        "author_name": "person",
        "publisher_name": "organization",
        "owner_name": "organization",
        "maintainer_name": "person",
        "email": "email",
        "domain": "domain",
        "url": "url",
        "ip": "ip",
        "app_id": "app",
        "phone": "phone",
        "geo_reference": "location",
        "organization": "organization",
        "platform": "app",
    }

    role_rel_map = {
        "developer_name": "developed_by",
        "creator_name": "created_by",
        "author_name": "authored_by",
        "publisher_name": "published_by",
        "owner_name": "owned_by",
        "maintainer_name": "maintained_by",
        "username": "references_handle",
        "email": "references_email",
        "domain": "references_domain",
        "url": "references_url",
        "ip": "references_ip",
        "app_id": "identifies_app",
        "phone": "references_phone",
        "geo_reference": "references_location",
        "organization": "affiliated_with",
    }

    for a in attrs:
        st = a["semantic_type"]
        etype = sem_to_entity_type.get(st)
        if not etype:
            continue
        val = a["normalized_value"] if st in {"email", "domain", "username", "app_id"} else a["original_value"]
        if len(val) < 2 or len(val) > 480:
            continue
        conf = float(a["confidence"])
        tier = _classify_relationship_tier(conf)
        rel_type = role_rel_map.get(st, "extracted_attribute")
        # Never conflate developer/creator/author/publisher/owner/maintainer into one generic entity label
        role_label = f"{val} ({a['normalized_field_name']})" if st.endswith("_name") else val
        res.entities.append(make_entity(
            etype,
            val,
            role_label[:170],
            {
                "semantic_role": st,
                "original_field": a["original_field_name"],
                "normalized_field": a["normalized_field_name"],
                "extraction_method": a["extraction_method"],
                "source_platform": a["source_platform"],
                "evidence_id": evidence_id,
            },
            conf,
        ))
        res.relationships.append({
            "source": anchor,
            "target": val,
            "type": rel_type,
            "explanation": (
                f"[{tier}] Extracted '{a['original_field_name']}' as {st} via {a['extraction_method']} "
                f"(Evidence E{evidence_id})."
            ),
            "confidence": conf,
            "verification_status": "directly_observed" if "decoded" not in a["extraction_method"] else "inferred",
            "is_inferred": "decoded" in a["extraction_method"] or conf < 0.85,
        })

    for u in extracted_urls[:40]:
        if u["platform_identifier_type"] in {"github_user", "x_handle", "telegram_handle", "youtube_handle"}:
            res.entities.append(make_entity(
                "social_profile",
                u["normalized_url"],
                f"{u['platform']} ({u['platform_identifier']})",
                {"platform": u["platform"], "handle": u["platform_identifier"].lstrip("@"), "url": u["normalized_url"], "evidence_id": evidence_id},
                0.88,
            ))
            res.relationships.append({
                "source": anchor,
                "target": u["normalized_url"],
                "type": "links_to_profile",
                "explanation": f"[strong_candidate] Extracted {u['platform']} profile reference (Evidence E{evidence_id}).",
                "confidence": 0.88,
            })
    return res


def _compute_historical_diff(
    db: Session,
    record: IntelligenceRecord,
    attrs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare current record against prior IntelligenceRecord observations sharing source_key."""
    if not record.source_key:
        return {"has_previous": False, "version": record.version, "added_fields": [], "removed_fields": [], "changed_attributes": [], "timestamp_inconsistencies": []}

    prev = (
        db.query(IntelligenceRecord)
        .filter(
            IntelligenceRecord.investigation_id == record.investigation_id,
            IntelligenceRecord.source_key == record.source_key,
            IntelligenceRecord.id < record.id,
        )
        .order_by(IntelligenceRecord.id.desc())
        .first()
    )
    if not prev:
        return {"has_previous": False, "version": 1, "added_fields": [], "removed_fields": [], "changed_attributes": [], "timestamp_inconsistencies": []}

    record.version = (prev.version or 1) + 1
    prev_attrs = db.query(ExtractedAttribute).filter_by(record_id=prev.id).all()

    prev_map: dict[tuple[str, str], str] = {}
    for pa in prev_attrs:
        prev_map[(pa.normalized_field_name, pa.semantic_type)] = pa.normalized_value

    cur_map: dict[tuple[str, str], str] = {}
    for ca in attrs:
        cur_map[(ca["normalized_field_name"], ca["semantic_type"])] = ca["normalized_value"]

    added = [
        {"field": k[0], "semantic_type": k[1], "new_value": cur_map[k]}
        for k in sorted(set(cur_map.keys()) - set(prev_map.keys()))
    ]
    removed = [
        {"field": k[0], "semantic_type": k[1], "previous_value": prev_map[k]}
        for k in sorted(set(prev_map.keys()) - set(cur_map.keys()))
    ]
    changed = [
        {"field": k[0], "semantic_type": k[1], "previous_value": prev_map[k], "new_value": cur_map[k]}
        for k in sorted(set(prev_map.keys()) & set(cur_map.keys()))
        if prev_map[k] != cur_map[k]
    ]

    ts_inconsistencies: list[str] = []
    if record.source_timestamp and prev.source_timestamp:
        cur_st = record.source_timestamp.replace(tzinfo=timezone.utc) if record.source_timestamp.tzinfo is None else record.source_timestamp
        prev_st = prev.source_timestamp.replace(tzinfo=timezone.utc) if prev.source_timestamp.tzinfo is None else prev.source_timestamp
        if cur_st < prev_st:
            ts_inconsistencies.append(
                f"Newer ingestion (#{record.id}) carries an older source_timestamp ({cur_st.isoformat()}) than previous record #{prev.id} ({prev_st.isoformat()})."
            )
    if record.source_timestamp and record.collection_timestamp:
        cur_st = record.source_timestamp.replace(tzinfo=timezone.utc) if record.source_timestamp.tzinfo is None else record.source_timestamp
        cur_ct = record.collection_timestamp.replace(tzinfo=timezone.utc) if record.collection_timestamp.tzinfo is None else record.collection_timestamp
        if (cur_st - cur_ct).total_seconds() > 300:
            ts_inconsistencies.append(
                f"Source timestamp ({cur_st.isoformat()}) is ahead of ARGUS collection timestamp ({cur_ct.isoformat()})."
            )

    return {
        "has_previous": True,
        "previous_record_id": prev.id,
        "version": record.version,
        "added_fields": added[:50],
        "removed_fields": removed[:50],
        "changed_attributes": changed[:50],
        "timestamp_inconsistencies": ts_inconsistencies,
    }


def analyze_content_preview(
    raw_content: str,
    *,
    content_format: str = "auto",
    source_platform: str = "manual",
    source_url: str = "",
    max_depth: int = 3,
) -> dict[str, Any]:
    """Stateless extraction, semantic classification, decoding, and URL analysis preview."""
    fmt = detect_content_format(raw_content, content_format)
    enc = analyze_encodings_and_obfuscation(raw_content, max_depth=max_depth)
    decoded_texts = [c["candidate_decoded_text"] for c in enc["candidates"]]
    urls = extract_urls_and_references(raw_content, decoded_texts=decoded_texts)
    now = _now()
    attrs, duplicates, conflicts = _extract_attributes_pipeline(
        raw_content,
        fmt,
        source_platform=source_platform,
        source_url=source_url,
        collection_ts=now,
        source_ts=None,
        decoded_candidates=enc["candidates"],
        extracted_urls=urls,
    )
    return {
        "content_format": fmt,
        "language": detect_language(raw_content),
        "segmentation": _segment_text(raw_content),
        "raw_hash": hashlib.sha256(raw_content.encode("utf-8")).hexdigest(),
        "encoding_analysis": enc,
        "extracted_urls": urls,
        "attributes": attrs,
        "duplicate_count": len(duplicates),
        "internal_conflicts": conflicts,
    }


def ingest_intelligence_record(
    db: Session,
    *,
    owner_id: int,
    investigation: Investigation,
    title: str,
    raw_content: str,
    content_format: str = "auto",
    source_platform: str = "manual",
    source_url: str = "",
    source_key: str = "",
    source_timestamp: str | None = None,
    source_reliability: float = 0.82,
    correlate: bool = True,
) -> IntelligenceRecord:
    """Ingest raw intelligence payload into immutable Evidence, IntelligenceRecord, and ExtractedAttributes."""
    now = _now()
    fmt = detect_content_format(raw_content, content_format)
    raw_hash = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()
    lang = detect_language(raw_content)

    enc = analyze_encodings_and_obfuscation(raw_content, max_depth=3)
    decoded_texts = [c["candidate_decoded_text"] for c in enc["candidates"]]
    urls = extract_urls_and_references(raw_content, decoded_texts=decoded_texts)

    parsed_source_ts = _parse_timestamp(source_timestamp)
    # Try finding a source updated/published timestamp inside structured fields if not explicitly given
    if parsed_source_ts is None and fmt == "json":
        try:
            obj = json.loads(raw_content)
            if isinstance(obj, dict):
                for ts_key in ("updated_at", "last_updated", "published_at", "created_at", "timestamp"):
                    if obj.get(ts_key):
                        parsed_source_ts = _parse_timestamp(str(obj[ts_key]))
                        if parsed_source_ts:
                            break
        except json.JSONDecodeError:
            pass

    attrs, duplicates, conflicts = _extract_attributes_pipeline(
        raw_content,
        fmt,
        source_platform=source_platform,
        source_url=source_url,
        collection_ts=now,
        source_ts=parsed_source_ts,
        decoded_candidates=enc["candidates"],
        extracted_urls=urls,
    )

    avg_attr_conf = round(sum(a["confidence"] for a in attrs) / len(attrs), 3) if attrs else 0.75
    effective_source_key = source_key.strip() or (
        f"{source_platform.lower()}:{source_url.strip().lower()}" if source_url.strip() else f"{source_platform.lower()}:{title.strip().lower()}"
    )

    # 1. Create immutable Evidence ledger entry
    ev_digest = hashlib.sha256(f"intelligence.ingest\n{source_url}\n{raw_hash}".encode()).hexdigest()
    ev_row = Evidence(
        investigation_id=investigation.id,
        module_id="intelligence.ingest",
        source_id=f"ingest:{source_platform.lower()}",
        source_name=f"{source_platform} ({title[:80]})",
        source_url=source_url,
        collected_at=now,
        retrieved_at=now,
        publication_at=parsed_source_ts,
        raw_reference=f"sha256:{raw_hash}",
        normalized_json=json.dumps({
            "title": title,
            "content_format": fmt,
            "source_platform": source_platform,
            "raw_hash": raw_hash,
            "attribute_count": len(attrs),
            "url_count": len(urls),
            "encoding_candidates": enc["candidates_count"],
        }, ensure_ascii=False),
        evidence_hash=ev_digest,
        confidence=avg_attr_conf,
        source_reliability=source_reliability,
        verification_status="directly_observed",
        observation_tier="raw_ingestion",
        freshness_status="fresh",
        version=1,
    )
    db.add(ev_row)
    db.flush()

    analysis_summary = {
        "segmentation": _segment_text(raw_content),
        "language": lang,
        "attribute_count": len(attrs),
        "duplicate_count": len(duplicates),
        "internal_conflicts": conflicts,
        "semantic_breakdown": {
            st: sum(1 for a in attrs if a["semantic_type"] == st)
            for st in sorted({a["semantic_type"] for a in attrs})
        },
    }

    record = IntelligenceRecord(
        investigation_id=investigation.id,
        owner_id=owner_id,
        evidence_id=ev_row.id,
        title=title.strip(),
        content_format=fmt,
        source_platform=source_platform.strip() or "manual",
        source_url=source_url.strip(),
        source_key=effective_source_key[:250],
        collection_timestamp=now,
        source_timestamp=parsed_source_ts,
        raw_content=raw_content,
        raw_hash=raw_hash,
        language=lang,
        source_reliability=source_reliability,
        extraction_confidence=avg_attr_conf,
        analysis_json=json.dumps(analysis_summary, ensure_ascii=False),
        encoding_analysis_json=json.dumps(enc, ensure_ascii=False),
        extracted_urls_json=json.dumps(urls, ensure_ascii=False),
        historical_diff_json="{}",
        version=1,
    )
    db.add(record)
    db.flush()

    for a in attrs:
        db.add(ExtractedAttribute(
            record_id=record.id,
            investigation_id=investigation.id,
            evidence_id=ev_row.id,
            original_field_name=a["original_field_name"],
            normalized_field_name=a["normalized_field_name"],
            semantic_type=a["semantic_type"],
            original_value=a["original_value"],
            normalized_value=a["normalized_value"],
            source_platform=a["source_platform"],
            source_url=a["source_url"],
            collection_timestamp=now,
            source_timestamp=parsed_source_ts,
            extraction_method=a["extraction_method"],
            confidence=a["confidence"],
            language=a["language"],
            is_duplicate=a["is_duplicate"],
            metadata_json=json.dumps(a["metadata"], ensure_ascii=False),
        ))
    db.flush()

    # Historical diffing against prior versions of the same source_key
    hist_diff = _compute_historical_diff(db, record, attrs)
    record.historical_diff_json = json.dumps(hist_diff, ensure_ascii=False)
    db.commit()
    db.refresh(record)

    if correlate:
        correlate_intelligence_record(db, investigation, record)

    return record


def correlate_intelligence_record(
    db: Session,
    investigation: Investigation,
    record: IntelligenceRecord,
    *,
    enrich_urls: bool = False,
) -> dict[str, Any]:
    """Map record attributes into ARGUS Entities/Relationships, Contradictions, EntityResolutions & Snapshots."""
    attr_rows = db.query(ExtractedAttribute).filter_by(record_id=record.id).all()
    attrs = [
        {
            "original_field_name": a.original_field_name,
            "normalized_field_name": a.normalized_field_name,
            "semantic_type": a.semantic_type,
            "original_value": a.original_value,
            "normalized_value": a.normalized_value,
            "source_platform": a.source_platform,
            "extraction_method": a.extraction_method,
            "confidence": a.confidence,
        }
        for a in attr_rows
    ]
    urls = _safe_list(record.extracted_urls_json)
    if enrich_urls:
        for u in urls[:6]:
            if u.get("safe_public_host") and "enrichment" not in u:
                u["enrichment"] = safely_enrich_url_reference(u["normalized_url"])
        record.extracted_urls_json = json.dumps(urls, ensure_ascii=False)
        db.commit()

    col_res = _map_attributes_to_entities(record, attrs, urls, record.evidence_id or 0)

    class _IngestProxy:
        module_id = "intelligence.ingest"
        name = f"Intelligence Ingestion ({record.source_platform})"
        reliability = record.source_reliability

    added_entities, _ = persist_result(db, investigation.id, _IngestProxy(), col_res)

    # Surface historical attribute contradictions if changed_attributes or timestamp_inconsistencies occurred
    hist = _safe_json(record.historical_diff_json)
    if hist.get("changed_attributes") or hist.get("timestamp_inconsistencies"):
        title = f"Historical attribute change in {record.source_key}"
        if not db.query(Contradiction).filter_by(investigation_id=investigation.id, title=title).first():
            db.add(Contradiction(
                investigation_id=investigation.id,
                category="historical_drift",
                severity="medium",
                title=title[:220],
                explanation=(
                    f"Record #{record.id} (v{record.version}) changed {len(hist.get('changed_attributes') or [])} attribute(s) "
                    f"and flagged {len(hist.get('timestamp_inconsistencies') or [])} timestamp inconsistency(ies) relative to #{hist.get('previous_record_id')}."
                ),
                claim_a_json=json.dumps({"previous_record_id": hist.get("previous_record_id"), "changes": (hist.get("changed_attributes") or [])[:5]}, ensure_ascii=False),
                claim_b_json=json.dumps({"current_record_id": record.id, "timestamp_inconsistencies": hist.get("timestamp_inconsistencies") or []}, ensure_ascii=False),
                evidence_ids_json=json.dumps([record.evidence_id] if record.evidence_id else []),
                status="unresolved",
            ))
            db.commit()

    detect_contradictions(db, investigation)
    run_entity_resolution(db, investigation)
    capture_snapshot(db, investigation)

    return {
        "record_id": record.id,
        "added_entities": added_entities,
        "correlated_attributes": len(attrs),
        "urls_enriched": sum(1 for u in urls if "enrichment" in u),
    }


def reprocess_intelligence_record(db: Session, investigation: Investigation, record: IntelligenceRecord) -> IntelligenceRecord:
    """Re-run decoding, URL extraction, semantic extraction, and correlation on immutable raw_content."""
    fmt = detect_content_format(record.raw_content, record.content_format)
    enc = analyze_encodings_and_obfuscation(record.raw_content, max_depth=3)
    decoded_texts = [c["candidate_decoded_text"] for c in enc["candidates"]]
    urls = extract_urls_and_references(record.raw_content, decoded_texts=decoded_texts)
    now = _now()
    attrs, duplicates, conflicts = _extract_attributes_pipeline(
        record.raw_content,
        fmt,
        source_platform=record.source_platform,
        source_url=record.source_url,
        collection_ts=record.collection_timestamp or now,
        source_ts=record.source_timestamp,
        decoded_candidates=enc["candidates"],
        extracted_urls=urls,
    )

    db.query(ExtractedAttribute).filter_by(record_id=record.id).delete(synchronize_session=False)
    for a in attrs:
        db.add(ExtractedAttribute(
            record_id=record.id,
            investigation_id=investigation.id,
            evidence_id=record.evidence_id,
            original_field_name=a["original_field_name"],
            normalized_field_name=a["normalized_field_name"],
            semantic_type=a["semantic_type"],
            original_value=a["original_value"],
            normalized_value=a["normalized_value"],
            source_platform=a["source_platform"],
            source_url=a["source_url"],
            collection_timestamp=record.collection_timestamp or now,
            source_timestamp=record.source_timestamp,
            extraction_method=a["extraction_method"],
            confidence=a["confidence"],
            language=a["language"],
            is_duplicate=a["is_duplicate"],
            metadata_json=json.dumps(a["metadata"], ensure_ascii=False),
        ))

    record.content_format = fmt
    record.language = detect_language(record.raw_content)
    record.analysis_json = json.dumps({
        "segmentation": _segment_text(record.raw_content),
        "language": record.language,
        "attribute_count": len(attrs),
        "duplicate_count": len(duplicates),
        "internal_conflicts": conflicts,
        "semantic_breakdown": {
            st: sum(1 for a in attrs if a["semantic_type"] == st)
            for st in sorted({a["semantic_type"] for a in attrs})
        },
    }, ensure_ascii=False)
    record.encoding_analysis_json = json.dumps(enc, ensure_ascii=False)
    record.extracted_urls_json = json.dumps(urls, ensure_ascii=False)
    record.updated_at = now
    db.commit()
    db.refresh(record)
    correlate_intelligence_record(db, investigation, record)
    return record


def serialize_intelligence_record(db: Session, record: IntelligenceRecord, *, include_attributes: bool = True) -> dict[str, Any]:
    out = {
        "id": record.id,
        "investigation_id": record.investigation_id,
        "evidence_id": record.evidence_id,
        "title": record.title,
        "content_format": record.content_format,
        "source_platform": record.source_platform,
        "source_url": record.source_url,
        "source_key": record.source_key,
        "collection_timestamp": record.collection_timestamp.isoformat() if record.collection_timestamp else None,
        "source_timestamp": record.source_timestamp.isoformat() if record.source_timestamp else None,
        "raw_content": record.raw_content,
        "raw_hash": record.raw_hash,
        "language": record.language,
        "source_reliability": record.source_reliability,
        "extraction_confidence": record.extraction_confidence,
        "version": record.version,
        "analysis": _safe_json(record.analysis_json),
        "encoding_analysis": _safe_json(record.encoding_analysis_json),
        "extracted_urls": _safe_list(record.extracted_urls_json),
        "historical_diff": _safe_json(record.historical_diff_json),
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }
    if include_attributes:
        attrs = db.query(ExtractedAttribute).filter_by(record_id=record.id).order_by(ExtractedAttribute.id.asc()).all()
        out["attributes"] = [
            {
                "id": a.id,
                "record_id": a.record_id,
                "evidence_id": a.evidence_id,
                "original_field_name": a.original_field_name,
                "normalized_field_name": a.normalized_field_name,
                "semantic_type": a.semantic_type,
                "original_value": a.original_value,
                "normalized_value": a.normalized_value,
                "source_platform": a.source_platform,
                "source_url": a.source_url,
                "collection_timestamp": a.collection_timestamp.isoformat() if a.collection_timestamp else None,
                "source_timestamp": a.source_timestamp.isoformat() if a.source_timestamp else None,
                "extraction_method": a.extraction_method,
                "confidence": a.confidence,
                "language": a.language,
                "is_duplicate": a.is_duplicate,
                "metadata": _safe_json(a.metadata_json),
            }
            for a in attrs
        ]
    return out
