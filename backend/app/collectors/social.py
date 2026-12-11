from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from html.parser import HTMLParser
import json
import re
from urllib.parse import quote, urlsplit
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_post_json

URL_EXTRACT_RE = re.compile(r"https?://[^\s\"'<>()]+", re.I)
EMAIL_EXTRACT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")


def _check_json_platform(platform: str, profile_url: str, api_url: str, validator) -> dict:
    try:
        status, _, body = safe_http_get(api_url, {"Accept": "application/json"}, max_redirects=2)
        if status == 404:
            return {"platform": platform, "status": "not_found", "url": profile_url}
        if status != 200:
            return {"platform": platform, "status": "inconclusive", "http_status": status, "url": profile_url}
        data = json.loads(body.decode("utf-8", errors="replace"))
        parsed = validator(data)
        if not parsed:
            return {"platform": platform, "status": "not_found", "url": profile_url}
        return {"platform": platform, "status": "found", "url": profile_url, **parsed}
    except (SafeFetchError, json.JSONDecodeError, ValueError) as exc:
        return {"platform": platform, "status": "inconclusive", "error": str(exc)[:120], "url": profile_url}


def _check_html_platform(platform: str, profile_url: str, marker: str, reject_marker: str = "") -> dict:
    try:
        status, headers, body = safe_http_get(profile_url, max_redirects=2)
        final_url = headers.get("x-argus-final-url", profile_url)
        if status == 404:
            return {"platform": platform, "status": "not_found", "url": profile_url}
        if status in {401, 403, 429} or status >= 500:
            return {"platform": platform, "status": "inconclusive", "http_status": status, "url": profile_url}
        if status != 200:
            return {"platform": platform, "status": "not_found", "http_status": status, "url": profile_url}
        text = body.decode("utf-8", errors="replace")
        if reject_marker and reject_marker.lower() in text.lower():
            return {"platform": platform, "status": "not_found", "url": profile_url}
        if marker.lower() not in text.lower():
            return {"platform": platform, "status": "inconclusive", "url": final_url}
        title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
        title = re.sub(r"\s+", " ", title_match.group(1)).strip()[:140] if title_match else platform
        avatar_match = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', text, re.I)
        if not avatar_match:
            avatar_match = re.search(r'<img[^>]+class=["\'][^"\']*tgme_page_photo_image[^"\']*["\'][^>]+src=["\']([^"\']+)["\']', text, re.I)
        avatar = avatar_match.group(1).strip() if avatar_match else ""
        return {"platform": platform, "status": "found", "url": final_url, "display_name": title, "avatar_url": avatar}
    except SafeFetchError as exc:
        return {"platform": platform, "status": "inconclusive", "error": str(exc)[:120], "url": profile_url}


class _ProfileMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records = []
        self._profile_script = False

    def handle_starttag(self, tag, attrs):
        self._profile_script = tag == "script" and dict(attrs).get("type") == "application/ld+json"

    def handle_endtag(self, tag):
        if tag == "script":
            self._profile_script = False

    def handle_data(self, data):
        if self._profile_script:
            try:
                payload = json.loads(data)
            except ValueError:
                return
            self.records.extend(payload if isinstance(payload, list) else [payload])


def _check_exact_html_profile(platform: str, profile_url: str, username: str) -> dict:
    """Accept an exact public profile only when the page declares its profile subject."""
    result = {"platform": platform, "url": profile_url, "status": "inconclusive"}
    try:
        status, headers, body = safe_http_get(profile_url, max_redirects=2, max_bytes=1_000_000)
        expected = urlsplit(profile_url)
        actual = urlsplit(headers.get("x-argus-final-url", profile_url))
        same_route = (
            actual.scheme == expected.scheme
            and actual.netloc.lower() == expected.netloc.lower()
            and actual.path.rstrip("/").lower() == expected.path.rstrip("/").lower()
        )
        result["http_status"] = status
        if not same_route:
            return result
        if status in {404, 410}:
            return {**result, "status": "not_found"}
        if status != 200:
            return result
        metadata = _ProfileMetadata()
        metadata.feed(body.decode("utf-8", errors="replace"))
        for page in metadata.records:
            if not isinstance(page, dict) or page.get("@type") != "ProfilePage":
                continue
            subject = page.get("mainEntity")
            if not isinstance(subject, dict) or subject.get("@type") not in ("Person", "Organization"):
                continue
            handle = subject.get("alternateName")
            if isinstance(handle, str) and handle.removeprefix("@").casefold() == username.casefold():
                return {**result, "status": "found", "display_name": username,
                        "match_method": "exact structured profile handle"}
        return result
    except (SafeFetchError, ValueError):
        return result


def _check_roblox(username: str) -> dict:
    profile_url = "https://www.roblox.com/"
    try:
        status, _, body = safe_http_post_json(
            "https://users.roblox.com/v1/usernames/users",
            {"usernames": [username], "excludeBannedUsers": False},
            allowed_hosts=("users.roblox.com",),
            headers={"User-Agent": "ARGUS-OSINT/0.5"},
            max_bytes=250_000,
        )
        if status in {401, 403, 429} or status >= 500:
            return {"platform": "Roblox", "status": "inconclusive", "http_status": status, "url": profile_url}
        if status != 200:
            return {"platform": "Roblox", "status": "inconclusive", "http_status": status, "url": profile_url}
        data = json.loads(body.decode("utf-8", errors="replace"))
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not rows:
            return {"platform": "Roblox", "status": "not_found", "url": profile_url}
        row = rows[0]
        profile_url = f"https://www.roblox.com/users/{row['id']}/profile"
        return {"platform": "Roblox", "status": "found", "url": profile_url, "display_name": row.get("displayName") or row.get("name"), "possible_name": row.get("displayName") or ""}
    except (SafeFetchError, json.JSONDecodeError, ValueError, KeyError) as exc:
        return {"platform": "Roblox", "status": "inconclusive", "error": str(exc)[:120], "url": profile_url}


