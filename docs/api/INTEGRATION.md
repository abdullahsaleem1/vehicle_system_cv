# IVVSP API: integration guide for the dashboard and mobile app

This guide is for the two client teams:
- **Web dashboard** (React), used by super admins, zone admins and officers.
- **Mobile app** (React Native on Expo Go), used by citizens.

The full machine-readable contract is in [`openapi.json`](openapi.json). Import it into Postman or Insomnia, or open the interactive docs at `http://<laptop-ip>:8080/docs` while the API is running.

---

## 1. Connecting

| What | Value |
|---|---|
| Base URL (same laptop) | `http://127.0.0.1:8080` |
| Base URL (phone or another laptop on the same Wi-Fi) | `http://<laptop-LAN-IP>:8080`; find the IP with `ipconfig` |
| REST prefix | `/api/v1` |
| WebSocket | `ws://<host>:8080/ws?token=<access_token>` |
| Interactive docs | `http://<host>:8080/docs` |
| Health check (no login) | `GET /api/v1/system/ping` returns `{"ok": true}` |

**Expo Go needs the laptop's LAN IP, not `localhost`.** The phone and laptop must be on the same Wi-Fi. The first time the API starts, Windows asks whether to allow Python through the firewall. Allow it for **Private networks**.

Demo accounts are created by the seed script. Their passwords are in `services/api/seed_credentials.local.md` on the backend laptop, which is not committed to git. Ask the backend owner for them.

| Email | Role | Zone |
|---|---|---|
| superadmin@ivvsp.example.com | super_admin | all |
| zoneadmin.gulberg@ivvsp.example.com | zone_admin | Gulberg |
| zoneadmin.mall@ivvsp.example.com | zone_admin | Mall Road |
| officer.gulberg@ivvsp.example.com | officer | Gulberg |
| society.admin@ivvsp.example.com | society_admin | Ravi Gardens (invented town with four gates) |
| supervisor.ravi@ivvsp.example.com | zone_admin | Ravi Gardens, both sectors |
| operator.ravi@ivvsp.example.com | operator | Ravi Gardens, both sectors |
| guard.gate1@ivvsp.example.com, guard.gate3@ivvsp.example.com | guard | Gates 1 and 2; Gate 3 |
| officer.ravi@ivvsp.example.com | officer | Ravi Gardens, both sectors |
| auditor.ravi@ivvsp.example.com | auditor | Ravi Gardens |
| citizen@ivvsp.example.com | citizen | owns LEA-1856, already verified; resident of Ravi Gardens |
| citizen2@ivvsp.example.com | citizen | waiting to be approved as a resident |

---

## 2. Authentication

All endpoints except register, verify-otp, resend-otp, login, the `mfa/*` sign-in steps, forgot-password, reset-password, refresh and ping need the header

```
Authorization: Bearer <access_token>
```

### Login (both apps)
```http
POST /api/v1/auth/login
{"email": "citizen@ivvsp.example.com", "password": "..."}
```
Response (`TokenPair`):
```json
{
  "access_token": "eyJ...", "refresh_token": "eyJ...", "token_type": "bearer",
  "access_expires_at": "2026-12-16T10:00:00Z", "refresh_expires_at": "2026-12-23T09:00:00Z",
  "user": {"id": "uuid", "name": "Demo Citizen", "email": "...", "role": "citizen",
           "zone_id": null, "is_active": true, "is_verified": true,
           "phone": "0311*****11", "cnic": "35202-*****11-1",
           "mfa_enabled": false, "mfa_required": false, "locked_until": null},
  "media_token": "eyJ..."
}
```
- **Images and audio:** put `media_token` (not the access token) in `/media/...?token=<media_token>`. It opens media files only; an access token in a URL is refused (401). A refresh returns a new `media_token`. Alternatively send the normal `Authorization` header (for example Expo Image `source={{ uri, headers }}`).
- The access token lasts **60 minutes** and the refresh token **7 days**.
- Route by `user.role`. The dashboard should refuse `citizen`, and the mobile app should accept only `citizen`.
- The phone and CNIC are always masked in responses.
- **Lockout:** 5 wrong passwords (or two-factor codes) in a row lock the account for 15 minutes. The answer is **429** with `Retry-After` (seconds) and a message to show as-is; even the right password waits. A super admin can unlock staff (`POST /users/{id}/unlock`).
- **Citizens confirm every sign-in with an emailed code.** For a citizen, `POST /auth/login` answers **200** with an `MfaChallenge` whose `method` is `"email"`:
  ```json
  {"mfa_required": true, "mfa_setup": false, "mfa_token": "eyJ...", "expires_at": "...", "name": "...",
   "method": "email", "sent_to": "a***@example.com", "dev_otp": "123456"}
  ```
  Show a code screen ("sent to `sent_to`"), then `POST /auth/mfa/verify` with `{"mfa_token", "code"}`; it returns a `TokenPair`. `POST /auth/mfa/resend` with `{"mfa_token"}` emails a new code (at most one every 30 seconds) and returns `{"sent_to", "dev_otp"}`; the earlier code stops working. **503** means the email could not be sent. An unverified citizen gets the same challenge, and entering the code also verifies the account. Setting: `IVVSP_CITIZEN_LOGIN_CODE` (default on).

