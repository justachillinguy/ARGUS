"""Android public catalog adapter contracts, using no external network."""
from app.services import android_public_adapters as adapters
from app.services import android_runtime as runtime


def test_android_catalog_uses_only_exact_public_domain(monkeypatch):
    def fixture(endpoint, params, *_a, **_kw):
        assert endpoint == "https://api.xposedornot.com/v1/breaches"
        assert params == {"domain": "example.com"}
        return {"exposedBreaches": [
            {"breachID": "Fixture", "domain": "example.com", "exposedData": ["Email addresses"]},
        ]}
    monkeypatch.setattr(runtime, "_provider_json", fixture)
    _, _, facts, partial = adapters.collect("service_breach_history", "example.com")
    assert not partial and facts["Reported records"] == 1
    assert "no individual account" in facts["Scope"]
