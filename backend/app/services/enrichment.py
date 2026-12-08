from datetime import datetime, timezone
import json
from sqlalchemy.orm import Session
from app.collectors.apps_osint import KNOWN_SERVICE_ALIASES, lookup_local_app, lookup_public_app
from app.collectors.base import CollectionResult, entity, evidence
from app.collectors.image_osint import ImageOSINTCollector
from app.collectors.network import IPGeolocationCollector
from app.collectors.social import UsernameConnectionsCollector, UsernamePlatformsCollector
from app.collectors.threat_intel import ThreatIntelCollector
from app.models import Entity, Investigation, ModuleRun
from app.services.correlation import persist_result


def _now():
    return datetime.now(timezone.utc)


def _safe_json(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


class _DynamicCollectorProxy:
    def __init__(self, module_id: str, name: str):
        self.module_id = module_id
        self.name = name


def _canonical_service(name: str) -> str:
    low = name.strip().lower()
    if low in KNOWN_SERVICE_ALIASES:
        return KNOWN_SERVICE_ALIASES[low]
    for key, canonical in KNOWN_SERVICE_ALIASES.items():
        if key in low:
            return canonical
    return name.strip().split("(", 1)[0].strip()


def run_dynamic_enrichment(db: Session, investigation: Investigation):
    """Dynamic Hop-2 correlation across breaches, apps, confirmed usernames, IPs, and discovered pictures."""
    db.refresh(investigation)
    if investigation.status == "cancelled":
        return

    entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()

    # 1. Correlate Breaches, Registered Platforms & Existing Apps -> App Store / Google Play App entities
    breaches = [e for e in entities if e.entity_type == "breach"]
    profiles = [e for e in entities if e.entity_type == "social_profile"]
    existing_apps = [e for e in entities if e.entity_type == "app"]
    if breaches or profiles or existing_apps:
        run = ModuleRun(investigation_id=investigation.id, module_id="dynamic.app_correlation", status="running", started_at=_now())
        db.add(run)
        db.commit()
        try:
            service_records: dict[str, dict] = {}
            for b in breaches:
                svc = _canonical_service(b.value)
                entry = service_records.setdefault(svc.lower(), {"term": svc, "breaches": [], "profiles": [], "matched_emails": [], "matched_usernames": []})
                entry["breaches"].append(b.value)
                if investigation.target_type == "email":
                    entry["matched_emails"].append(investigation.target)
            for p in profiles:
                pdata = _safe_json(p.data_json)
                plat = str(pdata.get("platform") or "").strip()
                if not plat:
                    continue
                svc = _canonical_service(plat)
                entry = service_records.setdefault(svc.lower(), {"term": svc, "breaches": [], "profiles": [], "matched_emails": [], "matched_usernames": []})
                entry["profiles"].append(p.value)
                if pdata.get("email"):
                    entry["matched_emails"].append(str(pdata["email"]))
                if pdata.get("handle") or pdata.get("username"):
                    entry["matched_usernames"].append(str(pdata.get("handle") or pdata.get("username")))
            for app_ent in existing_apps:
                adata = _safe_json(app_ent.data_json)
                svc = _canonical_service(str(adata.get("service") or app_ent.value))
                entry = service_records.setdefault(svc.lower(), {"term": svc, "breaches": [], "profiles": [], "matched_emails": [], "matched_usernames": []})
                if adata.get("email"):
                    entry["matched_emails"].append(str(adata["email"]))

            # Prioritize services that have breaches or confirmed platform accounts (cap at 8 lookups, local catalog first)
            prioritized = sorted(
                service_records.values(),
                key=lambda x: (-(len(x["breaches"]) * 2 + len(x["profiles"])), x["term"]),
            )[:8]

            res = CollectionResult()
            correlated_apps: list[dict] = []
            live_lookups = 0
            for item in prioritized:
                term = item["term"]
                local_hit = lookup_local_app(term)
                if local_hit:
                    app_info = local_hit
                elif live_lookups < 3:
                    live_lookups += 1
                    matches = lookup_public_app(term, limit=1)
                    app_info = matches[0] if matches else {"name": term, "source": "Service correlation", "confidence": 0.45}
                else:
                    app_info = {"name": term, "source": "Service correlation", "confidence": 0.45}
                app_name = app_info.get("name") or term
                app_conf = float(app_info.get("confidence") or 0.65)
                app_payload = {
                    **app_info,
                    "service": term,
                    "breached": bool(item["breaches"]),
                    "registered": bool(item["profiles"]),
                    "linked_breaches": item["breaches"],
                    "matched_emails": sorted(set(item["matched_emails"])),
                    "matched_usernames": sorted(set(item["matched_usernames"])),
                }
                res.entities.append(entity("app", app_name, f"{app_name}", app_payload, min(0.92, app_conf)))
                for b_val in item["breaches"]:
                    res.relationships.append({
                        "source": b_val,
                        "target": app_name,
                        "type": "breach_of_app",
                        "explanation": f"Correlates the '{b_val}' breach record to the '{app_name}' application/service.",
                        "confidence": 0.85,
                    })
                for p_val in item["profiles"]:
                    res.relationships.append({
                        "source": p_val,
                        "target": app_name,
                        "type": "account_on_app",
                        "explanation": f"Discovered account on '{p_val}' corresponds to the '{app_name}' application/service.",
                        "confidence": 0.88,
                    })
                if app_info.get("icon_url"):
                    icon = app_info["icon_url"]
                    res.entities.append(entity("image", icon, f"{app_name} app icon", {"image_url": icon, "app": app_name}, 0.82))
                    res.relationships.append({
                        "source": app_name,
                        "target": icon,
                        "type": "uses_icon",
                        "explanation": "Public App Store listing publishes this icon.",
                        "confidence": 0.82,
                    })
                correlated_apps.append(app_payload)

            if correlated_apps:
                res.evidence.append(evidence(
                    "dynamic.app_correlation",
                    "Dynamic Breach-to-App & Platform Correlator",
                    "https://play.google.com/store/apps",
                    {"correlated_count": len(correlated_apps), "apps": correlated_apps},
                    0.85,
                ))
            added, ev_cnt = persist_result(db, investigation.id, _DynamicCollectorProxy("dynamic.app_correlation", "Dynamic App Correlator"), res)
            run.status = "completed"
            run.found_count = added + ev_cnt
            run.finished_at = _now()
            db.commit()
        except Exception as exc:
            db.rollback()
            run = db.query(ModuleRun).filter_by(id=run.id).first()
            if run:
                run.status = "failed"
                run.error_message = str(exc)[:400]
                run.finished_at = _now()
                db.commit()

    # 2. Email or Name -> Confirmed usernames & email local-part handles -> Auto-expand social/gaming platforms
    db.refresh(investigation)
    if investigation.status != "cancelled" and investigation.target_type in {"email", "name"}:
        entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
        min_conf = 0.68 if investigation.target_type == "email" else 0.78
        candidate_usernames = sorted(
            [e for e in entities if e.entity_type == "username" and e.confidence >= min_conf],
            key=lambda e: (-float(e.confidence), e.value),
        )
        seen_unames: list[str] = []
        for ue in candidate_usernames:
            if ue.value.lower() not in {x.lower() for x in seen_unames}:
                seen_unames.append(ue.value)
            if len(seen_unames) >= 2:
                break
        if seen_unames:
            run = ModuleRun(investigation_id=investigation.id, module_id="dynamic.username_pivot", status="running", started_at=_now())
            db.add(run)
            db.commit()
            try:
                total_added = 0
                for uname in seen_unames:
                    for collector in (UsernamePlatformsCollector(), UsernameConnectionsCollector()):
                        sub_res = collector.collect(uname)
                        a, ec = persist_result(db, investigation.id, collector, sub_res)
                        total_added += a + ec
                run.status = "completed"
                run.found_count = total_added
                run.finished_at = _now()
                db.commit()
            except Exception as exc:
                db.rollback()
                run = db.query(ModuleRun).filter_by(id=run.id).first()
                if run:
                    run.status = "failed"
                    run.error_message = str(exc)[:400]
                    run.finished_at = _now()
                    db.commit()

    # 3. Domain -> Primary Public IP -> Geo + Threat Intel
    db.refresh(investigation)
    if investigation.status != "cancelled" and investigation.target_type == "domain":
        entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
        ips = [e for e in entities if e.entity_type == "ip"]
        if ips:
            primary_ip = ips[0].value
            run = ModuleRun(investigation_id=investigation.id, module_id="dynamic.ip_pivot", status="running", started_at=_now())
            db.add(run)
            db.commit()
            try:
                total_added = 0
                for collector in (IPGeolocationCollector(), ThreatIntelCollector()):
                    sub_res = collector.collect(primary_ip)
                    a, ec = persist_result(db, investigation.id, collector, sub_res)
                    total_added += a + ec
                run.status = "completed"
                run.found_count = total_added
                run.finished_at = _now()
                db.commit()
            except Exception as exc:
                db.rollback()
                run = db.query(ModuleRun).filter_by(id=run.id).first()
                if run:
                    run.status = "failed"
                    run.error_message = str(exc)[:400]
                    run.finished_at = _now()
                    db.commit()

    # 4. Discovered Images -> Auto EXIF/GPS/Hash inspection (top 2 non-Wikimedia images)
    db.refresh(investigation)
    if investigation.status != "cancelled" and investigation.target_type != "image":
        entities = db.query(Entity).filter_by(investigation_id=investigation.id).all()
        img_candidates = []
        for e in entities:
            if e.entity_type != "image":
                continue
            edata = _safe_json(e.data_json)
            if edata.get("hashes") or "wikimedia.org" in e.value:
                continue
            if e.value.startswith(("http://", "https://")):
                img_candidates.append(e.value)
        if img_candidates:
            run = ModuleRun(investigation_id=investigation.id, module_id="dynamic.image_forensics", status="running", started_at=_now())
            db.add(run)
            db.commit()
            total_added = 0
            img_collector = ImageOSINTCollector()
            for img_url in img_candidates[:2]:
                try:
                    sub_res = img_collector.collect(img_url)
                    a, ec = persist_result(db, investigation.id, img_collector, sub_res)
                    total_added += a + ec
                except Exception:
                    continue
            run.status = "completed"
            run.found_count = total_added
            run.finished_at = _now()
            db.commit()
