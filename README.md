# Krikbuzz Live

A real-time cricket fan platform: a React frontend (`frontend/`) and a FastAPI + SQLAlchemy backend (`backend/`) implementing the **Krikbuzz Live** contract in `frontend/BACKEND_CONTRACT.md`.

The backend persists every simulated delivery, streams live ball-by-ball events over WebSockets with reconnect replay, computes the scorecard from stored balls, scores fan over predictions, moderates fan chat, and provides grounded AI features through real LLM providers.

---

## Features

- **Auth & roles**: signup/login with bcrypt password hashing and JWT access tokens. Public signup always creates a `"fan"`; admins are provisioned explicitly from environment settings or promoted by an existing admin. Admin role changes are DB-backed (effective immediately on the next request) and audited.
- **Live demo match**: a seeded `demo` match with two squads; the simulator persists a delivery every `SIMULATOR_INTERVAL_SECONDS` (default 2.5s, max 3s), monotonic `seq` per match, and full pause/resume/step/start controls for admins.
- **Scorecard from source of truth**: scores, overs, batting/bowling rows, fall of wickets, extras, run rates, and required run rate are derived from persisted `balls` rows.
- **WebSocket stream (`/ws`)**: ordered replay from `since` and live handoff without gaps or duplicates; slow consumers are dropped and can reconnect and replay.
- **Predictions & leaderboard**: over-bucket predictions (`0-5`, `6-10`, `11+`), exact = 10 pts, adjacent = 3 pts, otherwise 0; one prediction per user per match/innings/over; locked when the over begins; scored when the over ends.
- **Fan chat**: authenticated posting, persisted accepted messages, rate-limited (429 + `Retry-After`), LLM-moderated (rejections return 422, moderation provider failures default to fail-closed 503), accepted messages broadcast over WebSocket. Rejected text is never persisted or broadcast; metadata-only attempt timestamps enforce rate limits without retaining rejected content. Every client loads persisted accepted chat history via `GET /api/matches/:id/chat` on first connect and on reconnect, then merges live WebSocket `chat` events, so messages follow every user/device across reloads. For local demos without a valid provider key, an explicit development-only deterministic safety filter (`AI_MODERATION_LOCAL_FALLBACK=true`) can be enabled; it is refused in production and the strict 503 behavior remains the code default.
- **Grounded AI**:
  - ball-by-ball AI commentary (async after each persisted ball, idempotent, stored and broadcast),
  - innings summaries (3 grounded highlights persisted and attached to the innings),
  - Ask Match Q&A grounded only in server-built match facts. When a configured LLM is available it returns `mode: "llm_analysis"`; when no provider is configured or the provider fails, supported factual questions are answered from stored match data and clearly labelled `mode: "deterministic_fact"` (not AI analysis), while unsupported questions return a deterministic refusal rather than fabricated analysis.
  - Providers: Groq, Google Gemini, OpenRouter. No fake LLM provider is used in the app; provider failures are explicit and logged, and AI commentary/summary rows are marked `failed`.
- **Optional Redis Pub/Sub** for multi-instance event fan-out.
- **PostgreSQL production path** via Alembic migrations; SQLite works locally and in tests.

---

## Quick Start (Backend)

Requirements: Python 3.11+.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# configure environment
copy .env.example .env
# edit .env: set SECRET_KEY and, if you have one, at least one real LLM API key
# (GROQ_API_KEY / GEMINI_API_KEY / OPENROUTER_API_KEY). The example enables a local demo admin.

# run the API (from backend/)
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

From the repository root instead:

```powershell
uvicorn main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

- API base: `http://127.0.0.1:8000`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Health: `GET /api/health`

On startup the backend validates runtime settings and seeds the `demo` match, then starts the simulator if `SIMULATOR_ENABLED=true`.

### Local / demo admin credentials

The source defaults keep demo provisioning disabled. Copying `backend/.env.example` enables a local **DEMO ONLY** admin for judging:

| Email | Password |
| --- | --- |
| `demo-admin@krikbuzz.local` | `KrikbuzzDemo@2026` |

These credentials are public/demo-only — never use them in production. Set `DEMO_ADMIN_ENABLED=false` in production; startup refuses `APP_ENV=production` with demo provisioning enabled. Public signup always creates a fan. To create a non-demo bootstrap admin instead, set `ADMIN_EMAILS` (comma separated) and a strong `ADMIN_PASSWORD`; admin passwords are never logged. Signed-in admins can promote/demote users from the Admin page or via the admin role API; the last admin and self-demotion are protected, and every change is audited.

### Local default `.env`

```env
APP_ENV=development
DATABASE_URL=sqlite:///./krikbuzz.db
SECRET_KEY=generate-a-long-random-value
LLM_PROVIDER=auto
GROQ_API_KEY=...
SIMULATOR_ENABLED=true
SIMULATOR_INTERVAL_SECONDS=2.5
DEMO_ADMIN_ENABLED=true
DEMO_ADMIN_EMAIL=demo-admin@krikbuzz.local
DEMO_ADMIN_PASSWORD=KrikbuzzDemo@2026
AI_MODERATION_LOCAL_FALLBACK=true
```

