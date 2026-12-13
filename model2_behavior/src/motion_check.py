"""Static-camera assumption check: detect global frame motion.

Why this exists
---------------
Every geometric and kinematic rule in this module assumes the camera is
**static**:

    * lane polygons are authored once, in reference-frame pixels, and never move;
    * ``wrong_way`` compares a vehicle's displacement against a fixed lane
      direction;
    * ``stopped_vehicle`` and ``sudden_decel`` measure motion *relative to the
      image*, which is only motion relative to the ground while the camera is
      fixed.

On a moving camera (a vehicle-mounted or panning unit, or a camera knocked by
wind) every one of those assumptions breaks, yet nothing in the pipeline would
notice: the output would still look well-formed, just wrong. This module makes
that failure mode visible. When the check fires it reports a warning, sets
``camera_motion_suspected`` in ``run_summary.json``, and records how the decision
was reached.

Method
------
Sparse optical flow (``cv2.goodFeaturesToTrack`` + ``cv2.calcOpticalFlowPyrLK``)
between a downscaled version of the current frame and a downscaled version of the
reference frame.

The detector asks two questions, and flags only when **both** are answered yes:

1. **Is the flow field globally coherent?** A camera pan moves the entire
   background together, so every tracked corner's displacement vector points the
   same way. Independently moving content (traffic, pedestrians, foliage, focus
   breathing) instead scatters the flow directions. Coherence is
   ``|mean unit flow vector|`` in ``[0, 1]``: ~1 for a rigid pan, ~0 for chaotic
   motion. This is the discriminating signal.

2. **How large is the recovered global translation?** The mean flow vector of the
   coherent subset, measured as a fraction of the frame WIDTH.

An earlier version of this check used the **median magnitude of each corner's
displacement** and flagged on that alone. That is not a camera-motion measure:
magnitude is unsigned, so a busy *static* scene — dozens of vehicles, a crowd, or
a sharpness change between frames — pushes the median magnitude up with no camera
motion whatsoever, while an equally large coherent pan can produce a *smaller*
median magnitude. It produced false alarms on exactly the busy static cameras the
system is meant for. Both the coherence gate and the translation magnitude are
therefore required, and the result records both values plus the coherence
threshold so any flag is auditable.

This is a cheap, self-contained sanity check on the static-camera precondition.
It is deliberately **not** a calibration or stabilisation routine: it flags a
suspicion for a human to review, and it never blocks a run or alters an event.

FR-20 (pending supervisor sign-off).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from model2_behavior.src.logging_setup import get_logger

logger = get_logger(__name__)

#: Frame is downscaled so the check costs a few milliseconds rather than a few
#: tens of milliseconds. Feature tracking does not need full resolution: a global
#: shift of a handful of pixels is already far above the suspicion threshold.
DEFAULT_WORK_WIDTH = 480

#: Maximum corners to track. A few hundred is plenty for a global estimate and
#: keeps the check bounded on a large frame.
DEFAULT_MAX_CORNERS = 200

#: Minimum corner separation, in downscaled pixels, so the corners are spread
#: over the scene rather than clustered on one high-contrast object.
DEFAULT_MIN_DISTANCE = 8

#: Robustness guard: a frame is only judged when at least this many corners
#: survived tracking, otherwise the evidence is too thin to make a claim.
DEFAULT_MIN_TRACKED_CORNERS = 12

#: Minimum flow-field coherence (``|mean unit flow vector|``) required before a
#: translation estimate is trusted as camera motion. At 0.35 the flow must be
#: clearly directional: scattered independent motion sits far below this, while a
#: rigid pan approaches 1.0.
DEFAULT_COHERENCE_THRESHOLD = 0.35

#: Flow vectors longer than this fraction of the frame width are treated as
#: tracking failures (a matched corner that is not the same physical point) and
#: excluded from the mean, so one bad correspondence cannot manufacture a pan.
DEFAULT_MAX_FLOW_FRACTION = 0.05

#: Minimum share of the detected corners that must survive the filters before an
#: estimate is trusted. Guards against the failure mode where a shift so large that
#: most corners fail to match leaves only a handful of mismatched survivors, which
#: can report a small, plausible, wrong translation.
DEFAULT_MIN_SURVIVING_FRACTION = 0.25

#: How many suspicious samples a run needs before it is declared a moving camera.
#: One is not enough: a brief zoom or reframe in otherwise-static footage is not a
#: moving camera, and calling it one discards valid data. At the default sampling
#: cadence of 15 frames this is roughly a second of sustained motion at 30 fps.
DEFAULT_MIN_SUSPECTED_SAMPLES = 3


@dataclass
class MotionCheckConfig:
    """Tunable parameters for the static-camera check.

    Attributes:
        enabled: Whether the check runs at all. A disabled check never changes a
            run's summary, so it is reported as ``checked: false``.
        work_width: Width, in pixels, to downscale frames to before tracking.
            Keeps the cost independent of the source resolution.
        max_corners: Maximum corners to track per frame.
        min_distance: Minimum separation between corners, in downscaled pixels.
        threshold: Global translation, as a fraction of the frame WIDTH, at or
            above which camera motion is suspected — but only together with
            ``coherence_threshold``.
        coherence_threshold: Minimum flow-field coherence for a translation to be
            attributed to the camera rather than to independently moving content.
        max_flow_fraction: Flow vectors longer than this fraction of the frame
            width are discarded as tracking failures before averaging.
        min_surviving_fraction: Minimum share of the detected corners that must
            survive the filters before an estimate is trusted.
        min_tracked_corners: Minimum surviving corners required to make a
            judgement. Below this the frame is skipped, not guessed.
        min_suspected_samples: Number of suspicious samples required before the run
            is declared a moving camera, so a single transient zoom does not
            invalidate otherwise-static footage.
        check_every_n_frames: Run the estimate every N frames. A camera does not
            start moving for a single frame and stop, so sampling keeps the cost
            negligible.
    """

    enabled: bool = True
    work_width: int = DEFAULT_WORK_WIDTH
    max_corners: int = DEFAULT_MAX_CORNERS
    min_distance: int = DEFAULT_MIN_DISTANCE
    threshold: float = 0.01
    coherence_threshold: float = DEFAULT_COHERENCE_THRESHOLD
    max_flow_fraction: float = DEFAULT_MAX_FLOW_FRACTION
    min_surviving_fraction: float = DEFAULT_MIN_SURVIVING_FRACTION
    min_tracked_corners: int = DEFAULT_MIN_TRACKED_CORNERS
    min_suspected_samples: int = DEFAULT_MIN_SUSPECTED_SAMPLES
    check_every_n_frames: int = 15

    @classmethod
    def from_mapping(cls, raw: Optional[Dict[str, Any]]) -> "MotionCheckConfig":
        """Build a config from a YAML mapping, rejecting unknown keys.

        Unknown keys are rejected rather than ignored, so a typo in the config
        cannot silently leave a check at its default.

        Args:
            raw: The ``static_camera_check`` mapping, or None for defaults.

        Returns:
            A populated config.

        Raises:
            ValueError: If an unknown key is present or a value is out of range.
        """
        if raw is None:
            return cls()
        known = set(cls().to_dict())
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(
                f"unknown static_camera_check key(s) {unknown}; known keys are {sorted(known)}"
            )
        config = cls(**raw)
        config.validate()
        return config

    def validate(self) -> None:
        """Check the parameters are usable.

        Raises:
            ValueError: If a parameter would make the check meaningless.
        """
        if self.work_width < 32:
            raise ValueError(f"static_camera_check.work_width must be >= 32, got {self.work_width}")
        if self.max_corners < self.min_tracked_corners:
            raise ValueError(
                "static_camera_check.max_corners must be >= min_tracked_corners "
                f"({self.max_corners} < {self.min_tracked_corners})"
            )
        if self.threshold <= 0.0:
            raise ValueError(f"static_camera_check.threshold must be > 0, got {self.threshold}")
        if not 0.0 < self.coherence_threshold <= 1.0:
            raise ValueError(
                "static_camera_check.coherence_threshold must be in (0, 1], got "
                f"{self.coherence_threshold}"
            )
        if not 0.0 < self.max_flow_fraction <= 1.0:
            raise ValueError(
                "static_camera_check.max_flow_fraction must be in (0, 1], got "
                f"{self.max_flow_fraction}"
            )
        if not 0.0 < self.min_surviving_fraction <= 1.0:
            raise ValueError(
                "static_camera_check.min_surviving_fraction must be in (0, 1], got "
                f"{self.min_surviving_fraction}"
            )
        if self.min_suspected_samples < 1:
            raise ValueError(
                "static_camera_check.min_suspected_samples must be >= 1, got "
                f"{self.min_suspected_samples}"
            )
        if self.check_every_n_frames < 1:
            raise ValueError(
                "static_camera_check.check_every_n_frames must be >= 1, got "
                f"{self.check_every_n_frames}"
            )
        if self.min_distance < 1:
            raise ValueError(
                f"static_camera_check.min_distance must be >= 1, got {self.min_distance}"
            )

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable form."""
        return {
            "enabled": self.enabled,
            "work_width": self.work_width,
            "max_corners": self.max_corners,
            "min_distance": self.min_distance,
            "threshold": self.threshold,
            "coherence_threshold": self.coherence_threshold,
            "max_flow_fraction": self.max_flow_fraction,
            "min_surviving_fraction": self.min_surviving_fraction,
            "min_tracked_corners": self.min_tracked_corners,
            "min_suspected_samples": self.min_suspected_samples,
            "check_every_n_frames": self.check_every_n_frames,
        }


