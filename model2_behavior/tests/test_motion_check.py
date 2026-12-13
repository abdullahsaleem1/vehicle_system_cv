"""Tests for the static-camera precondition check, on synthetic video only.

The check exists to catch footage shot with a moving camera, which silently
invalidates fixed lane geometry and every image-relative speed rule. These tests
build small synthetic frames with a known global shift and assert the check
notices exactly that, and stays quiet on a still scene.

A camera does not jump: it *pans*, moving the whole background a little each
frame. The synthetic pans below therefore step in increments small enough to stay
inside the checker's tracking-failure filter (flow beyond ~5% of the frame width
is discarded as a bad correspondence). The checker flags a pan only when the flow
field is both **coherent** (the background moves together) and **large enough**,
so these tests also cover the case that motivated the coherence gate: a busy
*static* scene whose independent motion must not be mistaken for a pan.

No real footage, no GPU, no network.

FR-20 (pending supervisor sign-off).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from model2_behavior.src.motion_check import (
    CameraMotionChecker,
    MotionCheckConfig,
    build_motion_checker,
)

#: The checker discards flow vectors longer than 5% of the work width as tracking
#: failures, so a synthetic pan is only measurable while the cumulative offset
#: stays under that. A 640 px work frame gives a 32 px window, wide enough for
#: several consecutive above-threshold samples.
PAN_W, PAN_H = 640, 480
PAN_MIN_DISTANCE = 12


def textured_frame(
    width: int = 320,
    height: int = 240,
    shift_x: int = 0,
    shift_y: int = 0,
    seed: int = 1234,
) -> np.ndarray:
    """Build a trackable BGR frame from a fixed structured texture, optionally moved.

    The texture is smoothed random noise: per-pixel noise has no structure at the
    coarse levels of an optical-flow pyramid, so tracking it is unreliable, while
    a periodic grid aliases under flow (a shift near the grid pitch maps every
    corner onto its neighbour). Smoothed noise gives each corner a unique,
    multi-scale match, so the measured translation reflects the true motion.

    The pattern is generated from ``seed`` so the SAME texture is reused for the
    shifted frame; translating a different random image would measure noise
    matching, not translation.

    Args:
        width: Frame width in pixels.
        height: Frame height in pixels.
        shift_x: Horizontal translation in pixels.
        shift_y: Vertical translation in pixels.
        seed: Texture seed. Keep it fixed across a reference/shifted pair.

    Returns:
        A ``(height, width, 3)`` uint8 BGR image.
    """
    import cv2

    generator = np.random.default_rng(seed)
    coarse = generator.integers(0, 256, size=(height // 16 + 2, width // 16 + 2), dtype=np.uint8)
    base = cv2.resize(coarse, (width, height), interpolation=cv2.INTER_LINEAR)
    base = cv2.GaussianBlur(base, (5, 5), 0)
    base = np.stack([base, base, base], axis=-1)
    if shift_x == 0 and shift_y == 0:
        return base
    # np.roll translates the texture; the wrapped edge is a thin strip that LK
    # simply fails to match, which the coherent mean tolerates.
    return np.roll(base, shift=(shift_y, shift_x), axis=(0, 1))


def pan_frames(
    checker: CameraMotionChecker,
    steps: int = 6,
    step_px: int = 12,
    width: int = 320,
    height: int = 240,
) -> None:
    """Feed a continuously panning scene to a checker.

    Each frame advances the scene by ``step_px`` from its position on the previous
    frame, which is what a real pan looks like. Stepping from the reference every
    time (as an earlier version of these tests did) produces a flow longer than the
    tracking-failure filter and is correctly discarded.

    Args:
        checker: The checker to feed, with the reference frame already observed.
        steps: Number of moving frames to feed. Must exceed
            ``min_suspected_samples`` for a verdict.
        step_px: Horizontal advance per frame, in pixels.
        width: Frame width.
        height: Frame height.
    """
    pan_from(checker, start=step_px, steps=steps, step_px=step_px, width=width, height=height)


def pan_from(
    checker: CameraMotionChecker,
    start: int,
    steps: int,
    step_px: int = 12,
    width: int = 320,
    height: int = 240,
) -> None:
    """Feed a pan that begins already offset, so every step exceeds the threshold.

    ``np.roll`` wraps the texture at the frame edge, and the checker discards flow
    longer than 5% of the width, so a pan can only be measured while the cumulative
    offset stays inside that filter. Starting the pan part-way in gives the checker
    a sustained, above-threshold signal without running past the filter.

    Args:
        checker: The checker to feed, with the reference frame already observed.
        start: Cumulative offset, in pixels, of the first moving frame.
        steps: Number of moving frames to feed.
        step_px: Horizontal advance per frame, in pixels.
        width: Frame width.
        height: Frame height.
    """
    for index in range(1, steps + 1):
        offset = start + step_px * (index - 1)
        checker.observe(textured_frame(width=width, height=height, shift_x=offset), index)


class TestConfig:
    """Config parsing and validation."""

    def test_defaults_are_usable(self) -> None:
        config = MotionCheckConfig()
        config.validate()
        assert config.enabled is True
        assert config.threshold > 0

    def test_unknown_key_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown static_camera_check key"):
            MotionCheckConfig.from_mapping({"threshhold": 0.02})

    def test_non_positive_threshold_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="threshold must be > 0"):
            MotionCheckConfig.from_mapping({"threshold": 0.0})

    def test_zero_cadence_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="check_every_n_frames"):
            MotionCheckConfig.from_mapping({"check_every_n_frames": 0})

    def test_too_small_work_width_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="work_width"):
            MotionCheckConfig.from_mapping({"work_width": 8})

    def test_coherence_threshold_out_of_range_is_rejected(self) -> None:
        for bad in (0.0, 1.5):
            with pytest.raises(ValueError, match="coherence_threshold"):
                MotionCheckConfig.from_mapping({"coherence_threshold": bad})

    def test_max_flow_fraction_out_of_range_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="max_flow_fraction"):
            MotionCheckConfig.from_mapping({"max_flow_fraction": 0.0})

    def test_from_mapping_round_trips(self) -> None:
        config = build_motion_checker({"threshold": 0.05, "check_every_n_frames": 1}).config
        assert config.threshold == 0.05
        assert config.check_every_n_frames == 1

    def test_build_with_no_mapping_uses_defaults(self) -> None:
        assert build_motion_checker(None).config.enabled is True


class TestStillScene:
    """A still camera must not be flagged."""

    def test_static_frames_are_not_flagged(self) -> None:
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        for index in range(5):
            checker.observe(textured_frame(), index)
        result = checker.finalize()
        assert result.checked is True
        assert result.camera_motion_suspected is False
        assert result.max_shift_fraction < 0.01

    def test_first_frame_becomes_reference_and_returns_no_sample(self) -> None:
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        assert checker.observe(textured_frame(), 0) is None

    def test_busy_static_scene_is_not_flagged(self) -> None:
        # The regression that motivated the coherence gate: independently moving
        # content on a still camera must not read as camera motion.
        import cv2

        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        checker.observe(textured_frame(), 0)
        for index in range(1, 20):
            frame = textured_frame()
            # Several high-contrast 'vehicles' crossing at different speeds.
            cv2.rectangle(frame, (10 + index * 6, 40), (60 + index * 6, 70), 255, -1)
            cv2.rectangle(frame, (260 - index * 5, 120), (300 - index * 5, 150), 0, -1)
            cv2.rectangle(frame, (150, 180 - index * 3), (190, 210 - index * 3), 255, -1)
            checker.observe(frame, index)
        result = checker.finalize()
        assert result.camera_motion_suspected is False, (
            "a still camera with passing traffic must not be flagged as moving"
        )

    def test_disabled_check_reports_not_checked(self) -> None:
        checker = CameraMotionChecker(MotionCheckConfig(enabled=False))
        for index in range(5):
            assert checker.observe(textured_frame(), index) is None
        result = checker.finalize()
        assert result.checked is False
        assert result.samples_taken == 0
        assert result.camera_motion_suspected is False


class TestMovingScene:
    """A panning camera must be flagged."""

    def test_continuous_pan_is_flagged(self) -> None:
        # A sustained pan. The work frame is 640 px wide, so the tracking-failure
        # filter tolerates offsets up to 32 px: several consecutive samples can
        # therefore be measured and exceed min_suspected_samples.
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1, min_distance=12))
        checker.observe(textured_frame(width=PAN_W, height=PAN_H), 0)
        pan_from(checker, start=10, steps=4, step_px=6, width=PAN_W, height=PAN_H)
        result = checker.finalize()
        assert result.camera_motion_suspected is True
        assert result.suspected_samples >= 3
        assert result.max_shift_fraction > 0.03
        assert result.max_coherence > 0.5
        assert result.first_suspected_frame is not None
        assert result.suspected_sample_fraction > 0.0

    def test_single_transient_zoom_does_not_invalidate_static_footage(self) -> None:
        # The regression behind the false alarm on otherwise-static footage: one
        # brief zoom or reframe must not mark the whole run as a moving camera.
        checker = CameraMotionChecker(
            MotionCheckConfig(check_every_n_frames=1, min_suspected_samples=3)
        )
        checker.observe(textured_frame(), 0)
        # A long stretch of stillness...
        for index in range(1, 8):
            checker.observe(textured_frame(shift_x=1), index)
        # ...then one anomalous frame...
        checker.observe(textured_frame(shift_x=14), 8)
        # ...then still again.
        for index in range(9, 16):
            checker.observe(textured_frame(shift_x=1), index)
        result = checker.finalize()
        assert result.suspected_samples == 1
        assert result.camera_motion_suspected is False
        assert result.first_suspected_frame == 8
        assert result.suspected_sample_fraction < 0.15

    def test_translation_tracks_the_reference_offset(self) -> None:
        # The checker measures against frame 0, so a steady pan shows a GROWING
        # offset. While that offset is inside the tracking-failure filter the
        # measured fraction must match it; beyond it the frame is skipped rather
        # than guessed.
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        checker.observe(textured_frame(), 0)
        for index in range(1, 5):
            # 4 px per frame: the cumulative offset stays under 5% of 320 px.
            sample = checker.observe(textured_frame(shift_x=4 * index), index)
            assert sample is not None
            assert sample.translation_fraction == pytest.approx(4 * index / 320, abs=0.02)
            assert sample.suspected

    def test_offset_beyond_the_filter_is_skipped_not_guessed(self) -> None:
        # A 40 px offset on a 320 px frame is 12.5%, far past what LK can match.
        # The honest answer is "no estimate", not a plausible-looking number.
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        checker.observe(textured_frame(), 0)
        assert checker.observe(textured_frame(shift_x=40), 1) is None
        assert checker.finalize().skipped_frames == 1

    def test_threshold_makes_the_flag_configurable(self) -> None:
        def make(threshold: float) -> MotionCheckConfig:
            return MotionCheckConfig(
                check_every_n_frames=1, threshold=threshold, min_distance=PAN_MIN_DISTANCE
            )

        strict = CameraMotionChecker(make(0.9))
        lenient = CameraMotionChecker(make(0.001))
        for checker in (strict, lenient):
            checker.observe(textured_frame(width=PAN_W, height=PAN_H), 0)
            pan_from(
                checker, start=10, steps=4, step_px=6, width=PAN_W, height=PAN_H
            )
        assert strict.finalize().camera_motion_suspected is False
        assert lenient.finalize().camera_motion_suspected is True

    def test_coherence_gate_refuses_incoherent_motion(self) -> None:
        # Independently moving content produces large but SCATTERED flow. With the
        # coherence gate raised, that must be refused: this proves the gate is
        # actually consulted rather than merely reported.
        import cv2

        checker = CameraMotionChecker(
            MotionCheckConfig(check_every_n_frames=1, coherence_threshold=0.99)
        )
        checker.observe(textured_frame(), 0)
        for index in range(1, 10):
            frame = textured_frame()
            # Blobs travelling in opposing directions: flow directions differ, so
            # coherence stays well below 1.0.
            cv2.rectangle(frame, (20 + index * 8, 30), (70 + index * 8, 60), 255, -1)
            cv2.rectangle(frame, (300 - index * 8, 90), (250 - index * 8, 120), 0, -1)
            cv2.rectangle(frame, (40 + index * 7, 170), (90 + index * 7, 200), 255, -1)
            checker.observe(frame, index)
        result = checker.finalize()
        assert result.max_coherence < 0.99
        assert result.camera_motion_suspected is False

    def test_cadence_skips_off_schedule_frames(self) -> None:
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=10))
        checker.observe(textured_frame(), 0)
        # Frames 1-9 are off-schedule and yield no sample.
        for index in range(1, 10):
            assert checker.observe(textured_frame(shift_x=4), index) is None
        # Frame 10 is on schedule.
        assert checker.observe(textured_frame(shift_x=4), 10) is not None

    def test_flat_reference_with_no_corners_is_skipped_not_guessed(self) -> None:
        # A featureless reference frame has nothing to track, so the check must
        # decline to judge rather than invent a shift.
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        flat = np.full((240, 320, 3), 128, dtype=np.uint8)
        assert checker.observe(flat, 0) is None
        sample = checker.observe(textured_frame(shift_x=12), 1)
        assert sample is None
        result = checker.finalize()
        assert result.skipped_frames >= 1
        # A skipped frame is not evidence of motion.
        assert result.camera_motion_suspected is False

    def test_one_bad_correspondence_cannot_fake_a_pan(self) -> None:
        # Flow beyond the tracking-failure filter is discarded, so a single wild
        # match on an otherwise still scene must not manufacture a pan.
        import cv2

        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1))
        checker.observe(textured_frame(), 0)
        frame = textured_frame()
        # Corrupt a small patch: LK will produce one long, wrong vector there.
        cv2.rectangle(frame, (100, 100), (130, 130), 0, -1)
        checker.observe(frame, 1)
        assert checker.finalize().camera_motion_suspected is False

    def test_result_is_json_serialisable_and_documented(self) -> None:
        checker = CameraMotionChecker(MotionCheckConfig(check_every_n_frames=1, min_distance=PAN_MIN_DISTANCE))
        checker.observe(textured_frame(width=PAN_W, height=PAN_H), 0)
        pan_from(checker, start=10, steps=4, step_px=6, width=PAN_W, height=PAN_H)
        payload = checker.finalize().to_dict()
        assert payload["camera_motion_suspected"] is True
        assert "STATIC-CAMERA" in payload["note"]
        assert payload["detector"] == "translation+coherence"
        assert payload["threshold_fraction_of_width"] == pytest.approx(0.01)
        assert payload["coherence_threshold"] == pytest.approx(0.35)
        assert payload["suspected_sample_fraction"] > 0.0
        assert payload["last_suspected_frame"] is not None


class TestResolutionIndependence:
    """A shift is judged as a FRACTION of the frame, not in raw pixels."""

    def test_same_fraction_at_different_resolutions(self) -> None:
        # The SAME scene at two resolutions: the 1280-wide frame is the 320-wide
        # texture upscaled 4x, so an identical *fraction* of the frame pans. The
        # check must judge the pan as a fraction of the width, not in pixels.
        import cv2

        def pan_large(checker: CameraMotionChecker) -> None:
            checker.observe(base_large, 0)
            for index in range(1, 6):
                checker.observe(np.roll(base_large, shift=4 * (8 + 2 * (index - 1)), axis=1), index)

        def pan_small(checker: CameraMotionChecker) -> None:
            checker.observe(base_small, 0)
            for index in range(1, 6):
                checker.observe(textured_frame(shift_x=8 + 2 * (index - 1)), index)

        small = CameraMotionChecker(
            MotionCheckConfig(check_every_n_frames=1, work_width=320, min_distance=12)
        )
        large = CameraMotionChecker(
            MotionCheckConfig(check_every_n_frames=1, work_width=320, min_distance=12)
        )

        base_small = textured_frame(width=320, height=240)
        base_large = cv2.resize(base_small, (1280, 960), interpolation=cv2.INTER_LINEAR)

        pan_small(small)
        pan_large(large)

        small_result = small.finalize()
        large_result = large.finalize()
        assert small_result.camera_motion_suspected is True
        assert large_result.camera_motion_suspected is True
        assert small_result.max_shift_fraction == pytest.approx(
            large_result.max_shift_fraction, abs=0.02
        )