See `backend/.env.example` for all variables. The `.env` file is secret; never commit real keys.

### Local demo chat moderation fallback

If no valid LLM key is available, real moderation calls fail (HTTP 401), and the default strict behavior is to reject posting with `503` and store nothing. For local demos only, `backend/.env.example` enables `AI_MODERATION_LOCAL_FALLBACK=true`: when the provider is unavailable, a deterministic local safety filter checks the message (abuse/harassment, threats/self-harm, sexual content, spam/links/contact details, illegal activity, and repeated-character spam), records rejections, and blocks unsafe messages with 422. Clean messages are accepted normally and broadcast. The code default is `false`; `APP_ENV=production` with this flag enabled is refused at startup, and production must use a real moderation provider. This rule filter is a demo safeguard, not a replacement for production moderation.

### Production with PostgreSQL + Alembic

```powershell
cd backend
$env:APP_ENV="production"
$env:DATABASE_URL="postgresql+psycopg2://user:password@host:5432/krikbuzz"
$env:AUTO_CREATE_TABLES="false"
$env:SECRET_KEY="<unique-secret-at-least-32-chars>"
$env:DEMO_ADMIN_ENABLED="false"
$env:AI_MODERATION_LOCAL_FALLBACK="false"
alembic upgrade head
uvicorn main:app --host 0.0.0.0 --port 8000
```

Production validation requires a non-placeholder `SECRET_KEY` of at least 32 characters and rejects demo admin provisioning, disabled moderation, and the local moderation fallback. When `AUTO_CREATE_TABLES=false`, schema and migrations (including role audit, push subscription, and chat attempt tables) are owned by Alembic; startup still seeds the demo match and any explicitly configured bootstrap admin.

### Optional multi-instance Redis

Set `REDIS_URL=redis://host:6379/0`. Persisted events are published to Redis and forwarded to local WebSocket clients on every instance; the database remains the source of truth for replay.

### Browser wicket notifications

The match centre offers real Web Push subscriptions for signed-in fans. Configure a VAPID key pair (`VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`) plus a `VAPID_SUBJECT` in `backend/.env`; keep the private key secret. Generate a pair in the backend environment with `vapid --gen`, then get the browser key with `vapid --applicationServerKey --private-key <private-key-file>`. Apply migrations with `alembic upgrade head` (or use local `AUTO_CREATE_TABLES=true`). Browser permission is requested only after the fan enables alerts. Without VAPID configuration the UI explains that push is unavailable; it does not substitute an in-app toast.

---

## Quick Start (Frontend)

```powershell
cd frontend
npm install
copy .env.example .env
# .env:
# REACT_APP_API_BASE_URL=http://127.0.0.1:8000
# REACT_APP_WS_BASE_URL=        (optional; derived automatically)
npm start
```

Frontend runs at `http://localhost:3000` (or `http://127.0.0.1:3000` depending on the dev server).

The frontend includes an installable PWA manifest and service worker. It caches the app shell and match API responses and keeps the latest scorecard/feed snapshot in browser storage for disconnected viewing; live history and WebSocket events recover automatically when connectivity returns. Ask Match includes browser speech recognition where supported, and submits the recognized question to the same grounded backend endpoint as typed questions.

---

