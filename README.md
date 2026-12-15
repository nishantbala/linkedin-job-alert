# LinkedIn H1B Job Alert & Classifier

Self-hosted Web App, REST API, and MCP Server for classifying LinkedIn job postings for an H1B candidate (**GREEN** = sponsorship available, **RED** = no sponsorship / citizen / clearance, **AMBER** = not mentioned), designed to run on a **64-bit Raspberry Pi** home lab.

## Key Features
- **Private Browser Agent**: Playwright + persistent Chromium profile runs inside your Raspberry Pi. LinkedIn credentials and cookies never leave your home server and are never exposed to Groq, OpenRouter, Claude, or Gemini.
- **Option B Human-in-the-Loop (`noVNC`)**: If LinkedIn shows *"Are you a Human?"* or a login checkpoint, the agent pauses cleanly and notifies you. Open `http://<pi-ip>:6080/vnc.html` to solve it in the Pi's browser, then click **Resume Scanning**.
- **OpenAI-Compatible Classifier**: Deterministic rules + Groq (or OpenRouter / any OpenAI-compatible API) with exact `evidence_quote` extraction.
- **Phase 2 Ready**: Modular `ClassifierPipeline` with `SkillFitClassifier` stubbed for future resume-matching.
- **MCP Server**: `mcp_server/server.py` wraps the REST API for Claude/Gemini/Antigravity without exposing credentials.

## Quick Start (Raspberry Pi 64-bit)
1. Copy `.env.example` to `.env` and fill in `API_KEY`, `LLM_API_KEY`, and `NOVNC_URL`.
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Open `http://<pi-ip>:8000` in your browser, connect with your `API_KEY`, and click **Open noVNC Browser** to sign into LinkedIn once.
4. Configure your Dallas, TX search profiles and click **Scan Now**.

## Running Tests Locally
```bash
pip install -r backend/requirements.txt
pytest backend/tests
```
