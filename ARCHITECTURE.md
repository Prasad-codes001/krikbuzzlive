# Krikbuzz Live — Architecture Documentation

This document describes the system architecture, data model, real-time event and replay pipeline, horizontal scaling strategy, and key engineering trade-offs for **Krikbuzz Live**.

---

## 1. System Overview

![Krikbuzz Live System Architecture](docs/system-architecture.jpg)

Krikbuzz Live separates a stateless React SPA (deployed on **Vercel**) from a FastAPI + SQLAlchemy backend (deployed on **Render** with **PostgreSQL**), with optional **Redis Pub/Sub** for multi-instance WebSocket fan-out and real LLM providers (**Groq** primary, **Google Gemini** fallback, **OpenRouter** optional).

```mermaid
flowchart LR
    subgraph Client["Client (Browser / PWA)"]
        UI["React 18 + TypeScript SPA<br/>(Vercel)"]
        SW["Service Worker +<br/>localStorage snapshot"]
        Voice["Web Speech API<br/>(Voice Ask Match)"]
    end

    subgraph Backend["FastAPI Backend (Render, Python 3.12)"]
        API["REST API Routers<br/>/api/auth, /api/matches,<br/>/api/predictions, /api/chat,<br/>/api/ask, /api/admin, /api/push"]
        WS["WebSocket Endpoint<br/>/ws?matchId=...&since=..."]
        WSM["WebSocketManager +<br/>BallOrderBuffer"]
        SIM["SimulatorService<br/>(Single Async Loop)"]
        AI["AI Services<br/>(Commentary, Moderation,<br/>Ask Match, Innings Summary)"]
        BUS["RedisBus<br/>(Optional Pub/Sub)"]
    end

    subgraph Infra["Persistence & External Services"]
        DB[("PostgreSQL (prod) /<br/>SQLite (local & tests)")]
        REDIS[("Redis Pub/Sub<br/>(Optional, multi-instance)")]
        LLM["Groq / Gemini /<br/>OpenRouter APIs"]
        PUSH["Browser Push Services<br/>(Web Push / VAPID)"]
    end

    UI <-->|"HTTPS REST + JWT"| API
    UI <-->|"WSS /ws"| WS
    UI --- SW
    UI --- Voice

    API <--> DB
    SIM -->|"Persist ball + score predictions<br/>(monotonic seq, FOR UPDATE)"| DB
    SIM -->|"Publish committed event"| WSM
    SIM -.->|"Async non-blocking tasks"| AI
    SIM -.->|"Async wicket alerts"| PUSH

    API -->|"Chat / Prediction /<br/>Leaderboard events"| WSM
    WS <--> WSM
    WSM <--> BUS
    BUS <--> REDIS

    AI <-->|"FACTS JSON + Cooldown Failover"| LLM
    AI -->|"Store commentary & summary"| DB
    AI -->|"Broadcast commentary / summary"| WSM
```

---

## 2. Data Model

All state is stored in relational tables managed by **Alembic** migrations (`backend/migrations/versions/0001_initial_krikbuzz.py` through `0004_chat_attempt_rate_limit.py`). **PostgreSQL** is the source of truth in production; SQLite is supported for local development and isolated pytest runs.

