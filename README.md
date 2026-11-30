# AutoTube AI

A local-first script-to-video studio. The project favors open-source, self-hosted tools and reports provider availability honestly. No paid API is required for the development foundation.

## Phase 1 status

- [x] Monorepo foundation (Next.js + TypeScript frontend, FastAPI backend)
- [x] Responsive landing page and project identity
- [x] API health endpoint and interactive API documentation
- [x] Environment template and generated-file exclusions
- [ ] Phase 2: dashboard, studio, project API, and live frontend connection
- [ ] Phase 3: local language-model adapter and scene planning
- [ ] Phase 4+: video, audio, subtitles, and rendering after capability checks

Phase 1 does not generate a video. The landing page describes the intended workflow; actual model-backed features will appear only after compatible engines are configured and checked.

## Requirements

- Node.js 20.9+ and npm
- Python 3.10+
- PowerShell on Windows, or equivalent shell commands below

## Run locally

Terminal 1, frontend:

```powershell
cd frontend
npm install
npm run dev
```

Terminal 2, backend (from the repository root):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks activating the virtual environment, run the backend without activation:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Open http://localhost:3000 for the site, http://localhost:8000/api/health for health, and http://localhost:8000/docs for API docs. Frontend and backend start separately in Phase 1.

## Configuration

Copy `.env.example` to `.env` to configure optional local services in later phases. Keep credentials out of source control. The current health endpoint reports provider engines as `not_configured`; it does not probe or claim that Ollama or ComfyUI is running.

## Local machine checked for this foundation

Windows 11, Node.js 24.21.0, npm 11.19.0, Python 3.13.9, Intel i5-12450H, 16 GiB RAM, NVIDIA RTX 2050 with 4 GiB VRAM. No FFmpeg command was found on PATH. FastAPI dependencies are installed in the backend project virtual environment. A 4 GiB GPU is a constrained target for video models; model selection will require a separate license and VRAM compatibility check. No weights are downloaded automatically.

## Phase 1 verification

The Next.js production build completed on Next.js 16.4.6, and `npm audit` reported zero vulnerabilities. The frontend development server responded with HTTP 200 and the expected landing-page content. The FastAPI `/api/health` endpoint returned HTTP 200 and reports AI/video providers as `not_configured`. No AI, video, or audio generation is implemented in Phase 1. The development servers are running at http://localhost:3000 and http://localhost:8000.

## Stage 3A: free-only cloud video foundation

Public cloud generation is disabled by default. The backend has an async provider contract for availability, capabilities, text-to-video, image-to-video, job status, and video retrieval. Provider output must contain a structurally valid MP4 (`ftyp`, `moov`, and `mdat`) before it can be returned to a caller.

Configuration variables:

- `VIDEO_CLOUD_ENABLED=false` explicitly keeps cloud generation disabled.
- `VIDEO_CLOUD_PROVIDER=none` selects no cloud provider.
- `VIDEO_CLOUD_API_KEY=` is reserved for a provider credential; keep any value in the backend environment only. The status API never returns it.

Stage 3A intentionally has an empty verified-free provider allowlist. The backend rejects paid providers and any provider not explicitly added to that allowlist. Before enabling a provider, verify its current free-tier terms, quotas, commercial/public-hosting eligibility, and reference-image support from authoritative provider documentation, then record that review and add a provider implementation and ID to the allowlist. Merely setting a provider name or API key does not establish free eligibility.

The existing ComfyUI integration remains available for local development only and is reported as ineligible for public cloud use. It is disabled when `APP_ENV=production`. No cloud provider is currently configured, and public cloud video generation is not available in this stage. The status is exposed as `video_cloud` in `GET /api/providers` while the existing `video` response is retained for compatibility. Provider-independent async request, status, and validated retrieval endpoints are available at `POST /api/video/cloud/jobs/text`, `POST /api/video/cloud/jobs/image`, `GET /api/video/cloud/jobs/{provider_job_id}`, and `GET /api/video/cloud/jobs/{provider_job_id}/video`; generation endpoints return `VIDEO_PROVIDER_NOT_CONFIGURED` until an eligible provider is registered and configured.

Current limitations: no cloud provider implementation or credentials are included. Stage 3A's provider allowlist remains empty and cloud generation remains disabled.

## Stage 3B: accounts, project ownership, and cloud quota foundation

- Registration and login are available at `POST /api/auth/register` and `POST /api/auth/login`; `GET /api/auth/me` returns the signed-in user's safe profile. Registration requires a valid email and a 12+ character password containing a letter and number. Passwords are stored as Argon2 hashes. Login returns a short-lived bearer token.
- Set `AUTH_SECRET_KEY` to a random secret at least 32 characters long. Production startup fails without it. `AUTH_ACCESS_TOKEN_MINUTES` controls token lifetime (default 30), `AUTH_PASSWORD_MIN_LENGTH` controls the minimum password length (default 12; cannot be set below 12), and `VIDEO_MONTHLY_SUCCESS_QUOTA` sets the per-user monthly successful cloud-job limit (default 2).
- New projects are owned by their creator. Authenticated users only see their own projects, local jobs, and scenes. For backwards-compatible local development, unauthenticated requests can access only legacy/unowned projects while `APP_ENV=development`; production project and job routes require authentication. Cloud-generation endpoints always require authentication and an owned `project_id`.
- SQLite startup applies an additive versioned migration for nullable `projects.owner_id`; existing project rows are preserved as unowned. New user, monthly quota, and cloud job tables are created from SQLAlchemy metadata. Successful jobs count in the UTC calendar month when they were reserved; failed submissions release the reservation.
- Cloud jobs persist owner, project, provider, status, timestamps, failure code, output reference, and quota state. `GET /api/video/cloud/job-records` and `GET /api/video/cloud/job-records/{id}` return only the signed-in user's records. Video downloads are served only after the provider output passes MP4 structure validation and the file is stored successfully.
- Public deployment must rate-limit `POST /api/auth/register` and `POST /api/auth/login` at the reverse proxy/ingress. See [docs/security.md](docs/security.md) for a minimal Nginx integration example. This repository does not trust client-supplied forwarded IP headers for application-level rate limiting.

Cloud generation is still unavailable: `VIDEO_CLOUD_ENABLED=false`, the verified-free provider allowlist is empty, and no provider credentials are supplied. Stage 3B does not activate generation.

## Stage 3C: frontend account and dashboard

- The Next.js app provides `/register`, `/login`, and `/dashboard`. `/studio` and `/projects` require a valid backend session; unauthenticated visits redirect to sign in.
- Browser API requests go through same-origin `/api/backend/*` Route Handlers. Login exchanges credentials with FastAPI and stores its short-lived bearer token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` in production). The token is not returned to browser JavaScript or stored in localStorage. Set `BACKEND_API_BASE_URL` for the Next.js server (default `http://localhost:8000/api`).
- The BFF verifies the request Origin on writes. Use HTTPS in production. The backend JWT expires after `AUTH_ACCESS_TOKEN_MINUTES` (default 30); an expired token is rejected by FastAPI and the session cookie is cleared on API 401 responses. Logout deletes the browser cookie. The backend has no token-revocation endpoint, so a token copied out of process remains valid until its expiration; the HttpOnly cookie prevents normal browser scripts from reading it.
- The dashboard reads `/api/auth/me`, `/api/auth/usage`, `/api/projects`, `/api/video/cloud/job-records`, and `/api/providers`. Quota values and job history are returned by the backend and are not mocked. Cloud generation is shown as unavailable using the provider status API while disabled.
