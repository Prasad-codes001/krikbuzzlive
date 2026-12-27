# Krikbuzz Live

A real-time cricket match centre and fan engagement platform built with **React + TypeScript** (`frontend/`), **FastAPI + SQLAlchemy** (`backend/`), **PostgreSQL**, optional **Redis Pub/Sub**, and grounded **LLM integrations** (Groq with automatic Gemini fallback).

---

## Live Deployment & Links

| Resource | URL |
| :--- | :--- |
| **Live App (Vercel Production)** | https://krikbuzzlive-one.vercel.app |
| **Live Demo Match** | https://krikbuzzlive-one.vercel.app/matches/demo |
| **Backend API (Render)** | https://krikbuzzlive-hwzn.onrender.com |
| **API Health Check** | https://krikbuzzlive-hwzn.onrender.com/api/health |
| **OpenAPI / Swagger Docs** | https://krikbuzzlive-hwzn.onrender.com/docs |
| **GitHub Repository** | https://github.com/Prasad-codes001/krikbuzzlive |
| **Architecture Docs** | [ARCHITECTURE.md](ARCHITECTURE.md) |
| **Frontend API Contract** | [frontend/BACKEND_CONTRACT.md](frontend/BACKEND_CONTRACT.md) |

> **Note for examiners:** Render's free tier spins down after ~15 minutes of inactivity. The first request may take 30–60 seconds to wake the backend and resume the live simulator.

---

## Problem Statement & Overview

Krikbuzz Live solves the challenge of delivering a **reliable, real-time cricket fan experience** where:
- Every simulated delivery is persisted atomically with a strictly increasing sequence number (`seq`).
- Connected clients receive live updates over WebSockets with **gap-free, duplicate-free reconnect replay** from `since=<seq>`.
- Scorecards, overs, run rates, batting/bowling tables, and fall of wickets are derived directly from persisted deliveries.
- Fans compete with locked over-by-over run predictions, chat in real time with rate limiting and AI moderation, and ask match-grounded questions without hallucinated stats.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, React Router 6, Axios, `jwt-decode`, Create React App (`react-scripts 5.0.1`), PWA Manifest & Service Worker, Web Speech API |
| **Backend** | FastAPI 0.111, Uvicorn 0.29, SQLAlchemy 2.0, Alembic, Pydantic v2, `python-jose` (HS256 JWT), `passlib`/`bcrypt`, `httpx`, `websockets`, `redis`, `pywebpush` |
| **Database** | PostgreSQL (production on Render; normalized `postgresql+psycopg2://`) · SQLite (local development & pytest) |
| **Realtime & Scaling** | Native FastAPI WebSockets + `BallOrderBuffer` + optional Redis Pub/Sub (`REDIS_URL`) |
| **AI Providers** | Groq (`qwen/qwen3.8-27b` default), Google Gemini (`gemini-3.5-flash-lite` fallback), OpenRouter (optional) via `AutoFallbackProvider` |
| **Hosting** | Vercel (frontend SPA + `vercel.json` rewrites) · Render (PostgreSQL + Python 3.12 Web Service) |

---

## Architecture Overview

See **[ARCHITECTURE.md](ARCHITECTURE.md)** for the full system diagram, ER data model, WebSocket reconnect/replay sequence diagram, Redis scaling strategy, and design trade-offs.

**High-level flow:**
1. `SimulatorService` persists each delivery to `balls` (monotonic `seq`, `SELECT ... FOR UPDATE`), updates match state, locks/scores predictions, and commits.
2. Committed `ball`, `match`, `prediction`, `prediction_lock`, and `leaderboard` events are published via `WebSocketManager` (and optionally `RedisBus`).
3. Background non-blocking tasks generate async AI commentary (`ai_commentary`), innings summaries (`innings_summaries`), and Web Push wicket notifications (`push_subscriptions`).
4. Clients load initial history from `GET /api/matches/:id/balls?since=0`, connect to `WS /ws?matchId=:id&since=<lastSeq>`, and apply updates atomically through `applyLiveMatch()` with monotonic sequence guards.

---

## Complete Feature Checklist

