# IVVSP Backend

REST API for the IVVSP Citizen mobile app (`../IVVSP`). Node 20.11+, Express 5,
TypeScript (ESM), Prisma.

The mobile app is **plain JavaScript**, so nothing in this TypeScript build can
catch a renamed response field. `src/lib/serialize.ts` is therefore the contract:
each function's return type is exactly what a screen in `../IVVSP/app`
destructures. `npm run smoke` is the guard against drift.

## Getting started

```sh
npm install
cp .env.example .env      # then change both JWT secrets
npx prisma migrate dev    # creates prisma/dev.db
npm run seed              # demo citizen + plates for all three FR-10 outcomes
npm run dev               # http://localhost:5000/api
```

Verify:

```sh
curl http://localhost:5000/api/health
# {"success":true,"data":{"status":"ok","database":"up",...}}
```

### Demo account

| | |
|---|---|
| email | `citizen@example.com` |
| password | `Password123` |
| CNIC | `42101-1234567-9` |
| phone | `03001234567` |

Sign-in requires an OTP at every attempt. Outside production the code is echoed
as `devOtp` in the `POST /auth/login` response; production never includes it.

### Plates to try

| Plate | Result | Why |
|---|---|---|
| `LHR-1234` | `REGISTERED` | registry row exists, and it has 8 ANPR detections |
| `KHI-5678` | `STOLEN` | an active `PlateWatchlist` entry from a seeded FR-13 report |
| `ISB-9999` | `UNREGISTERED` | no registry row at all — still a 200, not a 404 |

`lhr 1234` and `LHR1234` resolve to the same row; the compact form is the
lookup key.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | tsx watch server |
| `npm run build` | tsc -> `dist/` |
| `npm start` | run the compiled build |
| `npm run typecheck` | tsc --noEmit |
| `npm run seed` | idempotent demo data |
| `npm run smoke` | 159-check end-to-end contract test (needs the server running) |
| `npm run studio` | Prisma Studio |

`npm run smoke` writes to the database. Every row it creates is namespaced to a
per-run email and a unique plate suffix, so it is safe to re-run and does not
disturb the seeded demo account.

## Response envelope

Every response is one of exactly two shapes, and no others:

```jsonc
{ "success": true,  "data": { /* payload */ } }
{ "success": false, "message": "…", "errors": [{ "field": "…", "message": "…" }] }
```

The client has one unwrapping path (`unwrap()` reads `response.data.data`) and
one error path (`normalizeError()` reads `message` / `errors`). A handler that
builds any other shape renders as an empty screen on the device with no
indication of why.

## Endpoints

| Method | Path | Auth | Requirement |
|---|---|---|---|
| `GET` | `/api/health` | — | liveness + database state |
| `POST` | `/api/auth/register` | — | FR-01 |
| `POST` | `/api/auth/login` | — | FR-01, returns a challenge, **never** tokens |
| `POST` | `/api/auth/verify-otp` | — | FR-01, the only endpoint that mints a session |
| `POST` | `/api/auth/refresh` | — | rotates the refresh token |
| `POST` | `/api/auth/logout` | — | idempotent |
| `GET` | `/api/auth/me` | yes | FR-01 |
| `GET` | `/api/vehicles/status?plate=` | — | FR-10, deliberately open |
| `GET` | `/api/vehicles/mine` | yes | FR-14 |
| `POST` | `/api/vehicles` | yes | FR-14, multipart |
| `GET` | `/api/vehicles/detections` | yes | FR-14, `?vehicleId=` or `?plate=` |
| `GET` | `/api/advisories` | — | FR-11 |
| `GET` | `/api/incidents/summary` | — | FR-11 |
| `GET` | `/api/reports/mine` | yes | merged FR-12/13/15 list |
| `POST` | `/api/reports/suspicious` | yes | FR-12, multipart |
| `POST` | `/api/plates/lost` | yes | FR-13, multipart, ownership proof required |
| `POST` | `/api/complaints` | yes | FR-15, multipart, description **or** voice note |

## Design decisions worth knowing

**2FA is structural, not decorative.** `POST /auth/login` returns only a
challenge id and a masked destination. Tokens are minted by `verify-otp` alone,
so there is no code path where a password alone produces a session.

**Nothing secret is stored.** OTPs and refresh tokens are persisted only as
SHA-256 digests; passwords are bcrypt. A database dump yields no usable session.

**Refresh tokens rotate, and replay revokes the family.** Presenting an
already-rotated token means it was stolen, so every live token for that user is
revoked and both parties must re-authenticate. The client queues concurrent
401s behind a single refresh (`services/api.js` in the app), so a screen firing
three parallel requests rotates exactly once.

**The FR-13 watchlist row is written in the same transaction as the report.** A
report saying a plate is stolen, with no watchlist row behind it, would be
accepted and then do nothing. The smoke test reads the plate back through
`/vehicles/status` to prove the row exists.

**Detection records are scoped to plates the citizen monitors.** ANPR rows
carry exact coordinates, timestamps and camera snapshots. `/vehicles/detections`
refuses a plate you are not monitoring, so a signed-in account cannot enumerate
sightings of any vehicle in the country.

**`GET /reports/mine` merges reports and complaints server-side.** The app
renders one tracking list and needs to tell the three flows apart, so a
complaint is given the synthetic type `TRAFFIC_COMPLAINT`.

**Location is enrichment, never a blocker.** Lat/lng are nullable throughout and
out-of-range values are treated as absent, because a permission refusal is a
normal outcome on a citizen's phone.

**The app talks to `http://10.0.2.2:5000/api` on the Android emulator** and
`http://localhost:5000/api` on the iOS simulator. Set `EXPO_PUBLIC_API_BASE_URL`
in `../IVVSP/.env` accordingly.

## Before deploying

- [ ] Set `NODE_ENV=production` — this stops `devOtp` being returned
- [ ] Replace both JWT secrets; the placeholder values abort the boot in production
- [ ] Move to PostgreSQL (`DATABASE_URL` plus `provider` in `schema.prisma`)
- [ ] Plug in a real SMS gateway where `POST /auth/login` sends the OTP
- [ ] Put uploads on durable storage rather than the local filesystem
- [ ] Set `CORS_ORIGIN` to the app's real origin instead of `*`
