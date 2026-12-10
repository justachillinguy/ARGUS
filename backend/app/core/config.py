import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.env_migration import inspect_env_config, is_termux_environment


class Settings(BaseSettings):
    app_name: str = "ARGUS OSINT"
    environment: str = "development"
    secret_key: str = "change-this-before-production"
    database_url: str = "sqlite:///./data/argus.db"
    access_token_minutes: int = 30
    refresh_token_days: int = 30
    guest_enabled: bool = True
    guest_session_hours: int = 24
    guest_retention_days: int = 7
    guest_max_investigations: int = 10
    guest_max_tasks_per_investigation: int = 25
    allow_public_registration: bool = False
    auth_rate_limit_per_minute: int = 40
    guest_create_rate_limit_per_minute: int = 15
    # Optional local installer bootstrap; the account is captive until its password is changed.
    argus_bootstrap_default_admin: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,https://localhost,http://localhost,capacitor://localhost"
    trusted_hosts: str = "*"
    request_timeout_seconds: int = 12
    max_http_response_bytes: int = 2_500_000
    max_image_upload_bytes: int = 12_000_000
    enable_active_port_checks: bool = False
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_tile_attribution: str = "© OpenStreetMap contributors"
    map_tile_max_zoom: int = 19
    geocoding_provider: str = "nominatim"
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    hibp_api_key: str = ""
    nvd_api_key: str = ""
    otx_api_key: str = ""
    abusech_auth_key: str = ""
    brave_search_api_key: str = ""
    # SearXNG is optional. `allow_private_network` is a deliberate operator trust switch
    # for a local/private self-hosted instance; caller-supplied URLs are never fetched.
    searxng_url: str = ""
    searxng_allow_private_network: bool = False
    google_play_oauth_token: str = ""
    ghunt_oauth_token: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:8000/api/v1/google/oauth/callback"
    google_oauth_token_encryption_key: str = ""
    openai_compatible_base_url: str = ""
    openai_compatible_api_key: str = ""
    openai_compatible_model: str = ""
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    anthropic_model: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""

    model_config = SettingsConfigDict(
        env_file=None if os.environ.get("ARGUS_IGNORE_DOTENV") == "1" else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_host_list(self) -> list[str]:
        return [host.strip() for host in self.trusted_hosts.split(",") if host.strip()]

    @model_validator(mode="after")
    def validate_production_configuration(self):
        if self.environment.lower() != "production":
            return self
        secret = self.secret_key.strip()
        if (len(secret) < 32 or secret.lower() == "change-this-before-production"
                or any(marker in secret.lower() for marker in ("replace", "placeholder", "example-secret"))):
            raise ValueError("Production requires a unique, non-placeholder secret_key of at least 32 characters")
        if self.argus_bootstrap_default_admin:
            raise ValueError("Default administrator bootstrap is forbidden in production")
        hosts = self.trusted_host_list
        if not hosts or "*" in hosts:
            raise ValueError("Production requires an explicit trusted_hosts allowlist")
        origins = self.cors_list
        if "*" in origins or any(not origin.startswith("https://") for origin in origins):
            raise ValueError("Production CORS origins must be explicit HTTPS origins")
        if self.access_token_minutes < 5 or self.access_token_minutes > 120:
            raise ValueError("Production access tokens must expire between 5 and 120 minutes")
        return self

    @property
    def google_owner_oauth_ready(self) -> bool:
        redirect = urlsplit(self.google_oauth_redirect_uri)
        secure_redirect = redirect.scheme == "https" and bool(redirect.hostname)
        local_development_redirect = (
            self.environment != "production"
            and redirect.scheme == "http"
            and redirect.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        return bool(
            self.google_oauth_client_id
            and self.google_oauth_client_secret
            and (secure_redirect or local_development_redirect)
            and self.google_oauth_token_encryption_key
        )


def format_configuration_error(exc: ValidationError, *, env_path: Path | None = None, termux: bool | None = None) -> str:
    """Format Pydantic configuration errors into a concise, actionable operator message."""
    running_termux = is_termux_environment() if termux is None else termux
    reasons = [str(err.get("msg", "")).replace("Value error, ", "") for err in exc.errors()]
    target_env = env_path or Path(".env")
    status = inspect_env_config(target_env, termux=running_termux) if target_env.exists() else {}

    lines = [
        "",
        "[ARGUS] Configuration error: backend settings failed validation.",
        *[f"  - {reason}" for reason in reasons],
    ]
    if status.get("is_local_termux_legacy"):
        lines.extend([
            "",
            "Detected a legacy local/Termux .env using ENVIRONMENT=production with loopback settings.",
            "Fix automatically (preserving SECRET_KEY, database, and API keys) with:",
            "  argus repair",
            "Or run diagnostics with:",
            "  argus doctor",
        ])
    elif running_termux:
        lines.extend([
            "",
            "For local Termux operation, backend/.env should use:",
            "  ENVIRONMENT=development",
            "  TRUSTED_HOSTS=127.0.0.1,localhost",
            "  CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000",
            "Run `argus doctor` or `argus repair` to inspect and repair local settings.",
        ])
    else:
        lines.extend([
            "",
            "For production deployments, set explicit non-wildcard values in .env:",
            "  TRUSTED_HOSTS=your.domain.example",
            "  CORS_ORIGINS=https://your.domain.example",
            "  SECRET_KEY=<unique >= 32 character random secret>",
            "  ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false",
            "For local development, set ENVIRONMENT=development and TRUSTED_HOSTS=127.0.0.1,localhost.",
        ])
    return "\n".join(lines) + "\n"


def load_settings() -> Settings:
    """Load Settings with readable, actionable error reporting on invalid startup config."""
    try:
        return Settings()
    except ValidationError as exc:
        print(format_configuration_error(exc), file=sys.stderr)
        raise SystemExit(1) from None


settings = load_settings()
