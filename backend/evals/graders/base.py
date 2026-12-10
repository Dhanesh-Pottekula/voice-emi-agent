from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from evals.schemas import ScenarioDTO


class BaseGrader(ABC):
    """Abstract base class for evaluation graders."""

    @abstractmethod
    async def grade(self, scenario: ScenarioDTO, episode_data: dict[str, Any]) -> BaseModel:
        """Evaluate an episode and return a structured grade DTO."""
