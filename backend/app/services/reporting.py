"""15-section intelligence reporting in JSON, CSV, HTML, Markdown, and PDF with optional PII redaction."""
from __future__ import annotations

import csv
import html
import io
import json
import re
from sqlalchemy.orm import Session

from app.models import ExtractedAttribute, IntelligenceRecord, Investigation, InvestigationSummary
from app.services.analysis import build_correlated_context, serialize_summary
from app.services.temporal import build_timeline


METHODOLOGY_MAP = {
    "domain": "Passive public DNS, RDAP, certificate-transparency, TLS certificate, website metadata, and public social/image link extraction.",
    "ip": "Public IP RDAP registration, reverse DNS, IP geolocation/ASN, Shodan InternetDB enrichment, and common service port checks on globally routable addresses.",
    "url": "Safe public HTTP(S) URL inspection with pinned-IP validation, metadata/header checks, and indicator extraction.",
    "email": "Email syntax, public DNS mail-domain checks (MX/SPF/DMARC), public breach exposure feeds, and registered-platform presence checks.",
    "username": "Public profile discovery and cross-platform social/identity link extraction across developer, community, and social platforms.",
    "name": "Full-name public identity search, GitHub/Wikipedia lookup, social media index search, and candidate username permutation.",
    "organization": "Public GitHub organization profiles, domain links, and Wikipedia summary lookups.",
    "phone": "International numbering plan carrier/region/timezone parsing, messaging pivots, and public web mention discovery.",
    "crypto": "Public blockchain ledger inspection (Bitcoin, Ethereum, Litecoin, Dogecoin, Solana), token holdings, and counterparty tracing.",
    "hash": "Cryptographic hash format inspection and authorized threat-feed reputation lookups.",
    "cert": "Certificate Transparency lookup by SHA-256 certificate fingerprint.",
    "asn": "RIPEstat Autonomous System overview, announced BGP prefixes, and authoritative abuse contacts.",
    "image": "Image format inspection, cryptographic/perceptual hashing, EXIF/GPS metadata extraction, and reverse-image lookup link generation.",
}


def redact_value(value: str, kind: str = "") -> str:
    if not value:
        return value
    if kind == "email" or ("@" in value and "." in value.split("@", 1)[-1]):
        local, dom = value.split("@", 1)
        masked_local = (local[:2] + "***") if len(local) > 2 else "***"
        return f"{masked_local}@{dom}"
    if kind == "phone" or (value.startswith("+") and len(value) >= 8 and value[1:].isdigit()):
        return value[:4] + "****" + value[-2:]
    if kind == "crypto" and len(value) > 16:
        return value[:6] + "..." + value[-4:]
    return re.sub(r"\b([A-Za-z0-9._%+-]{2})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", r"\1***@\2", value)


