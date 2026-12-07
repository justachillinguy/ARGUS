"""Lightweight stdio Model Context Protocol (MCP) server for ARGUS AI agents.

Exposes ARGUS investigations, task-specific prompt compilation, collector execution,
Play Games / GitHub / important app catalogs, and AI Mode agent submission over JSON-RPC stdio.
"""
from __future__ import annotations

import json
import sys
from typing import Any

from app.collectors.apps_catalog import search_important_apps
from app.collectors.apps_osint import search_all_play_store, search_play_catalog
from app.collectors.registry import COLLECTORS, public_module_catalog
from app.core.database import SessionLocal, engine
from app.core.migrations import migrate_schema
from app.models import AITaskPrompt, Investigation
from app.services.ai_mode import (
    AI_MODES, build_task_prompts, execute_task_prompt, serialize_task_prompt,
)
from app.services.analysis import build_correlated_context
from app.services.decoding import analyze_encodings_and_obfuscation
from app.services.dorks import compile_dorks_for_target
from app.services.image_geolocation import analyze_image2location
from app.services.palantir_fusion import build_palantir_fusion_dossier
from app.services.intelligence_engine import ingest_intelligence_record, serialize_intelligence_record
from app.services.runner import execute_investigation, schedule_module_runs

TOOLS: list[dict[str, Any]] = [
    {
        "name": "argus_list_investigations",
        "description": "List local ARGUS OSINT investigations with their IDs, targets, status, and AI mode.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "argus_get_investigation_context",
        "description": "Get entities, correlations, app_matrix (including Google Play Games & GitHub), contradictions, and hypotheses for an investigation.",
        "inputSchema": {
            "type": "object",
            "properties": {"investigation_id": {"type": "integer"}},
            "required": ["investigation_id"],
        },
    },
    {
        "name": "argus_set_ai_mode",
        "description": "Switch an investigation's AI Mode between manual, hybrid (human + endpoint), and ai_only (Full AI agent task-prompt mode).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "ai_mode": {"type": "string", "enum": list(AI_MODES)},
            },
            "required": ["investigation_id", "ai_mode"],
        },
    },
    {
        "name": "argus_build_task_prompts",
        "description": "Build task-specific OSINT prompts for an investigation (or a custom goal/target app such as Google Play Games or GitHub).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "task_goal": {"type": "string"},
                "target_app": {"type": "string"},
            },
            "required": ["investigation_id"],
        },
    },
    {
        "name": "argus_get_task_prompts",
        "description": "List and read compiled task-specific prompts for an investigation.",
        "inputSchema": {
            "type": "object",
            "properties": {"investigation_id": {"type": "integer"}},
            "required": ["investigation_id"],
        },
    },
    {
        "name": "argus_submit_task_result",
        "description": "Submit an AI agent's completed analysis and optional safe actions back into an ARGUS task prompt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "prompt_id": {"type": "integer"},
                "agent_name": {"type": "string"},
                "response_text": {"type": "string"},
                "proposed_actions": {"type": "array", "items": {"type": "object"}},
                "auto_apply": {"type": "boolean"},
            },
            "required": ["investigation_id", "prompt_id", "response_text"],
        },
    },
    {
        "name": "argus_run_collector",
        "description": "Execute a specific ARGUS OSINT collector module (e.g. github.deep, apps.google_ecosystem, email.platforms, username.platforms) on an investigation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "module_id": {"type": "string"},
            },
            "required": ["investigation_id", "module_id"],
        },
    },
    {
        "name": "argus_search_apps",
        "description": "Search ARGUS's 110+ curated important apps (Google Play Games, GitHub, gaming, social) and 25,000+ Google Play Store catalog.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "games_only": {"type": "boolean"},
            },
            "required": [],
        },
    },
    {
        "name": "argus_decode_text",
        "description": "Analyze text for Base64, Base32, hex, URL/HTML/Unicode escapes, ROT13/Caesar, compression signatures, entropy, and nested encodings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "max_depth": {"type": "integer"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "argus_ingest_intelligence",
        "description": "Ingest structured/unstructured intelligence content into an ARGUS investigation for universal attribute extraction, decoding, URL parsing, and correlation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "title": {"type": "string"},
                "raw_content": {"type": "string"},
                "source_platform": {"type": "string"},
                "source_url": {"type": "string"},
                "source_key": {"type": "string"},
            },
            "required": ["investigation_id", "raw_content"],
        },
    },
    {
        "name": "argus_compile_ghdb_dorks",
        "description": "Compile Exploit-DB GHDB & Google OSINT dorks for a domain, email, username, app package, or phone target.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "target_type": {"type": "string"},
                "category": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "argus_search_all_play_store",
        "description": "Search across the 25,000+ Play Store catalog AND live Google Play Store listings for any Android app or package ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "argus_run_image2location",
        "description": "Run Palantir-grade evidence-based Image2Location geolocation (EXIF/XMP/timezone meridian/solar chronolocation/OSM/Wikipedia) on an investigation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
                "image_entity_id": {"type": "integer"},
                "landmark": {"type": "string"},
                "sign_text": {"type": "string"},
                "city_hint": {"type": "string"},
                "country_hint": {"type": "string"},
                "shadow_azimuth_deg": {"type": "number"},
                "shadow_ratio": {"type": "number"},
                "save_hypotheses": {"type": "boolean"},
            },
            "required": ["investigation_id"],
        },
    },
    {
        "name": "argus_palantir_fusion",
        "description": "Generate a Palantir Multi-INT OSINT Fusion Dossier (GEOINT + SOCMINT + CYBINT + chronolocation anomalies) for an investigation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "investigation_id": {"type": "integer"},
            },
            "required": ["investigation_id"],
        },
    },
]