### Two-factor sign-in (staff, dashboard only)
Super admins and zone admins must use an authenticator app; officers may turn it on. For these accounts `POST /auth/login` answers **200** with an `MfaChallenge` instead of tokens:
```json
{"mfa_required": true, "mfa_setup": false, "mfa_token": "eyJ...", "expires_at": "...", "name": "..."}
```
- `mfa_setup: false`: `POST /auth/mfa/verify` with `{"mfa_token", "code"}`; `code` is the app's 6 digits or a recovery code `XXXXX-XXXXX`. Returns a `TokenPair`.
- `mfa_setup: true` (first sign-in): `POST /auth/mfa/setup` with `{"mfa_token"}` returns `{"secret", "otpauth_uri"}` (show the URI as a QR code), then `POST /auth/mfa/enable` with `{"mfa_token", "code"}` returns `{"recovery_codes": [8 codes, shown once], "session": TokenPair}`.
- The `mfa_token` lasts 5 minutes and works once. A code cannot be used twice.
- Signed in: `/auth/mfa/setup` + `/auth/mfa/enable` with the bearer header (no `mfa_token`) turn it on; `POST /auth/mfa/recovery-codes` `{"code"}` replaces the codes; `POST /auth/mfa/disable` `{"password", "code"}` turns it off where the role allows. A super admin clears a lost phone with `POST /users/{id}/reset-mfa`.

### Refresh
When any call returns **401**, call `POST /api/v1/auth/refresh` with `{"refresh_token": "..."}`. Store the new pair and retry once. Each refresh token works only once (rotation). If refresh also returns 401, send the user back to login.

### Logout
`POST /api/v1/auth/logout` with `{"refresh_token": "..."}` and the bearer header. Both tokens stop working immediately.

### Citizen registration (mobile)
```http
POST /api/v1/auth/register
{"name": "Ali Khan", "email": "ali@example.com", "password": "min 8 chars, letters+digits",
 "cnic": "35202-1234567-1", "phone": "03001234567", "consent": true}
```
- `consent` must be `true` (privacy notice, FR-01).
- CNIC format is `#####-#######-#`; the phone is `03XXXXXXXXX`.
- The 6-digit code is **emailed** to the address given (it expires in 10 minutes).
- Response is **201**: `{"user_id": "...", "otp_sent_to": "a***@example.com", "channel": "email", "dev_otp": "123456"}`.
  - **`dev_otp` is only present in development mode.** Show it in a debug banner during development; production never returns it.
  - **503** means the email could not be sent; nothing was created, so the user can simply try again.
- Then call `POST /api/v1/auth/verify-otp` with `{"user_id": "...", "code": "123456"}`. It returns a `TokenPair`, so the user is logged in.
- `POST /api/v1/auth/resend-otp` with `{"user_id": "..."}`.
- **409** means the email, phone or CNIC is already registered.

Other auth endpoints:
- `GET /auth/me`
- `POST /auth/change-password` with `{"current_password", "new_password"}` returns `{"detail", "session": TokenPair}`: replace the stored tokens with `session`, because every earlier token (on every device) stops working.
- Forgot password: `POST /auth/forgot-password` `{"email"}` always answers the same message (it does not reveal whether the account exists) and emails a code; then `POST /auth/reset-password` `{"email", "code", "new_password"}`. All existing sessions end.
- Passwords: at least 8 characters with letters and digits (registration, change, reset, staff accounts).
- `PUT /auth/push-token` with `{"push_token": "ExponentPushToken[...]"}`

---

## 3. Errors and conventions

