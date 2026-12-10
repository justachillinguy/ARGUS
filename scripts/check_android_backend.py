"""Host smoke test for the exact Python entry point Android invokes."""
import json
from pathlib import Path
import tempfile
import urllib.error
import urllib.request

from android_entry import start, stop


def main():
    with tempfile.TemporaryDirectory(prefix="argus-local-smoke-") as directory:
        local = json.loads(start(directory))
        assert json.loads(start(directory)) == local, "Repeated start spawned a different listener"

        def request(path, payload=None, *, status=200, token=None, key=True, extra=None, method=None):
            data = json.dumps(payload).encode() if payload is not None else None
            headers = {"Content-Type": "application/json"}
            if key:
                headers["X-Argus-Local-Key"] = local["accessKey"]
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if extra:
                headers.update(extra)
            req = urllib.request.Request(local["baseUrl"] + path, data=data, headers=headers, method=method)
            try:
                reply = urllib.request.urlopen(req, timeout=5)
            except urllib.error.HTTPError as error:
                reply = error
            with reply:
                raw = reply.read()
                assert reply.status == status, (path, reply.status, raw)
                return json.loads(raw) if raw and "application/json" in reply.headers.get("content-type", "") else raw

        request("/api/health", status=403, key=False)
        request("/api/health", status=403, extra={"X-Argus-Local-Key": "wrong"})
        assert request("/api/health")["version"] == (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
        request("/api/v1/auth/status", key=False, method="OPTIONS", extra={
            "Origin": "https://localhost",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-argus-local-key",
        })
        guest = request("/api/v1/auth/guest", {"client_type": "android"}, status=200)
        guest_token = guest["access_token"]
        request("/api/v1/runtime/capabilities", status=401)
        caps = request("/api/v1/runtime/capabilities", token=guest_token)["capabilities"]
        assert caps["domain_dns"]["status"] == "available"
        assert caps["investigation_execution"]["status"] == "unsupported_platform"
        # Test route/auth wiring without making real provider calls.
        from app.services import android_runtime
        from unittest.mock import patch
        with patch.object(android_runtime, "_query", return_value=[]):
            dns = request("/api/v1/runtime/dns-lookup", {"domain": "example.com"}, token=guest_token)
        assert dns["domain"] == "example.com" and dns["records"] == [] and dns["errors"] == {}

        inv = request("/api/v1/investigations", {
            "title": "Offline sample", "target_type": "domain", "target": "example.com",
        }, status=201, token=guest_token)
        request(f"/api/v1/investigations/{inv['id']}/run", {}, status=404, token=guest_token)
        case_path = f"/api/v1/runtime/domain-cases/{inv['id']}/run"
        request(case_path, {"authorized": False}, status=403, token=guest_token)
        with patch.object(android_runtime, "_query", side_effect=lambda domain, kind: [
            {"type": "A", "value": "93.184.216.34"}
        ] if kind == "A" else []):
            snapshot = request(case_path, {"authorized": True}, token=guest_token)
        assert snapshot["status"] == "completed" and snapshot["evidence_id"] > 0

        credentials = {"email": "offline@example.com", "password": "OfflinePass123!", "client_type": "android"}
        owner = request("/api/v1/auth/guest/convert", {
            **credentials, "mode": "register", "display_name": "Offline sample",
        }, token=guest_token)
        assert not owner["user"]["is_guest"]
        request("/api/v1/auth/me", status=401, token=guest_token)
        logged_in = request("/api/v1/auth/login", credentials)
        detail = request(f"/api/v1/investigations/{inv['id']}", token=logged_in["access_token"])
        assert detail["investigation"]["title"] == "Offline sample"
        assert (Path(directory) / "argus.db").is_file()
        previous = local
        stop()
        local = json.loads(start(directory))
        assert previous["accessKey"] != local["accessKey"]
        request("/api/health", status=403, extra={"X-Argus-Local-Key": previous["accessKey"]})
        refreshed = request("/api/v1/auth/refresh", {
            "refresh_token": logged_in["refresh_token"], "client_type": "android",
        })
        persisted = request(f"/api/v1/investigations/{inv['id']}", token=refreshed["access_token"])
        assert persisted["investigation"]["title"] == "Offline sample"
        assert persisted["investigation"]["status"] == "completed"
        assert any(row["id"] == snapshot["evidence_id"] for row in persisted["evidence"])
        stop()
    print("Embedded entry point: readiness, app-only authorization, guest transfer, login and local persistence passed.")


if __name__ == "__main__":
    main()
