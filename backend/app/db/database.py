import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Set

from app.models.config import (
    SearchProfile,
    SearchProfileCreate,
    SessionState,
    SessionStatus,
    SystemConfig,
)
from app.models.job import (
    JobListing,
    SkillFitClassification,
    UserJobState,
    VisaClassification,
    VisaStatus,
)
from app.settings import settings


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe SQLite persistence for jobs, search profiles, config, and session state."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path or settings.database_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT NOT NULL,
                    job_url TEXT NOT NULL,
                    description TEXT NOT NULL,
                    search_profile_id INTEGER,
                    visa_status TEXT NOT NULL,
                    visa_json TEXT NOT NULL,
                    skill_status TEXT NOT NULL,
                    skill_json TEXT NOT NULL,
                    user_state TEXT NOT NULL DEFAULT 'NEW',
                    notes TEXT,
                    discovered_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS search_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    location TEXT NOT NULL,
                    work_modes TEXT NOT NULL,
                    experience_levels TEXT NOT NULL,
                    posted_within_hours INTEGER NOT NULL DEFAULT 24,
                    enabled INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS system_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS session_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    last_checked_at TEXT,
                    last_successful_scan_at TEXT
                );
                """
            )
            self._conn.commit()
            self._seed_defaults()

    def _seed_defaults(self) -> None:
        cur = self._conn.cursor()
        if cur.execute("SELECT COUNT(*) FROM system_config").fetchone()[0] == 0:
            default_cfg = SystemConfig(
                llm_base_url=settings.llm_base_url,
                llm_api_key=settings.llm_api_key or None,
                llm_model=settings.llm_model,
            )
            cur.execute(
                "INSERT INTO system_config (id, config_json) VALUES (1, ?)",
                (default_cfg.model_dump_json(),),
            )
        if cur.execute("SELECT COUNT(*) FROM session_state").fetchone()[0] == 0:
            default_sess = SessionState()
            cur.execute(
                "INSERT INTO session_state (id, status, message, last_checked_at, last_successful_scan_at) VALUES (1, ?, ?, NULL, NULL)",
                (default_sess.status.value, default_sess.message),
            )
        if cur.execute("SELECT COUNT(*) FROM search_profiles").fetchone()[0] == 0:
            default_profile = SearchProfileCreate(
                name="Dallas Software Engineer",
                keywords="Software Engineer",
                location="Dallas, Texas, United States",
            )
            cur.execute(
                """
                INSERT INTO search_profiles
                (name, keywords, location, work_modes, experience_levels, posted_within_hours, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    default_profile.name,
                    default_profile.keywords,
                    default_profile.location,
                    json.dumps(default_profile.work_modes),
                    json.dumps(default_profile.experience_levels),
                    default_profile.posted_within_hours,
                    1,
                ),
            )
        self._conn.commit()

    # --- Jobs ---

    def get_known_job_ids(self) -> Set[str]:
        with self._lock:
            rows = self._conn.execute("SELECT job_id FROM jobs").fetchall()
            return {r["job_id"] for r in rows}

    def upsert_job(self, job: JobListing) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (
                    job_id, title, company, location, job_url, description,
                    search_profile_id, visa_status, visa_json, skill_status, skill_json,
                    user_state, notes, discovered_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    title = excluded.title,
                    company = excluded.company,
                    location = excluded.location,
                    description = excluded.description,
                    visa_status = excluded.visa_status,
                    visa_json = excluded.visa_json,
                    skill_status = excluded.skill_status,
                    skill_json = excluded.skill_json,
                    updated_at = excluded.updated_at
                """,
                (
                    job.job_id,
                    job.title,
                    job.company,
                    job.location,
                    job.job_url,
                    job.description,
                    job.search_profile_id,
                    job.visa_classification.status.value,
                    job.visa_classification.model_dump_json(),
                    job.skill_classification.status.value,
                    job.skill_classification.model_dump_json(),
                    job.user_state.value,
                    job.notes,
                    job.discovered_at.isoformat(),
                    job.updated_at.isoformat(),
                ),
            )
            self._conn.commit()

    def _row_to_job(self, row: sqlite3.Row) -> JobListing:
        return JobListing(
            job_id=row["job_id"],
            title=row["title"],
            company=row["company"],
            location=row["location"],
            job_url=row["job_url"],
            description=row["description"],
            search_profile_id=row["search_profile_id"],
            visa_classification=VisaClassification.model_validate_json(row["visa_json"]),
            skill_classification=SkillFitClassification.model_validate_json(row["skill_json"]),
            user_state=UserJobState(row["user_state"]),
            notes=row["notes"],
            discovered_at=datetime.fromisoformat(row["discovered_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def list_jobs(
        self,
        visa_statuses: Optional[List[VisaStatus]] = None,
        user_state: Optional[UserJobState] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[JobListing]:
        clauses: List[str] = []
        params: List[object] = []

        if visa_statuses:
            placeholders = ",".join("?" for _ in visa_statuses)
            clauses.append(f"visa_status IN ({placeholders})")
            params.extend(s.value for s in visa_statuses)

        if user_state:
            clauses.append("user_state = ?")
            params.append(user_state.value)

        if search:
            clauses.append("(title LIKE ? OR company LIKE ? OR location LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM jobs {where} ORDER BY discovered_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
            return [self._row_to_job(r) for r in rows]

    def get_job(self, job_id: str) -> Optional[JobListing]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return self._row_to_job(row) if row else None

    def update_job_user_fields(
        self,
        job_id: str,
        user_state: Optional[UserJobState] = None,
        notes: Optional[str] = None,
    ) -> Optional[JobListing]:
        existing = self.get_job(job_id)
        if not existing:
            return None
        new_state = user_state or existing.user_state
        new_notes = notes if notes is not None else existing.notes
        now = _utcnow_iso()
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET user_state = ?, notes = ?, updated_at = ? WHERE job_id = ?",
                (new_state.value, new_notes, now, job_id),
            )
            self._conn.commit()
        return self.get_job(job_id)

    # --- Search Profiles ---

    def _row_to_profile(self, row: sqlite3.Row) -> SearchProfile:
        return SearchProfile(
            id=row["id"],
            name=row["name"],
            keywords=row["keywords"],
            location=row["location"],
            work_modes=json.loads(row["work_modes"]),
            experience_levels=json.loads(row["experience_levels"]),
            posted_within_hours=row["posted_within_hours"],
            enabled=bool(row["enabled"]),
        )

    def list_search_profiles(self, only_enabled: bool = False) -> List[SearchProfile]:
        sql = "SELECT * FROM search_profiles"
        if only_enabled:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY id ASC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
            return [self._row_to_profile(r) for r in rows]

    def create_search_profile(self, profile: SearchProfileCreate) -> SearchProfile:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO search_profiles
                (name, keywords, location, work_modes, experience_levels, posted_within_hours, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.name,
                    profile.keywords,
                    profile.location,
                    json.dumps(profile.work_modes),
                    json.dumps(profile.experience_levels),
                    profile.posted_within_hours,
                    int(profile.enabled),
                ),
            )
            self._conn.commit()
            new_id = cur.lastrowid
            row = self._conn.execute(
                "SELECT * FROM search_profiles WHERE id = ?", (new_id,)
            ).fetchone()
            return self._row_to_profile(row)

    def update_search_profile(
        self, profile_id: int, profile: SearchProfileCreate
    ) -> Optional[SearchProfile]:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE search_profiles
                SET name = ?, keywords = ?, location = ?, work_modes = ?,
                    experience_levels = ?, posted_within_hours = ?, enabled = ?
                WHERE id = ?
                """,
                (
                    profile.name,
                    profile.keywords,
                    profile.location,
                    json.dumps(profile.work_modes),
                    json.dumps(profile.experience_levels),
                    profile.posted_within_hours,
                    int(profile.enabled),
                    profile_id,
                ),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            row = self._conn.execute(
                "SELECT * FROM search_profiles WHERE id = ?", (profile_id,)
            ).fetchone()
            return self._row_to_profile(row)

    def delete_search_profile(self, profile_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM search_profiles WHERE id = ?", (profile_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    # --- System Config ---

    def get_system_config(self) -> SystemConfig:
        with self._lock:
            row = self._conn.execute(
                "SELECT config_json FROM system_config WHERE id = 1"
            ).fetchone()
            return SystemConfig.model_validate_json(row["config_json"])

    def update_system_config(self, cfg: SystemConfig) -> SystemConfig:
        existing = self.get_system_config()
        # Preserve existing API key if the update omits it
        if cfg.llm_api_key is None:
            cfg.llm_api_key = existing.llm_api_key
        with self._lock:
            self._conn.execute(
                "UPDATE system_config SET config_json = ? WHERE id = 1",
                (cfg.model_dump_json(),),
            )
            self._conn.commit()
        return cfg

    # --- Session State ---

    def get_session_state(self) -> SessionState:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM session_state WHERE id = 1"
            ).fetchone()
            return SessionState(
                status=SessionStatus(row["status"]),
                message=row["message"],
                last_checked_at=(
                    datetime.fromisoformat(row["last_checked_at"])
                    if row["last_checked_at"]
                    else None
                ),
                last_successful_scan_at=(
                    datetime.fromisoformat(row["last_successful_scan_at"])
                    if row["last_successful_scan_at"]
                    else None
                ),
            )

    def update_session_state(
        self,
        status: SessionStatus,
        message: str,
        mark_scan_success: bool = False,
    ) -> SessionState:
        now = _utcnow_iso()
        with self._lock:
            if mark_scan_success:
                self._conn.execute(
                    """
                    UPDATE session_state
                    SET status = ?, message = ?, last_checked_at = ?, last_successful_scan_at = ?
                    WHERE id = 1
                    """,
                    (status.value, message, now, now),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE session_state
                    SET status = ?, message = ?, last_checked_at = ?
                    WHERE id = 1
                    """,
                    (status.value, message, now),
                )
            self._conn.commit()
        return self.get_session_state()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
