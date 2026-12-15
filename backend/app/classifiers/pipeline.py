from typing import Optional, Tuple

from app.classifiers.skill_classifier import SkillFitClassifier
from app.classifiers.visa_classifier import VisaSponsorshipClassifier
from app.models.config import SystemConfig
from app.models.job import SkillFitClassification, VisaClassification


class ClassifierPipeline:
    """Orchestrates Phase 1 (Visa) and Phase 2 (Skill-Fit) job classifiers."""

    def __init__(
        self,
        visa_classifier: Optional[VisaSponsorshipClassifier] = None,
        skill_classifier: Optional[SkillFitClassifier] = None,
    ) -> None:
        self.visa_classifier = visa_classifier or VisaSponsorshipClassifier()
        self.skill_classifier = skill_classifier or SkillFitClassifier()

    async def run(
        self,
        title: str,
        company: str,
        description: str,
        config: SystemConfig,
    ) -> Tuple[VisaClassification, SkillFitClassification]:
        visa = await self.visa_classifier.classify(title, company, description, config)
        skill = await self.skill_classifier.classify(title, company, description, config)
        return visa, skill
