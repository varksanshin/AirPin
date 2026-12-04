"""Pure geometry of the V0.4 panel arc (unit-tested, no OpenGL)."""
import math


class PanelGeom:
    def __init__(self, screen, yaw_deg, pitch_deg, distance, half_w, half_h):
        self.screen, self.yaw_deg, self.pitch_deg = screen, yaw_deg, pitch_deg
        self.distance, self.half_w, self.half_h = distance, half_w, half_h
        self.pitch_offset_deg = 0.0       # arc elevation set by the recentre (V0.4.2)

    @property
    def elevation_deg(self):
        return self.pitch_deg + self.pitch_offset_deg

    @property
    def half_angle_deg(self):
        """Half of the horizontal angle (about the vertical) the panel covers.

        V0.4.3 used atan(half_w / d), exact only for a level arc. Raised or
        lowered (level recentre while looking down at the laptop, -17 to -33
        deg in the physical test), the panel sits on a cone, closer to the
        vertical axis: its edge nearest the axis spans
        atan(half_w / (d cos E - half_h |sin E|)) and adjacent panels
        overlapped by up to 6 deg. The extremes are at the corners."""
        e = math.radians(self.elevation_deg)
        depth = self.distance * math.cos(e) - self.half_h * abs(math.sin(e))
        if depth <= 1e-6:
            return 90.0
        return math.degrees(math.atan2(self.half_w, depth))

    def center(self):
        """Panel centre in world space (OpenGL: x right, y up, -z forward)."""
        y, p = math.radians(self.yaw_deg), math.radians(self.elevation_deg)
        return (-self.distance * math.cos(p) * math.sin(y),
                self.distance * math.sin(p),
                -self.distance * math.cos(p) * math.cos(y))


def layout(panels, fov_h_deg, aspects, zoom=1.0, gap_deg=2.0, base_fraction=0.72, pitch_offset_deg=0.0):
    """panels: config dicts; aspects: {screen: height/width}.

    yaw sign: positive yaw = panel on the LEFT (rotation about +Y, right-handed),
    matching OpenGL glRotatef(yaw, 0, 1, 0).
    """
    geoms = []
    for p in panels:
        d = float(p.get("distance", 3.0))
        half_w = d * math.tan(math.radians(fov_h_deg / 2)) * base_fraction * zoom * float(p.get("scale", 1.0))
        half_h = half_w * aspects.get(p["screen"], 9 / 16)
        g = PanelGeom(p["screen"], p.get("yaw_deg"), float(p.get("pitch_deg", 0.0)), d, half_w, half_h)
        g.pitch_offset_deg = float(pitch_offset_deg)
        geoms.append(g)
    by_screen = {g.screen: g for g in geoms}
    center = by_screen.get("center")
    if center is not None and center.yaw_deg is None:
        center.yaw_deg = 0.0
    c_yaw = center.yaw_deg if center else 0.0
    c_half = center.half_angle_deg if center else 0.0
    for g in geoms:
        if g.yaw_deg is not None:
            continue
        offset = c_half + gap_deg + g.half_angle_deg
        g.yaw_deg = c_yaw + offset if g.screen == "left" else c_yaw - offset
    return geoms


def visible(geom, view_forward, fov_h_deg, margin_deg=10.0):
    """True if the panel may be in view; view_forward = unit vector (world)."""
    cx, cy, cz = geom.center()
    n = math.sqrt(cx * cx + cy * cy + cz * cz)
    dot = (cx * view_forward[0] + cy * view_forward[1] + cz * view_forward[2]) / n
    angle = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
    return angle <= fov_h_deg / 2 + geom.half_angle_deg + margin_deg
