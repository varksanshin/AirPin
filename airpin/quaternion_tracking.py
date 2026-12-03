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
    n = float(np.linalg.norm(accel))
    if n < 1e-6 or abs(n - g_norm) > g_tol * g_norm:
        return omega + integral, integral, None
    a = np.asarray(accel, dtype=float) / n
    v = rotation_matrix(q).T @ g_ref        # predicted "up" in body frame
    e = np.cross(a, v)
    integral = integral + ki * e * dt
    limit = 0.05                             # rad/s, never learn more than ~3 deg/s
    integral = np.clip(integral, -limit, limit)
    err = math.asin(min(1.0, float(np.linalg.norm(e))))
    return omega + kp * e + integral, integral, err
