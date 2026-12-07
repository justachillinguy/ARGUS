import html
import json
import re
from urllib.parse import quote, unquote, urlsplit
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")
TWITTER_HANDLE_RE = re.compile(r"(?:^|\s)@([A-Za-z0-9_]{2,15})\b")
DDG_LINK_RE = re.compile(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
KNOWN_SOCIAL_HOSTS = {
    "github.com": "github",
    "x.com": "x",
    "twitter.com": "x",
    "linkedin.com": "linkedin",
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "youtube.com": "youtube",
    "tiktok.com": "tiktok",
    "reddit.com": "reddit",
    "medium.com": "medium",
    "bsky.app": "bluesky",
    "t.me": "telegram",
    "mastodon.social": "mastodon",
}


class WebFootprintCollector(Collector):
    module_id = "web.footprint"
    name = "Website loose dots (robots, security.txt, humans.txt)"
    description = "Checks robots.txt, sitemap references, .well-known/security.txt, and humans.txt for hidden paths, contacts, PGP keys and team names."
    supported_types = ("domain",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        found_files: dict[str, dict] = {}

        # 1. robots.txt
        try:
            st, _, body = safe_http_get(f"https://{target}/robots.txt", max_redirects=2)
            if st == 200 and body:
                text = body.decode("utf-8", errors="replace")[:25000]
                if "<html" not in text[:300].lower():
                    disallows = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("disallow:") and line.split(":", 1)[1].strip()][:30]
                    sitemaps = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("sitemap:")][:5]
                    found_files["robots.txt"] = {"disallows": disallows, "sitemaps": sitemaps}
                    for sm in sitemaps:
                        host = (urlsplit(sm).hostname or "").lower()
                        if host and host != target and host.endswith("." + target):
                            result.entities.append(entity("subdomain", host, "Sitemap subdomain", {"sitemap": sm}, 0.9))
                            result.relationships.append({"source": target, "target": host, "type": "sitemap_host", "explanation": "robots.txt Sitemap directive points to this subdomain.", "confidence": 0.9})
        except SafeFetchError:
            pass

        # 2. .well-known/security.txt
        for path in ("/.well-known/security.txt", "/security.txt"):
            try:
                st, _, body = safe_http_get(f"https://{target}{path}", max_redirects=2)
                if st == 200 and body:
                    text = body.decode("utf-8", errors="replace")[:15000]
                    if "contact:" in text.lower() and "<html" not in text[:300].lower():
                        contacts = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("contact:")]
                        encryptions = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("encryption:")]
                        found_files["security.txt"] = {"path": path, "contacts": contacts, "encryption": encryptions}
                        for c in contacts:
                            for em in EMAIL_RE.findall(c):
                                result.entities.append(entity("email", em.lower(), "Security contact email", {"source": path}, 0.96))
                                result.relationships.append({"source": target, "target": em.lower(), "type": "publishes_email", "explanation": f"Published as Contact in {path}.", "confidence": 0.96})
                        for enc in encryptions:
                            if enc.startswith("http"):
                                result.entities.append(entity("pgp_key", enc, "Security PGP key URL", {"source": path}, 0.95))
                                result.relationships.append({"source": target, "target": enc, "type": "publishes_key", "explanation": f"Published as Encryption key in {path}.", "confidence": 0.95})
                        break
            except SafeFetchError:
                pass

        # 3. humans.txt
        try:
            st, _, body = safe_http_get(f"https://{target}/humans.txt", max_redirects=2)
            if st == 200 and body:
                text = body.decode("utf-8", errors="replace")[:15000]
                if "<html" not in text[:300].lower() and len(text.strip()) > 10:
                    emails = sorted({e.lower() for e in EMAIL_RE.findall(text)})[:10]
                    handles = sorted({h for h in TWITTER_HANDLE_RE.findall(text)})[:10]
                    found_files["humans.txt"] = {"emails": emails, "handles": handles, "preview": text[:1200]}
                    for em in emails:
                        result.entities.append(entity("email", em, "humans.txt contact", {"source": "humans.txt"}, 0.9))
                        result.relationships.append({"source": target, "target": em, "type": "publishes_email", "explanation": "Email address found in humans.txt.", "confidence": 0.9})
                    for handle in handles:
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter (@{handle})", {"platform": "x", "handle": handle, "url": tw_url}, 0.8))
                        result.relationships.append({"source": target, "target": tw_url, "type": "links_to_social", "explanation": "Handle referenced in humans.txt.", "confidence": 0.8})
        except SafeFetchError:
            pass

        if found_files:
            result.evidence.append(evidence(self.module_id, "Website footprint files", f"https://{target}/robots.txt", found_files, 0.95))
        else:
            result.warnings.append("No robots.txt, security.txt, or humans.txt files were exposed.")
        return result


