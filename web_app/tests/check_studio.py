"""Standalone checks for the unified web studio (Model 1 + Model 2 wiring).

These live in ``web_app/tests/`` rather than ``model2_behavior/tests/`` on
purpose: ``pytest.ini`` scopes collection to Model 2's suite (Model 1 ships no
pytest suite — its checks are ``plate_detection/mock_test_*.py`` scripts), and
this file must not change that contract. Run these directly:

    .\\yolo_env\\Scripts\\python.exe web_app\\tests\\check_studio.py

No GPU, no footage, no network, no model weights are required.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web_app.behavior_bridge as bridge  # noqa: E402


def test_safe_filename_accepts_video():
    # The extension is normalised to lowercase; the stem keeps its alphabet.
    assert bridge.safe_filename("clip.mp4") == "clip.mp4"
    assert bridge.safe_filename("my clip (1).MOV") == "my_clip_1_.mov"


def test_safe_filename_strips_traversal_and_hidden():
    # Directory components collapse to a bare name.
    assert bridge.safe_filename("../../etc/passwd.mp4") == "passwd.mp4"
    assert bridge.safe_filename("..\\..\\evil.mp4") == "evil.mp4"
    # Leading dots cannot create a hidden file.
    assert not bridge.safe_filename(".hidden.mp4").startswith(".")


def test_safe_filename_rejects_non_video():
    for bad in ("payload.exe", "notes.txt", "image.png", "archive.zip"):
        try:
            bridge.safe_filename(bad)
        except bridge.SourceError:
            continue
        raise AssertionError(f"expected SourceError for {bad!r}")


def test_resolve_source_rejects_escape_and_unknown():
    for bad in ("../secrets.mp4", "/etc/passwd", "does_not_exist.mp4", "C:\\Windows\\system32\\x.mp4"):
        try:
            bridge.resolve_source(bad)
        except bridge.SourceError:
            continue
        raise AssertionError(f"expected SourceError for {bad!r}")


def test_resolve_source_finds_real_sample():
    clips = bridge.list_clips(bridge.SAMPLES_DIR)
    if not clips:
        return  # no footage present in this checkout; the guard above still ran
    resolved = bridge.resolve_source(clips[0]["name"])
    assert resolved.is_file()
    assert bridge._inside(resolved, bridge.SAMPLES_DIR)


def test_probe_capabilities_shape_and_no_heavy_import():
    caps = bridge.probe_capabilities()
    for key in ("config_exists", "lanes", "lane_names", "full_available",
                "full_blocked_reason", "weights", "samples"):
        assert key in caps, f"missing capability key {key}"
    # Must not pull torch/ultralytics just to answer a YAML question.
    assert "ultralytics" not in sys.modules, "capability probe imported ultralytics"
    if not caps["lane_names"]:
        assert caps["full_available"] is False
        assert caps["full_blocked_reason"], "blocked full mode must explain why"


def test_run_artifact_rejects_traversal():
    for bad_name, bad_art in (("../x", "events.json"), ("run", "../../etc/passwd")):
        try:
            bridge.SESSION.run_artifact(bad_name, bad_art)
        except bridge.SourceError:
            continue
        raise AssertionError(f"expected SourceError for {bad_name}/{bad_art}")


def test_save_upload_validates_type_and_empty():
    # Empty bodies and non-video types are refused before anything is written.
    for filename, data in (("clip.mp4", b""), ("bad.exe", b"data")):
        try:
            bridge.save_upload(filename, data)
        except bridge.SourceError:
            continue
        raise AssertionError(f"expected SourceError for {filename!r} size={len(data)}")


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failures = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001 - report, don't abort the batch
            failures += 1
            print(f"  FAIL  {fn.__name__}: {exc}")
    total = len(tests)
    print(f"\n{total - failures}/{total} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
