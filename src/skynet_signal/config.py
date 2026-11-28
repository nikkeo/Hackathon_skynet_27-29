from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    execution_backend: Literal["agent", "openrouter"] = "agent"
    agent_analyzer_label: str = Field(default="clean-agent-analyzer-v2", min_length=1)
    agent_judge_label: str = Field(default="clean-agent-judge-v2", min_length=1)
    # Legacy API adapter is inactive in agent mode, even if a key is present.
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_analyzer_model: str = ""
    openrouter_judge_model: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: float = Field(default=120, ge=1, le=300)
    openrouter_max_retries: int = Field(default=2, ge=0, le=3)
    openrouter_max_output_tokens: int = Field(default=4096, ge=512, le=32768)
    openrouter_app_name: str = "SkyNet Signal"
    openrouter_site_url: str = "http://localhost:8000"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    database_path: Path = Path("runtime/skynet.sqlite3")
    artifacts_directory: Path = Path("config/analysis_v2")
    evaluation_directory: Path = Path("data/evaluation")
    offer_path: Path = Path("data/demo/demo_offer.json")
    worker_default_limit: int = Field(default=1, ge=1, le=5000)

    @field_validator("database_path", "artifacts_directory", "evaluation_directory", "offer_path")
    @classmethod
    def absolute_paths(cls, value: Path) -> Path:
        return value if value.is_absolute() else ROOT / value

    @field_validator("openrouter_base_url")
    @classmethod
    def secure_base_url(cls, value: str) -> str:
        # Keep keys on OpenRouter; HTTP/mock transports are injected only in tests.
        if value.rstrip("/") != "https://openrouter.ai/api/v1":
            raise ValueError("Only the official OpenRouter API base URL is supported")
        return value.rstrip("/")

    def public(self) -> dict:
        if self.execution_backend == "agent":
            return {"provider": "external_agent", "execution_backend": "agent", "api_key_required": False,
                    "analyzer_label": self.agent_analyzer_label, "judge_label": self.agent_judge_label,
                    "automatic_processing": False}
        return {
            "provider": "openrouter",
            "execution_backend": "openrouter",
            "api_key_configured": bool(self.openrouter_api_key.get_secret_value()),
            "analyzer_model": self.openrouter_analyzer_model or None,
            "judge_model": self.openrouter_judge_model or None,
            "worker_default_limit": self.worker_default_limit,
            "automatic_processing": False,
        }
