"""Passive GHDB & OSINT Dork Search collector."""
from __future__ import annotations

from urllib.parse import quote

from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.services.dorks import compile_dorks_for_target, run_safe_passive_dork_search


class DorksOSINTCollector(Collector):
    module_id = "dorks.osint_search"
    name = "GHDB Dorks & OSINT Search (Drive, Play Store, GitHub, Pastes)"
    description = (
        "Compiles Exploit-DB GHDB & Google OSINT dorks for the target and executes safe passive web-index queries "
        "across public Google Docs/Drive, Play Store, GitHub, Pastebin, and exposed document indexes."
    )
    supported_types = ("domain", "email", "username", "name", "organization")
    reliability = 0.78
    rate_limit_rpm = 15
    source_url = "https://www.exploit-db.com/google-hacking-database"
    data_freshness = "real-time"

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        ttype = "email" if "@" in target else ("domain" if "." in target and " " not in target else "username")
        dorks = compile_dorks_for_target(target, target_type=ttype)
        # Prioritize safe OSINT dorks for automated passive querying
        priority_ids = ("ghdb-28", "ghdb-30", "ghdb-37", "ghdb-38", "ghdb-22", "ghdb-09")
        selected = [d for d in dorks if d["id"] in priority_ids][:4] or dorks[:3]

        all_hits: list[dict] = []
        for d in selected:
            sr = run_safe_passive_dork_search(d["compiled_query"], limit=5)
            for item in sr["results"]:
                all_hits.append({"dork_id": d["id"], "dork_title": d["title"], **item})
                url = item["url"]
                host = item["hostname"]
                result.entities.append(entity("url", url, item["title"][:120], {"dork": d["compiled_query"], "source": "dorks.osint_search"}, 0.74))
                result.relationships.append({
                    "source": target,
                    "target": url,
                    "type": "indexed_via_dork",
                    "explanation": f"Passive dork '{d['title']}' ({d['compiled_query']}) matched this public URL.",
                    "confidence": 0.74,
                })
                if host and "." in host:
                    result.entities.append(entity("domain", host, host, {"source": "dorks.osint_search"}, 0.72))

        result.evidence.append(evidence(
            self.module_id,
            "GHDB & OSINT Search Dorks",
            f"https://www.google.com/search?q={quote(target)}",
            {
                "target": target,
                "compiled_dorks_count": len(dorks),
                "queried_dorks": [d["compiled_query"] for d in selected],
                "hits_count": len(all_hits),
                "hits": all_hits,
            },
            0.78,
            "third_party_reported",
        ))
        return result
