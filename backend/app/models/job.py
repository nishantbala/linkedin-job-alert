from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class VisaStatus(str, Enum):
    GREEN = "GREEN"
    RED = "RED"
    AMBER = "AMBER"
    CLASSIFICATION_PENDING = "CLASSIFICATION_PENDING"


class SkillFitStatus(str, Enum):
    FIT = "FIT"
    PARTIAL = "PARTIAL"
    NOT_FIT = "NOT_FIT"
    PENDING = "PENDING"


class UserJobState(str, Enum):
    NEW = "NEW"
    BOOKMARKED = "BOOKMARKED"
    DISMISSED = "DISMISSED"
    APPLIED = "APPLIED"


class VisaClassification(BaseModel):
    status: VisaStatus
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_quote: Optional[str] = None
    reason: str
    method: str = "hybrid"  # "rules", "llm", or "fallback"


class SkillFitClassification(BaseModel):
    status: SkillFitStatus = SkillFitStatus.PENDING
    match_score: Optional[int] = Field(default=None, ge=0, le=100)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    summary: Optional[str] = None


class JobListing(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    job_url: str
    description: str
    search_profile_id: Optional[int] = None
    visa_classification: VisaClassification
    skill_classification: SkillFitClassification = Field(
        default_factory=SkillFitClassification
    )
    user_state: UserJobState = UserJobState.NEW
    notes: Optional[str] = None
    discovered_at: datetime
    updated_at: datetime


class JobUpdateRequest(BaseModel):
    user_state: Optional[UserJobState] = None
    notes: Optional[str] = None
