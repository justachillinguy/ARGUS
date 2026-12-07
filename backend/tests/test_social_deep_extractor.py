"""Tests for SocialDeepExtractorCollector across TikTok, Instagram, Bluesky, Reddit, Mastodon, YouTube, Dev.to, GitHub & RSS."""
from __future__ import annotations

import json

import app.collectors.social_extractors as sx
from app.collectors.registry import COLLECTORS
from app.collectors.social_extractors import (
    SocialDeepExtractorCollector,
    parse_instagram_html,
    parse_tiktok_html,
)


def test_parse_tiktok_and_instagram_payloads():
    tiktok_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.user-detail": {
                "userInfo": {
                    "user": {
                        "id": "7001",
                        "uniqueId": "ada_dev",
                        "nickname": "Ada Dev",
                        "signature": "Building tools https://ada.example.org @partner_lab",
                        "verified": True,
                        "privateAccount": False,
                        "avatarLarger": "https://cdn.tiktok.example.org/ada.jpg",
                    },
                    "stats": {
                        "followerCount": 12400,
                        "followingCount": 85,
                        "heartCount": 95000,
                        "videoCount": 14,
                    },
                },
                "itemList": [
                    {
                        "id": "7399112233",
                        "desc": "OSINT automation demo #argus #osint @coauthor",
                        "createTime": 1730000000,
                        "stats": {
                            "diggCount": 4200,
                            "commentCount": 135,
                            "shareCount": 89,
                            "playCount": 51000,
                            "collectCount": 310,
                        },
                        "video": {"cover": "https://cdn.tiktok.example.org/v1.jpg"},
                    }
                ],
            }
        }
    }
    tk_html = f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(tiktok_json)}</script>'
    tk = parse_tiktok_html("ada_dev", tk_html, "https://www.tiktok.com/@ada_dev")
    assert tk["status"] == "found"
    assert tk["metrics"]["followers"] == 12400
    assert tk["metrics"]["total_likes"] == 95000
    assert len(tk["posts"]) == 1
    assert tk["posts"][0]["likes"] == 4200
    assert tk["posts"][0]["comments"] == 135
    assert tk["posts"][0]["shares"] == 89
    assert tk["posts"][0]["views"] == 51000
    assert "osint" in tk["posts"][0]["hashtags"]
    assert "coauthor" in tk["posts"][0]["mentions"]
    assert tk["availability"]["stories"] == "auth_required"

    ig_edges = [
        {
            "node": {
                "id": "ig1",
                "shortcode": "Cx99AbCd",
                "is_video": False,
                "taken_at_timestamp": 1730100000,
                "display_url": "https://cdn.ig.example.org/p1.jpg",
                "edge_liked_by": {"count": 512},
                "edge_media_to_comment": {"count": 28},
                "edge_media_to_caption": {"edges": [{"node": {"text": "Launch post #security @teamlead"}}]},
            }
        }
    ]
    ig_html = (
        '<html><head>'
        '<meta property="og:title" content="Ada Dev (@ada_dev) • Instagram photos and videos">'
        '<meta property="og:description" content="5,200 Followers, 120 Following, 45 Posts - Ada bio https://ada.example.org">'
        '<meta property="og:image" content="https://cdn.ig.example.org/avatar.jpg">'
        f'</head><body>"edge_owner_to_timeline_media":{{"count":45,"page_info":{{}},"edges":{json.dumps(ig_edges)}}}</body></html>'
    )
    ig = parse_instagram_html("ada_dev", ig_html, "https://www.instagram.com/ada_dev/")
    assert ig["status"] == "found"
    assert ig["metrics"]["followers"] == 5200
    assert ig["metrics"]["posts_count"] == 45
    assert len(ig["posts"]) == 1
    assert ig["posts"][0]["likes"] == 512
    assert ig["posts"][0]["comments"] == 28
    assert "teamlead" in ig["posts"][0]["mentions"]

    blocked = parse_tiktok_html("ada_dev", "<html><body>tiktok-verify captcha challenge</body></html>", "https://www.tiktok.com/@ada_dev")
    assert blocked["status"] == "anti_bot_blocked"


def test_social_deep_extractor_collector_multiplatform(monkeypatch):
    def fake_get(url: str, *args, **kwargs):
        if "app.bsky.actor.getProfile" in url:
            return 200, {}, json.dumps({
                "did": "did:plc:ada123",
                "handle": "ada.bsky.social",
                "displayName": "Ada Bluesky",
                "description": "Researcher https://ada.example.org",
                "followersCount": 340,
                "followsCount": 90,
                "postsCount": 42,
            }).encode()
        if "app.bsky.feed.getAuthorFeed" in url:
            return 200, {}, json.dumps({
                "feed": [
                    {
                        "post": {
                            "uri": "at://did:plc:ada123/app.bsky.feed.post/p1",
                            "author": {"handle": "ada.bsky.social"},
                            "record": {"text": "Hello #bluesky @friend", "createdAt": "2026-11-01T12:00:00Z"},
                            "likeCount": 19,
                            "replyCount": 4,
                            "repostCount": 6,
                            "quoteCount": 2,
                        }
                    },
                    {
                        "reason": {"$type": "app.bsky.feed.defs#reasonRepost"},
                        "post": {
                            "uri": "at://did:plc:other/app.bsky.feed.post/rp1",
                            "author": {"handle": "other.bsky.social"},
                            "record": {"text": "Shared insight", "createdAt": "2026-11-02T09:00:00Z"},
                            "likeCount": 100,
                            "repostCount": 30,
                        },
                    },
                ]
            }).encode()
        if "reddit.com/user/" in url and "about.json" in url:
            return 200, {}, json.dumps({
                "data": {"name": "ada", "id": "u1", "link_karma": 500, "comment_karma": 1200, "total_karma": 1700}
            }).encode()
        if "reddit.com/user/" in url and "comments.json" in url:
            return 200, {}, json.dumps({
                "data": {"children": [{"data": {"id": "c1", "subreddit": "netsec", "body": "Helpful breakdown", "ups": 44, "permalink": "/r/netsec/comments/x/y/c1"}}]}
            }).encode()
        if "dev.to/api/users/by_username" in url:
            return 200, {}, json.dumps({"id": 7, "username": "ada", "name": "Ada Coder", "website_url": "https://ada.example.org"}).encode()
        if "dev.to/api/articles" in url:
            return 200, {}, json.dumps([
                {"id": 99, "title": "Deep Extraction", "description": "Notes", "url": "https://dev.to/ada/deep", "public_reactions_count": 77, "comments_count": 12, "tag_list": ["osint"]}
            ]).encode()
        return 404, {}, b""

    monkeypatch.setattr(sx, "safe_http_get", fake_get)
    assert "social.deep_extract" in COLLECTORS
    res = SocialDeepExtractorCollector().collect("ada")
    ev = res.evidence[0]["normalized"]
    assert ev["total_posts_extracted"] >= 2
    assert ev["total_comments_extracted"] >= 1
    assert ev["total_reposts_extracted"] >= 1
    rel_types = {r["type"] for r in res.relationships}
    assert {"publishes_post", "reposted", "commented_on", "external_link", "mentions_handle"} <= rel_types
