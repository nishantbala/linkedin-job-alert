import asyncio
import logging
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote_plus

from app.classifiers.pipeline import ClassifierPipeline
from app.db.database import Database
from app.models.config import SearchProfile, SessionStatus, SystemConfig
from app.models.job import JobListing, UserJobState
from app.services.notifier import Notifier
from app.settings import settings

logger = logging.getLogger(__name__)

WORK_MODE_CODES = {"onsite": "1", "remote": "2", "hybrid": "3"}
EXPERIENCE_CODES = {
    "internship": "1",
    "entry": "2",
    "associate": "3",
    "mid_senior": "4",
    "director": "5",
    "executive": "6",
}

CHALLENGE_URL_MARKERS = (
    "/checkpoint/challenge",
    "/checkpoint/lg/",
    "/uas/login",
    "/authwall",
)

CHALLENGE_TEXT_MARKERS = (
    "are you a human",
    "let's do a quick security check",
    "quick verification",
    "unusual activity",
    "sign in to view",
)


def detect_challenge(url: str, body_text: str) -> Optional[str]:
    """Return a challenge reason if LinkedIn is prompting for login or human verification."""
    lower_url = (url or "").lower()
    for marker in CHALLENGE_URL_MARKERS:
        if marker in lower_url:
            return f"LinkedIn redirected to {marker}"

    lower_body = (body_text or "").lower()
    for phrase in CHALLENGE_TEXT_MARKERS:
        if phrase in lower_body:
            return f"LinkedIn verification prompt detected ('{phrase}')"

    return None


def build_linkedin_search_url(profile: SearchProfile) -> str:
    """Build a LinkedIn Jobs search URL from a configurable SearchProfile."""
    params = [
        f"keywords={quote_plus(profile.keywords)}",
        f"location={quote_plus(profile.location)}",
        f"f_TPR=r{profile.posted_within_hours * 3600}",
        "sortBy=DD",
    ]
    wt = [WORK_MODE_CODES[m] for m in profile.work_modes if m in WORK_MODE_CODES]
    if wt:
        params.append(f"f_WT={','.join(wt)}")
    exp = [EXPERIENCE_CODES[e] for e in profile.experience_levels if e in EXPERIENCE_CODES]
    if exp:
        params.append(f"f_E={','.join(exp)}")

    return f"https://www.linkedin.com/jobs/search/?{'&'.join(params)}"


def _extract_job_id(href: str) -> Optional[str]:
    match = re.search(r"/jobs/view/(\d+)", href or "")
    return match.group(1) if match else None


@dataclass
class ScanSummary:
    scanned_profiles: int = 0
    new_jobs_found: int = 0
    green_count: int = 0
    amber_count: int = 0
    red_count: int = 0
    aborted_reason: Optional[str] = None


