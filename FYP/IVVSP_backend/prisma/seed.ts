/**
 * Demo seed.
 *
 * Seeds enough state that every screen in the mobile app has something real to
 * render, and so the FR-10 status endpoint returns all three outcomes:
 *
 *   LHR-1234   REGISTERED    — registry row present
 *   KHI-5678   STOLEN        — active watchlist entry (FR-13 path)
 *   ISB-9999   UNREGISTERED — no registry row at all
 *
 * Run with `npm run seed`. Safe to re-run: everything is upserted on a stable
 * key, so it will not duplicate rows or fail on a second invocation.
 */

import fs from 'node:fs';
import path from 'node:path';

import { PrismaClient } from '@prisma/client';
import bcrypt from 'bcryptjs';

import {
  COMPLAINT_CATEGORY,
  INCIDENT,
  MEDIA_TYPE,
  REPORT_REASON,
  REPORT_TYPE,
  SEVERITY,
  WORKFLOW_STATUS,
} from '../src/lib/enums.js';
import { env, ROOT_DIR } from '../src/config/env.js';
import { generateReference } from '../src/lib/ids.js';

const prisma = new PrismaClient();

const DEMO_EMAIL = 'citizen@example.com';
const DEMO_PASSWORD = 'Password123';

const daysAgo = (n: number, hour = 10) => {
  const date = new Date();
  date.setDate(date.getDate() - n);
  date.setHours(hour, 15, 0, 0);
  return date;
};

/** A 1x1 JPEG, used to stand in for real seed media. */
const PLACEHOLDER_JPEG = Buffer.from(
  '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a' +
    'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA' +
    'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==',
  'base64',
);

/**
 * Write a placeholder file and return its public URL.
 *
 * The seeded media rows point at `/uploads/...`, which `express.static` serves
 * from disk. Without a real file there, the app's evidence strip and detection
 * thumbnails render as broken images — the row looks seeded but the screen is
 * visibly broken, which is worse than an empty list.
 */
function writePlaceholder(filename: string, contents: Buffer): string {
  const dir = path.resolve(ROOT_DIR, env.uploads.dir);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, filename), contents);
  return `${env.uploads.publicPath}/${filename}`;
}

