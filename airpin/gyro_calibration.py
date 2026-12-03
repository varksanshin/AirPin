"""Stationary gyroscope bias calibration (pure numpy, unit-testable).

V0.2/V0.3 required 1500 *consecutive* samples with |gyro| <= 0.015 rad/s and
cleared everything on a single outlier. The V0.1 CSV shows that, at rest, the
raw gyro is centred near zero (median |g| 0.002 rad/s) but isolated spikes up
to 0.0174 rad/s exist. A single spike therefore restarted the 3 s countdown,
with no feedback at all.

This calibrator keeps the same acceptance threshold (0.015 rad/s) and the same
number of averaged samples (1500 = 3 s at ~500 Hz), but:
  * a sample above MOTION_THRESHOLD is real movement -> full reset (counted);
  * a sample between STILL_THRESHOLD and MOTION_THRESHOLD is a spike: it is not
    averaged; too many spikes in the window -> reset (counted);
  * it exposes progress, reset counts and the reason of the last reset.
"""
import numpy as np

STILL_THRESHOLD = 0.015   # rad/s, unchanged from V0.2 (validated)
MOTION_THRESHOLD = 0.05   # rad/s, head motions in the CSV have median ~0.22
REQUIRED_SAMPLES = 1500   # ~3 s at 497 Hz, unchanged from V0.2
MAX_SPIKE_RATIO = 0.02    # tolerate up to 2 % isolated spikes
MAX_STD = 0.01            # rad/s, sanity check on the accepted window


class GyroCalibrator:
    def __init__(self, required=REQUIRED_SAMPLES, still=STILL_THRESHOLD,
                 motion=MOTION_THRESHOLD, max_spike_ratio=MAX_SPIKE_RATIO,
                 max_std=MAX_STD):
        self.required = int(required)
        self.still = float(still)
        self.motion = float(motion)
        self.max_spike_ratio = float(max_spike_ratio)
        self.max_std = float(max_std)
        self._samples = []
        self.spikes = 0
        self.resets = 0
        self.motion_resets = 0
        self.spike_resets = 0
        self.std_resets = 0
        self.total = 0
        self.last_magnitude = 0.0
        self.max_magnitude = 0.0
        self.last_reset_reason = ""
        self.bias = np.zeros(3)
        self.done = False

    @property
    def progress(self):
        return 1.0 if self.done else len(self._samples) / self.required

    def _reset(self, reason):
        self._samples.clear()
        self.spikes = 0
        self.resets += 1
        self.last_reset_reason = reason

    def add(self, gyro):
        """Feed one raw gyro sample (rad/s). Returns True once calibrated."""
        if self.done:
            return True
        g = np.asarray(gyro, dtype=float)
        mag = float(np.linalg.norm(g))
        self.total += 1
        self.last_magnitude = mag
        self.max_magnitude = max(self.max_magnitude, mag)
        if not np.isfinite(mag):
            self.spikes += 1
            return False
        if mag > self.motion:
            self.motion_resets += 1
            self._reset("motion %.3f rad/s" % mag)
            return False
        if mag > self.still:
            self.spikes += 1
            budget = max(5, int(self.max_spike_ratio * (len(self._samples) + self.spikes)))
            if self.spikes > budget:
                self.spike_resets += 1
                self._reset("too many spikes (%d)" % self.spikes)
            return False
        self._samples.append(g)
        if len(self._samples) < self.required:
            return False
        window = np.array(self._samples)
        std = float(np.linalg.norm(window.std(axis=0)))
        if std > self.max_std:
            self.std_resets += 1
            self._reset("noisy window std=%.4f" % std)
            return False
        self.bias = window.mean(axis=0)
        self.done = True
        return True

    def snapshot(self):
        return {
            "cal_done": self.done,
            "cal_progress": round(self.progress, 3),
            "cal_collected": len(self._samples) if not self.done else self.required,
            "cal_required": self.required,
            "cal_resets": self.resets,
            "cal_motion_resets": self.motion_resets,
            "cal_spike_resets": self.spike_resets,
            "cal_std_resets": self.std_resets,
            "cal_spikes": self.spikes,
            "cal_last_reset": self.last_reset_reason,
            "gyro_mag": round(self.last_magnitude, 5),
            "gyro_mag_max": round(self.max_magnitude, 5),
            "bias": [round(float(b), 6) for b in self.bias],
        }
