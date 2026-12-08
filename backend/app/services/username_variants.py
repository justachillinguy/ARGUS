"""Deterministic, bounded username candidate generation with platform syntax checks.

This module proposes strings only. It does not query platforms or imply account ownership.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from itertools import permutations
from urllib.parse import quote


PLATFORMS: tuple[dict, ...] = (
    {"id": "github", "name": "GitHub", "min": 1, "max": 39, "pattern": r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?", "url": "https://github.com/{username}", "reserved": {"admin", "api", "about", "security"}},
    {"id": "reddit", "name": "Reddit", "min": 3, "max": 20, "pattern": r"[A-Za-z0-9_-]+", "url": "https://www.reddit.com/user/{username}", "reserved": {"admin", "api", "submit", "login"}},
    {"id": "instagram", "name": "Instagram", "min": 1, "max": 30, "pattern": r"[A-Za-z0-9._]+", "url": "https://www.instagram.com/{username}/", "reserved": {"admin", "api", "explore"}},
    {"id": "tiktok", "name": "TikTok", "min": 2, "max": 24, "pattern": r"[A-Za-z0-9._]+", "url": "https://www.tiktok.com/@{username}", "reserved": {"admin", "api", "login"}},
    {"id": "x", "name": "X", "min": 1, "max": 15, "pattern": r"[A-Za-z0-9_]+", "url": "https://x.com/{username}", "reserved": {"admin", "api", "settings"}},
    {"id": "twitch", "name": "Twitch", "min": 4, "max": 25, "pattern": r"[A-Za-z0-9_]+", "url": "https://www.twitch.tv/{username}", "reserved": {"admin", "api", "directory"}},
    {"id": "medium", "name": "Medium", "min": 1, "max": 60, "pattern": r"[A-Za-z0-9_-]+", "url": "https://medium.com/@{username}", "reserved": {"about", "membership", "help"}},
    {"id": "devto", "name": "DEV Community", "min": 1, "max": 20, "pattern": r"[A-Za-z0-9_-]+", "url": "https://dev.to/{username}", "reserved": {"admin", "about", "settings"}},
    {"id": "pinterest", "name": "Pinterest", "min": 3, "max": 30, "pattern": r"[A-Za-z0-9_]+", "url": "https://www.pinterest.com/{username}/", "reserved": {"about", "search", "login"}},
)

_SEPARATORS = ("_", ".", "-")
_PREFIXES = ("its", "the", "real")
_SUFFIXES = ("01", "123")
_COMMON_TOKENS = {"random", "name", "dev", "user", "real", "its", "the", "pro", "gaming", "game", "official", "blog", "tech", "john", "doe", "code", "play", "cat", "dog", "love", "star", "sky"}


def _ascii(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).encode("ascii", "ignore").decode("ascii")


def _tokens(value: str) -> list[str]:
    text = _ascii(value.strip().lstrip("@"))
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Za-z])([0-9])|([0-9])([A-Za-z])", lambda m: f"{m.group(1) or m.group(3)} {m.group(2) or m.group(4)}", text)
    parts = [part.lower() for part in re.split(r"[^A-Za-z0-9]+", text) if part]
    # Conservative dictionary segmentation recovers common compound handles such as
    # randomname; unknown strings stay intact instead of being arbitrarily split.
    if len(parts) == 1 and len(parts[0]) >= 7:
        token = parts[0]
        for first in sorted(_COMMON_TOKENS, key=len, reverse=True):
            if token.startswith(first) and token[len(first):] in _COMMON_TOKENS:
                parts = [first, token[len(first):]]
                break
    return parts[:8]


def _candidate_url(platform: dict, username: str) -> str:
    return platform["url"].format(username=quote(username, safe="._-"))


def generate_username_variants(seed: str, *, limit: int = 60, aliases: list[str] | None = None) -> dict:
    """Return ranked variants and truthful syntax compatibility; never performs lookups."""
    if not isinstance(seed, str) or not seed.strip() or len(seed) > 100:
        raise ValueError("Provide a username seed between 1 and 100 characters")
    if not re.fullmatch(r"@[\w .-]+|[\w .-]+", seed.strip(), flags=re.UNICODE):
        raise ValueError("Seed may contain letters, numbers, spaces, periods, underscores, and hyphens only")
    if not 1 <= int(limit) <= 100:
        raise ValueError("limit must be between 1 and 100")
    tokens = _tokens(seed)
    if not tokens:
        raise ValueError("Username must contain at least one ASCII letter or number")

    ordered: dict[str, list[str]] = {}

    def add(value: str, reason: str) -> None:
        value = _ascii(value).strip().lower()
        value = re.sub(r"[^a-z0-9._-]", "", value)
        if not value:
            return
        ordered.setdefault(value, [])
        if reason not in ordered[value]:
            ordered[value].append(reason)

    original = re.sub(r"[^a-z0-9._-]", "", _ascii(seed.strip().lstrip("@")).lower())
    add(original, "Original seed, normalized to lowercase ASCII")
    add("".join(tokens), "Removed separators between detected name/number tokens")

    if len(tokens) > 1:
        add("_".join(tokens), "Joined detected tokens with underscores")
        add(".".join(tokens), "Joined detected tokens with periods")
        add("-".join(tokens), "Joined detected tokens with hyphens")
        # Rearrangement only reuses supplied tokens; no personal attributes are invented.
        add("".join(reversed(tokens)), "Reversed the supplied token order")
        if len(tokens) >= 3:
            add(tokens[0] + tokens[-1], "Combined the first and last supplied tokens")
            add(tokens[-1] + "".join(tokens[:-1]), "Moved the final supplied token before the other supplied tokens")
            add(tokens[1] + tokens[0], "Reordered the first two supplied tokens")
            add(tokens[0] + "_" + tokens[-1], "Combined first and last supplied tokens with an underscore")
        for sep in _SEPARATORS:
            for index in range(1, len(tokens)):
                add(sep.join(tokens[:index]), f"Kept the first {index} supplied token(s), separated by {sep}")
                add(sep.join(tokens[index:]), f"Kept the last {len(tokens)-index} supplied token(s), separated by {sep}")
        if len(tokens) <= 4:
            for arrangement in permutations(tokens, min(2, len(tokens))):
                if len(arrangement) == len(tokens):
                    break
                add("".join(arrangement), "Recombined supplied tokens without adding personal details")

    compact = "".join(tokens)
    for sep in _SEPARATORS:
        if len(tokens) > 1:
            add(sep.join(tokens), f"Separator variation: {sep}")
        # Platform-conditional edge separator variants, validated below.
        add(compact + sep, f"Trailing separator variation: {sep}")
        add(sep + compact, f"Leading separator variation: {sep}")
    for prefix in _PREFIXES:
        add(prefix + compact, f"Generic prefix variation: {prefix}")
    for suffix in _SUFFIXES:
        add(compact + suffix, f"Generic numeric suffix variation: {suffix}")
    if len(compact) < 24:
        add(compact + "_", "Trailing underscore variation")
        add("_" + compact, "Leading underscore variation")

    for alias in (aliases or [])[:12]:
        alias_tokens = _tokens(alias)
        if alias_tokens:
            alias_compact = "".join(alias_tokens)
            add(alias_compact, "Explicit analyst-supplied alias")
            add(compact + alias_compact, "Combined seed with explicitly supplied alias")
            add(alias_compact + compact, "Combined explicit alias with seed")
            for sep in _SEPARATORS:
                add(sep.join([compact, alias_compact]), f"Combined seed and explicit alias with {sep}")

    # Preserve insertion order for tie-breaking; exact seed ranks first and similarity is
    # a string-priority heuristic only, not identity confidence.
    ranked = sorted(
        ordered.items(),
        key=lambda item: (
            0 if item[0] == original else 1,
            -SequenceMatcher(None, compact, item[0]).ratio(),
            len(item[0]),
        ),
    )[:limit]
    results = []
    for rank, (candidate, reasons) in enumerate(ranked, start=1):
        similarity = SequenceMatcher(None, compact, candidate).ratio()
        compatible = []
        for platform in PLATFORMS:
            valid = (
                platform["min"] <= len(candidate) <= platform["max"]
                and re.fullmatch(platform["pattern"], candidate) is not None
                and candidate not in platform["reserved"]
            )
            compatible.append({
                "id": platform["id"], "name": platform["name"], "compatible": valid,
                "profile_url": _candidate_url(platform, candidate) if valid else None,
                "status": "not_checked", "case_sensitive": False,
                "validation_method": "local length, allowlist-pattern, and small reserved-name check",
                "rules_note": f"Syntax heuristic only ({platform['min']}–{platform['max']} characters); reserved-name list is partial and account availability is not checked.",
            })
        results.append({
            "candidate": candidate, "rank": rank, "similarity_score": round(similarity, 3),
            "score_note": "String similarity prioritizes review; it is not an account-match probability.",
            "reasons": reasons, "status": "not_checked", "platforms": compatible,
        })
    return {
        "seed": seed.strip(), "normalized_tokens": tokens, "generated_count": len(results),
        "limit": limit, "lookup_performed": False,
        "notice": "Candidates are suggestions only. No platform availability or account ownership has been verified.",
        "platforms": [{"id": p["id"], "name": p["name"], "min_length": p["min"], "max_length": p["max"], "pattern": p["pattern"], "case_sensitive": False, "reserved_names_checked": sorted(p["reserved"])} for p in PLATFORMS],
        "candidates": results,
    }
