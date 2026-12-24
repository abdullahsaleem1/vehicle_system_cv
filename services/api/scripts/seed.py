"""Seed demo data: Lahore zones and cameras, one account per role, a simulated vehicle
registry (in place of NADRA), watchlist entries, advisories, a week of synthetic
detection history for the analytics charts, and one invented gated town (Ravi Gardens)
with two sectors, four gates, residents, visitor passes and three days of gate log.

    .\\yolo_env\\Scripts\\python.exe services/api/scripts/seed.py [--registry 5000] [--history 1500]

Demo account passwords are generated once and written to services/api/seed_credentials.local.md
(git-ignored). Synthetic history rows carry ``source = 'seed'`` so they are never
confused with real detections.
"""
from __future__ import annotations

import argparse
import math
import random
import secrets
import string
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from ivvsp import crypto  # noqa: E402
from ivvsp import followup  # noqa: E402
from ivvsp.gates import gate_rules, record_passage  # noqa: E402
from ivvsp.db import SessionLocal  # noqa: E402
from ivvsp.logic import LOCAL_TZ, NAMED_MODELS, run_detection_rules  # noqa: E402
from ivvsp.models import (  # noqa: E402
    Advisory,
    AuditLog,
    Camera,
    CitizenUpdate,
    CitizenVehicle,
    Complaint,
    ComplaintCategory,
    ReportStatus,
    CameraHealth,
    Detection,
    Gate,
    GateDirection,
    Incident,
    IncidentKind,
    MembershipStatus,
    RegistrationStatus,
    RegistryVehicle,
    Role,
    Society,
    SocietyMembership,
    StaffGate,
    StaffZone,
    SystemSetting,
    User,
    VehicleVerification,
    VisitorPass,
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

STREET_CAMERAS = [  # inside the town, away from the gates: name, sector index, lat, lng
    ("Main Boulevard Roundabout", 0, 31.3655, 74.1800),
    ("Street 4 Corner", 0, 31.3690, 74.1765),
    ("Park Road", 0, 31.3725, 74.1840),
    ("School Road Sector B", 1, 31.3785, 74.1760),
    ("Commercial Sector B", 1, 31.3840, 74.1815),
]

FIRST = ["Muhammad", "Ahmed", "Ali", "Hassan", "Usman", "Bilal", "Hamza", "Zain", "Fatima", "Ayesha", "Zainab",
         "Maryam", "Sana", "Hira", "Imran", "Kashif", "Naveed", "Saad", "Omer", "Rabia", "Iqra", "Faisal", "Tariq"]
LAST = ["Khan", "Ahmed", "Malik", "Butt", "Chaudhry", "Sheikh", "Qureshi", "Raza", "Iqbal", "Hussain", "Javed",
        "Mirza", "Rana", "Siddiqui", "Abbasi", "Awan", "Gill", "Bhatti"]
MODELS = [  # make, model, body type
    ("Suzuki", "Mehran", "Hatchback"), ("Suzuki", "Cultus", "Hatchback"), ("Suzuki", "Alto", "Hatchback"),
    ("Suzuki", "Wagon R", "Hatchback"), ("Suzuki", "Swift", "Hatchback"), ("Suzuki", "Bolan", "Van"),
    ("Toyota", "Corolla", "Sedan"), ("Toyota", "Yaris", "Sedan"), ("Toyota", "Hilux", "Pickup"),
    ("Toyota", "Fortuner", "SUV"), ("Toyota", "Prado", "SUV"), ("Honda", "Civic", "Sedan"), ("Honda", "City", "Sedan"),
    ("Honda", "BR-V", "SUV"), ("Kia", "Sportage", "SUV"), ("Kia", "Picanto", "Hatchback"), ("Kia", "Sorento", "SUV"),
    ("Hyundai", "Tucson", "SUV"), ("Hyundai", "Elantra", "Sedan"), ("Hyundai", "Sonata", "Sedan"),
    ("Changan", "Alsvin", "Sedan"), ("Changan", "Karvaan", "Van"), ("Honda", "CG-125", "Motorcycle"),
    ("Honda", "CD-70", "Motorcycle"), ("Yamaha", "YBR-125", "Motorcycle")]
COLORS = ["White", "Black", "Silver", "Grey", "Red", "Blue", "Maroon", "Beige", "Green"]
PROVINCES = [("Punjab", ["LEA", "LEB", "LEC", "LED", "LEE", "LEF", "LEH", "LZ", "LR", "FDA", "RIB", "GAA", "JGL"]),
             ("Islamabad", ["ICT", "IDA", "IDB"]),
             ("Sindh", ["BKH", "BMK", "AJR", "KHI"]),
             ("Khyber Pakhtunkhwa", ["PRA", "PRB", "MRD"])]


def seen_as(r: RegistryVehicle) -> dict:
    """What a camera would say about this vehicle: no colour for motorcycles, no name for models it does not know."""
    body = r.body_type.lower()
    if body == "motorcycle":
        return {"vehicle_type": body, "body_type": body, "body_type_confidence": 1.0}
    named = {"make": r.make, "model": r.model, "model_confidence": 0.94} if r.model.lower() in NAMED_MODELS else {}
    return {"vehicle_type": "car", "color": r.color.lower(), "color_confidence": 0.82, "body_type": body,
            "body_type_confidence": 0.9, **named}


# One invented gated town. Real societies are not named, because none of this is their data.
SECTORS = [
    ("Ravi Gardens Sector A", "Main Boulevard, commercial area and Gates 1 and 2", box(31.360, 74.170, 31.375, 74.190)),
    ("Ravi Gardens Sector B", "Houses, school and Gates 3 and 4", box(31.375, 74.170, 31.390, 74.190)),
]
GATES = [  # name, sector index, lat, lng, one camera for both directions?
    ("Gate 1 Main Boulevard", 0, 31.3602, 74.1800, False),
    ("Gate 2 Commercial", 0, 31.3680, 74.1898, False),
    ("Gate 3 School Road", 1, 31.3790, 74.1702, False),
    ("Gate 4 Canal Side", 1, 31.3898, 74.1800, True),
]
ROAD_CAMERAS = [  # inside the town, away from the gates: name, sector index, lat, lng
    ("Main Boulevard Roundabout", 0, 31.3655, 74.1800),
    ("Market Road Crossing", 0, 31.3690, 74.1848),
    ("Park Avenue", 0, 31.3725, 74.1762),
    ("School Road Crossing", 1, 31.3795, 74.1765),
    ("Canal Road", 1, 31.3862, 74.1825),
]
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
    ap.add_argument("--print", action="store_true", help="show the demo passwords instead of writing them to a file")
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
        second_citizen = add_user("Second Citizen", "citizen2@ivvsp.example.com", Role.CITIZEN, phone="03222222222", cnic="35202-2222222-2")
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
            make, model, body = rng.choice(MODELS)
            color, year = rng.choice(COLORS), rng.randint(2005, 2025)
            if plate in KNOWN_PLATES:                      # all cars in the pictures; LEA1856 is the demo citizen's
                make, model, body, color, year = "Toyota", "Corolla", "Sedan", "Silver", 2018
            owner_cnic = citizen_cnic if plate == "LEA1856" else random_cnic(province)
            status = RegistrationStatus.REPORTED_STOLEN if rng.random() < 0.01 else RegistrationStatus.REGISTERED
            rows.append(RegistryVehicle(
                plate=plate, make=make, model=model, color=color,
                year=year, body_type=body, province=province,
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

        # ---- one gated town with several gates ----
        town = Society(name="Ravi Gardens", city="Lahore")
        db.add(town)
        db.flush()
        sectors = []
        for name, desc, poly in SECTORS:
            ring = poly["coordinates"][0]
            z = Zone(name=name, description=desc, city="Lahore", boundary=poly, society_id=town.id,
                     center_lat=sum(p[1] for p in ring[:-1]) / 4, center_lng=sum(p[0] for p in ring[:-1]) / 4,
                     alert_thresholds={"min_plate_confidence": 0.4})
            db.add(z)
            sectors.append(z)
        db.flush()
        gates, gate_cams = [], {}
        for n, (name, si, lat, lng, shared) in enumerate(GATES):
            g = Gate(name=name, zone_id=sectors[si].id)
            db.add(g)
            db.flush()
            gates.append(g)
            for k, way in enumerate([GateDirection.BOTH] if shared else [GateDirection.ENTRY, GateDirection.EXIT]):
                ip = f"10.20.{n + 1}.{k + 11}"
                label = {"entry": "Entry", "exit": "Exit", "both": "Both Ways"}[way.value]
                c = Camera(name=f"{name} {label}", zone_id=g.zone_id, gate_id=g.id, gate_direction=way, ip_address=ip,
                           stream_url=f"rtsp://{ip}:554/stream1", lat=lat, lng=lng + k * 0.0002,
                           health_status=CameraHealth.OFFLINE)
                db.add(c)
                for d in ([GateDirection.ENTRY, GateDirection.EXIT] if shared else [way]):
                    gate_cams[(g.id, d)] = c
        for n, (name, si, lat, lng) in enumerate(ROAD_CAMERAS):
            db.add(Camera(name=name, zone_id=sectors[si].id, ip_address=f"10.20.9.{n + 11}", stream_url=f"rtsp://10.20.9.{n + 11}:554/stream1",
                          lat=lat, lng=lng, health_status=CameraHealth.OFFLINE))
        db.flush()

        street_cams = []
        for n, (name, si, lat, lng) in enumerate(STREET_CAMERAS):
            ip = f"10.20.9.{n + 11}"
            c = Camera(name=name, zone_id=sectors[si].id, ip_address=ip, stream_url=f"rtsp://{ip}:554/stream1", lat=lat, lng=lng,
                       health_status=CameraHealth.OFFLINE)
            db.add(c)
            street_cams.append(c)
        db.flush()

        def add_town_staff(name, email, role, phone, where, zone_list=(), gate_list=()):
            first = zone_list[0] if zone_list else next((z for g in gate_list for z in sectors if z.id == g.zone_id), None)
            u = add_user(name, email, role, first, phone)
            creds[-1] = (*creds[-1][:3], where)
            u.society_id = town.id
            db.flush()
            db.add_all([StaffZone(user_id=u.id, zone_id=z.id) for z in zone_list[1:]])
            db.add_all([StaffGate(user_id=u.id, gate_id=g.id) for g in gate_list])
            return u

        add_town_staff("Ravi Gardens Admin", "society.admin@ivvsp.example.com", Role.SOCIETY_ADMIN, "03000000007", "Ravi Gardens")
        add_town_staff("Ravi Gardens Supervisor", "supervisor.ravi@ivvsp.example.com", Role.ZONE_ADMIN, "03000000008", "Sectors A and B", sectors)
        add_town_staff("Control Room Operator", "operator.ravi@ivvsp.example.com", Role.OPERATOR, "03000000009", "Sectors A and B", sectors)
        guard = add_town_staff("Guard Gates 1 and 2", "guard.gate1@ivvsp.example.com", Role.GUARD, "03000000010", "Gates 1 and 2", gate_list=gates[:2])
        add_town_staff("Guard Gate 3", "guard.gate3@ivvsp.example.com", Role.GUARD, "03000000011", "Gate 3", gate_list=gates[2:3])
        add_town_staff("Ravi Gardens Auditor", "auditor.ravi@ivvsp.example.com", Role.AUDITOR, "03000000012", "Ravi Gardens")
        add_town_staff("Officer Ravi Gardens", "officer.ravi@ivvsp.example.com", Role.OFFICER, "03000000013", "Sectors A and B", sectors)

        # Residents: the demo citizen, and households nobody signs in as. The second citizen is waiting for approval.
        now = datetime.now(timezone.utc)
        db.add(SocietyMembership(user_id=demo_citizen.id, society_id=town.id, unit="House 12, Street 4, Sector A",
                                 status=MembershipStatus.APPROVED))
        db.add(SocietyMembership(user_id=second_citizen.id, society_id=town.id, unit="House 7, Street 9, Sector B"))
        cars = [r for r in rows if r.body_type != "Motorcycle" and r.plate not in KNOWN_PLATES
                and r.status == RegistrationStatus.REGISTERED]
        rng.shuffle(cars)
        no_login = hash_password(strong_password())
        resident_plates = []
        for n, car in enumerate(cars[:40]):
            home = User(name=f"{rng.choice(FIRST)} {rng.choice(LAST)}", email=f"resident{n + 1}@ivvsp.example.com",
                        password_hash=no_login, role=Role.CITIZEN, is_verified=True)
            db.add(home)
            db.flush()
            db.add(SocietyMembership(user_id=home.id, society_id=town.id, status=MembershipStatus.APPROVED,
                                     unit=f"House {rng.randint(1, 60)}, Street {rng.randint(1, 20)}, Sector {rng.choice('AB')}"))
            db.add(CitizenVehicle(owner_id=home.id, plate=car.plate, make=car.make, model=car.model, color=car.color,
                                  year=car.year, verification=VehicleVerification.VERIFIED))
            resident_plates.append(car.plate)

        # Three days of entries and exits, oldest first, through the same code that handles live cameras
        look = {r.plate: seen_as(r) for r in rows}
        visitor_plates = [c.plate for c in cars[40:100]]
        passages = []
        for day in range(3):
            for _ in range(60):
                kind = rng.choices(["resident", "visitor", "unknown"], weights=[60, 25, 15])[0]
                plate = rng.choice(resident_plates) if kind == "resident" else rng.choice(visitor_plates)
                come = now - timedelta(days=day, minutes=rng.randint(90, 1400))
                go = come + timedelta(minutes=rng.randint(15, 420))
                if kind == "visitor":
                    db.add(VisitorPass(
                        reference=f"VP-DEMO-{len(passages) + 1:04d}", society_id=town.id, plate=plate, created_by=guard.id,
                        visitor_name=f"{rng.choice(FIRST)} {rng.choice(LAST)}", valid_from=come - timedelta(minutes=30),
                        unit=f"House {rng.randint(1, 60)}, Street {rng.randint(1, 20)}, Sector {rng.choice('AB')}",
                        valid_until=go + timedelta(hours=1)))
                passages.append((come, plate, GateDirection.ENTRY, rng.choice(gates)))
                if go < now - timedelta(minutes=10):
                    passages.append((go, plate, GateDirection.EXIT, rng.choice(gates)))
        # ---- one car behind three robberies, with another car's plate each time (Incidents page) ----
        local = now.astimezone(LOCAL_TZ).replace(hour=4, minute=30, second=0, microsecond=0)
        last_night = local if now - local > timedelta(hours=1) else local - timedelta(days=1)
        robber = [rng.gauss(0, 1) for _ in range(512)]
        false_plates = [c for c in cars[104:] if c.model.lower() in NAMED_MODELS and c.make != "Honda" and c.color != "White"][:3]
        civic = {"vehicle_type": "car", "color": "white", "color_confidence": 0.9, "body_type": "sedan", "body_type_confidence": 0.93,
                 "make": "Honda", "model": "Civic", "model_confidence": 0.96}
        robberies = [(last_night - timedelta(days=9, minutes=50), 4, 31.3838, 74.1809, "House 31, Street 11, Sector B",
                      "Three armed men took cash and jewellery. The family saw a white car outside."),
                     (last_night - timedelta(days=4, minutes=15), 1, 31.3693, 74.1770, "House 9, Street 4, Sector A",
                      "Armed men tied up the family and left in a white Civic."),
                     (last_night, 2, 31.3722, 74.1836, "House 22, Park Road, Sector A",
                      "Four men entered through the back door. A guard saw a white car leave fast.")]
        planted = []
        for (when, cam_no, lat, lng, address, text), car in zip(robberies, false_plates):
            db.add(Incident(reference=f"INC-DEMO-{len(planted) // 2 + 1}", kind=IncidentKind.ROBBERY, occurred_at=when, lat=lat, lng=lng,
                            address=address, description=text, zone_id=street_cams[cam_no].zone_id, created_by=guard.id,
                            created_at=when + timedelta(minutes=40)))
            for minutes in (-14, 9):
                v = [x + rng.gauss(0, 0.15) for x in robber]
                size = math.sqrt(sum(x * x for x in v))
                planted.append(Detection(
                    camera_id=street_cams[cam_no].id, zone_id=street_cams[cam_no].zone_id, plate=car.plate, **civic,
                    plate_confidence=0.95, vehicle_confidence=0.94, vehicle_type_confidence=0.95, source="seed",
                    detected_at=when + timedelta(minutes=minutes), embedding=[x / size for x in v], embedding_version="seed-1"))
            look[car.plate] = civic
            if when == last_night:
                passages += [(when - timedelta(minutes=18), car.plate, GateDirection.ENTRY, gates[3]),
                             (when + timedelta(minutes=13), car.plate, GateDirection.EXIT, gates[3])]
        db.add_all(planted)
        # Ordinary days on the streets inside: residents mostly, on their usual road
        for plate in resident_plates:
            home = rng.choice(street_cams)
            for day in range(14):
                for _ in range(rng.randint(0, 2)):
                    c = home if rng.random() < 0.8 else rng.choice(street_cams)
                    db.add(Detection(camera_id=c.id, zone_id=c.zone_id, plate=plate, **look[plate], plate_confidence=0.93,
                                     vehicle_confidence=0.92, vehicle_type_confidence=0.9, source="seed",
                                     detected_at=now - timedelta(days=day, minutes=rng.randint(20, 1300))))
        for (when, cam_no, *_), near in zip(robberies, (resident_plates[:3], resident_plates[3:7], resident_plates[7:11] + visitor_plates[:1])):
            for plate in near:
                c = street_cams[cam_no]
                db.add(Detection(camera_id=c.id, zone_id=c.zone_id, plate=plate, **look[plate], plate_confidence=0.94, vehicle_confidence=0.92,
                                 vehicle_type_confidence=0.9, source="seed", detected_at=when + timedelta(minutes=rng.randint(-25, 25))))

        for ts, plate, way, g in sorted(passages, key=lambda x: x[0]):
            cam = gate_cams[(g.id, way)]
            det = Detection(camera_id=cam.id, zone_id=cam.zone_id, plate=plate, **look[plate],
                            plate_confidence=round(rng.uniform(0.8, 0.98), 3), vehicle_confidence=round(rng.uniform(0.8, 0.97), 3),
                            vehicle_type_confidence=round(rng.uniform(0.7, 0.95), 3),
                            source="seed", detected_at=ts)
            db.add(det)
            db.flush()
            record_passage(db, gate=g, society=town, plate=plate, direction=way, at=ts, detection=det)
        for n, (car, hours, only) in enumerate([(cars[100], 6, []), (cars[101], 30, [str(gates[0].id)])]):   # not here yet
            db.add(VisitorPass(reference=f"VP-DEMO-NEXT{n + 1}", society_id=town.id, plate=car.plate, created_by=demo_citizen.id,
                               host_id=demo_citizen.id, visitor_name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                               unit="House 12, Street 4, Sector A", gate_ids=only, valid_from=now,
                               valid_until=now + timedelta(hours=hours)))

        # ---- three planted cases, through the same rules as live cameras: a stolen car at a gate, one plate in two
        # distant places, and a motorcycle that carries a car's plate ----
        db.flush()
        airport = next(c for c in cams if c.name.startswith("Airport Road"))
        clone, swapped = cars[102], cars[103]
        for cam, plate, vtype, color, minutes in [
                (gate_cams[(gates[1].id, GateDirection.ENTRY)], "LEF3503", "car", "silver", 12),
                (airport, clone.plate, "car", clone.color.lower(), 9),
                (gate_cams[(gates[0].id, GateDirection.ENTRY)], clone.plate, "car", clone.color.lower(), 6),
                (gate_cams[(gates[2].id, GateDirection.ENTRY)], swapped.plate, "motorcycle", "red", 4)]:
            zone = db.get(Zone, cam.zone_id)
            det = Detection(camera_id=cam.id, zone_id=zone.id, plate=plate, vehicle_type=vtype, color=color,
                            plate_confidence=0.96, vehicle_confidence=0.93, vehicle_type_confidence=0.92, color_confidence=0.6,
                            source="seed", detected_at=now - timedelta(minutes=minutes))
            db.add(det)
            db.flush()
            det.camera, det.zone = cam, zone
            gate_rules(db, det, cam, zone, plate)
            run_detection_rules(db, det, cam, zone)

        db.flush()
        for det in planted[-2:]:                            # last night's car: its plate belongs to another make
            det.camera, det.zone = db.get(Camera, det.camera_id), db.get(Zone, det.zone_id)
            run_detection_rules(db, det, det.camera, det.zone)

        # ---- a month of camera history for the readiness report: one long power cut, and one camera with a bad cable ----
        town_cams = db.scalars(select(Camera).where(Camera.zone_id.in_([z.id for z in sectors]))).all()
        for c in town_cams:
            c.created_at, c.last_seen_at, c.health_status = now - timedelta(days=45), now, CameraHealth.ONLINE
        history = [(45, c, "online") for c in town_cams]
        history += [(12.4, gate_cams[(gates[2].id, GateDirection.ENTRY)], "offline"), (11.6, gate_cams[(gates[2].id, GateDirection.ENTRY)], "online")]
        history += [(d, street_cams[1], s) for ago in (21, 14, 6) for d, s in ((ago, "offline"), (ago - 0.7, "online"))]
        for ago, c, health in sorted(history, key=lambda h: -h[0]):
            db.add(AuditLog(action="camera.health_changed", resource_type="camera", resource_id=str(c.id), actor_role="system",
                            details={"status": health, "detail": "demo history"}, created_at=now - timedelta(days=ago)))
            db.flush()

        # ---- the demo citizen's own reports, at three different stages ----
        for ref, days, category, text, place, steps in [
                ("CMP-DEMO-1", 6, ComplaintCategory.ILLEGAL_PARKING, "A van is parked on the footpath outside the school every morning.",
                 "Main Boulevard, near the school", [("under_review", 5.8, None), ("assigned", 5.5, None), ("investigating", 5, None),
                 ("resolved", 3, "The driver was asked to use the car park. Please tell us if it happens again.")]),
                ("CMP-DEMO-2", 2, ComplaintCategory.ROAD_HAZARD, "The manhole cover at the corner of Street 9 is missing.",
                 "Street 9, Sector B", [("under_review", 1.8, None), ("assigned", 1.5, None), ("investigating", 1, None)]),
                ("CMP-DEMO-3", 0.1, ComplaintCategory.RECKLESS_DRIVING, "Two motorcycles were racing around the park.",
                 "Park Road, Sector A", [])]:
            c = Complaint(reference=ref, citizen_id=demo_citizen.id, category=category, description=text, address=place,
                          zone_id=gates[0].zone_id, created_at=now - timedelta(days=days),
                          updated_at=now - timedelta(days=steps[-1][1] if steps else days),
                          status={"resolved": ReportStatus.RESOLVED}.get(steps[-1][0], ReportStatus.UNDER_REVIEW) if steps
                          else ReportStatus.PENDING)
            c.due_at = c.created_at + timedelta(hours=followup.DUE_HOURS[category])
            if ref == "CMP-DEMO-3":                      # with a place and a time, so the cameras can be checked
                c.lat, c.lng = gate_cams[(gates[0].id, GateDirection.ENTRY)].lat, gate_cams[(gates[0].id, GateDirection.ENTRY)].lng
                c.occurred_at, c.time_margin_min = now - timedelta(minutes=20), 20
            db.add(c)
            db.flush()
            for step, ago, message in steps:
                db.add(CitizenUpdate(complaint_id=c.id, step=step, message=message, created_at=now - timedelta(days=ago)))

        # ---- synthetic history for charts (clearly marked source='seed') ----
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

        accounts = (
            "# IVVSP demo accounts (local only, git-ignored)\n\n"
            "Generated by `scripts/seed.py`. Use these to sign in to the dashboard, the mobile app or `/docs`.\n\n"
            "| Role | Email | Password | Works at |\n|---|---|---|---|\n"
            + "".join(f"| {r} | {e} | `{p}` | {z} |\n" for r, e, p, z in creds)
            + "\nThe Demo Citizen owns plate **LEA-1856** in the simulated registry (auto-verifies in My Vehicles).\n")
        print(f"Seeded {len(zones)} city zones, {len(cams)} city cameras, Ravi Gardens with {len(gates)} gates and {len(ROAD_CAMERAS)} road cameras, {len(creds)} users, {len(rows)} registry vehicles, "
              f"3 watchlist entries, {args.history} synthetic detections.")
        if args.print:
            print(accounts)
        else:
            CRED_FILE.write_text(accounts, encoding="utf-8")
            print(f"Demo credentials written to {CRED_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
