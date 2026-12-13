"""Regression tests for the static-camera check's motion metric.

These pin down the fix for the false "camera_motion_suspected" alarm: the check
must distinguish a camera that *pans* (every background corner moves the same
way) from a busy *static* scene (many corners move, but incoherently — traffic,
pedestrians, trees, focus breathing).

The earlier metric took the MEDIAN MAGNITUDE of every tracked corner's
displacement. That is not a camera-motion measure: any scene with independently
moving content pushes the median magnitude up with no camera motion at all. The
fix measures the **coherent global translation** recovered from the flow field and
requires BOTH a large translation AND high flow coherence before flagging.

    .\\yolo_env\\Scripts\\python.exe model2_behavior\\tests\\test_motion_metric.py

No GPU, no footage, no network.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from model2_behavior.src.motion_check import MotionCheckConfig, build_motion_checker  # noqa: E402

W, H = 320, 180

#: The checker discards flow vectors longer than 5% of the work width as tracking
#: failures, so a synthetic pan must be sampled with steps that stay under that
#: (0.05 * 320 = 16 px) or it is correctly rejected as a bad correspondence.
PAN_STEP = 9


def _scene(seed: int = 1) -> np.ndarray:
    """A textured static background (3-channel BGR), so corners exist."""
    rng = np.random.default_rng(seed)
    gray = rng.integers(30, 220, size=(H, W), dtype=np.uint8)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def _moving_blob(scene: np.ndarray, x: int, y: int) -> np.ndarray:
    """Add a high-contrast rectangle (a 'vehicle') at a location."""
    frame = scene.copy()
    cv2.rectangle(frame, (x, y), (x + 40, y + 26), 255, -1)
    cv2.rectangle(frame, (x, y), (x + 40, y + 26), 0, 2)
    return frame


def _pan(scene: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """Translate the whole scene: this is what a moving camera produces."""
    matrix = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(scene, matrix, (W, H), borderMode=cv2.BORDER_REFLECT)


def test_static_scene_is_not_flagged():
    """A still scene with a vehicle driving through must stay quiet."""
    checker = build_motion_checker({"enabled": True, "check_every_n_frames": 1, "min_tracked_corners": 12})
    scene = _scene()
    checker.observe(scene, 0)
    for i in range(1, 30):
        # Two vehicles crossing at different speeds, plus a third entering.
        frame = _moving_blob(scene, 10 + i * 7, 40 + (i % 5))
        frame = _moving_blob(frame, 260 - i * 6, 120 - (i % 4))
        checker.observe(frame, i)
    result = checker.finalize()
    assert result.checked
    assert not result.camera_motion_suspected, (
        f"static scene wrongly flagged (shift={result.max_shift_fraction:.4f}); "
        "median absolute displacement is not a camera-motion metric"
    )


def test_panning_camera_is_flagged():
    """A genuinely panning camera must still be caught."""
    checker = build_motion_checker({"enabled": True, "check_every_n_frames": 1, "min_tracked_corners": 12})
    scene = _scene()
    checker.observe(scene, 0)
    # Step the pan in <= PAN_STEP increments so each frame's flow stays inside the
    # outlier filter: a real camera moves continuously, it does not teleport.
    for i in range(1, 30):
        checker.observe(_pan(scene, min(i * PAN_STEP, W // 3), min(i * 2, H // 4)), i)
    result = checker.finalize()
    assert result.camera_motion_suspected, "a real pan must be flagged"
    assert result.first_suspected_frame is not None


def test_small_subpixel_jitter_is_not_flagged():
    """Focus breathing / compression wobble of a static camera is not a pan."""
    checker = build_motion_checker({"enabled": True, "check_every_n_frames": 1, "min_tracked_corners": 12})
    scene = _scene()
    checker.observe(scene, 0)
    for i in range(1, 30):
        frame = _moving_blob(scene, 20 + (i * 3), 60)
        frame = _pan(frame, (i % 3) - 1, ((i + 1) % 3) - 1)  # +/- 1 px
        checker.observe(frame, i)
    result = checker.finalize()
    assert not result.camera_motion_suspected, "1px jitter must not flag a camera as moving"


def test_coherence_field_is_reported():
    """The result must expose why it decided, so a flag is auditable."""
    checker = build_motion_checker({"enabled": True, "check_every_n_frames": 1, "min_tracked_corners": 12})
    checker.observe(_scene(), 0)
    checker.observe(_pan(_scene(), 12, 0), 1)
    payload = checker.finalize().to_dict()
    assert "coherence_threshold" in payload
    assert "max_coherence" in payload
    assert payload["detector"] == "translation+coherence"


def test_disabled_check_never_flags():
    checker = build_motion_checker({"enabled": False})
    scene = _scene()
    checker.observe(scene, 0)
    for i in range(1, 20):
        checker.observe(_pan(scene, min(i * 12, W // 3), 0), i)
    result = checker.finalize()
    assert result.checked is False
    assert result.camera_motion_suspected is False


def test_config_rejects_unknown_keys_and_bad_ranges():
    for bad in ({"nonsense": 1}, {"coherence_threshold": 1.5}, {"coherence_threshold": 0.0}):
        try:
            MotionCheckConfig.from_mapping(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad}")


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failures = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"  FAIL  {fn.__name__}: {exc}")
    print(f"\n{len(tests) - failures}/{len(tests)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
