/**
 * End-to-end smoke test.
 *
 * This is a CONTRACT test, not a unit test. The mobile app is plain JavaScript,
 * so nothing in the TypeScript build can catch a renamed response field — the
 * only way to know `serialize.ts` still matches `IVVSP/app/` is to call every
 * endpoint and assert on the exact field names the screens destructure.
 *
 * Two deliberate properties:
 *
 *   * It runs against a real listening server over HTTP, not a mounted app, so
 *     the middleware chain (cors, auth, multer, error handler) is exercised too.
 *   * It mutates the dev database. Every write is namespaced to a fresh
 *     per-run email and a unique plate suffix, so repeated runs do not collide
 *     and the seeded demo data is left intact.
 *
 * Run with the server already listening:  npm run dev   (then)  npm run smoke
 */

import { env } from '../src/config/env.js';

// ---------------------------------------------------------------------------
// Harness
// ---------------------------------------------------------------------------

const BASE = `http://localhost:${env.port}/api`;

let passed = 0;
const failures: string[] = [];

function check(label: string, condition: boolean, detail?: unknown): void {
  if (condition) {
    passed += 1;
    console.log(`  \u2713 ${label}`);
  } else {
    failures.push(label);
    console.log(`  \u2717 ${label}${detail === undefined ? '' : ` \u2014 got ${JSON.stringify(detail)}`}`);
  }
}

function section(title: string): void {
  console.log(`\n${title}`);
}

/**
 * One request, returning the raw envelope plus the unwrapped payload.
 *
 * Mirrors `unwrap()` in `IVVSP/services/api.js` exactly: the client reads
 * `response.data.data`, so a response that only has `data.success` would render
 * as an empty screen on the device. Asserting on that here is the point.
 */
async function call(
  method: string,
  path: string,
  options: { token?: string; body?: unknown; form?: FormData } = {},
): Promise<{ status: number; envelope: any; payload: any }> {
  const headers: Record<string, string> = {};
  if (options.token) headers.Authorization = `Bearer ${options.token}`;

  let body: BodyInit | undefined;
  if (options.form) {
    body = options.form;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }

  const response = await fetch(`${BASE}${path}`, { method, headers, body });
  const envelope: any = await response.json().catch(() => null);

  return {
    status: response.status,
    envelope,
    payload: envelope?.data ?? null,
  };
}

const get = (path: string, token?: string) => call('GET', path, { token });
const post = (path: string, body?: unknown, token?: string) =>
  call('POST', path, { token, body: body ?? {} });

/** A tiny but genuinely valid JPEG, so multer's MIME filter and the write both run. */
function jpegBlob(): Blob {
  // 1x1 grey JPEG.
  const bytes = Uint8Array.from(
    atob(
      '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a' +
        'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA' +
        'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==',
    ),
    (c) => c.charCodeAt(0),
  );
  return new Blob([bytes], { type: 'image/jpeg' });
}

function filePart(field: string, filename: string, type = 'image/jpeg'): FormData {
  const form = new FormData();
  form.append(field, jpegBlob(), filename);
  return form;
}

function withFields(form: FormData, fields: Record<string, string | undefined>): FormData {
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined) form.append(key, value);
  }
  return form;
}

// A unique identity per run so the script is safely re-runnable against dev.db.
// `RUN` is alphanumeric (usable in a plate and an email), `RUN_DIGITS` is
// digits-only (the CNIC pattern admits nothing else).
const RUN = Date.now().toString(36).toUpperCase().slice(-6);
const RUN_DIGITS = String(Date.now()).slice(-7);
const EMAIL = `smoke+${RUN.toLowerCase()}@example.com`;
// Plates must end in digits — a Pakistani plate is letters then 3-4 digits, so
// the base36 run id cannot be used as a plate suffix directly.
const PLATE_SUFFIX = RUN_DIGITS.slice(-4);
// CNIC is `NNNNN-NNNNNNN-N`; the phone must be a real-looking 03xx number, and
// two runs in the same second must not collide on either.
const CNIC = `42101-${RUN_DIGITS.slice(0, 7)}-${RUN_DIGITS.slice(-1)}`;
const PHONE = `0300${RUN_DIGITS.slice(-7)}`;

// ---------------------------------------------------------------------------
// 1. Health
// ---------------------------------------------------------------------------
section('1. Health');
{
  const { status, payload } = await get('/health');
  check('GET /health returns 200', status === 200, status);
  check('reports the database as up', payload?.database === 'up', payload?.database);
  check('reports status ok', payload?.status === 'ok', payload?.status);
}