def handle_tool_call(name: str, args: dict[str, Any]) -> Any:
    with SessionLocal() as db:
        if name == "argus_list_investigations":
            invs = db.query(Investigation).order_by(Investigation.updated_at.desc()).limit(50).all()
            return [
                {
                    "id": i.id,
                    "title": i.title,
                    "target": i.target,
                    "target_type": i.target_type,
                    "status": i.status,
                    "ai_mode": getattr(i, "ai_mode", None) or "hybrid",
                }
                for i in invs
            ]

        if name == "argus_search_apps":
            q = str(args.get("query") or "")
            games_only = bool(args.get("games_only", False))
            return {
                "important_apps": search_important_apps(q, games_only=games_only, limit=30),
                "play_catalog_matches": search_play_catalog(q, limit=15) if q else [],
                "modules_count": len(public_module_catalog()),
            }

        if name == "argus_decode_text":
            return analyze_encodings_and_obfuscation(str(args["content"]), max_depth=int(args.get("max_depth", 3)))

        if name == "argus_compile_ghdb_dorks":
            return compile_dorks_for_target(
                str(args.get("target") or ""),
                target_type=str(args.get("target_type") or "domain"),
                category=str(args.get("category") or ""),
                query=str(args.get("query") or ""),
            )

        if name == "argus_search_all_play_store":
            return search_all_play_store(str(args.get("query") or ""), limit=int(args.get("limit", 20)))

        inv_id = int(args["investigation_id"])
        inv = db.query(Investigation).filter_by(id=inv_id).first()
        if not inv:
            raise ValueError(f"Investigation #{inv_id} not found")

        if name == "argus_ingest_intelligence":
            rec = ingest_intelligence_record(
                db,
                owner_id=inv.owner_id,
                investigation=inv,
                title=str(args.get("title") or "Agent Ingested Record"),
                raw_content=str(args["raw_content"]),
                source_platform=str(args.get("source_platform") or "agent"),
                source_url=str(args.get("source_url") or ""),
                source_key=str(args.get("source_key") or ""),
            )
            return serialize_intelligence_record(db, rec, include_attributes=True)

        if name == "argus_get_investigation_context":
            return build_correlated_context(db, inv)

        if name == "argus_set_ai_mode":
            mode = str(args["ai_mode"])
            if mode not in AI_MODES:
                raise ValueError(f"Invalid ai_mode '{mode}'. Choose one of: {', '.join(AI_MODES)}")
            inv.ai_mode = mode
            db.commit()
            return {"investigation_id": inv.id, "ai_mode": inv.ai_mode}

        if name == "argus_build_task_prompts":
            rows = build_task_prompts(
                db,
                inv,
                custom_goal=str(args.get("task_goal") or ""),
                target_app=str(args.get("target_app") or ""),
            )
            return [serialize_task_prompt(r) for r in rows]

        if name == "argus_get_task_prompts":
            rows = db.query(AITaskPrompt).filter_by(investigation_id=inv.id).order_by(AITaskPrompt.id.desc()).all()
            return [serialize_task_prompt(r) for r in rows]

        if name == "argus_submit_task_result":
            prompt_id = int(args["prompt_id"])
            row = db.query(AITaskPrompt).filter_by(id=prompt_id, investigation_id=inv.id).first()
            if not row:
                raise ValueError(f"Task prompt #{prompt_id} not found")
            return execute_task_prompt(
                db,
                inv,
                row,
                via="agent",
                agent_name=str(args.get("agent_name") or "mcp-agent"),
                response_text=str(args["response_text"]),
                proposed_actions=args.get("proposed_actions"),
                auto_apply=bool(args.get("auto_apply", False)),
            )

        if name == "argus_run_image2location":
            clues = {
                k: args.get(k)
                for k in ("landmark", "sign_text", "city_hint", "country_hint", "shadow_azimuth_deg", "shadow_ratio")
                if args.get(k) not in (None, "")
            }
            return analyze_image2location(
                db,
                inv,
                image_entity_id=int(args["image_entity_id"]) if args.get("image_entity_id") is not None else None,
                clues=clues,
                run_external_lookups=True,
                save_hypotheses=bool(args.get("save_hypotheses", False)),
            )

        if name == "argus_palantir_fusion":
            return build_palantir_fusion_dossier(db, inv)

        if name == "argus_run_collector":
            mod_id = str(args["module_id"])
            if mod_id not in COLLECTORS:
                raise ValueError(f"Unknown module '{mod_id}'")
            schedule_module_runs(db, inv, [mod_id])
            execute_investigation(inv.id, [mod_id])
            db.refresh(inv)
            return {"investigation_id": inv.id, "module_id": mod_id, "status": inv.status}

        raise ValueError(f"Unknown tool: {name}")


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    migrate_schema(engine)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}
        if method == "notifications/initialized":
            continue
        try:
            if method == "initialize":
                res = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "argus-osint-mcp", "version": "2.0.0"},
                }
            elif method == "tools/list":
                res = {"tools": TOOLS}
            elif method == "tools/call":
                out = handle_tool_call(str(params.get("name") or ""), params.get("arguments") or {})
                res = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}]}
            else:
                res = {}
            if req_id is not None:
                _send({"jsonrpc": "2.0", "id": req_id, "result": res})
        except Exception as exc:
            if req_id is not None:
                _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
