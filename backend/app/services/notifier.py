import logging
from typing import Optional

import httpx

from app.models.job import JobListing

logger = logging.getLogger(__name__)


class Notifier:
    """Dispatches optional webhook alerts (ntfy.sh, Discord, or generic JSON webhook)."""

    async def send_job_alert(
        self, webhook_url: Optional[str], job: JobListing
    ) -> bool:
        if not webhook_url:
            return False

        status = job.visa_classification.status.value
        quote = job.visa_classification.evidence_quote or job.visa_classification.reason
        title = f"[{status}] {job.title} — {job.company}"
        body = f"{job.location}\nReason: {quote}\n{job.job_url}"
        return await self._post(webhook_url, title, body, priority="default")

    async def send_challenge_alert(
        self, webhook_url: Optional[str], novnc_url: str, reason: str
    ) -> bool:
        if not webhook_url:
            return False

        title = "LinkedIn Check Required — Scanner Paused"
        body = (
            f"{reason}\n"
            f"Open noVNC to verify in your private browser: {novnc_url}\n"
            f"Then click 'Resume Scanning' in the dashboard."
        )
        return await self._post(webhook_url, title, body, priority="high")

    async def _post(
        self, webhook_url: str, title: str, body: str, priority: str = "default"
    ) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                if "ntfy" in webhook_url:
                    resp = await client.post(
                        webhook_url,
                        content=body.encode("utf-8"),
                        headers={"Title": title, "Priority": priority},
                    )
                else:
                    resp = await client.post(
                        webhook_url,
                        json={"title": title, "content": f"**{title}**\n{body}"},
                    )
                resp.raise_for_status()
                return True
        except Exception as exc:
            logger.warning("Webhook notification failed: %s", exc)
            return False
