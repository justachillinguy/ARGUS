"""Dynamic investigation planner: mode budgets, priority scoring, deduplication, and hop-2+ discovery."""
from __future__ import annotations

import hashlib
import json
from sqlalchemy.orm import Session

from app.collectors.registry import COLLECTORS, collectors_for
from app.models import Entity, Investigation, InvestigationTarget, InvestigationTask, ModuleRun

MODE_PROFILES = {
    "quick": {"max_hops": 0, "max_tasks": 14, "allow_followups": False, "bypass_cache": False},
    "standard": {"max_hops": 1, "max_tasks": 40, "allow_followups": True, "bypass_cache": False},
    "deep": {"max_hops": 2, "max_tasks": 85, "allow_followups": True, "bypass_cache": False},
    "targeted": {"max_hops": 0, "max_tasks": 12, "allow_followups": False, "bypass_cache": False},
    "monitoring": {"max_hops": 1, "max_tasks": 25, "allow_followups": True, "bypass_cache": True},
    "manual": {"max_hops": 0, "max_tasks": 20, "allow_followups": False, "bypass_cache": False},
}

MODULE_PRIORITY = {
    "domain.dns": 98,
    "domain.rdap": 95,
    "domain.tls": 92,
    "domain.ct": 88,
    "domain.web_metadata": 85,
    "domain.email_dns": 82,
    "network.rdap": 95,
    "ip.geolocation": 94,
    "ip.internetdb": 92,
    "threat.intel": 90,
    "threat.vuln_intel": 72,
    "ip.ports": 75,
    "network.asn": 92,
    "email.dns": 94,
    "email.breaches": 95,
    "breach.universal": 92,
    "email.platforms": 90,
    "github.deep": 94,
    "apps.google_ecosystem": 89,
    "google.gaia": 94,
    "google.assetlinks": 91,
    "google.drive": 86,
    "dorks.osint_search": 80,
    "username.platforms": 95,
    "username.connections": 90,
    "social.deep_extract": 96,
    "image.metadata": 95,
    "phone.intel": 95,
    "crypto.blockchain": 95,
    "web.url": 94,
    "cert.ct": 93,
    "threat.hash": 93,
    "org.public_profile": 88,
    "web.social": 82,
    "web.footprint": 78,
    "web.discovery": 70,
    "name.identity": 92,
    "name.social_search": 86,
    "apps.store": 76,
    "domain.ip_catalog": 74,
}

# Map discovered entity types -> follow-up collectors and target types
FOLLOWUP_RULES: dict[str, list[tuple[str, str, int, float, str]]] = {
    "ip": [
        ("ip.geolocation", "ip", 78, 0.7, "Enrich discovered public IP with geolocation and ASN"),
        ("ip.internetdb", "ip", 76, 0.7, "Check Shodan InternetDB ports, CPEs, and CVEs"),
        ("threat.intel", "ip", 80, 0.7, "Check OTX, Feodo Tracker, Tor, and RIPEstat abuse contacts"),
        ("breach.universal", "ip", 75, 0.75, "Check Hudson Rock Cavalier infostealer exposure for discovered IP"),
    ],
    "domain": [
        ("domain.dns", "domain", 72, 0.8, "Resolve DNS records for discovered domain"),
        ("threat.intel", "domain", 74, 0.75, "Check threat pulses for discovered domain"),
        ("breach.universal", "domain", 78, 0.8, "Check HIBP, XposedOrNot & Hudson Rock domain breach exposure"),
    ],
    "subdomain": [
        ("domain.dns", "domain", 64, 0.85, "Resolve DNS A/AAAA/CNAME for high-value subdomain"),
        ("domain.tls", "domain", 60, 0.85, "Inspect TLS certificate on subdomain"),
    ],
    "email": [
        ("email.breaches", "email", 82, 0.8, "Check public breach exposure for discovered email"),
        ("email.platforms", "email", 75, 0.8, "Check registered public platforms for discovered email"),
        ("github.deep", "email", 74, 0.8, "Search GitHub accounts and commit authors for discovered email"),
        ("apps.google_ecosystem", "email", 72, 0.8, "Check Google Play Games & Google ecosystem signals"),
    ],
    "username": [
        ("social.deep_extract", "username", 85, 0.85, "Extract public posts, likes, comments, shares, reposts, hashtags, and bio links across social platforms"),
        ("username.platforms", "username", 82, 0.82, "Enumerate public platforms for confirmed username"),
        ("breach.universal", "username", 80, 0.82, "Check Hudson Rock, HIBP & XposedOrNot exposure for username"),
        ("username.connections", "username", 78, 0.82, "Extract profile connections and links for username"),
        ("github.deep", "username", 76, 0.82, "Inspect GitHub repos, SSH/GPG keys, social accounts, and commit emails"),
        ("apps.google_ecosystem", "username", 72, 0.82, "Check Google Play Games, YouTube, and gaming footprints"),
    ],
    "image": [
        ("image.metadata", "image", 68, 0.75, "Extract EXIF/GPS/hashes for discovered image"),
    ],
    "asn": [
        ("network.asn", "asn", 70, 0.85, "Fetch announced prefixes and holder metadata for ASN"),
    ],
    "cert": [
        ("cert.ct", "cert", 72, 0.85, "Look up SAN hostnames sharing certificate fingerprint"),
    ],
    "gaia": [
        ("google.gaia", "gaia", 90, 0.60, "Validate a user-supplied numeric identifier and report availability/authorization status for requested Google account fields"),
    ],
}


