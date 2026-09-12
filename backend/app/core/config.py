from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")

    supabase_url: str = ""
    supabase_service_key: str = ""
    upstash_redis_url: str = "redis://localhost:6379"
    openrouter_api_key: str = ""
    supabase_jwt_secret: str = ""
    openrouter_model: str = "x-ai/grok-4"
    embedding_model: str = "text-embedding-3-small"


settings = Settings()