def _platform_checks(username: str) -> list[dict]:
    u_q = quote(username, safe="._-")
    u_lower = username.lower()
    u_sub = re.sub(r"[^a-z0-9-]", "", u_lower)
    gravatar_hash = hashlib.md5(u_lower.encode("utf-8")).hexdigest()

    tasks = [
        lambda: _check_json_platform(
            "GitHub", f"https://github.com/{u_q}", f"https://api.github.com/users/{u_q}",
            lambda d: {
                "display_name": d.get("name") or d.get("login"),
                "possible_name": d.get("name") or "",
                "bio": (d.get("bio") or "")[:240],
                "avatar_url": d.get("avatar_url") or "",
                "followers": d.get("followers"),
                "public_repos": d.get("public_repos"),
                "created_at": d.get("created_at"),
                "location": d.get("location") or "",
                "company": d.get("company") or "",
            } if isinstance(d, dict) and d.get("login") else None,
        ),
        lambda: _check_json_platform(
            "GitHub Gists", f"https://gist.github.com/{u_q}", f"https://api.github.com/users/{u_q}/gists?per_page=3",
            lambda d: {"display_name": f"{username} Gists", "gists_sample": len(d)} if isinstance(d, list) and len(d) > 0 else None,
        ),
        lambda: _check_json_platform(
            "GitLab", f"https://gitlab.com/{u_q}", f"https://gitlab.com/api/v4/users?username={u_q}",
            lambda d: {
                "display_name": d[0].get("name") or d[0].get("username"),
                "possible_name": d[0].get("name") or "",
                "avatar_url": d[0].get("avatar_url") or "",
                "bio": (d[0].get("bio") or "")[:240],
            } if isinstance(d, list) and len(d) > 0 and d[0].get("username") else None,
        ),
        lambda: _check_json_platform(
            "Codeberg", f"https://codeberg.org/{u_q}", f"https://codeberg.org/api/v1/users/{u_q}",
            lambda d: {
                "display_name": d.get("full_name") or d.get("login"),
                "possible_name": d.get("full_name") or "",
                "avatar_url": d.get("avatar_url") or "",
                "bio": (d.get("description") or "")[:240],
            } if isinstance(d, dict) and d.get("login") else None,
        ),
        lambda: _check_json_platform(
            "Keybase", f"https://keybase.io/{u_q}", f"https://keybase.io/_/api/1.0/user/lookup.json?username={u_q}",
            lambda d: {
                "display_name": (d.get("them") or {}).get("profile", {}).get("full_name") or username,
                "possible_name": (d.get("them") or {}).get("profile", {}).get("full_name") or "",
                "bio": ((d.get("them") or {}).get("profile", {}).get("bio") or "")[:240],
                "avatar_url": (((d.get("them") or {}).get("pictures") or {}).get("primary") or {}).get("url") or "",
            } if isinstance(d, dict) and (d.get("status") or {}).get("code") == 0 and isinstance(d.get("them"), dict) and d["them"].get("id") else None,
        ),
        lambda: _check_json_platform(
            "Bluesky", f"https://bsky.app/profile/{u_q}.bsky.social",
            f"https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={u_q}.bsky.social",
            lambda d: {
                "display_name": d.get("displayName") or d.get("handle"),
                "possible_name": d.get("displayName") or "",
                "bio": (d.get("description") or "")[:240],
                "avatar_url": d.get("avatar") or "",
                "banner_url": d.get("banner") or "",
                "followers": d.get("followersCount"),
            } if isinstance(d, dict) and d.get("did") else None,
        ),
        lambda: _check_json_platform(
            "Mastodon (mastodon.social)", f"https://mastodon.social/@{u_q}",
            f"https://mastodon.social/api/v1/accounts/lookup?acct={u_q}",
            lambda d: {
                "display_name": d.get("display_name") or d.get("username"),
                "possible_name": d.get("display_name") or "",
                "avatar_url": d.get("avatar") or "",
                "banner_url": d.get("header") or "",
                "followers": d.get("followers_count"),
                "url": d.get("url") or f"https://mastodon.social/@{u_q}",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Mastodon (infosec.exchange)", f"https://infosec.exchange/@{u_q}",
            f"https://infosec.exchange/api/v1/accounts/lookup?acct={u_q}",
            lambda d: {
                "display_name": d.get("display_name") or d.get("username"),
                "possible_name": d.get("display_name") or "",
                "avatar_url": d.get("avatar") or "",
                "banner_url": d.get("header") or "",
                "url": d.get("url") or f"https://infosec.exchange/@{u_q}",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Mastodon (fosstodon.org)", f"https://fosstodon.org/@{u_q}",
            f"https://fosstodon.org/api/v1/accounts/lookup?acct={u_q}",
            lambda d: {
                "display_name": d.get("display_name") or d.get("username"),
                "possible_name": d.get("display_name") or "",
                "avatar_url": d.get("avatar") or "",
                "banner_url": d.get("header") or "",
                "url": d.get("url") or f"https://fosstodon.org/@{u_q}",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Mastodon (mstdn.social)", f"https://mstdn.social/@{u_q}",
            f"https://mstdn.social/api/v1/accounts/lookup?acct={u_q}",
            lambda d: {
                "display_name": d.get("display_name") or d.get("username"),
                "possible_name": d.get("display_name") or "",
                "avatar_url": d.get("avatar") or "",
                "banner_url": d.get("header") or "",
                "url": d.get("url") or f"https://mstdn.social/@{u_q}",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Lemmy (lemmy.world)", f"https://lemmy.world/u/{u_q}",
            f"https://lemmy.world/api/v3/user?username={u_q}",
            lambda d: (lambda p: {
                "display_name": p.get("display_name") or p.get("name"),
                "possible_name": p.get("display_name") or "",
                "avatar_url": p.get("avatar") or "",
                "banner_url": p.get("banner") or "",
                "bio": (p.get("bio") or "")[:240],
            })((d.get("person_view") or {}).get("person") or {}) if isinstance(d, dict) and (d.get("person_view") or {}).get("person") else None,
        ),
        lambda: _check_json_platform(
            "Discord Vanity", f"https://discord.gg/{u_q}",
            f"https://discord.com/api/v9/invites/{u_q}",
            lambda d: {
                "display_name": (d.get("guild") or {}).get("name") or username,
                "guild_id": (d.get("guild") or {}).get("id"),
            } if isinstance(d, dict) and (d.get("guild") or {}).get("id") else None,
        ),
        lambda: _check_roblox(username),
        lambda: _check_json_platform(
            "Dev.to", f"https://dev.to/{u_q}", f"https://dev.to/api/users/by_username?url={u_q}",
            lambda d: {
                "display_name": d.get("name") or d.get("username"),
                "possible_name": d.get("name") or "",
                "bio": (d.get("summary") or "")[:240],
                "avatar_url": d.get("profile_image") or "",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "HackerNews", f"https://news.ycombinator.com/user?id={u_q}",
            f"https://hacker-news.firebaseio.com/v0/user/{u_q}.json",
            lambda d: {"display_name": d.get("id"), "karma": d.get("karma"), "created_at": d.get("created")} if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Reddit (archive)", f"https://www.reddit.com/user/{u_q}",
            f"https://api.pullpush.io/reddit/search/comment/?author={u_q}&size=1",
            lambda d: {"display_name": username, "recent_subreddit": d["data"][0].get("subreddit")} if isinstance(d, dict) and isinstance(d.get("data"), list) and len(d["data"]) > 0 else None,
        ),
        lambda: _check_json_platform(
            "DockerHub", f"https://hub.docker.com/u/{u_q}", f"https://hub.docker.com/v2/users/{u_q}/",
            lambda d: {
                "display_name": d.get("full_name") or d.get("username"),
                "possible_name": d.get("full_name") or "",
                "location": d.get("location") or "",
                "avatar_url": d.get("gravatar_url") or "",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "HuggingFace", f"https://huggingface.co/{u_q}", f"https://huggingface.co/api/users/{u_q}/overview",
            lambda d: {
                "display_name": d.get("fullname") or d.get("user") or username,
                "possible_name": d.get("fullname") or "",
                "avatar_url": d.get("avatarUrl") or "",
                "followers": d.get("numFollowers"),
            } if isinstance(d, dict) and (d.get("_id") or d.get("user")) else None,
        ),
        lambda: _check_json_platform(
            "NPM", f"https://www.npmjs.com/~{u_q}",
            f"https://registry.npmjs.org/-/v1/search?text=maintainer:{u_q}&size=5",
            lambda d: {
                "display_name": username,
                "packages": [o.get("package", {}).get("name") for o in (d.get("objects") or []) if o.get("package")],
            } if isinstance(d, dict) and len(d.get("objects") or []) > 0 else None,
        ),
        lambda: _check_json_platform(
            "Crates.io", f"https://crates.io/users/{u_q}", f"https://crates.io/api/v1/users/{u_q}",
            lambda d: {
                "display_name": (d.get("user") or {}).get("name") or (d.get("user") or {}).get("login"),
                "possible_name": (d.get("user") or {}).get("name") or "",
                "avatar_url": (d.get("user") or {}).get("avatar") or "",
            } if isinstance(d, dict) and isinstance(d.get("user"), dict) and d["user"].get("login") else None,
        ),
        lambda: _check_json_platform(
            "RubyGems", f"https://rubygems.org/profiles/{u_q}", f"https://rubygems.org/api/v1/owners/{u_q}/gems.json",
            lambda d: {"display_name": username, "gems_count": len(d)} if isinstance(d, list) and len(d) > 0 else None,
        ),
        lambda: _check_json_platform(
            "Launchpad", f"https://launchpad.net/~{u_q}", f"https://api.launchpad.net/1.0/~{u_q}",
            lambda d: {
                "display_name": d.get("display_name") or d.get("name"),
                "possible_name": d.get("display_name") or "",
                "karma": d.get("karma"),
            } if isinstance(d, dict) and d.get("name") else None,
        ),
        lambda: _check_json_platform(
            "Codeforces", f"https://codeforces.com/profile/{u_q}", f"https://codeforces.com/api/user.info?handles={u_q}",
            lambda d: (lambda u: {
                "display_name": " ".join(p for p in (u.get("firstName"), u.get("lastName")) if p) or u.get("handle"),
                "possible_name": " ".join(p for p in (u.get("firstName"), u.get("lastName")) if p),
                "avatar_url": u.get("titlePhoto") or u.get("avatar") or "",
                "location": ", ".join(p for p in (u.get("city"), u.get("country")) if p),
                "company": u.get("organization") or "",
            })(d["result"][0]) if isinstance(d, dict) and d.get("status") == "OK" and d.get("result") else None,
        ),
        lambda: _check_json_platform(
            "Chess.com", f"https://www.chess.com/member/{u_q}", f"https://api.chess.com/pub/player/{quote(u_lower, safe='._-')}",
            lambda d: {
                "display_name": d.get("name") or d.get("username"),
                "possible_name": d.get("name") or "",
                "avatar_url": d.get("avatar") or "",
                "country": d.get("country") or "",
            } if isinstance(d, dict) and d.get("player_id") else None,
        ),
        lambda: _check_json_platform(
            "Lichess", f"https://lichess.org/@/{u_q}", f"https://lichess.org/api/user/{u_q}",
            lambda d: {"display_name": d.get("username"), "created_at": d.get("createdAt")} if isinstance(d, dict) and d.get("id") and not d.get("disabled") else None,
        ),
        lambda: _check_json_platform(
            "Minecraft (Mojang)", f"https://namemc.com/profile/{u_q}", f"https://api.mojang.com/users/profiles/minecraft/{u_q}",
            lambda d: {"display_name": d.get("name"), "minecraft_uuid": d.get("id")} if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Speedrun.com", f"https://www.speedrun.com/users/{u_q}", f"https://www.speedrun.com/api/v1/users?lookup={u_q}",
            lambda d: (lambda u: {
                "display_name": (u.get("names") or {}).get("international") or username,
                "possible_name": (u.get("names") or {}).get("international") or "",
                "url": u.get("weblink") or f"https://www.speedrun.com/users/{u_q}",
                "location": ((u.get("location") or {}).get("country") or {}).get("names", {}).get("international", ""),
                "twitch": (u.get("twitch") or {}).get("uri") or "",
                "twitter": (u.get("twitter") or {}).get("uri") or "",
                "youtube": (u.get("youtube") or {}).get("uri") or "",
            })(d["data"][0]) if isinstance(d, dict) and len(d.get("data") or []) > 0 else None,
        ),
        lambda: _check_json_platform(
            "Scratch", f"https://scratch.mit.edu/users/{u_q}/", f"https://api.scratch.mit.edu/users/{u_q}",
            lambda d: {
                "display_name": d.get("username"),
                "avatar_url": ((d.get("profile") or {}).get("images") or {}).get("90x90") or "",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Wikipedia", f"https://en.wikipedia.org/wiki/User:{u_q}",
            f"https://en.wikipedia.org/w/api.php?action=query&list=users&ususers={u_q}&usprop=registration|editcount&format=json",
            lambda d: {
                "display_name": d["query"]["users"][0].get("name"),
                "editcount": d["query"]["users"][0].get("editcount"),
                "created_at": d["query"]["users"][0].get("registration"),
            } if isinstance(d, dict) and d.get("query", {}).get("users") and "missing" not in d["query"]["users"][0] and d["query"]["users"][0].get("userid") else None,
        ),
        lambda: _check_json_platform(
            "Gravatar", f"https://gravatar.com/{u_q}", f"https://en.gravatar.com/{gravatar_hash}.json",
            lambda d: {
                "display_name": d["entry"][0].get("displayName") or d["entry"][0].get("preferredUsername"),
                "possible_name": (d["entry"][0].get("name") or {}).get("formatted") or d["entry"][0].get("displayName") or "",
                "avatar_url": d["entry"][0].get("thumbnailUrl") or "",
                "photos": [p.get("value") for p in (d["entry"][0].get("photos") or []) if p.get("value")],
            } if isinstance(d, dict) and d.get("entry") else None,
        ),
        lambda: _check_json_platform(
            "Vimeo", f"https://vimeo.com/{u_q}", f"https://vimeo.com/api/v2/{u_q}/info.json",
            lambda d: {
                "display_name": d.get("display_name"),
                "possible_name": d.get("display_name") or "",
                "location": d.get("location") or "",
                "bio": (d.get("bio") or "")[:240],
                "avatar_url": d.get("portrait_huge") or d.get("portrait_large") or "",
            } if isinstance(d, dict) and d.get("id") else None,
        ),
        lambda: _check_json_platform(
            "Mixcloud", f"https://www.mixcloud.com/{u_q}/", f"https://api.mixcloud.com/{u_q}/",
            lambda d: {
                "display_name": d.get("name") or d.get("username"),
                "possible_name": d.get("name") or "",
                "location": ", ".join(p for p in (d.get("city"), d.get("country")) if p),
                "avatar_url": (d.get("pictures") or {}).get("large") or "",
            } if isinstance(d, dict) and d.get("username") else None,
        ),
        lambda: _check_json_platform(
            "Archive.org", f"https://archive.org/search?query=creator%3A{u_q}",
            f"https://archive.org/advancedsearch.php?q=creator:{u_q}&output=json&rows=3",
            lambda d: {"display_name": username, "items_count": (d.get("response") or {}).get("numFound")} if isinstance(d, dict) and ((d.get("response") or {}).get("numFound") or 0) > 0 else None,
        ),
        lambda: _check_html_platform("Telegram", f"https://t.me/{u_q}", marker="tgme_page_title", reject_marker="If you have <strong>Telegram</strong>, you can contact"),
        lambda: _check_html_platform("Linktree", f"https://linktr.ee/{u_q}", marker="linktr.ee", reject_marker="The page you’re looking for doesn’t exist"),
        lambda: _check_html_platform("PyPI", f"https://pypi.org/user/{u_q}/", marker="author-profile", reject_marker="Page Not Found (404)"),
        lambda: _check_html_platform("Steam", f"https://steamcommunity.com/id/{u_q}", marker="actual_persona_name", reject_marker="The specified profile could not be found"),
        lambda: _check_html_platform("SourceHut", f"https://git.sr.ht/~{u_q}", marker="sr.ht", reject_marker="404 Not Found"),
        lambda: _check_html_platform("YouTube", f"https://www.youtube.com/@{u_q}", marker="og:title", reject_marker="404 Not Found"),
        lambda: _check_html_platform("Medium", f"https://medium.com/@{u_q}", marker="og:title", reject_marker="PAGE NOT FOUND"),
        lambda: _check_html_platform("Hashnode", f"https://hashnode.com/@{u_q}", marker="hashnode", reject_marker="404"),
        lambda: _check_html_platform("Pastebin", f"https://pastebin.com/u/{u_q}", marker="user-info", reject_marker="Not Found"),
        lambda: _check_html_platform("Flickr", f"https://www.flickr.com/photos/{u_q}/", marker="flickr.com/photos/", reject_marker="Page Not Found"),
        lambda: _check_html_platform("Bandcamp", f"https://bandcamp.com/{u_q}", marker="bandcamp", reject_marker="Sorry, that something"),
        lambda: _check_html_platform("Snapchat", f"https://www.snapchat.com/add/{u_q}", marker="snapchat", reject_marker="couldn't find"),
        lambda: _check_html_platform("Patreon", f"https://www.patreon.com/{u_q}", marker="patreon", reject_marker="page cannot be found"),
        lambda: _check_html_platform("Ko-fi", f"https://ko-fi.com/{u_q}", marker="ko-fi", reject_marker="Page Not Found"),
        lambda: _check_json_platform(
            "Bitbucket", f"https://bitbucket.org/{u_q}/", f"https://api.bitbucket.org/2.0/users/{u_q}",
            lambda d: {"display_name": d.get("display_name") or d.get("username"), "possible_name": d.get("display_name") or ""} if isinstance(d, dict) and d.get("username") else None,
        ),
        lambda: _check_json_platform(
            "AniList", f"https://anilist.co/user/{u_q}",
            f"https://graphql.anilist.co?query={{User(name:%22{u_q}%22){{id,name,avatar{{large}}}}}}",
            lambda d: (lambda u: {"display_name": u.get("name"), "avatar_url": (u.get("avatar") or {}).get("large") or ""})((d.get("data") or {}).get("User") or {}) if isinstance(d, dict) and (d.get("data") or {}).get("User") else None,
        ),
        lambda: _check_json_platform(
            "Trackmania.io", f"https://trackmania.io/#/players/{u_q}",
            f"https://trackmania.io/api/players/find?search={u_q}",
            lambda d: {"display_name": d[0].get("name")} if isinstance(d, list) and len(d) > 0 and str(d[0].get("name", "")).lower() == u_lower else None,
        ),
        lambda: _check_json_platform(
            "TryHackMe", f"https://tryhackme.com/p/{u_q}",
            f"https://tryhackme.com/api/v2/users/public-profile?username={u_q}",
            lambda d: {"display_name": (d.get("data") or {}).get("username"), "avatar_url": (d.get("data") or {}).get("avatar") or ""} if isinstance(d, dict) and (d.get("data") or {}).get("username") else None,
        ),
        lambda: _check_json_platform(
            "Monkeytype", f"https://monkeytype.com/profile/{u_q}",
            f"https://api.monkeytype.com/users/{u_q}/profile",
            lambda d: {"display_name": (d.get("data") or {}).get("name") or username} if isinstance(d, dict) and (d.get("data") or {}).get("name") else None,
        ),
        lambda: _check_html_platform("Kaggle", f"https://www.kaggle.com/{u_q}", marker="kaggle", reject_marker="We couldn't find that page"),
        lambda: _check_html_platform("Replit", f"https://replit.com/@{u_q}", marker="replit", reject_marker="404"),
        lambda: _check_html_platform("CodePen", f"https://codepen.io/{u_q}", marker="codepen", reject_marker="404"),
        lambda: _check_html_platform("LeetCode", f"https://leetcode.com/u/{u_q}/", marker="leetcode", reject_marker="Page Not Found"),
        lambda: _check_html_platform("HackerOne", f"https://hackerone.com/{u_q}", marker="hackerone", reject_marker="Page not found"),
        lambda: _check_html_platform("Bugcrowd", f"https://bugcrowd.com/{u_q}", marker="bugcrowd", reject_marker="Page Not Found"),
        lambda: _check_html_platform("osu!", f"https://osu.ppy.sh/users/{u_q}", marker="osu!", reject_marker="User not found"),
        lambda: _check_html_platform("FACEIT", f"https://www.faceit.com/en/players/{u_q}", marker="faceit", reject_marker="404"),
        lambda: _check_html_platform("BoardGameGeek", f"https://boardgamegeek.com/user/{u_q}", marker="boardgamegeek", reject_marker="Unknown user"),
        lambda: _check_html_platform("Backloggd", f"https://www.backloggd.com/u/{u_q}/", marker="backloggd", reject_marker="404"),
        lambda: _check_html_platform("Kick", f"https://kick.com/{u_q}", marker="kick", reject_marker="404"),
        lambda: _check_html_platform("Twitch", f"https://www.twitch.tv/{u_q}", marker="twitch", reject_marker="Sorry. Unless you’ve got a time machine"),
        lambda: _check_html_platform("Buy Me a Coffee", f"https://buymeacoffee.com/{u_q}", marker="buymeacoffee", reject_marker="404"),
        lambda: _check_html_platform("About.me", f"https://about.me/{u_q}", marker="about.me", reject_marker="Page not found"),
        lambda: _check_html_platform("Product Hunt", f"https://www.producthunt.com/@{u_q}", marker="producthunt", reject_marker="Page Not Found"),
        lambda: _check_html_platform("Behance", f"https://www.behance.net/{u_q}", marker="behance", reject_marker="Oops! We can’t find that page"),
        lambda: _check_html_platform("Dribbble", f"https://dribbble.com/{u_q}", marker="dribbble", reject_marker="Whoops, that page is gone"),
        lambda: _check_html_platform("DeviantArt", f"https://www.deviantart.com/{u_q}", marker="deviantart", reject_marker="DeviantArt: 404"),
        lambda: _check_html_platform("SoundCloud", f"https://soundcloud.com/{u_q}", marker="soundcloud", reject_marker="We can’t find that user"),
        lambda: _check_html_platform("Last.fm", f"https://www.last.fm/user/{u_q}", marker="last.fm", reject_marker="Page Not Found"),
        lambda: _check_html_platform("Genius", f"https://genius.com/{u_q}", marker="genius", reject_marker="404"),
        lambda: _check_html_platform("Letterboxd", f"https://letterboxd.com/{u_q}/", marker="letterboxd", reject_marker="Sorry, we can’t find the page"),
        lambda: _check_html_platform("MyAnimeList", f"https://myanimelist.net/profile/{u_q}", marker="myanimelist", reject_marker="404 Not Found"),
        lambda: _check_html_platform("Goodreads", f"https://www.goodreads.com/{u_q}", marker="goodreads", reject_marker="Page not found"),
        lambda: _check_html_platform("Strava", f"https://www.strava.com/athletes/{u_q}", marker="strava", reject_marker="Page Not Found"),
        lambda: _check_html_platform("Duolingo", f"https://www.duolingo.com/profile/{u_q}", marker="duolingo", reject_marker="404"),
        lambda: _check_html_platform("Geocaching", f"https://www.geocaching.com/p/?u={u_q}", marker="geocaching", reject_marker="User does not exist"),
        lambda: _check_html_platform("Pinterest", f"https://www.pinterest.com/{u_q}/", marker="pinterest", reject_marker="User not found"),
        lambda: _check_html_platform("Gitea.com", f"https://gitea.com/{u_q}", marker="gitea", reject_marker="404"),
        lambda: _check_html_platform("Instructables", f"https://www.instructables.com/member/{u_q}/", marker="instructables", reject_marker="404"),
        lambda: _check_exact_html_profile("Thingiverse", f"https://www.thingiverse.com/{u_q}/designs", username),
        lambda: _check_html_platform("Unsplash", f"https://unsplash.com/@{u_q}", marker="unsplash", reject_marker="Page not found"),
        lambda: _check_exact_html_profile("500px", f"https://500px.com/p/{u_q}", username),
        lambda: _check_html_platform("Trakt", f"https://trakt.tv/users/{u_q}", marker="trakt", reject_marker="404"),
        lambda: _check_html_platform("MySpace", f"https://myspace.com/{u_q}", marker="myspace", reject_marker="404"),
        lambda: _check_html_platform("LiveJournal", f"https://{u_sub}.livejournal.com/", marker="livejournal", reject_marker="Unknown user") if len(u_sub) >= 3 else {"platform": "LiveJournal", "status": "not_found", "url": ""},
        lambda: _check_html_platform("Wattpad", f"https://www.wattpad.com/user/{u_q}", marker="wattpad", reject_marker="User not found"),
        lambda: _check_html_platform("Roblox (Name Check)", f"https://www.roblox.com/user.aspx?username={u_q}", marker="roblox", reject_marker="Page cannot be found"),
        lambda: _check_html_platform("Grouvee", f"https://www.grouvee.com/user/{u_q}/", marker="grouvee", reject_marker="404"),
        lambda: _check_html_platform("Exercism", f"https://exercism.org/profiles/{u_q}", marker="exercism", reject_marker="404"),
        lambda: _check_html_platform("PyPI (Exact)", f"https://pypi.org/user/{u_q}/", marker="author-profile", reject_marker="404"),
        lambda: _check_html_platform("SpeakerDeck", f"https://speakerdeck.com/{u_q}", marker="speakerdeck", reject_marker="404"),
        lambda: _check_html_platform("SlideShare", f"https://www.slideshare.net/{u_q}", marker="slideshare", reject_marker="404"),
        lambda: _check_html_platform("ArchWiki", f"https://wiki.archlinux.org/title/User:{u_q}", marker="archlinux", reject_marker="There is currently no text in this page"),
        lambda: _check_html_platform("OpenStreetMap", f"https://www.openstreetmap.org/user/{u_q}", marker="openstreetmap", reject_marker="does not exist"),
        lambda: _check_html_platform("BuySellAds / Gumroad", f"https://{u_sub}.gumroad.com/", marker="gumroad", reject_marker="404") if len(u_sub) >= 3 else {"platform": "Gumroad", "status": "not_found", "url": ""},
        lambda: _check_html_platform("Carrd", f"https://{u_sub}.carrd.co/", marker="carrd", reject_marker="404") if len(u_sub) >= 3 else {"platform": "Carrd", "status": "not_found", "url": ""},
        lambda: _check_html_platform("Bento.me", f"https://bento.me/{u_q}", marker="bento", reject_marker="404"),
        lambda: _check_html_platform("Substack Profile", f"https://substack.com/@{u_q}", marker="substack", reject_marker="404"),
        lambda: _check_html_platform("AtCoder", f"https://atcoder.jp/users/{u_q}", marker="atcoder", reject_marker="404"),
        lambda: _check_html_platform("HackerRank", f"https://www.hackerrank.com/profile/{u_q}", marker="hackerrank", reject_marker="404"),
        lambda: _check_html_platform("Codecademy", f"https://www.codecademy.com/profiles/{u_q}", marker="codecademy", reject_marker="404"),
        lambda: _check_html_platform("Kitsu", f"https://kitsu.io/users/{u_q}", marker="kitsu", reject_marker="404"),
        lambda: _check_html_platform("Audiomack", f"https://audiomack.com/{u_q}", marker="audiomack", reject_marker="404"),
        lambda: _check_html_platform("BandLab", f"https://www.bandlab.com/{u_q}", marker="bandlab", reject_marker="404"),
    ]
    if len(u_sub) >= 2:
        tasks.extend([
            lambda: _check_json_platform(
                "WordPress.com", f"https://{u_sub}.wordpress.com",
                f"https://public-api.wordpress.com/rest/v1.1/sites/{u_sub}.wordpress.com",
                lambda d: {"display_name": d.get("name"), "url": d.get("URL") or f"https://{u_sub}.wordpress.com"} if isinstance(d, dict) and d.get("ID") else None,
            ),
            lambda: _check_json_platform(
                "Substack", f"https://{u_sub}.substack.com",
                f"https://{u_sub}.substack.com/api/v1/archive?limit=1",
                lambda d: {"display_name": f"{u_sub} Substack"} if isinstance(d, list) and len(d) > 0 else None,
            ),
            lambda: _check_html_platform("GitHub Pages", f"https://{u_sub}.github.io/", marker="<html", reject_marker="There isn't a GitHub Pages site here"),
            lambda: _check_html_platform("itch.io", f"https://{u_sub}.itch.io/", marker="itch.io", reject_marker="Page not found"),
        ])

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(fn) for fn in tasks]
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:
                results.append({"platform": "Unknown", "status": "inconclusive", "error": str(exc)[:100], "url": ""})
    results.sort(key=lambda item: (item["status"] != "found", item["platform"]))
    return results


class UsernamePlatformsCollector(Collector):
    module_id = "username.platforms"
    name = "Username platform presence (80+ sites)"
    description = "Checks public profiles, possible real names, avatars and banners across 80+ developer, gaming, social, creator and media platforms."
    supported_types = ("username",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        checks = _platform_checks(target)
        found = [c for c in checks if c["status"] == "found"]
        inconclusive = [c for c in checks if c["status"] == "inconclusive"]

        for item in found:
            url = item["url"]
            platform = item["platform"]
            label = f"{platform} (@{target})"
            result.entities.append(entity("social_profile", url, label, item, 0.92))
            result.relationships.append({
                "source": target,
                "target": url,
                "type": "has_account_on",
                "explanation": f"Public profile lookup on {platform} confirmed an account matching handle '{target}'. Identical handles across sites do not prove the same owner.",
                "confidence": 0.9,
            })

            # Possible real name extraction
            pname = str(item.get("possible_name") or "").strip()
            if pname and pname.lower() != target.lower() and len(pname) >= 2:
                result.entities.append(entity("person", pname, f"Possible name ({platform})", {"source": platform, "url": url}, 0.8))
                result.relationships.append({
                    "source": url,
                    "target": pname,
                    "type": "possible_name",
                    "explanation": f"Public {platform} profile displays '{pname}' as the full/display name.",
                    "confidence": 0.8,
                })

            # Location & organization loose dots
            if item.get("location"):
                loc = str(item["location"]).strip()
                result.entities.append(entity("location", loc, f"Profile location ({platform})", {"source": platform}, 0.72))
                result.relationships.append({"source": url, "target": loc, "type": "located_in", "explanation": f"{platform} profile declares this location.", "confidence": 0.72})
            if item.get("company"):
                org = str(item["company"]).strip().lstrip("@")
                if org:
                    result.entities.append(entity("organization", org, f"Profile affiliation ({platform})", {"source": platform}, 0.75))
                    result.relationships.append({"source": url, "target": org, "type": "affiliated_with", "explanation": f"{platform} profile declares this organization.", "confidence": 0.75})

            # Pictures: avatar + banner + gallery photos
            picture_urls: list[tuple[str, str]] = []
            if item.get("avatar_url"):
                picture_urls.append((str(item["avatar_url"]).strip(), "uses_avatar"))
            if item.get("banner_url"):
                picture_urls.append((str(item["banner_url"]).strip(), "uses_banner"))
            for photo_url in item.get("photos") or []:
                picture_urls.append((str(photo_url).strip(), "publishes_image"))

            for pic_url, rel_type in picture_urls:
                if pic_url.startswith("//"):
                    pic_url = "https:" + pic_url
                if pic_url.startswith(("http://", "https://")):
                    result.entities.append(entity("image", pic_url, f"{platform} picture", {"image_url": pic_url, "platform": platform, "kind": rel_type}, 0.86))
                    result.relationships.append({
                        "source": url,
                        "target": pic_url,
                        "type": rel_type,
                        "explanation": f"The {platform} profile publishes this image.",
                        "confidence": 0.86,
                    })

        result.evidence.append(evidence(
            self.module_id,
            "Multi-platform username lookup",
            f"https://github.com/{quote(target, safe='._-')}",
            {
                "username": target,
                "checked_count": len(checks),
                "found_count": len(found),
                "inconclusive_count": len(inconclusive),
                "profiles": checks,
            },
            0.9,
        ))
        if not found:
            result.warnings.append(f"No confirmed public profiles were matched for '{target}' across checked platforms.")
        return result


class UsernameConnectionsCollector(Collector):
    module_id = "username.connections"
    name = "Social connections, loose dots & commit leaks"
    description = "Extracts cross-platform social links, GitHub commit author names/emails, Speedrun/Keybase/Gravatar links, orgs and possible name permutations."
    supported_types = ("username",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        u_q = quote(target, safe="._-")
        connections: list[dict] = []
        possible_names: set[str] = set()
        leaked_emails: set[str] = set()

        def add_domain(source: str, raw_url: str, reason: str, conf: float = 0.85):
            candidate = raw_url.strip()
            if not candidate.startswith(("http://", "https://")):
                candidate = "https://" + candidate
            host = (urlsplit(candidate).hostname or "").lower().rstrip(".")
            if host and "." in host and not host.endswith((".local", ".internal")):
                result.entities.append(entity("domain", host, "Linked website domain", {"url": candidate}, conf))
                result.relationships.append({
                    "source": source,
                    "target": host,
                    "type": "references_domain",
                    "explanation": reason,
                    "confidence": conf,
                })
                connections.append({"from": source, "to": host, "kind": "domain", "reason": reason})

        def add_person(source: str, name: str, reason: str, conf: float = 0.82):
            cleaned = re.sub(r"\s+", " ", name or "").strip()
            if len(cleaned) < 2 or cleaned.lower() == target.lower() or "noreply" in cleaned.lower():
                return
            possible_names.add(cleaned)
            result.entities.append(entity("person", cleaned, "Possible name / alias", {"source": source}, conf))
            result.relationships.append({
                "source": source,
                "target": cleaned,
                "type": "possible_name",
                "explanation": reason,
                "confidence": conf,
            })
            # Suggest username handle variations when full name has multiple words
            parts = [re.sub(r"[^a-z0-9]", "", p.lower()) for p in cleaned.split() if len(p) >= 2]
            if len(parts) >= 2:
                perms = [f"{parts[0]}{parts[-1]}", f"{parts[0]}.{parts[-1]}", f"{parts[0]}_{parts[-1]}"]
                for perm in perms[:2]:
                    if perm != target.lower() and len(perm) >= 4:
                        result.entities.append(entity("username", perm, f"Candidate handle (from {cleaned})", {"derived_from_name": cleaned}, 0.55))
                        result.relationships.append({
                            "source": cleaned,
                            "target": perm,
                            "type": "candidate_username",
                            "explanation": f"Common handle permutation derived from possible name '{cleaned}' (unverified candidate for pivoting).",
                            "confidence": 0.55,
                        })

        # 1. GitHub profile + orgs + public push events (commit author names & emails!)
        gh_url = f"https://github.com/{u_q}"
        try:
            st, _, body = safe_http_get(f"https://api.github.com/users/{u_q}", {"Accept": "application/json"})
            if st == 200:
                gh = json.loads(body.decode("utf-8", errors="replace"))
                if gh.get("name"):
                    add_person(gh_url, gh["name"], "GitHub profile name field.", 0.88)
                if gh.get("bio"):
                    for em in EMAIL_EXTRACT_RE.findall(gh["bio"]):
                        em_l = em.lower()
                        leaked_emails.add(em_l)
                        result.entities.append(entity("email", em_l, "Bio email", {"source": "github_bio"}, 0.88))
                        result.relationships.append({"source": gh_url, "target": em_l, "type": "exposes_email", "explanation": "Email extracted from GitHub bio text.", "confidence": 0.88})
                    for bio_url in URL_EXTRACT_RE.findall(gh["bio"]):
                        add_domain(gh_url, bio_url, "URL extracted from GitHub bio text.", 0.82)
                if gh.get("twitter_username"):
                    tw_handle = gh["twitter_username"].lstrip("@")
                    tw_url = f"https://x.com/{tw_handle}"
                    result.entities.append(entity("social_profile", tw_url, f"X / Twitter (@{tw_handle})", {"platform": "x", "handle": tw_handle, "url": tw_url}, 0.9))
                    result.relationships.append({"source": gh_url, "target": tw_url, "type": "cross_links_to", "explanation": "GitHub profile explicitly declares this Twitter/X username.", "confidence": 0.9})
                    connections.append({"from": gh_url, "to": tw_url, "kind": "social", "reason": "GitHub twitter_username"})
                if gh.get("blog"):
                    add_domain(gh_url, gh["blog"], "GitHub profile lists this website in its blog/website field.")
                if gh.get("email"):
                    email_val = gh["email"].strip().lower()
                    leaked_emails.add(email_val)
                    result.entities.append(entity("email", email_val, "Public profile email", {"source": "github"}, 0.9))
                    result.relationships.append({"source": gh_url, "target": email_val, "type": "exposes_email", "explanation": "GitHub profile publicly displays this email address.", "confidence": 0.9})
                    connections.append({"from": gh_url, "to": email_val, "kind": "email", "reason": "GitHub public email"})
                if gh.get("company"):
                    org = gh["company"].strip().lstrip("@")
                    if org:
                        result.entities.append(entity("organization", org, "Declared affiliation", {"source": "github"}, 0.75))
                        result.relationships.append({"source": gh_url, "target": org, "type": "affiliated_with", "explanation": "GitHub profile declares this company/organization.", "confidence": 0.75})
                if gh.get("location"):
                    loc = gh["location"].strip()
                    if loc:
                        result.entities.append(entity("location", loc, "Declared profile location", {"source": "github"}, 0.7))
                        result.relationships.append({"source": gh_url, "target": loc, "type": "located_in", "explanation": "GitHub profile lists this self-declared location.", "confidence": 0.7})

                # GitHub orgs
                st_orgs, _, body_orgs = safe_http_get(f"https://api.github.com/users/{u_q}/orgs", {"Accept": "application/json"})
                if st_orgs == 200:
                    orgs_data = json.loads(body_orgs.decode("utf-8", errors="replace"))
                    if isinstance(orgs_data, list):
                        for org_obj in orgs_data[:15]:
                            login = org_obj.get("login")
                            if login:
                                result.entities.append(entity("organization", login, f"GitHub Org ({login})", {"url": f"https://github.com/{login}"}, 0.92))
                                result.relationships.append({"source": gh_url, "target": login, "type": "member_of", "explanation": "User has public membership in this GitHub organization.", "confidence": 0.92})
                                connections.append({"from": gh_url, "to": login, "kind": "organization", "reason": "GitHub public org membership"})

                # GitHub public events -> loose-dot commit author names & emails!
                st_ev, _, body_ev = safe_http_get(f"https://api.github.com/users/{u_q}/events/public?per_page=15", {"Accept": "application/json"})
                if st_ev == 200:
                    events_data = json.loads(body_ev.decode("utf-8", errors="replace"))
                    if isinstance(events_data, list):
                        for ev in events_data[:15]:
                            for commit in (ev.get("payload") or {}).get("commits") or []:
                                author = commit.get("author") or {}
                                c_email = str(author.get("email") or "").strip().lower()
                                c_name = str(author.get("name") or "").strip()
                                if c_name:
                                    add_person(gh_url, c_name, "Commit author name in GitHub public PushEvent.", 0.85)
                                if c_email and "noreply.github.com" not in c_email and EMAIL_EXTRACT_RE.fullmatch(c_email):
                                    leaked_emails.add(c_email)
                                    result.entities.append(entity("email", c_email, "Commit metadata email", {"source": "github_commit", "author_name": c_name}, 0.92))
                                    result.relationships.append({"source": gh_url, "target": c_email, "type": "exposes_email", "explanation": "GitHub public commit metadata contains this author email address.", "confidence": 0.92})
                                    connections.append({"from": gh_url, "to": c_email, "kind": "commit_email", "reason": "GitHub public PushEvent commit"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 6. Memory.lol historical Twitter/X username archive
        try:
            st, _, body = safe_http_get(f"https://api.memory.lol/v1/tw/{u_q}", {"Accept": "application/json"})
            if st == 200:
                mem = json.loads(body.decode("utf-8", errors="replace"))
                for acct in (mem.get("accounts") or [])[:5]:
                    snames = acct.get("screen_names") or {}
                    for handle, dates in snames.items():
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter history (@{handle})", {"platform": "x", "handle": handle, "dates": dates, "source": "memory.lol"}, 0.9))
                        result.relationships.append({
                            "source": target,
                            "target": tw_url,
                            "type": "historical_twitter_handle",
                            "explanation": f"Memory.lol Twitter archive links @{target} to historical handle @{handle} ({dates}).",
                            "confidence": 0.9,
                        })
                        if handle.lower() != target.lower():
                            result.entities.append(entity("username", handle, f"Historical X handle (@{handle})", {"source": "memory.lol", "dates": dates}, 0.88))
                        connections.append({"from": target, "to": tw_url, "kind": "twitter_history", "reason": f"Memory.lol ({dates})"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 2. Keybase cryptographic social proofs
        kb_url = f"https://keybase.io/{u_q}"
        try:
            st, _, body = safe_http_get(f"https://keybase.io/_/api/1.0/user/lookup.json?username={u_q}", {"Accept": "application/json"})
            if st == 200:
                kb = json.loads(body.decode("utf-8", errors="replace"))
                them = kb.get("them") if isinstance(kb.get("them"), dict) else None
                if (kb.get("status") or {}).get("code") == 0 and them:
                    full_name = (them.get("profile") or {}).get("full_name")
                    if full_name:
                        add_person(kb_url, full_name, "Keybase profile full_name.", 0.9)
                    for proof in ((them.get("proofs_summary") or {}).get("all") or [])[:25]:
                        ptype = (proof.get("proof_type") or "").lower()
                        nametag = proof.get("nametag") or ""
                        service_url = proof.get("service_url") or ""
                        if ptype in {"dns", "generic_web_site"} and nametag:
                            add_domain(kb_url, nametag, f"Keybase verified {ptype} proof for {nametag}.", 0.95)
                        elif service_url:
                            result.entities.append(entity("social_profile", service_url, f"{ptype or 'Social'} (@{nametag})", {"platform": ptype, "handle": nametag, "url": service_url, "verified_proof": True}, 0.96))
                            result.relationships.append({"source": kb_url, "target": service_url, "type": "verified_social_link", "explanation": f"Keybase holds a signed identity proof linking to this {ptype} account.", "confidence": 0.96})
                            connections.append({"from": kb_url, "to": service_url, "kind": "verified_proof", "reason": f"Keybase {ptype} proof"})
                    primary_fp = ((them.get("public_keys") or {}).get("primary") or {}).get("key_fingerprint")
                    if primary_fp:
                        result.entities.append(entity("pgp_key", primary_fp, "Keybase PGP/Public key", {}, 0.95))
                        result.relationships.append({"source": kb_url, "target": primary_fp, "type": "owns_key", "explanation": "Keybase profile publishes this primary public key fingerprint.", "confidence": 0.95})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 6. Memory.lol historical Twitter/X username archive
        try:
            st, _, body = safe_http_get(f"https://api.memory.lol/v1/tw/{u_q}", {"Accept": "application/json"})
            if st == 200:
                mem = json.loads(body.decode("utf-8", errors="replace"))
                for acct in (mem.get("accounts") or [])[:5]:
                    snames = acct.get("screen_names") or {}
                    for handle, dates in snames.items():
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter history (@{handle})", {"platform": "x", "handle": handle, "dates": dates, "source": "memory.lol"}, 0.9))
                        result.relationships.append({
                            "source": target,
                            "target": tw_url,
                            "type": "historical_twitter_handle",
                            "explanation": f"Memory.lol Twitter archive links @{target} to historical handle @{handle} ({dates}).",
                            "confidence": 0.9,
                        })
                        if handle.lower() != target.lower():
                            result.entities.append(entity("username", handle, f"Historical X handle (@{handle})", {"source": "memory.lol", "dates": dates}, 0.88))
                        connections.append({"from": target, "to": tw_url, "kind": "twitter_history", "reason": f"Memory.lol ({dates})"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 3. Dev.to cross-links
        dev_url = f"https://dev.to/{u_q}"
        try:
            st, _, body = safe_http_get(f"https://dev.to/api/users/by_username?url={u_q}", {"Accept": "application/json"})
            if st == 200:
                dev = json.loads(body.decode("utf-8", errors="replace"))
                if dev.get("name"):
                    add_person(dev_url, dev["name"], "Dev.to profile name.", 0.85)
                if dev.get("twitter_username"):
                    tw = f"https://x.com/{dev['twitter_username'].lstrip('@')}"
                    result.entities.append(entity("social_profile", tw, f"X / Twitter (@{dev['twitter_username']})", {"platform": "x", "handle": dev["twitter_username"].lstrip("@"), "url": tw}, 0.88))
                    result.relationships.append({"source": dev_url, "target": tw, "type": "cross_links_to", "explanation": "Dev.to profile links this X/Twitter account.", "confidence": 0.88})
                    connections.append({"from": dev_url, "to": tw, "kind": "social", "reason": "Dev.to twitter_username"})
                if dev.get("github_username"):
                    gh = f"https://github.com/{dev['github_username']}"
                    result.entities.append(entity("social_profile", gh, f"GitHub (@{dev['github_username']})", {"platform": "github", "handle": dev["github_username"], "url": gh}, 0.9))
                    result.relationships.append({"source": dev_url, "target": gh, "type": "cross_links_to", "explanation": "Dev.to profile links this GitHub account.", "confidence": 0.9})
                    connections.append({"from": dev_url, "to": gh, "kind": "social", "reason": "Dev.to github_username"})
                if dev.get("website_url"):
                    add_domain(dev_url, dev["website_url"], "Dev.to profile links this personal website.")
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 6. Memory.lol historical Twitter/X username archive
        try:
            st, _, body = safe_http_get(f"https://api.memory.lol/v1/tw/{u_q}", {"Accept": "application/json"})
            if st == 200:
                mem = json.loads(body.decode("utf-8", errors="replace"))
                for acct in (mem.get("accounts") or [])[:5]:
                    snames = acct.get("screen_names") or {}
                    for handle, dates in snames.items():
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter history (@{handle})", {"platform": "x", "handle": handle, "dates": dates, "source": "memory.lol"}, 0.9))
                        result.relationships.append({
                            "source": target,
                            "target": tw_url,
                            "type": "historical_twitter_handle",
                            "explanation": f"Memory.lol Twitter archive links @{target} to historical handle @{handle} ({dates}).",
                            "confidence": 0.9,
                        })
                        if handle.lower() != target.lower():
                            result.entities.append(entity("username", handle, f"Historical X handle (@{handle})", {"source": "memory.lol", "dates": dates}, 0.88))
                        connections.append({"from": target, "to": tw_url, "kind": "twitter_history", "reason": f"Memory.lol ({dates})"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 4. Speedrun.com social links (Twitch, Twitter, YouTube)
        try:
            st, _, body = safe_http_get(f"https://www.speedrun.com/api/v1/users?lookup={u_q}", {"Accept": "application/json"})
            if st == 200:
                sr_list = json.loads(body.decode("utf-8", errors="replace")).get("data") or []
                if sr_list:
                    sr = sr_list[0]
                    sr_url = sr.get("weblink") or f"https://www.speedrun.com/users/{u_q}"
                    for key in ("twitch", "twitter", "youtube"):
                        uri = (sr.get(key) or {}).get("uri")
                        if uri:
                            result.entities.append(entity("social_profile", uri, f"{key.title()} (via Speedrun.com)", {"platform": key, "url": uri}, 0.9))
                            result.relationships.append({"source": sr_url, "target": uri, "type": "cross_links_to", "explanation": f"Speedrun.com profile links this {key} channel/account.", "confidence": 0.9})
                            connections.append({"from": sr_url, "to": uri, "kind": "social", "reason": f"Speedrun.com {key}"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 6. Memory.lol historical Twitter/X username archive
        try:
            st, _, body = safe_http_get(f"https://api.memory.lol/v1/tw/{u_q}", {"Accept": "application/json"})
            if st == 200:
                mem = json.loads(body.decode("utf-8", errors="replace"))
                for acct in (mem.get("accounts") or [])[:5]:
                    snames = acct.get("screen_names") or {}
                    for handle, dates in snames.items():
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter history (@{handle})", {"platform": "x", "handle": handle, "dates": dates, "source": "memory.lol"}, 0.9))
                        result.relationships.append({
                            "source": target,
                            "target": tw_url,
                            "type": "historical_twitter_handle",
                            "explanation": f"Memory.lol Twitter archive links @{target} to historical handle @{handle} ({dates}).",
                            "confidence": 0.9,
                        })
                        if handle.lower() != target.lower():
                            result.entities.append(entity("username", handle, f"Historical X handle (@{handle})", {"source": "memory.lol", "dates": dates}, 0.88))
                        connections.append({"from": target, "to": tw_url, "kind": "twitter_history", "reason": f"Memory.lol ({dates})"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 5. Mastodon rel="me" / field links
        masto_url = f"https://mastodon.social/@{u_q}"
        try:
            st, _, body = safe_http_get(f"https://mastodon.social/api/v1/accounts/lookup?acct={u_q}", {"Accept": "application/json"})
            if st == 200:
                acct = json.loads(body.decode("utf-8", errors="replace"))
                src_masto = acct.get("url") or masto_url
                if acct.get("display_name"):
                    add_person(src_masto, acct["display_name"], "Mastodon display_name.", 0.82)
                for field in acct.get("fields") or []:
                    val = str(field.get("value") or "")
                    for found_url in URL_EXTRACT_RE.findall(val):
                        add_domain(src_masto, found_url, f"Mastodon profile field '{field.get('name')}' links to this URL.", 0.9 if field.get("verified_at") else 0.8)
        except (SafeFetchError, json.JSONDecodeError):
            pass

        # 6. Memory.lol historical Twitter/X username archive
        try:
            st, _, body = safe_http_get(f"https://api.memory.lol/v1/tw/{u_q}", {"Accept": "application/json"})
            if st == 200:
                mem = json.loads(body.decode("utf-8", errors="replace"))
                for acct in (mem.get("accounts") or [])[:5]:
                    snames = acct.get("screen_names") or {}
                    for handle, dates in snames.items():
                        tw_url = f"https://x.com/{handle}"
                        result.entities.append(entity("social_profile", tw_url, f"X / Twitter history (@{handle})", {"platform": "x", "handle": handle, "dates": dates, "source": "memory.lol"}, 0.9))
                        result.relationships.append({
                            "source": target,
                            "target": tw_url,
                            "type": "historical_twitter_handle",
                            "explanation": f"Memory.lol Twitter archive links @{target} to historical handle @{handle} ({dates}).",
                            "confidence": 0.9,
                        })
                        if handle.lower() != target.lower():
                            result.entities.append(entity("username", handle, f"Historical X handle (@{handle})", {"source": "memory.lol", "dates": dates}, 0.88))
                        connections.append({"from": target, "to": tw_url, "kind": "twitter_history", "reason": f"Memory.lol ({dates})"})
        except (SafeFetchError, json.JSONDecodeError):
            pass

        result.evidence.append(evidence(
            self.module_id,
            "Cross-platform social connections & loose dots",
            gh_url,
            {
                "username": target,
                "connections_count": len(connections),
                "possible_names": sorted(possible_names),
                "leaked_emails": sorted(leaked_emails),
                "connections": connections,
            },
            0.9,
        ))
        if not connections and not possible_names and not leaked_emails:
            result.warnings.append("No cross-platform profile links, commit emails, or name aliases were extracted.")
        return result