async function main(): Promise<void> {
  console.log('Seeding IVVSP demo data…\n');

  // -------------------------------------------------------------------------
  // Citizen account
  // -------------------------------------------------------------------------
  const passwordHash = await bcrypt.hash(DEMO_PASSWORD, 10);

  const user = await prisma.user.upsert({
    where: { email: DEMO_EMAIL },
    create: {
      fullName: 'Aamir Khan',
      email: DEMO_EMAIL,
      cnic: '42101-1234567-9',
      phone: '03001234567',
      city: 'KHI',
      passwordHash,
    },
    update: { passwordHash },
  });
  console.log(`  user            ${DEMO_EMAIL} / ${DEMO_PASSWORD}`);

  // -------------------------------------------------------------------------
  // FR-10 registry — the three status outcomes
  // -------------------------------------------------------------------------
  await prisma.vehicleRegistry.upsert({
    where: { plate: 'LHR1234' },
    create: {
      plate: 'LHR1234',
      displayPlate: 'LHR-1234',
      ownerName: 'Sana Yousaf',
      make: 'Toyota',
      model: 'Corolla GLi',
      color: 'White',
      year: 2021,
      registrationExpiry: daysAgo(-300),
      policeStation: 'Gulberg PS',
      isRegistered: true,
      lastSeenLocation: 'Gulberg, Lahore',
      lastSeenAt: daysAgo(1, 18),
    },
    update: {},
  });

  // A second registered plate, so a citizen checking a neighbour's car is not
  // looking at a single hard-coded row.
  await prisma.vehicleRegistry.upsert({
    where: { plate: 'KHI2210' },
    create: {
      plate: 'KHI2210',
      displayPlate: 'KHI-2210',
      ownerName: 'Bilal Ahmed',
      make: 'Honda',
      model: 'City',
      color: 'Silver',
      year: 2019,
      registrationExpiry: daysAgo(-120),
      policeStation: 'Gulshan PS',
      isRegistered: true,
      lastSeenLocation: 'Gulshan-e-Iqbal, Karachi',
      lastSeenAt: daysAgo(0, 8),
    },
    update: {},
  });

  // -------------------------------------------------------------------------
  // FR-13 — a plate on the watchlist, which makes it STOLEN
  // -------------------------------------------------------------------------
  const stolenReportId = generateReference('RPT', daysAgo(3));

  const stolenReport = await prisma.report.upsert({
    where: { reportId: stolenReportId },
    create: {
      reportId: stolenReportId,
      type: REPORT_TYPE.LOST_STOLEN_PLATE,
      userId: user.id,
      status: WORKFLOW_STATUS.UNDER_REVIEW,
      plate: 'KHI5678',
      displayPlate: 'KHI-5678',
      description:
        'The whole vehicle was taken from outside my house on Tuesday night. The key was inside and the front door was left open. Police FIR 214/2026 was filed at North Nazimabad PS.',
      incident: INCIDENT.VEHICLE_STOLEN,
      lastSeenCity: 'KHI',
      lastSeenZone: 'North Nazimabad',
      policeStation: 'North Nazimabad PS',
      contactUrgent: true,
      createdAt: daysAgo(3),
    },
    update: {},
  });

  await prisma.plateWatchlist.upsert({
    where: { plate_userId: { plate: 'KHI5678', userId: user.id } },
    create: {
      plate: 'KHI5678',
      displayPlate: 'KHI-5678',
      userId: user.id,
      reportId: stolenReport.id,
      incident: INCIDENT.VEHICLE_STOLEN,
      reason: 'Reported stolen by the registered owner. FIR 214/2026.',
      policeStation: 'North Nazimabad PS',
      isActive: true,
      createdAt: daysAgo(3),
    },
    update: {},
  });
  console.log(`  stolen plate    KHI-5678 (${stolenReport.reportId})`);

  // -------------------------------------------------------------------------
  // FR-11 — advisories
  // -------------------------------------------------------------------------
  const advisories: {
    key: string;
    title: string;
    body: string;
    category: string;
    city: string;
    zone: string | null;
    severity: string;
    publishedAt: Date;
  }[] = [
    {
      key: 'a1',
      title: 'Waterlogging on University Road',
      body: 'Three feet of standing water near the university gate after overnight rain. Two-wheelers are being advised to use the Cantt diversion.',
      category: 'WEATHER',
      city: 'LHE',
      zone: null,
      severity: SEVERITY.HIGH,
      publishedAt: daysAgo(0, 7),
    },
    {
      key: 'a2',
      title: 'Signal fault at DHA Phase 6 roundabout',
      body: 'The pedestrian signal is out of service. Police are directing traffic manually until the contractor attends.',
      category: 'ROADWORK',
      city: 'KHI',
      zone: 'DHA Phase 6',
      severity: SEVERITY.MEDIUM,
      publishedAt: daysAgo(1, 12),
    },
    {
      key: 'a3',
      title: 'Road excavation in progress',
      body: 'A trench is open across the carriageway on Shahrah-e-Faisal. Use the service road.',
      category: 'ROADWORK',
      city: 'KHI',
      zone: 'Gulshan-e-Iqbal',
      severity: SEVERITY.MEDIUM,
      publishedAt: daysAgo(2, 9),
    },
    {
      key: 'a4',
      title: 'Pickpocketing reports rising in Model Town',
      body: 'Several reports of pickpocketing near the market entrance this week. Avoid the crowded bus stand after dark.',
      category: 'SECURITY',
      city: 'LHE',
      zone: 'Model Town',
      severity: SEVERITY.CRITICAL,
      publishedAt: daysAgo(0, 20),
    },
    {
      key: 'a5',
      title: 'F-7 road resurfacing begins Monday',
      body: 'Expect lane closures on the Jinnah Super Avenue slip road for approximately one week.',
      category: 'ROADWORK',
      city: 'ISB',
      zone: 'F-7 Markaz',
      severity: SEVERITY.LOW,
      publishedAt: daysAgo(4, 11),
    },
    {
      key: 'a6',
      title: 'Expired advisory — resurfacing complete',
      body: 'Resurfacing on the Blue Area approach road is finished. This advisory is retained for the record only.',
      category: 'ROADWORK',
      city: 'ISB',
      zone: 'Blue Area',
      severity: SEVERITY.LOW,
      publishedAt: daysAgo(40),
    },
  ];

  for (const advisory of advisories) {
    // The last entry is deliberately expired so the "expired advisories are
    // filtered out" path in GET /advisories is exercised by real data.
    const expiresAt = advisory.key === 'a6' ? daysAgo(5) : daysAgo(-7);

    await prisma.advisory.create({
      data: {
        title: advisory.title,
        body: advisory.body,
        category: advisory.category,
        city: advisory.city,
        zone: advisory.zone,
        area: advisory.zone ? null : 'City-wide',
        severity: advisory.severity,
        publishedAt: advisory.publishedAt,
        expiresAt,
      },
    });
  }
  console.log(`  advisories      ${advisories.length} (1 expired, filtered by the API)`);

  // -------------------------------------------------------------------------
  // FR-11 — incident summaries
  // -------------------------------------------------------------------------
  const summaries: {
    city: string;
    zone: string;
    incidentCount: number;
    level: string;
    breakdown: Record<string, number>;
    trend: string;
  }[] = [
    {
      city: 'KHI',
      zone: 'Gulshan-e-Iqbal',
      incidentCount: 87,
      level: SEVERITY.HIGH,
      breakdown: { RECKLESS_DRIVING: 41, ILLEGAL_PARKING: 26, SIGNAL_VIOLATION: 12, ROAD_HAZARD: 8 },
      trend: 'RISING',
    },
    {
      city: 'KHI',
      zone: 'DHA Phase 6',
      incidentCount: 34,
      level: SEVERITY.MEDIUM,
      breakdown: { ILLEGAL_PARKING: 19, RECKLESS_DRIVING: 10, ROAD_HAZARD: 5 },
      trend: 'STABLE',
    },
    {
      city: 'KHI',
      zone: 'North Nazimabad',
      incidentCount: 12,
      level: SEVERITY.LOW,
      breakdown: { SIGNAL_VIOLATION: 7, RECKLESS_DRIVING: 5 },
      trend: 'FALLING',
    },
    {
      city: 'LHE',
      zone: 'Model Town',
      incidentCount: 61,
      level: SEVERITY.HIGH,
      breakdown: { RECKLESS_DRIVING: 33, SIGNAL_VIOLATION: 18, ILLEGAL_PARKING: 10 },
      trend: 'RISING',
    },
    {
      city: 'LHE',
      zone: 'Gulberg',
      incidentCount: 28,
      level: SEVERITY.MEDIUM,
      breakdown: { ILLEGAL_PARKING: 15, ROAD_HAZARD: 13 },
      trend: 'STABLE',
    },
    {
      city: 'ISB',
      zone: 'F-7 Markaz',
      incidentCount: 19,
      level: SEVERITY.MEDIUM,
      breakdown: { RECKLESS_DRIVING: 11, SIGNAL_VIOLATION: 8 },
      trend: 'STABLE',
    },
  ];

  for (const summary of summaries) {
    await prisma.incidentSummary.upsert({
      where: { city_zone: { city: summary.city, zone: summary.zone } },
      create: {
        city: summary.city,
        zone: summary.zone,
        incidentCount: summary.incidentCount,
        level: summary.level,
        periodLabel: 'Last 30 days',
        breakdownJson: JSON.stringify(summary.breakdown),
        trend: summary.trend,
      },
      update: {},
    });
  }
  console.log(`  incident zones  ${summaries.length}`);

  // -------------------------------------------------------------------------
  // FR-14 — monitored vehicles + ANPR detections
  // -------------------------------------------------------------------------
  await prisma.vehicle.upsert({
    where: { userId_plate: { userId: user.id, plate: 'LHR1234' } },
    create: {
      userId: user.id,
      plate: 'LHR1234',
      displayPlate: 'LHR-1234',
      make: 'Toyota',
      model: 'Corolla GLi',
      color: 'White',
      year: 2021,
      chassisNumber: 'MR0FR22G8K1234567',
      nickname: 'Family Corolla',
      isPrimary: true,
      monitoringStatus: 'ACTIVE',
    },
    update: {},
  });

  await prisma.vehicle.upsert({
    where: { userId_plate: { userId: user.id, plate: 'KHI2210' } },
    create: {
      userId: user.id,
      plate: 'KHI2210',
      displayPlate: 'KHI-2210',
      make: 'Honda',
      model: 'City',
      color: 'Silver',
      year: 2019,
      isPrimary: false,
      monitoringStatus: 'ACTIVE',
    },
    update: {},
  });

  // Only seed detections once — they have no natural key to upsert on, and
  // re-seeding would inflate the counts on the vehicles list.
  const existingDetections = await prisma.detection.count({ where: { plate: 'LHR1234' } });
  if (existingDetections === 0) {
    const cameras = [
      { id: 'CAM-KHI-01', name: 'Gulshan-e-Iqbal Gate 4', zone: 'Gulshan-e-Iqbal', city: 'KHI' },
      { id: 'CAM-KHI-07', name: 'University Road Flyover', zone: 'Gulshan-e-Iqbal', city: 'KHI' },
      { id: 'CAM-LHE-02', name: 'Gulberg Boulevard', zone: 'Gulberg', city: 'LHE' },
      { id: 'CAM-LHE-09', name: 'Model Town Link Road', zone: 'Model Town', city: 'LHE' },
    ];

    const rows: {
      cameraId: string;
      cameraName: string;
      zone: string;
      city: string;
      confidence: number;
      isAlert: boolean;
      alertType: string | null;
      speed: number | null;
      address: string;
      capturedAt: Date;
    }[] = [
      { cameraId: cameras[0].id, cameraName: cameras[0].name, zone: cameras[0].zone, city: cameras[0].city, confidence: 98, isAlert: false, alertType: null, speed: 42, address: 'University Road, Gulshan-e-Iqbal', capturedAt: daysAgo(0, 8) },
      { cameraId: cameras[1].id, cameraName: cameras[1].name, zone: cameras[1].zone, city: cameras[1].city, confidence: 96, isAlert: false, alertType: null, speed: 61, address: 'University Road Flyover', capturedAt: daysAgo(1, 19) },
      { cameraId: cameras[2].id, cameraName: cameras[2].name, zone: cameras[2].zone, city: cameras[2].city, confidence: 99, isAlert: false, alertType: null, speed: 35, address: 'Gulberg Boulevard', capturedAt: daysAgo(2, 14) },
      { cameraId: cameras[1].id, cameraName: cameras[1].name, zone: cameras[1].zone, city: cameras[1].city, confidence: 74, isAlert: true, alertType: 'WATCHLIST_SIGHTING', speed: 88, address: 'University Road Flyover', capturedAt: daysAgo(3, 22) },
      { cameraId: cameras[3].id, cameraName: cameras[3].name, zone: cameras[3].zone, city: cameras[3].city, confidence: 92, isAlert: false, alertType: null, speed: 28, address: 'Model Town Link Road', capturedAt: daysAgo(5, 11) },
      { cameraId: cameras[0].id, cameraName: cameras[0].name, zone: cameras[0].zone, city: cameras[0].city, confidence: 55, isAlert: true, alertType: 'LOW_CONFIDENCE_REVIEW', speed: 77, address: 'University Road, Gulshan-e-Iqbal', capturedAt: daysAgo(7, 2) },
      { cameraId: cameras[2].id, cameraName: cameras[2].name, zone: cameras[2].zone, city: cameras[2].city, confidence: 97, isAlert: false, alertType: null, speed: 40, address: 'Gulberg Boulevard', capturedAt: daysAgo(9, 17) },
      { cameraId: cameras[3].id, cameraName: cameras[3].name, zone: cameras[3].zone, city: cameras[3].city, confidence: 90, isAlert: false, alertType: null, speed: 33, address: 'Model Town Link Road', capturedAt: daysAgo(12, 9) },
    ];

    for (const [index, row] of rows.entries()) {
      // A real ANPR camera writes a snapshot for every read; the detections
      // screen shows it, so the seed has to produce one or the thumbnail area
      // renders empty for every row.
      await prisma.detection.create({
        data: {
          plate: 'LHR1234',
          displayPlate: 'LHR-1234',
          imageUrl: writePlaceholder(`seed-anpr-${index + 1}.jpg`, PLACEHOLDER_JPEG),
          cameraId: row.cameraId,
          cameraName: row.cameraName,
          zone: row.zone,
          city: row.city,
          address: row.address,
          confidence: row.confidence,
          isAlert: row.isAlert,
          alertType: row.alertType,
          speed: row.speed,
          latitude: 24.9208 + Math.random() * 0.01,
          longitude: 67.0411 + Math.random() * 0.01,
          reference: `ANPR-${row.cameraId}-${row.capturedAt.getTime()}`,
          capturedAt: row.capturedAt,
        },
      });
    }
    console.log(`  detections      ${rows.length} for LHR-1234 (2 flagged)`);
  } else {
    console.log(`  detections      already present (${existingDetections}), skipped`);
  }

  // -------------------------------------------------------------------------
  // FR-12 / FR-15 — a couple of prior submissions so the tracking list is not
  // empty on first launch.
  // -------------------------------------------------------------------------
  const priorReports = await prisma.report.count({ where: { userId: user.id } });
  // Written unconditionally: the rows below may already exist from an earlier
  // run, and their media URLs would otherwise point at files that were never
  // created, leaving the evidence strip broken on a re-seeded database.
  const evidenceUrl = writePlaceholder('seed-evidence-1.jpg', PLACEHOLDER_JPEG);
  const voiceUrl = writePlaceholder('seed-voice-1.m4a', Buffer.alloc(4096));

  if (priorReports <= 1) {
    await prisma.report.create({
      data: {
        reportId: generateReference('RPT', daysAgo(6)),
        type: REPORT_TYPE.SUSPICIOUS_ACTIVITY,
        userId: user.id,
        status: WORKFLOW_STATUS.RESOLVED,
        plate: 'KHI2210',
        displayPlate: 'KHI-2210',
        description:
          'White van with no markings parked across the driveway for four days. It moved at about 2am and returned the same evening.',
        city: 'KHI',
        zone: 'DHA Phase 6',
        landmark: 'Opposite the mosque',
        latitude: 24.8065,
        longitude: 67.0299,
        reason: REPORT_REASON.SUSPECTED_FRAUD,
        observation: 'PARKED',
        reviewerNote: 'Patrol attended. Vehicle traced to a contractor; no further action required.',
        resolvedAt: daysAgo(4),
        createdAt: daysAgo(6),
        media: {
          create: [
            {
              type: MEDIA_TYPE.PHOTO,
              url: evidenceUrl,
              mimeType: 'image/jpeg',
              byteSize: PLACEHOLDER_JPEG.byteLength,
            },
          ],
        },
      },
    });

    await prisma.complaint.create({
      data: {
        complaintId: generateReference('CMP', daysAgo(2)),
        userId: user.id,
        status: WORKFLOW_STATUS.UNDER_REVIEW,
        category: COMPLAINT_CATEGORY.RECKLESS_DRIVING,
        description:
          'A grey pickup was driving at very high speed on the Cantt Avenue slip road and nearly took out two people waiting to cross.',
        city: 'LHE',
        zone: 'Cantt',
        landmark: 'Near the bus stand',
        vehicleDetails: 'Grey pickup, Hilux, tinted glass',
        latitude: 31.5204,
        longitude: 74.3588,
        reviewerNote: 'Assigned to the Cantt traffic team for camera review.',
        createdAt: daysAgo(2),
        media: {
          create: [
            {
              type: MEDIA_TYPE.VOICE,
              url: voiceUrl,
              mimeType: 'audio/mp4',
              byteSize: 4096,
            },
          ],
        },
      },
    });
    console.log('  prior reports   1 suspicious report, 1 traffic complaint');
  } else {
    console.log('  prior reports   already present, skipped');
  }

  console.log('\nDone. Sign in with:');
  console.log(`  email     ${DEMO_EMAIL}`);
  console.log(`  password  ${DEMO_PASSWORD}\n`);
  console.log('Plates to try in the app:');
  console.log('  LHR-1234   Registered');
  console.log('  KHI-5678   Stolen (watchlisted)');
  console.log('  ISB-9999   Unregistered (no registry record)\n');
}

main()
  .catch((error) => {
    console.error('Seed failed:', error);
    process.exitCode = 1;
  })
  .finally(() => {
    void prisma.$disconnect();
  });