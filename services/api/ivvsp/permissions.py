"""What each staff role may do. The defaults below can be edited in the console (stored in ``system_settings``)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .models import Role, SystemSetting

SETTING_KEY = "role_permissions"

PERMISSIONS: dict[str, str] = {
    "live.view": "See live video, cameras and detections",
    "vehicles.search": "Search for a vehicle and follow its path",
    "plates.correct": "Correct a misread plate",
    "alerts.view": "See alerts",
    "alerts.act": "Acknowledge, escalate and close alerts",
    "gatelog.view": "See the gate log and vehicles inside",
    "gatelog.record": "Add an entry or exit by hand",
    "passes.view": "See visitor passes",
    "passes.manage": "Create and cancel visitor passes",
    "residents.manage": "Approve residents and verify their vehicles",
    "reports.view": "See citizen reports and complaints",
    "reports.review": "Decide on citizen reports and complaints",
    "watchlist.view": "See the watchlist",
    "watchlist.manage": "Add and remove watchlist plates",
    "cases.view": "See cases, and add notes and evidence",
    "cases.manage": "Open, assign and close cases",
    "advisories.manage": "Publish public advisories",
    "stats.view": "See dashboards and statistics",
    "audit.view": "Read the audit log",
    "users.view": "See staff accounts",
    "users.manage": "Create and change staff accounts",
    "sites.manage": "Change zones, gates, cameras and device keys",
    "privacy.manage": "Change retention, run purges and export citizens",
    "system.health": "See system health",
    "webhooks.manage": "Send events to other systems (webhooks)",
    "contacts.manage": "Answer demo and data deletion requests",
    "roles.manage": "Change what each role may do",
}

_SUPERVISOR = {"live.view", "vehicles.search", "plates.correct", "alerts.view", "alerts.act", "gatelog.view", "gatelog.record",
               "passes.view", "passes.manage", "residents.manage", "reports.view", "reports.review", "watchlist.view",
               "watchlist.manage", "cases.view", "cases.manage", "advisories.manage", "stats.view", "audit.view",
               "users.view"}

DEFAULTS: dict[Role, set[str]] = {
    Role.SUPER_ADMIN: set(PERMISSIONS),
    Role.SOCIETY_ADMIN: _SUPERVISOR | {"users.manage", "sites.manage"},
    Role.ZONE_ADMIN: set(_SUPERVISOR),
    Role.OPERATOR: {"live.view", "vehicles.search", "plates.correct", "alerts.view", "alerts.act", "gatelog.view", "watchlist.view",
                    "stats.view"},
    Role.GUARD: {"gatelog.view", "gatelog.record", "passes.view", "passes.manage"},
    Role.OFFICER: {"live.view", "vehicles.search", "alerts.view", "alerts.act", "reports.view", "reports.review",
                   "watchlist.view", "cases.view", "stats.view"},
    Role.AUDITOR: {"audit.view", "reports.view", "gatelog.view", "stats.view"},
}

# The platform owner keeps these, so that nobody can lock everyone out
LOCKED: dict[Role, set[str]] = {Role.SUPER_ADMIN: {"roles.manage", "users.view", "users.manage", "sites.manage"}}
# System-wide powers: they reach beyond one society, so only the platform owner can have them
OWNER_ONLY = {"roles.manage", "privacy.manage", "system.health", "webhooks.manage", "contacts.manage"}


def role_permissions(db: Session, role: Role) -> frozenset[str]:
    if role == Role.CITIZEN:
        return frozenset()
    row = db.get(SystemSetting, SETTING_KEY)
    stored = (row.value if row else {}).get(role.value)
    perms = DEFAULTS[role] if stored is None else set(stored) & set(PERMISSIONS)
    if role != Role.SUPER_ADMIN:
        perms = perms - OWNER_ONLY
    return frozenset(perms | LOCKED.get(role, set()))