@dataclass
class MotionSample:
    """One estimate of global frame motion.

    Attributes:
        frame_index: Frame the estimate was taken on.
        translation_px: Recovered global translation, in downscaled pixels.
        translation_fraction: ``translation_px`` divided by the downscaled frame
            width, so it is resolution-independent.
        coherence: Flow-field coherence in ``[0, 1]``: ~1 for a rigid pan, ~0
            when independently moving content dominates.
        tracked_corners: Corners that survived tracking and passed the outlier
            filter.
        orientation_deg: Direction of the recovered translation, degrees.
        suspected: Whether BOTH the translation and the coherence gates were met.
        median_shift_px: Unsigned median corner displacement. Diagnostic only;
            it never drives the suspicion decision.
        median_shift_fraction: ``median_shift_px`` as a fraction of frame width.
    """

    frame_index: int
    translation_px: float
    translation_fraction: float
    coherence: float
    tracked_corners: int
    orientation_deg: float
    suspected: bool
    median_shift_px: float = 0.0
    median_shift_fraction: float = 0.0


@dataclass
class MotionCheckResult:
    """Summary of the static-camera check for a whole run.

    Attributes:
        checked: Whether the check ran at all.
        camera_motion_suspected: True when any sample met BOTH gates.
        threshold: Translation threshold used, recorded so the flag is auditable.
        coherence_threshold: Coherence threshold used.
        max_shift_fraction: Largest recovered translation fraction observed.
        median_shift_fraction: Median of all observed translation fractions.
        max_coherence: Largest flow-field coherence observed.
        samples_taken: Number of estimates performed.
        skipped_frames: Estimates skipped for too few trackable corners.
        suspected_samples: Estimates that met BOTH gates.
        first_suspected_frame: Frame of the first suspicious sample, if any.
        last_suspected_frame: Frame of the last suspicious sample, if any.
        config: The parameters actually used.
    """

    checked: bool = False
    camera_motion_suspected: bool = False
    threshold: float = 0.0
    coherence_threshold: float = 0.0
    max_shift_fraction: float = 0.0
    median_shift_fraction: float = 0.0
    max_coherence: float = 0.0
    samples_taken: int = 0
    skipped_frames: int = 0
    suspected_samples: int = 0
    first_suspected_frame: Optional[int] = None
    last_suspected_frame: Optional[int] = None
    config: Dict[str, Any] = field(default_factory=dict)

    @property
    def suspected_sample_fraction(self) -> float:
        """Share of estimates that showed coherent global motion, in ``[0, 1]``.

        Reported alongside the verdict so a run that moved for one sample and a run
        that moved throughout can be told apart from the flag alone.
        """
        if self.samples_taken <= 0:
            return 0.0
        return self.suspected_samples / self.samples_taken

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable form."""
        return {
            "checked": self.checked,
            "camera_motion_suspected": self.camera_motion_suspected,
            "detector": "translation+coherence",
            "threshold_fraction_of_width": self.threshold,
            "coherence_threshold": self.coherence_threshold,
            "max_shift_fraction": round(self.max_shift_fraction, 6),
            "median_shift_fraction": round(self.median_shift_fraction, 6),
            "max_coherence": round(self.max_coherence, 4),
            "samples_taken": self.samples_taken,
            "suspected_samples": self.suspected_samples,
            "suspected_sample_fraction": round(self.suspected_sample_fraction, 4),
            "skipped_frames": self.skipped_frames,
            "first_suspected_frame": self.first_suspected_frame,
            "last_suspected_frame": self.last_suspected_frame,
            "config": self.config,
            "note": (
                "Global translation recovered from sparse optical flow, accepted as CAMERA "
                "motion only when the flow field is coherent (|mean unit flow| >= "
                "coherence_threshold). A high value means the STATIC-CAMERA assumption may be "
                "violated, which invalidates fixed lane geometry and image-relative speed rules. "
                "max_coherence near 1.0 with a large shift is a real pan; a low coherence is "
                "independently moving content, not camera motion. The verdict requires "
                "min_suspected_samples moving samples, so a single transient zoom does not "
                "invalidate otherwise-static footage; suspected_sample_fraction records how "
                "much of the run actually moved."
            ),
        }


class CameraMotionChecker:
    """Tracks the scene's global shift against the run's first frame.

    The first frame seen becomes the reference. Each estimate downscales both
    frames, finds trackable corners in the reference, tracks them forward into the
    current frame, and recovers the coherent global translation of those that
    survive.

    Args:
        config: Check parameters. Defaults to :class:`MotionCheckConfig`.
    """

    def __init__(self, config: Optional[MotionCheckConfig] = None) -> None:
        self.config = config or MotionCheckConfig()
        self._reference_gray: Optional[Any] = None
        self._work_size: Optional[Tuple[int, int]] = None
        self._last_tracked = 0
        self._samples: List[float] = []
        self._result = MotionCheckResult(
            threshold=self.config.threshold,
            coherence_threshold=self.config.coherence_threshold,
            config=self.config.to_dict(),
        )

    @property
    def result(self) -> MotionCheckResult:
        """The running summary, updated as frames are offered."""
        return self._result

    def _prepare(self, frame: Any) -> Any:
        """Downscale a frame and convert it to greyscale.

        Accepts BGR, BGRA, or an already-single-channel frame, so the check works
        whether it is handed a decoded video frame or a greyscale image.

        Args:
            frame: BGR/BGRA/greyscale frame.

        Returns:
            A greyscale, downscaled frame.
        """
        height, width = frame.shape[:2]
        if width <= 0 or height <= 0:
            return frame
        scale = self.config.work_width / float(width)
        target = (self.config.work_width, max(1, int(round(height * scale))))
        self._work_size = target
        resized = cv2.resize(frame, target, interpolation=cv2.INTER_AREA)
        if resized.ndim == 2:
            return resized
        if resized.shape[2] == 4:
            return cv2.cvtColor(resized, cv2.COLOR_BGRA2GRAY)
        return cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

    def observe(self, frame: Any, frame_index: int) -> Optional[MotionSample]:
        """Offer a frame to the check.

        The first frame becomes the reference and no estimate is returned for it,
        because there is nothing to compare against yet.

        Args:
            frame: BGR frame as read from the source.
            frame_index: Index of the frame in the stream.

        Returns:
            The sample for this frame, or None when no estimate was taken
            (reference frame, disabled check, off-schedule frame, or too few
            trackable corners).
        """
        if not self.config.enabled:
            return None

        try:
            gray = self._prepare(frame)
        except cv2.error:  # pragma: no cover - malformed frame
            logger.exception("Camera-motion check could not prepare frame %s", frame_index)
            return None

        if self._reference_gray is None:
            self._reference_gray = gray
            self._result.checked = True
            return None

        if frame_index % self.config.check_every_n_frames != 0:
            return None

        estimate = self._estimate(self._reference_gray, gray)
        if estimate is None:
            self._result.skipped_frames += 1
            return None

        translation_px, coherence, median_px, orientation_deg = estimate
        width = float(self._work_size[0]) if self._work_size else float(self.config.work_width)
        translation_fraction = translation_px / width if width > 0 else 0.0
        median_fraction = median_px / width if width > 0 else 0.0
        # BOTH gates. Coherence alone is not enough (a coherent but tiny drift is
        # noise); magnitude alone is not enough (that was the false-alarm bug).
        suspected = (
            translation_fraction >= self.config.threshold
            and coherence >= self.config.coherence_threshold
        )
        sample = MotionSample(
            frame_index=frame_index,
            translation_px=translation_px,
            translation_fraction=translation_fraction,
            coherence=coherence,
            tracked_corners=self._last_tracked,
            orientation_deg=orientation_deg,
            suspected=suspected,
            median_shift_px=median_px,
            median_shift_fraction=median_fraction,
        )
        self._absorb(sample)
        return sample

    def _estimate(
        self, reference_gray: Any, current_gray: Any
    ) -> Optional[Tuple[float, float, float, float]]:
        """Recover coherent global translation and flow coherence.

        Args:
            reference_gray: Downscaled greyscale reference frame.
            current_gray: Downscaled greyscale current frame.

        Returns:
            ``(translation_px, coherence, median_displacement_px,
            orientation_deg)``, or None when too few corners survive.
        """
        corners = cv2.goodFeaturesToTrack(
            reference_gray,
            maxCorners=self.config.max_corners,
            qualityLevel=0.01,
            minDistance=self.config.min_distance,
            blockSize=7,
        )
        if corners is None or len(corners) == 0:
            self._last_tracked = 0
            return None

        tracked, status, _ = cv2.calcOpticalFlowPyrLK(
            reference_gray, current_gray, corners, None
        )
        if tracked is None or status is None:
            self._last_tracked = 0
            return None

        width = float(self._work_size[0]) if self._work_size else float(self.config.work_width)
        max_flow_px = self.config.max_flow_fraction * width
        detected = len(corners)

        vectors: List[Tuple[float, float]] = []
        median_values: List[float] = []
        for index, (old_point, new_point) in enumerate(zip(corners, tracked)):
            if status[index][0] != 1:
                continue
            dx = float(new_point[0][0] - old_point[0][0])
            dy = float(new_point[0][1] - old_point[0][1])
            magnitude = (dx * dx + dy * dy) ** 0.5
            median_values.append(magnitude)
            # A correspondence this far apart is a tracking failure, not motion;
            # letting one in could manufacture a pan out of nothing.
            if magnitude > max_flow_px:
                continue
            vectors.append((dx, dy))

        self._last_tracked = len(vectors)
        if len(vectors) < self.config.min_tracked_corners:
            return None

        # An absolute floor alone is not enough. When a shift is so large that
        # almost every corner fails to match, the few survivors are the ones that
        # DID match — typically wrapped content or aliased texture — and they can
        # report a small, plausible, completely wrong translation. Requiring a
        # fraction of the detected corners keeps the estimate grounded in the
        # scene as a whole rather than in whatever survived.
        if len(vectors) < self.config.min_surviving_fraction * detected:
            return None

        array = np.asarray(vectors, dtype=np.float64)
        mean_vector = array.mean(axis=0)
        translation_px = float(np.hypot(mean_vector[0], mean_vector[1]))
        orientation_deg = float(np.degrees(np.arctan2(mean_vector[1], mean_vector[0])))

        norms = np.hypot(array[:, 0], array[:, 1])
        moving = norms > 1e-6
        if moving.sum() >= self.config.min_tracked_corners:
            unit = array[moving] / norms[moving][:, None]
            # |mean unit vector|: 1.0 when every corner moved the same direction
            # (rigid camera pan), ~0 when the directions are scattered.
            mean_unit = unit.mean(axis=0)
            coherence = float(np.hypot(mean_unit[0], mean_unit[1]))
        else:
            coherence = 0.0

        median_values.sort()
        median_px = median_values[len(median_values) // 2] if median_values else 0.0

        return translation_px, coherence, median_px, orientation_deg

    def _absorb(self, sample: MotionSample) -> None:
        """Fold a sample into the running summary.

        A single moving sample does not decide the run. Real footage can contain a
        brief zoom, a reframing, or a PTZ preset change while remaining a fixed view
        for the overwhelming majority of its length — flagging such footage as a
        moving camera mislabels valid data. Motion is therefore recorded
        per-sample, and the run is only declared to violate the static-camera
        assumption once a configured number of samples have moved.

        Args:
            sample: The sample to record.
        """
        self._samples.append(sample.translation_fraction)
        self._result.samples_taken += 1
        self._result.max_shift_fraction = max(
            self._result.max_shift_fraction, sample.translation_fraction
        )
        self._result.max_coherence = max(self._result.max_coherence, sample.coherence)
        if not sample.suspected:
            return

        self._result.suspected_samples += 1
        if self._result.first_suspected_frame is None:
            self._result.first_suspected_frame = sample.frame_index
        self._result.last_suspected_frame = sample.frame_index

        if self._result.suspected_samples >= self.config.min_suspected_samples:
            if not self._result.camera_motion_suspected:
                logger.warning(
                    "camera_motion_suspected: coherent global translation %.4f of frame width "
                    "(coherence %.3f) at frame %s (thresholds %.4f, %.2f). The STATIC-CAMERA "
                    "assumption may be violated; fixed lane geometry and image-relative speed "
                    "rules are unreliable for this footage.",
                    sample.translation_fraction,
                    sample.coherence,
                    sample.frame_index,
                    self.config.threshold,
                    self.config.coherence_threshold,
                )
            self._result.camera_motion_suspected = True
        elif self.config.min_suspected_samples > 1:
            logger.info(
                "Transient scene motion at frame %s (%.4f of frame width, coherence %.3f); "
                "below the %s-sample threshold for a moving-camera verdict.",
                sample.frame_index,
                sample.translation_fraction,
                sample.coherence,
                self.config.min_suspected_samples,
            )

    def finalize(self) -> MotionCheckResult:
        """Compute the median translation and return the final summary.

        Returns:
            The populated :class:`MotionCheckResult`.
        """
        if self._samples:
            ordered = sorted(self._samples)
            self._result.median_shift_fraction = ordered[len(ordered) // 2]
        return self._result


def build_motion_checker(raw: Optional[Dict[str, Any]]) -> CameraMotionChecker:
    """Build a checker from a config mapping.

    Args:
        raw: The ``static_camera_check`` mapping, or None for defaults.

    Returns:
        A ready :class:`CameraMotionChecker`.
    """
    return CameraMotionChecker(MotionCheckConfig.from_mapping(raw))
