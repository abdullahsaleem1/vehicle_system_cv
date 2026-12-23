# IVVSP Web Dashboard

Admin dashboard for the Intelligent Vehicle Verification & Surveillance Platform (React 19, Vite, Ant Design 6, Zustand, React Router, Leaflet, Socket.io client).

```bash
npm install
npm run dev        # http://localhost:5173
npm run build
```

## Demo accounts (password `123456`, OTP `123456`)

| Email | Role | Scope |
|---|---|---|
| super@test.com | Super Admin | All zones, system configuration |
| zone@test.com | Zone Admin | Zone A only |
| zone2@test.com | Zone Admin | Zone B only |
| officer@test.com | Field Officer | Own assigned cases |
| officer2@test.com, officer3@test.com | Field Officer | Own assigned cases |

**Run the demo in ONE browser.** Without a backend, all data lives in that browser's localStorage. Log out and log in as the next role to see the same cases, alerts and logs from another point of view. *Privacy & Compliance → Reset demo data* restores the starting state.

## What each role gets

| Module | Super Admin | Zone Admin | Officer |
|---|---|---|---|
| Dashboard | System-wide: health, zone activity, device health, vehicle attributes | One zone: acknowledge queue with escalation timers, zone traffic, cameras, case pipeline | My cases, next action, tracked vehicles, activity |
| Live Monitor | All zones | Own zone | - |
| Alerts | All zones | Own zone | - |
| Cases | Review, close, re-open | Create, assign | Investigate, add evidence, submit |
| Citizen Reports | All zones | Own zone | - |
| Watchlist | Yes | Yes | - |
| Vehicle Tracking | All zones | Own zone | - |
| Zones & Devices | Yes | - | - |
| Audit Logs | Everything | Own zone + own actions | - |
| Privacy & Compliance, User Management | Yes | - | - |

The access matrix is editable in *Privacy & Compliance* and is enforced for both the sidebar and direct URLs. Changes apply at the next sign-in.

## Requirements coverage

| SRS | Where | Notes |
|---|---|---|
| FR-01 Authentication | `pages/auth/Login.jsx`, `services/authService.js` | Inline error for wrong credentials with attempts left, 30 s lockout after 5 failures, OTP step, deactivated-account message, 60 min session with warning |
| FR-02 Real-time monitoring | `pages/live`, `services/realtime.js` | Camera wall, event stream, pause, filters, auto-reconnect every 5 s |
| FR-03 Zones & devices | `pages/zones` | Boundary drawn on a map, thresholds, camera registration with connectivity check |
| FR-04 Alerts | `pages/alerts` | Severity colours, acknowledge / escalate / dismiss with reason / link to case, auto-escalation after 30 min |
| FR-05 Case workflow | `pages/cases` | Open, In Progress, Under Review, Closed, Re-opened; assignment; PDF summary |
| FR-06 Evidence & linking | `pages/cases/CaseDetail.jsx` | JPEG, PNG, MP4, MP3, PDF up to 20 MB, annotations, link detections and reports |
| FR-07 Privacy settings | `pages/privacy` | Role matrix, retention and purge, field masking, consent records |
| FR-08 Audit logs | `pages/audit` | Filters, CSV and PDF export, tamper-evident hash chain with verify button |
| FR-09 Watchlist | `pages/watchlist` | Pakistani plate validation, duplicate check, expiry, responsible officer |
| FR-10 Vehicle status lookup | `pages/tracking` | Plate / Re-ID lookup for administrators |
| FR-12, 13, 15 Reports | `pages/reports` | Queue with auto cross-reference, lost/stolen auto-flag, complaints |
| FR-17 Vehicle details | everywhere detections appear, `pages/tracking/ByDescription.jsx` | Colour, make, model and body type; search by description |
| FR-18 Re-ID and behaviour | `DetectionDrawer`, `pages/tracking`, `pages/zones/LanesModal.jsx` | Vehicles that look the same, travel path, clone analysis, lanes for wrong-way and stopping alerts |
| FR-19 Offline sync | `pages/zones`, `dataStore.setCameraStatus` | Offline cameras cache events, sync on reconnect |
| NFR-07 Zone isolation | `hooks/useData.js` (`useScoped`) | Zone admins and officers only receive their own data |
| NFR-21 Health | Super Admin dashboard | CPU, memory, API latency, camera connectivity, refreshed every 30 s |
| NFR-24 Masking | `hooks/usePrivacy.js` | CNIC, phone, names |
| NFR-15 Help | `pages/help` | Searchable in-app guide |

Not in this module: FR-11 and FR-14 (citizen mobile app) and the AI engines FR-16 to FR-18 themselves. The dashboard displays their output.

## Design system

Light theme defined once in `src/theme.js` (antd tokens + `COLORS`/`TONES` for charts and inline styles) and mirrored as CSS variables in `src/index.css`. Shared building blocks live in `src/components/ui/Card.jsx` (`Card`, `CardHead`, `StatCard`, `StatusStrip`, `PageTop`, `Pill`, `EmptyState`) and `src/components/ui/Tags.jsx` (status, severity, priority and camera tags). Status colours for every domain object are in `src/data/constants.js`.

## Architecture: demo and backend modes

```
pages ──► services/dataService.js   (alerts, cases, reports, watchlist, zones, cameras, users, settings, audit)
      ──► services/authService.js   (login, OTP, session restore, sign-out)
      ──► services/realtime.js      (simulated engine or Socket.io)
            └─ backend calls go through services/api.js (one axios client: credentials, CSRF, 401 refresh, readable errors)
```

Pages never call the store's write actions directly. Each service function returns a Promise and picks the demo store or the REST endpoint based on `src/config.js`. Loading and error feedback comes from the `useAction()` hook in `src/hooks/useData.js`.

## Switches (`src/config.js`)

| Switch | Default | Meaning |
|---|---|---|
| `USE_MOCK_AUTH` | `true` | Demo users and OTP; no tokens are issued |
| `USE_MOCK_DATA` | `true` | Modules read and write the in-browser demo store |
| `USE_MOCK_REALTIME` | `true` | Simulated cameras, ANPR, attribute and Re-ID engines |
| `AUTH_TRANSPORT` | `cookie` | `cookie` (HttpOnly + CSRF header) or `bearer` (access token in memory only) |
| `ENDPOINTS` | provisional | REST paths used in backend mode |

Also: `REQUIRE_OTP`, `MOCK_OTP`, `SESSION_MINUTES`, `ALERT_ESCALATION_MIN`, `MAX_LOGIN_ATTEMPTS`, `LOCKOUT_SECONDS`, `HEALTH_REFRESH_SEC`, `RECONNECT_SEC`.

**Connecting the backend:** see [`docs/BACKEND_INTEGRATION.md`](docs/BACKEND_INTEGRATION.md) for the full contract, including the agreed Socket.io events (`detection:new`, `alert:new`, `camera:status`), the authentication flow, and the list of open questions for the backend team.

Map tiles come from OpenStreetMap and need internet access.

## Test checklist

* Sign in as each role (wrong password shows attempts left; 5 failures lock for 30 s; OTP `123456`).
* Zone Admin: acknowledge an alert on the dashboard, create a case and assign Officer User, add a watchlist plate.
* Officer: start the case, add a note, submit for review.
* Super Admin: approve and close the case, export the audit log (CSV and PDF), verify integrity, add a user, toggle a camera offline and back online.
* Check `/zone-admin/users` and `/officer/alerts`: both must show the 403 page.
* Resize to tablet and phone width: the sidebar becomes a drawer and nothing scrolls sideways.
