from typing import Any, Dict, Optional

from app.classifiers.base import BaseClassifier
from app.models.config import SystemConfig
from app.models.job import SkillFitClassification, SkillFitStatus


class SkillFitClassifier(BaseClassifier):
    """Phase 2 placeholder: evaluates candidate technical skill fit against the job description."""

    async def classify(
        self,
        title: str,
        company: str,
        description: str,
        config: SystemConfig,
        context: Optional[Dict[str, Any]] = None,
    ) -> SkillFitClassification:
        if not config.enable_skill_classifier:
            return SkillFitClassification(
                status=SkillFitStatus.PENDING,
                summary="Phase 2 skill-fit classifier is disabled.",
            )

        # Phase 2 implementation hook: compare `description` with `context.get("candidate_profile")`
        return SkillFitClassification(
            status=SkillFitStatus.PENDING,
            summary="Skill-fit classifier hook ready for Phase 2.",
        )
