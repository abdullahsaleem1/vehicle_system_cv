"""Generate every design diagram for the report into docs/report/diagrams/.

    yolo_env\\Scripts\\python.exe docs\\report\\tools\\make_diagrams.py

All diagrams describe the system as built in this repository. The ERD is generated from
the SQLAlchemy models, so it always matches the database.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt  # noqa: E402
from diagram_kit import (EDGE, FILL, INK, LINE, MUTED, arrow, box, canvas, center, cylinder, group, save,
                         side)

REPO = Path(__file__).resolve().parents[3]


# ============================================================================ architecture
def architecture():
    fig, ax = canvas(15, 10.2, "IVVSP system architecture")
    # clients
    group(ax, 0.3, 8.0, 14.4, 1.75, "Presentation tier")
    dash = box(ax, 0.7, 8.25, 4.2, 1.15, "Staff console (React)\nseven roles, one permission list\nlive map, alerts, gates, cases", "client")
    mob = box(ax, 5.4, 8.25, 4.2, 1.15, "Citizen app and website (Expo)\nEnglish and Urdu · plate check,\nreports, passes, my vehicles", "client")
    docs = box(ax, 10.1, 8.25, 4.2, 1.15, "Public site (static HTML)\nEnglish and Urdu, contact form,\nlinks to app and console", "client")

    # API
    group(ax, 0.3, 3.55, 14.4, 4.15, "Application tier: IVVSP API (FastAPI, Python 3.12) · 1 to 4 worker processes")
    rows = [
        ("Auth & RBAC\nJWT 60 min / 7 day refresh\nbcrypt-12, two-factor, lockout", "api"),
        ("Zones, gates & cameras\nstream check, device keys,\nlanes, heartbeats", "api"),
        ("Detections & matching\ningest, search by plate or words,\ntravel path, similarity", "api"),
        ("Rule engine\nwatchlist, clone, mismatch,\nspeed, unusual visit", "api"),
    ]
    xs = [0.6, 4.1, 7.6, 11.1]
    for (t, k), x in zip(rows, xs):
        box(ax, x, 5.95, 3.2, 1.2, t, k, size=8.8)
    rows2 = [
        ("Alerts & cases\nauto-escalation, assignment,\nevidence (SHA-256), archive", "api"),
        ("Citizens & residents\nreports, complaints, status,\nvisitor passes, advisories", "api"),
        ("Governance\nappend-only audit, privacy,\nretention purge, backups", "api"),
        ("Real-time hub & outbox\nWebSocket, LISTEN/NOTIFY,\nphone push, signed webhooks", "api"),
    ]
    for (t, k), x in zip(rows2, xs):
        box(ax, x, 4.55, 3.2, 1.2, t, k, size=8.8)
    whisper = box(ax, 0.6, 3.75, 6.7, 0.6, "Speech-to-text: faster-whisper (local, CPU int8), Urdu + English", "ai", size=8.8)
    sec = box(ax, 7.6, 3.75, 6.7, 0.6, "Security: AES-256-GCM PII, rate limit 100/min/IP, security headers", "note", size=8.8)

    # data
    db = cylinder(ax, 7.0, 0.35, 3.4, 1.55, "PostgreSQL 17\n35 tables · audit trigger\nNOTIFY bus · daily pg_dump", "data")
    media = cylinder(ax, 10.8, 0.35, 3.5, 1.55, "Media store\nsnapshots, evidence,\naudio (protected URLs)", "data")

    # AI tier
    group(ax, 0.3, 0.1, 4.5, 3.2, "AI tier (GPU or CPU) · RTSP / video in")
    vw = box(ax, 0.55, 1.95, 4.0, 1.0, "Vision worker (per camera)\nYOLO11m + ByteTrack · plate YOLO\n3 plate readers · OpenCLIP details", "ai", size=8.6)
    edge = box(ax, 0.55, 1.05, 4.0, 0.75, "Edge agent: same pipeline,\nSQLite queue, batch sync", "edge", size=8.6)
    m2 = box(ax, 0.55, 0.25, 4.0, 0.65, "Model 2 behaviour rules on lanes\nwrong way, stopping", "ai", size=8.6)

    # arrows
    arrow(ax, side(dash, "bottom"), (2.2, 7.15), "HTTPS REST + WebSocket", size=8)
    arrow(ax, side(mob, "bottom"), (7.1, 7.15), "REST (multipart) + WebSocket", size=8)
    arrow(ax, side(docs, "bottom"), (12.7, 7.15), "links, contact form", size=8)
    arrow(ax, (8.7, 3.75), side(db, "top"), "SQLAlchemy 2 / psycopg 3", both=True, size=8)
    arrow(ax, (11.6, 3.75), side(media, "top"), "files", size=8)
    bus_x = 5.15
    for b in (vw, edge, m2):
        x, y = side(b, "right")
        ax.plot([x, bus_x], [y, y], color=LINE, lw=1.2, zorder=1)
    arrow(ax, (bus_x, side(m2, "right")[1]), (bus_x, 3.55), None)
    ax.text(bus_x + 0.12, 1.75, "HTTP(S)\ndevice key\n/ingest/*\n/edge/sync",
            fontsize=7.6, color=INK, va="center", ha="left")
    save(fig, "architecture")


# ============================================================================ deployment
def deployment():
    fig, ax = canvas(15, 8.8, "Deployment: one server with Docker Compose, gate computers and web clients")
    group(ax, 0.3, 0.3, 3.7, 7.7, "Users (any network)")
    cl = [box(ax, 0.55, y, 3.2, 1.3, t, "client", size=8.6) for y, t in (
        (6.05, "Browser\nstaff console\nconsole.<domain>"), (4.4, "Browser or phone\nresidents\' website\napp.<domain>"),
        (2.75, "Android / iOS phone\nIVVSP app (Expo)"), (1.1, "Browser\npublic site\n<domain>"))]
    group(ax, 4.5, 0.3, 6.6, 7.7, "Server: Docker Compose (deploy/compose.yaml)")
    web = box(ax, 4.8, 5.85, 6.0, 1.45, "web: Caddy\nHTTPS (TLS 1.2 and 1.3), certificates\nserves the three sites, passes api.<domain> on", "note", size=8.8)
    api = box(ax, 4.8, 3.6, 6.0, 1.55, "api: IVVSP API (Uvicorn, FastAPI)\nspeech to text, clean-up, escalation, outbox\nvolumes: media, models, backups", "api", size=8.8)
    db = box(ax, 4.8, 1.0, 2.8, 1.75, "db: PostgreSQL 17\nvolume: db\nnot open to the network", "data", size=8.6)
    cams = box(ax, 8.0, 1.0, 2.8, 1.75, "cameras (optional)\none vision worker\nfor each camera", "ai", size=8.6)
    group(ax, 11.6, 0.3, 3.1, 7.7, "Society gates")
    edge = box(ax, 11.85, 5.0, 2.6, 2.0, "Gate computer\nedge agent\nSQLite queue\n(72 h tested)", "edge", size=8.6)
    cam = box(ax, 11.85, 1.0, 2.6, 1.75, "IP cameras\nentry and exit\nRTSP", "ext", size=8.6)
    for b in cl:
        arrow(ax, side(b, "right"), side(web, "left"), None, rad=0.0)
    ax.text(4.25, 7.6, "HTTPS 443", fontsize=8, color=INK, ha="center")
    arrow(ax, side(web, "bottom"), side(api, "top"), "HTTP + WebSocket 8080 (inside)", size=8)
    arrow(ax, (6.2, 3.6), side(db, "top"), "SQL 5432 (inside)", size=8)
    arrow(ax, side(cams, "top"), (9.4, 3.6), "device key", size=8)
    arrow(ax, side(cam, "left"), side(cams, "right"), "RTSP", size=8)
    arrow(ax, side(cam, "top"), side(edge, "bottom"), "RTSP", size=8)
    arrow(ax, side(edge, "left"), side(web, "right"), "HTTPS\nbatches", size=8)
    save(fig, "deployment")


# ============================================================================ DFD level 0
def dfd0():
    fig, ax = canvas(13, 8.4, "Data flow diagram: level 0 (context)")
    core = box(ax, 4.6, 3.3, 3.8, 1.8, "0\nIVVSP\nIntelligent Vehicle Verification\n& Surveillance Platform", "api", size=9)
    ents = {
        "cit": box(ax, 0.3, 6.3, 3.2, 1.0, "Citizen", "ext"),
        "adm": box(ax, 9.5, 6.3, 3.2, 1.0, "Society staff\n(admins, operators, guards, officers)", "ext"),
        "sup": box(ax, 9.5, 0.6, 3.2, 1.0, "Super admin", "ext"),
        "cam": box(ax, 0.3, 0.6, 3.2, 1.0, "Camera / edge device", "ext"),
        "reg": box(ax, 4.9, 0.3, 3.2, 0.9, "Vehicle registry\n(demo data)", "ext"),
    }
    c = center(core)
    arrow(ax, side(ents["cit"], "right"), (4.6, 4.9), "registration, reports, passes,\ncomplaints (text/voice), plates", size=7.5, label_pos=0.45)
    arrow(ax, (4.6, 4.5), side(ents["cit"], "bottom"), "status, sightings,\nnotifications, advisories", size=7.5, rad=-0.2, label_pos=0.55)
    arrow(ax, side(ents["adm"], "left"), (8.4, 4.9), "alert actions, cases, gate\nentries, passes, reviews", size=7.5, label_pos=0.45)
    arrow(ax, (8.4, 4.5), side(ents["adm"], "bottom"), "live detections, alerts,\nsearch results, evidence", size=7.5, rad=0.2, label_pos=0.55)
    arrow(ax, side(ents["sup"], "left"), (8.4, 3.5), "zones, gates, cameras, users,\nroles, privacy settings", size=7.5, label_pos=0.45)
    arrow(ax, (8.4, 3.35), side(ents["sup"], "top"), "audit log, health,\nexports", size=7.5, rad=0.25, label_pos=0.6)
    arrow(ax, side(ents["cam"], "right"), (4.6, 3.5), "video → detections,\nanomalies, heartbeats,\noffline batches", size=7.5, label_pos=0.45)
    arrow(ax, side(ents["reg"], "top"), (6.5, 3.3), "registration records", size=7.5, label_pos=0.5)
    del c
    save(fig, "dfd_level0")


# ============================================================================ DFD level 1
def dfd1():
    fig, ax = canvas(19.5, 11.2, "Data flow diagram: level 1")
    cols = [0.6, 5.0, 9.4, 13.8]
    R1, R2, S1, S2 = 7.9, 4.6, 6.3, 3.0          # process rows and data-store rows
    P = lambda c, y, t: box(ax, cols[c], y, 2.9, 1.15, t, "api", size=8.6)  # noqa: E731
    D = lambda c, y, t: box(ax, cols[c] + 0.6, y, 2.3, 0.55, t, "data", size=8.4, radius=0.02)  # noqa: E731
    E = lambda x, y, t: box(ax, x, y, 2.3, 0.75, t, "ext", size=8.8)  # noqa: E731
    mid = lambda c: cols[c] + 1.75                # x of a store's centre (stores sit right of centre)  # noqa: E731

    p8 = P(0, R1, "8.0 Edge sync\nbatch upload,\ndeduplicate")
    p2 = P(1, R1, "2.0 Process detections\ningest, plate normalise,\ndetails, gate log")
    p3 = P(2, R1, "3.0 Evaluate rules\nwatchlist, clone, mismatch,\nspeed, unusual visit")
    p4 = P(3, R1, "4.0 Manage alerts\nacknowledge, escalate,\ndismiss, link to case")
    p1 = P(0, R2, "1.0 Authenticate\nregister, OTP, login,\nRBAC + zone scope")
    p6 = P(1, R2, "6.0 Citizen services\nstatus check, reports,\ncomplaints, passes")
    p7 = P(2, R2, "7.0 Governance\naudit, retention, roles,\nhealth, backups")
    p5 = P(3, R2, "5.0 Manage cases\nassign, notes, evidence,\nstatus, closing summary")

    d2 = D(1, S1, "D2 Detections / visits")
    d3 = D(2, S1, "D3 Watchlist")
    d4 = D(3, S1, "D4 Alerts")
    d1 = D(0, S2, "D1 Users / tokens")
    d6 = D(1, S2, "D6 Reports / complaints")
    d7 = D(2, S2, "D7 Audit log")
    d5 = D(3, S2, "D5 Cases / evidence")
    d8 = D(1, 2.1, "D8 Registry (demo)")

    edg = E(0.9, 9.55, "Edge agent")
    cam = E(5.3, 9.55, "Vision worker")
    cit = E(2.9, 0.9, "Citizen")
    adm = E(17.1, 6.45, "Society staff")

    down = lambda p, c, label="": arrow(ax, (mid(c), p[1]), (mid(c), p[1] - 0.6), label, size=7.5)  # noqa: E731
    arrow(ax, side(edg, "bottom"), (edg[0] + 1.15, R1 + 1.15), "offline batch", size=7.5)
    arrow(ax, side(cam, "bottom"), (cam[0] + 1.15, R1 + 1.15), "detections", size=7.5)
    arrow(ax, side(p8, "right"), side(d2, "left"), "insert new only", size=7.5, label_pos=0.45)
    down(p2, 1, "store")
    arrow(ax, side(p2, "right"), side(p3, "left"), "new detection", size=7.5)
    arrow(ax, (mid(2), S1 + 0.55), (mid(2), R1), "active plates", size=7.5)
    arrow(ax, side(p3, "right"), side(p4, "left"), "raise alert", size=7.5)
    down(p4, 3)
    arrow(ax, (cols[3] + 0.3, R1), (cols[3] + 0.3, R2 + 1.15), "link to case", size=7.5, offset=(0.05, 0.1))
    down(p1, 0)
    down(p6, 1)
    down(p7, 2, "append only")
    down(p5, 3)
    arrow(ax, side(cit, "top"), side(p6, "left"), "reports, voice,\nplate query", size=7.5, label_pos=0.3, offset=(0.75, 0))
    arrow(ax, side(d8, "right"), side(p6, "right"), "registration", size=7.5, rad=0.3, offset=(0.75, 0))
    arrow(ax, side(p6, "right"), side(p7, "left"), "events", size=7.5)
    arrow(ax, (cols[1] + 2.9, R2 + 1.15), side(d3, "left"), "confirmed stolen\nplate → watchlist", size=7.5, label_pos=0.72,
          offset=(0.2, -0.25))
    arrow(ax, (cols[2] + 0.15, R1), (cols[1] + 2.75, R2 + 1.15), "sighting →\nnotify owner", size=7.5,
          label_pos=0.22, offset=(-0.65, 0))
    arrow(ax, side(adm, "left"), side(p4, "right"), "alert actions", size=7.5, both=True)
    arrow(ax, side(adm, "left"), side(p5, "right"), "case work,\nevidence", size=7.5, both=True)
    ax.text(9.75, 0.35, "Every process (1.0–8.0) writes to D7 Audit log; every request is authorised by 1.0 first.",
            ha="center", fontsize=8.5, color=MUTED, style="italic")
    del d1, d4, d5, d6, d7
    save(fig, "dfd_level1")


# ============================================================================ sequence helper
def sequence(name, title, actors, steps, width=15, height=None):
    n = len(steps)
    height = height or (1.9 + 0.5 * n)
    fig, ax = canvas(width, height, title)
    gap = (width - 1.0) / len(actors)
    xs = {}
    top = height - 0.75
    for i, (key, label, kind) in enumerate(actors):
        x = 0.5 + gap * i + gap / 2
        xs[key] = x
        box(ax, x - gap * 0.42, top - 0.55, gap * 0.84, 0.55, label, kind, size=8.6)
        ax.plot([x, x], [0.25, top - 0.55], color="#9aa5b1", lw=1, ls=(0, (4, 3)), zorder=0)
    y = top - 0.95
    for st in steps:
        a, b, text = st[0], st[1], st[2]
        dashed = len(st) > 3 and st[3] == "return"
        note = len(st) > 3 and st[3] == "note"
        if note:
            ax.text(xs[a], y, text, ha="center", va="center", fontsize=8, color=INK,
                    bbox=dict(boxstyle="round,pad=0.25", fc=FILL["note"], ec=EDGE["note"]))
        elif a == b:
            ax.annotate("", xy=(xs[a] + 0.05, y - 0.18), xytext=(xs[a] + 0.05, y + 0.08),
                        arrowprops=dict(arrowstyle="-|>", connectionstyle="arc3,rad=-1.6", color=LINE, lw=1.1))
            ax.text(xs[a] + 0.45, y - 0.05, text, ha="left", va="center", fontsize=8, color=INK)
        else:
            arrow(ax, (xs[a], y), (xs[b], y), None, ls="--" if dashed else "-", color=MUTED if dashed else LINE)
            ax.text((xs[a] + xs[b]) / 2, y + 0.13, text, ha="center", va="bottom", fontsize=8, color=INK)
        y -= 0.5
    save(fig, name)


def seq_detection():
    sequence("seq_detection_alert", "Sequence: vehicle detection to watchlist alert and owner notification", [
        ("cam", "Camera / video", "ext"), ("vw", "Vision worker", "ai"), ("api", "IVVSP API", "api"),
        ("db", "PostgreSQL", "data"), ("hub", "Real-time hub", "api"), ("dash", "Dashboard", "client"),
        ("app", "Owner's app", "client")], [
        ("cam", "vw", "frame (1080p)"),
        ("vw", "vw", "YOLO11 + ByteTrack: vehicle track"),
        ("vw", "vw", "plate YOLO + three readers vote (until confident)"),
        ("vw", "vw", "type, colour, make, 512-value signature"),
        ("vw", "api", "POST /ingest/detections (device key)"),
        ("api", "db", "INSERT detection (+ snapshot file)"),
        ("api", "db", "active watchlist entry? last sighting?"),
        ("db", "api", "hit: LEF3503 stolen", "return"),
        ("api", "db", "INSERT alert (high) · audit"),
        ("api", "hub", "NOTIFY alert.created / detection.created"),
        ("hub", "dash", "WebSocket push (zone-scoped)"),
        ("api", "hub", "notification.created (vehicle owner)"),
        ("hub", "app", "WebSocket push → local notification"),
        ("api", "vw", "201 Created {id, watchlist_hit}", "return"),
        ("dash", "api", "POST /alerts/{id}/actions acknowledge"),
    ])


def seq_report():
    sequence("seq_citizen_report", "Sequence: citizen reports a stolen plate (FR-13)", [
        ("cit", "Citizen app", "client"), ("api", "IVVSP API", "api"), ("db", "PostgreSQL", "data"),
        ("fs", "Media store", "data"), ("hub", "Real-time hub", "api"), ("za", "Zone admin dashboard", "client")], [
        ("cit", "api", "POST /citizen/reports (multipart: plate, GPS, photos)"),
        ("api", "api", "validate plate · require document"),
        ("api", "fs", "save files (type check, 50 MB cap, SHA-256)"),
        ("api", "db", "zone from GPS (point-in-polygon)"),
        ("api", "db", "INSERT report RPT-… · evidence"),
        ("api", "db", "INSERT watchlist (stolen, pending verification)"),
        ("api", "hub", "notify zone admins"),
        ("hub", "za", "notification.created"),
        ("api", "cit", "201 {reference, status: pending}", "return"),
        ("za", "api", "POST /review/reports/{id} (verify ownership)"),
        ("api", "db", "activate or remove watchlist entry · audit"),
        ("api", "hub", "notify citizen of decision"),
    ])


def seq_edge():
    sequence("seq_edge_sync", "Sequence: edge camera during a network outage (FR-19)", [
        ("cam", "Camera", "ext"), ("ea", "Edge agent", "edge"), ("q", "SQLite queue", "data"),
        ("api", "IVVSP API", "api"), ("db", "PostgreSQL", "data"), ("dash", "Dashboard", "client")], [
        ("cam", "ea", "frames"),
        ("ea", "q", "detection + client_event_id (WAL)"),
        ("ea", "api", "POST /edge/sync (batch ≤ 200)"),
        ("api", "ea", "connection refused (link down)", "return"),
        ("ea", "ea", "keep detecting, keep queueing"),
        ("api", "dash", "heartbeat missing → offline_caching", "return"),
        ("ea", "api", "link restored: POST /edge/sync (oldest first)"),
        ("api", "db", "SAVEPOINT per event · skip known client_event_id"),
        ("api", "ea", "{inserted, duplicates, errors}", "return"),
        ("ea", "q", "delete acknowledged rows only"),
        ("api", "dash", "edge.synced + detections (WebSocket)"),
    ])


# ============================================================================ state diagrams
def state(name, title, states, transitions, size=(12, 6)):
    fig, ax = canvas(*size, title)
    pos = {}
    for key, (x, y, label, kind) in states.items():
        b = box(ax, x, y, 2.3, 0.8, label, kind, size=9)
        pos[key] = b
    for a, b, label, kw in transitions:
        arrow(ax, side(pos[a], kw.get("from", "right")), side(pos[b], kw.get("to", "left")), label, size=8,
              rad=kw.get("rad", 0.0), label_pos=kw.get("pos", 0.5), offset=kw.get("off", (0, 0.12)))
    save(fig, name)


def state_case():
    state("state_case", "State transition: investigation case (FR-05)", {
        "open": (0.4, 2.6, "Open\ncreated from alerts/reports", "client"),
        "prog": (3.6, 2.6, "In progress\nassigned officer works", "api"),
        "rev": (6.8, 2.6, "Under review\nawaiting senior sign-off", "ai"),
        "closed": (9.9, 2.6, "Closed\nresolution + summary", "data"),
    }, [
        ("open", "prog", "assign / start", {}),
        ("prog", "rev", "submit for review", {}),
        ("rev", "closed", "approve (admin,\nnotes required)", {}),
        ("rev", "prog", "return with comments", {"from": "bottom", "to": "bottom", "rad": -0.45, "pos": 0.5, "off": (0, -0.55)}),
        ("closed", "prog", "re-open (admin, until archived)", {"from": "top", "to": "top", "rad": 0.35, "off": (0, 0.6)}),
        ("open", "closed", "close as no action (admin)", {"from": "bottom", "to": "bottom", "rad": 0.32, "off": (0, -1.35)}),
    ], size=(12.6, 6.2))


def state_alert():
    state("state_alert", "State transition: alert (FR-04)", {
        "new": (0.4, 2.6, "New\nraised by rule engine", "edge"),
        "ack": (3.7, 2.6, "Acknowledged\noperator has seen it", "api"),
        "esc": (7.0, 2.6, "Escalated\nsenior / field response", "ai"),
        "closed": (10.0, 2.6, "Closed\ndismissed or resolved", "data"),
    }, [
        ("new", "ack", "acknowledge", {}),
        ("ack", "esc", "escalate", {}),
        ("esc", "closed", "close", {}),
        ("new", "closed", "dismiss (false positive)", {"from": "bottom", "to": "bottom", "rad": 0.3, "off": (0, -1.3)}),
        ("ack", "closed", "close / dismiss", {"from": "top", "to": "top", "rad": -0.3, "off": (0, 0.85)}),
        ("new", "esc", "escalate (by staff, or automatically after 30 min)", {"from": "top", "to": "top", "rad": -0.25, "pos": 0.4, "off": (0, 0.55)}),
    ], size=(12.8, 6.2))


# ============================================================================ activity: vision pipeline
def activity_vision():
    fig, ax = canvas(10, 12.6, "Activity: per-frame vision pipeline")
    steps = [
        ("Read frame (RTSP / file)", "ext"),
        ("YOLO11m detect vehicles (car, bike, bus, truck)\n+ ByteTrack track ids", "ai"),
        ("For each tracked vehicle: update class votes,\nkeep sharpest/largest view as snapshot", "ai"),
    ]
    y = 11.3
    prev = None
    blocks = []
    for t, k in steps:
        b = box(ax, 2.0, y, 6.0, 0.85, t, k, size=8.8, bold_first=False)
        if prev:
            arrow(ax, side(prev, "bottom"), side(b, "top"))
        prev, y = b, y - 1.25
        blocks.append(b)
    d1 = box(ax, 2.8, y, 4.4, 0.85, "Plate confident yet?\n(one read ≥ 0.9, or reads adding to 2.0)", "note", size=8.8, bold_first=False)
    arrow(ax, side(prev, "bottom"), side(d1, "top"))
    ocr = box(ax, 6.0, y - 1.5, 3.6, 1.0, "every 0.12 s: plate YOLO on crop\n→ readers vote → PK format\n2-3 letters + 3-4 digits", "ai", size=8.2, bold_first=False)
    arrow(ax, side(d1, "right"), side(ocr, "top"), "no", size=8, rad=-0.3)
    rep = box(ax, 0.3, y - 1.5, 4.2, 1.0, "report now\n(low alert latency)", "api", size=8.8, bold_first=False)
    arrow(ax, side(d1, "left"), side(rep, "top"), "yes, report once", size=8, rad=0.3)
    y2 = y - 3.0
    d2 = box(ax, 2.8, y2, 4.4, 0.85, "Track lost > 30 frames?", "note", size=8.8, bold_first=False)
    arrow(ax, side(ocr, "bottom"), side(d2, "right"), None, rad=-0.3)
    arrow(ax, side(d2, "left"), (0.6, y2 + 0.43), None)
    ax.text(0.7, y2 + 0.62, "no: next frame", fontsize=8, color=INK)
    fin = box(ax, 2.0, y2 - 1.5, 6.0, 1.0, "Build detection: plate, type (majority vote), colour, body, make and model,\n512-value signature (OpenCLIP), snapshot + plate crop (JPEG)", "ai", size=8.6, bold_first=False)
    arrow(ax, side(d2, "bottom"), side(fin, "top"), "yes (if not yet reported)", size=8)
    arrow(ax, side(rep, "bottom"), side(fin, "left"), None, rad=0.25)
    snk = box(ax, 2.0, y2 - 3.0, 6.0, 0.95, "Sink: live worker → POST /ingest/detections\nedge agent → SQLite queue → /edge/sync", "api", size=8.6, bold_first=False)
    arrow(ax, side(fin, "bottom"), side(snk, "top"))
    save(fig, "activity_vision_pipeline")


# ============================================================================ component diagram
def components():
    fig, ax = canvas(15, 8.8, "Component diagram (code modules)")
    group(ax, 0.3, 3.3, 9.2, 5.0, "services/api/ivvsp")
    comps = [
        (0.6, 6.7, "routers/*\n15 modules, 151 endpoints"), (3.6, 6.7, "deps.py · permissions.py\nroles, zone and gate scope"),
        (6.6, 6.7, "schemas.py\nPydantic contract"),
        (0.6, 5.2, "logic.py · gates.py\nalert rules, visits"), (3.6, 5.2, "realtime.py · outbox.py\nWebSocket, push, webhooks"),
        (6.6, 5.2, "jobs.py · archive.py\nclean-up, archive, backups"),
        (0.6, 3.7, "models.py\n35 SQLAlchemy tables"), (3.6, 3.7, "crypto.py · security.py\nAES-GCM, bcrypt, JWT"),
        (6.6, 3.7, "voice.py · audit.py\ndescribe.py (word search)"),
    ]
    for x, y, t in comps:
        box(ax, x, y, 2.7, 1.1, t, "api", size=8.4)
    group(ax, 9.9, 3.3, 4.8, 5.0, "services/vision/ivvsp_vision")
    vc = [(10.15, 6.7, "pipeline.py\nVehiclePipeline"), (12.45, 6.7, "anpr.py\nPlateReader"),
          (10.15, 5.2, "vehicle_reader.py\ncolour, make, match"), (12.45, 5.2, "edge.py\nEdgeQueue, Syncer"),
          (10.15, 3.7, "worker.py · fleet.py\nCLI, live view"), (12.45, 3.7, "behaviour.py\nlane rules")]
    for x, y, t in vc:
        box(ax, x, y, 2.1, 1.1, t, "ai", size=8.2)
    box(ax, 0.6, 1.5, 4.0, 1.1, "PostgreSQL 17\n(psycopg 3)", "data")
    box(ax, 5.2, 1.5, 4.0, 1.1, "Model weights\nplate detector, 2 recognisers,\nOpenCLIP + trained heads", "data", size=8.6)
    box(ax, 9.9, 1.5, 4.8, 1.1, "Model 2 (model2_behavior)\nbehaviour rules, geometry", "ai", size=8.6)
    box(ax, 0.6, 0.15, 14.1, 0.9, "client.py (vision → API over HTTP, device key)  ·  OpenAPI 3 contract (docs/api/openapi.json) for console, app and website",
        "note", size=8.6, bold_first=False)
    arrow(ax, (2.6, 3.3), (2.6, 2.6), "SQL", size=8)
    arrow(ax, (13.3, 3.7), (13.0, 2.6), "rules", size=8)
    arrow(ax, (11.2, 3.7), (7.2, 2.6), "weights", size=8, rad=0.1)
    arrow(ax, (9.9, 5.75), (9.5, 5.75), None)
    ax.text(9.7, 6.0, "HTTP", fontsize=8, ha="center", color=INK)
    save(fig, "component")


# ============================================================================ ERD from the models
def erd():
    sys.path.insert(0, str(REPO / "services" / "api"))
    from ivvsp import models  # noqa: F401
    from ivvsp.db import Base

    tables = Base.metadata.sorted_tables
    layout = {   # column, row placement for readability
        "societies": (0, 0), "zones": (1, 0), "gates": (2, 0), "cameras": (3, 0), "users": (4, 0), "staff_zones": (5, 0),
        "staff_gates": (6, 0),
        "visitor_passes": (0, 1), "visits": (1, 1), "gate_events": (2, 1), "detections": (3, 1), "device_keys": (4, 1),
        "otp_codes": (5, 1), "consent_records": (6, 1),
        "society_memberships": (0, 2), "watchlist": (1, 2), "alerts": (2, 2), "cases": (3, 2), "case_links": (4, 2),
        "case_notes": (5, 2), "evidence": (6, 2),
        "citizen_vehicles": (0, 3), "reports": (1, 3), "complaints": (2, 3), "citizen_updates": (3, 3),
        "advisories": (4, 3), "notifications": (5, 3), "contact_requests": (6, 3),
        "registry_vehicles": (0, 4), "webhooks": (1, 4), "outbound_messages": (2, 4), "edge_sync_batches": (3, 4),
        "audit_logs": (4, 4), "system_settings": (5, 4), "revoked_tokens": (6, 4),
        "incidents": (0, 5), "sos_calls": (1, 5),
    }
    assert set(layout) == {t.name for t in tables}
    colw, rowh = 4.1, 3.3
    W = colw * 7 + 0.4
    H = rowh * 6 + 1.5
    fig, ax = canvas(W, H, f"Entity relationship diagram ({len(tables)} tables, generated from models.py)")
    pos = {}
    for t in tables:
        c, r = layout[t.name]
        cols = list(t.columns)
        keyish = [col for col in cols if col.primary_key or col.foreign_keys]
        others = [col for col in cols if col not in keyish]
        show = keyish + others[: max(0, 9 - len(keyish))]
        lines = [t.name]
        for col in show:
            tag = "PK " if col.primary_key else ("FK " if col.foreign_keys else "     ")
            typ = type(col.type).__name__.replace("String", "VARCHAR").replace("Uuid", "UUID")
            lines.append(f"{tag}{col.name}: {typ}")
        if len(cols) > len(show):
            lines.append(f"     … +{len(cols) - len(show)} more")
        h = 0.3 + 0.24 * len(lines)
        x = 0.3 + c * colw
        y = H - 1.0 - r * rowh - h
        kind = {"detections": "ai", "alerts": "edge", "cases": "client", "audit_logs": "note"}.get(t.name, "data")
        box(ax, x, y, colw - 0.4, h, "\n".join(lines), kind, size=7.4, align="left", radius=0.04)
        pos[t.name] = (x, y, colw - 0.4, h)
    drawn = set()
    for t in tables:
        for fk in t.foreign_keys:
            a, b = t.name, fk.column.table.name
            if a == b or (a, b) in drawn:
                continue
            drawn.add((a, b))
            pa, pb = center(pos[a]), center(pos[b])
            arrow(ax, pa, pb, None, color="#7b8794", lw=0.8, rad=0.08)
            for bx_, q, tag in ((pos[a], pb, "N"), (pos[b], pa, "1")):     # cardinality at each end
                tx, ty = edge_point(bx_, q)
                ax.text(tx, ty, tag, fontsize=7.5, color="#c0392b", fontweight="bold", ha="center", va="center",
                        zorder=5, bbox=dict(boxstyle="circle,pad=0.1", fc="white", ec="none"))
    ax.text(0.3, 0.35, "Each line is a foreign key: N on the table that holds it (many), 1 on the referenced table (one).",
            fontsize=9, color=MUTED, style="italic")
    save(fig, "erd")


def edge_point(b, toward, out=0.22):
    """Where the line from the centre of box b toward a point leaves the box, pushed `out` further along."""
    x, y, w, h = b
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t = min((w / 2) / abs(dx) if dx else 1e9, (h / 2) / abs(dy) if dy else 1e9)
    L = (dx * dx + dy * dy) ** 0.5
    return cx + dx * t + dx / L * out, cy + dy * t + dy / L * out


# ============================================================================ class diagram
CLASS_OPS = {
    "User": ["login()", "verify_second_factor()", "change_password()"],
    "Zone": ["contains(point)", "update_thresholds()"],
    "Camera": ["check_stream()", "heartbeat()"],
    "Detection": ["run_rules()", "similar(k)", "travel_path()"],
    "Alert": ["acknowledge()", "escalate()", "close()", "dismiss()"],
    "Case": ["assign(officer)", "move_to(status)", "link(item)", "add_note()"],
    "WatchlistEntry": ["matches(plate)", "deactivate()"],
    "Report": ["cross_reference()", "review(status)"],
    "Complaint": ["transcribe()", "review(status)"],
    "CitizenVehicle": ["verify_ownership()", "sightings()"],
    "Evidence": ["store(file)", "sha256()"],
    "AuditLog": ["record()", "verify_chain()"],
}


def class_diagram():
    sys.path.insert(0, str(REPO / "services" / "api"))
    from ivvsp import models
    from ivvsp.db import Base

    by_table = {m.class_.__tablename__: m.class_ for m in Base.registry.mappers}
    names = list(CLASS_OPS)
    classes = {n: getattr(models, n) for n in names}
    layout = {"Zone": (0, 0), "Camera": (1, 0), "Detection": (2, 0), "WatchlistEntry": (3, 0),
              "User": (0, 1), "Alert": (1, 1), "Case": (2, 1), "Evidence": (3, 1),
              "CitizenVehicle": (0, 2), "Report": (1, 2), "Complaint": (2, 2), "AuditLog": (3, 2)}
    colw, rowh = 4.6, 4.2
    W, H = colw * 4 + 0.4, rowh * 3 + 1.0
    fig, ax = canvas(W, H, "Class diagram (main domain classes, attributes from models.py)")
    pos = {}
    for n, cl in classes.items():
        c, r = layout[n]
        cols = [col for col in cl.__table__.columns if not col.name.endswith(("_enc", "_index", "_hash"))][:7]
        attrs = [f"- {col.name}: {type(col.type).__name__.replace('String', 'str').replace('Uuid', 'UUID')}" for col in cols]
        ops = [f"+ {o}" for o in CLASS_OPS[n]]
        x, top = 0.3 + c * colw, H - 1.0 - r * rowh
        w = colw - 0.5
        hh = 0.42
        ha = 0.24 * len(attrs) + 0.1
        ho = 0.24 * len(ops) + 0.1
        y = top - hh - ha - ho
        ax.add_patch(plt.Rectangle((x, y), w, hh + ha + ho, fc="white", ec=EDGE["api"], lw=1.3, zorder=2))
        ax.add_patch(plt.Rectangle((x, top - hh), w, hh, fc=FILL["api"], ec=EDGE["api"], lw=1.3, zorder=2))
        ax.text(x + w / 2, top - hh / 2, n, ha="center", va="center", fontsize=9.5, fontweight="bold", color=INK, zorder=3)
        ax.plot([x, x + w], [top - hh - ha] * 2, color=EDGE["api"], lw=1.0, zorder=3)
        for i, a in enumerate(attrs):
            ax.text(x + 0.1, top - hh - 0.17 - i * 0.24, a, fontsize=7.4, color=INK, va="center", zorder=3)
        for i, o in enumerate(ops):
            ax.text(x + 0.1, top - hh - ha - 0.17 - i * 0.24, o, fontsize=7.4, color=INK, va="center", zorder=3)
        pos[n] = (x, y, w, hh + ha + ho)
    drawn = set()
    for n, cl in classes.items():
        for fk in cl.__table__.foreign_keys:
            target = by_table.get(fk.column.table.name)
            t = target.__name__ if target is not None else None
            if t not in pos or t == n or (n, t) in drawn or (t, n) in drawn:
                continue
            drawn.add((n, t))
            pa, pb = center(pos[n]), center(pos[t])
            arrow(ax, pa, pb, None, color="#7b8794", lw=0.9, style="-", rad=0.05)
            for bx_, q, tag in ((pos[n], pb, "*"), (pos[t], pa, "1")):
                tx, ty = edge_point(bx_, q)
                ax.text(tx, ty, tag, fontsize=8.5, color="#c0392b",
                        fontweight="bold", ha="center", va="center", zorder=5,
                        bbox=dict(boxstyle="circle,pad=0.08", fc="white", ec="none"))
    save(fig, "class_diagram")


if __name__ == "__main__":
    for f in (architecture, deployment, dfd0, dfd1, seq_detection, seq_report, seq_edge, state_case, state_alert,
              activity_vision, components, erd, class_diagram):
        f()