```mermaid
erDiagram
    USERS ||--o{ PREDICTIONS : submits
    USERS ||--o{ CHAT_MESSAGES : sends
    USERS ||--o{ CHAT_ATTEMPTS : attempts
    USERS ||--o{ PUSH_SUBSCRIPTIONS : owns
    USERS ||--o{ ROLE_CHANGE_AUDITS : "acts / targeted"

    MATCHES ||--o{ BALLS : contains
    MATCHES ||--o{ PREDICTIONS : receives
    MATCHES ||--o{ CHAT_MESSAGES : hosts
    MATCHES ||--o{ CHAT_ATTEMPTS : tracks
    MATCHES ||--o{ AI_COMMENTARY : annotates
    MATCHES ||--o{ INNINGS_SUMMARIES : summarizes
    MATCHES ||--o{ PUSH_SUBSCRIPTIONS : notifies

    USERS {
        string id PK
        string name
        string email UK
        string password_hash
        string role "fan | admin"
        datetime created_at
    }

    MATCHES {
        string id PK "e.g. demo"
        string status "live | paused | completed"
        int current_innings
        int target
        string striker
        string non_striker
        int next_batter_index
        int last_seq "monotonic, never rewound"
        string simulator_state "running | paused | stopped"
        json squad_a
        json squad_b
    }

    BALLS {
        string id PK
        string match_id FK
        int seq "UK (match_id, seq)"
        int innings
        int over_number
        int ball_number
        int runs
        int extras
        string extra_type
        bool is_legal
        bool is_wicket
        int total_runs
        int total_wickets
        text commentary
    }

    PREDICTIONS {
        string id PK
        string user_id FK
        string match_id FK
        int innings
        int over_number
        string bucket "0-5 | 6-10 | 11+"
        string status "open | locked | scored"
        int actual_runs
        int points_earned "NULL until scored"
        bool is_correct
    }

    CHAT_MESSAGES {
        string id PK
        string match_id FK
        string user_id FK
        string text
        string moderation_result
        bool is_accepted
        datetime created_at
    }

    CHAT_ATTEMPTS {
        string id PK
        string match_id FK
        string user_id FK
        datetime created_at "metadata only"
    }

    AI_COMMENTARY {
        string id PK
        string match_id FK
        int ball_seq "UK (match_id, ball_seq)"
        int innings
        text commentary_text
        string status "pending | completed | failed"
        string provider
        string model
    }

    INNINGS_SUMMARIES {
        string id PK
        string match_id FK
        int innings "UK (match_id, innings)"
        string team
        json highlights "exactly 3 items"
        string status "pending | completed | failed"
        string provider
        string model
    }

    PUSH_SUBSCRIPTIONS {
        string id PK
        string user_id FK
        string match_id FK
        string endpoint "UK (match_id, endpoint)"
        string p256dh
        string auth
    }

    ROLE_CHANGE_AUDITS {
        string id PK
        string actor_id FK
        string target_user_id FK
        string previous_role
        string new_role
        datetime created_at
    }
```

### Derived Scorecard Principle
Totals, overs, extras breakdown, batting/bowling figures, fall of wickets, CRR, and RRR are **computed on the server directly from persisted `balls` rows** (`app/serializers.py`). There are no separately cached counter columns that can drift from ball history.

---

## 3. Real-Time Event & Reconnect Replay Flow

![Real-Time Ball Processing Flow](docs/realtime-ball-processing.jpg)

To guarantee **zero missed deliveries, zero duplicates, and strict ascending `seq` ordering** during reconnects:

```mermaid
sequenceDiagram
    participant C as Client (useMatchStream.ts)
    participant WS as /ws Handler (ws.py)
    participant M as WebSocketManager
    participant DB as PostgreSQL
    participant SIM as SimulatorService

    C->>WS: Connect wss://.../ws?matchId=demo&since=97
    WS->>M: 1. Register connection queue FIRST
    WS->>DB: 2. Load balls WHERE seq > 97 ASC + match snapshot
    Note over SIM,M: Concurrent ball #99 committed & queued<br/>while replay query runs
    SIM->>DB: Commit ball #99 (last_seq=99)
    SIM->>M: Publish {"type":"ball","seq":99,"ball":...,"match":...}
    WS->>C: 3. Stream replay balls (#98, #99) ascending
    WS->>C: 4. Send authoritative {"type":"match","match":...}
    WS->>M: 5. Flush live queue through BallOrderBuffer
    Note over WS: Deduplicate seq <= last_sent_seq (#99 skipped)<br/>Buffer future out-of-order seqs<br/>Refill persistent gaps from DB after WS_GAP_REFILL_SECONDS
    WS->>C: 6. Stream live ball #100 (+ full match snapshot)
    Note over C: applyLiveMatch() atomically updates liveMatch + liveInnings<br/>rejects stale snapshots with lastSeq < liveMatchSeqRef
```

### Frontend Synchronization Guarantees (`frontend/src/hooks/useMatchStream.ts`)
- **`applyLiveMatch()`** updates `liveMatch` and `liveInnings` atomically and enforces a monotonic sequence guard (`liveMatchSeqRef`), preventing slow HTTP responses or duplicate WS frames from reverting the scoreboard.
- **`deriveTeamScore()`** (`frontend/src/utils/format.ts`) always prefers top-level live `match.scoreText` and `match.overs` for the currently batting team so an older `innings` entry can never freeze the display.
- **Ball-only / `commentary` / replay frames** immediately project `totalRuns`, `totalWickets`, `scoreText`, and `currentInnings` when `ball.seq > liveMatchSeqRef`, then cancel or run a debounced 200 ms authoritative sync.
- **Demo match restart safety:** `matches.last_seq` is **never rewound** on restart (`reset_match_state_in_db`), while `match.start_time` refreshes. On reset or backward innings transition, the frontend clears stale `localStorage` balls and prediction history cleanly.

