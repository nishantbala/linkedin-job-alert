# LinkedIn H1B Job Alert & Classifier — Approved Implementation Plan

## Goal Description

Build a **single-server, self-hosted Web App + REST API + MCP Server** for an H1B candidate in **Dallas, TX**, packaged for a **Raspberry Pi home lab** (64-bit `aarch64` / `x86_64` Docker Compose).
- **Private Browser Agent (Playwright + Xvfb + noVNC)**: Runs completely privately on the Raspberry Pi. LinkedIn credentials and session cookies stay inside the Pi's persistent browser profile and are **never** exposed to Groq, OpenRouter, Claude, Gemini, or any external LLM.
- **Human-in-the-Loop Challenge Resolution (Option B — noVNC)**: When LinkedIn prompts *"Are you a Human?"* or `/checkpoint/challenge`, the agent immediately aborts, marks `session_status = CHALLENGE_REQUIRED`, and sends an alert. Vasant opens the private `noVNC` browser tab (`http://<pi-ip>:6080`), solves the check directly in the Pi's browser session (preserving IP and fingerprint), and clicks **Resume** in the Web App.
- **Visa Sponsorship Classifier (Phase 1)**: Hybrid deterministic rules + **Groq / any OpenAI-compatible LLM API** classifying jobs into:
  - **GREEN** — Visa sponsorship available
  - **RED** — Visa sponsorship not available (or US Citizen / GC / clearance required)
  - **AMBER** — Visa sponsorship not mentioned
- **Phase 2 Ready**: Modular `ClassifierPipeline` with a stubbed `SkillFitClassifier` so resume/skill matching can be enabled later without changing ingestion, storage, or API/MCP contracts.
- **Delivery**: Initialized as a **git repository with a dedicated feature branch** (`feat/initial-implementation`). **No deployment will be performed.**

---

## Architecture

```mermaid
flowchart LR
    subgraph RPi["Raspberry Pi Home Lab (64-bit Docker Compose)"]
        NOVNC["Xvfb + x11vnc + noVNC\n(Private Port 6080 for Human Login/Captcha)"] <--> BA["Playwright Browser Agent\n(Persistent Profile, Challenge Guard)"]
        SCHED["APScheduler\n(Configurable Interval)"] --> BA
        BA -->|"Job Title, Company, JD"| DB[("SQLite\nJobs, Configs, Profiles")]
        DB -->|"Unclassified Jobs"| PIPE["ClassifierPipeline"]
        PIPE -->|"Stage 1: Rules/Regex"| PIPE
        API["FastAPI Backend\n(REST API + Auth)"] <--> DB
        WEB["Web App Dashboard\n(Green / Amber / Red + Config UI)"] <--> API
        MCP["MCP Server\n(FastMCP Wrapper)"] <-->|"Local HTTP + API Key"| API
        NOTIF["Webhook Notifier\n(Optional ntfy.sh / Discord)"] <--> DB
    end

    PIPE <-->|"Stage 2: Job Text Only\n(OpenAI-Compatible API)"| LLM["Groq / OpenRouter / OpenAI-Compatible"]
    MCP <-->|"MCP Tools\n(No Credentials Exposed)"| AI["Claude / Gemini / Antigravity"]
```

---

## Approved Implementation Scope

### 1. Git Repository & Branching
- Initialize `git` in `c:\Users\nisha\Documents\antigravity\linkedin-job-alert`.
- Create `.gitignore` (excluding `.env`, `data/`, `browser_profile/`, `__pycache__/`, `.venv/`).
- Commit all implementation files on branch `feat/initial-implementation`.

---

### 2. Core Data Models & Configuration (`backend/app/models/`)

#### [NEW] `backend/app/models/job.py`
- `VisaStatus` (`GREEN`, `RED`, `AMBER`, `CLASSIFICATION_PENDING`)
- `SkillFitStatus` (`FIT`, `PARTIAL`, `NOT_FIT`, `PENDING`) for Phase 2
- `VisaClassification`, `SkillFitClassification`, and `JobListing` Pydantic/SQLAlchemy models.

#### [NEW] `backend/app/models/config.py`
- `SearchProfile`: configurable `name`, `keywords`, `location` (default `"Dallas, Texas, United States"`), `work_modes`, `experience_levels`, `posted_within_hours`, `enabled`.
- `SystemConfig`: configurable `scan_interval_minutes`, `max_jobs_per_scan` (default `20`), `llm_base_url` (default `"https://api.groq.com/openai/v1"`), `llm_api_key`, `llm_model` (default `"llama-3.3-70b-versatile"`), `notify_webhook_url`, `enable_skill_classifier` (default `False`).

---

### 3. Modular Classifier Pipeline (`backend/app/classifiers/`)

#### [NEW] `backend/app/classifiers/base.py`
- `BaseClassifier` abstract interface for pluggable classifiers.