class PublicWebDiscoveryCollector(Collector):
    module_id = "web.mentions"
    name = "Internet mentions & public pictures discovery"
    description = "Searches public web & Wikimedia Commons indexes for external mentions, social links, possible names and internet pictures."
    supported_types = ("username", "name", "email", "domain")

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        web_results: list[dict] = []
        pictures: list[dict] = []

        # 1. DuckDuckGo public HTML search for web mentions & loose-dot links
        query = f'"{target}"'
        ddg_url = f"https://html.duckduckgo.com/html/?q={quote(query)}"
        try:
            st, _, body = safe_http_get(ddg_url, {"User-Agent": "Mozilla/5.0 (compatible; ARGUS-OSINT/0.3)"}, max_redirects=2)
            if st == 200:
                text = body.decode("utf-8", errors="replace")
                for raw_href, raw_title in DDG_LINK_RE.findall(text)[:15]:
                    cleaned_href = html.unescape(raw_href)
                    if "uddg=" in cleaned_href:
                        for part in cleaned_href.split("?", 1)[-1].split("&"):
                            if part.startswith("uddg="):
                                cleaned_href = unquote(part[5:])
                                break
                    title = re.sub(r"<[^>]+>", "", html.unescape(raw_title)).strip()[:160]
                    if not cleaned_href.startswith(("http://", "https://")):
                        continue
                    host = (urlsplit(cleaned_href).hostname or "").lower().removeprefix("www.")
                    web_results.append({"title": title, "url": cleaned_href, "host": host})
                    if host in KNOWN_SOCIAL_HOSTS:
                        plat = KNOWN_SOCIAL_HOSTS[host]
                        result.entities.append(entity("social_profile", cleaned_href, f"{plat.title()} mention ({title[:40]})", {"platform": plat, "url": cleaned_href, "title": title}, 0.72))
                        result.relationships.append({"source": target, "target": cleaned_href, "type": "mentioned_on_social", "explanation": f"Public web search linked '{target}' to this {plat} page.", "confidence": 0.72})
                    elif host and "." in host and host != target.lower():
                        result.entities.append(entity("domain", host, f"Web mention ({host})", {"url": cleaned_href, "title": title}, 0.65))
                        result.relationships.append({"source": target, "target": host, "type": "mentioned_on_web", "explanation": f"Public search result '{title}' references this domain.", "confidence": 0.65})
        except SafeFetchError:
            pass

        # 2. Wikimedia Commons public internet picture search (clean JSON API with real image URLs)
        search_term = target.split("@", 1)[0] if "@" in target else target
        commons_url = (
            f"https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrsearch={quote(search_term)}&gsrnamespace=6&gsrlimit=6"
            f"&prop=imageinfo&iiprop=url|size|mime&format=json"
        )
        try:
            st, _, body = safe_http_get(commons_url, {"Accept": "application/json"}, max_redirects=2)
            if st == 200:
                payload = json.loads(body.decode("utf-8", errors="replace"))
                pages = (payload.get("query") or {}).get("pages") or {}
                for page in list(pages.values())[:6]:
                    info_list = page.get("imageinfo") or []
                    if not info_list:
                        continue
                    info = info_list[0]
                    img_url = info.get("url")
                    mime = str(info.get("mime") or "")
                    if img_url and mime.startswith("image/"):
                        pic_entry = {
                            "title": page.get("title") or "Wikimedia image",
                            "image_url": img_url,
                            "width": info.get("width"),
                            "height": info.get("height"),
                            "mime": mime,
                        }
                        pictures.append(pic_entry)
                        result.entities.append(entity("image", img_url, pic_entry["title"], pic_entry, 0.6))
                        result.relationships.append({
                            "source": target,
                            "target": img_url,
                            "type": "internet_image_match",
                            "explanation": f"Wikimedia Commons file '{pic_entry['title']}' matched query '{search_term}'. Verify visual relevance manually.",
                            "confidence": 0.6,
                        })
        except (SafeFetchError, json.JSONDecodeError):
            pass

        if web_results or pictures:
            result.evidence.append(evidence(
                self.module_id,
                "Public web & internet image discovery",
                ddg_url,
                {"query": target, "web_mentions_count": len(web_results), "web_mentions": web_results, "internet_pictures": pictures},
                0.7,
                "third_party_reported",
            ))
        else:
            result.warnings.append("No public web mentions or Wikimedia Commons images matched this target.")
        return result