class LinkedInAgent:
    """Private Playwright browser agent with Challenge Guard and Raspberry Pi RAM discipline."""

    def __init__(
        self,
        db: Database,
        pipeline: Optional[ClassifierPipeline] = None,
        notifier: Optional[Notifier] = None,
        profile_dir: Optional[Path] = None,
    ) -> None:
        self.db = db
        self.pipeline = pipeline or ClassifierPipeline()
        self.notifier = notifier or Notifier()
        self.profile_dir = Path(profile_dir or settings.browser_profile_dir)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._running_lock = asyncio.Lock()
        self.is_scanning = False

    async def open_browser_for_login(self) -> None:
        """Open LinkedIn in the persistent noVNC Chromium profile so the user can log in/solve checks."""
        from playwright.async_api import async_playwright

        os.environ.setdefault("DISPLAY", settings.display)
        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=False,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
            # Keep browser open up to 5 minutes for user interaction via noVNC
            for _ in range(60):
                if "linkedin.com/feed" in page.url or "linkedin.com/jobs" in page.url:
                    self.db.update_session_state(
                        SessionStatus.ACTIVE,
                        "LinkedIn session verified via noVNC.",
                    )
                    break
                await asyncio.sleep(5)
            await context.close()

    async def run_scan(self) -> ScanSummary:
        if self._running_lock.locked():
            return ScanSummary(aborted_reason="Scan already in progress")

        async with self._running_lock:
            self.is_scanning = True
            try:
                return await self._execute_scan()
            finally:
                self.is_scanning = False

    async def _execute_scan(self) -> ScanSummary:
        session = self.db.get_session_state()
        if session.status == SessionStatus.CHALLENGE_REQUIRED:
            return ScanSummary(
                aborted_reason="Paused: human verification required in noVNC."
            )

        profiles = self.db.list_search_profiles(only_enabled=True)
        if not profiles:
            return ScanSummary(aborted_reason="No enabled search profiles.")

        config: SystemConfig = self.db.get_system_config()
        known_ids = self.db.get_known_job_ids()
        summary = ScanSummary()

        from playwright.async_api import async_playwright

        os.environ.setdefault("DISPLAY", settings.display)
        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=settings.headless,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()

                for profile in profiles:
                    if summary.new_jobs_found >= config.max_jobs_per_scan:
                        break

                    summary.scanned_profiles += 1
                    search_url = build_linkedin_search_url(profile)
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(random.uniform(2.5, 4.5))

                    body_text = await page.inner_text("body")
                    challenge = detect_challenge(page.url, body_text)
                    if challenge:
                        await self._handle_challenge(config, challenge)
                        summary.aborted_reason = challenge
                        return summary

                    # Collect visible job links
                    links = await page.eval_on_selector_all(
                        "a[href*='/jobs/view/']",
                        "els => els.map(e => ({ href: e.href, text: e.innerText }))",
                    )

                    candidate_ids: List[str] = []
                    seen_in_batch = set()
                    for item in links:
                        jid = _extract_job_id(item.get("href", ""))
                        if jid and jid not in known_ids and jid not in seen_in_batch:
                            seen_in_batch.add(jid)
                            candidate_ids.append(jid)

                    for jid in candidate_ids:
                        if summary.new_jobs_found >= config.max_jobs_per_scan:
                            break

                        job_url = f"https://www.linkedin.com/jobs/view/{jid}/"
                        await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
                        await asyncio.sleep(random.uniform(3.0, 6.5))

                        detail_body = await page.inner_text("body")
                        challenge = detect_challenge(page.url, detail_body)
                        if challenge:
                            await self._handle_challenge(config, challenge)
                            summary.aborted_reason = challenge
                            return summary

                        title = await self._safe_text(page, "h1", default="Unknown Role")
                        company = await self._safe_text(
                            page,
                            ".job-details-jobs-unified-top-card__company-name, a[href*='/company/']",
                            default="Unknown Company",
                        )
                        location = await self._safe_text(
                            page,
                            ".job-details-jobs-unified-top-card__primary-description-container",
                            default=profile.location,
                        )
                        description = await self._safe_text(
                            page,
                            ".jobs-description__content, #job-details",
                            default=detail_body[:5000],
                        )

                        visa_cls, skill_cls = await self.pipeline.run(
                            title=title,
                            company=company,
                            description=description,
                            config=config,
                        )

                        now = datetime.now(timezone.utc)
                        job = JobListing(
                            job_id=jid,
                            title=title.strip(),
                            company=company.strip(),
                            location=location.strip(),
                            job_url=job_url,
                            description=description.strip(),
                            search_profile_id=profile.id,
                            visa_classification=visa_cls,
                            skill_classification=skill_cls,
                            user_state=UserJobState.NEW,
                            discovered_at=now,
                            updated_at=now,
                        )
                        self.db.upsert_job(job)
                        known_ids.add(jid)
                        summary.new_jobs_found += 1

                        status_val = visa_cls.status.value
                        if status_val == "GREEN":
                            summary.green_count += 1
                        elif status_val == "AMBER":
                            summary.amber_count += 1
                        elif status_val == "RED":
                            summary.red_count += 1

                        if status_val in config.notify_on_statuses:
                            await self.notifier.send_job_alert(
                                config.notify_webhook_url, job
                            )

                self.db.update_session_state(
                    SessionStatus.ACTIVE,
                    f"Last scan complete: {summary.new_jobs_found} new jobs.",
                    mark_scan_success=True,
                )
                return summary
            finally:
                # Always close browser to free Raspberry Pi RAM between scans
                await context.close()

    async def _handle_challenge(self, config: SystemConfig, reason: str) -> None:
        logger.warning("Challenge Guard triggered: %s", reason)
        self.db.update_session_state(SessionStatus.CHALLENGE_REQUIRED, reason)
        await self.notifier.send_challenge_alert(
            config.notify_webhook_url, settings.novnc_url, reason
        )

    @staticmethod
    async def _safe_text(page, selector: str, default: str = "") -> str:
        try:
            el = await page.query_selector(selector)
            if el:
                txt = await el.inner_text()
                if txt and txt.strip():
                    return txt.strip()
        except Exception:
            pass
        return default
