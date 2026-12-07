from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ARGUS OSINT"
    environment: str = "development"
    secret_key: str = "change-this-before-production"
    database_url: str = "sqlite:///./data/argus.db"
    access_token_minutes: int = 720
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"
    max_concurrent_modules: int = 3
    request_timeout_seconds: int = 12
    max_http_response_bytes: int = 2_500_000
    max_image_upload_bytes: int = 12_000_000
    enable_active_port_checks: bool = True
    hibp_api_key: str = ""
    nvd_api_key: str = ""
    otx_api_key: str = ""
    abusech_auth_key: str = ""
    google_play_oauth_token: str = ""
    ghunt_oauth_token: str = ""
    google_maps_api_key: str = ""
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


settings = Settings()