// ---------------------------------------------------------------------------
// 2. Registration validation
// ---------------------------------------------------------------------------
section('2. Registration (FR-01)');
{
  const bad = await post('/auth/register', {
    fullName: 'X',
    email: 'not-an-email',
    cnic: '123',
    phone: '12345',
    password: 'short',
  });
  check('rejects an invalid body with 400', bad.status === 400, bad.status);
  check('error envelope carries field errors', Array.isArray(bad.envelope?.errors), bad.envelope);

  const registered = await post('/auth/register', {
    fullName: `Smoke Tester ${RUN}`,
    email: EMAIL,
    cnic: CNIC,
    phone: PHONE,
    password: 'Password123',
  });
  check('creates the account with 201', registered.status === 201, registered.status);
  check('returns the user, not a session', registered.payload?.user?.email === EMAIL, registered.payload);
  check('does NOT return an access token on register', !registered.payload?.accessToken, registered.payload);
  check('never returns the password hash', !JSON.stringify(registered.payload).includes('passwordHash'));

  const duplicate = await post('/auth/register', {
    fullName: `Smoke Tester ${RUN}`,
    email: EMAIL,
    cnic: CNIC,
    phone: PHONE,
    password: 'Password123',
  });
  check('duplicate registration is a 409', duplicate.status === 409, duplicate.status);
}

// ---------------------------------------------------------------------------
// 3. Login -> OTP -> session
// ---------------------------------------------------------------------------
section('3. Login and mandatory 2FA (FR-01)');
let accessToken = '';
let refreshToken = '';
{
  const wrong = await post('/auth/login', { email: EMAIL, password: 'WrongPassword1' });
  check('wrong password is a 401', wrong.status === 401, wrong.status);
  check(
    'wrong password gives no hint that the account exists',
    /incorrect/i.test(wrong.envelope?.message ?? ''),
    wrong.envelope?.message,
  );

  const login = await post('/auth/login', { email: EMAIL, password: 'Password123' });
  check('login returns 200', login.status === 200, login.status);
  check('login returns a challengeId', typeof login.payload?.challengeId === 'string');
  check('login masks the destination', /\*/.test(login.payload?.maskedDestination ?? ''), login.payload?.maskedDestination);
  check('login returns NO tokens (2FA is mandatory)', !login.payload?.accessToken && !login.payload?.refreshToken, login.payload);
  check('dev build echoes devOtp', typeof login.payload?.devOtp === 'string', login.payload?.devOtp);

  const badOtp = await post('/auth/verify-otp', {
    challengeId: login.payload.challengeId,
    otp: '000000',
  });
  check('a wrong OTP is rejected', badOtp.status === 400 || badOtp.status === 423, badOtp.status);

  const verified = await post('/auth/verify-otp', {
    challengeId: login.payload.challengeId,
    otp: login.payload.devOtp,
  });
  check('verify-otp returns 200', verified.status === 200, verified.status);
  check('verify-otp returns an access token', typeof verified.payload?.accessToken === 'string');
  check('verify-otp returns a refresh token', typeof verified.payload?.refreshToken === 'string');
  check('verify-otp returns the user', verified.payload?.user?.email === EMAIL);
  accessToken = verified.payload.accessToken;
  refreshToken = verified.payload.refreshToken;

  const replay = await post('/auth/verify-otp', {
    challengeId: login.payload.challengeId,
    otp: login.payload.devOtp,
  });
  check('a consumed challenge cannot be replayed', replay.status === 400, replay.status);
}

