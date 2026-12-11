"""Unified probability & confidence calibration across entities, relationships, breaches, and hypotheses."""
from __future__ import annotations

from typing import Any


PROBABILITY_TIERS = (
    (0.90, "confirmed", "Very high heuristic score"),
    (0.75, "high", "High Probability"),
    (0.50, "moderate", "Moderate / Probable"),
    (0.30, "low", "Low / Speculative"),
    (0.00, "unlikely", "Very low heuristic score"),
)


def classify_probability(score: float) -> tuple[str, str]:
    clamped = max(0.0, min(1.0, float(score or 0.0)))
    for threshold, level, label in PROBABILITY_TIERS:
        if clamped >= threshold:
            return level, f"{label} ({round(clamped * 100)}%)"
    return "unlikely", f"Unlikely ({round(clamped * 100)}%)"


def probability_assessment(
    score: float,
    *,
    source_count: int = 1,
    verification_status: str = "directly_observed",
    contradictions_count: int = 0,
    extra_factors: list[str] | None = None,
) -> dict[str, Any]:
    clamped = round(max(0.0, min(1.0, float(score or 0.0))), 3)
    level, label = classify_probability(clamped)
    factors: list[str] = []

    if verification_status == "directly_observed":
        factors.append("Marked directly observed by the collector; not independent verification")
    elif verification_status == "third_party_reported":
        factors.append("Reported by third-party OSINT feed")
    else:
        factors.append("Inferred via correlation / heuristic")

    if source_count >= 2:
        factors.append(f"{source_count} recorded sources; their independence is not established")
    else:
        factors.append("Single collector observation")

    if contradictions_count > 0:
        factors.append(f"{contradictions_count} unresolved contradiction(s) reduce certainty")

    if extra_factors:
        factors.extend(extra_factors)

    return {
        "probability": clamped,
        "probability_pct": round(clamped * 100),
        "probability_level": level,
        "probability_label": label,
        "probability_factors": factors,
    }
