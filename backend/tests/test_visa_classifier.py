from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.classifiers.visa_classifier import VisaSponsorshipClassifier
from app.models.config import SystemConfig
from app.models.job import VisaStatus


@pytest.mark.asyncio
async def test_rules_explicit_red_no_sponsorship():
    clf = VisaSponsorshipClassifier()
    cfg = SystemConfig(llm_api_key=None)
    res = await clf.classify(
        "Backend Engineer",
        "Acme Corp",
        "Must be authorized to work in the US without visa sponsorship now or in the future.",
        cfg,
    )
    assert res.status == VisaStatus.RED
    assert res.method == "rules"
    assert res.evidence_quote is not None


@pytest.mark.asyncio
async def test_rules_explicit_red_security_clearance():
    clf = VisaSponsorshipClassifier()
    cfg = SystemConfig(llm_api_key=None)
    res = await clf.classify(
        "Cloud Engineer",
        "Defense Tech",
        "Active Secret clearance required for this Dallas, TX position.",
        cfg,
    )
    assert res.status == VisaStatus.RED
    assert res.method == "rules"


@pytest.mark.asyncio
async def test_rules_explicit_green_sponsorship():
    clf = VisaSponsorshipClassifier()
    cfg = SystemConfig(llm_api_key=None)
    res = await clf.classify(
        "Java Developer",
        "Global Tech",
        "We welcome international talent; H1B sponsorship is available for qualified candidates.",
        cfg,
    )
    assert res.status == VisaStatus.GREEN
    assert res.method == "rules"


@pytest.mark.asyncio
async def test_rules_fallback_amber_without_api_key():
    clf = VisaSponsorshipClassifier()
    cfg = SystemConfig(llm_api_key=None)
    res = await clf.classify(
        "Software Engineer",
        "Startup Inc",
        "Looking for a Python and FastAPI developer in Dallas, TX.",
        cfg,
    )
    assert res.status == VisaStatus.AMBER
    assert res.method == "rules_fallback"


@pytest.mark.asyncio
async def test_llm_classification_json_parsing():
    clf = VisaSponsorshipClassifier()
    cfg = SystemConfig(
        llm_base_url="https://api.groq.com/openai/v1",
        llm_api_key="test-key",
        llm_model="llama-3.3-70b-versatile",
    )

    fake_response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content='{"status": "GREEN", "confidence": 0.88, "evidence_quote": "open to visa transfer", "reason": "Company supports visa transfers."}'
                )
            )
        ]
    )

    with patch("app.classifiers.visa_classifier.AsyncOpenAI") as mock_openai:
        mock_client = mock_openai.return_value
        mock_client.chat.completions.create = AsyncMock(return_value=fake_response)

        res = await clf.classify(
            "Staff Engineer",
            "CloudCo",
            "We are open to visa transfer for strong distributed systems engineers.",
            cfg,
        )

    assert res.status == VisaStatus.GREEN
    assert res.method == "llm"
    assert res.evidence_quote == "open to visa transfer"
    assert res.confidence == 0.88