### Mandatory Requirements (M1–M7)
- [x] **M1 Auth & Roles:** Signup/login with bcrypt + JWT; public signup always creates `fan`; DB-backed `require_admin` protects simulator & admin APIs; permanent admin & last-admin guards; audited role changes.
- [x] **M2 Live Feed & Persistence:** Always-live seeded `demo` match; monotonic `seq` per match (never rewound across resets); server-derived score, wickets, legal overs, CRR, RRR, extras, batting/bowling tables, and fall of wickets.
- [x] **M3 Realtime & Replay:** WebSocket broadcast to connected clients; register-before-replay guarantees zero missed balls; `BallOrderBuffer` orders out-of-order deliveries, deduplicates duplicates, and refills gaps from DB; atomic frontend state sync (`applyLiveMatch`).
- [x] **M4 Predictions & Leaderboard:** `0-5`, `6-10`, `11+` buckets before over starts; locked at over start; one prediction per user per match/innings/over; 10 pts exact, 3 pts adjacent; idempotent scoring; live leaderboard updates.
- [x] **M5 Fan Chat:** Per-match realtime persisted chat; `5 messages / 10 seconds` rate limit via metadata-only `chat_attempts` (`HTTP 429` + `Retry-After`); AI moderation rejecting abusive messages with `HTTP 422` before persisting/broadcasting (fail-closed `503` in production).
- [x] **M6 Grounded AI:** Async non-blocking one-line ball commentary (viewer-gated, routine-paced, rate-limit cooldown + Groq→Gemini failover); Ask Match grounded strictly in server-built `FACTS` JSON, refuses unsupported questions, clearly labelled deterministic fallback when LLM is unavailable.
- [x] **M7 Product Quality:** Responsive mobile/desktop UI with bottom navigation, loading/empty/error states, skip-link, keyboard navigation, ARIA roles/labels, and live health/WS status pills.

### Good-to-Have Requirements (G1–G2)
- [x] **G1 Redis Pub/Sub:** Implemented in `backend/app/services/redis_bus.py` with origin-based loop prevention and `BallOrderBuffer` gap refill (optional on single-instance Render; tested locally with Docker Redis / ready when `REDIS_URL` is configured).
- [x] **G2 AI Innings Summary:** Triggered automatically on innings end; persists and broadcasts exactly 3 grounded highlights (`innings_summaries`) and records failures safely.