---

## 4. Multi-Instance Scaling with Redis Pub/Sub

`app/services/redis_bus.py` provides an optional horizontal fan-out layer:

- When **`REDIS_URL` is unset** (single Render instance with `--workers 1`), `RedisBus` stays disabled and `WebSocketManager` fans out directly in memory with bounded per-connection queues (`WS_QUEUE_MAXSIZE=512`).
- When **`REDIS_URL` is set**, every instance generates a unique `instance_id`:
  1. Persisted events are published locally (`publish_local`) and then serialized to the Redis channel (`REDIS_CHANNEL`, default `krikbuzz:events`) with `"origin": instance_id`.
  2. Other instances receive the message, ignore messages whose `origin` matches their own `instance_id`, and forward it to their local WebSocket clients.
  3. Because Redis Pub/Sub is fire-and-forget, `BallOrderBuffer` refills any missing sequence gap directly from PostgreSQL after `WS_GAP_REFILL_SECONDS` (default `1.0s`).
- Slow WebSocket consumers whose bounded queue fills are disconnected (`1013`) so they never block other fans or the simulator; they automatically reconnect with `since=<lastSeq>` and replay missed balls.

---

## 5. Non-Blocking Grounded AI Architecture

| Feature | Trigger | Grounding & Safety | Resilience |
| :--- | :--- | :--- | :--- |
| **Ball Commentary** | Async background task spawned **after** DB commit & WS `ball` broadcast | Server-built compact `FACTS` JSON from the single ball only; max 16 words | Viewer-gated (`AI_COMMENTARY_REQUIRE_VIEWERS=true`), 8s routine pacing (wickets/4s/6s prioritized), single-flight semaphore, bounded backlog (`AI_COMMENTARY_MAX_PENDING=2`), `max_retries=0`, no blocking of live feed |
| **Ask Match AI** | `POST /api/matches/:id/ask` | Full server-built match `FACTS` JSON; untrusted question isolated; returns `refused: true` when facts don't answer | LLM mode (`llm_analysis`) falls back to clearly labelled deterministic DB answers (`deterministic_fact`) or refusal (`deterministic_refusal`) when unavailable |
| **Innings Summary** | Async task on `innings_ended` | Server-built innings `FACTS` JSON; requires exactly 3 highlights | Idempotent `UNIQUE(match_id, innings)`; failures logged and persisted as `status="failed"` |
| **Fan Chat Moderation** | `POST /api/matches/:id/chat` (before persistence & broadcast) | Strict JSON classifier `{"allowed": bool, "reason": "..."}`; rejected content is never stored | Fails closed (`HTTP 503`) in production if provider fails; dev-only local rule filter (`AI_MODERATION_LOCAL_FALLBACK=true`) refused at startup when `APP_ENV=production` |

**Provider Failover (`AutoFallbackProvider`):**
When `LLM_PROVIDER=auto`, configured providers are tried in order (`Groq` → `Gemini` → `OpenRouter`). On `HTTP 429`, `LLMRateLimitError` places that provider into a thread-safe cooldown based on `retry-after` / `x-ratelimit-reset-*` headers (capped at 120s) and routes straight to the next healthy provider without amplifying retries.

---

## 6. Key Design Trade-Offs

1. **Derived scorecard vs. materialized counters:** Computing stats from `balls` avoids consistency bugs and makes replay trivially verifiable, at the cost of a small query per snapshot (easily fast for T20 matches with ~240 balls per match).
2. **Single-worker simulator (`--workers 1`) vs. distributed scheduler:** Keeping one simulator loop per backend process eliminates duplicate ball generation without needing a separate Celery/lock service on free-tier hosting. Row-level locking (`SELECT ... FOR UPDATE`) and `UNIQUE(match_id, seq)` protect persistence even across multiple instances.
3. **Monotonic `last_seq` across demo resets:** Never rewinding `last_seq` guarantees reconnecting WebSocket clients cannot silently skip balls from a restarted cycle, paired with explicit frontend reset detection.
4. **Metadata-only `chat_attempts` table:** Storing only `(user_id, match_id, created_at)` enforces the 5-messages-per-10s rate limit even on rejected attempts without storing abusive message text.
5. **Cross-origin PWA caching:** Because Vercel and Render run on different origins, the service worker caches the app shell (`krikbuzz-shell-v1`), while `useMatchStream.ts` stores the latest match snapshot in `localStorage` for offline scorecard viewing.
