"""Body-frame gyro integration and relative 3D orientation (w,x,y,z)."""
import math
import numpy as np

def multiply(a,b):
    w,x,y,z=a
    W,X,Y,Z=b
    return np.array([w*W-x*X-y*Y-z*Z,
                     w*X+x*W+y*Z-z*Y,
                     w*Y-x*Z+y*W+z*X,
                     w*Z+x*Y-y*X+z*W],dtype=float)

def conjugate(q):
    return q*np.array([1.,-1.,-1.,-1.])

def integrate(q,omega,dt):
    speed=float(np.linalg.norm(omega))
    if speed < 1e-12:
        return q
    half=0.5*speed*dt
    step=np.r_[math.cos(half),omega*(math.sin(half)/speed)]
    result=multiply(q,step)
    return result/np.linalg.norm(result)

def rotation_matrix(q):
    w,x,y,z=q
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])

def view_matrix(q,reference,yaw_sign=1,pitch_sign=1):
    relative=rotation_matrix(multiply(conjugate(reference),q))
    # Reflect coordinate basis consistently, including the coupled roll axis.
    basis=np.diag([yaw_sign,pitch_sign,1.])
    view=np.eye(4,dtype=np.float32)
    view[:3,:3]=basis@relative.T@basis
    return view


def _tilt_only(integral, up):
    """Drop the part of the learned bias along the vertical (V0.4.2).

    Gravity cannot observe rotation about the vertical, yet the integral is
    built over changing head orientations: after a head tilt, part of what it
    learned lay along the vertical and became a constant yaw rotation that
    nothing could cancel (measured: 0.2-0.3 deg/s, screens sliding left)."""
    return integral - float(integral @ up) * up


def gravity_feedback(q, accel, g_ref, omega, dt, kp, ki, integral, g_norm, g_tol=0.15):
    """Mahony-style tilt correction (V0.3.5).

    q        current orientation (body -> reference frame)
    accel    accelerometer sample (body frame, any unit)
    g_ref    unit "up" vector measured by the accelerometer in the reference
             frame (frame where q = identity, i.e. during calibration)
    omega    bias-corrected gyro (rad/s, body frame)
    integral running bias estimate (rad/s) learned from gravity
    g_norm   accelerometer magnitude at rest; samples whose magnitude differs
             by more than g_tol (relative) are linear accelerations: skipped.

    Returns (corrected omega, new integral, error_angle_rad or None).
    Gravity only observes pitch/roll; yaw is left untouched by construction
    (the error vector is perpendicular to gravity).
    """
    v = rotation_matrix(q).T @ g_ref        # predicted "up" in body frame
    v = v / max(1e-9, float(np.linalg.norm(v)))
    n = float(np.linalg.norm(accel))
    if n < 1e-6 or abs(n - g_norm) > g_tol * g_norm:
        integral = _tilt_only(integral, v)
        return omega + integral, integral, None
    a = np.asarray(accel, dtype=float) / n
    e = np.cross(a, v)
    integral = integral + ki * e * dt
    limit = 0.05                             # rad/s, never learn more than ~3 deg/s
    integral = _tilt_only(np.clip(integral, -limit, limit), v)
    err = math.asin(min(1.0, float(np.linalg.norm(e))))
    return omega + kp * e + integral, integral, err


def from_matrix(m):
    """Unit quaternion (w, x, y, z) of a 3x3 rotation matrix."""
    m = np.asarray(m, dtype=float)
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s]
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def level_reference(q, g_ref):
    """Recentre on the horizontal heading only (V0.4.2).

    The V0.4 recentre used the full head pose: looking down 17 deg at the
    laptop tilted the whole panel arc by 17 deg, so side panels looked
    oblique and shifted when the head turned. The reference returned here is
    level (its +Y is the real vertical g_ref) and faces the head's heading;
    the head's elevation is returned separately (radians) to raise or lower
    the arc without tilting its axis.

    Returns (reference quaternion, elevation) or (q, 0.0) when looking
    straight up/down (heading undefined)."""
    up = np.asarray(g_ref, dtype=float)
    up = up / np.linalg.norm(up)
    f = rotation_matrix(q) @ np.array([0.0, 0.0, -1.0])
    elevation = math.asin(max(-1.0, min(1.0, float(f @ up))))
    fh = f - float(f @ up) * up
    n = float(np.linalg.norm(fh))
    if n < 1e-3:
        return np.asarray(q, dtype=float).copy(), 0.0
    fh /= n
    right = np.cross(fh, up)
    m = np.column_stack([right, up, -fh])     # columns: x right, y up, z back
    return from_matrix(m), elevation