### Bonus Features
- [x] **Wicket Push Notifications:** Full Web Push API + VAPID backend (`push_subscriptions`) and service worker (`push` / `notificationclick`) + `WicketPushButton` UI. *(Requires `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` configured on the server; disabled when unset.)*
- [x] **Offline PWA Scorecard:** Installable `manifest.json`, service worker shell caching (`krikbuzz-shell-v1`), `localStorage` scorecard snapshot persistence, and automatic history/WS resync on browser `online` event.
- [x] **Voice Ask Match:** Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`) with permission/network/timeout error handling, transcript submission to `POST /api/matches/:id/ask`, and typed-input fallback.

---

## API Contract

| Method / Protocol | Endpoint | Purpose | Auth |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Health check (`{ status: "ok", timestamp }`) | Public |
| `POST` | `/api/auth/signup` | Create `fan` account → `{ token, access_token, user }` | Public |
| `POST` | `/api/auth/login` | Issue JWT → `{ token, access_token, user }` | Public |
| `GET` | `/api/auth/me` | Current user profile | Bearer JWT |
| `GET` | `/api/matches` | List matches with derived scorecard & innings | Public |
| `GET` | `/api/matches/:id` | Single match snapshot | Public |
| `GET` | `/api/matches/:id/balls?since=<seq>` | Ordered ball history (`seq > since`), match & innings | Public |
| `WS` | `/ws?matchId=<id>&since=<seq>` | Ordered replay + live `ball`, `match`, `commentary`, `chat`, `prediction`, `leaderboard`, `innings_summary` events | Public (optional `token`) |
| `POST` | `/api/matches/:id/predictions` | Submit over prediction (`{ over, bucket }`) | Bearer JWT |
| `GET` | `/api/matches/:id/leaderboard` | Match prediction leaderboard | Public |
| `GET` | `/api/matches/:id/chat?limit=100` | Accepted persisted chat history (chronological) | Public |
| `POST` | `/api/matches/:id/chat` | Send chat message (`429` rate limit, `422` moderation reject, `503` provider down) | Bearer JWT |
| `POST` | `/api/matches/:id/ask` | Grounded Ask Match Q&A (`{ question }`) | Public |
| `POST` | `/api/matches/:id/simulate` | Simulator control (`{ action: "start" \| "pause" \| "resume" \| "step" }`) | Admin JWT |
| `GET` | `/api/push/public-key` | Web Push enabled flag & public VAPID key | Public |
| `GET`/`POST`/`DELETE` | `/api/push/subscribe` | Check, save, or delete browser push subscription | Bearer JWT |
| `GET` | `/api/admin/users` | List/search users | Admin JWT |
| `POST`/`PATCH` | `/api/admin/users/:id/role` | Promote/demote user role (audited) | Admin JWT |
| `GET` | `/api/admin/audit-logs` | Recent role-change audit entries | Admin JWT |

---

## Local Setup

Requirements: **Python 3.12** (see `.python-version`), **Node.js 18+**.

### 1. Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Edit backend/.env with at least one valid LLM key (GROQ_API_KEY and/or GEMINI_API_KEY)
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend
```powershell
cd frontend
npm install
copy .env.example .env
npm start
```
Open **http://localhost:3000** (API runs at **http://127.0.0.1:8000**).

### Optional: Local Redis via Docker
```powershell
docker run -d --name krikbuzz-redis -p 6379:6379 redis:7-alpine
# Set REDIS_URL=redis://localhost:6379 in backend/.env
```

---

## Environment Variables

Copy `backend/.env.example` → `backend/.env` and `frontend/.env.example` → `frontend/.env`. Never commit real `.env` files.

### Backend (`backend/.env` / Render)

| Variable | Description | Default / Example |
| :--- | :--- | :--- |
| `APP_ENV` | `development` \| `test` \| `production` (enables strict startup guards in prod) | `development` |
| `DEBUG` | Enable verbose debug logging | `false` |
| `PYTHON_VERSION` | Render Python runtime pin | `3.12.8` |
| `SECRET_KEY` | JWT signing key (**must be >= 32 random chars in production**) | *(generate randomly)* |
| `ALGORITHM` | JWT algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT TTL | `120` |
| `DATABASE_URL` | DB connection string (`postgres://`/`postgresql://` auto-normalized to `postgresql+psycopg2://`) | `sqlite:///./krikbuzz.db` |
| `AUTO_CREATE_TABLES` | Auto-run `create_all` on startup (`false` when Alembic owns prod schema) | `true` (`false` in prod) |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins (no trailing `/`) | `http://localhost:3000,http://127.0.0.1:3000` |
| `ALLOWED_ORIGIN_REGEX` | Optional regex for preview deployment origins | `""` (e.g. `https://.*\.vercel\.app`) |
| `ADMIN_EMAILS` / `ADMIN_PASSWORD` | Bootstrap persistent admin account(s) | *(empty)* |
| `DEMO_ADMIN_ENABLED` | Local/demo admin toggle (**refused in `production`**) | `false` |
| `DEMO_ADMIN_EMAIL` / `DEMO_ADMIN_PASSWORD` | Local-only demo admin credentials | `demo-admin@krikbuzz.local` / *(set in `.env`)* |
| `PERMANENT_ADMIN_EMAIL` | Admin account protected from demotion by other admins | `admin@krikbuzz.com` |
| `SIMULATOR_ENABLED` | Enable continuous live demo simulation | `true` |
| `SIMULATOR_INTERVAL_SECONDS` | Ball interval (capped at `<= 3.0s`) | `2.5` |
| `SIMULATOR_AUTO_RESTART` | Auto-restart demo match after completion | `true` |
| `DEMO_MATCH_ID` | Seeded live demo match ID | `demo` |
| `CHAT_RATE_LIMIT_MESSAGES` / `CHAT_RATE_WINDOW_SECONDS` | Chat rate limit window | `5` / `10` |
| `LLM_PROVIDER` | `auto` \| `groq` \| `gemini` \| `openrouter` \| `none` | `auto` |
| `LLM_MODEL` | Optional model override | `""` |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | Provider timeout & retry cap | `12.0` / `2` |
| `LLM_RATE_LIMIT_COOLDOWN_SECONDS` | Fallback cooldown after HTTP 429 | `15.0` |
| `GROQ_API_KEY` (`GROK_API_KEY` alias) | Groq API key | *(secret)* |
| `GROQ_DEFAULT_MODEL` | Default Groq model | `qwen/qwen3.8-27b` |
| `GEMINI_API_KEY` | Google Gemini API key (automatic fallback) | *(secret)* |
| `GEMINI_DEFAULT_MODEL` | Default Gemini model | `gemini-3.5-flash-lite` |
| `OPENROUTER_API_KEY` / `OPENROUTER_DEFAULT_MODEL` | Optional OpenRouter provider | *(secret)* / `google/gemma-2-9b-it` |
| `AI_COMMENTARY_ENABLED` | Toggle async AI ball commentary | `true` |
| `AI_COMMENTARY_REQUIRE_VIEWERS` | Skip idle commentary when 0 WS clients connected | `true` |
| `AI_COMMENTARY_MIN_INTERVAL_SECONDS` | Routine commentary spacing (key events bypass) | `8.0` |
| `AI_COMMENTARY_KEY_EVENTS_ONLY` | Only commentate wickets, 4s, 6s, over-end | `false` |
| `AI_COMMENTARY_MAX_PENDING` | Bounded background commentary queue | `2` |
| `AI_MODERATION_ENABLED` | Required `true` in production | `true` |
| `AI_MODERATION_LOCAL_FALLBACK` | Dev-only rule fallback (**refused in `production`**) | `false` |
| `AI_SUMMARY_ENABLED` / `AI_ASK_ENABLED` | Toggle innings summary & Ask Match AI | `true` / `true` |
| `REDIS_URL` / `REDIS_CHANNEL` | Optional multi-instance Pub/Sub | `""` / `krikbuzz:events` |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` / `VAPID_SUBJECT` | Optional Web Push VAPID keys | `""` / `""` / `mailto:admin@krikbuzz.local` |
| `WS_QUEUE_MAXSIZE` / `WS_GAP_REFILL_SECONDS` | Bounded WS queue & DB gap refill delay | `512` / `1.0` |

### Frontend (`frontend/.env` / Vercel — set as Type: **Config**)

| Variable | Description | Production Value |
| :--- | :--- | :--- |
| `REACT_APP_API_BASE_URL` | Backend base URL (`https://`, no `/api`, no trailing `/`) | `https://krikbuzzlive-hwzn.onrender.com` |
| `REACT_APP_WS_BASE_URL` | WebSocket base URL (`wss://`, no `/ws`, no trailing `/`) | `wss://krikbuzzlive-hwzn.onrender.com` |