| Status | Meaning | Body |
|---|---|---|
| 400 | Bad request (e.g. wrong OTP) | `{"detail": "message"}` |
| 401 | Missing, expired or revoked token | `{"detail": "..."}`: refresh, then log in again |
| 403 | Role or zone not allowed | `{"detail": "..."}` |
| 404 | Not found | `{"detail": "..."}` |
| 409 | Conflict (duplicate, invalid status change) | `{"detail": "..."}` |
| 415 | File type not allowed | `{"detail": "..."}` |
| 422 | Validation error | `{"detail": [{"loc": [...], "msg": "..."}]}` or `{"detail": "message"}` |
| 429 | More than 100 requests/minute from one IP (CORS preflight `OPTIONS` requests are not counted) | `{"detail": "Rate limit exceeded ..."}` |

Conventions:
- Show `detail` to the user when it is a string. When it is a list, show `detail[0].msg`.
- **Paged lists** take `?page=1&page_size=25` and return `{"items": [...], "total": 123, "page": 1, "page_size": 25, "total_capped": false}`. These are alerts, detections, watchlist, cases, audit logs and users.
  - `GET /detections` stops counting at 10,000. When `total_capped` is `true`, show the total as "10,000+". Paging past that still works. Counting millions of rows on every page would make the list slow.
- Times are ISO-8601 **UTC**. Convert to Asia/Karachi (UTC+5) for display.
- **Plates** are accepted in any form (`lea-1856`, `LEA 1856`) and stored as `LEA1856`. Responses carry `plate` (`LEA1856`) and `plate_display` (`LEA-1856`).
- **Images and files** come as relative URLs such as `"/media/detections/2026/12/16/abc.jpg"`. They are protected:
  - In `<img>` or `<Image>`, use `http://<host>:8080/media/...?token=<access_token>`.
  - With fetch or axios, send the bearer header.

---

## 4. Live updates (WebSocket)

Connect to `ws://<host>:8080/ws?token=<access_token>`.
- The first message is `{"event": "hello", "data": {"user_id", "role", "zone_id"}}`.
- Send the text `ping` every 30 s; the server replies `{"event": "pong"}`.
- An invalid token closes the socket with code **4401**. Refresh the token, then reconnect.
- Reconnect with backoff (1 s, 2 s, 5 s, then 10 s at most).

Every event has this envelope:
```json
{"event": "alert.created", "zone_id": "uuid-or-null", "data": {...}, "ts": "2026-12-16T09:00:00Z"}
```

| Event | Sent to | `data` | Use it to |
|---|---|---|---|
| `detection.created` | admins of that zone and super admins | a Detection, as in `GET /detections/{id}` | Prepend to the live feed |
| `alert.created` | same | an Alert | Toast or siren, alert list, badge |
| `alert.updated` | same | an Alert | Update the row's status |
| `camera.health` | same | `{camera_id, name, status, fps?}` | Camera status dots |
| `edge.synced` | same | `{camera_id, camera_name, inserted, duplicates}` | "Edge camera back online, 42 events synced" |
| `zone.created` | same | `{id, name}` | Refresh the zone list |
| `notification.created` | only the target user (citizens too) | `{id, kind, title, body, ref_type, ref_id}` | In-app notification and bell count |

Citizens receive only `notification.created`.

**Push on Expo Go.** Expo Go cannot receive remote push notifications on Android (that needs a development build). For the demo, the mobile app should:
- keep the WebSocket open while it is in the foreground;
- show a local notification with `expo-notifications` `scheduleNotificationAsync` when `notification.created` arrives;
- poll `GET /notifications/unread-count` when it returns to the foreground.

---

## 5. Mobile app (citizen) endpoints

Every one of these needs a citizen token. Admin tokens get 403.