def make_dedup_key(module_id: str, target_type: str, target_value: str) -> str:
    raw = f"{module_id}:{target_type}:{target_value.strip().lower().rstrip('.')}"
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


def effective_limits(investigation: Investigation) -> dict:
    profile = MODE_PROFILES.get(investigation.mode or "standard", MODE_PROFILES["standard"])
    max_hops = min(investigation.max_hops if investigation.max_hops is not None else profile["max_hops"], profile["max_hops"])
    if investigation.mode in {"deep", "standard"} and investigation.max_hops is not None:
        max_hops = investigation.max_hops
    max_tasks = min(investigation.max_tasks or profile["max_tasks"], 200)
    return {
        "max_hops": max_hops,
        "max_tasks": max_tasks,
        "allow_followups": profile["allow_followups"] and max_hops > 0,
        "bypass_cache": profile["bypass_cache"],
    }


def enqueue_task(
    db: Session,
    investigation: Investigation,
    module_id: str,
    target_type: str,
    target_value: str,
    *,
    priority: int = 50,
    hop_depth: int = 0,
    parent_task_id: int | None = None,
    reason: str = "",
    allow_rerun: bool = False,
) -> InvestigationTask | None:
    limits = effective_limits(investigation)
    if hop_depth > limits["max_hops"] and hop_depth > 0:
        return None
    total_tasks = db.query(InvestigationTask).filter_by(investigation_id=investigation.id).count()
    if total_tasks >= limits["max_tasks"] and not allow_rerun:
        return None

    dedup = make_dedup_key(module_id, target_type, target_value)
    if not allow_rerun:
        existing = (
            db.query(InvestigationTask)
            .filter(
                InvestigationTask.investigation_id == investigation.id,
                InvestigationTask.dedup_key == dedup,
                InvestigationTask.status.in_(["queued", "running", "completed", "paused"]),
            )
            .first()
        )
        if existing:
            return None

    task = InvestigationTask(
        investigation_id=investigation.id,
        module_id=module_id,
        target_type=target_type,
        target_value=target_value,
        dedup_key=dedup,
        status="queued",
        priority=priority,
        hop_depth=hop_depth,
        parent_task_id=parent_task_id,
        reason=reason,
    )
    db.add(task)
    db.flush()

    run = ModuleRun(
        investigation_id=investigation.id,
        module_id=module_id,
        status="pending",
        task_id=task.id,
        hop_depth=hop_depth,
        priority=priority,
        target_value=target_value,
    )
    db.add(run)
    db.flush()
    return task