def build_report_data(db: Session, record: Investigation, *, redact: bool = False, entity_type_filter: str | None = None) -> tuple[dict, list[str], str]:
    content = build_correlated_context(db, record)
    summary_record = db.query(InvestigationSummary).filter_by(investigation_id=record.id).first()
    summary_block = summary_record.summary_text if summary_record else ""
    content["ai_summary"] = serialize_summary(summary_record) if summary_record else None
    timeline = build_timeline(db, record)
    content["timeline"] = timeline[:40]
    intel_recs = db.query(IntelligenceRecord).filter_by(investigation_id=record.id).order_by(IntelligenceRecord.id.desc()).limit(25).all()
    intel_attrs = db.query(ExtractedAttribute).filter_by(investigation_id=record.id).order_by(ExtractedAttribute.id.asc()).limit(250).all()
    content["extracted_attributes"] = [
        {
            "record_id": a.record_id,
            "original_field_name": a.original_field_name,
            "normalized_field_name": a.normalized_field_name,
            "semantic_type": a.semantic_type,
            "original_value": redact_value(a.original_value, a.semantic_type) if redact else a.original_value,
            "normalized_value": redact_value(a.normalized_value, a.semantic_type) if redact else a.normalized_value,
            "source_platform": a.source_platform,
            "extraction_method": a.extraction_method,
            "confidence": a.confidence,
            "evidence_id": a.evidence_id,
        }
        for a in intel_attrs
    ]
    content["redacted"] = redact

    entities = content["entities"]
    if entity_type_filter:
        entities = [e for e in entities if e["type"] == entity_type_filter]
        content["entities"] = entities

    if redact:
        content["investigation"]["target"] = redact_value(content["investigation"]["target"], content["investigation"]["target_type"])
        for e in content["entities"]:
            e["value"] = redact_value(e["value"], e["type"])
            e["label"] = redact_value(e["label"], e["type"])
        for r in content["relationships"]:
            r["source"] = redact_value(r["source"])
            r["target"] = redact_value(r["target"])
        summary_block = redact_value(summary_block)

    methodology = METHODOLOGY_MAP.get(record.target_type, "Passive public-source lookups only.")
    ev_items = content["evidence"]
    rels = content["relationships"]
    contras = content.get("contradictions") or []
    hyps = content.get("hypotheses") or []
    corr = content.get("correlations") or {}
    sources = sorted({e["source"] for e in ev_items})
    avg_conf = round(sum(e["confidence"] for e in ev_items) / len(ev_items), 2) if ev_items else 0.0
    avg_rel = round(sum(e.get("source_reliability", 0.8) for e in ev_items) / len(ev_items), 2) if ev_items else 0.0

    lines: list[str] = [
        "ARGUS OSINT INTELLIGENCE REPORT",
        f"Title: {record.title}",
        f"Target: {content['investigation']['target']} ({record.target_type}) | Mode: {record.mode} | Status: {record.status}",
        f"Created: {record.created_at.isoformat() if record.created_at else 'Unknown'} | Redacted: {'Yes' if redact else 'No'}",
        "",
        "1. EXECUTIVE SUMMARY",
        summary_block or "No AI/correlated executive brief generated yet.",
        "",
        "2. INVESTIGATION SCOPE",
        record.description or "Authorized passive public-source collection within configured hop and task budgets.",
        "",
        "3. METHODOLOGY",
        methodology,
        "No authentication bypass, intrusive scanning, exploitation, or private content extraction was performed.",
        "",
        "4. TARGETS",
        f"- Primary: [{record.target_type}] {content['investigation']['target']}",
        "",
        "5. KEY FINDINGS & RISK SIGNALS",
    ]
    for sig in (corr.get("risk_signals") or []):
        lines.append(f"- [{sig['severity'].upper()}] {sig['category']}: {sig['detail']}")
    if not corr.get("risk_signals"):
        lines.append("- No critical exposure or risk signals flagged.")

    lines += ["", f"6. DISCOVERED ENTITIES ({len(entities)})"]
    for item in entities:
        lines.append(f"- [{item['type']}] {item['value']} (confidence {item['confidence']:.2f}, sources {item.get('source_count', 1)})")

    if intel_recs:
        lines += ["", f"6B. INGESTED INTELLIGENCE RECORDS & EXTRACTED ATTRIBUTES ({len(intel_recs)} records, {len(intel_attrs)} attributes)"]
        for rec in intel_recs[:10]:
            lines.append(
                f"- Record #{rec.id}: {rec.title} [{rec.content_format}/{rec.language}] | Platform: {rec.source_platform} | "
                f"Collected: {rec.collection_timestamp.isoformat() if rec.collection_timestamp else 'n/a'} | "
                f"Source TS: {rec.source_timestamp.isoformat() if rec.source_timestamp else 'n/a'} | Evidence E{rec.evidence_id}"
            )
        for attr in content["extracted_attributes"][:25]:
            lines.append(
                f"  * {attr['original_field_name']} -> {attr['normalized_field_name']} ({attr['semantic_type']}): "
                f"{attr['normalized_value'][:100]} [conf {attr['confidence']:.2f}, {attr['extraction_method']}, E{attr['evidence_id']}]"
            )

    lines += ["", f"7. INTELLIGENCE RELATIONSHIPS ({len(rels)})"]
    for item in rels:
        kind_tag = "INFERRED" if item.get("is_inferred") else "OBSERVED"
        lines.append(f"- [{kind_tag}] {item['source']} --{item['type']}--> {item['target']} ({item['confidence']:.2f}): {item['explanation']}")

    lines += ["", f"8. SUPPORTING EVIDENCE ({len(ev_items)})"]
    for item in ev_items:
        lines.append(f"- E{item['id']} | {item['module']} | {item['source']} | {item['verification']} | reliability {item.get('source_reliability', 0.8):.2f} | {item['freshness']} | {item['collected_at']}")

    lines += [
        "",
        "9. CONFIDENCE & SOURCE RELIABILITY ASSESSMENTS",
        f"- Average evidence confidence: {avg_conf:.2f} | Average source reliability: {avg_rel:.2f}",
        f"- Observed relationships are explicitly separated from inferred hypotheses.",
        "",
        f"10. CONTRADICTIONS ({len(contras)})",
    ]
    for c in contras:
        lines.append(f"- [{c['severity'].upper()}] {c['title']} ({c['status']}): {c['explanation']}")
    if not contras:
        lines.append("- No contradictions detected.")

    lines += ["", f"11. COMPETING HYPOTHESES ({len(hyps)})"]
    for h in hyps:
        lines.append(f"- {h['title']} (confidence {h['confidence']:.2f}, status {h['status']}): {h['description']}")
    if not hyps:
        lines.append("- No hypotheses generated yet.")

    lines += ["", f"12. TIMELINE ({len(timeline[:20])} recent events)"]
    for ev in timeline[:20]:
        lines.append(f"- {ev.get('timestamp') or ''} | {ev['title']} — {ev['detail']}")

    lines += [
        "",
        "13. IMPORTANT LIMITATIONS",
        "Findings reflect the cited source and collection timestamp. Shared hosting, DNS, certificates, or infrastructure are not proof of common ownership. Missing observations are not proof of absence.",
        "",
        "14. RECOMMENDED NEXT STEPS",
    ]
    for piv in (corr.get("recommended_pivots") or [])[:6]:
        lines.append(f"- Pivot to [{piv['target_type']}] {piv['target']}: {piv['reason']}")
    if not corr.get("recommended_pivots"):
        lines.append("- No uninvestigated pivot indicators queued.")

    lines += ["", f"15. SOURCE REFERENCES ({len(sources)})"]
    for src in sources:
        lines.append(f"- {src}")
    lines += ["", "Generated by ARGUS OSINT Intelligence Platform."]

    md_lines = [f"# {record.title}", "", f"**Target:** `{content['investigation']['target']}` ({record.target_type}) · **Mode:** `{record.mode}` · **Status:** `{record.status}`", ""]
    for line in lines[4:]:
        if re.match(r"^\d+\.\s+[A-Z0-9 &]+$", line):
            md_lines.append(f"## {line}")
        else:
            md_lines.append(line)

    return content, lines, "\n".join(md_lines)


