import re

from pydantic import BaseModel, Field, field_validator
from typing import Any, Literal


TARGET_TYPES = Literal[
    "domain",
    "ip",
    "url",
    "email",
    "username",
    "name",
    "organization",
    "image",
    "phone",
    "crypto",
    "hash",
    "cert",
    "asn",
    "gaia",
]

INVESTIGATION_MODES = Literal["quick", "standard", "deep", "targeted", "monitoring", "manual"]
AI_INTERACTION_MODES = Literal["manual", "hybrid", "ai_only"]


CLIENT_TYPES = Literal["web", "android", "windows", "cli"]


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=12, max_length=200)
    display_name: str = Field(min_length=2, max_length=120)
    client_type: CLIENT_TYPES = "web"


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)
    client_type: CLIENT_TYPES = "web"


class GuestSessionRequest(BaseModel):
    client_type: CLIENT_TYPES = "web"


class RefreshSessionRequest(BaseModel):
    refresh_token: str = Field(default="", max_length=512)
    client_type: CLIENT_TYPES = "web"


class LogoutRequest(BaseModel):
    refresh_token: str = Field(default="", max_length=512)
    all_sessions: bool = True


class GuestConvertRequest(BaseModel):
    mode: Literal["register", "login"]
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)
    display_name: str = Field(default="Analyst", min_length=2, max_length=120)
    confirm_transfer: bool = True
    client_type: CLIENT_TYPES = "web"


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


class SecondaryTargetInput(BaseModel):
    target_type: TARGET_TYPES
    target: str = Field(min_length=2, max_length=500)


class InvestigationCreate(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=4000)
    target_type: TARGET_TYPES
    target: str = Field(min_length=2, max_length=500)
    authorization_confirmed: bool = False
    mode: INVESTIGATION_MODES = "standard"
    ai_mode: AI_INTERACTION_MODES = "hybrid"
    max_hops: int = Field(default=2, ge=0, le=4)
    max_tasks: int = Field(default=40, ge=1, le=200)
    secondary_targets: list[SecondaryTargetInput] = Field(default_factory=list, max_length=20)
    scope_notes: str = Field(default="", max_length=1000)

    @field_validator("target")
    @classmethod
    def clean_target(cls, value: str) -> str:
        return value.strip()


class InvestigationRunRequest(BaseModel):
    mode: INVESTIGATION_MODES | None = None
    max_hops: int | None = Field(default=None, ge=0, le=4)
    max_tasks: int | None = Field(default=None, ge=1, le=200)
    module_ids: list[str] | None = None


class GoogleOAuthStartRequest(BaseModel):
    request_calendar_scope: bool = False
    request_play_games_scope: bool = False
    request_workspace_admin_scope: bool = False


class GoogleOAuthCollectRequest(BaseModel):
    investigation_id: int = Field(ge=1)
    confirm_owner_authorized: bool = False
    include_primary_calendar_events: bool = False
    include_play_games_profile: bool = False
    include_workspace_customer_data: bool = False
    max_events: int = Field(default=50, ge=1, le=100)


class InvestigationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=4000)
    is_hidden: bool | None = None
    exclude_from_correlation: bool | None = None


class TargetAddRequest(BaseModel):
    target_type: TARGET_TYPES | None = None
    target: str = Field(min_length=2, max_length=500)


class AIQuery(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


class ResolutionDecisionRequest(BaseModel):
    decision: Literal["accepted", "rejected", "proposed"]


class ContradictionUpdateRequest(BaseModel):
    status: Literal["unresolved", "reviewed", "resolved"]
    resolution_note: str = Field(default="", max_length=2000)


class HypothesisCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    description: str = Field(min_length=3, max_length=4000)
    hypothesis_type: str = Field(default="analyst", max_length=64)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    supporting_evidence_ids: list[int] = Field(default_factory=list)
    contradictory_evidence_ids: list[int] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    recommended_steps: list[str] = Field(default_factory=list)


class HypothesisUpdateRequest(BaseModel):
    status: Literal["active", "confirmed", "refuted", "archived"] | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class MonitoringScheduleRequest(BaseModel):
    interval_minutes: int = Field(default=360, ge=5, le=43200)
    budget_tasks: int = Field(default=20, ge=1, le=100)
    enabled: bool = True


class CollectionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    investigation_ids: list[int] = Field(default_factory=list)


class AnnotationCreateRequest(BaseModel):
    target_kind: Literal["investigation", "entity", "relationship", "evidence", "hypothesis"] = "investigation"
    target_id: int | None = None
    note: str = Field(min_length=1, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=15)


class SavedSearchCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    query_text: str = Field(min_length=2, max_length=500)
    filters: dict[str, Any] = Field(default_factory=dict)


class NLSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)


class PluginRegisterRequest(BaseModel):
    manifest: dict[str, Any]
    entrypoint: str = Field(default="", max_length=255)
    enabled: bool = True


class AIModeUpdateRequest(BaseModel):
    ai_mode: AI_INTERACTION_MODES


class AITaskPromptBuildRequest(BaseModel):
    task_goal: str = Field(default="", max_length=1000)
    target_app: str = Field(default="", max_length=120)
    task_keys: list[str] = Field(default_factory=list, max_length=12)


