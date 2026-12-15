import os
from typing import Optional

import httpx
from mcp.server.fastmcp import FastMCP

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("API_KEY", "change-me-in-production")

mcp = FastMCP("linkedin-h1b-job-alert")


def _headers() -> dict:
    return {"X-API-Key": API_KEY}


@mcp.tool()
async def list_jobs(
    visa_status: Optional[str] = "GREEN,AMBER",
    search: Optional[str] = None,
    limit: int = 20,
) -> list:
    """List classified LinkedIn jobs (GREEN, AMBER, RED) without exposing credentials."""
    params = {"limit": limit}
    if visa_status:
        params["visa_status"] = visa_status
    if search:
        params["search"] = search
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{BACKEND_URL}/api/jobs", params=params, headers=_headers())
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
async def get_job_details(job_id: str) -> dict:
    """Fetch full details and visa classification evidence for a specific LinkedIn job."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{BACKEND_URL}/api/jobs/{job_id}", headers=_headers())
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
async def trigger_job_scan(wait: bool = False) -> dict:
    """Trigger a LinkedIn job scan on the private Raspberry Pi agent."""
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{BACKEND_URL}/api/agent/run",
            params={"wait": str(wait).lower()},
            headers=_headers(),
        )
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
async def manage_search_profiles(
    action: str = "list",
    name: Optional[str] = None,
    keywords: Optional[str] = None,
    location: str = "Dallas, Texas, United States",
    profile_id: Optional[int] = None,
) -> dict | list:
    """List, create, or delete LinkedIn search profiles (action: 'list' | 'create' | 'delete')."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        if action == "list":
            resp = await client.get(f"{BACKEND_URL}/api/search-profiles", headers=_headers())
            resp.raise_for_status()
            return resp.json()
        if action == "create":
            if not name or not keywords:
                raise ValueError("'name' and 'keywords' are required to create a search profile")
            resp = await client.post(
                f"{BACKEND_URL}/api/search-profiles",
                json={"name": name, "keywords": keywords, "location": location},
                headers=_headers(),
            )
            resp.raise_for_status()
            return resp.json()
        if action == "delete":
            if profile_id is None:
                raise ValueError("'profile_id' is required to delete a search profile")
            resp = await client.delete(
                f"{BACKEND_URL}/api/search-profiles/{profile_id}", headers=_headers()
            )
            resp.raise_for_status()
            return resp.json()
        raise ValueError("Unsupported action. Use 'list', 'create', or 'delete'.")


@mcp.tool()
async def get_session_health() -> dict:
    """Check whether the private LinkedIn browser session is ACTIVE or CHALLENGE_REQUIRED."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{BACKEND_URL}/api/session/status", headers=_headers())
        resp.raise_for_status()
        return resp.json()


if __name__ == "__main__":
    mcp.run()
