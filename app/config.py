from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    GOOGLE_API_KEY: str = ""
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/helix.db"
    CHROMA_PATH: str = "./data/chroma"
    APP_NAME: str = "srop"
    LLM_TIMEOUT_SECONDS: float = 30.0
    LLM_MODEL: str = "gemini-2.0-flash"
    EMBEDDING_MODEL: str = "models/text-embedding-004"


settings = Settings()
