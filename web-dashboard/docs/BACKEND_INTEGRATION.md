# IVVSP Dashboard: Backend Integration Guide

This is the working agreement between the web dashboard and the backend. Items marked **AGREED** come from the original README contract. Everything marked **TO CONFIRM** is a frontend placeholder; please review it, change it where your design differs, and tell the frontend owner. Most changes only need an edit to `src/config.js` (`ENDPOINTS`) or a small mapping in `src/services/`; page components do not need to change.

## 1. How the frontend is wired

```
pages / components ──► services/dataService.js ──► (demo)    store/dataStore.js  (in-browser business rules)
                    │                          └─► (backend) services/api.js ──► REST (config.ENDPOINTS)
                    ├► services/authService.js ──► (demo)    in-browser users
                    │                          └─► (backend) /auth/* endpoints
                    └► services/realtime.js    ──► (demo)    simulated camera engine
                                               └─► (backend) Socket.io events
```

Switches in `src/config.js` (all `true` until the backend is ready):

| Switch | `true` (default) | `false` |
|---|---|---|
| `USE_MOCK_AUTH` | Demo users, demo OTP `123456`, no tokens | `/auth/*` endpoints |
| `USE_MOCK_DATA` | Demo store in localStorage | REST, loaded once after sign-in and reconciled after every change |
| `USE_MOCK_REALTIME` | Simulated cameras / ANPR / Re-ID | Socket.io at `VITE_SOCKET_URL` |

The three switches are independent. For example, you can test real auth while still on demo data.

Every screen reads from one client-side store. In backend mode the services fill that store from your responses, so **a mutation should return the full updated record** (and a create should return the new record), and the screen updates itself.

## 2. Authentication (JWT)

The backend owns all security: password hashing (bcrypt, NFR-06), lockout, OTP generation and checking, JWT issue and validation, refresh rotation, logout and revocation. The frontend never decodes or trusts a token and never stores one in localStorage.

### 2.1 Token transport (TO CONFIRM, choose one)

`AUTH_TRANSPORT` in `config.js` (or `VITE_AUTH_TRANSPORT`):

* **`cookie` (recommended, current default).** The backend sets `HttpOnly; Secure; SameSite=Lax|Strict` cookies for the access and refresh tokens. Requests use `withCredentials`. CORS must allow the dashboard origin with `credentials: true`. For CSRF, the backend sets a readable `XSRF-TOKEN` cookie and checks the `X-XSRF-TOKEN` header on state-changing requests (both names are configurable in `config.js`).
* **`bearer`.** The backend returns `accessToken` in the body. The frontend keeps it **in memory only** and sends `Authorization: Bearer …`. The refresh token should still be an HttpOnly cookie. If it is returned in the body, it is also kept in memory only, so a page reload requires signing in again.

### 2.2 Endpoints

| Step | Request | Response | Status |
|---|---|---|---|
| Login | `POST /auth/login` `{ email, password }` | `{ data: { otpRequired: true, phone, challengeId? } }` or, without OTP, the verify-OTP response below | AGREED (challengeId TO CONFIRM) |
| Verify OTP | `POST /auth/verify-otp` `{ otp, email, challengeId? }` | `{ data: { user, accessToken?, refreshToken?, expiresIn? } }` | AGREED; body fields TO CONFIRM |
| Resend OTP | `POST /auth/resend-otp` `{ email, challengeId? }` | `204` or `{}` | TO CONFIRM |
| Refresh | `POST /auth/refresh` (cookie, or `{ refreshToken }` in bearer mode) | `{ accessToken?, refreshToken?, expiresIn? }` | TO CONFIRM |
| Current user | `GET /auth/me` | `{ user }` or the user object | TO CONFIRM: used to restore a session after a reload |
| Logout | `POST /auth/logout` | `204` | TO CONFIRM: should revoke the refresh token and clear cookies |

**Questions for the backend:**
1. How is the OTP step linked to the password step: a `challengeId` / `otpToken`, a short-lived cookie, or the email? The frontend sends `email` and `challengeId` when present.
2. What is the unit of `expiresIn`? The frontend assumes **seconds** and falls back to 60 minutes (NFR-08).
3. Is the response wrapped in an envelope? The frontend accepts both `{ data: X }` and a plain `X`.

### 2.3 User object

```json
{ "id": "u-123", "name": "Hamza Ali", "email": "zone2@test.com", "phone": "0302-3334455",
  "role": "super_admin | zone_admin | officer", "zoneId": "zone-b | null", "active": true,
  "permissions": { "dashboard": true, "live-monitor": true, "alerts": true, "cases": true, "reports": true,
                   "watchlist": true, "vehicle-tracking": true, "zones": false, "audit-logs": true,
                   "privacy": false, "users": false, "help": true } }
```

`permissions` drives the sidebar and the route guard. If it is missing, the frontend uses `DEFAULT_PERMISSIONS` from `src/data/constants.js` and logs a warning. **The backend must enforce the same permissions and zone isolation (NFR-07) on every request; the frontend checks are only for display.**

### 2.4 Errors

Please return JSON errors in this shape (all fields optional):

```json
{ "message": "Invalid email or password.", "code": "INVALID", "attemptsLeft": 2, "retryAfter": 30 }
```

Codes the login screen reacts to: `INVALID` (shows attempts left), `LOCKED` (with `retryAfter` in seconds, disables the button), `INACTIVE`, `OTP`, `EXPIRED` (returns to the password step). A `401` on any other call triggers one silent refresh and a retry; if that fails, the user is signed out with "Your session has ended". Network failures and timeouts get their own friendly messages.

## 3. REST resources (all TO CONFIRM)

Paths live in `config.ENDPOINTS`. List responses may be an array or `{ items: [...] }`. A `403` on a list is treated as "this role cannot see it" and leaves that list empty.

