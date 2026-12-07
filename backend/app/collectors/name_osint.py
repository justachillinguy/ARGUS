from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import json
import re
from urllib.parse import quote, unquote, urlsplit
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

DDG_LINK_RE = re.compile(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)

SOCIAL_SEARCH_SITES: tuple[tuple[str, str], ...] = (
    ("Instagram", "instagram.com"),
    ("TikTok", "tiktok.com"),
    ("LinkedIn", "linkedin.com/in"),
    ("Facebook", "facebook.com"),
    ("X / Twitter", "x.com"),
    ("Pinterest", "pinterest.com"),
    ("Threads", "threads.net"),
    ("Reddit", "reddit.com/user"),
    ("YouTube", "youtube.com"),
    ("Snapchat", "snapchat.com/add"),
)


def _ddg_site_search(site_domain: str, query_term: str) -> list[dict]:
    q = f'site:{site_domain} "{query_term}"'
    url = f"https://html.duckduckgo.com/html/?q={quote(q)}"
    hits: list[dict] = []
    try:
        st, _, body = safe_http_get(url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/0.5)"}, max_redirects=2)
        if st != 200:
            return []
        text = body.decode("utf-8", errors="replace")
        for raw_href, raw_title in DDG_LINK_RE.findall(text)[:4]:
            cleaned_href = html.unescape(raw_href)
            if "uddg=" in cleaned_href:
                for part in cleaned_href.split("?", 1)[-1].split("&"):
                    if part.startswith("uddg="):
                        cleaned_href = unquote(part[5:])
                        break
            title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()[:140]
            if cleaned_href.startswith(("http://", "https://")):
                host = (urlsplit(cleaned_href).hostname or "").lower()
                if site_domain.split("/")[0] in host:
                    hits.append({"title": title, "url": cleaned_href})
    except SafeFetchError:
        pass
    return hits


class SocialSearchCollector(Collector):
    module_id = "social.search"
    name = "Social networks deep search (IG, TikTok, LinkedIn, FB, X, Reddit)"
    description = "Searches public web indexes across Instagram, TikTok, LinkedIn, Facebook, X/Twitter, Pinterest, Threads, Reddit, YouTube and Snapchat without login-wall false positives."
    supported_types = ("username", "name", "email")

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        term = target.split("@", 1)[0] if "@" in target else target
        all_hits: list[dict] = []

        with ThreadPoolExecutor(max_workers=5) as pool:
            future_map = {
                pool.submit(_ddg_site_search, site_dom, term): (plat, site_dom)
                for plat, site_dom in SOCIAL_SEARCH_SITES
            }
            for fut in as_completed(future_map):
                plat, _ = future_map[fut]
                for h in fut.result():
                    all_hits.append({"platform": plat, **h})
                    result.entities.append(entity(
                        "social_profile",
                        h["url"],
                        f"{plat}: {h['title'][:50]}",
                        {"platform": plat.lower(), "url": h["url"], "title": h["title"], "source": "social_search"},
                        0.72,
                    ))
                    result.relationships.append({
                        "source": target,
                        "target": h["url"],
                        "type": "indexed_on_social",
                        "explanation": f"Public search index matched '{term}' on {plat}. Verify identity match manually.",
                        "confidence": 0.72,
                    })

        if all_hits:
            result.evidence.append(evidence(
                self.module_id,
                "Public social media index search",
                f"https://html.duckduckgo.com/html/?q={quote(term)}",
                {"query": term, "hits_count": len(all_hits), "hits": all_hits},
                0.72,
                "third_party_reported",
            ))
        else:
            result.warnings.append(f"No indexed public profiles matched '{term}' on major social search engines.")
        return result


class NameIdentityCollector(Collector):
    module_id = "name.identity"
    name = "Full name intelligence & handle permutations"
    description = "Searches GitHub, Wikipedia, and derives candidate usernames & public social matches for a full name or alias."
    supported_types = ("name",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        parts = [re.sub(r"[^a-z0-9]", "", p.lower()) for p in target.split() if len(p) >= 2]
        candidates: list[str] = []
        if len(parts) >= 2:
            first, last = parts[0], parts[-1]
            candidates = list(dict.fromkeys([
                f"{first}{last}",
                f"{first}.{last}",
                f"{first}_{last}",
                f"{first}-{last}",
                f"{first[0]}{last}",
            ]))
        elif len(parts) == 1:
            candidates = [parts[0]]

        for cand in candidates:
            if len(cand) >= 3:
                result.entities.append(entity("username", cand, f"Candidate username ({cand})", {"derived_from_name": target}, 0.6))
                result.relationships.append({
                    "source": target,
                    "target": cand,
                    "type": "candidate_username",
                    "explanation": f"Username permutation derived from '{target}' (unverified candidate until confirmed on a platform).",
                    "confidence": 0.6,
                })

        gh_matches: list[dict] = []
        try:
            url = f"https://api.github.com/search/users?q={quote(target)}&per_page=6"
            st, _, body = safe_http_get(url, {"Accept": "application/json"})
            if st == 200:
                items = (json.loads(body.decode("utf-8", errors="replace")).get("items")) or []
                for item in items[:6]:
                    login = item.get("login")
                    html_url = item.get("html_url")
                    avatar = item.get("avatar_url") or ""
                    if not login or not html_url:
                        continue
                    gh_matches.append({"login": login, "url": html_url, "avatar_url": avatar})
                    result.entities.append(entity("social_profile", html_url, f"GitHub (@{login})", {"platform": "github", "handle": login, "avatar_url": avatar, "url": html_url}, 0.8))
                    result.relationships.append({"source": target, "target": html_url, "type": "possible_account", "explanation": f"GitHub user search for '{target}' returned @{login}.", "confidence": 0.8})
                    result.entities.append(entity("username", login, f"GitHub username (@{login})", {"source": "github_name_search"}, 0.8))
                    result.relationships.append({"source": html_url, "target": login, "type": "uses_handle", "explanation": f"GitHub profile uses handle '{login}'.", "confidence": 0.8})
                    if avatar:
                        result.entities.append(entity("image", avatar, f"GitHub avatar (@{login})", {"image_url": avatar, "platform": "github"}, 0.78))
                        result.relationships.append({"source": html_url, "target": avatar, "type": "uses_avatar", "explanation": "GitHub profile avatar image.", "confidence": 0.78})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        wiki_matches: list[dict] = []
        try:
            wurl = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={quote(target)}&format=json&srlimit=4"
            st, _, body = safe_http_get(wurl, {"Accept": "application/json"})
            if st == 200:
                rows = ((json.loads(body.decode("utf-8", errors="replace")).get("query")) or {}).get("search") or []
                for row in rows[:4]:
                    title = row.get("title")
                    if title:
                        page_url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
                        wiki_matches.append({"title": title, "url": page_url, "snippet": re.sub(r"<[^>]+>", "", row.get("snippet") or "")[:180]})
                        result.entities.append(entity("social_profile", page_url, f"Wikipedia: {title}", {"platform": "wikipedia", "url": page_url}, 0.65))
                        result.relationships.append({"source": target, "target": page_url, "type": "public_reference", "explanation": f"Wikipedia search returned '{title}'.", "confidence": 0.65})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        result.evidence.append(evidence(
            self.module_id,
            "Full name OSINT & handle derivation",
            f"https://api.github.com/search/users?q={quote(target)}",
            {"name": target, "candidate_usernames": candidates, "github_matches": gh_matches, "wikipedia_matches": wiki_matches},
            0.8,
        ))
        return result
