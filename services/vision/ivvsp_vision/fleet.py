"""Run one camera program per line of a file, and start it again when it stops (a camera that was switched off, a
network cable). Used by deploy/compose.yaml.

    python -m ivvsp_vision.fleet cameras.txt [--first-port 8091]

Each line is a device key from the dashboard (Zones & Devices > Cameras > Device keys), which already says which camera
it is for. After it may come options for that camera, for example a video file instead of its stream:

    ivd_3kf...                                      # Gate 1 entry
    ivd_9sd...  --source /cameras/gate2.mp4 --loop --realtime
"""
from __future__ import annotations

import argparse
import logging
import os
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("ivvsp.vision.fleet")
MAX_CAMERAS = 9                # the web server passes the live view of ports 8091 to 8099 on
WAIT = (5, 15, 30, 60)         # seconds before the next start, growing while the program keeps stopping early


@dataclass
class Program:
    key: str
    options: list[str]
    port: int
    process: subprocess.Popen | None = None
    started: float = 0.0
    stops: int = 0
    next_start: float = 0.0

    def command(self) -> list[str]:
        return [sys.executable, "-m", "ivvsp_vision.edge", "--preview-port", str(self.port), *self.options]


def read_file(path: Path, first_port: int = 8091) -> list[Program]:
    programs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        words = shlex.split(line, comments=True)
        if words:
            programs.append(Program(words[0], words[1:], first_port + len(programs)))
    if not programs:
        raise SystemExit(f"{path} has no camera in it. Add one device key per line.")
    if len(programs) > MAX_CAMERAS:
        raise SystemExit(f"{path} has {len(programs)} cameras; one server runs at most {MAX_CAMERAS}.")
    if len({p.key for p in programs}) < len(programs) and not all("--camera-name" in p.options or "--camera-id" in p.options for p in programs):
        raise SystemExit(f"{path} has the same key twice. Each camera needs its own.")
    return programs


def step(p: Program, now: float, start=subprocess.Popen) -> None:
    """Start the program when it is due, and notice when it has stopped."""
    if p.process is not None:
        code = p.process.poll()
        if code is None:
            return
        p.process = None
        p.stops = 1 if now - p.started > 600 else p.stops + 1
        wait = WAIT[min(p.stops, len(WAIT)) - 1]
        p.next_start = now + wait
        log.warning("camera program on port %s stopped (code %s); starting it again in %s s", p.port, code, wait)
    elif now >= p.next_start:
        p.started = now
        p.process = start(p.command(), env={**os.environ, "IVVSP_INGEST_TOKEN": p.key})
        log.info("camera program started, live view on port %s", p.port)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run every camera listed in a file")
    ap.add_argument("file", type=Path)
    ap.add_argument("--first-port", type=int, default=8091)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not args.file.is_file():
        raise SystemExit(f"{args.file} does not exist. Write one device key per line in it.")
    programs = read_file(args.file, args.first_port)
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    try:
        while not stop:
            for p in programs:
                step(p, time.monotonic())
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    running = [p.process for p in programs if p.process]
    for process in running:
        process.send_signal(signal.SIGINT)         # the program sends what it still holds, then ends
    for process in running:
        try:
            process.wait(timeout=40)
        except subprocess.TimeoutExpired:
            process.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
