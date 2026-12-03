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
