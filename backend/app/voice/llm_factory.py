from livekit.plugins import google, openai

from app.config import Settings


def build_voice_llm(settings: Settings):
    """Build the LiveKit voice LLM plugin for Gemini, OmniRoute, or Groq."""
    if settings.voice_llm_provider == "groq":
        if not settings.groq_api_key.strip():
            raise ValueError(
                "GROQ_API_KEY is required when using voice_llm_provider='groq'."
            )
        kwargs: dict[str, object] = {
            "model": settings.voice_llm_model,
            "base_url": settings.groq_base_url,
            "api_key": settings.groq_api_key,
            "parallel_tool_calls": False,
        }
        if "gpt-oss" in settings.voice_llm_model.lower():
            kwargs["reasoning_effort"] = "low"
        return openai.LLM(**kwargs)  # type: ignore[arg-type]
    if settings.voice_llm_provider == "openai":
        return openai.LLM(
            model=settings.voice_llm_model,
            base_url=settings.omniroute_base_url,
            api_key=settings.omniroute_api_key or "omniroute-local",
        )
    return google.LLM(
        model=settings.voice_llm_model,
        api_key=settings.gemini_api_key,
        thinking_config={"thinking_level": settings.voice_llm_thinking_level},
    )