def plan_initial_tasks(
    db: Session,
    investigation: Investigation,
    requested_module_ids: list[str] | None = None,
) -> list[InvestigationTask]:
    """Create initial prioritized task queue for all targets in an investigation."""
    targets = db.query(InvestigationTarget).filter_by(investigation_id=investigation.id).all()
    if not targets:
        targets = [
            InvestigationTarget(
                investigation_id=investigation.id,
                target_type=investigation.target_type,
                target=investigation.target,
                normalized_target=investigation.target.lower(),
                is_primary=True,
            )
        ]
        db.add(targets[0])
        db.flush()

    created: list[InvestigationTask] = []
    allow_rerun = bool(requested_module_ids) or (investigation.status in {"completed", "partially_completed", "failed", "cancelled"})

    # In rerun on same investigation, allow fresh tasks while still deduplicating within the same queue batch
    seen_batch: set[str] = set()
    for t in targets:
        modules = collectors_for(t.target_type)
        if requested_module_ids:
            valid = {m.module_id for m in modules}
            missing = [mid for mid in requested_module_ids if mid not in valid]
            if missing and t.is_primary:
                raise ValueError("Unsupported module(s) for this target: " + ", ".join(missing))
            modules = [m for m in modules if m.module_id in requested_module_ids]

        if investigation.mode == "quick" and not requested_module_ids:
            # Quick mode selects top priority fast collectors
            modules = sorted(modules, key=lambda m: -MODULE_PRIORITY.get(m.module_id, 50))[:5]

        for mod in modules:
            dkey = make_dedup_key(mod.module_id, t.target_type, t.target)
            if dkey in seen_batch:
                continue
            seen_batch.add(dkey)
            prio = MODULE_PRIORITY.get(mod.module_id, 60)
            if not t.is_primary:
                prio = max(30, prio - 10)
            task = enqueue_task(
                db,
                investigation,
                mod.module_id,
                t.target_type,
                t.target,
                priority=prio,
                hop_depth=0,
                reason=f"Initial {investigation.mode} plan for {t.target_type} target",
                allow_rerun=allow_rerun,
            )
            if task:
                created.append(task)

    db.commit()
    return created


def plan_followup_tasks(
    db: Session,
    investigation: Investigation,
    parent_task: InvestigationTask,
    discovered_entities: list[Entity],
) -> list[InvestigationTask]:
    """Evaluate newly discovered entities and enqueue high-value follow-up tasks within scope/budget."""
    limits = effective_limits(investigation)
    if not limits["allow_followups"]:
        return []
    next_hop = parent_task.hop_depth + 1
    if next_hop > limits["max_hops"]:
        return []

    scheduled: list[InvestigationTask] = []
    per_type_caps = {"subdomain": 3, "ip": 3, "image": 2, "email": 2, "username": 2, "domain": 2, "asn": 2, "cert": 2}
    counts: dict[str, int] = {}

    for ent in discovered_entities:
        etype = ent.entity_type
        rules = FOLLOWUP_RULES.get(etype)
        if not rules:
            continue
        if counts.get(etype, 0) >= per_type_caps.get(etype, 2):
            continue
        # Skip Wikimedia decorative icons or self-target loops
        if etype == "image" and ("wikimedia.org" in ent.value or not ent.value.startswith(("http://", "https://"))):
            continue
        if ent.normalized_value == investigation.target.strip().lower().rstrip("."):
            continue

        added_for_entity = False
        for mod_id, ttype, prio, min_conf, reason in rules:
            if ent.confidence < min_conf:
                continue
            if mod_id not in COLLECTORS:
                continue
            task = enqueue_task(
                db,
                investigation,
                mod_id,
                ttype,
                ent.value,
                priority=max(20, prio - next_hop * 12),
                hop_depth=next_hop,
                parent_task_id=parent_task.id,
                reason=f"Hop-{next_hop} pivot from {ent.entity_type} '{ent.value}': {reason}",
            )
            if task:
                scheduled.append(task)
                added_for_entity = True
        if added_for_entity:
            counts[etype] = counts.get(etype, 0) + 1

    if scheduled:
        db.commit()
    return scheduled