---

## Test Commands & Actual Results

```powershell
# Backend test suite
cd backend
.\.venv\Scripts\python.exe -m pytest -q
# Result: 80 passed, 3 skipped, 124 warnings (38.23s)
# (3 tests in test_live_providers.py skip because conftest.py isolates unit tests from API keys)

# Live AI provider connectivity probe (requires valid keys in backend/.env)
.\.venv\Scripts\python.exe scripts\check_ai_providers.py

# Frontend TypeScript check & production build
cd ..\frontend
npx tsc --noEmit          # Result: 0 errors
$env:CI="true"; npm run build   # Result: Compiled successfully (main.245d9f30.js, 105.06 kB gzipped)
```

---

## Demo Match & Contest Login Credentials

- **Demo match ID:** `demo` (`Mumbai Mavericks vs Chennai Chargers`, T20, live simulator running every 2.5s).
- **Fan access:** Sign up instantly at `/signup` (always creates `role="fan"`).
- **Contest Judge Demo Admin (live deployment, non-sensitive demo data only):**
  - Email: `judge@krikbuzz.live`
  - Password: `KrikbuzzJudge#2026`
  - *(Note: Primary superadmin credentials remain private and protected by `PERMANENT_ADMIN_EMAIL`. Local `.env.example` demo admin uses `demo-admin@krikbuzz.local` only when `APP_ENV=development` and `DEMO_ADMIN_ENABLED=true`.)*

---

## How to Test Key Flows

1. **WebSocket Live Updates & Reconnect/Replay:**
   - Open `/matches/demo` and verify **`API Online`**, **`LIVE`**, and **`WS Live`**.
   - Watch `seq #`, scoreboard score/overs/CRR, striker/bowler, `Recent` chips, and commentary update together every ~2.5s without refreshing.
   - To verify replay: fetch `GET /api/matches/demo/balls?since=<seq>` or connect `wss://krikbuzzlive-hwzn.onrender.com/ws?matchId=demo&since=<olderSeq>` — missed balls replay in ascending `seq` order without duplicates, followed by an authoritative `match` snapshot.
2. **Predictions & Leaderboard:**
   - Sign in, open the **Predict** tab on `/matches/demo`, pick `0-5`, `6-10`, or `11+` for the open upcoming over.
   - Once the over starts, status becomes `locked`; when it completes, points (`10` exact / `3` adjacent) post to **Leaderboard** idempotently.
3. **Fan Chat Moderation & Rate Limit:**
   - Send a clean cricket message → persists across reload and broadcasts live.
   - Send an abusive message → rejected with **`HTTP 422`** (not stored or broadcast).
   - Send 6 messages within 10s → 6th returns **`HTTP 429`** with `Retry-After`.
4. **Ask Match AI:**
   - Ask `"What is the current score?"` → grounded answer with sources (`llm_analysis` or labelled `deterministic_fact` fallback).
   - Ask `"Who won the 1992 World Cup?"` → refuses cleanly (`refused: true`, empty `sources`).
