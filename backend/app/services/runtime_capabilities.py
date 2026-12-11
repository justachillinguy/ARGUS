"""Shared capability response for server and embedded runtimes."""
from typing import get_args

from app.schemas import TARGET_TYPES

SERVER_CLIENTS = ["web", "pwa", "windows", "android_connected", "cli", "mcp"]
UI_CLIENTS = SERVER_CLIENTS[:4]
EMBEDDED_CLIENTS = ["android_standalone"]


def runtime_capabilities(*, embedded: bool, ai_configured: bool) -> dict:
    platform = "android" if embedded else "server"
    local = EMBEDDED_CLIENTS if embedded else SERVER_CLIENTS

    def feature(platforms, dependencies, *, enabled=True, internet=False, configuration=(), provider=None, targets=()):
        payload = {
            "platforms": platforms,
            "status": "available" if enabled else "unsupported_platform",
            "dependencies": dependencies,
            "configuration": list(configuration),
            "requires_internet": internet,
            "requires_credentials": bool(configuration),
            "provider_health": "not_checked" if provider else "not_applicable",
        }
        if provider:
            payload["provider"] = provider
        if targets:
            payload["targets"] = list(targets)
        return payload

    capabilities = {
        "cases": feature(local, ["SQLAlchemy"]),
        "bundles": feature(EMBEDDED_CLIENTS if embedded else UI_CLIENTS, ["SQLAlchemy"]),
        "investigation_execution": feature(SERVER_CLIENTS, ["SQL task queue", "collector adapters"], enabled=not embedded),
        "case_review": feature(EMBEDDED_CLIENTS, ["SQLite"], enabled=embedded, targets=get_args(TARGET_TYPES)),
        "domain_dns": feature(EMBEDDED_CLIENTS, ["requests", "CA certificates"], enabled=embedded, internet=True, provider="Cloudflare DNS"),
        "domain_case_run": feature(EMBEDDED_CLIENTS, ["requests", "SQLite"], enabled=embedded, internet=True, provider="Cloudflare DNS", targets=["domain"]),
        "url_case_dns": feature(EMBEDDED_CLIENTS, ["requests", "SQLite"], enabled=embedded, internet=True, provider="Cloudflare DNS", targets=["url"]),
        "public_routing": feature(EMBEDDED_CLIENTS, ["requests", "SQLite"], enabled=embedded, internet=True, provider="RIPEstat", targets=["ip", "asn"]),
        "ai_endpoint": feature(SERVER_CLIENTS, ["compatible model endpoint"], enabled=not embedded,
                               configuration=["model provider and model name"], provider="configured model"),
    }
    if embedded:
        capabilities["investigation_execution"]["reason"] = "This edition runs a smaller set of reviewed case steps."
    elif not ai_configured:
        capabilities["ai_endpoint"]["status"] = "requires_configuration"
    return {
        "schema_version": 1,
        "runtime": {"platform": platform, "workspace_mode": "local" if embedded else "server",
                    "backend_status": "ready", "clients": local},
        "capabilities": capabilities,
    }
