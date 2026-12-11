from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings


@dataclass
class CollectionResult:
    entities: list[dict[str, Any]] = field(default_factory=list)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class Collector:
    module_id = "base"
    name = "Base collector"
    description = "Base collector interface"
    supported_types: tuple[str, ...] = ()
    risk = "passive"
    reliability: float = 0.85
    rate_limit_rpm: int = 30
    required_credentials: tuple[str, ...] = ()
    optional_credentials: tuple[str, ...] = ()
    source_url: str = ""
    data_freshness: str = "real-time"
    permission_requirements: tuple[str, ...] = ("public_osint",)
    cache_ttl_seconds: int = 900
    execution_disabled_reason = ""

    def is_configured(self) -> bool:
        """Return whether declared backend credentials exist (not whether an upstream is healthy)."""
        return all(bool(getattr(settings, name.lower(), "")) for name in self.required_credentials)

    def metadata(self) -> dict[str, Any]:
        credentials = list(self.required_credentials)
        optional_credentials = list(self.optional_credentials)
        configured = self.is_configured()
        optional_configured = all(bool(getattr(settings, name.lower(), "")) for name in optional_credentials)
        configuration_status = (
            "no_credentials_required" if not credentials
            else "configured" if configured
            else "missing_credentials"
        )
        return {
            "id": self.module_id,
            "name": self.name,
            "description": self.description,
            "supported_types": list(self.supported_types),
            "supported_operations": [] if self.execution_disabled_reason else ["collect"],
            "execution_disabled_reason": self.execution_disabled_reason,
            "risk": self.risk,
            "reliability": self.reliability,
            "rate_limit_rpm": self.rate_limit_rpm,
            "required_credentials": credentials,
            "optional_credentials": optional_credentials,
            "optional_credentials_configured": optional_configured,
            "source_url": self.source_url,
            "data_freshness": self.data_freshness,
            "permission_requirements": list(self.permission_requirements),
            "configured": configured,
            "configuration_status": configuration_status,
            "runtime_health": "not_checked",
            "health_checked_at": None,
            "status": ("unavailable" if self.execution_disabled_reason else
                       "requires_credentials" if not configured else "implemented_not_health_checked"),
        }

    def collect(self, target: str) -> CollectionResult:
        raise NotImplementedError


def entity(entity_type: str, value: str, label: str = "", data: dict | None = None, confidence: float = 1.0) -> dict:
    return {
        "entity_type": entity_type,
        "value": value,
        "label": label or value,
        "data": data or {},
        "confidence": max(0.0, min(1.0, float(confidence))),
    }


def evidence(
    module_id: str,
    source_name: str,
    source_url: str,
    normalized: dict,
    confidence: float = 0.9,
    verification_status: str = "directly_observed",
    source_reliability: float | None = None,
    observation_tier: str = "normalized_fact",
    publication_at: str | None = None,
) -> dict:
    return {
        "module_id": module_id,
        "source_id": module_id,
        "source_name": source_name,
        "source_url": source_url,
        "normalized": normalized,
        "confidence": max(0.0, min(1.0, float(confidence))),
        "source_reliability": max(0.0, min(1.0, float(source_reliability if source_reliability is not None else confidence))),
        "verification_status": verification_status,
        "observation_tier": observation_tier,
        "publication_at": publication_at,
    }
