"""Seed demo data: Lahore zones and cameras, one account per role, a simulated vehicle
registry (in place of NADRA), watchlist entries, advisories and a week of synthetic
detection history for the analytics charts.

    .\\yolo_env\\Scripts\\python.exe services/api/scripts/seed.py [--registry 5000] [--history 1500]

Demo account passwords are generated once and written to services/api/seed_credentials.local.md
(git-ignored). Synthetic history rows carry ``source = 'seed'`` so they are never
confused with real detections.
"""
from __future__ import annotations

import argparse
import random
import secrets
import string
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from ivvsp import crypto  # noqa: E402
from ivvsp.db import SessionLocal  # noqa: E402
from ivvsp.models import (  # noqa: E402
    Advisory,
    Camera,
    CitizenVehicle,
    CameraHealth,
    Detection,
    RegistrationStatus,
    RegistryVehicle,
    Role,
    SystemSetting,
    User,
    VehicleVerification,
    WatchlistEntry,
    WatchReason,
    Zone,
)
from ivvsp.schemas import PrivacySettings  # noqa: E402
from ivvsp.security import hash_password  # noqa: E402

CRED_FILE = Path(__file__).resolve().parents[1] / "seed_credentials.local.md"
rng = random.Random(42)


def box(lat1, lng1, lat2, lng2):
    """GeoJSON polygon for a lat/lng rectangle (coordinates are [lng, lat])."""
    return {"type": "Polygon", "coordinates": [[[lng1, lat1], [lng2, lat1], [lng2, lat2], [lng1, lat2], [lng1, lat1]]]}


ZONES = [
    ("Gulberg", "Gulberg, Liberty and Main Boulevard", box(31.495, 74.330, 31.530, 74.360)),
    ("Mall Road & Old City", "The Mall, GPO, Anarkali, Data Darbar", box(31.555, 74.295, 31.590, 74.335)),
    ("Model Town & Kalma Chowk", "Model Town, Kalma Chowk, Ferozepur Road", box(31.465, 74.315, 31.505, 74.345)),
    ("Johar Town & Thokar", "Johar Town, Expo Centre, Thokar Niaz Baig", box(31.455, 74.230, 31.490, 74.300)),
    ("DHA & Cantt", "DHA Phases 3-6, Cantt, Airport Road", box(31.460, 74.360, 31.530, 74.430)),
]

CAMERAS = [  # name, zone index, lat, lng, edge?
    ("Liberty Chowk Cam 1", 0, 31.5106, 74.3446, False),
    ("Main Boulevard Gulberg Cam 2", 0, 31.5165, 74.3480, False),
    ("GPO Chowk Mall Road Cam 1", 1, 31.5700, 74.3133, False),
    ("Anarkali Cam 2", 1, 31.5680, 74.3080, False),
    ("Kalma Chowk Cam 1", 2, 31.5045, 74.3320, False),
    ("Model Town Link Road Cam 2", 2, 31.4830, 74.3260, True),
    ("Expo Centre Johar Town Cam 1", 3, 31.4690, 74.2700, False),
    ("Thokar Niaz Baig Cam 2", 3, 31.4700, 74.2420, True),
    ("DHA Phase 5 Cam 1", 4, 31.4700, 74.4080, False),
    ("Airport Road Cam 2", 4, 31.5200, 74.3950, False),
]

FIRST = ["Muhammad", "Ahmed", "Ali", "Hassan", "Usman", "Bilal", "Hamza", "Zain", "Fatima", "Ayesha", "Zainab",
         "Maryam", "Sana", "Hira", "Imran", "Kashif", "Naveed", "Saad", "Omer", "Rabia", "Iqra", "Faisal", "Tariq"]
LAST = ["Khan", "Ahmed", "Malik", "Butt", "Chaudhry", "Sheikh", "Qureshi", "Raza", "Iqbal", "Hussain", "Javed",
        "Mirza", "Rana", "Siddiqui", "Abbasi", "Awan", "Gill", "Bhatti"]
MAKES = [("Suzuki", ["Mehran", "Cultus", "Alto", "Wagon R", "Swift", "Bolan"], "Hatchback"),
         ("Toyota", ["Corolla", "Yaris", "Hilux", "Fortuner", "Prado"], "Sedan"),
         ("Honda", ["Civic", "City", "BR-V", "CG-125", "CD-70"], "Sedan"),
         ("Kia", ["Sportage", "Picanto", "Sorento"], "SUV"),
         ("Hyundai", ["Tucson", "Elantra", "Sonata"], "SUV"),
         ("Changan", ["Alsvin", "Karvaan"], "Sedan"),
         ("Yamaha", ["YBR-125"], "Motorcycle")]