| Screen | Call |
|---|---|
| Vehicle status check (FR-10) | `GET /citizen/vehicle-status/{plate}` returns `{plate, plate_display, indicator: green\|amber\|red, message, make, model, color, year, registration_status}`. **amber** means not in the registry. **red** means reported stolen or on the watchlist. Owner data is never returned. |
| Report suspicious vehicle (FR-12) | `POST /citizen/reports` as **multipart**: `report_type=suspicious_vehicle`, `description` (10+ chars), `plate?`, `lat`, `lng` (or `address`), `files` (repeatable, JPEG/PNG/MP4, up to 50 MB each) |
| Report lost/stolen plate (FR-13) | Same endpoint: `report_type=lost_plate` or `stolen_plate`, `plate` required, and **at least one file** (registration document photo). The plate waits as `pending_verification` until staff confirm ownership (`confirm_watchlist: true`); until then a sighting raises only a low-severity alert. |
| My reports | `GET /citizen/reports`, `GET /citizen/reports/{id}`; `status`: pending, under_review, resolved, dismissed. Each has a `reference` such as `RPT-20261216-AB12`. |
| Voice to text (FR-15) | `POST /citizen/transcribe` (multipart `audio`: m4a/mp3/wav/webm) returns `{text, language, duration_s, suggested_category}`. Runs locally on the server's CPU and takes about 5–10 s for a short clip (the first call after a server start adds about 10 s to load the model), so show a spinner and use a 60 s timeout. A 503 means speech recognition isn't installed on that server; if so, submit the audio with the complaint anyway. |
| Complaint (FR-15) | `POST /citizen/complaints` (multipart): `category` (reckless_driving, illegal_parking, signal_violation, road_hazard, other), `description?`, `audio?`, `plate?`, `lat`/`lng` or `address`, `files?`. Needs a description or audio. |
| My complaints | `GET /citizen/complaints` |
| Time and deadline | Both `POST`s take `occurred_at?` (ISO time) and `time_margin_min?` (how far off it can be, 0 to 720). Both lists return `due_at` (when the answer was promised), `late` and `can_reopen`. |
| Not solved | `POST /citizen/reports/{id}/reopen` or `/citizen/complaints/{id}/reopen` `{message}`: opens an answered item again, once, within 14 days. |
| My vehicles (FR-14) | `GET /citizen/vehicles`; `POST /citizen/vehicles` (multipart: `plate, year, document` file, and optionally `make, model, color, notify_pref` (push, sms, both); missing make, model or colour are taken from the registry record, or stored as "Not given"); `PATCH /citizen/vehicles/{id}` (JSON: `monitoring_enabled`, `notify_pref`); `DELETE`. If the registry owner's CNIC matches the citizen's, `verification` is `verified` straight away; otherwise it is `pending` until an admin approves it. |
| SOS | `POST /citizen/sos` `{kind, lat?, lng?, accuracy_m?, note?}` (kinds: robbery, accident, medical, fire, harassment, other). Without a location the call goes to the caller's own society. While it is open: `GET /citizen/sos/{id}` for `status` (sent, accepted, unanswered after two minutes, closed), `POST …/location`, and `POST …/safe`. Staff see the alert (`sos`, high) and `GET /sos/{id}` with the caller's phone number, which is logged. Acknowledging the alert tells the caller that help is coming. `POST /sos/{id}/incident` opens the vehicle search around the call. |
| Parked lock | `PATCH /citizen/vehicles/{id}` (JSON: `locked` true or false; `night_lock_from` and `night_lock_to`, such as `"23:00"` and `"06:00"`, or null for both). Verified vehicles only. If a camera sees the vehicle while it is locked, the owner gets a `parked_vehicle_moved` notification and staff a `parked_vehicle_moved` alert (`medium`, or `high` at an exit gate, where the guard is told too). `GET /citizen/vehicles` then has `moved: {seen_at, camera_name}`. `locked: false` answers "it is me" and closes the alert. A nightly lock ignores a vehicle that is entering at a gate or was seen in the last 30 minutes, so coming home late raises nothing. |
| Stolen vehicle | `POST /citizen/vehicles/{id}/stolen` `{note?}` puts a verified vehicle on the watchlist at once, raises a `high` alert, and records an incident at the last camera that saw it. `POST /citizen/vehicles/{id}/found` ends it. |
| Where was my car seen | `GET /citizen/vehicles/{id}/sightings` returns `[{detected_at, zone_name, camera_name}]`. Verified vehicles only. |
| Safety info (FR-11) | `GET /citizen/advisories`; `GET /citizen/safety-summary` returns `[{zone_id, zone_name, incidents_last_7_days, level: low\|moderate\|high}]`; `GET /citizen/zones` |
| Societies and visitor passes | `GET /citizen/societies`; `GET/POST /citizen/memberships` with `{society_id, unit}` asks to be listed as a resident; once approved, `GET/POST /citizen/passes` and `POST /citizen/passes/{id}/cancel`. The resident gets a `visitor_arrived` notification. |
| Notifications | `GET /notifications`; `GET /notifications/unread-count` returns `{"unread": n}`; `POST /notifications/{id}/read`; `POST /notifications/read-all` |

