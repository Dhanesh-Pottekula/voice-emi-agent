import asyncio
import time
from collections import deque


class AsyncRateLimiter:
    """Sliding 60-second window async rate limiter to avoid Google AI Studio 429s."""

    def __init__(self, max_rpm: int) -> None:
        self._max_rpm = max(1, max_rpm)
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait until a request slot is available in the 60-second sliding window."""
        while True:
            sleep_for = 0.0
            async with self._lock:
                now = time.monotonic()
                cutoff = now - 60.0
                while self._timestamps and self._timestamps[0] <= cutoff:
                    self._timestamps.popleft()

                if len(self._timestamps) < self._max_rpm:
                    self._timestamps.append(now)
                    return

                sleep_for = max(0.05, 60.0 - (now - self._timestamps[0]) + 0.05)

            await asyncio.sleep(sleep_for)


def build_model_limiters() -> dict[str, AsyncRateLimiter]:
    """Create per-model rate limiters for the evaluation suite."""
    from app.config import get_settings

    settings = get_settings()
    limiters: dict[str, AsyncRateLimiter] = {
        "gemini-3.5-flash-lite": AsyncRateLimiter(max_rpm=10),
        "gemma-4-26b-a4b-it": AsyncRateLimiter(max_rpm=12),
        "gemma-4-31b-it": AsyncRateLimiter(max_rpm=12),
    }
    for model_name in (
        settings.voice_llm_model,
        settings.extractor_llm_model,
        settings.roleplay_llm_model,
        settings.eval_judge_llm_model,
        settings.eval_agent_model,
        settings.eval_simulator_model,
        settings.eval_judge_model,
    ):
        if model_name and model_name not in limiters:
            limiters[model_name] = AsyncRateLimiter(max_rpm=10)
    return limiters
