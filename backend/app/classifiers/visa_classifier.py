import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from openai import AsyncOpenAI

from app.classifiers.base import BaseClassifier
from app.models.config import SystemConfig
from app.models.job import VisaClassification, VisaStatus
from app.settings import settings

logger = logging.getLogger(__name__)

# High-precision disqualifiers (checked BEFORE green patterns to handle negations safely)
RED_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\b(?:no|not|without|unable\s+to|cannot|can't|will\s+not|won't|do\s+not|does\s+not|doesn't)\b[^.\n]{0,45}\b(?:visa\s+)?sponsor(?:ship|ing)?\b",
            re.IGNORECASE,
        ),
        "Explicitly states no visa sponsorship",
    ),
    (
        re.compile(
            r"\bsponsorship\s+(?:is\s+)?not\s+(?:available|offered|provided)\b",
            re.IGNORECASE,
        ),
        "Sponsorship is not available",
    ),
    (
        re.compile(
            r"\b(?:no\s+h-?1b|h-?1b\s+(?:not\s+accepted|unavailable)|not\s+eligible\s+for\s+(?:visa\s+)?sponsorship)\b",
            re.IGNORECASE,
        ),
        "H1B / sponsorship explicitly excluded",
    ),
    (
        re.compile(
            r"\b(?:u\.?s\.?\s+citizen(?:ship)?\s+(?:only|required)|must\s+be\s+a\s+u\.?s\.?\s+citizen|u\.?s\.?\s+persons?\s+only|green\s+card\s+holders?\s+only|permanent\s+residents?\s+only)\b",
            re.IGNORECASE,
        ),
        "US Citizenship or Green Card required",
    ),
    (
        re.compile(
            r"\b(?:active\s+)?(?:secret|top\s+secret|ts/sci|dod|security)\s+clearance\b",
            re.IGNORECASE,
        ),
        "Security clearance required",
    ),
]

GREEN_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\b(?:h-?1b\s+(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:available|provided|offered)|visa\s+sponsorship\s+(?:is\s+)?(?:available|provided|offered)|we\s+(?:do\s+)?(?:offer|provide)\s+(?:visa\s+)?sponsorship|will\s+sponsor\s+(?:h-?1b|visas?)|h-?1b\s+transfer\s+(?:is\s+)?(?:available|welcome|supported))\b",
            re.IGNORECASE,
        ),
        "Explicitly offers visa / H1B sponsorship",
    ),
]

VISA_SYSTEM_PROMPT = """You are an expert immigration-aware job description analyzer for an H1B candidate in the US.
Classify the job posting's visa sponsorship stance into exactly one of:
- "GREEN": Explicitly states visa sponsorship / H1B sponsorship / H1B transfer is available or offered.
- "RED": States no sponsorship, must be authorized without sponsorship, US Citizen/GC only, or requires security clearance / ITAR / US Person.
- "AMBER": Does not mention visa sponsorship, work authorization requirements, citizenship, or clearance.

Return ONLY valid JSON matching this schema:
{
  "status": "GREEN" | "RED" | "AMBER",
  "confidence": 0.0 to 1.0,
  "evidence_quote": "exact short quote from the job description supporting the status, or null if AMBER",
  "reason": "one concise sentence explaining why"
}"""


def _extract_snippet(text: str, match: re.Match, window: int = 80) -> str:
    start = max(0, match.start() - 25)
    end = min(len(text), match.end() + window)
    return " ".join(text[start:end].split())


class VisaSponsorshipClassifier(BaseClassifier):
    """Two-stage hybrid visa sponsorship classifier (Deterministic Rules + OpenAI-compatible LLM)."""

    def _classify_rules(self, description: str) -> Optional[VisaClassification]:
        for pattern, reason in RED_PATTERNS:
            match = pattern.search(description)
            if match:
                return VisaClassification(
                    status=VisaStatus.RED,
                    confidence=0.95,
                    evidence_quote=_extract_snippet(description, match),
                    reason=reason,
                    method="rules",
                )

        for pattern, reason in GREEN_PATTERNS:
            match = pattern.search(description)
            if match:
                return VisaClassification(
                    status=VisaStatus.GREEN,
                    confidence=0.92,
                    evidence_quote=_extract_snippet(description, match),
                    reason=reason,
                    method="rules",
                )

        return None

    async def classify(
        self,
        title: str,
        company: str,
        description: str,
        config: SystemConfig,
        context: Optional[Dict[str, Any]] = None,
    ) -> VisaClassification:
        rule_result = self._classify_rules(description)
        if rule_result is not None:
            return rule_result

        api_key = config.llm_api_key or settings.llm_api_key
        if not api_key:
            return VisaClassification(
                status=VisaStatus.AMBER,
                confidence=0.5,
                evidence_quote=None,
                reason="No explicit visa keywords matched and no LLM API key is configured.",
                method="rules_fallback",
            )

        client = AsyncOpenAI(base_url=config.llm_base_url, api_key=api_key)
        user_prompt = (
            f"Job Title: {title}\n"
            f"Company: {company}\n\n"
            f"Job Description:\n{description[:8000]}"
        )

        try:
            response = await client.chat.completions.create(
                model=config.llm_model,
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": VISA_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            )
            raw_content = response.choices[0].message.content or "{}"
            payload = json.loads(raw_content)
            status = VisaStatus(payload.get("status", "AMBER"))
            return VisaClassification(
                status=status,
                confidence=float(payload.get("confidence", 0.75)),
                evidence_quote=payload.get("evidence_quote"),
                reason=payload.get("reason", "Classified by LLM."),
                method="llm",
            )
        except Exception as exc:
            logger.warning("LLM visa classification failed: %s", exc)
            return VisaClassification(
                status=VisaStatus.CLASSIFICATION_PENDING,
                confidence=0.0,
                evidence_quote=None,
                reason=f"LLM classification deferred: {type(exc).__name__}",
                method="fallback",
            )
