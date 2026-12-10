from typing import Any

from app.config import get_settings
from app.services.llm_client import BaseTextLLMClient, build_text_llm
from evals.rate_limiter import AsyncRateLimiter
from evals.schemas import BorrowerPersonaDTO

_SIMULATOR_SYSTEM_TEMPLATE = """You are roleplaying a phone call recipient in an automated voice-agent evaluation.
Persona Role: {role}
Preferred Starting Language: {starting_language}
Scenario Instructions:
{instructions}

RULES:
1. Stay strictly in character at all times.
2. Reply in 1 to 2 natural, concise spoken sentences (like a real phone conversation). Do not use markdown or bullet points.
3. Never reveal that you are an AI or simulator.
4. Append `[HANGUP]` at the very end of your message ONLY when the conversation has naturally concluded or your instructions say to hang up.
"""


class SimulatedBorrower:
    """LLM-powered borrower simulator using build_text_llm('eval_simulator', settings)."""

    def __init__(
        self,
        persona: BorrowerPersonaDTO,
        limiter: AsyncRateLimiter,
        llm_client: BaseTextLLMClient | None = None,
    ) -> None:
        self._persona = persona
        self._limiter = limiter
        self._client = llm_client or build_text_llm("eval_simulator", get_settings())
        self.model_name = self._client.model
        self._system_prompt = _SIMULATOR_SYSTEM_TEMPLATE.format(
            role=persona.role,
            starting_language=persona.starting_language,
            instructions=persona.instructions,
        )
        self._history: list[dict[str, Any]] = []

    async def respond(self, agent_text: str) -> tuple[str, bool]:
        """Generate the simulated borrower's next utterance and hangup flag."""
        self._history.append({"role": "user", "content": agent_text})

        await self._limiter.acquire()
        response = await self._client.generate_text(
            system_prompt=self._system_prompt,
            messages=self._history,
            json_mode=False,
        )

        raw_text = response.text.strip()
        should_hangup = "[HANGUP]" in raw_text
        cleaned = raw_text.replace("[HANGUP]", "").strip()
        if not cleaned:
            cleaned = "Okay, goodbye." if should_hangup else "Hello?"

        self._history.append({"role": "assistant", "content": cleaned})
        return cleaned, should_hangup