Multipart example (React Native):
```js
const fd = new FormData();
fd.append("report_type", "suspicious_vehicle");
fd.append("description", "White Corolla circling the school gate");
fd.append("plate", "LEA-1856");
fd.append("lat", String(coords.latitude));
fd.append("lng", String(coords.longitude));
fd.append("files", { uri: photo.uri, name: "photo.jpg", type: "image/jpeg" });
await fetch(`${API}/api/v1/citizen/reports`, {
  method: "POST", headers: { Authorization: `Bearer ${token}` }, body: fd,   // no Content-Type: fetch sets the boundary
});
```

---

## 6. Dashboard (admin) endpoints

Role rules (NFR-07):
- Where a person works sets which records they see: **super_admin** everything; **society_admin** and **auditor** one society; **zone_admin**, **operator** and **officer** one or more zones; **guard** chosen gates.
- What they may do is a list of permissions per role, which the super admin can edit (`GET /roles`, `PUT /roles` with `{role, permissions}`). The signed-in user carries `permissions`, `zone_ids` (null means every zone), `gate_ids` and `society_id`.
- People without `cases.manage`, such as officers, see **only cases assigned to them**, and cannot close cases.
- Hide menu items by permission, not by role. The server enforces these rules anyway, and a change applies at once.

| Page | Calls |
|---|---|
| Overview | `GET /stats/overview?day_start=` (KPI tiles; pass the viewer's local midnight as ISO-8601, e.g. `2026-12-17T00:00:00+05:00`, so "today" means their day, default midnight UTC); `GET /stats/detections-timeseries?hours=24`; `GET /stats/breakdown?field=vehicle_type\|color\|alert_type\|zone`; `GET /stats/hotspots` (lat/lng and counts for the map); `GET /alerts/counts` |
| Live monitoring (FR-02) | `GET /cameras`; WebSocket `detection.created`. **Live video:** call `GET /cameras/{id}/preview` just before showing the video. It returns `{port, path, expires_in}`; use `<img src="http://<host>:<port><path>">`. The link is signed and must be opened within 60 seconds; the worker refuses unsigned requests. |
| Detection fields | `plate` is null when nothing was read. `plate_crop_url` is set whenever the camera found a plate, read or not: plate null with a crop means **plate unreadable**, plate null without a crop means **no plate in view** (side angle, hidden by a rider). |
| Detection search (FR-17) | `GET /detections?plate=&zone_id=&camera_id=&vehicle_type=&color=&make=&model=&body_type=&has_plate=&since=&until=&page=`; `GET /detections/{id}` |
| Re-ID / vehicle path (FR-18) | `GET /detections/{id}/similar?limit=10&hours=24` returns `[{similarity, detection}]` (`threshold`, 0.5 by default, keeps 9 in 10 pictures of the same vehicle and 1 in 200 of other vehicles); `GET /vehicles/{plate}/path` returns chronological sightings with camera lat/lng (draw a polyline) |
| Alerts (FR-04) | `GET /alerts?status=&severity=&alert_type=&plate=&zone_id=`; `GET /alerts/{id}`; `POST /alerts/{id}/actions` with `{"action": "acknowledge\|escalate\|dismiss\|close\|assign\|link_case", "note"?, "assigned_to"?, "case_id"?}`. Types: accident, watchlist_hit, clone, speed, anomaly, suspicious_report, unusual_visit (wrong gate, night entry without a pass, overstay, circling; the reason is in the title). Repeat sightings of a plate update its open alert (`details.sightings`, `details.last_seen_at`, `details.last_camera`) and send `alert.updated`. Alerts carry `camera_id`, `camera_name`, `vehicle_type` and `vehicle_color` for the alert card. |
| Road safety | `GET /safety/accidents/{alert_id}`: the alert with `pictures`, `details.vehicles` (plate, looks, `left_scene`, `left_after_s`), `seen_after`, `witnesses` and `leads` (vehicles that look like one that left with an unread plate). `POST /safety/accidents/{alert_id}/response` with `{"called_1122"?, "outcome"?: "confirmed\|false_alarm", "injured"?, "note"?}`. `GET /safety/drivers?days=&at_least=`: plates with repeated wrong-way driving or speeding; `POST /safety/drivers/{plate}/warning` tells the resident who owns the vehicle. `GET /safety/roads?days=`: incidents per camera. |
| Watchlist (FR-09) | `GET /watchlist`; `POST /watchlist` with `{plate, reason: stolen\|wanted\|suspect\|lost_plate, notes?, expiry_date?}`; `PATCH /watchlist/{id}`; `DELETE /watchlist/{id}` |
| Cases (FR-05/06) | `GET /cases`; `POST /cases` with `{title, case_type, description, priority, zone_id?, alert_ids?, report_ids?}`; `GET /cases/{id}` (links, `timeline`, evidence; `created_by_name`, `assigned_to_name` and each evidence item's `uploaded_by_name` are included so officers, who cannot list users, see names rather than ids); `POST /cases/{id}/status` with `{status, resolution_notes?}`; `POST /cases/{id}/assign` with `{officer_id}`; `POST /cases/{id}/links` with `{target_type: alert\|report\|complaint\|detection, target_id}`; `POST /cases/{id}/notes` with `{body}`; `POST /cases/{id}/evidence` (multipart `file`, `description?`). Status flow: open → in_progress → under_review → closed (closing needs `resolution_notes` and a zone or super admin). |
| Citizen review queue | `GET /review/reports`, `POST /review/reports/{id}` with `{status, admin_notes?, confirm_watchlist?}`; `GET /review/complaints`, `POST /review/complaints/{id}`; `GET /review/vehicles`, `POST /review/vehicles/{id}?approve=true\|false`; `GET/POST /review/advisories`, `PATCH /review/advisories/{id}` |
| Deadlines | `GET /review/deadlines?days=30`: `open`, `late`, `answered`, `answered_in_time`, `median_hours`. When an answer is late, senior staff are told and the timeline gets the step `late`. |
| Camera evidence | `GET /review/{reports\|complaints}/{id}/cameras`: the plate the citizen named, the vehicles within 300 m around that time, and driving alerts there (`vehicles.search`). `POST /review/{reports\|complaints}/{id}/incident` opens the full search as an incident. |
| Societies and gates | `GET/POST /societies`, `PATCH /societies/{id}` (`visitor_timeout_hours`, `resident_timeout_days`, `night_from_hour`, `night_to_hour`); `GET/POST /gates` with `{name, zone_id}`, `PATCH /gates/{id}` with `{name?, active?}`. A zone joins a society with `society_id`. A camera joins a gate with `gate_id` and `gate_direction` (entry, exit, both). |
| Gate log | `GET /gate-events?gate_id=&plate=&page=`; `GET /visits?status=&plate=&page=` (status: inside, left, exit_not_seen, entry_not_seen); `GET /visits/summary` returns who is inside now; `POST /gates/{id}/passages` with `{plate, direction, note?, occurred_at?}` adds one by hand. Entering at one gate and leaving at another is one visit. The WebSocket sends `gate.passage` to people who may see that gate's log. |
| Visitor passes and residents | `GET/POST /passes` with `{society_id, plate, visitor_name, unit, gate_ids, valid_from, valid_until}` (no gates means every gate); `POST /passes/{id}/cancel`; `GET /residents`, `POST /residents/{id}?approve=true\|false` |
| Zones and cameras (FR-03) | `GET/POST /zones` (GeoJSON Polygon `boundary`); `PATCH/DELETE /zones/{id}`; `GET/POST /cameras`, `PATCH/DELETE /cameras/{id}`; `POST /cameras/{id}/check` returns `{reachable, detail, width, height, fps}` (up to 15 s; give the request a 30 s timeout); `POST /cameras/check-url` with `{stream_url}` runs the same check on a URL or video file **before** the camera is registered (super admin). `GET/POST /cameras/{id}/device-keys` with `{label}` and `DELETE /cameras/{id}/device-keys/{key_id}` manage a camera's ingest keys (super admin; the key is shown once and sent as `X-Ingest-Token`; production refuses the shared token). `alert_thresholds` keys: `min_plate_confidence`, `speed_limit_kmh`, `clone_window_min`. Cameras report `preview_port` (their live MJPEG port) in `GET /cameras`. |
| Users | `GET /users`, `POST /users` (with `zone_id` and `zone_ids`, `gate_ids` or `society_id`, as the role needs; nobody can create an account stronger than their own), `PATCH /users/{id}`, `GET /users/officers`; `POST /users/{id}/reset-password` with `{password}` (8-128 characters, super admin) |
| Audit trail (FR-08) | `GET /audit-logs?actor_id=&action=&since=&until=`; `GET /audit-logs/export` (CSV, super admin); `GET /audit-logs/verify` (zone or super admin) recomputes the tamper-evident hash chain and returns `{ok, checked, broken_at_id, unchained_legacy_entries}`. Every entry carries `chain_seq`, `prev_hash` and `hash`; changing or deleting an old entry breaks the chain from that point. |
| Security report | `GET /readiness?society_id=&days=30` (`audit.view`): `checks` with `status` (ok, attention, problem, none), `finding` and `action`; and the figures behind them: camera uptime and hours off, gate records and days without one, visits, residents, staff accounts, and answer times for high alerts, SOS calls and complaints. |
| Privacy (FR-07) | `GET/PUT /settings/privacy`; `GET /settings/privacy/purge/preview` returns `{detections}` (how many a purge would delete now); `POST /settings/privacy/purge`; `GET /consents?page=` (citizen consent records); `GET /exports/citizens.csv`. All super admin. |
| System health | `GET /system/health` (super admin): CPU, RAM, GPU, database and camera counts, p50/p95 API latency |
| Edge sync | `GET /edge/batches` lists what edge devices sent after an outage. Everyday events also arrive through `POST /edge/sync` but are not listed, and only a catch-up sends `edge.synced`. |

CSV downloads need the bearer header. Fetch them as a blob, or append `?token=` to the URL.

---

### Plates, searches and escalation

| Endpoint | Notes |
|---|---|
| `GET /vehicles/{plate}?hours=168&reason=...` | Registration record (demo data, never the owner), watchlist reason and sightings. |
| `POST /detections/{id}/plate` `{"plate": "LEA-1856"}` | Correct a misread plate (`plates.correct`). Alerts that rest only on the wrong reading are closed, the gate log moves to the new plate and the rules run again. Sends `detection.updated`. |

Every search for one plate (`/vehicles/{plate}`, `/vehicles/{plate}/path`, `/detections?plate=`) is written to the audit
log. Operators get `422` without a `reason` of at least 5 characters. An alert still `new` after 30 minutes
(`IVVSP_ALERT_ESCALATION_MINUTES`, 0 turns it off) becomes `escalated`, and the society's admins and the owner are told.

### What a vehicle looks like, and what it does

`GET /detections/describe?text=red Mehran near Gate 2 last night` finds vehicles without a plate (`vehicles.search`; each
search is in the audit log). It understands colours, body types, 33 models, makes, zones, gates, cameras, times and part
of a plate, in English and some Roman Urdu ("kal", "raat", "laal"). The answer has `understood`, with the words it could
not use in `unused`, and `items` of `{detection, full_match}`. `full_match: false` means a near colour, or a detail the
camera could not read.

Detections carry `make`, `model`, `model_confidence`, `body_type` and `body_type_confidence`. Make and model are null
when the camera is not sure. Signatures are compared only when they come from the same image model (`embedding_version`),
so vehicles seen before an upgrade do not match vehicles seen after it.

`PATCH /cameras/{id}` with `lanes: [{name, polygon, direction, no_stopping}]` sets the lanes for behaviour alerts. Points
are shares of the picture's width and height; `direction` is `[from, to]`. The camera worker picks up a change within a
minute and sends `wrong_way` and `stopped_vehicle` to `POST /ingest/anomalies`. A repeated `client_event_id` is stored once.

The worker also sends `accident`, with up to four pictures in `pictures_b64` and the tracks at the place in
`details.track_ids`. A second accident from the same camera within 90 seconds joins the first. When it is known which
vehicles drove away, the worker sends `accident_update` with `details.accident` (the first event's `client_event_id`) and
`details.vehicles`. `details.place_share` is the place as shares of the picture (x, y). When staff answer `false_alarm`, that
place and its confidence come back to the worker for 30 days as `false_accidents` in `GET /ingest/cameras`, and the camera is
stricter there. An accident that nobody answers within 3 minutes goes to senior staff
(`IVVSP_ACCIDENT_ESCALATION_MINUTES`, 0 turns it off). `IVVSP_ACCIDENTS=false` on the worker turns the detection off.

### Which vehicles were near an incident

`POST /incidents` `{kind, occurred_at, lat, lng, address?, description}` records a robbery, theft, hit and run, accident,
harassment or other incident (`vehicles.search`). `GET /incidents/{id}/vehicles?radius_m=500&minutes_before=30&minutes_after=30&looks=white Civic`
lists the vehicles that the cameras around it saw, and needs no gate. Each has a `level` (`high`, `medium`, `low`) and
`reasons` in words: a watchlist entry, a plate of another vehicle, an alert at that time, no visitor pass, leaving soon
after, the witness's description, or the same vehicle near another incident within 30 days. `repeat_other_plate` means
that it looked like the same car under another plate. The level says where to look first; it is not evidence. Every
search is in the audit log. `POST /incidents/{id}/case` `{detection_ids}` opens a case with the chosen vehicles, or adds
them to the incident's open case (`cases.manage`).

### Webhooks (platform owner)

`POST /webhooks` `{name, url, events, society_id?}` returns the signing `secret` once. `GET /webhooks/events` lists the
events. Each message is a JSON `POST`: `{"id", "event", "created_at", "data"}`. To check one, compute the hex
HMAC-SHA256 of `<X-IVVSP-Timestamp>.<raw body>` with the secret, compare it with `X-IVVSP-Signature`, and refuse a
timestamp more than 5 minutes old. Answer with any 2xx within 5 seconds. Anything else is tried again after 30 s, 2 min,
10 min, 1 h and 6 h. A message can arrive twice, so ignore an `id` you have already handled. Addresses must be public
and use https unless `IVVSP_WEBHOOK_ALLOW_PRIVATE=true` (for a barrier controller on the same network, or a demo).

### Citizen timeline and the public site

Every report and complaint of a citizen has a `timeline`: `[{step, message, at}]` with the steps `received`,
`under_review`, `assigned`, `investigating`, `resolved` and `dismissed`. Linking it to a case, assigning the case,
starting it and closing it add steps by themselves. Staff write to the citizen with `message_to_citizen` on
`POST /review/reports/{id}`, `POST /review/complaints/{id}` and `POST /cases/{id}/status`. `admin_notes`, case notes and
resolution notes are never sent to citizens.

| Endpoint | Notes |
|---|---|
| `GET /public/transparency` | No sign-in. Totals and retention only, counted at most every 10 minutes. |
| `POST /public/demo-requests` | No sign-in, 5 an hour per address. `website` is a spam trap and must stay empty. |
| `POST /citizen/deletion-request` | A citizen asks staff to delete their data. One open request each. |
| `GET`, `PATCH /contact-requests` | Platform owner (`contacts.manage`). |

Behind a reverse proxy, start uvicorn with `--proxy-headers --forwarded-allow-ips <proxy address>`, otherwise every
visitor shares one rate limit. The marketing site and the citizen portal are described in `marketing-site/README.md`.

### Phone notifications

The app registers its Expo push token with `PUT /auth/push-token`. The API sends through Expo's push service, so the
title and text of a message pass through Expo and Google or Apple. `IVVSP_PUSH_ENABLED=false` turns this off. Phones
receive them only in an installed build, not in Expo Go on Android:

1. Create a free Expo account, then run `npx eas-cli init` in `FYP/IVVSP`. It writes `extra.eas.projectId` to `app.json`.
2. Create a Firebase project for `pk.gov.ivvsp.citizen`, add its `google-services.json` to the app and upload its FCM V1
   service account key with `npx eas-cli credentials` (https://docs.expo.dev/push-notifications/fcm-credentials/).
3. Build with `npx eas-cli build --profile preview --platform android` and install it. iPhones need a paid Apple account.

Until then the app shows every message in its own Notifications screen.

## 7. Running the backend (backend laptop)

The quickest way to have everything running, websites included, is Docker: see [deploy/README.md](../../deploy/README.md). Its API is at
`https://api.localhost`, and a camera's live view is at `https://api.<domain>/live/<port><path>` with the `port` and `path` from
`GET /cameras/{id}/preview`. The steps below start only the database and the API, for working on the code.

```powershell
powershell -ExecutionPolicy Bypass -File infra\db.ps1 start          # PostgreSQL on 127.0.0.1:5433
powershell -ExecutionPolicy Bypass -File infra\start_api.ps1         # API on 0.0.0.0:8080, 4 worker processes
```
- `start_api.ps1 -Workers 1` runs a single process (easier to debug). Live events still reach every WebSocket client with 4 workers, because the processes share events through PostgreSQL.
- The rate limit (100 requests/minute per IP) is counted in each worker process, so a client's real allowance is up to 100 per worker. CORS preflights are not counted, so the dashboard's first load fits easily.
- `/ws` needs the `websockets` package, which `services/api/requirements.txt` now installs. If `/ws` returns 404, run `pip install -r services/api/requirements.txt`.
To feed a video into a camera (shows up live in the dashboard):
```powershell
$env:PYTHONPATH="services\vision"
yolo_env\Scripts\python.exe -m ivvsp_vision.worker --camera-name "Liberty Chowk Cam 1" --source demo\videos\cars_slideshow.mp4 --realtime --loop --preview-port 8090
```