// ---------------------------------------------------------------------------
// 4. Authenticated access
// ---------------------------------------------------------------------------
section('4. Session and token rotation (NFR-22)');
{
  const anonymous = await get('/auth/me');
  check('GET /auth/me without a token is a 401', anonymous.status === 401, anonymous.status);

  const me = await get('/auth/me', accessToken);
  check('GET /auth/me with a token is a 200', me.status === 200, me.status);
  check('me returns fullName', typeof me.payload?.fullName === 'string');
  check('me returns cnic', typeof me.payload?.cnic === 'string');
  check('me returns phone', typeof me.payload?.phone === 'string');

  const refreshed = await post('/auth/refresh', { refreshToken });
  check('refresh returns a new pair', typeof refreshed.payload?.accessToken === 'string' && typeof refreshed.payload?.refreshToken === 'string');
  // The refresh token is the one that must differ — it carries a random `jti`.
  // The access token may come back byte-identical, because it is a stateless
  // signature over `{sub, email, type}` with a one-second `iat`; re-signing
  // within the same second yields the same string. That is harmless.
  check('the refresh token rotates', refreshed.payload?.refreshToken !== refreshToken);

  const oldAccess = accessToken;
  accessToken = refreshed.payload.accessToken;
  const previousRefresh = refreshToken;
  refreshToken = refreshed.payload.refreshToken;

  const reused = await post('/auth/refresh', { refreshToken: previousRefresh });
  check('replaying a rotated refresh token is a 401', reused.status === 401, reused.status);

  // Replay must revoke the whole family, which logs out the legitimate client
  // too. That is the intended trade: one stolen token, both parties re-auth.
  const afterReplay = await post('/auth/refresh', { refreshToken });
  check('token-family revocation also kills the live token', afterReplay.status === 401, afterReplay.status);

  // Re-establish a session for the rest of the run.
  const login = await post('/auth/login', { email: EMAIL, password: 'Password123' });
  const verified = await post('/auth/verify-otp', {
    challengeId: login.payload.challengeId,
    otp: login.payload.devOtp,
  });
  accessToken = verified.payload.accessToken;
  refreshToken = verified.payload.refreshToken;
  check('can sign in again after a family revocation', verified.status === 200, verified.status);
  void oldAccess;
}

// ---------------------------------------------------------------------------
// 5. FR-10 vehicle status
// ---------------------------------------------------------------------------
section('5. Vehicle status (FR-10)');
{
  for (const plate of ['LHR-1234', 'lhr 1234', 'LHR1234']) {
    const { status, payload } = await get(`/vehicles/status?plate=${encodeURIComponent(plate)}`);
    check(`${plate} normalises to the same lookup`, payload?.plate === 'LHR-1234', payload?.plate);
    check(`${plate} is REGISTERED`, payload?.status === 'REGISTERED', payload?.status);
    check(`${plate} carries ownerName`, typeof payload?.ownerName === 'string', payload?.ownerName);
    check(`${plate} uses yearOfManufacture`, typeof payload?.yearOfManufacture === 'number', payload?.yearOfManufacture);
    check(`${plate} carries checkedAt`, typeof payload?.checkedAt === 'string');
    void status;
  }

  const stolen = await get('/vehicles/status?plate=KHI-5678');
  check('KHI-5678 is STOLEN', stolen.payload?.status === 'STOLEN', stolen.payload?.status);
  check('KHI-5678 carries watchlistReason', typeof stolen.payload?.watchlistReason === 'string');
  check('KHI-5678 carries reportedAt', typeof stolen.payload?.reportedAt === 'string');

  const unregistered = await get('/vehicles/status?plate=ISB-9999');
  check('ISB-9999 is UNREGISTERED', unregistered.payload?.status === 'UNREGISTERED', unregistered.payload?.status);
  check('an unknown plate is 200, not 404 — it is the common case', unregistered.status === 200, unregistered.status);

  const garbage = await get('/vehicles/status?plate=not-a-plate');
  check('an unparseable plate is a 400', garbage.status === 400, garbage.status);

  const missing = await get('/vehicles/status');
  check('a missing plate is a 400', missing.status === 400, missing.status);
}

