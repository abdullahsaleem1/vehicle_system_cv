"""Write deploy/.env with fresh secrets. Run once per server; needs only Python 3.

    python deploy/setup.py                                        demo on this computer, https://console.localhost
    python deploy/setup.py --domain ivvsp.example.com --email you@example.com --smtp-host smtp.gmail.com
                           --smtp-user you@gmail.com --smtp-from you@gmail.com       a real server
"""
from __future__ import annotations

import argparse
import base64
import getpass
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def settings(domain: str, tls: str, demo: bool, smtp: dict[str, str]) -> dict[str, str]:
    password = secrets.token_hex(24)               # hex: it also goes into an address, where / and @ have a meaning
    return {
        "DOMAIN": domain,
        "TLS": tls,
        "DB_PASSWORD": password,
        "IVVSP_ENVIRONMENT": "development" if demo else "production",
        "IVVSP_DATABASE_URL": f"postgresql+psycopg://ivvsp:{password}@db:5432/ivvsp",
        "IVVSP_JWT_SECRET": secrets.token_urlsafe(48),
        "IVVSP_PII_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
        "IVVSP_INGEST_TOKEN": secrets.token_urlsafe(32),
        "IVVSP_CORS_ORIGINS": ",".join(f"https://{n}{domain}" for n in ("", "app.", "console.")),
        "IVVSP_WORKERS": "2",
        "IVVSP_OTP_DEV_MODE": "true" if demo else "false",      # true: sign-in codes are shown on the page
        **{f"IVVSP_SMTP_{k}": v for k, v in smtp.items() if v},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Write deploy/.env")
    ap.add_argument("--domain", default="localhost", help="the site's name; app., console. and api. are put before it")
    ap.add_argument("--email", help="for the certificate; Let's Encrypt writes to it when there is a problem")
    ap.add_argument("--smtp-host")
    ap.add_argument("--smtp-port", default="587")
    ap.add_argument("--smtp-user", default="")
    ap.add_argument("--smtp-from", default="")
    ap.add_argument("--private", action="store_true", help="a name that is not on the internet: use our own certificate")
    ap.add_argument("--file", type=Path, default=HERE / ".env")
    args = ap.parse_args()
    if args.file.exists():
        print(f"{args.file} already exists. It was left as it is: a new key would make stored personal data unreadable.")
        return 1
    demo = args.domain == "localhost" or args.smtp_host is None
    if args.domain != "localhost" and not args.private:
        if not args.email or not args.smtp_host:
            ap.error("a real server needs --email and --smtp-host (or --private for a demo on your own network)")
    smtp = {}
    if args.smtp_host:
        smtp = {"HOST": args.smtp_host, "PORT": args.smtp_port, "USER": args.smtp_user, "FROM": args.smtp_from or args.smtp_user,
                "PASSWORD": getpass.getpass("SMTP password: ") if args.smtp_user else "",
                "SSL": "true" if args.smtp_port == "465" else ""}
    tls = "internal" if args.domain == "localhost" or args.private else args.email
    text = "# Secrets of this server. Keep a copy somewhere safe: without IVVSP_PII_KEY the backups cannot be read.\n"
    text += "".join(f"{k}='{v}'\n" for k, v in settings(args.domain, tls, demo, smtp).items())
    fd = os.open(args.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    (HERE / "cameras").mkdir(exist_ok=True)
    print(f"Wrote {args.file} for {args.domain}" + (" (demo: codes are shown on the page, not emailed)" if demo else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
