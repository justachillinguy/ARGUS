"""Tests for Important Apps catalog, Google Play Games ecosystem, Deep GitHub collector, and ARGUS AI Mode."""
from __future__ import annotations

import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.collectors import github_osint as gh_mod
from app.collectors import google_osint as google_mod
from app.collectors.apps_catalog import IMPORTANT_APPS, search_important_apps
from app.core.database import Base, get_db
from app.main import app
from app.mcp_server import handle_tool_call


def _setup_test_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def override_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    return engine, TestingSession


def test_important_apps_catalog_and_collectors(monkeypatch):
    assert len(IMPORTANT_APPS) >= 90
    pg = search_important_apps("google play games")
    assert pg and pg[0]["name"] == "Google Play Games" and pg[0]["is_game"] is True
    gh = search_important_apps("github")
    assert gh and gh[0]["name"] == "GitHub" and gh[0]["supports_email_check"] is True

    def fake_gh_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "api.github.com/users/octo/social_accounts" in url:
            return 200, {}, json.dumps([{"provider": "mastodon", "url": "https://mastodon.social/@octo"}]).encode()
        if "api.github.com/users/octo/orgs" in url:
            return 200, {}, json.dumps([{"login": "argus-sec"}]).encode()
        if "api.github.com/users/octo/repos" in url:
            return 200, {}, json.dumps([{"full_name": "octo/argus", "html_url": "https://github.com/octo/argus", "homepage": "https://argus.example.org"}]).encode()
        if "api.github.com/users/octo/events/public" in url:
            return 200, {}, json.dumps([{"payload": {"commits": [{"author": {"name": "Octo Real", "email": "octo.real@example.org"}}]}}]).encode()
        if "api.github.com/users/octo" in url:
            return 200, {}, json.dumps({"login": "octo", "name": "Octo Real", "avatar_url": "https://avatars.githubusercontent.com/u/1", "public_repos": 5}).encode()
        if url.endswith("/octo.keys"):
            return 200, {}, b"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey octo@laptop\n"
        if url.endswith("/octo.gpg"):
            return 200, {}, b"-----BEGIN PGP PUBLIC KEY BLOCK-----\nOcto Real <octo.gpg@example.org>\n-----END PGP PUBLIC KEY BLOCK-----\n"
        return 404, {}, b""

    monkeypatch.setattr(gh_mod, "safe_http_get", fake_gh_get)
    gh_res = gh_mod.GitHubDeepCollector().collect("octo")
    vals = {(e["entity_type"], e["value"]) for e in gh_res.entities}
    assert ("social_profile", "https://github.com/octo") in vals
    assert ("social_profile", "https://mastodon.social/@octo") in vals
    assert ("organization", "argus-sec") in vals
    assert ("email", "octo.real@example.org") in vals
    assert ("email", "octo.gpg@example.org") in vals
    assert ("domain", "argus.example.org") in vals
    assert gh_res.evidence and gh_res.evidence[0]["normalized"]["ssh_keys_count"] == 1

    def fake_google_get(url, headers=None, max_redirects=0, max_bytes=None):
        if "youtube.com/@gamer1" in url:
            return 200, {}, b'<meta property="og:title" content="GamerOne Channel"><meta property="og:image" content="https://yt3.ggpht.com/av.jpg">'
        if "play.google.com/store/search" in url:
            return 200, {}, b'<a href="/store/apps/details?id=com.supercell.clashroyale">Clash Royale</a>'
        return 404, {}, b""

    monkeypatch.setattr(google_mod, "safe_http_get", fake_google_get)
    g_res = google_mod.GoogleEcosystemCollector().collect("gamer1@gmail.com")
    g_vals = {(e["entity_type"], e["value"]) for e in g_res.entities}
    assert ("app", "Google Play Games") in g_vals
    assert ("social_profile", "https://www.youtube.com/@gamer1") in g_vals
    assert any(t == "app" and "Clash Royale" in v for t, v in g_vals)
    candidate = next(e for e in g_res.entities if e["entity_type"] == "app" and "Clash Royale" in e["value"])
    assert candidate["data"]["match_type"] == "public_search_result"
    assert candidate["data"]["confidence"] == 0.35
    assert any(r["type"] == "returned_by_public_search" for r in g_res.relationships)
    assert not any(r["type"] == "associated_app" for r in g_res.relationships)


