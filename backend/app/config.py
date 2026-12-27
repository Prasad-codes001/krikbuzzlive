from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Krikbuzz Live Backend"
    VERSION: str = "2.0.0"
    DEBUG: bool = False
    APP_ENV: str = "development"  # development | test | production

    # Security
    SECRET_KEY: str = "dev-secret-change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    # Database (PostgreSQL in production, SQLite fallback for local/tests)
    DATABASE_URL: str = "sqlite:///./krikbuzz.db"
    DB_ECHO: bool = False
    AUTO_CREATE_TABLES: bool = True

    # CORS (comma separated origins, plus optional regex for preview domains)
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    ALLOWED_ORIGIN_REGEX: str = ""
    ALLOWED_METHODS: str = "*"
    ALLOWED_HEADERS: str = "*"

    # Optional production/bootstrap admin(s). No insecure default admin credentials.
    ADMIN_EMAILS: str = ""
    ADMIN_PASSWORD: str = ""

    # Contest/demo admin provisioning. Disabled by default; must be explicitly
    # enabled and is refused when APP_ENV=production.
    DEMO_ADMIN_ENABLED: bool = False
    DEMO_ADMIN_EMAIL: str = "demo-admin@krikbuzz.local"
    DEMO_ADMIN_PASSWORD: str = ""

    # Permanent admin – this account can never have its role changed via the admin API.
    PERMANENT_ADMIN_EMAIL: str = "admin@krikbuzz.com"

    # Simulator
    SIMULATOR_ENABLED: bool = True
    SIMULATOR_INTERVAL_SECONDS: float = 3.0
    SIMULATOR_AUTO_RESTART: bool = True
    SIMULATOR_RESTART_DELAY_SECONDS: float = 10.0
    DEMO_MATCH_ID: str = "demo"

    # Chat
    CHAT_RATE_LIMIT_MESSAGES: int = 5
    CHAT_RATE_WINDOW_SECONDS: int = 10
    CHAT_MAX_LENGTH: int = 400

    # AI / LLM provider
    LLM_PROVIDER: str = "auto"  # auto | groq | gemini | openrouter | none
    LLM_MODEL: str = ""
    LLM_TIMEOUT_SECONDS: float = 12.0
    LLM_MAX_RETRIES: int = 2
    LLM_MAX_OUTPUT_TOKENS: int = 160
    LLM_TEMPERATURE: float = 0.2
    LLM_RATE_LIMIT_COOLDOWN_SECONDS: float = 15.0

    GROQ_API_KEY: str = ""
    # Legacy alias present in some local .env files
    GROK_API_KEY: str = ""
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_DEFAULT_MODEL: str = "qwen/qwen3.8-27b"

    GEMINI_API_KEY: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_DEFAULT_MODEL: str = "gemini-3.5-flash-lite"

    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_DEFAULT_MODEL: str = "google/gemma-2-9b-it"

    AI_COMMENTARY_ENABLED: bool = True
    AI_COMMENTARY_REQUIRE_VIEWERS: bool = True
    AI_COMMENTARY_MIN_INTERVAL_SECONDS: float = 8.0
    AI_COMMENTARY_KEY_EVENTS_ONLY: bool = False
    AI_COMMENTARY_MAX_PENDING: int = 2
    AI_MODERATION_ENABLED: bool = True
    # Local development/demo only: if the real moderation provider is unavailable,
    # use a deterministic rule filter instead of returning 503. Never allowed in production.
    AI_MODERATION_LOCAL_FALLBACK: bool = False
    AI_SUMMARY_ENABLED: bool = True
    AI_ASK_ENABLED: bool = True

    # Redis Pub/Sub (optional multi-instance fan-out)
    REDIS_URL: str = ""
    REDIS_CHANNEL: str = "krikbuzz:events"

    # Browser Web Push (optional; generate a VAPID key pair for delivery)
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_SUBJECT: str = "mailto:admin@krikbuzz.local"

    # WebSocket
    WS_QUEUE_MAXSIZE: int = 512
    WS_SEND_TIMEOUT_SECONDS: float = 10.0
    WS_HEARTBEAT_SECONDS: float = 20.0
    WS_GAP_REFILL_SECONDS: float = 1.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def normalized_database_url(self) -> str:
        url = (self.DATABASE_URL or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg2://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg2://" + url[len("postgresql://"):]
        return url

    @property
    def cors_origins(self) -> List[str]:
        raw = self.ALLOWED_ORIGINS.strip()
        if not raw or raw == "*":
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]

    @property
    def admin_emails(self) -> List[str]:
        return [e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()]

    @property
    def normalized_app_env(self) -> str:
        return (self.APP_ENV or "development").strip().lower()

    @property
    def is_production(self) -> bool:
        return self.normalized_app_env == "production"

    def validate_runtime(self) -> None:
        env = self.normalized_app_env
        if env not in {"development", "test", "production"}:
            raise ValueError(
                f"Unsupported APP_ENV '{self.APP_ENV}'. Use development, test, or production."
            )
        if env == "production":
            if self.DEMO_ADMIN_ENABLED:
                raise ValueError(
                    "DEMO_ADMIN_ENABLED must be false when APP_ENV=production; "
                    "demo admin credentials are not allowed in production."
                )
            if not self.AI_MODERATION_ENABLED:
                raise ValueError(
                    "AI_MODERATION_ENABLED must be true when APP_ENV=production."
                )
            if self.AI_MODERATION_LOCAL_FALLBACK:
                raise ValueError(
                    "AI_MODERATION_LOCAL_FALLBACK must be false when APP_ENV=production; "
                    "use a real moderation provider in production."
                )
            if (
                self.SECRET_KEY in {"", "dev-secret-change-me-in-production"}
                or len(self.SECRET_KEY) < 32
            ):
                raise ValueError(
                    "SECRET_KEY must be a unique secret of at least 32 characters in production."
                )
        if self.DEMO_ADMIN_ENABLED:
            if not self.DEMO_ADMIN_EMAIL.strip() or "@" not in self.DEMO_ADMIN_EMAIL:
                raise ValueError("DEMO_ADMIN_EMAIL must be a valid email when DEMO_ADMIN_ENABLED=true.")
            if len(self.DEMO_ADMIN_PASSWORD) < 8:
                raise ValueError(
                    "DEMO_ADMIN_PASSWORD must be at least 8 characters when DEMO_ADMIN_ENABLED=true."
                )
        if self.admin_emails and not self.ADMIN_PASSWORD:
            raise ValueError("ADMIN_PASSWORD is required when ADMIN_EMAILS is configured.")
        if bool(self.VAPID_PUBLIC_KEY) != bool(self.VAPID_PRIVATE_KEY):
            raise ValueError("VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY must be configured together.")

    def groq_key(self) -> str:
        return self.GROQ_API_KEY or self.GROK_API_KEY


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
