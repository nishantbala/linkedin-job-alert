from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class SearchProfileCreate(BaseModel):
    name: str
    keywords: str
    location: str = "Dallas, Texas, United States"
    work_modes: List[str] = Field(default_factory=lambda: ["onsite", "hybrid", "remote"])
    experience_levels: List[str] = Field(
        default_factory=lambda: ["associate", "mid_senior"]
    )
    posted_within_hours: int = Field(default=24, ge=1, le=720)
    enabled: bool = True


class SearchProfile(SearchProfileCreate):
    id: int


class SystemConfig(BaseModel):
    scan_interval_minutes: int = Field(default=180, ge=15, le=1440)
    max_jobs_per_scan: int = Field(default=20, ge=1, le=100)
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: Optional[str] = None  # Falls back to LLM_API_KEY env var
    llm_model: str = "llama-3.3-70b-versatile"
    notify_webhook_url: Optional[str] = None
    notify_on_statuses: List[str] = Field(default_factory=lambda: ["GREEN"])
    enable_skill_classifier: bool = False  # Phase 2 toggle


class SessionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    CHALLENGE_REQUIRED = "CHALLENGE_REQUIRED"
    EXPIRED = "EXPIRED"
    UNINITIALIZED = "UNINITIALIZED"


class SessionState(BaseModel):
    status: SessionStatus = SessionStatus.UNINITIALIZED
    message: str = "Open noVNC to log into LinkedIn once."
    last_checked_at: Optional[datetime] = None
    last_successful_scan_at: Optional[datetime] = None
