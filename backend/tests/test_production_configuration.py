import pytest
from pydantic import ValidationError

from app.core.config import Settings


VALID_PRODUCTION = {
    "_env_file": None,
    "environment": "production",
    "secret_key": "a-unique-production-signing-secret-with-entropy",
    "trusted_hosts": "argus.example.org,api.argus.example.org",
    "cors_origins": "https://argus.example.org",
    "access_token_minutes": 60,
}


def test_production_configuration_accepts_explicit_secure_values():
    config = Settings(**VALID_PRODUCTION)
    assert config.trusted_host_list == ["argus.example.org", "api.argus.example.org"]
    assert config.cors_list == ["https://argus.example.org"]


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"secret_key": "change-this-before-production"}, "secret_key"),
        ({"secret_key": "too-short"}, "secret_key"),
        ({"secret_key": "REPLACE_ME_" + "x" * 48}, "secret_key"),
        ({"trusted_hosts": "*"}, "trusted_hosts"),
        ({"trusted_hosts": ""}, "trusted_hosts"),
        ({"cors_origins": "http://argus.example.org"}, "CORS"),
        ({"cors_origins": "*"}, "CORS"),
        ({"argus_bootstrap_default_admin": True}, "bootstrap"),
        ({"access_token_minutes": 720}, "access tokens"),
    ],
)
def test_production_configuration_rejects_insecure_values(override, message):
    with pytest.raises(ValidationError, match=message):
        Settings(**{**VALID_PRODUCTION, **override})


def test_development_retains_local_defaults():
    config = Settings(_env_file=None, environment="development")
    assert config.secret_key == "change-this-before-production"
    assert "localhost" in config.cors_list[0]
