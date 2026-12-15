from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_key: str = "change-me-in-production"
    database_path: Path = Path("data/jobs.db")
    browser_profile_dir: Path = Path("browser_profile")

    # LLM defaults (overridable via Web UI / SystemConfig)
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.3-70b-versatile"

    # Display / noVNC
    display: str = ":99"
    novnc_url: str = "http://localhost:6080/vnc.html"
    headless: bool = False  # False when running inside Xvfb + noVNC so user can see/solve challenges


settings = Settings()
