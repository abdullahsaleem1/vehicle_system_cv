"""Bridge between the FastAPI web studio and the Model 2 behavior pipeline.

Model 2 ships its own deliberately minimal review tool
(``model2_behavior/scripts/serve_viewer.py``: stdlib HTTP server, one inline
page, loopback only). That tool stays exactly as it is — it is the offline,
dependency-free review path. This module is a *different* surface: it lets the
web studio start and stop a Model 2 run and watch it live next to Model 1's
plate pipeline, without duplicating any pipeline logic.

Everything here reuses Model 2's own classes:

* :class:`~model2_behavior.scripts.serve_viewer.ViewerState` — the shared run
  state (frames, stats, events).
* :class:`~model2_behavior.scripts.serve_viewer.ViewerRunner` — the frame loop
  that drives clock → detect → track → rules → draw and publishes each frame.
* :class:`~model2_behavior.src.pipeline.BehaviorPipeline` — the real pipeline.

Security posture
----------------
This module deliberately exposes **less** than the CLI viewer:

* Sources are restricted to two directories — the supervised sample directory
  (``model2_behavior/samples/``) and the studio upload directory
  (``web_app/uploads/behavior/``). A source is always a bare filename resolved
  inside one of those roots; absolute paths, ``..`` traversal, and URLs are
  rejected before any file is opened.
* Uploaded filenames are sanitised and forced to a known video extension.
* Run artifacts are confined to ``web_app/behavior_runs/``.

The server itself must still be bound to loopback: streamed frames may contain
licence plates and faces, and there is no authentication (same privacy posture
as the Model 2 viewer and the Model 1 studio).

FR-20 (pending supervisor sign-off).
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from model2_behavior.src.logging_setup import get_logger

logger = get_logger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent

#: Supervised sample footage. Git-ignored; never commit clips.
SAMPLES_DIR = ROOT_DIR / "model2_behavior" / "samples"

#: Studio uploads land here.
UPLOADS_DIR = ROOT_DIR / "web_app" / "uploads" / "behavior"

#: Per-run artifacts (events.json, effective_config.json, ...).
RUNS_DIR = ROOT_DIR / "web_app" / "behavior_runs"

#: The behavior config whose ``rois.lanes`` decide whether full mode is usable.
CONFIG_PATH = ROOT_DIR / "model2_behavior" / "configs" / "model2.yaml"

#: Accepted container extensions. Anything else is refused at upload time.
VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"}

#: Hard cap on a single uploaded clip (512 MB). A reviewer picking the wrong
#: file should fail fast rather than fill the disk.
MAX_UPLOAD_BYTES = 512 * 1024 * 1024

#: Filenames are reduced to this alphabet. Everything else becomes ``_``.
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

VALID_MODES = ("tracking-only", "full")


class SourceError(ValueError):
    """A source name or upload was rejected (bad name, missing file, escape)."""


class SessionBusyError(RuntimeError):
    """A run is already active and has not finished."""


# ---------------------------------------------------------------------------
# Pure helpers (no model imports — unit-testable without GPU, weights, footage)
# ---------------------------------------------------------------------------


def safe_filename(name: str) -> str:
    """Reduce an attacker-supplied filename to a safe bare name.

    Args:
        name: Raw filename (client-controlled).

    Returns:
        A bare filename with directory components stripped, hostile characters
        replaced, and leading dots removed so hidden files cannot be created.

    Raises:
        SourceError: If nothing usable remains or the extension is not a
            recognised video container.
    """
    base = Path(str(name).replace("\\", "/")).name.strip()
    base = SAFE_NAME_RE.sub("_", base).lstrip(".")
    if not base:
        raise SourceError("Empty filename after sanitisation.")
    suffix = Path(base).suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise SourceError(
            f"Unsupported file type '{suffix or base}'. "
            f"Accepted: {', '.join(sorted(VIDEO_SUFFIXES))}"
        )
    # Re-assemble without the extension so the sanitised stem cannot smuggle a
    # second extension past the check above.
    stem = SAFE_NAME_RE.sub("_", Path(base).stem).lstrip(".") or "clip"
    return f"{stem}{suffix}"


def _inside(path: Path, root: Path) -> bool:
    """Whether ``path`` resolves inside ``root`` (symlink/traversal safe)."""
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def resolve_source(name: str) -> Path:
    """Resolve a bare source filename inside an allowlisted directory.

    Args:
        name: A bare filename from the samples list or an upload.

    Returns:
        The resolved path.

    Raises:
        SourceError: If the name is not a bare filename, escapes the
            allowlisted roots, or does not exist.
    """
    base = Path(str(name).replace("\\", "/")).name
    if not base or base != str(name).strip():
        raise SourceError("Source must be a bare filename from the samples or uploads list.")
    for root in (SAMPLES_DIR, UPLOADS_DIR):
        candidate = root / base
        if candidate.is_file() and _inside(candidate, root):
            return candidate.resolve()
    raise SourceError(f"Unknown video source '{base}'. Upload it or pick a sample first.")


def save_upload(filename: str, data: bytes) -> Dict[str, Any]:
    """Persist an uploaded clip into the studio upload directory.

    Args:
        filename: Raw client filename.
        data: Full file body.

    Returns:
        ``{"name", "size_bytes", "path"}`` for the stored clip.

    Raises:
        SourceError: If the name or type is unacceptable, or the body is empty
            or larger than :data:`MAX_UPLOAD_BYTES`.
    """
    if not data:
        raise SourceError("Uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise SourceError(
            f"Upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit "
            f"({len(data) / (1024 * 1024):.1f} MB)."
        )
    name = safe_filename(filename)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOADS_DIR / name
    # Write through a temp name and rename, so a failed transfer can never be
    # mistaken for a complete clip by a concurrent run request.
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.write_bytes(data)
    temporary.replace(destination)
    logger.info("Stored uploaded clip %s (%.1f MB)", destination.name, len(data) / (1024 * 1024))
    return {
        "name": destination.name,
        "size_bytes": len(data),
        "size_mb": round(len(data) / (1024 * 1024), 1),
        "path": str(destination),
    }


def list_clips(directory: Path) -> List[Dict[str, Any]]:
    """List video clips in a directory, newest first.

    Args:
        directory: Directory to scan.

    Returns:
        One dict per clip: ``{"name", "size_bytes", "size_mb", "modified"}``.
    """
    if not directory.is_dir():
        return []
    clips: List[Dict[str, Any]] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
            continue
        stat = path.stat()
        clips.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size,
                "size_mb": round(stat.st_size / (1024 * 1024), 1),
                "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime(
                    "%Y-%m-%d %H:%M UTC"
                ),
            }
        )
    clips.sort(key=lambda clip: clip["size_bytes"], reverse=True)
    return clips


def probe_capabilities() -> Dict[str, Any]:
    """Report what the behavior config allows, without importing the pipeline.

    Reads ``configs/model2.yaml`` with PyYAML only, so the studio can tell a
    reviewer *before* they press Start that ``full`` mode needs authored lane
    geometry. Importing Model 2 here would pull in torch/ultralytics for what is
    a YAML question.

    Returns:
        ``{"config_path", "config_exists", "lanes", "lane_names",
        "reference_resolution", "full_available", "full_blocked_reason",
        "weights", "samples"}``.
    """
    import yaml  # local import: only the capability probe needs it

    caps: Dict[str, Any] = {
        "config_path": str(CONFIG_PATH),
        "config_exists": CONFIG_PATH.is_file(),
        "lanes": [],
        "lane_names": [],
        "reference_resolution": None,
        "full_available": False,
        "full_blocked_reason": "",
        "weights": None,
        "samples": list_clips(SAMPLES_DIR),
    }
    weights_path = ROOT_DIR / "model2_behavior" / "models" / "yolo11m.pt"
    caps["weights"] = {
        "path": str(weights_path),
        "exists": weights_path.is_file(),
        "size_mb": round(weights_path.stat().st_size / (1024 * 1024), 1)
        if weights_path.is_file()
        else None,
    }

    if not caps["config_exists"]:
        caps["full_blocked_reason"] = f"Config not found at {CONFIG_PATH}."
        return caps

    try:
        raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI, never swallowed
        caps["full_blocked_reason"] = f"Config could not be parsed: {exc}"
        return caps

    lanes = ((raw.get("rois") or {}).get("lanes")) or []
    caps["lanes"] = lanes
    caps["lane_names"] = [str(lane.get("name", f"lane_{i}")) for i, lane in enumerate(lanes)]
    caps["reference_resolution"] = (raw.get("rois") or {}).get("reference_resolution")

    if not lanes:
        caps["full_blocked_reason"] = (
            "No lane geometry authored (rois.lanes is empty). stopped_vehicle and "
            "wrong_way need at least one lane. Author it with "
            "python -m model2_behavior.scripts.define_camera_geometry --source <frame> "
            "or run tracking-only."
        )
    else:
        missing_direction = [name for name, lane in zip(caps["lane_names"], lanes) if not lane.get("direction")]
        if missing_direction:
            caps["full_blocked_reason"] = (
                "Lane(s) without a direction vector: "
                + ", ".join(missing_direction)
                + ". wrong_way needs lanes[].direction; stopped_vehicle can still run."
            )
        caps["full_available"] = True
    return caps


# ---------------------------------------------------------------------------
# Session manager
# ---------------------------------------------------------------------------

#: Cached ``ViewerRunner`` subclass (built on first use — see
#: :func:`_archive_runner_class`).
_ARCHIVE_RUNNER_CLS: Any = None


def _archive_runner_class() -> Any:
    """Build (once) a :class:`ViewerRunner` subclass that persists artifacts.

    The standalone viewer deliberately keeps everything in memory so a review
    session leaves nothing behind. The web studio advertises a **Run Archive**,
    so its runs must leave artifacts. This subclass adds exactly two things on
    top of Model 2's own frame loop, and changes nothing else:

    1. a per-event evidence snapshot JPEG in ``snapshots/`` (the event's
       ``evidence.snapshot_path`` is populated, matching the batch runner's
       contract), and
    2. nothing at stop time — that part lives in :func:`_run_and_finalize`.

    The class is built lazily so importing this module never pulls in
    torch/ultralytics; the studio must serve Model 1 even when Model 2's stack
    is unavailable.

    Returns:
        The subclass of ``ViewerRunner``.
    """
    global _ARCHIVE_RUNNER_CLS
    if _ARCHIVE_RUNNER_CLS is not None:
        return _ARCHIVE_RUNNER_CLS

    from model2_behavior.scripts.serve_viewer import ViewerRunner

    class _ArchiveRunner(ViewerRunner):  # type: ignore[misc,valid-type]
        """ViewerRunner that also writes run artifacts to the archive."""

        def _build_event(self, rule: Any, hit: Any, context: Any, active: List[Any]) -> Any:
            event = super()._build_event(rule, hit, context, active)
            self._write_snapshot(event)
            return event

        def _write_snapshot(self, event: Any) -> None:
            """Write the most recent annotated frame as this event's evidence.

            Note this is the *previous* frame's annotated JPEG (the current
            frame is published at the end of the loop iteration, after rules
            run), so a snapshot is up to one frame behind the event. That is a
            deliberate trade: capturing the exact frame would require forking
            Model 2's frame loop, and a one-frame offset (~40-130 ms) does not
            change what the evidence shows. The batch runner
            (``model2_behavior.scripts.run_pipeline``) remains the exact-frame
            path.
            """
            frame = self.state.latest_frame()
            if frame is None:
                return
            destination = self.pipeline.event_writer.snapshot_path_for(event)
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(frame)
                event.evidence.snapshot_path = str(destination)
            except OSError:
                logger.exception("Failed writing event snapshot to %s", destination)

    _ARCHIVE_RUNNER_CLS = _ArchiveRunner
    return _ArchiveRunner


def _run_and_finalize(runner: Any, state: Any, pipeline: Any) -> None:
    """Run the frame loop, then always persist the archive artifacts.

    Args:
        runner: The archive runner.
        state: Shared run state.
        pipeline: The prepared behavior pipeline.
    """
    try:
        runner.run()
    finally:
        try:
            _finalize_run(state, pipeline)
        except Exception:  # noqa: BLE001 - reported, never kills the thread
            logger.exception("Failed to finalize web run artifacts")


def _finalize_run(state: Any, pipeline: Any) -> None:
    """Write ``effective_config.json``, ``events.json``, and ``run_summary.json``.

    The batch runner (``BehaviorPipeline.run``) writes these itself. The web
    path drives its own frame loop, so the same artifacts are produced here
    from the same pipeline attributes — nothing is recomputed or invented.

    ``run_summary.json`` deliberately reports only what the live path actually
    measured. Per-frame time percentiles (p50/p95/max) and track-lifetime
    statistics belong to the batch runner and are **absent** rather than
    guessed; the ``note`` field says so.
    """
    events = state.events_snapshot()

    pipeline.config_snapshot_path.write_text(
        json.dumps(pipeline._snapshot, indent=2, default=str), encoding="utf-8"
    )

    # A valid contract file even when nothing fired: the evaluation harness and
    # the Run Archive both expect events.json to exist for every run.
    events_path = pipeline.event_writer.events_path
    if not events_path.is_file():
        events_path.write_text("[]", encoding="utf-8")

    counts: Dict[str, int] = {}
    for event in events:
        key = str(event.get("incident_type", "unknown"))
        counts[key] = counts.get(key, 0) + 1

    motion = pipeline.motion_checker.finalize().to_dict()
    summary = {
        "mode": state.mode,
        "source": state.source,
        "frames_processed": state.frame_index,
        "total_tracks": state.total_tracks,
        "events": len(events),
        "counts_by_type": counts,
        "clock_source": state.clock_source,
        "camera_motion": motion,
        "camera_motion_suspected": bool(motion.get("camera_motion_suspected", False)),
        "output_dir": str(pipeline.output_dir),
        "events_path": str(events_path),
        "note": (
            "Web-studio run. Frame-time percentiles (p50/p95/max) and "
            "track-lifetime statistics are reported by the batch runner "
            "(model2_behavior.scripts.run_pipeline), not by the live viewer "
            "path, and are therefore absent rather than estimated."
        ),
    }
    summary_path = pipeline.output_dir / "run_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    state.set_run_summary(summary)


class BehaviorSession:
    """Owns at most one live Model 2 run inside the web-app process.

    The pipeline runs in a daemon thread exactly as it does in the standalone
    viewer (same :class:`ViewerRunner`), publishing annotated frames and events
    into a :class:`ViewerState`. HTTP handlers only ever read snapshots.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: Any = None
        self._thread: Optional[threading.Thread] = None
        self._run_dir: Optional[Path] = None
        self._started_at: Optional[str] = None

    # -- inspection --------------------------------------------------------

    @property
    def state(self) -> Any:
        """The active :class:`ViewerState`, or None when idle."""
        return self._state

    def is_running(self) -> bool:
        """Whether a pipeline thread is currently processing frames."""
        return self._state is not None and self._state.status in ("starting", "running")

    def status(self) -> Dict[str, Any]:
        """Snapshot for ``/api/behavior/status``.

        Returns:
            ``{"active", "stats", "run_dir", "started_at"}``. ``stats`` is None
            before the first run.
        """
        with self._lock:
            state = self._state
            stats = state.snapshot() if state is not None else None
            return {
                "active": self.is_running(),
                "stats": stats,
                "run_dir": str(self._run_dir) if self._run_dir else None,
                "started_at": self._started_at,
            }

    def events(self) -> List[Dict[str, Any]]:
        """Events emitted so far by the active run, oldest first."""
        state = self._state
        return state.events_snapshot() if state is not None else []

    def frame(self) -> Optional[bytes]:
        """Most recent annotated JPEG, or None."""
        state = self._state
        return state.latest_frame() if state is not None else None

    def wait_for_frame(self, timeout: float) -> bool:
        """Block briefly for a new frame (MJPEG pacing)."""
        state = self._state
        return state.wait_for_frame(timeout) if state is not None else False

    def list_runs(self) -> List[Dict[str, Any]]:
        """Past runs in :data:`RUNS_DIR`, newest first.

        Returns:
            One dict per run folder: ``{"name", "mode", "source", "events",
            "event_counts", "has_events_file", "has_summary", "created"}``.
        """
        if not RUNS_DIR.is_dir():
            return []
        runs: List[Dict[str, Any]] = []
        for folder in sorted(RUNS_DIR.iterdir(), reverse=True):
            if not folder.is_dir():
                continue
            events_file = folder / "events.json"
            summary_file = folder / "run_summary.json"
            events: List[Dict[str, Any]] = []
            if events_file.is_file():
                try:
                    events = json.loads(events_file.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 - a corrupt file must not kill the list
                    events = []
            summary: Dict[str, Any] = {}
            if summary_file.is_file():
                try:
                    summary = json.loads(summary_file.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 - a corrupt file must not kill the list
                    summary = {}
            counts: Dict[str, int] = {}
            for event in events:
                key = str(event.get("incident_type", "unknown"))
                counts[key] = counts.get(key, 0) + 1
            runs.append(
                {
                    "name": folder.name,
                    "mode": summary.get("mode"),
                    "source": Path(summary["source"]).name if summary.get("source") else None,
                    "frames": summary.get("frames_processed"),
                    "events": len(events),
                    "event_counts": counts,
                    "camera_motion_suspected": summary.get("camera_motion_suspected"),
                    "camera_motion_checked": bool((summary.get("camera_motion") or {}).get("checked")),
                    "has_events_file": events_file.is_file(),
                    "has_summary": summary_file.is_file(),
                    "created": datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc).strftime(
                        "%Y-%m-%d %H:%M UTC"
                    ),
                }
            )
        return runs

    def run_artifact(self, run_name: str, artifact: str) -> Path:
        """Resolve a run artifact path, refusing traversal.

        Args:
            run_name: A folder name under :data:`RUNS_DIR`.
            artifact: A filename inside that folder.

        Returns:
            The resolved path.

        Raises:
            SourceError: If either component escapes :data:`RUNS_DIR`.
        """
        name = Path(str(run_name)).name
        file_name = Path(str(artifact)).name
        candidate = (RUNS_DIR / name / file_name).resolve()
        if not _inside(candidate, RUNS_DIR) or not candidate.is_file():
            raise SourceError(f"Artifact not found: {name}/{file_name}")
        return candidate

    # -- lifecycle ---------------------------------------------------------

    def start(
        self,
        source_name: str,
        mode: str = "tracking-only",
        loop: bool = False,
        fps: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Start a run in a background thread.

        An already-finished run is replaced. An *active* run is refused: two
        runs sharing one GPU would contend, and silently swapping the stream a
        reviewer is watching is worse than an explicit error.

        Args:
            source_name: Bare filename from samples or uploads.
            mode: ``tracking-only`` or ``full``.
            loop: Restart the clip when it ends.
            fps: Optional FPS override.

        Returns:
            The new run's status snapshot.

        Raises:
            SourceError: Bad source, or full mode without lane geometry.
            SessionBusyError: A run is currently processing frames.
        """
        if mode not in VALID_MODES:
            raise SourceError(f"Unknown mode '{mode}'. Use one of: {', '.join(VALID_MODES)}.")
        source = resolve_source(source_name)

        caps = probe_capabilities()
        if mode == "full" and not caps["full_available"]:
            raise SourceError(caps["full_blocked_reason"] or "Full mode is not available.")

        if self.is_running():
            raise SessionBusyError(
                "A behavior run is already active. Stop it before starting another."
            )

        # Heavy imports happen here, not at module import: the studio must boot
        # and serve Model 1 even if Model 2's stack is unavailable.
        from model2_behavior.scripts.serve_viewer import ViewerState
        from model2_behavior.src.config import load_config
        from model2_behavior.src.pipeline import BehaviorPipeline

        config = load_config(CONFIG_PATH, validate=(mode == "full"))

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_dir = RUNS_DIR / f"web_{timestamp}"
        run_dir.mkdir(parents=True, exist_ok=True)

        state = ViewerState(mode=mode, source=str(source))
        pipeline = BehaviorPipeline(
            config,
            run_dir,
            fps=fps,
            write_video=False,
            strict_rules=(mode == "full"),
            draw=True,
            tracking_only=(mode == "tracking-only"),
            warmup_frames=10,
        )
        runner = _archive_runner_class()(
            pipeline, state, str(source), fps_override=fps, loop=loop
        )

        thread = threading.Thread(
            target=_run_and_finalize, args=(runner, state, pipeline),
            name="web-behavior-pipeline", daemon=True,
        )
        with self._lock:
            self._state = state
            self._thread = thread
            self._run_dir = run_dir
            self._started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        thread.start()
        logger.info("Behavior run started (%s, %s) -> %s", mode, source.name, run_dir.name)
        return self.status()

    def stop(self, timeout: float = 5.0) -> Dict[str, Any]:
        """Stop the active run and wait for its thread to finish.

        Args:
            timeout: Seconds to join the pipeline thread.

        Returns:
            The final status snapshot.
        """
        state = self._state
        thread = self._thread
        if state is not None:
            state.request_stop()
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        return self.status()


#: Process-wide session. One run at a time is a deliberate product decision,
#: not a limitation: the GPU budget belongs to the run being reviewed.
SESSION = BehaviorSession()
