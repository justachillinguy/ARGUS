"""Deep public social platform & engagement extractors (posts, likes, comments, shares, reposts, hashtags, mentions, media).

Strictly lawful and transparent: extracts only publicly accessible HTTP/JSON/HTML/RSS responses
via safe_http_get without bypassing login walls, private account controls, or CAPTCHAs.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
import json
import re
from urllib.parse import quote, urlsplit
import xml.etree.ElementTree as ET

from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get

HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]{2,64})")
MENTION_RE = re.compile(r"(?<![A-Za-z0-9_.])@([A-Za-z0-9_.]{2,50})")
URL_RE = re.compile(r"https?://[^\s\"'<>()]+", re.I)
BROWSER_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}


def _iso_from_ts(ts: Any) -> str:
    try:
        num = float(ts)
        if num > 1_000_000_000_000:
            num /= 1000.0
        if num > 0:
            return datetime.fromtimestamp(num, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        pass
    return str(ts or "")


def _parse_human_count(raw: str) -> int | None:
    s = raw.strip().replace(",", "").upper()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([KMB])?$", s)
    if not m:
        return None
    val = float(m.group(1))
    mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get(m.group(2) or "", 1)
    return int(val * mult)


def _extract_tags_mentions_urls(text: str) -> tuple[list[str], list[str], list[str]]:
    clean = text or ""
    tags = list(dict.fromkeys(HASHTAG_RE.findall(clean)))[:20]
    mentions = list(dict.fromkeys(MENTION_RE.findall(clean)))[:20]
    urls = list(dict.fromkeys(URL_RE.findall(clean)))[:15]
    return tags, mentions, urls


def _make_post(
    *,
    platform: str,
    post_id: str,
    url: str,
    text: str,
    created_at: str = "",
    post_type: str = "post",
    likes: int | None = None,
    comments: int | None = None,
    shares: int | None = None,
    reposts: int | None = None,
    views: int | None = None,
    saves: int | None = None,
    media_urls: list[str] | None = None,
) -> dict[str, Any]:
    tags, mentions, urls = _extract_tags_mentions_urls(text)
    return {
        "platform": platform,
        "id": str(post_id),
        "type": post_type,
        "url": url,
        "text": text.strip()[:600],
        "created_at": created_at,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "reposts": reposts,
        "views": views,
        "saves": saves,
        "hashtags": tags,
        "mentions": mentions,
        "urls": urls,
        "media_urls": [m for m in (media_urls or []) if m][:5],
    }


def _meta_content(page_html: str, prop: str) -> str:
    pat = re.compile(
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']*)["\']',
        re.I,
    )
    m = pat.search(page_html)
    if m:
        return html.unescape(m.group(1)).strip()
    pat2 = re.compile(
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{re.escape(prop)}["\']',
        re.I,
    )
    m2 = pat2.search(page_html)
    return html.unescape(m2.group(1)).strip() if m2 else ""


def _parse_json_ld(page_html: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page_html, re.I | re.S):
        try:
            parsed = json.loads(raw.strip())
            if isinstance(parsed, dict):
                out.append(parsed)
            elif isinstance(parsed, list):
                out.extend(x for x in parsed if isinstance(x, dict))
        except json.JSONDecodeError:
            continue
    return out


def parse_tiktok_html(username: str, page_html: str, profile_url: str) -> dict[str, Any]:
    """Parse publicly embedded TikTok profile + video/engagement JSON without auth bypass."""
    lower = page_html.lower()
    if "captcha" in lower and ("verify" in lower or "tiktok-verify" in lower):
        return {
            "platform": "TikTok",
            "status": "anti_bot_blocked",
            "url": profile_url,
            "note": "TikTok returned a verification/CAPTCHA wall; ARGUS does not bypass anti-bot challenges.",
            "availability": {"profile": "blocked", "posts": "blocked", "likes": "auth_required", "comments": "blocked", "shares": "blocked", "stories": "auth_required"},
        }

    data_blob: dict[str, Any] = {}
    for pat in (
        r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
        r'<script[^>]+id=["\']SIGI_STATE["\'][^>]*>(.*?)</script>',
    ):
        m = re.search(pat, page_html, re.I | re.S)
        if m:
            try:
                data_blob = json.loads(m.group(1).strip())
                break
            except json.JSONDecodeError:
                continue

    user_info: dict[str, Any] = {}
    stats: dict[str, Any] = {}
    raw_items: list[dict[str, Any]] = []

    default_scope = data_blob.get("__DEFAULT_SCOPE__") or {}
    user_detail = default_scope.get("webapp.user-detail") or {}
    if isinstance(user_detail, dict) and user_detail.get("userInfo"):
        ui = user_detail["userInfo"]
        user_info = ui.get("user") or {}
        stats = ui.get("stats") or {}
        raw_items = user_detail.get("itemList") or []
    elif data_blob.get("UserModule"):
        users = (data_blob["UserModule"].get("users") or {})
        stats_map = (data_blob["UserModule"].get("stats") or {})
        key = next(iter(users.keys()), "")
        user_info = users.get(key) or {}
        stats = stats_map.get(key) or {}
        item_mod = data_blob.get("ItemModule") or {}
        raw_items = list(item_mod.values()) if isinstance(item_mod, dict) else []

    if not user_info:
        og_title = _meta_content(page_html, "og:title")
        og_desc = _meta_content(page_html, "og:description")
        if not og_title and "couldn't find this account" in lower:
            return {"platform": "TikTok", "status": "not_found", "url": profile_url}
        return {
            "platform": "TikTok",
            "status": "partial" if og_title else "inconclusive",
            "url": profile_url,
            "display_name": og_title,
            "bio": og_desc,
            "avatar_url": _meta_content(page_html, "og:image"),
            "posts": [],
            "availability": {"profile": "public_og", "posts": "auth_or_js_required", "likes": "auth_required", "comments": "on_post", "shares": "on_post", "stories": "auth_required"},
        }

    is_private = bool(user_info.get("privateAccount"))
    posts: list[dict[str, Any]] = []
    for item in raw_items[:20]:
        if not isinstance(item, dict):
            continue
        vid_id = str(item.get("id") or "")
        st = item.get("stats") or {}
        video = item.get("video") or {}
        posts.append(_make_post(
            platform="TikTok",
            post_id=vid_id,
            url=f"https://www.tiktok.com/@{user_info.get('uniqueId') or username}/video/{vid_id}" if vid_id else profile_url,
            text=str(item.get("desc") or ""),
            created_at=_iso_from_ts(item.get("createTime")),
            post_type="video",
            likes=st.get("diggCount"),
            comments=st.get("commentCount"),
            shares=st.get("shareCount"),
            views=st.get("playCount"),
            saves=st.get("collectCount"),
            media_urls=[video.get("cover") or video.get("originCover") or ""],
        ))

    bio = str(user_info.get("signature") or "")
    bio_link = ((user_info.get("bioLink") or {}).get("link") or "")
    _, mentions, urls = _extract_tags_mentions_urls(f"{bio} {bio_link}")

    return {
        "platform": "TikTok",
        "status": "found",
        "url": profile_url,
        "handle": user_info.get("uniqueId") or username,
        "user_id": str(user_info.get("id") or ""),
        "display_name": user_info.get("nickname") or "",
        "bio": bio,
        "verified": bool(user_info.get("verified")),
        "private_account": is_private,
        "avatar_url": user_info.get("avatarLarger") or user_info.get("avatarMedium") or "",
        "external_links": urls,
        "mentions": mentions,
        "metrics": {
            "followers": stats.get("followerCount"),
            "following": stats.get("followingCount"),
            "total_likes": stats.get("heartCount") or stats.get("heart"),
            "videos_count": stats.get("videoCount"),
            "liked_videos_public_count": stats.get("diggCount"),
        },
        "posts": posts,
        "comments": [],
        "reposts": [],
        "availability": {
            "profile": "extracted",
            "posts": "private_account" if is_private else ("extracted" if posts else "none_visible"),
            "likes": "counts_extracted_private_list",
            "comments": "counts_extracted",
            "shares": "counts_extracted",
            "stories": "auth_required",
        },
    }


def parse_instagram_html(username: str, page_html: str, profile_url: str) -> dict[str, Any]:
    """Parse publicly returned Instagram OpenGraph, JSON-LD, and public timeline nodes."""
    lower = page_html.lower()
    if "accounts/login" in lower and not _meta_content(page_html, "og:title"):
        return {
            "platform": "Instagram",
            "status": "auth_gated",
            "url": profile_url,
            "note": "Instagram redirected to login; ARGUS does not bypass authentication walls.",
            "availability": {"profile": "auth_required", "posts": "auth_required", "likes": "auth_required", "comments": "auth_required", "shares": "auth_required", "stories": "auth_required"},
        }
    if "sorry, this page isn't available" in lower:
        return {"platform": "Instagram", "status": "not_found", "url": profile_url}

    og_title = _meta_content(page_html, "og:title")
    og_desc = _meta_content(page_html, "og:description") or _meta_content(page_html, "description")
    avatar = _meta_content(page_html, "og:image")
    ld_list = _parse_json_ld(page_html)

    followers = following = posts_count = None
    m_counts = re.search(
        r"([\d.,]+[KMB]?)\s+Followers,\s+([\d.,]+[KMB]?)\s+Following,\s+([\d.,]+[KMB]?)\s+Posts",
        og_desc,
        re.I,
    )
    if m_counts:
        followers = _parse_human_count(m_counts.group(1))
        following = _parse_human_count(m_counts.group(2))
        posts_count = _parse_human_count(m_counts.group(3))

    display_name = ""
    if "(@" in og_title:
        display_name = og_title.split("(@", 1)[0].strip()

    bio = og_desc
    external_url = ""
    for ld in ld_list:
        display_name = str(ld.get("name") or display_name)
        if ld.get("description"):
            bio = str(ld["description"])
        if ld.get("url") and "instagram.com" not in str(ld["url"]).lower():
            external_url = str(ld["url"])

    # Look for any public timeline media nodes embedded cleanly in public HTML/JSON
    posts: list[dict[str, Any]] = []
    media_match = re.search(r'"edge_owner_to_timeline_media"\s*:\s*\{', page_html)
    if media_match:
        try:
            obj_start = page_html.find("{", media_match.start())
            timeline_obj, _ = json.JSONDecoder().raw_decode(page_html, obj_start)
            edges = timeline_obj.get("edges") or []
            for edge in edges[:15]:
                node = edge.get("node") or {}
                shortcode = str(node.get("shortcode") or "")
                cap_edges = ((node.get("edge_media_to_caption") or {}).get("edges") or [])
                caption = ((cap_edges[0].get("node") or {}).get("text") or "") if cap_edges else ""
                posts.append(_make_post(
                    platform="Instagram",
                    post_id=str(node.get("id") or shortcode),
                    url=f"https://www.instagram.com/p/{shortcode}/" if shortcode else profile_url,
                    text=caption,
                    created_at=_iso_from_ts(node.get("taken_at_timestamp")),
                    post_type="video" if node.get("is_video") else "image",
                    likes=(node.get("edge_liked_by") or node.get("edge_media_preview_like") or {}).get("count"),
                    comments=(node.get("edge_media_to_comment") or {}).get("count"),
                    views=node.get("video_view_count"),
                    media_urls=[str(node.get("display_url") or "")],
                ))
        except (json.JSONDecodeError, ValueError):
            pass

    _, mentions, urls = _extract_tags_mentions_urls(f"{bio} {external_url}")
    return {
        "platform": "Instagram",
        "status": "found" if (og_title or ld_list or posts) else "inconclusive",
        "url": profile_url,
        "handle": username,
        "display_name": display_name,
        "bio": bio,
        "avatar_url": avatar,
        "external_links": urls,
        "mentions": mentions,
        "metrics": {
            "followers": followers,
            "following": following,
            "posts_count": posts_count,
        },
        "posts": posts,
        "comments": [],
        "reposts": [],
        "availability": {
            "profile": "extracted" if (og_title or ld_list) else "limited",
            "posts": "extracted" if posts else "auth_required_for_full_grid",
            "likes": "counts_if_public" if posts else "auth_required",
            "comments": "counts_if_public" if posts else "auth_required",
            "shares": "not_exposed_publicly",
            "stories": "auth_required",
        },
    }


def extract_tiktok_public(target_or_url: str, username_hint: str = "") -> dict[str, Any]:
    u = username_hint or target_or_url.rstrip("/").split("/@")[-1].split("?")[0].lstrip("@")
    url = target_or_url if target_or_url.startswith("http") else f"https://www.tiktok.com/@{quote(u)}"
    try:
        st, _, body = safe_http_get(url, BROWSER_UA, max_redirects=2, max_bytes=1_800_000)
        if st == 404:
            return {"platform": "TikTok", "status": "not_found", "url": url}
        if st != 200:
            return {"platform": "TikTok", "status": "inconclusive", "http_status": st, "url": url}
        return parse_tiktok_html(u, body.decode("utf-8", errors="replace"), url)
    except SafeFetchError as exc:
        return {"platform": "TikTok", "status": "inconclusive", "error": str(exc)[:140], "url": url}


def extract_instagram_public(target_or_url: str, username_hint: str = "") -> dict[str, Any]:
    u = username_hint or target_or_url.strip("/").split("/")[-1].split("?")[0].lstrip("@")
    url = target_or_url if target_or_url.startswith("http") else f"https://www.instagram.com/{quote(u)}/"
    try:
        st, _, body = safe_http_get(url, BROWSER_UA, max_redirects=2, max_bytes=1_800_000)
        if st == 404:
            return {"platform": "Instagram", "status": "not_found", "url": url}
        if st != 200:
            return {"platform": "Instagram", "status": "inconclusive", "http_status": st, "url": url}
        return parse_instagram_html(u, body.decode("utf-8", errors="replace"), url)
    except SafeFetchError as exc:
        return {"platform": "Instagram", "status": "inconclusive", "error": str(exc)[:140], "url": url}


def extract_bluesky_public(handle: str) -> dict[str, Any]:
    """Query Bluesky open public ATProto API for profile, posts, reposts, likes, quotes & replies."""
    actor = handle if "." in handle else f"{handle}.bsky.social"
    prof_url = f"https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={quote(actor)}"
    try:
        st, _, body = safe_http_get(prof_url, {"Accept": "application/json"})
        if st == 400 or st == 404:
            return {"platform": "Bluesky", "status": "not_found", "url": f"https://bsky.app/profile/{actor}"}
        if st != 200:
            return {"platform": "Bluesky", "status": "inconclusive", "http_status": st, "url": f"https://bsky.app/profile/{actor}"}
        prof = json.loads(body.decode("utf-8", errors="replace"))
    except (SafeFetchError, json.JSONDecodeError) as exc:
        return {"platform": "Bluesky", "status": "inconclusive", "error": str(exc)[:140], "url": f"https://bsky.app/profile/{actor}"}

    posts: list[dict[str, Any]] = []
    reposts: list[dict[str, Any]] = []
    try:
        fst, _, fbody = safe_http_get(
            f"https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor={quote(actor)}&limit=15",
            {"Accept": "application/json"},
        )
        if fst == 200:
            feed = json.loads(fbody.decode("utf-8", errors="replace")).get("feed") or []
            for item in feed[:15]:
                p = item.get("post") or {}
                rec = p.get("record") or {}
                uri = str(p.get("uri") or "")
                rkey = uri.rsplit("/", 1)[-1] if "/" in uri else ""
                author_h = ((p.get("author") or {}).get("handle") or actor)
                post_url = f"https://bsky.app/profile/{author_h}/post/{rkey}" if rkey else f"https://bsky.app/profile/{author_h}"
                is_repost = ((item.get("reason") or {}).get("$type") == "app.bsky.feed.defs#reasonRepost")
                embed = p.get("embed") or {}
                media = [img.get("fullsize") or img.get("thumb") or "" for img in (embed.get("images") or [])]
                obj = _make_post(
                    platform="Bluesky",
                    post_id=rkey or uri,
                    url=post_url,
                    text=str(rec.get("text") or ""),
                    created_at=str(rec.get("createdAt") or ""),
                    post_type="repost" if is_repost else ("reply" if rec.get("reply") else "post"),
                    likes=p.get("likeCount"),
                    comments=p.get("replyCount"),
                    reposts=p.get("repostCount"),
                    shares=p.get("quoteCount"),
                    media_urls=media,
                )
                if is_repost:
                    reposts.append(obj)
                else:
                    posts.append(obj)
    except (SafeFetchError, json.JSONDecodeError):
        pass

    bio = str(prof.get("description") or "")
    _, mentions, urls = _extract_tags_mentions_urls(bio)
    return {
        "platform": "Bluesky",
        "status": "found",
        "url": f"https://bsky.app/profile/{prof.get('handle') or actor}",
        "handle": prof.get("handle") or actor,
        "user_id": prof.get("did") or "",
        "display_name": prof.get("displayName") or "",
        "bio": bio,
        "avatar_url": prof.get("avatar") or "",
        "external_links": urls,
        "mentions": mentions,
        "metrics": {
            "followers": prof.get("followersCount"),
            "following": prof.get("followsCount"),
            "posts_count": prof.get("postsCount"),
        },
        "posts": posts,
        "comments": [],
        "reposts": reposts,
        "availability": {
            "profile": "extracted",
            "posts": "extracted",
            "likes": "counts_extracted",
            "comments": "replies_and_counts_extracted",
            "shares": "quotes_extracted",
            "reposts": "extracted",
            "stories": "unsupported_platform",
        },
    }


def extract_reddit_public(username: str) -> dict[str, Any]:
    """Query public Reddit user JSON endpoints (profile, submitted posts, public comments)."""
    u_q = quote(username, safe="._-")
    base = f"https://www.reddit.com/user/{u_q}"
    hdrs = {"User-Agent": "ARGUS-OSINT/2.0 (public-research)", "Accept": "application/json"}
    try:
        st, _, body = safe_http_get(f"{base}/about.json", hdrs)
        if st == 404:
            return {"platform": "Reddit", "status": "not_found", "url": base}
        if st != 200:
            return {"platform": "Reddit", "status": "inconclusive", "http_status": st, "url": base}
        about = json.loads(body.decode("utf-8", errors="replace")).get("data") or {}
    except (SafeFetchError, json.JSONDecodeError) as exc:
        return {"platform": "Reddit", "status": "inconclusive", "error": str(exc)[:140], "url": base}

    posts: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    for kind in ("submitted", "comments"):
        try:
            st, _, b = safe_http_get(f"{base}/{kind}.json?limit=15&raw_json=1", hdrs)
            if st != 200:
                continue
            children = ((json.loads(b.decode("utf-8", errors="replace")).get("data") or {}).get("children") or [])
            for ch in children[:15]:
                d = ch.get("data") or {}
                perm = f"https://www.reddit.com{d.get('permalink') or ''}"
                if kind == "submitted":
                    posts.append(_make_post(
                        platform="Reddit",
                        post_id=str(d.get("id") or ""),
                        url=perm,
                        text=f"{d.get('title') or ''}\n{d.get('selftext') or ''}".strip(),
                        created_at=_iso_from_ts(d.get("created_utc")),
                        post_type="post",
                        likes=d.get("ups"),
                        comments=d.get("num_comments"),
                        shares=d.get("num_crossposts"),
                    ))
                else:
                    comments.append(_make_post(
                        platform="Reddit",
                        post_id=str(d.get("id") or ""),
                        url=perm,
                        text=f"[r/{d.get('subreddit') or ''}] {d.get('body') or ''}".strip(),
                        created_at=_iso_from_ts(d.get("created_utc")),
                        post_type="comment",
                        likes=d.get("ups"),
                    ))
        except (SafeFetchError, json.JSONDecodeError):
            continue

    sub = about.get("subreddit") or {}
    bio = str(sub.get("public_description") or "")
    _, mentions, urls = _extract_tags_mentions_urls(bio)
    return {
        "platform": "Reddit",
        "status": "found",
        "url": base,
        "handle": about.get("name") or username,
        "user_id": str(about.get("id") or ""),
        "display_name": sub.get("title") or about.get("name") or "",
        "bio": bio,
        "verified": bool(about.get("verified")),
        "avatar_url": (about.get("icon_img") or "").split("?")[0],
        "external_links": urls,
        "mentions": mentions,
        "metrics": {
            "link_karma": about.get("link_karma"),
            "comment_karma": about.get("comment_karma"),
            "total_karma": about.get("total_karma"),
            "created_at": _iso_from_ts(about.get("created_utc")),
        },
        "posts": posts,
        "comments": comments,
        "reposts": [],
        "availability": {
            "profile": "extracted",
            "posts": "extracted",
            "likes": "upvotes_and_karma_extracted",
            "comments": "extracted",
            "shares": "crossposts_extracted",
            "stories": "unsupported_platform",
        },
    }


def extract_mastodon_public(username: str) -> dict[str, Any]:
    """Query Mastodon.social public account + statuses API (posts, reblogs/reposts, favourites)."""
    u_q = quote(username, safe="._-")
    try:
        st, _, body = safe_http_get(f"https://mastodon.social/api/v1/accounts/lookup?acct={u_q}", {"Accept": "application/json"})
        if st == 404:
            return {"platform": "Mastodon", "status": "not_found", "url": f"https://mastodon.social/@{u_q}"}
        if st != 200:
            return {"platform": "Mastodon", "status": "inconclusive", "http_status": st, "url": f"https://mastodon.social/@{u_q}"}
        acct = json.loads(body.decode("utf-8", errors="replace"))
    except (SafeFetchError, json.JSONDecodeError) as exc:
        return {"platform": "Mastodon", "status": "inconclusive", "error": str(exc)[:140], "url": f"https://mastodon.social/@{u_q}"}

    posts: list[dict[str, Any]] = []
    reposts: list[dict[str, Any]] = []
    acct_id = acct.get("id")
    if acct_id:
        try:
            sst, _, sbody = safe_http_get(f"https://mastodon.social/api/v1/accounts/{acct_id}/statuses?limit=15", {"Accept": "application/json"})
            if sst == 200:
                for row in json.loads(sbody.decode("utf-8", errors="replace"))[:15]:
                    reblog = row.get("reblog")
                    target_row = reblog or row
                    plain = re.sub(r"<[^>]+>", " ", html.unescape(str(target_row.get("content") or ""))).strip()
                    obj = _make_post(
                        platform="Mastodon",
                        post_id=str(row.get("id") or ""),
                        url=str(target_row.get("url") or row.get("url") or acct.get("url") or ""),
                        text=plain,
                        created_at=str(row.get("created_at") or ""),
                        post_type="repost" if reblog else ("reply" if row.get("in_reply_to_id") else "post"),
                        likes=target_row.get("favourites_count"),
                        comments=target_row.get("replies_count"),
                        reposts=target_row.get("reblogs_count"),
                        media_urls=[m.get("url") or "" for m in (target_row.get("media_attachments") or [])],
                    )
                    if reblog:
                        reposts.append(obj)
                    else:
                        posts.append(obj)
        except (SafeFetchError, json.JSONDecodeError):
            pass

    note_plain = re.sub(r"<[^>]+>", " ", html.unescape(str(acct.get("note") or ""))).strip()
    fields_urls = []
    for f in acct.get("fields") or []:
        fields_urls.extend(URL_RE.findall(str(f.get("value") or "")))
    _, mentions, urls = _extract_tags_mentions_urls(f"{note_plain} {' '.join(fields_urls)}")
    return {
        "platform": "Mastodon",
        "status": "found",
        "url": acct.get("url") or f"https://mastodon.social/@{u_q}",
        "handle": acct.get("acct") or username,
        "user_id": str(acct_id or ""),
        "display_name": acct.get("display_name") or "",
        "bio": note_plain,
        "avatar_url": acct.get("avatar") or "",
        "external_links": list(dict.fromkeys(urls)),
        "mentions": mentions,
        "metrics": {
            "followers": acct.get("followers_count"),
            "following": acct.get("following_count"),
            "posts_count": acct.get("statuses_count"),
        },
        "posts": posts,
        "comments": [],
        "reposts": reposts,
        "availability": {"profile": "extracted", "posts": "extracted", "likes": "counts_extracted", "comments": "counts_extracted", "reposts": "extracted", "stories": "unsupported_platform"},
    }


def extract_devto_public(username: str) -> dict[str, Any]:
    """Query Dev.to public user & articles APIs (posts, reaction counts, comments, tags)."""
    u_q = quote(username, safe="._-")
    try:
        st, _, body = safe_http_get(f"https://dev.to/api/users/by_username?url={u_q}", {"Accept": "application/json"})
        if st == 404:
            return {"platform": "Dev.to", "status": "not_found", "url": f"https://dev.to/{u_q}"}
        if st != 200:
            return {"platform": "Dev.to", "status": "inconclusive", "http_status": st, "url": f"https://dev.to/{u_q}"}
        u = json.loads(body.decode("utf-8", errors="replace"))
    except (SafeFetchError, json.JSONDecodeError) as exc:
        return {"platform": "Dev.to", "status": "inconclusive", "error": str(exc)[:140], "url": f"https://dev.to/{u_q}"}

    posts: list[dict[str, Any]] = []
    try:
        ast, _, abody = safe_http_get(f"https://dev.to/api/articles?username={u_q}&per_page=15", {"Accept": "application/json"})
        if ast == 200:
            for art in json.loads(abody.decode("utf-8", errors="replace"))[:15]:
                tags_txt = " ".join(f"#{t}" for t in (art.get("tag_list") or []))
                posts.append(_make_post(
                    platform="Dev.to",
                    post_id=str(art.get("id") or ""),
                    url=str(art.get("url") or f"https://dev.to/{u_q}"),
                    text=f"{art.get('title') or ''} — {art.get('description') or ''} {tags_txt}".strip(),
                    created_at=str(art.get("published_at") or ""),
                    post_type="article",
                    likes=art.get("public_reactions_count"),
                    comments=art.get("comments_count"),
                    media_urls=[str(art.get("cover_image") or "")],
                ))
    except (SafeFetchError, json.JSONDecodeError):
        pass

    ext_links = [str(x) for x in (u.get("website_url"),) if x]
    if u.get("github_username"):
        ext_links.append(f"https://github.com/{u['github_username']}")
    if u.get("twitter_username"):
        ext_links.append(f"https://x.com/{u['twitter_username'].lstrip('@')}")
    return {
        "platform": "Dev.to",
        "status": "found",
        "url": f"https://dev.to/{u_q}",
        "handle": u.get("username") or username,
        "user_id": str(u.get("id") or ""),
        "display_name": u.get("name") or "",
        "bio": u.get("summary") or "",
        "avatar_url": u.get("profile_image") or "",
        "external_links": ext_links,
        "mentions": [],
        "metrics": {"joined_at": u.get("joined_at"), "articles_fetched": len(posts)},
        "posts": posts,
        "comments": [],
        "reposts": [],
        "availability": {"profile": "extracted", "posts": "extracted", "likes": "reactions_extracted", "comments": "counts_extracted", "stories": "unsupported_platform"},
    }


def extract_youtube_public(username: str) -> dict[str, Any]:
    """Extract public YouTube channel metadata and RSS video feed without API keys or auth bypass."""
    handle = username.lstrip("@")
    ch_url = f"https://www.youtube.com/@{quote(handle)}"
    try:
        st, _, body = safe_http_get(ch_url, BROWSER_UA, max_redirects=2, max_bytes=1_500_000)
        if st == 404:
            return {"platform": "YouTube", "status": "not_found", "url": ch_url}
        if st != 200:
            return {"platform": "YouTube", "status": "inconclusive", "http_status": st, "url": ch_url}
        text = body.decode("utf-8", errors="replace")
    except SafeFetchError as exc:
        return {"platform": "YouTube", "status": "inconclusive", "error": str(exc)[:140], "url": ch_url}

    cid_m = re.search(r'"externalId":"(UC[A-Za-z0-9_-]{20,26})"', text)
    channel_id = cid_m.group(1) if cid_m else ""
    og_title = _meta_content(text, "og:title")
    og_desc = _meta_content(text, "og:description")
    avatar = _meta_content(text, "og:image")
    posts: list[dict[str, Any]] = []
    if channel_id:
        try:
            fst, _, fbody = safe_http_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
            if fst == 200:
                root = ET.fromstring(fbody.decode("utf-8", errors="replace"))
                ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}
                for entry in root.findall("a:entry", ns)[:15]:
                    vid_id = (entry.findtext("yt:videoId", "", ns) or "").strip()
                    title = (entry.findtext("a:title", "", ns) or "").strip()
                    pub = (entry.findtext("a:published", "", ns) or "").strip()
                    thumb_el = entry.find(".//m:thumbnail", ns)
                    thumb = thumb_el.attrib.get("url", "") if thumb_el is not None else ""
                    posts.append(_make_post(
                        platform="YouTube",
                        post_id=vid_id,
                        url=f"https://www.youtube.com/watch?v={vid_id}" if vid_id else ch_url,
                        text=title,
                        created_at=pub,
                        post_type="video",
                        media_urls=[thumb],
                    ))
        except (SafeFetchError, ET.ParseError):
            pass

    _, mentions, urls = _extract_tags_mentions_urls(og_desc)
    return {
        "platform": "YouTube",
        "status": "found" if (og_title or channel_id) else "inconclusive",
        "url": ch_url,
        "handle": handle,
        "user_id": channel_id,
        "display_name": og_title,
        "bio": og_desc,
        "avatar_url": avatar,
        "external_links": urls,
        "mentions": mentions,
        "metrics": {"videos_in_feed": len(posts)},
        "posts": posts,
        "comments": [],
        "reposts": [],
        "availability": {"profile": "extracted", "posts": "rss_videos_extracted" if posts else "channel_only", "stories": "unsupported_platform"},
    }


def extract_github_activity_public(username: str) -> dict[str, Any]:
    """Extract GitHub public profile, activity events (stars/likes, forks/reposts, issue comments, commits)."""
    u_q = quote(username, safe="._-")
    hdrs = {"Accept": "application/vnd.github+json", "User-Agent": "ARGUS-OSINT"}
    try:
        st, _, body = safe_http_get(f"https://api.github.com/users/{u_q}", hdrs)
        if st == 404:
            return {"platform": "GitHub", "status": "not_found", "url": f"https://github.com/{u_q}"}
        if st != 200:
            return {"platform": "GitHub", "status": "inconclusive", "http_status": st, "url": f"https://github.com/{u_q}"}
        prof = json.loads(body.decode("utf-8", errors="replace"))
    except (SafeFetchError, json.JSONDecodeError) as exc:
        return {"platform": "GitHub", "status": "inconclusive", "error": str(exc)[:140], "url": f"https://github.com/{u_q}"}

    posts: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    reposts: list[dict[str, Any]] = []
    try:
        est, _, ebody = safe_http_get(f"https://api.github.com/users/{u_q}/events/public?per_page=15", hdrs)
        if est == 200:
            for ev in json.loads(ebody.decode("utf-8", errors="replace"))[:15]:
                etype = str(ev.get("type") or "")
                repo = ((ev.get("repo") or {}).get("name") or "")
                payload = ev.get("payload") or {}
                ts = str(ev.get("created_at") or "")
                ev_url = f"https://github.com/{repo}" if repo else f"https://github.com/{u_q}"
                if etype == "PushEvent":
                    commits = payload.get("commits") or []
                    msg = " | ".join(str(c.get("message") or "").splitlines()[0] for c in commits[:3])
                    posts.append(_make_post(platform="GitHub", post_id=str(ev.get("id") or ""), url=ev_url, text=f"Push to {repo}: {msg}", created_at=ts, post_type="commit_push"))
                elif etype in ("IssueCommentEvent", "CommitCommentEvent", "PullRequestReviewCommentEvent"):
                    c_body = str(((payload.get("comment") or {}).get("body") or ""))[:300]
                    comments.append(_make_post(platform="GitHub", post_id=str(ev.get("id") or ""), url=str(((payload.get("comment") or {}).get("html_url")) or ev_url), text=f"Comment on {repo}: {c_body}", created_at=ts, post_type="comment"))
                elif etype in ("ForkEvent", "WatchEvent"):
                    act_label = "Forked" if etype == "ForkEvent" else "Starred (liked)"
                    reposts.append(_make_post(platform="GitHub", post_id=str(ev.get("id") or ""), url=ev_url, text=f"{act_label} {repo}", created_at=ts, post_type="fork_or_star"))
    except (SafeFetchError, json.JSONDecodeError):
        pass

    ext = [str(prof["blog"])] if prof.get("blog") else []
    if prof.get("twitter_username"):
        ext.append(f"https://x.com/{prof['twitter_username'].lstrip('@')}")
    return {
        "platform": "GitHub",
        "status": "found",
        "url": prof.get("html_url") or f"https://github.com/{u_q}",
        "handle": prof.get("login") or username,
        "user_id": str(prof.get("id") or ""),
        "display_name": prof.get("name") or "",
        "bio": prof.get("bio") or "",
        "avatar_url": prof.get("avatar_url") or "",
        "external_links": ext,
        "mentions": [],
        "metrics": {"followers": prof.get("followers"), "following": prof.get("following"), "public_repos": prof.get("public_repos"), "public_gists": prof.get("public_gists")},
        "posts": posts,
        "comments": comments,
        "reposts": reposts,
        "availability": {"profile": "extracted", "posts": "public_events_extracted", "likes": "starred_events_extracted", "comments": "extracted", "reposts": "fork_events_extracted"},
    }


def extract_rss_og_platform(platform: str, profile_url: str, *, rss_url: str = "") -> dict[str, Any]:
    """Uniform extractor for OpenGraph + JSON-LD + optional RSS/Atom feeds across public platforms."""
    out: dict[str, Any] = {
        "platform": platform,
        "status": "inconclusive",
        "url": profile_url,
        "display_name": "",
        "bio": "",
        "avatar_url": "",
        "external_links": [],
        "mentions": [],
        "posts": [],
        "comments": [],
        "reposts": [],
        "availability": {"profile": "public_metadata", "posts": "rss_if_available"},
    }
    try:
        st, _, body = safe_http_get(profile_url, BROWSER_UA, max_redirects=2, max_bytes=1_000_000)
        if st == 404:
            return {"platform": platform, "status": "not_found", "url": profile_url}
        if st == 200:
            text = body.decode("utf-8", errors="replace")
            og_t = _meta_content(text, "og:title")
            og_d = _meta_content(text, "og:description") or _meta_content(text, "description")
            og_i = _meta_content(text, "og:image")
            if og_t or og_d:
                out["status"] = "found"
                out["display_name"] = og_t
                out["bio"] = og_d
                out["avatar_url"] = og_i
                _, mentions, urls = _extract_tags_mentions_urls(og_d)
                out["mentions"] = mentions
                out["external_links"] = urls
    except SafeFetchError:
        pass

    if rss_url:
        try:
            fst, _, fbody = safe_http_get(rss_url, max_redirects=2, max_bytes=800_000)
            if fst == 200:
                root = ET.fromstring(fbody.decode("utf-8", errors="replace"))
                for idx, item in enumerate(root.findall(".//item")[:10]):
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or profile_url).strip()
                    pub = (item.findtext("pubDate") or "").strip()
                    desc = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or "")).strip()[:300]
                    out["posts"].append(_make_post(
                        platform=platform,
                        post_id=f"{platform}-{idx}",
                        url=link,
                        text=f"{title}\n{desc}".strip(),
                        created_at=pub,
                        post_type="post",
                    ))
                if out["posts"]:
                    out["status"] = "found"
        except (SafeFetchError, ET.ParseError):
            pass
    return out


class SocialDeepExtractorCollector(Collector):
    module_id = "social.deep_extract"
    name = "Deep Social Post, Engagement & Activity Extractor"
    description = (
        "Extracts maximum publicly available profile stats, recent posts, captions, likes/reactions, "
        "comments, shares, reposts, hashtags, @mentions, external bio links, and transparency flags across "
        "TikTok, Instagram, Bluesky, Reddit, Mastodon, YouTube, Dev.to, GitHub, Medium, Threads, Substack, "
        "HuggingFace, Twitch, and more without bypassing logins or CAPTCHAs."
    )
    supported_types = ("username", "url")
    reliability = 0.87
    rate_limit_rpm = 20
    source_url = "https://public.api.bsky.app/"
    data_freshness = "real-time"

    def _emit_profile_data(self, target: str, data: dict[str, Any], result: CollectionResult) -> None:
        if data.get("status") not in ("found", "partial"):
            return
        platform = str(data.get("platform") or "Social")
        prof_url = str(data.get("url") or "")
        handle = str(data.get("handle") or target)
        if prof_url:
            result.entities.append(entity("social_profile", prof_url, f"{platform} (@{handle})", {
                "platform": platform,
                "handle": handle,
                "display_name": data.get("display_name"),
                "metrics": data.get("metrics"),
                "posts_extracted": len(data.get("posts") or []),
                "comments_extracted": len(data.get("comments") or []),
                "reposts_extracted": len(data.get("reposts") or []),
                "availability": data.get("availability"),
                "avatar_url": data.get("avatar_url"),
            }, 0.88))
            result.relationships.append({
                "source": target,
                "target": prof_url,
                "type": "has_account_on",
                "explanation": f"Deep extractor observed public {platform} profile metadata for '@{handle}'.",
                "confidence": 0.88,
            })

        src_node = prof_url or target
        if data.get("display_name"):
            dname = str(data["display_name"]).strip()
            if len(dname) >= 2 and dname.lower() != handle.lower():
                result.entities.append(entity("person", dname, f"{dname} ({platform})", {"platform": platform}, 0.78))
                result.relationships.append({"source": src_node, "target": dname, "type": "possible_name", "explanation": f"{platform} public profile displays name '{dname}'.", "confidence": 0.78})
        if data.get("avatar_url") and str(data["avatar_url"]).startswith("http"):
            av = str(data["avatar_url"])
            result.entities.append(entity("image", av, f"{platform} avatar", {"image_url": av, "platform": platform}, 0.84))
            result.relationships.append({"source": src_node, "target": av, "type": "uses_avatar", "explanation": f"Public {platform} avatar image URL.", "confidence": 0.84})

        for ext in (data.get("external_links") or [])[:6]:
            if ext.startswith(("http://", "https://")):
                result.entities.append(entity("url", ext, f"Bio link ({platform})", {"platform": platform}, 0.85))
                result.relationships.append({"source": src_node, "target": ext, "type": "external_link", "explanation": f"Public {platform} bio/profile links to this URL.", "confidence": 0.85})
                host = (urlsplit(ext).hostname or "").lower().removeprefix("www.")
                if host and "." in host:
                    result.entities.append(entity("domain", host, host, {"source": platform}, 0.82))
                    result.relationships.append({"source": ext, "target": host, "type": "resolves_to_domain", "explanation": "Hostname extracted from bio link.", "confidence": 0.82})

        all_posts = list(data.get("posts") or []) + list(data.get("reposts") or []) + list(data.get("comments") or [])
        mentioned_handles: set[str] = set(data.get("mentions") or [])
        for p in all_posts[:12]:
            p_url = str(p.get("url") or "")
            if p_url.startswith(("http://", "https://")) and p_url != prof_url:
                label = f"{platform} {p.get('type', 'post')}: {(p.get('text') or p.get('id'))[:64]}"
                result.entities.append(entity("url", p_url, label, {
                    "platform": platform,
                    "post_type": p.get("type"),
                    "likes": p.get("likes"),
                    "comments": p.get("comments"),
                    "shares": p.get("shares"),
                    "reposts": p.get("reposts"),
                    "views": p.get("views"),
                    "created_at": p.get("created_at"),
                    "hashtags": p.get("hashtags"),
                }, 0.85))
                rel_t = "reposted" if p.get("type") == "repost" else ("commented_on" if p.get("type") == "comment" else "publishes_post")
                result.relationships.append({
                    "source": src_node,
                    "target": p_url,
                    "type": rel_t,
                    "explanation": f"Extracted public {platform} {p.get('type', 'post')} (likes={p.get('likes')}, comments={p.get('comments')}, shares={p.get('shares')}, reposts={p.get('reposts')}).",
                    "confidence": 0.85,
                })
            for mh in (p.get("mentions") or []):
                mentioned_handles.add(mh)

        for mh in sorted(mentioned_handles)[:8]:
            if mh.lower() != handle.lower():
                result.entities.append(entity("username", mh, f"@{mh} (mentioned on {platform})", {"source": platform}, 0.72))
                result.relationships.append({"source": src_node, "target": mh, "type": "mentions_handle", "explanation": f"Bio or public post on {platform} mentions @{mh}.", "confidence": 0.72})

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        clean = target.strip()
        reports: list[dict[str, Any]] = []

        if clean.lower().startswith(("http://", "https://")):
            host = (urlsplit(clean).hostname or "").lower()
            path = (urlsplit(clean).path or "").strip("/")
            slug = path.split("/")[0].lstrip("@") if path else ""
            if "tiktok.com" in host:
                reports.append(extract_tiktok_public(clean, slug))
            elif "instagram.com" in host:
                reports.append(extract_instagram_public(clean, slug))
            elif "bsky.app" in host:
                reports.append(extract_bluesky_public(path.replace("profile/", "").split("/")[0]))
            elif "reddit.com" in host:
                u = path.split("user/")[-1].split("/")[0] if "user/" in path else slug
                reports.append(extract_reddit_public(u))
            elif "mastodon.social" in host:
                reports.append(extract_mastodon_public(slug))
            elif "youtube.com" in host:
                reports.append(extract_youtube_public(slug))
            elif "dev.to" in host:
                reports.append(extract_devto_public(slug))
            elif "github.com" in host:
                reports.append(extract_github_activity_public(slug))
            else:
                reports.append(extract_rss_og_platform(host or "Web Profile", clean))
        else:
            u = clean.lstrip("@")
            u_q = quote(u, safe="._-")
            tasks = [
                lambda: extract_tiktok_public(f"https://www.tiktok.com/@{u_q}", u),
                lambda: extract_instagram_public(f"https://www.instagram.com/{u_q}/", u),
                lambda: extract_bluesky_public(u),
                lambda: extract_reddit_public(u),
                lambda: extract_mastodon_public(u),
                lambda: extract_youtube_public(u),
                lambda: extract_devto_public(u),
                lambda: extract_github_activity_public(u),
                lambda: extract_rss_og_platform("Medium", f"https://medium.com/@{u_q}", rss_url=f"https://medium.com/feed/@{u_q}"),
                lambda: extract_rss_og_platform("Substack", f"https://{u_q}.substack.com/", rss_url=f"https://{u_q}.substack.com/feed"),
                lambda: extract_rss_og_platform("Threads", f"https://www.threads.net/@{u_q}"),
                lambda: extract_rss_og_platform("Twitch", f"https://www.twitch.tv/{u_q}"),
                lambda: extract_rss_og_platform("HuggingFace", f"https://huggingface.co/{u_q}"),
                lambda: extract_rss_og_platform("SoundCloud", f"https://soundcloud.com/{u_q}"),
                lambda: extract_rss_og_platform("Tumblr", f"https://{u_q}.tumblr.com/", rss_url=f"https://{u_q}.tumblr.com/rss"),
            ]
            with ThreadPoolExecutor(max_workers=8) as pool:
                for fut in as_completed([pool.submit(fn) for fn in tasks]):
                    try:
                        reports.append(fut.result())
                    except Exception as exc:
                        reports.append({"platform": "Unknown", "status": "inconclusive", "error": str(exc)[:100]})

        reports.sort(key=lambda r: (r.get("status") != "found", r.get("platform", "")))
        extracted_platforms = [r for r in reports if r.get("status") in ("found", "partial")]
        gated_or_blocked = [r for r in reports if r.get("status") in ("auth_gated", "anti_bot_blocked")]
        total_posts = sum(len(r.get("posts") or []) for r in reports)
        total_comments = sum(len(r.get("comments") or []) for r in reports)
        total_reposts = sum(len(r.get("reposts") or []) for r in reports)

        for r in reports:
            self._emit_profile_data(clean, r, result)

        result.evidence.append(evidence(
            self.module_id,
            "Deep Social Activity & Engagement Extractor",
            reports[0].get("url", "https://bsky.app/") if reports else "https://bsky.app/",
            {
                "target": clean,
                "platforms_checked": len(reports),
                "platforms_extracted": len(extracted_platforms),
                "total_posts_extracted": total_posts,
                "total_comments_extracted": total_comments,
                "total_reposts_extracted": total_reposts,
                "auth_or_bot_gated": [{"platform": r["platform"], "status": r["status"], "note": r.get("note", "")} for r in gated_or_blocked],
                "profiles": reports,
            },
            0.88,
            "directly_observed",
        ))
        if not extracted_platforms and not gated_or_blocked:
            result.warnings.append(f"No public social activity profiles extracted for '{clean}'.")
        return result