def render_csv_report(content: dict) -> str:
    stream = io.StringIO()
    writer = csv.writer(stream)

    def csv_safe(value):
        if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
            return "'" + value
        return value

    writer.writerow(["record_type", "type", "value", "source", "confidence", "details"])
    for item in content["entities"]:
        writer.writerow(["entity", csv_safe(item["type"]), csv_safe(item["value"]), "", item["confidence"], ""])
    for item in content["relationships"]:
        writer.writerow(["relationship", csv_safe(item["type"]), csv_safe(item["source"] + " -> " + item["target"]), "", item["confidence"], csv_safe(item["explanation"])])
    for item in content["evidence"]:
        writer.writerow(["evidence", csv_safe(item["module"]), csv_safe(item["source"]), csv_safe(item["url"]), item["confidence"], csv_safe(json.dumps(item["data"], ensure_ascii=False))])
    for item in content.get("contradictions") or []:
        writer.writerow(["contradiction", csv_safe(item["category"]), csv_safe(item["title"]), item["status"], item["severity"], csv_safe(item["explanation"])])
    for item in content.get("hypotheses") or []:
        writer.writerow(["hypothesis", csv_safe(item["hypothesis_type"]), csv_safe(item["title"]), item["status"], item["confidence"], csv_safe(item["description"])])
    return stream.getvalue()


def render_html_report(lines: list[str]) -> str:
    body = "\n".join(html.escape(line) for line in lines)
    return "<!doctype html><html><head><meta charset='utf-8'><title>ARGUS Intelligence Report</title><style>body{font:14px/1.6 ui-monospace,monospace;max-width:1040px;margin:40px auto;padding:0 24px;color:#18202a;background:#f8fafc}pre{white-space:pre-wrap}</style></head><body><pre>" + body + "</pre></body></html>"
