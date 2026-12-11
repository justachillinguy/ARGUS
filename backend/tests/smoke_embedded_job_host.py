"""Run with PYTHONPATH=backend python backend/tests/smoke_embedded_job_host.py.

Exercises the real embedded entry point, HTTP/auth, SQLite, worker and export.
Public provider calls use deterministic fixtures. This is not a native APK test.
"""
from tempfile import TemporaryDirectory
import json
from time import monotonic, sleep

import requests

import android_entry

session = requests.Session()
session.trust_env = False

with TemporaryDirectory() as workspace:
    start = json.loads(android_entry.start(workspace))
    assert start["baseUrl"].startswith("http://127.0.0.1:")
    headers = {"X-Argus-Local-Key": start["accessKey"]}
    base = start["baseUrl"]

    def call(method, endpoint, expected=200, **kwargs):
        response = session.request(method, base + "/api/v1/" + endpoint, headers=headers, timeout=5, **kwargs)
        assert response.status_code == expected, (endpoint, response.status_code)
        return response.json()

    def fixture_dns(domain, record_type):
        assert domain == "example.com"
        return [{"type": "A", "value": "93.184.216.34"}] if record_type == "A" else []

    def settle(path):
        deadline = monotonic() + 6
        while monotonic() < deadline:
            result = call("GET", path)
            if result["status"] in {"completed", "failed", "cancelled", "partially_completed"}:
                return result
            sleep(0.08)
        raise AssertionError("Queue did not reach a terminal state.")

    try:
        from app.services import android_runtime

        android_runtime._query = fixture_dns
        def fixture_source(endpoint, params, accept, **kwargs):
            if endpoint == "https://digitalassetlinks.googleapis.com/v1/statements:list":
                assert params["source.web.site"] == "https://example.com"
                return {"maxAge": "600s"}
            if endpoint == "https://rdap.verisign.com/com/v1/domain/example.com":
                return {"objectClassName": "domain", "ldhName": "EXAMPLE.COM"}
            if endpoint == "https://api.xposedornot.com/v1/breaches":
                assert params == {"domain": "example.com"}
                return {"exposedBreaches": []}
            assert endpoint == "https://archive.org/wayback/available"
            return {"url": "https://example.com/", "archived_snapshots": {}}
        android_runtime._provider_json = fixture_source
        assert session.get(base + "/api/health", timeout=5).status_code == 403
        assert session.get(base + "/api/health", headers=headers, timeout=5).status_code == 200
        guest = call("POST", "auth/guest", json={"client_type": "android"})
        headers["Authorization"] = "Bearer " + guest["access_token"]
        worker = call("GET", "runtime/worker")
        assert worker["worker"] == worker["database"] == "ready"
        case = call("POST", "investigations", 201, json={"target_type": "domain", "target": "example.com", "title": "Public DNS fixture"})
        case_id = case["id"]
        path = f"runtime/cases/{case_id}/job"
        assert call("GET", path)["status"] == "created"
        assert call("POST", path, 202, json={"include_public_sources": True})["status"] == "queued"
        job = settle(path)
        assert job["status"] == "completed" and job["saved_steps"] == 6, job
        saved = call("GET", f"investigations/{case_id}")
        assert {e["module_id"] for e in saved["evidence"]} == {"local.case_review", "local.domain_dns", "local.homepage_archive", "local.domain_rdap", "local.asset_links", "local.service_breach_history"}
        assert any(edge["type"] == "resolves_to" for edge in saved["relationships"])
        # Test the shared desktop evidence panel's API without allowing
        # network enrichment or any external model to see the case text.
        from app.services import intelligence_engine
        def forbid_url(*args, **kwargs):
            raise AssertionError("Embedded evidence intake must not request source URLs.")
        intelligence_engine.safely_enrich_url_reference = forbid_url
        import_text = '{"name":"Example public fixture","url":"https://example.test/record","note":"cHVibGljIGZpeHR1cmU="}'
        preview = call("POST", "intelligence/analyze", json={"content": import_text, "content_format": "json"})
        assert preview["content_format"] == "json"
        call("POST", "intelligence/ingest", 422, json={"raw_content": import_text})
        rec = call("POST", "intelligence/ingest", 201, json={"investigation_id": case_id, "raw_content": import_text})
        record_id = rec["id"]
        assert call("GET", f"intelligence/{record_id}")["id"] == record_id
        blocked = call("POST", "intelligence/correlate", 422, json={
            "investigation_id": case_id, "record_ids": [record_id], "enrich_urls": True,
        })
        assert "does not fetch" in blocked["detail"]
        call("POST", "intelligence/correlate", json={"investigation_id": case_id, "record_ids": [record_id]})
        assert call("GET", f"intelligence/{record_id}/relationships") is not None
        exported = call("GET", f"investigations/{case_id}/export")
    finally:
        android_entry.stop()

    try:
        start = json.loads(android_entry.start(workspace))
        base = start["baseUrl"]
        headers = {"X-Argus-Local-Key": start["accessKey"]}
        refreshed = call("POST", "auth/refresh", json={"refresh_token": guest["refresh_token"], "client_type": "android"})
        headers["Authorization"] = "Bearer " + refreshed["access_token"]
        assert call("GET", path)["status"] == "completed"
        assert len(call("GET", f"investigations/{case_id}")["evidence"]) >= 5
        assert call("GET", f"intelligence/{record_id}")["id"] == record_id
        second = call("POST", "auth/guest", json={"client_type": "android"})
        headers["Authorization"] = "Bearer " + second["access_token"]
        call("GET", path, 404)
        call("GET", f"intelligence/{record_id}", 404)
        imported = call("POST", "investigations/import", 201, json=exported)
        assert imported
    finally:
        android_entry.stop()
session.close()
print("Host standalone smoke: guest login, fixture collection, graph, desktop evidence intake, restart, isolation, export/import passed")