COLORS = ["White", "Black", "Silver", "Grey", "Red", "Blue", "Maroon", "Beige", "Green"]
PROVINCES = [("Punjab", ["LEA", "LEB", "LEC", "LED", "LEE", "LEF", "LEH", "LZ", "LR", "FDA", "RIB", "GAA", "JGL"]),
             ("Islamabad", ["ICT", "IDA", "IDB"]),
             ("Sindh", ["BKH", "BMK", "AJR", "KHI"]),
             ("Khyber Pakhtunkhwa", ["PRA", "PRB", "MRD"])]
# Plates seen in the repository's sample images; included so live demos find registry records.
KNOWN_PLATES = ["JGL2195", "LEA1856", "LEF3503", "LE4787", "LEB5521", "LEH8899"]


def strong_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "Iv" + "".join(secrets.choice(alphabet) for _ in range(10)) + "7!"


def random_plate(prefix: str) -> str:
    return f"{prefix}{rng.randint(1, 9999)}" if rng.random() < 0.85 else f"{prefix}{rng.randint(10, 99)}{rng.randint(100, 9999)}"


def random_cnic(province: str) -> str:
    first = {"Punjab": "35202", "Islamabad": "61101", "Sindh": "42101", "Khyber Pakhtunkhwa": "17301"}[province]
    return f"{first}-{rng.randint(1000000, 9999999)}-{rng.randint(1, 9)}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", type=int, default=5000)
    ap.add_argument("--history", type=int, default=1500, help="synthetic detections over the last 7 days")
    args = ap.parse_args()

    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Zone)):
            print("Database already seeded (zones exist). Use init_db.py --reset to start over.")
            return 0

        zones = []
        for name, desc, poly in ZONES:
            ring = poly["coordinates"][0]
            lat = sum(p[1] for p in ring[:-1]) / 4
            lng = sum(p[0] for p in ring[:-1]) / 4
            z = Zone(name=name, description=desc, city="Lahore", boundary=poly, center_lat=lat, center_lng=lng,
                     alert_thresholds={"min_plate_confidence": 0.4})
            db.add(z)
            zones.append(z)
        db.flush()

        cams = []
        for name, zi, lat, lng, edge in CAMERAS:
            c = Camera(name=name, zone_id=zones[zi].id, ip_address=f"10.10.{zi + 1}.{len(cams) + 11}",
                       stream_url=f"rtsp://10.10.{zi + 1}.{len(cams) + 11}:554/stream1", lat=lat, lng=lng,
                       is_edge=edge, health_status=CameraHealth.OFFLINE)
            db.add(c)
            cams.append(c)
        db.flush()

        creds = []

        def add_user(name, email, role, zone=None, phone=None, cnic=None):
            pw = strong_password()
            u = User(name=name, email=email, password_hash=hash_password(pw), role=role,
                     zone_id=zone.id if zone else None, is_verified=True,
                     phone_enc=crypto.encrypt(phone), phone_index=crypto.blind_index(phone),
                     cnic_enc=crypto.encrypt(cnic), cnic_index=crypto.blind_index(cnic))
            db.add(u)
            creds.append((role.value, email, pw, zone.name if zone else "-"))
            return u

        admin = add_user("System Administrator", "superadmin@ivvsp.example.com", Role.SUPER_ADMIN, phone="03000000001")
        add_user("Gulberg Zone Admin", "zoneadmin.gulberg@ivvsp.example.com", Role.ZONE_ADMIN, zones[0], "03000000002")
        add_user("Mall Road Zone Admin", "zoneadmin.mall@ivvsp.example.com", Role.ZONE_ADMIN, zones[1], "03000000003")
        add_user("Officer Gulberg", "officer.gulberg@ivvsp.example.com", Role.OFFICER, zones[0], "03000000004")
        add_user("Officer Mall Road", "officer.mall@ivvsp.example.com", Role.OFFICER, zones[1], "03000000005")
        add_user("Officer Model Town", "officer.modeltown@ivvsp.example.com", Role.OFFICER, zones[2], "03000000006")
        citizen_cnic = "35202-1111111-1"
        demo_citizen = add_user("Demo Citizen", "citizen@ivvsp.example.com", Role.CITIZEN, phone="03111111111", cnic=citizen_cnic)
        add_user("Second Citizen", "citizen2@ivvsp.example.com", Role.CITIZEN, phone="03222222222", cnic="35202-2222222-2")
        db.flush()

        # ---- simulated vehicle registry (no NADRA access) ----
        plates: set[str] = set()
        rows = []
        for i in range(args.registry + len(KNOWN_PLATES)):
            if i < len(KNOWN_PLATES):
                plate, province = KNOWN_PLATES[i], "Punjab"
            else:
                province, prefixes = rng.choices(PROVINCES, weights=[70, 12, 12, 6])[0]
                plate = random_plate(rng.choice(prefixes))
            if plate in plates:
                continue
            plates.add(plate)
            make, models_, body = rng.choice(MAKES)
            owner_cnic = citizen_cnic if plate == "LEA1856" else random_cnic(province)
            status = RegistrationStatus.REPORTED_STOLEN if rng.random() < 0.01 else RegistrationStatus.REGISTERED
            rows.append(RegistryVehicle(
                plate=plate, make=make, model=rng.choice(models_), color=rng.choice(COLORS),
                year=rng.randint(2005, 2025), body_type=body, province=province,
                owner_name_enc=crypto.encrypt(f"{rng.choice(FIRST)} {rng.choice(LAST)}"),
                owner_cnic_enc=crypto.encrypt(owner_cnic), owner_cnic_index=crypto.blind_index(owner_cnic),
                status=status, registered_on=date(rng.randint(2005, 2025), rng.randint(1, 12), rng.randint(1, 28))))
        db.add_all(rows)
        # The demo citizen has already added their own car (LEA1856) in the app, verified against the registry,
        # so the worker's sightings of it produce "your vehicle was seen" notifications (FR-14).
        db.add(CitizenVehicle(owner_id=demo_citizen.id, plate="LEA1856", make="Toyota", model="Corolla",
                              color="Silver", year=2018, verification=VehicleVerification.VERIFIED))

        # ---- watchlist ----
        for plate, reason, note in [("LEF3503", WatchReason.STOLEN, "Stolen from Gulberg III, FIR 512/26"),
                                    ("LEB5521", WatchReason.WANTED, "Used in snatching incident"),
                                    ("LEH8899", WatchReason.SUSPECT, "Repeated signal violations")]:
            db.add(WatchlistEntry(plate=plate, reason=reason, notes=note, added_by=admin.id))

        db.add(Advisory(title="Road closure: Mall Road", body="Mall Road between GPO and Charing Cross is closed "
                        "for a public event from 4 pm to 9 pm. Use Lower Mall.", zone_id=zones[1].id,
                        created_by=admin.id))
        db.add(Advisory(title="Fog advisory", body="Dense fog expected on Ring Road and Thokar after midnight. "
                        "Use fog lights and keep distance.", created_by=admin.id))
        db.add(SystemSetting(key="privacy", value=PrivacySettings().model_dump(), updated_by=admin.id))

        # ---- synthetic history for charts (clearly marked source='seed') ----
        now = datetime.now(timezone.utc)
        plate_list = list(plates)
        types = ["car"] * 6 + ["motorcycle"] * 3 + ["bus", "truck"]
        for _ in range(args.history):
            cam = rng.choice(cams)
            ts = now - timedelta(minutes=rng.randint(30, 7 * 24 * 60))
            has_plate = rng.random() < 0.7
            db.add(Detection(camera_id=cam.id, zone_id=cam.zone_id,
                             plate=rng.choice(plate_list) if has_plate else None,
                             plate_confidence=round(rng.uniform(0.45, 0.98), 3) if has_plate else None,
                             vehicle_confidence=round(rng.uniform(0.5, 0.97), 3), vehicle_type=rng.choice(types),
                             vehicle_type_confidence=round(rng.uniform(0.5, 0.95), 3), color=rng.choice(COLORS).lower(),
                             color_confidence=round(rng.uniform(0.4, 0.9), 3), source="seed", detected_at=ts))
        db.commit()

        CRED_FILE.write_text(
            "# IVVSP demo accounts (local only, git-ignored)\n\n"
            "Generated by `scripts/seed.py`. Use these to sign in to the dashboard, the mobile app or `/docs`.\n\n"
            "| Role | Email | Password | Zone |\n|---|---|---|---|\n"
            + "".join(f"| {r} | {e} | `{p}` | {z} |\n" for r, e, p, z in creds)
            + "\nThe Demo Citizen owns plate **LEA-1856** in the simulated registry (auto-verifies in My Vehicles).\n",
            encoding="utf-8")
        print(f"Seeded {len(zones)} zones, {len(cams)} cameras, {len(creds)} users, {len(rows)} registry vehicles, "
              f"3 watchlist entries, {args.history} synthetic detections.")
        print(f"Demo credentials written to {CRED_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
