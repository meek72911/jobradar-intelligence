from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # No env_file: secrets come from exported environment / compose env_file.
    # (Auto-loading ../.env would leak real keys into the pytest process.)
    model_config = SettingsConfigDict(extra="ignore")

    supabase_url: str = ""
    supabase_service_key: str = ""
    upstash_redis_url: str = "redis://localhost:6379"
    openrouter_api_key: str = ""
    supabase_jwt_secret: str = ""
    job_scan_scheduler_token: str = ""
    openrouter_model: str = "x-ai/grok-4"
    embedding_model: str = "text-embedding-3-small"


settings = Settings()
