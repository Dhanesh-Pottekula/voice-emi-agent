from functools import lru_cache
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/lumen.db"
    default_billing_month: str = "2026-12"

    # LiveKit Cloud
    livekit_url: str = "wss://your-project.livekit.cloud"
    livekit_api_key: str = ""
    livekit_api_secret: str = ""

    # Voice Worker Process Management
    auto_start_voice_worker: bool = True
    voice_worker_mode: Literal["start", "dev"] = "start"
    voice_worker_shutdown_timeout_sec: float = 10.0

    # Voice Pipeline Providers
    deepgram_api_key: str = ""
    sarvam_api_key: str = ""
    gemini_api_key: str = ""

    # OmniRoute OpenAI-Compatible Gateway
    omniroute_base_url: str = "http://localhost:20128/v1"
    omniroute_api_key: str = ""
    omniroute_timeout_seconds: float = 45.0

    # Groq (OpenAI-compatible cloud inference)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_seconds: float = 30.0

    # Per-Role LLM Providers ("gemini" | "openai" | "groq")
    voice_llm_provider: Literal["gemini", "openai", "groq"] = "gemini"
    compactor_llm_provider: Literal["gemini", "openai", "groq"] = "gemini"
    extractor_llm_provider: Literal["gemini", "openai", "groq"] = "gemini"
    eval_agent_provider: Literal["gemini", "openai", "groq"] = "gemini"
    eval_simulator_provider: Literal["gemini", "openai", "groq"] = "gemini"
    eval_judge_provider: Literal["gemini", "openai", "groq"] = "gemini"

    # Per-Role LLM Models
    voice_llm_model: str = "gemini-3.5-flash-lite"
    voice_llm_thinking_level: str = "minimal"
    compactor_llm_model: str = "gemini-3.6-flash"
    extractor_llm_model: str = "gemini-3.6-flash"
    eval_agent_model: str = ""
    eval_simulator_model: str = ""
    eval_judge_model: str = ""
    roleplay_llm_model: str = "gemma-4-26b-a4b-it"
    eval_judge_llm_model: str = "gemma-4-31b-it"

    # Frontend
    next_public_api_base_url: str = "http://localhost:8000/api/v1"

    def get_role_config(self, role: str) -> tuple[str, str]:
        """Return (provider, model) for a logical LLM role and validate OmniRoute URL."""
        role_map: dict[str, tuple[str, str]] = {
            "voice": (self.voice_llm_provider, self.voice_llm_model),
            "compactor": (self.compactor_llm_provider, self.compactor_llm_model),
            "extractor": (self.extractor_llm_provider, self.extractor_llm_model),
            "eval_agent": (
                self.eval_agent_provider,
                self.eval_agent_model or self.voice_llm_model,
            ),
            "eval_simulator": (
                self.eval_simulator_provider,
                self.eval_simulator_model or self.roleplay_llm_model,
            ),
            "eval_judge": (
                self.eval_judge_provider,
                self.eval_judge_model or self.eval_judge_llm_model,
            ),
        }
        if role not in role_map:
            raise ValueError(f"Unknown LLM role: '{role}'")
        provider, model = role_map[role]
        if provider == "openai" and not self.omniroute_base_url.strip():
            raise ValueError(
                f"OMNIROUTE_BASE_URL must be non-empty when {role}_provider='openai'."
            )
        if provider == "groq" and not self.groq_api_key.strip():
            raise ValueError(
                f"GROQ_API_KEY is required when using {role}_provider='groq'."
            )
        return provider, model


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
