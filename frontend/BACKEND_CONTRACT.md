# Krikbuzz Live — Frontend Backend Contract & Mismatches

Configure the target backend using `frontend/.env` (copy from `.env.example`):

```env
REACT_APP_API_BASE_URL=http://127.0.0.1:8000
REACT_APP_WS_BASE_URL=
```

If `REACT_APP_WS_BASE_URL` is omitted, it is automatically derived from `REACT_APP_API_BASE_URL` (`http` -> `ws`, `https` -> `wss`).

## Expected Krikbuzz Live Contract

| Method / Protocol | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | API availability indicator (`{ status }`) |
| `POST` | `/api/auth/signup` | Register user (`{ name, email, password }`) |
| `POST` | `/api/auth/login` | Issue JWT (`{ email, password }` -> `{ token \| access_token, user? }`) |
| `GET` | `/api/matches` | Match list with teams, status, scores, overs, optional scorecard innings |
| `GET` | `/api/matches/:id/balls?since=<seq>` | Ordered ball-by-ball replay from sequence `since` |
| `WS` | `/ws?matchId=<id>&since=<seq>` | Live ball, match/scorecard, chat, prediction, and leaderboard events |
| `POST` | `/api/matches/:id/predictions` | Submit over prediction (`{ over, bucket: "0-5" \| "6-10" \| "11+" }`) |
| `GET` | `/api/matches/:id/leaderboard` | Match fan prediction rankings |
| `GET` | `/api/matches/:id/chat?limit=<n>` | Persisted accepted chat history in chronological order |
| `POST` | `/api/matches/:id/chat` | Post fan chat message (respects `429` Retry-After & moderation errors) |
| `POST` | `/api/matches/:id/ask` | Match-grounded Q&A (`{ question }` -> `{ answer, refused?, sources? }`) |
| `POST` | `/api/matches/:id/simulate` | Admin simulator control (`{ action: "start" \| "pause" \| "resume" \| "step" }`) |

### JWT Role Claim
The frontend decodes `role` (`"admin"` or `"fan"`) from the JWT payload or returned `user` object. Missing roles always default to `"fan"`.

## Current backend capabilities

The FastAPI server in `../backend` implements the routes above, with role checks for admin controls, persisted ball history and replay, match-specific predictions and chat, and grounded Ask Match. Rejected chat content is never persisted; metadata-only attempt timestamps enforce the rate limit. The current additional browser endpoints are:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/push/public-key` | Returns whether Web Push is configured and its public VAPID key |
| `GET` | `/api/push/subscribe?matchId=<id>` | Authenticated user's subscription state for a match |
| `POST` / `DELETE` | `/api/push/subscribe` | Persist or remove an authenticated user's match-specific browser push subscription |

Wicket notifications require browser Push API support, a service worker, user permission, and server VAPID keys. The PWA stores an offline match snapshot in browser storage and caches the app shell. Voice questions use Web Speech recognition when available and are sent to the existing grounded Ask Match endpoint; unsupported browsers can continue using typed questions.
