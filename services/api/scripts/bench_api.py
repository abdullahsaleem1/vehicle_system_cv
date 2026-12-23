"""API load test (NFR-03 / NFR-04): N concurrent simulated users for a fixed duration.

Each virtual user loops over a realistic mix of dashboard and citizen calls. Results
(throughput, p50/p95/p99 latency, error rate per concurrency level) are written to
docs/report/results/api_load.json.

Run against an instance started with a high rate limit, e.g.:
    $env:IVVSP_RATE_LIMIT_PER_MINUTE="1000000"
    yolo_env\\Scripts\\python.exe -m uvicorn ivvsp.main:app --app-dir services/api --port 8081
    yolo_env\\Scripts\\python.exe services\\api\\scripts\\bench_api.py --base http://127.0.0.1:8081 --levels 1 50 100 200 500
"""
from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing as mp
import platform
import random
import statistics
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[3]
CREDS = REPO / "services" / "api" / "seed_credentials.local.md"


def password_for(email: str) -> str:
    for line in CREDS.read_text(encoding="utf-8").splitlines():
        if email in line:
            cells = [c.strip().strip("`") for c in line.split("|") if c.strip()]
            return cells[cells.index(email) + 1]
    raise SystemExit(f"{email} not in {CREDS}")


ADMIN_CALLS = ["/api/v1/stats/overview", "/api/v1/alerts?page_size=25", "/api/v1/detections?page_size=25",
               "/api/v1/detections?plate=LE&page_size=25", "/api/v1/alerts/counts", "/api/v1/cameras"]
CITIZEN_CALLS = ["/api/v1/citizen/vehicle-status/LEA1856", "/api/v1/citizen/advisories",
                 "/api/v1/notifications/unread-count", "/api/v1/citizen/safety-summary"]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


async def _users(base: str, first: int, count: int, seconds: float, admin_tok: str, cit_tok: str,
                 think: float) -> dict:
    """Run ``count`` virtual users (ids first..first+count-1) and return raw samples."""
    lat: list[float] = []
    server: list[float] = []
    status: dict[str, int] = {}
    by_path: dict[str, list[float]] = {}
    limits = httpx.Limits(max_connections=count + 10, max_keepalive_connections=count + 10)
    async with httpx.AsyncClient(base_url=base, timeout=30, limits=limits) as client:
        stop = time.perf_counter() + seconds

        async def user(i: int) -> None:
            citizen = i % 2 == 1                       # half the users are citizens, half are staff
            calls = CITIZEN_CALLS if citizen else ADMIN_CALLS
            headers = {"Authorization": f"Bearer {cit_tok if citizen else admin_tok}"}
            k = i
            if think:                                  # users don't all start on the same millisecond
                await asyncio.sleep(random.random() * think)
            while time.perf_counter() < stop:
                path = calls[k % len(calls)]
                k += 1
                t0 = time.perf_counter()
                try:
                    r = await client.get(path, headers=headers)
                    code = str(r.status_code)
                    if "x-response-time-ms" in r.headers:
                        server.append(float(r.headers["x-response-time-ms"]))
                except httpx.HTTPError as exc:
                    code = type(exc).__name__
                ms = (time.perf_counter() - t0) * 1000
                lat.append(ms)
                by_path.setdefault(path.split("?")[0], []).append(ms)
                status[code] = status.get(code, 0) + 1
                if think:                      # a person reading the screen before the next click
                    await asyncio.sleep(think * (0.5 + random.random()))

        await asyncio.gather(*(user(first + i) for i in range(count)))
    return {"lat": lat, "server": server, "status": status, "by_path": by_path}


def _proc(args: tuple) -> dict:
    return asyncio.run(_users(*args))


def run_level(base: str, users: int, seconds: float, admin_tok: str, cit_tok: str, think: float,
              procs: int) -> dict:
    """Split the users over ``procs`` client processes so the load generator is not the bottleneck."""
    procs = max(1, min(procs, users))
    share = [users // procs + (1 if i < users % procs else 0) for i in range(procs)]
    firsts = [sum(share[:i]) for i in range(procs)]
    jobs = [(base, firsts[i], share[i], seconds, admin_tok, cit_tok, think) for i in range(procs)]
    t_start = time.perf_counter()
    if procs == 1:
        parts = [_proc(jobs[0])]
    else:
        with mp.Pool(procs) as pool:
            parts = pool.map(_proc, jobs)
    elapsed = time.perf_counter() - t_start
    lat = [x for p in parts for x in p["lat"]]
    server = [x for p in parts for x in p["server"]]
    status: dict[str, int] = {}
    by_path: dict[str, list[float]] = {}
    for p in parts:
        for k, v in p["status"].items():
            status[k] = status.get(k, 0) + v
        for k, v in p["by_path"].items():
            by_path.setdefault(k, []).extend(v)
    ok = status.get("200", 0)
    return {
        "concurrent_users": users, "think_time_s": think, "client_processes": procs,
        "duration_s": round(elapsed, 1), "requests": len(lat), "throughput_rps": round(len(lat) / elapsed, 1),
        "p50_ms": round(pct(lat, 50), 1), "p95_ms": round(pct(lat, 95), 1), "p99_ms": round(pct(lat, 99), 1),
        "mean_ms": round(statistics.fmean(lat), 1) if lat else 0,
        "server_p50_ms": round(pct(server, 50), 1), "server_p95_ms": round(pct(server, 95), 1),
        "error_rate_pct": round(100 * (len(lat) - ok) / max(1, len(lat)), 2), "status_counts": status,
        "per_endpoint_p95_ms": {p: round(pct(v, 95), 1) for p, v in sorted(by_path.items())},
    }


def run(args) -> None:
    with httpx.Client(base_url=args.base, timeout=30) as c:
        tok = lambda email: c.post("/api/v1/auth/login", json={"email": email, "password": password_for(email)})  # noqa: E731
        admin = tok("superadmin@ivvsp.example.com").json()["access_token"]
        cit = tok("citizen@ivvsp.example.com").json()["access_token"]
    results = []
    for n in args.levels:
        r = run_level(args.base, n, args.seconds, admin, cit, args.think, args.procs)
        print(json.dumps({k: v for k, v in r.items() if k not in ("per_endpoint_p95_ms", "status_counts")}))
        results.append(r)
        time.sleep(2)
    out = REPO / "docs" / "report" / "results" / f"api_load_{args.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "machine": {"cpu": platform.processor(), "os": platform.platform(), "python": platform.python_version()},
        "server": f"{args.workers} uvicorn process(es); PostgreSQL 17 and the load generator on the same machine",
        "seconds_per_level": args.seconds, "levels": results}, indent=2), encoding="utf-8")
    print("wrote", out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8081")
    ap.add_argument("--levels", type=int, nargs="+", default=[1, 50, 100, 200, 500])
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--think", type=float, default=0.0, help="Mean pause between a user's requests (s)")
    ap.add_argument("--workers", type=int, default=1, help="Server processes (recorded in the results)")
    ap.add_argument("--tag", default="run", help="Result file suffix")
    ap.add_argument("--procs", type=int, default=4, help="Load-generator processes")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
