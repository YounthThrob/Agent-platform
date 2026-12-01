from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Agent Tool Execution Platform"
    app_version: str = "0.1.0"
    database_url: str = "sqlite:///./atep.db"
    auto_seed_demo_data: bool = True
    confirm_token_ttl_seconds: int = 900
    approval_ttl_seconds: int = 7200

    model_config = SettingsConfigDict(
        env_prefix="ATEP_",
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