| Module | Load | Mutations used by the UI |
|---|---|---|
| Zones | `GET /zones` | `POST /zones`, `PATCH /zones/:id`, `DELETE /zones/:id` |
| Cameras | `GET /cameras` | `POST /cameras`, `PATCH /cameras/:id`, `DELETE /cameras/:id`, `PATCH /cameras/:id/status {status}` |
| Detections | `GET /detections` (recent, newest first) | none (Socket.io) |
| Alerts | `GET /alerts` | `POST /alerts/:id/acknowledge`, `/escalate`, `/dismiss {reason}`, `/link-case {caseId}` |
| Cases | `GET /cases` | `POST /cases`, `POST /cases/:id/{assign {officerId} \| start \| submit \| close {resolution} \| return {reason} \| reopen {reason}}` |
| Case notes / evidence | (in the case) | `POST /cases/:id/notes {text}`, `POST /cases/:id/evidence` (multipart `file`, `note`, or JSON `{refType: detection\|report, refId, name, note}`), `PATCH /cases/:id/evidence/:evidenceId {note}` |
| Citizen reports | `GET /reports` | `PATCH /reports/:id/status {status, note}` |
| Watchlist | `GET /watchlist` | `POST /watchlist`, `PATCH /watchlist/:id`, `DELETE /watchlist/:id` |
| Users | `GET /users` | `POST /users`, `PATCH /users/:id`, `POST /users/:id/toggle-active`, `POST /users/:id/reset-password {password}` |
| Settings | `GET /settings` → `{ permissions, retention, anonymization, lastPurge }` | `PATCH /settings/:section`, `PATCH /settings/permissions {role, module, value}`, `PUT /settings/permissions` |
| Retention | `GET /privacy/purge/preview` → `{count}` | `POST /privacy/purge` → `{removed}` |
| Consents | `GET /consents` | `PATCH /consents/:id/status {status}` |
| Audit | `GET /audit-logs` | `POST /audit-logs/exports {what, count}` (records exports) |
| Notifications | `GET /notifications` | `POST /notifications/read {ids}` |

Record shapes are exactly the ones the demo store uses. See `src/data/seed.js` for a complete example of every entity (case `timeline`, `evidence`, `notes`; alert `history`; and so on). Timestamps are **epoch milliseconds**; ISO strings are also accepted for detections and alerts.

**Open questions:**
1. Pagination and filtering for `detections` and `audit-logs` (the UI currently keeps the latest 700 / 3000 in memory).
2. Does the backend compute the audit hash chain? The "Verify integrity" button currently verifies the client-side chain; a backend `GET /audit-logs/verify` would be more meaningful.
3. Camera "Verify connection" is simulated. Can the backend provide `POST /cameras/test {ip, streamUrl}` → `{ ok, resolution, fps, message }`?
4. System health (CPU, memory, API latency) on the Super Admin dashboard is simulated. Can the backend provide `GET /system/health`?
5. Evidence downloads: will the backend return a signed URL per evidence item?

## 4. Socket.io (event payloads AGREED, connection details TO CONFIRM)

Connection: `io(VITE_SOCKET_URL, { withCredentials })` in cookie mode, or `auth: { token }` in bearer mode. On a handshake error whose message mentions auth, token, jwt or unauthorized, the client refreshes the session once and reconnects. Reconnection is attempted every `RECONNECT_SEC` (5 s).

| Event | Payload (unchanged from the README) |
|---|---|
| `detection:new` | `{ id, ts, cameraId, zoneId, plate, plateRead, confidence (0-1), color, type, speed, direction, reid, reidMatch, reidScore, lowLight, synced, watchlistHit, alertId }` (plus optional `clone`) |
| `alert:new` | `{ id, ts, type (watchlist\|clone\|speed\|anomaly\|stolen), severity (high\|medium\|low), status, plate, zoneId, cameraId, reason, color, vehicleType, caseId, history[] }` |
| `camera:status` | `{ id, status (online\|degraded\|offline), fps, lastSeen, edgeCache }` |

The client only fills gaps and never renames fields: it adds a default `history` entry when it is missing, converts `confidence` given as 0-100 to 0-1, and parses ISO timestamps. A high or medium alert raises an in-app notification for super admins and the zone's admins.

**Questions for the backend:**
1. Does the server join each socket to a zone room so zone admins receive only their zone's events? This is required for NFR-07; the client also filters, but it must not receive other zones' data.
2. Alert status changes made by other users: should there be an `alert:updated` event (same payload)? Without it, other open dashboards see the change only after a reload.
3. Same question for cases (`case:updated`) and notifications (`notification:new`).

## 5. Demo-only behaviour (disabled or irrelevant in backend mode)

* "Simulate drop" on the Live Monitor (hidden when `USE_MOCK_REALTIME = false`).
* "Reset demo data" on Privacy & Compliance (hidden when `USE_MOCK_DATA = false`).
* Automatic alert escalation after 30 minutes, watchlist expiry, edge-cache sync, and the lost/stolen auto-flag are computed in the browser in demo mode. The backend should implement these rules (UC-04, FR-09, FR-19, FR-13).
* Demo passwords are salted SHA-256 hashes in localStorage. This is not security; the backend uses bcrypt.

## 6. Switching over

1. `cp .env.example .env` and set `VITE_API_URL`, `VITE_SOCKET_URL` and, if needed, `VITE_AUTH_TRANSPORT`.
2. Adjust `ENDPOINTS` in `src/config.js` to the real routes.
3. Flip the switch for the part that is ready (`USE_MOCK_AUTH`, then `USE_MOCK_DATA`, then `USE_MOCK_REALTIME`).
4. Sign in as each role and run the checklist in the README.
