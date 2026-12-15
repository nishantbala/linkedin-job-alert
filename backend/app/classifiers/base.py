from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from app.models.config import SystemConfig


class BaseClassifier(ABC):
    """Uniform interface for job classification stages (Phase 1 Visa, Phase 2 Skill-Fit)."""

    @abstractmethod
    async def classify(
        self,
        title: str,
        company: str,
        description: str,
        config: SystemConfig,
        context: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Classify a job listing and return its structured classification model."""
