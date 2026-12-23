"""Make the first super admin of a new server. The account sets up two-factor sign-in when it first signs in.

    python scripts/create_admin.py --email you@example.com --name "Your Name"

Asks for the password, or reads it from IVVSP_ADMIN_PASSWORD.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from ivvsp import audit  # noqa: E402
from ivvsp.db import SessionLocal  # noqa: E402
from ivvsp.models import Role, User  # noqa: E402
from ivvsp.schemas import AdminCreate  # noqa: E402
from ivvsp.security import hash_password  # noqa: E402


def create(db, email: str, name: str, password: str) -> User:
    if db.scalar(select(User.id).where(User.role == Role.SUPER_ADMIN)):
        raise SystemExit("There is a super admin already. Add more people under Users in the console.")
    form = AdminCreate(name=name, email=email, password=password, role=Role.SUPER_ADMIN)
    if db.scalar(select(User.id).where(func.lower(User.email) == form.email.lower())):
        raise SystemExit("This email has an account already.")
    user = User(name=form.name, email=form.email.lower(), password_hash=hash_password(form.password), role=Role.SUPER_ADMIN,
                is_verified=True)
    db.add(user)
    db.flush()
    audit.record(db, "user.created", resource_type="user", resource_id=user.id, actor_role="system",
                 details={"role": "super_admin", "by": "create_admin.py"})
    db.commit()
    return user


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True)
    args = ap.parse_args()
    password = os.environ.get("IVVSP_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    try:
        with SessionLocal() as db:
            user = create(db, args.email, args.name, password)
            print(f"Created {user.email}. Sign in to the console to finish.")
    except ValidationError as exc:
        print("; ".join(f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors()))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
