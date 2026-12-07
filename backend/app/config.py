from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core
    database_url: str = "postgresql+psycopg://eaiser:eaiser@localhost:5432/eaiser"
    redis_url: str = "redis://localhost:6379/0"
    # "redis" pushes jobs to RQ; "sync" runs them inline (tests / no-Redis local dev)
    queue_mode: str = "redis"
    public_base_url: str = "http://localhost:8000"
    media_dir: str = "./media"
    enable_dev_endpoints: bool = True
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Instagram / Meta
    ig_verify_token: str = "change-me"
    ig_app_secret: str = ""  # empty = skip signature verification (dev only)
    ig_access_token: str = ""  # empty = mock client (logs messages instead of sending)
    ig_account_id: str = "me"
    ig_graph_base: str = "https://graph.instagram.com/v21.0"

    # AI
    vision_provider: str = "mock"  # "claude" | "openai" | "mock"
    anthropic_api_key: str = ""
    claude_vision_model: str = "claude-opus-5-5"
    openai_api_key: str = ""
    openai_base_url: str = ""  # optional, for OpenAI-compatible providers
    vision_model: str = "gpt-4o-mini"
    video_frame_interval_sec: int = 3
    video_max_frames: int = 6

    # Geocoding
    geocoder: str = "nominatim"  # "google" | "nominatim" | "mock"
    google_maps_api_key: str = ""
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "eaiser-ig-bot/0.1"

    # Eaiser
    eaiser_api_url: str = ""
    eaiser_api_key: str = ""  # empty = mock submissions
    # Link sent after submission; {tracking_id} is filled in. Empty = no link.
    report_info_url: str = ""

    # Conversation
    max_location_attempts: int = 2
    pending_text_window_sec: int = 300

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