def test_argus_ai_mode_policies_prompts_and_mcp(monkeypatch):
    engine, _ = _setup_test_db()
    try:
        with TestClient(app) as client:
            reg = client.post("/api/v1/auth/register", json={
                "email": "aiowner@example.com",
                "password": "CorrectHorse2026",
                "display_name": "AI Owner",
            })
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # 1. Important apps API
            imp_resp = client.get("/api/v1/apps/important?q=github", headers=headers)
            assert imp_resp.status_code == 200
            assert any(i["name"] == "GitHub" for i in imp_resp.json()["items"])

            # 2. Create investigation in Full AI Mode (ai_only)
            inv = client.post("/api/v1/investigations", headers=headers, json={
                "title": "AI Mode Target",
                "target_type": "email",
                "target": "gamer@gmail.com",
                "authorization_confirmed": True,
                "ai_mode": "ai_only",
            }).json()
            inv_id = inv["id"]
            assert inv["ai_mode"] == "ai_only"

            # Direct /analyst LLM endpoint is blocked in ai_only mode
            blocked_analyst = client.post(f"/api/v1/investigations/{inv_id}/analyst", headers=headers, json={"question": "Summarize"})
            assert blocked_analyst.status_code == 400

            # Build task-specific prompts (including custom Google Play Games prompt)
            built_all = client.post(f"/api/v1/investigations/{inv_id}/ai-mode/prompts", headers=headers, json={})
            assert built_all.status_code == 200
            tasks = built_all.json()["tasks"]
            assert any(t["task_key"] == "google_play_games_and_apps" for t in tasks)

            built_custom = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/prompts",
                headers=headers,
                json={"target_app": "Google Play Games", "task_goal": "Audit Play Games and gaming accounts"},
            )
            assert built_custom.status_code == 200
            custom_task = built_custom.json()["tasks"][0]
            assert "Google Play Games" in custom_task["prompt_text"]
            assert "<UNTRUSTED_EVIDENCE_DATA>" in custom_task["prompt_text"]

            # Attempting via="endpoint" in ai_only mode MUST fail (endpoint only allowed in hybrid)
            ep_attempt = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/tasks/{custom_task['id']}/execute",
                headers=headers,
                json={"via": "endpoint"},
            )
            assert ep_attempt.status_code == 400

            # Submitting via="agent" with auto_apply=True in ai_only mode succeeds and applies safe actions
            agent_exec = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/tasks/{custom_task['id']}/execute",
                headers=headers,
                json={
                    "via": "agent",
                    "agent_name": "antigravity-agent",
                    "response_text": "Verified Gmail signal for Play Games; added analyst note.",
                    "proposed_actions": [{"action": "add_annotation", "note": "Agent verified Play Games correlation"}],
                    "auto_apply": True,
                },
            )
            assert agent_exec.status_code == 200
            assert agent_exec.json()["prompt"]["status"] == "completed"
            assert agent_exec.json()["applied_actions"][0]["status"] == "applied"

            # 3. Switch to Hybrid mode -> endpoint execution IS allowed when LLM configured
            sw_hybrid = client.patch(f"/api/v1/investigations/{inv_id}/ai-mode", headers=headers, json={"ai_mode": "hybrid"})
            assert sw_hybrid.status_code == 200 and sw_hybrid.json()["endpoint_allowed"] is True

            from app.services import ai_mode as ai_mode_svc
            monkeypatch.setattr(
                ai_mode_svc,
                "_call_configured_llm",
                lambda prompt: ('Hybrid endpoint assessment.\n```json\n{"proposed_actions":[{"action":"add_annotation","note":"Hybrid note"}]}\n```', "openai-compatible"),
            )
            p2 = tasks[0]["id"]
            hyb_exec = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/tasks/{p2}/execute",
                headers=headers,
                json={"via": "endpoint"},
            )
            assert hyb_exec.status_code == 200
            assert hyb_exec.json()["prompt"]["status"] == "awaiting_human"
            assert hyb_exec.json()["prompt"]["executed_by"] == "endpoint:openai-compatible"

            # Human approves the hybrid proposed action
            appr = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/tasks/{p2}/approve",
                headers=headers,
                json={"decision": "approved"},
            )
            assert appr.status_code == 200
            assert appr.json()["prompt"]["status"] == "completed"
            assert appr.json()["applied_actions"][0]["status"] == "applied"

            # 4. Switch to Manual mode -> endpoint is blocked again
            client.patch(f"/api/v1/investigations/{inv_id}/ai-mode", headers=headers, json={"ai_mode": "manual"})
            man_exec = client.post(
                f"/api/v1/investigations/{inv_id}/ai-mode/tasks/{p2}/execute",
                headers=headers,
                json={"via": "endpoint"},
            )
            assert man_exec.status_code == 400
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()