#### [NEW] `backend/app/classifiers/visa_classifier.py`
- **Stage 1 (Deterministic Rules)**: Regex checks for explicit disqualifiers (`"security clearance"`, `"us citizen only"`, `"without sponsorship"`, `"no h1b"`, `"unable to sponsor"`) -> `RED`, and explicit sponsorship (`"h1b sponsorship available"`, `"visa sponsorship offered"`, `"will sponsor"`) -> `GREEN`.
- **Stage 2 (OpenAI-Compatible LLM)**: Uses `openai.AsyncOpenAI(base_url=config.llm_base_url, api_key=...)` with JSON output to classify nuanced/ambiguous descriptions and return `{ "status", "confidence", "evidence_quote", "reason" }`.

#### [NEW] `backend/app/classifiers/skill_classifier.py`
- Phase 2 stub implementing `BaseClassifier` for resume/skill matching when `enable_skill_classifier=True`.

---

### 4. Private Browser Agent & Option B noVNC Challenge Guard (`backend/app/agent/`)

#### [NEW] `backend/app/agent/linkedin_agent.py`
- Connects to persistent Chromium profile inside the `Xvfb` display (`DISPLAY=:99`) so Vasant can view/interact with the exact same browser via `noVNC` (`http://<pi-ip>:6080`).
- **Challenge Guard**: Detects `/checkpoint/challenge`, `/uas/login`, or `"Are you a human"` prompts, aborts the scan immediately without retry loops, updates `session_status = CHALLENGE_REQUIRED`, and triggers a webhook notification if configured.
- Deduplicates `job_id`s against SQLite before opening job descriptions, enforces randomized 3–7s delays and `max_jobs_per_scan`, and closes the browser context after each scan to keep Raspberry Pi idle RAM low.

---

### 5. FastAPI Backend, Web Dashboard & Scheduler (`backend/app/`)

#### [NEW] `backend/app/api/routes.py`
- `X-API-Key` protected endpoints:
  - `GET /api/jobs`, `GET /api/jobs/{job_id}`, `PATCH /api/jobs/{job_id}` (bookmark/dismiss/notes)
  - `GET /api/config`, `PUT /api/config`
  - `GET /api/search-profiles`, `POST /api/search-profiles`, `PUT /api/search-profiles/{id}`, `DELETE /api/search-profiles/{id}`
  - `GET /api/session/status`, `POST /api/session/resume` (resets `CHALLENGE_REQUIRED` -> `ACTIVE` after Vasant solves the prompt in noVNC)
  - `POST /api/agent/run`, `GET /api/agent/status`

#### [NEW] `backend/app/services/notifier.py`
- Optional webhook notifier (`ntfy.sh` / Discord / generic JSON webhook) for new `GREEN` jobs and `CHALLENGE_REQUIRED` alerts.

#### [NEW] `backend/app/scheduler.py`
- APScheduler interval job reading `scan_interval_minutes` dynamically from `SystemConfig`.

#### [NEW] `backend/app/web/index.html`
- Clean single-page Web Dashboard (Tailwind + Alpine.js) with:
  - Color-coded job feed (`GREEN`, `AMBER`, `RED`), search/filter tabs, evidence quote display, and "Open in LinkedIn" links.
  - Session Health banner with direct **Open noVNC Browser** link and **Resume Scanning** button.
  - Settings & Search Profiles editor (Groq/OpenRouter URL & model, scan interval, Dallas/remote search profiles).

---

### 6. MCP Server Wrapper (`mcp_server/`)

#### [NEW] `mcp_server/server.py`
- Python `FastMCP` server wrapping the FastAPI endpoints (`list_jobs`, `get_job_details`, `trigger_job_scan`, `manage_search_profiles`, `get_session_health`) without ever accessing LinkedIn credentials or cookies.

---

### 7. Docker & Raspberry Pi Packaging

#### [NEW] `Dockerfile`, `docker-compose.yml`, `entrypoint.sh`, `.env.example`, `README.md`
- ARM64/x86_64 compatible image with Python, Playwright/Chromium, `Xvfb`, `x11vnc`, and `noVNC` (port `6080`).
- Single-worker FastAPI configuration tuned for Raspberry Pi memory limits.

---

## Verification Plan

### Automated Tests
1. **Visa Classifier Tests (`pytest backend/tests/test_visa_classifier.py`)**:
   - Deterministic rule tests (Green, Red, Clearance, Negation edge cases).
   - Mocked Groq/OpenAI-compatible LLM JSON response tests and error fallback tests.
2. **Challenge Guard & API Tests (`pytest backend/tests/test_api_and_agent.py`)**:
   - Mocked `/checkpoint/challenge` detection -> verifies immediate abort, `CHALLENGE_REQUIRED` state, and `/api/session/resume`.
   - SearchProfile CRUD, job deduplication, status filtering, and API key enforcement.
3. **Git Verification**:
   - Verify `git status` is clean on branch `feat/initial-implementation` with no secrets or `.env` committed.