// ---------------------------------------------------------------------------
// 6. FR-11 advisories and incident summary
// ---------------------------------------------------------------------------
section('6. Advisories and incident density (FR-11)');
{
  const all = await get('/advisories');
  check('GET /advisories is a 200', all.status === 200, all.status);
  check('returns an advisories array', Array.isArray(all.payload?.advisories));
  check(
    'expired advisories are filtered out',
    all.payload.advisories.every((a: any) => !a.expiresAt || new Date(a.expiresAt) > new Date()),
    all.payload.advisories.length,
  );
  const first = all.payload.advisories[0];
  check('advisory exposes title/body/severity/publishedAt',
    typeof first?.title === 'string' && typeof first?.body === 'string' &&
    typeof first?.severity === 'string' && typeof first?.publishedAt === 'string', first);

  const serious = await get('/advisories?minSeverity=HIGH');
  check('minSeverity filters', serious.status === 200 && serious.payload.advisories.length > 0, serious.status);
  check('only HIGH+ come back',
    serious.payload.advisories.every((a: any) => ['HIGH', 'CRITICAL'].includes(a.severity)),
    serious.payload.advisories.map((a: any) => a.severity));

  const summary = await get('/incidents/summary?city=LHE');
  check('GET /incidents/summary is a 200', summary.status === 200, summary.status);
  check('exposes totalIncidents', typeof summary.payload?.totalIncidents === 'number', summary.payload?.totalIncidents);
  check('exposes level', ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'].includes(summary.payload?.level), summary.payload?.level);
  check('exposes periodLabel', typeof summary.payload?.periodLabel === 'string');
  check('exposes snapshotDate', typeof summary.payload?.snapshotDate === 'string');
  check('exposes a zones array', Array.isArray(summary.payload?.zones));

  const unknownZone = await get('/incidents/summary?city=XXX');
  check('an unknown zone is a 200 with zeroes, not an error', unknownZone.status === 200, unknownZone.status);
  check('an unknown zone reports zero incidents', unknownZone.payload?.totalIncidents === 0, unknownZone.payload?.totalIncidents);
}

// ---------------------------------------------------------------------------
// 7. FR-14 monitored vehicles
// ---------------------------------------------------------------------------
section('7. Monitored vehicles (FR-14)');
{
  const anonymous = await get('/vehicles/mine');
  check('GET /vehicles/mine requires auth', anonymous.status === 401, anonymous.status);

  const seeded = await get('/vehicles/mine', accessToken);
  check('new account starts with no vehicles', seeded.payload?.vehicles?.length === 0, seeded.payload);

  const plate = `LHR${PLATE_SUFFIX}`;
  const badPlate = await call('POST', '/vehicles', {
    token: accessToken,
    form: withFields(new FormData(), { plate: 'nope' }),
  });
  check('an invalid plate is a 400', badPlate.status === 400, badPlate.status);

  const form = withFields(new FormData(), {
    plate,
    make: 'Toyota',
    model: 'Corolla',
    color: 'White',
    yearOfManufacture: '2021',
    chassisNumber: 'JTDBR32E160123456',
    nickname: 'Family Car',
    isPrimary: 'false',
  });
  form.append('vehiclePhoto', jpegBlob(), 'car.jpg');

  const created = await call('POST', '/vehicles', { token: accessToken, form });
  check('POST /vehicles is a 201', created.status === 201, created.status);
  check('nests the vehicle under `vehicle`', typeof created.payload?.vehicle?.id === 'string', created.payload);
  check('the first vehicle becomes primary automatically', created.payload?.vehicle?.isPrimary === true, created.payload?.vehicle);
  check('exposes yearOfManufacture', created.payload?.vehicle?.yearOfManufacture === 2021, created.payload?.vehicle?.yearOfManufacture);
  check('exposes monitoringStatus ACTIVE', created.payload?.vehicle?.monitoringStatus === 'ACTIVE');
  check('returns a monitoring note', typeof created.payload?.monitoring?.note === 'string', created.payload?.monitoring);
  check('the uploaded photo is stored', typeof created.payload?.vehicle?.photoUrl === 'string', created.payload?.vehicle?.photoUrl);

  const duplicate = await call('POST', '/vehicles', {
    token: accessToken,
    form: withFields(new FormData(), { plate }),
  });
  check('adding the same plate twice is a 409', duplicate.status === 409, duplicate.status);

  const badYear = await call('POST', '/vehicles', {
    token: accessToken,
    form: withFields(new FormData(), { plate: `ISB${PLATE_SUFFIX}`, yearOfManufacture: '1800' }),
  });
  check('an absurd year is a 400', badYear.status === 400, badYear.status);

  const second = await call('POST', '/vehicles', {
    token: accessToken,
    form: withFields(new FormData(), { plate: `ISB${PLATE_SUFFIX}`, make: 'Honda', model: 'City' }),
  });
  check('a second vehicle is created', second.status === 201, second.status);
  check('the second vehicle is not primary', second.payload?.vehicle?.isPrimary === false, second.payload?.vehicle);

  const list = await get('/vehicles/mine', accessToken);
  check('both vehicles are listed', list.payload?.vehicles?.length === 2, list.payload?.vehicles?.length);
  check('detectionCount starts at zero for an unseen plate',
    list.payload?.vehicles?.find((v: any) => v.plate === `LHR-${PLATE_SUFFIX}`)?.detectionCount === 0);
  check('the primary vehicle sorts first', list.payload?.vehicles?.[0]?.isPrimary === true, list.payload?.vehicles?.[0]);
  check('detectionCount is present', typeof list.payload?.vehicles?.[0]?.detectionCount === 'number', list.payload?.vehicles?.[0]);

  const byId = await get(`/vehicles/detections?vehicleId=${created.payload.vehicle.id}`, accessToken);
  check('detections by vehicleId is a 200', byId.status === 200, byId.status);
  check('detections returns an array', Array.isArray(byId.payload?.detections));
  check('detections returns a total', typeof byId.payload?.total === 'number');

  const byPlate = await get(`/vehicles/detections?plate=${plate}`, accessToken);
  check('detections by plate is a 200', byPlate.status === 200, byPlate.status);

  const noTarget = await get('/vehicles/detections', accessToken);
  check('detections without a target is a 400', noTarget.status === 400, noTarget.status);

  // The seeded citizen owns LHR-1234. Guessing their vehicle id, or asking for
  // their plate directly, must both be refused — detection rows are ANPR
  // surveillance records and are readable only for a plate you monitor.
  const otherUsers = await get('/vehicles/detections?vehicleId=cm0000000000000000000', accessToken);
  check('another citizen\'s vehicle id is a 404', otherUsers.status === 404, otherUsers.status);

  const notMine = await get('/vehicles/detections?plate=LHR-1234', accessToken);
  check('a plate you do not monitor is a 404', notMine.status === 404, notMine.status);

  // Monitor the seeded plate so the real detection rows can be read back through
  // the exact API the app calls.
  const adopted = await call('POST', '/vehicles', {
    token: accessToken,
    form: withFields(new FormData(), { plate: 'LHR-1234', make: 'Honda', model: 'City' }),
  });
  check('the seeded plate can be added for monitoring', adopted.status === 201, adopted.status);

  // The seeded detections, read through the API the app uses.
  const seededList = await get('/vehicles/detections?plate=LHR-1234&limit=50', accessToken);
  check('seeded ANPR detections are readable', (seededList.payload?.detections?.length ?? 0) > 0, seededList.payload?.total);
  const detection = seededList.payload?.detections?.[0];
  check('detection exposes camera.name and cameraName',
    typeof detection?.camera?.name === 'string' && typeof detection?.cameraName === 'string', detection);
  check('detection exposes the snapshot under both names',
    typeof detection?.snapshotUrl === 'string' && typeof detection?.imageUrl === 'string',
    { snapshotUrl: detection?.snapshotUrl, imageUrl: detection?.imageUrl });
  check('confidence is an integer 0-100',
    Number.isInteger(detection?.confidence) && detection.confidence >= 0 && detection.confidence <= 100,
    detection?.confidence);
  check('detection exposes capturedAt', typeof detection?.capturedAt === 'string');
  check('at least one seeded detection is flagged',
    seededList.payload.detections.some((d: any) => d.isAlert === true));
}

// ---------------------------------------------------------------------------
// 8. FR-12 suspicious report
// ---------------------------------------------------------------------------
section('8. Suspicious activity report (FR-12)');
let suspiciousRef = '';
{
  const noPlate = await call('POST', '/reports/suspicious', {
    token: accessToken,
    form: withFields(new FormData(), { description: 'A silver sedan has been circling the block.' }),
  });
  check('a report without a plate is a 400', noPlate.status === 400, noPlate.status);

  const shortDescription = await call('POST', '/reports/suspicious', {
    token: accessToken,
    form: withFields(new FormData(), { plate: 'KHI-4321', city: 'KHI', description: 'too short' }),
  });
  check('a too-short description is a 400', shortDescription.status === 400, shortDescription.status);

  const badReason = await call('POST', '/reports/suspicious', {
    token: accessToken,
    form: withFields(new FormData(), {
      plate: 'KHI-4321',
      city: 'KHI',
      description: 'A silver sedan has been circling the block repeatedly at night.',
      reason: 'BECAUSE_I_SAID_SO',
    }),
  });
  check('an unrecognised reason is a 400', badReason.status === 400, badReason.status);

  const form = withFields(new FormData(), {
    plate: 'KHI 4321',
    reason: 'BELIEVED_STOLEN',
    observation: 'PARKED',
    city: 'KHI',
    zone: 'Gulshan',
    landmark: 'Opposite the bank',
    description: 'A silver sedan matching a stolen vehicle report has been parked here for three nights.',
    latitude: '24.9208',
    longitude: '67.0409',
    accuracy: '12',
  });
  form.append('photos', jpegBlob(), 'sighting.jpg');

  const submitted = await call('POST', '/reports/suspicious', { token: accessToken, form });
  check('POST /reports/suspicious is a 201', submitted.status === 201, submitted.status);
  check('returns a reportId', typeof submitted.payload?.reportId === 'string', submitted.payload);
  check('reference matches IVVSP-RPT-YYYYMMDD-XXXXXX',
    /^IVVSP-RPT-\d{8}-[A-Z0-9]{6}$/.test(submitted.payload?.reportId ?? ''), submitted.payload?.reportId);
  check('returns status SUBMITTED', submitted.payload?.status === 'SUBMITTED', submitted.payload?.status);
  check('returns a submittedAt timestamp', typeof submitted.payload?.submittedAt === 'string');
  check('normalises the plate for display', submitted.payload?.plate === 'KHI-4321', submitted.payload?.plate);
  suspiciousRef = submitted.payload.reportId;
}

// ---------------------------------------------------------------------------
// 9. FR-13 lost / stolen plate
// ---------------------------------------------------------------------------
section('9. Lost or stolen plate (FR-13)');
let lostPlateNumber = '';
{
  const plate = `PSL${PLATE_SUFFIX}`;
  lostPlateNumber = plate;

  const noProof = await call('POST', '/plates/lost', {
    token: accessToken,
    form: withFields(new FormData(), {
      plate,
      incident: 'PLATE_REMOVED',
      description: 'Both plates were removed overnight while the car was parked.',
    }),
  });
  check('ownership proof is mandatory', noProof.status === 400, noProof.status);

  const form = withFields(new FormData(), {
    plate: `${plate.slice(0, 3)}-${plate.slice(3)}`,
    incident: 'PLATE_REMOVED',
    description: 'Both plates were removed overnight while the car was parked outside the house.',
    lastSeenCity: 'PSL',
    lastSeenZone: 'Faisalabad Cantt',
    lastSeenLatitude: '31.4180',
    lastSeenLongitude: '73.0791',
    policeStation: 'Cantt Police Station',
    contactUrgent: 'true',
  });
  form.append('ownershipProof', jpegBlob(), 'registration.jpg');

  const submitted = await call('POST', '/plates/lost', { token: accessToken, form });
  check('POST /plates/lost is a 201', submitted.status === 201, submitted.status);
  check('returns a reportId', typeof submitted.payload?.reportId === 'string', submitted.payload);
  check('flags the plate as watchlisted', submitted.payload?.watchlistFlagged === true, submitted.payload);
  check('normalises the plate', submitted.payload?.plate === `PSL-${PLATE_SUFFIX}`, submitted.payload?.plate);

  // The watchlist write and the report write are in one transaction; if the
  // watchlist row were missing this lookup would say REGISTERED and the whole
  // FR-13 feature would be decorative.
  const status = await get(`/vehicles/status?plate=${plate}`);
  check('the plate now reads STOLEN', status.payload?.status === 'STOLEN', status.payload?.status);
  check('the STOLEN response carries a reason', typeof status.payload?.watchlistReason === 'string');
  check('the STOLEN response carries the police station',
    status.payload?.policeStation === 'Cantt Police Station', status.payload?.policeStation);

  // Re-reporting the same plate must refresh the entry, not 500 on the unique index.
  const again = withFields(new FormData(), {
    plate,
    incident: 'VEHICLE_STOLEN',
    description: 'Update: the whole vehicle has now been taken as well as the plates.',
    policeStation: 'Cantt Police Station',
  });
  again.append('ownershipProof', jpegBlob(), 'registration2.jpg');
  const reReport = await call('POST', '/plates/lost', { token: accessToken, form: again });
  check('re-reporting the same plate is a 201, not a crash', reReport.status === 201, reReport.status);

  const stillStolen = await get(`/vehicles/status?plate=${plate}`);
  check('still STOLEN after the second report', stillStolen.payload?.status === 'STOLEN', stillStolen.payload?.status);
}

// ---------------------------------------------------------------------------
// 10. FR-15 traffic complaint
// ---------------------------------------------------------------------------
section('10. Traffic complaint (FR-15)');
{
  const neither = await call('POST', '/complaints', {
    token: accessToken,
    form: withFields(new FormData(), { category: 'ILLEGAL_PARKING', city: 'LHE', description: '' }),
  });
  check('a complaint with neither text nor audio is a 400', neither.status === 400, neither.status);

  const badCategory = await call('POST', '/complaints', {
    token: accessToken,
    form: withFields(new FormData(), { category: 'SPOTTING_UNICORNS', city: 'LHE', description: 'A rhinoceros was crossing the road near the bank.' }),
  });
  check('an unrecognised category is a 400', badCategory.status === 400, badCategory.status);

  const voiceOnly = withFields(new FormData(), { category: 'RECKLESS_DRIVING', city: 'LHE' });
  const audioBytes = new Uint8Array(2048);
  voiceOnly.append('voiceNote', new Blob([audioBytes], { type: 'audio/mp4' }), 'note.m4a');
  const voice = await call('POST', '/complaints', { token: accessToken, form: voiceOnly });
  check('a voice-only complaint is accepted (FR-15 either/or)', voice.status === 201, voice.status);
  check('voice complaint returns a CMP reference',
    /^IVVSP-CMP-\d{8}-[A-Z0-9]{6}$/.test(voice.payload?.reportId ?? ''), voice.payload?.reportId);

  const form = withFields(new FormData(), {
    category: 'ROAD_HAZARD',
    description: 'A large pothole has opened up in the middle of the carriageway near the bus stop.',
    city: 'LHE',
    zone: 'Gulberg',
    landmark: 'Near the bus stop',
    plate: 'LEH 7788',
    vehicleDetails: 'Silver Suzuki Wagon R',
    latitude: '31.5204',
    longitude: '74.3587',
  });
  form.append('photos', jpegBlob(), 'pothole.jpg');

  const submitted = await call('POST', '/complaints', { token: accessToken, form });
  check('POST /complaints is a 201', submitted.status === 201, submitted.status);
  check('returns a reportId', typeof submitted.payload?.reportId === 'string', submitted.payload);
  check('complaint type is TRAFFIC_COMPLAINT', submitted.payload?.type === 'TRAFFIC_COMPLAINT', submitted.payload?.type);
}

// ---------------------------------------------------------------------------
// 11. FR-01b merged tracking list
// ---------------------------------------------------------------------------
section('11. Report tracking (merged list)');
{
  const mine = await get('/reports/mine', accessToken);
  check('GET /reports/mine is a 200', mine.status === 200, mine.status);
  check('returns a reports array', Array.isArray(mine.payload?.reports));
  check('total matches the array length', mine.payload?.total === mine.payload?.reports?.length, mine.payload?.total);

  const list = mine.payload.reports;
  check('the FR-12 report is present', list.some((r: any) => r.reportId === suspiciousRef), list.map((r: any) => r.reportId));
  check('FR-13 and FR-15 are in the same list', list.length >= 4, list.length);

  const types = new Set(list.map((r: any) => r.type));
  check('all three flows are distinguishable by type', types.size >= 3, [...types]);
  check('complaints carry the synthetic TRAFFIC_COMPLAINT type', types.has('TRAFFIC_COMPLAINT'), [...types]);

  const row = list[0];
  check('rows expose reportId, status, createdAt, updatedAt',
    typeof row?.reportId === 'string' && typeof row?.status === 'string' &&
    typeof row?.createdAt === 'string' && typeof row?.updatedAt === 'string', row);
  check('rows expose an evidence array', Array.isArray(row?.evidence), row?.evidence);

  const timestamps = list.map((r: any) => new Date(r.createdAt).getTime());
  check('rows are newest first', timestamps.every((t, i) => i === 0 || timestamps[i - 1] >= t));

  const withEvidence = list.find((r: any) => r.evidence?.length > 0);
  check('uploaded evidence comes back on the report row', Boolean(withEvidence), list.map((r: any) => r.evidence?.length));
  check('evidence items expose { id, url, type }',
    withEvidence?.evidence?.every((e: any) => e.id && e.url && e.type), withEvidence?.evidence);
  check('the ownership document is typed as DOCUMENT',
    list.some((r: any) => r.evidence?.some((e: any) => e.type === 'DOCUMENT')));
  check('the voice note is typed as VOICE',
    list.some((r: any) => r.evidence?.some((e: any) => e.type === 'VOICE')));

  // Evidence URLs must actually resolve, or every thumbnail in the app is broken.
  const sample = withEvidence.evidence[0];
  const asset = await fetch(sample.url.startsWith('http') ? sample.url : `http://localhost:${env.port}${sample.url}`);
  check('the evidence URL is actually served', asset.status === 200, asset.status);
}

// ---------------------------------------------------------------------------
// 12. Cross-citizen isolation and upload limits
// ---------------------------------------------------------------------------
section('12. Isolation and upload limits');
{
  const anonymousReports = await get('/reports/mine');
  check('report tracking requires auth', anonymousReports.status === 401, anonymousReports.status);

  const anonymousSubmit = await call('POST', '/reports/suspicious', {
    form: withFields(new FormData(), {
      plate: 'LHR-1111',
      city: 'LHE',
      description: 'Submitting without being signed in should not be possible.',
    }),
  });
  check('submitting without a token is a 401', anonymousSubmit.status === 401, anonymousSubmit.status);

  const anonymousLost = await call('POST', '/plates/lost', {
    form: withFields(new FormData(), { plate: 'LHR-1111', incident: 'PLATE_REMOVED', description: 'x'.repeat(30) }),
  });
  check('FR-13 requires auth', anonymousLost.status === 401, anonymousLost.status);

  const badType = new FormData();
  badType.append('photos', new Blob([new Uint8Array(16)], { type: 'application/x-msdownload' }), 'payload.exe');
  const rejected = await call('POST', '/reports/suspicious', { token: accessToken, form: badType });
  check('a disallowed MIME type is rejected', rejected.status === 400 || rejected.status === 415, rejected.status);

  const unexpectedField = new FormData();
  unexpectedField.append('malicious', new Blob([new Uint8Array(16)], { type: 'image/jpeg' }), 'x.jpg');
  const fieldRejected = await call('POST', '/reports/suspicious', { token: accessToken, form: unexpectedField });
  check('an unexpected file field is rejected', fieldRejected.status === 400, fieldRejected.status);

  const unknownRoute = await get('/does-not-exist');
  check('an unknown route is a 404 with the standard envelope',
    unknownRoute.status === 404 && unknownRoute.envelope?.success === false, unknownRoute.status);
  check('a 404 body carries a message', typeof unknownRoute.envelope?.message === 'string');
}

// ---------------------------------------------------------------------------
// 13. Logout
// ---------------------------------------------------------------------------
section('13. Logout');
{
  const out = await post('/auth/logout', { refreshToken });
  check('logout is a 200', out.status === 200, out.status);
  check('logout is idempotent', (await post('/auth/logout', { refreshToken })).status === 200);

  const afterLogout = await post('/auth/refresh', { refreshToken });
  check('the refresh token is dead after logout', afterLogout.status === 401, afterLogout.status);

  const stillValid = await get('/auth/me', accessToken);
  check('the access token survives logout until it expires',
    stillValid.status === 200, stillValid.status);
}

// ---------------------------------------------------------------------------
// 14. The seeded demo account
// ---------------------------------------------------------------------------
section('14. Seeded demo account');
{
  // This is the account in the README and on the sign-in screen. If the seed is
  // broken, this is the check that catches it — everything above runs on a
  // throwaway identity the script creates itself.
  const login = await post('/auth/login', { email: 'citizen@example.com', password: 'Password123' });
  check('the documented demo credentials work', login.status === 200, login.status);

  if (login.status === 200) {
    const verified = await post('/auth/verify-otp', {
      challengeId: login.payload.challengeId,
      otp: login.payload.devOtp,
    });
    check('the demo account can complete 2FA', verified.status === 200, verified.status);
    const token = verified.payload?.accessToken;

    const vehicles = await get('/vehicles/mine', token);
    check('the demo account has monitored vehicles', (vehicles.payload?.vehicles?.length ?? 0) > 0, vehicles.payload?.vehicles?.length);
    const withDetections = vehicles.payload?.vehicles?.find((v: any) => v.detectionCount > 0);
    check('one has ANPR history and an alert count',
      Boolean(withDetections) && typeof withDetections.alertCount === 'number', withDetections);
    check('the seeded report has a reviewer note',
      Boolean((await get('/reports/mine', token)).payload?.reports?.some((r: any) => r.reviewerNote)),
      'no reviewed report found');

    const advisories = await get('/advisories', token);
    check('the demo account sees advisories', (advisories.payload?.advisories?.length ?? 0) > 0, advisories.payload?.total);
  }
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------
console.log(`\n${'-'.repeat(64)}`);
if (failures.length === 0) {
  console.log(`All ${passed} checks passed.`);
  console.log(`\nSmoke run ${RUN} left behind:`);
  console.log(`  user            ${EMAIL}`);
  console.log(`  monitored plate LHR${PLATE_SUFFIX}`);
  console.log(`  watchlisted     PSL-${PLATE_SUFFIX}`);
  process.exit(0);
}

console.log(`${passed} passed, ${failures.length} FAILED:`);
for (const failure of failures) console.log(`  \u2717 ${failure}`);
process.exit(1);