## API Contract Summary

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/api/health` | `{ status: "ok", ... }` |
| `POST` | `/api/auth/signup` | `{ name, email, password }` → `{ token, access_token, user }` |
| `POST` | `/api/auth/login` | `{ email, password }` → `{ token, access_token, user }` |
| `GET` | `/api/auth/me` | Current user (Bearer token) |
| `GET` | `/api/matches` | `{ matches: [...] }`; includes derived scorecard/innings |
| `GET` | `/api/matches/:id` | `{ match }` |
| `GET` | `/api/matches/:id/balls?since=<seq>` | `{ balls, match, innings }`, ordered ascending, `seq > since` |
| `WS` | `/ws?matchId=<id>&since=<seq>` | Replay + live events |
| `POST` | `/api/matches/:id/predictions` | Auth required. `{ over, bucket }` (optional `innings`) |
| `GET` | `/api/matches/:id/leaderboard` | `{ leaderboard: [...] }` |
| `GET` | `/api/matches/:id/chat?limit=100` | Public persisted accepted chat history, chronological; rejected/audited messages excluded |
| `POST` | `/api/matches/:id/chat` | Auth required. `{ text }` or `{ message }`; 429 + `Retry-After`; moderation rejection 422; moderation unavailable 503; accepted messages persist and broadcast |
| `POST` | `/api/matches/:id/ask` | `{ question }` → `{ answer, refused, sources, mode, answerSource, isLLM, notice, ... }` |
| `POST` | `/api/matches/:id/simulate` | Admin only. `{ action: "start" \| "pause" \| "resume" \| "step" }` |
| `GET` | `/api/push/public-key` | Whether real Web Push is enabled and the public VAPID key |
| `GET` | `/api/push/subscribe?matchId=<id>` | Authenticated user's match-specific subscription state |
| `POST` / `DELETE` | `/api/push/subscribe` | Save/remove authenticated user's match-specific browser subscription |
| `GET` | `/api/admin/users` | Admin only. `{ users, total }`; optional `search`/`query`/`q` |
| `POST` / `PATCH` | `/api/admin/users/:id/role` | Admin only. `{ role: "admin" \| "fan" }`; last admin/self-demotion blocked (409); audited |
| `GET` | `/api/admin/audit-logs` | Admin only. Recent role-change audit records |

JWT contains `role` (`"admin"` or `"fan"`), `userId`/`sub`, name, and email. Authorization checks resolve the current database user/role on every request, so promotions/demotions apply immediately even to an already-issued token.

### WebSocket events

- `{"type":"ball","seq":<int>,"ball":{...},"match":{...}}` — every persisted delivery; `seq` is strictly increasing per match.
- `{"type":"match","match":{...}}` — match snapshot (sent after replay and on state changes).
- `{"type":"commentary","matchId":"...","seq":<int>,"ball":{...}}` — updated AI commentary for a ball.
- `{"type":"chat","matchId":"...","chat":{...}}` — accepted chat message.
- `{"type":"prediction","data":{...},"meta":"submitted" | "locked" | "scored"}`
- `{"type":"prediction_lock","matchId":"...","innings":1,"over":2}`
- `{"type":"leaderboard","data":[...]}`
- `{"type":"innings_summary","matchId":"...","innings":1,"team":"...","highlights":[...]}`
- `{"type":"ping"}` — heartbeat on idle connections.

Reconnect flow: register the connection before querying replay rows; send replay ascending; deduplicate queued live ball events by `seq <= last_sent_seq`; then flush the queue. Future out-of-order balls are buffered until the missing `seq` arrives, and a persisted gap is refilled from the DB after `WS_GAP_REFILL_SECONDS` so reconnects and live handoff stay ordered without gaps or duplicates.

---

## AI Grounding Rules

- **Commentary / summaries / Ask Match** receive a compact FACTS JSON built on the server from persisted match + ball data.
- System prompts forbid using outside knowledge and treat user questions/messages as untrusted data.
- Ask Match returns `refused: true` when the stored data cannot answer; summaries must contain exactly 3 grounded highlights; commentary is persisted in `ai_commentary` and mirrored to `balls.commentary`.
- Provider calls use timeouts, capped retries with backoff, and structured logging. If a provider is missing or fails, commentary/summary rows are marked `failed` (never filled with fabricated LLM output). For Ask Match only, supported factual questions fall back to deterministic database-derived answers explicitly labelled `mode: "deterministic_fact"` / `isLLM: false`; unsupported questions get a deterministic refusal. The UI distinguishes deterministic answers from `mode: "llm_analysis"` answers. Chat moderation defaults to fail-closed: missing or failing moderation returns 503 and the message is not stored or broadcast. Only when `AI_MODERATION_LOCAL_FALLBACK=true` outside production does provider failure fall back to the deterministic local safety filter (unsafe messages still return 422 and are not stored; filter errors still fail closed with 503).

---

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
```

The test suite uses an isolated temporary SQLite database and an in-process fake `LLMProvider` (injected only in tests) to verify grounding prompts, deterministic Ask fallback/refusal metadata, admin role management/auditing and production config guards, provider failure handling, idempotency, predictions, chat moderation/rate limits, simulator invariants, ordered WebSocket replay/live handoff, and out-of-order/gap recovery. The application itself has no mock/fake AI provider.

With real provider credentials configured in `backend/.env`, check live connectivity with:

```powershell
cd backend
$env:RUN_LIVE_AI_TESTS="1"
.\.venv\Scripts\python.exe -m pytest tests/test_live_providers.py -q
# Or use the safe diagnostic script (never prints keys):
.\.venv\Scripts\python.exe scripts\check_ai_providers.py
```

---

## Project Layout

```
backend/
  main.py                     FastAPI app, lifespan, router wiring
  app/
    config.py database.py models.py schemas.py security.py
    cricket.py serializers.py seed.py
    routes/                   auth, admin, matches, predictions, chat, ask, simulate, ws, health
    services/                 simulator, ws_manager, redis_bus, predictions, chat
    services/ai/              provider, facts, moderation, commentary, ask, deterministic, summary
  migrations/                 Alembic migration(s)
  tests/                      pytest suite
frontend/
  BACKEND_CONTRACT.md         Authoritative frontend contract
  src/                        React app
```
