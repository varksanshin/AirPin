"""Adaptive orientation smoothing (V0.3.5): "One Euro" filter on quaternions.

Head still   -> low cutoff (min_cutoff Hz): micro-tremor and sensor noise are
                filtered, the screen stops shaking.
Head moving  -> cutoff rises with angular speed (beta): almost no lag.
"""
import math
import numpy as np


def slerp(a, b, t):
    """Spherical interpolation a -> b (unit quaternions w,x,y,z)."""
    d = float(np.dot(a, b))
    if d < 0.0:
        b, d = -b, -d
    if d > 0.9995:
        r = a + t * (b - a)
        return r / np.linalg.norm(r)
    theta = math.acos(min(1.0, d))
    s = math.sin(theta)
    return (math.sin((1 - t) * theta) * a + math.sin(t * theta) * b) / s


def angle_between(a, b):
    d = abs(float(np.dot(a, b)))
    return 2.0 * math.acos(min(1.0, d))


def _alpha(cutoff, dt):
    tau = 1.0 / (2.0 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class QuaternionOneEuro:
    def __init__(self, min_cutoff=0.6, beta=20.0, d_cutoff=2.0):
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.reset()

    def reset(self):
        self.q = None
        self.raw_prev = None
        self.t_prev = None
        self.speed = 0.0          # filtered angular speed, rad/s

    def update(self, q, t):
        q = np.asarray(q, dtype=float)
        if self.q is None:
            self.q, self.raw_prev, self.t_prev = q.copy(), q.copy(), t
            return self.q
        dt = t - self.t_prev
        if dt <= 1e-6:
            return self.q
        if dt > 0.25:                           # gap in the stream: do not smooth across it
            self.q, self.raw_prev, self.t_prev, self.speed = q.copy(), q.copy(), t, 0.0
            return self.q
        raw_speed = angle_between(self.raw_prev, q) / dt
        self.speed += _alpha(self.d_cutoff, dt) * (raw_speed - self.speed)
        cutoff = self.min_cutoff + self.beta * self.speed
        self.q = slerp(self.q, q, _alpha(cutoff, dt))
        self.raw_prev, self.t_prev = q.copy(), t
        return self.q
