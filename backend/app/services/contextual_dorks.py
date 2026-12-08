"""Compile bounded, human-reviewed public search suggestions (never executes them)."""
from __future__ import annotations

import ipaddress
import re
from datetime import date
from urllib.parse import quote, urlsplit

PLATFORM_DOMAINS = {
    "instagram": "instagram.com",
    "tiktok": "tiktok.com",
    "reddit": "reddit.com",
    "youtube": "youtube.com",
    "x": "x.com",
    "threads": "threads.net",
}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _phrase(value: str) -> str:
    clean = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    return '"' + clean.replace('"', '\\"') + '"' if clean else ""


def compile_contextual_dorks(*, username: str = "", platform: str = "", post_url: str = "", phrase: str = "", before: str = "", after: str = "") -> dict:
    username = " ".join(username.split())
    phrase = " ".join(phrase.split())
    if not any((username, post_url, phrase)):
        raise ValueError("Provide a username, public post URL, or exact phrase")
    for name, value in (("before", before), ("after", after)):
        if value:
            if not _DATE.fullmatch(value):
                raise ValueError(f"{name} must use YYYY-MM-DD")
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(f"{name} must be a real calendar date") from exc
    if before and after and before < after:
        raise ValueError("before must be on or after after")
    if post_url:
        parsed = urlsplit(post_url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
            raise ValueError("post_url must be a public HTTP(S) URL")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if (address is not None and not address.is_global) or host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".localhost", ".internal", ".test", ".invalid")):
            raise ValueError("post_url must reference a public hostname or globally routable address")

    domain = PLATFORM_DOMAINS.get(platform, "")
    if not domain and post_url:
        host = (urlsplit(post_url).hostname or "").lower().removeprefix("www.")
        domain = host if "." in host else ""
    site = f"site:{domain}" if domain else ""
    date_ops = " ".join(part for part in (f"after:{after}" if after else "", f"before:{before}" if before else "") if part)
    queries: list[dict] = []

    def add(category: str, purpose: str, terms: list[str]) -> None:
        query = " ".join(part for part in [site, *terms, date_ops] if part).strip()
        if query and all(item["query"] != query for item in queries):
            queries.append({"category": category, "purpose": purpose, "query": query})

    quoted_user = _phrase(username)
    quoted_phrase = _phrase(phrase)
    if username:
        add("username", "Find public indexed pages containing this exact handle", [quoted_user])
        if not domain:
            for candidate_domain in ("instagram.com", "tiktok.com", "reddit.com", "youtube.com"):
                add("platform references", f"Search indexed references on {candidate_domain}", [f"site:{candidate_domain}", quoted_user])
    if phrase:
        add("exact phrase", "Find indexed pages containing the supplied exact phrase", [quoted_phrase])
        if username:
            add("phrase + handle", "Find pages containing both the phrase and handle", [quoted_phrase, quoted_user])
    if post_url:
        add("post URL", "Find exact public references to the supplied post URL", [_phrase(post_url)])
        if username:
            add("post + handle", "Find pages mentioning both the post URL and handle", [_phrase(post_url), quoted_user])
    return {
        "queries": [{
            **item, "executed": False,
            "google_url": f"https://www.google.com/search?q={quote(item['query'])}",
            "bing_url": f"https://www.bing.com/search?q={quote(item['query'])}",
            "brave_url": f"https://search.brave.com/search?q={quote(item['query'])}",
        } for item in queries[:12]],
        "notice": "These are search suggestions only; no search was executed. Index coverage, comment visibility and date operators vary by provider. Snippets are leads, not primary evidence.",
        "platform_domain": domain or None,
    }
