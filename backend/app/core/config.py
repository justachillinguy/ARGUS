from pydantic_settings import BaseSettings, SettingsConfigDict
from urllib.parse import urlsplit


class Settings(BaseSettings):
    app_name: str = "ARGUS OSINT"
    environment: str = "development"
    secret_key: str = "change-this-before-production"
    database_url: str = "sqlite:///./data/argus.db"
    access_token_minutes: int = 720
    # Optional local installer bootstrap; the account is captive until its password is changed.
    argus_bootstrap_default_admin: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"
    request_timeout_seconds: int = 12
    max_http_response_bytes: int = 2_500_000
    max_image_upload_bytes: int = 12_000_000
    enable_active_port_checks: bool = False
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

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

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


settings = Settings()
