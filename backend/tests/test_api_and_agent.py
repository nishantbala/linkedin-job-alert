from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.agent.linkedin_agent import build_linkedin_search_url, detect_challenge
from app.db.database import Database
from app.main import create_app
from app.models.config import SearchProfile, SessionStatus
from app.models.job import JobListing, VisaClassification, VisaStatus
from app.settings import settings


def test_detect_challenge_by_url_and_text():
    assert detect_challenge("https://www.linkedin.com/checkpoint/challenge/123", "") is not None
    assert detect_challenge("https://www.linkedin.com/jobs/", "Let's do a quick security check") is not None
    assert detect_challenge("https://www.linkedin.com/jobs/", "Are you a human?") is not None
    assert detect_challenge("https://www.linkedin.com/jobs/view/999/", "Senior Python Developer") is None


def test_build_linkedin_search_url():
    profile = SearchProfile(
        id=1,
        name="Dallas SWE",
        keywords="Python Engineer",
        location="Dallas, Texas, United States",
        work_modes=["onsite", "hybrid"],
        experience_levels=["associate", "mid_senior"],
        posted_within_hours=24,
        enabled=True,
    )
    url = build_linkedin_search_url(profile)
    assert "keywords=Python+Engineer" in url
    assert "f_TPR=r86400" in url
    assert "f_WT=1,3" in url
    assert "f_E=3,4" in url


def test_api_jobs_config_and_session_resume(tmp_path):
    db_path = tmp_path / "test_jobs.db"
    app = create_app(db_path=db_path, enable_scheduler=False)
    headers = {"X-API-Key": settings.api_key}

    # Seed one GREEN and one RED job directly
    db = Database(db_path=db_path)
    now = datetime.now(timezone.utc)
    db.upsert_job(
        JobListing(
            job_id="1001",
            title="Python Engineer",
            company="VisaFriendly LLC",
            location="Dallas, TX",
            job_url="https://www.linkedin.com/jobs/view/1001/",
            description="H1B sponsorship available.",
            visa_classification=VisaClassification(
                status=VisaStatus.GREEN,
                confidence=0.95,
                evidence_quote="H1B sponsorship available",
                reason="Explicitly offers sponsorship",
                method="rules",
            ),
            discovered_at=now,
            updated_at=now,
        )
    )
    db.update_session_state(SessionStatus.CHALLENGE_REQUIRED, "Human check triggered")
    db.close()

    with TestClient(app) as client:
        # Unauthorized without API key
        assert client.get("/api/jobs").status_code == 401

        # Filter GREEN jobs
        resp = client.get("/api/jobs?visa_status=GREEN", headers=headers)
        assert resp.status_code == 200
        jobs = resp.json()
        assert len(jobs) == 1
        assert jobs[0]["job_id"] == "1001"

        # Config masks API key
        cfg_resp = client.get("/api/config", headers=headers)
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["llm_api_key"] is None

        # Session status & resume
        sess_resp = client.get("/api/session/status", headers=headers)
        assert sess_resp.json()["status"] == "CHALLENGE_REQUIRED"

        resume_resp = client.post("/api/session/resume", headers=headers)
        assert resume_resp.status_code == 200
        assert resume_resp.json()["status"] == "ACTIVE"
