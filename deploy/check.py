"""Look at a running server from outside: every site, HTTPS, the headers and, with --new-admin, a first sign-in.

    python deploy/check.py [--new-admin]       --new-admin only on an empty server: it makes check@example.com and leaves it
"""
from __future__ import annotations

import argparse
import json
import secrets
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def env(name: str) -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip("'\"")
    raise SystemExit(f"{name} is not in deploy/.env")


def compose(*args: str, **extra) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", "-f", str(HERE / "compose.yaml"), *args], text=True, capture_output=True, **extra)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-admin", action="store_true")
    args = ap.parse_args()
    domain, tls = env("DOMAIN"), ssl.create_default_context()
    if env("TLS") == "internal":
        # our own certificate: trust exactly the root that this server made, so a wrong certificate still fails
        root = compose("exec", "-T", "web", "cat", "/data/caddy/pki/authorities/local/root.crt").stdout
        tls = ssl.create_default_context(cadata=root)
        tls.verify_flags &= ~ssl.VERIFY_X509_STRICT
    if domain == "localhost":                      # browsers know that app.localhost is this computer; Python may not
        real = socket.getaddrinfo
        socket.getaddrinfo = lambda host, *a, **k: real("127.0.0.1" if str(host).endswith("localhost") else host, *a, **k)
    web = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls))
    bad = 0

    def look(what: str, ok: bool, detail: object = "") -> None:
        nonlocal bad
        bad += not ok
        print("ok  " if ok else "FAIL", what, detail if not ok else "")

    def get(url: str, data: dict | None = None):
        body = json.dumps(data).encode() if data is not None else None
        try:
            return web.open(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=20)
        except urllib.error.HTTPError as exc:
            return exc

    for name, path in (("", "/"), ("", "/ur/"), ("app.", "/register"), ("console.", "/login")):
        r = get(f"https://{name}{domain}{path}")
        look(f"{name}{domain}{path} answers", r.status == 200 and b"<html" in r.read(2000).lower(), r.status)
        look(f"{name}{domain} may not be framed", "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", ""))
    r = get(f"http://{domain}/")
    look("http goes to https", r.url.startswith("https://"), r.url)
    api = f"https://api.{domain}"
    look("the API answers", json.load(get(f"{api}/api/v1/system/ping")).get("ok") is True)
    look("the API asks for a sign-in", get(f"{api}/api/v1/cameras").status == 401)
    look("a camera picture needs a signed link", get(f"{api}/live/8091/stream.mjpg").status in (403, 502, 503))
    look("the database port is closed", socket.socket().connect_ex(("127.0.0.1", 5432)) != 0 or not compose("port", "db", "5432").stdout)
    if args.new_admin:
        password = "A1" + secrets.token_urlsafe(12)
        made = compose("exec", "-T", "-e", f"IVVSP_ADMIN_PASSWORD={password}", "api", "python", "scripts/create_admin.py",
                       "--email", "check@example.com", "--name", "Check")
        look("create the first admin", made.returncode == 0, made.stdout + made.stderr)
        r = json.load(get(f"{api}/api/v1/auth/login", {"email": "check@example.com", "password": password}))
        look("the admin signs in and is asked for a second factor", r.get("mfa_required") is True, r)
    print("all good" if not bad else f"{bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