class AITaskExecuteRequest(BaseModel):
    via: Literal["agent", "endpoint"] = "agent"
    agent_name: str = Field(default="argus-agent", max_length=100)
    response_text: str = Field(default="", max_length=24000)
    proposed_actions: list[dict[str, Any]] = Field(default_factory=list)
    auto_apply: bool = False


class AITaskApproveRequest(BaseModel):
    decision: Literal["approved", "rejected"] = "approved"
    action_indices: list[int] | None = None


class IntelligenceIngestRequest(BaseModel):
    investigation_id: int | None = None
    title: str = Field(default="Intelligence Record", min_length=1, max_length=200)
    raw_content: str = Field(min_length=1, max_length=500000)
    content_format: Literal["auto", "json", "html", "xml", "markdown", "csv", "text"] = "auto"
    source_platform: str = Field(default="manual", max_length=120)
    source_url: str = Field(default="", max_length=2000)
    source_key: str = Field(default="", max_length=255)
    source_timestamp: str | None = Field(default=None, max_length=120)
    source_reliability: float = Field(default=0.82, ge=0.0, le=1.0)
    correlate: bool = True


class IntelligenceTextRequest(BaseModel):
    content: str = Field(min_length=1, max_length=500000)
    content_format: Literal["auto", "json", "html", "xml", "markdown", "csv", "text"] = "auto"
    source_platform: str = Field(default="manual", max_length=120)
    source_url: str = Field(default="", max_length=2000)
    max_depth: int = Field(default=3, ge=1, le=5)


class IntelligenceCorrelateRequest(BaseModel):
    investigation_id: int
    record_ids: list[int] = Field(default_factory=list)
    enrich_urls: bool = False


class CustomDorkBuildRequest(BaseModel):
    site: str = Field(default="", max_length=255)
    inurl: str = Field(default="", max_length=255)
    intitle: str = Field(default="", max_length=255)
    intext: str = Field(default="", max_length=255)
    filetype: str = Field(default="", max_length=40)
    exact: str = Field(default="", max_length=255)
    exclude: str = Field(default="", max_length=255)
    raw: str = Field(default="", max_length=500)


class DorkSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=600)
    limit: int = Field(default=12, ge=1, le=25)
    confirm_external_search: bool = False


class ContextualDorkRequest(BaseModel):
    username: str = Field(default="", max_length=120)
    platform: Literal["instagram", "tiktok", "reddit", "youtube", "x", "threads", ""] = ""
    post_url: str = Field(default="", max_length=1000)
    phrase: str = Field(default="", max_length=240)
    before: str = Field(default="", max_length=10)
    after: str = Field(default="", max_length=10)


class SearchFabricRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    providers: list[Literal["auto", "searxng", "github"]] = Field(min_length=1, max_length=2)
    query_kind: Literal["general", "username", "social", "comment", "domain", "developer", "repository", "application"] = "general"
    site_domains: list[str] = Field(default_factory=list, max_length=10)
    language: str = Field(default="", max_length=16)
    region: str = Field(default="", max_length=8)
    time_range: Literal["", "day", "month", "year"] = ""
    safe_search: int = Field(default=1, ge=0, le=2)
    page: int = Field(default=1, ge=1, le=10)
    limit: int = Field(default=20, ge=1, le=50)
    confirm_external_search: bool = False
    investigation_id: int | None = Field(default=None, ge=1)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Query must contain at least two non-whitespace characters")
        return cleaned

    @field_validator("providers")
    @classmethod
    def validate_provider_selection(cls, values: list[str]) -> list[str]:
        clean = list(dict.fromkeys(values))
        if "auto" in clean and len(clean) != 1:
            raise ValueError("The auto option cannot be combined with explicit providers")
        return clean

    @field_validator("language")
    @classmethod
    def validate_search_language(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z]{2})?", cleaned):
            raise ValueError("language must be a 2–3 letter language code with optional region")
        return cleaned

    @field_validator("region")
    @classmethod
    def validate_search_region(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned and not re.fullmatch(r"[A-Za-z]{2}", cleaned):
            raise ValueError("region must be a two-letter region code")
        return cleaned.upper()


class ProviderScoutSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=160)
    sources: list[Literal["github", "web", "searxng"]] = Field(min_length=1, max_length=3)
    confirm_external_search: bool = False

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Search phrase must contain at least two non-whitespace characters")
        return cleaned


class ProviderScoutReviewRequest(BaseModel):
    decision: Literal["reviewed", "rejected"]
    note: str = Field(default="", max_length=2000)


class UsernameVariantsRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=60, ge=1, le=100)
    aliases: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("aliases")
    @classmethod
    def clean_aliases(cls, values: list[str]) -> list[str]:
        return [value.strip()[:100] for value in values if value.strip()]


class Image2LocationRequest(BaseModel):
    image_entity_id: int | None = None
    landmark: str = Field(default="", max_length=200)
    sign_text: str = Field(default="", max_length=200)
    city_hint: str = Field(default="", max_length=120)
    country_hint: str = Field(default="", max_length=120)
    captured_at_iso: str = Field(default="", max_length=64)
    shadow_azimuth_deg: float | None = Field(default=None, ge=0.0, le=360.0)
    shadow_ratio: float | None = Field(default=None, gt=0.0, le=50.0)
    run_external_lookups: bool = True
    save_hypotheses: bool = False
    enrich_urls: bool = False


class MapGeocodeRequest(BaseModel):
    max_lookups: int = Field(default=5, ge=1, le=10)
    provider: str = Field(default="", max_length=32)
