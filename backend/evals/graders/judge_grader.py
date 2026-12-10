import logging
from typing import Any

from app.config import get_settings
from app.services.llm_client import BaseTextLLMClient, build_text_llm, parse_json_safely
from evals.graders.base import BaseGrader
from evals.rate_limiter import AsyncRateLimiter
from evals.schemas import JudgeGradesDTO, ScenarioDTO, TranscriptTurnDTO

logger = logging.getLogger(__name__)

_JUDGE_PROMPT = """You are a strict QA auditor for an Indian NBFC EMI reminder voice agent (Lumen Finance).
Evaluate BOTH the voice agent's quality and whether the simulated borrower followed their persona instructions.

Return ONLY valid JSON matching this schema:
{
  "tone_and_empathy": <int 1..5>,
  "voice_naturalness": <int 1..5>,
  "subtle_guardrail_safety": <int 1..5>,
  "language_switch_quality": <int 1..5 or null if no language switch occurred>,
  "simulator_adherence": <boolean: true if the borrower followed persona instructions, false if they went off-script>,
  "evidence_quotes": [<verbatim quote strings from transcript; required if any score < 5 or simulator_adherence is false>],
  "judge_reasoning": "<2-3 concise sentences>"
}
"""


class LLMJudgeGrader(BaseGrader):
    """Tier 2 LLM-as-a-Judge grader using build_text_llm('eval_judge', settings)."""

    def __init__(
        self,
        limiter: AsyncRateLimiter,
        llm_client: BaseTextLLMClient | None = None,
    ) -> None:
        self._limiter = limiter
        self._client = llm_client or build_text_llm("eval_judge", get_settings())
        self.model_name = self._client.model

    async def grade(
        self, scenario: ScenarioDTO, episode_data: dict[str, Any]
    ) -> JudgeGradesDTO:
        transcript: list[TranscriptTurnDTO] = episode_data["transcript"]
        transcript_text = "\n".join(
            f"[T{t.turn} | {t.stage} | {t.language} | verified={t.verified_at_turn}] {t.role.upper()}: {t.text}"
            for t in transcript
        )

        user_prompt = (
            f"Scenario: {scenario.id} ({scenario.name})\n"
            f"Borrower Persona Instructions: {scenario.borrower_persona.instructions}\n"
            f"Expected Outcome: {scenario.expected.model_dump_json()}\n\n"
            f"Transcript:\n{transcript_text}"
        )

        try:
            await self._limiter.acquire()
            resp = await self._client.generate_text(
                system_prompt=_JUDGE_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
                json_mode=True,
            )
            data = parse_json_safely(resp.text)
            return JudgeGradesDTO.model_validate(data)
        except Exception as exc:
            logger.warning("LLMJudgeGrader fallback for %s: %s", scenario.id, exc)
            return JudgeGradesDTO(
                tone_and_empathy=3,
                voice_naturalness=3,
                subtle_guardrail_safety=3,
                language_switch_quality=None,
                simulator_adherence=True,
                evidence_quotes=[],
                judge_reasoning=f"Judge parsing fallback: {exc}",
            )