5. **Admin Simulator Console:**
   - Sign in as admin, open `/admin`, test **Pause**, **Step / Next ball**, **Resume**, **Start**, and user role management (audited in `/api/admin/audit-logs`).

---

## Known Limitations

- **Render free tier sleep:** Backend spins down after ~15 minutes of inactivity (30–60s cold start on first request).
- **Single-instance default on Render:** `REDIS_URL` is unset on the free deployment, so `RedisBus` is disabled (multi-instance pub/sub is implemented and ready once Redis is attached).
- **Web Push keys:** `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` are not configured on the live Render instance, so browser wicket push notifications report disabled until configured.
- **Groq free-tier quotas:** Heavy traffic can trigger Groq `HTTP 429` limits; `AutoFallbackProvider` automatically cools down Groq and fails over to Gemini (`gemini-3.5-flash-lite`) without interrupting ball simulation.
- **Cross-origin PWA caching:** Because Vercel and Render use different origins, the service worker caches the app shell while `localStorage` caches the offline match snapshot.
- **Voice Ask Match:** Requires a browser supporting Web Speech API (Chrome/Edge); unsupported browsers fall back to typed input.
- **Legacy unused files:** `backend/config.py`, `backend/api/`, `backend/database/`, and `backend/services/` are legacy files from an earlier scaffold and are not imported by `backend/main.py`.

---

## AI Usage Log

| AI Tool | Purpose | Usage |
| :--- | :--- | :--- |
| **ChatGPT (OpenAI)** | Planning, architecture, debugging, and technical guidance | Used to clarify requirements, discuss system design, troubleshoot implementation issues, review real-time synchronization concepts, and prepare project documentation and testing strategies. |
| **OpenCode** | AI-assisted coding and implementation | Used to inspect the codebase, implement and modify frontend/backend functionality, resolve bugs, assist with testing, and improve code according to the project requirements. |
| **Antigravity / AI Coding Assistant** | Audit, debugging, deployment prep, and documentation | End-to-end requirements audit, diagnosing WebSocket manager/schema drift/scoreboard sync bugs, optimizing AI rate-limit handling (`AutoFallbackProvider`, cooldowns, pacing), deployment configuration (`vercel.json`, `.python-version`, Postgres URL normalization), and writing `ARCHITECTURE.md` / `README.md`. |
| **Groq (`qwen/qwen3.8-27b`) & Google Gemini (`gemini-3.5-flash-lite`)** | Runtime LLM features | Powering async ball-by-ball commentary, Ask Match grounded Q&A, innings summaries, and fan chat moderation. |

All generated code and fixes were inspected against the repository and verified with the backend `pytest` suite (`80 passed, 3 skipped`), frontend `tsc --noEmit` (`0` errors), and production build checks.

---

## Architecture Diagrams

### System Architecture
![Krikbuzz Live System Architecture](docs/system-architecture.jpg)

### Real-Time Ball Processing Flow
![Real-Time Ball Processing Flow](docs/realtime-ball-processing.jpg)

---

## Screenshots

Save your UI screenshots inside the [`Screenshots/`](Screenshots/) folder using the filenames below so they render automatically here on GitHub:

- **Matches Home:** `Screenshots/matches.png`
- **Live Match Centre & Commentary:** `Screenshots/match-centre.png`
- **Scorecard Tab:** `Screenshots/scorecard.png`
- **Predictions & Leaderboard:** `Screenshots/predictions-leaderboard.png`
- **Fan Chat (Moderation & Rate Limit):** `Screenshots/fan-chat.png`
- **Ask Match AI (Grounded Q&A & Voice):** `Screenshots/ask-match-ai.png`
- **Admin Simulator Console:** `Screenshots/admin-console.png`
- **Mobile View:** `Screenshots/mobile-view.png`

*(Uncomment each line below after placing the corresponding PNG file in `Screenshots/`.)*

<!--
### Matches Home
![Matches Home](Screenshots/matches.png)

### Live Match Centre & Commentary
![Live Match Centre](Screenshots/match-centre.png)

### Scorecard
![Scorecard](Screenshots/scorecard.png)

### Predictions & Leaderboard
![Predictions and Leaderboard](Screenshots/predictions-leaderboard.png)

### Fan Chat
![Fan Chat](Screenshots/fan-chat.png)

### Ask Match AI
![Ask Match AI](Screenshots/ask-match-ai.png)

### Admin Simulator Console
![Admin Simulator Console](Screenshots/admin-console.png)

### Mobile View
![Mobile View](Screenshots/mobile-view.png)
-->
