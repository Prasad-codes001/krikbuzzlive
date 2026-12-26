# Krikbuzz Live frontend

## Setup and run

```powershell
npm install
copy .env.example .env
npm start
```

Set `REACT_APP_API_BASE_URL` in `.env` to the FastAPI backend (for example, `http://127.0.0.1:8000`). The frontend uses the browser's same-origin root when the variable is empty.

## Offline and voice features

The app manifest and service worker provide an installable shell and cached match data. The match centre also persists the latest scorecard/feed snapshot locally and reconnects to history and WebSocket updates when online again. Ask Match voice input is available in browsers implementing the Web Speech API; it forwards recognized text through the normal grounded Ask Match request.

Wicket push alerts require a signed-in user, browser notification permission, Push API support, and VAPID keys configured on the backend. The match centre reports when push is unavailable rather than simulating notifications.
- Auth system