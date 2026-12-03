"""
Global configuration for AirPin.
"""

# RayNeo Air 4 Pro USB IDs
RAYNEO_VID = 0x1BBB
RAYNEO_PID = 0xAF50

# Path to RayNeoSDK.dll (auto-detected)
SDK_DLL_PATH = None  # set at runtime

# Display settings
RENDER_WIDTH = None   # None = auto-detect from glasses display
RENDER_HEIGHT = None  # None = auto-detect from glasses display
TARGET_FPS = 120
GLASSES_DISPLAY_INDEX = None  # None = auto-detect (last display), or set 0,1,2...

# IMU / Head tracking
IMU_RATE_HZ = 500
HEAD_TRACKING_SENSITIVITY = 1.0  # 1.0 = strict 1:1 mapping (recommended)
INVERT_YAW = False
INVERT_PITCH = False
PITCH_ENABLED = False  # False = only track yaw (recommended, avoids cursor offset bug)
COMPLEMENTARY_ALPHA = 0.999

# Spatial windows
DEFAULT_WINDOW_DISTANCE = 3.0
DEFAULT_WINDOW_SCALE = 1.5
WINDOW_CAPTURE_FPS = 120
MAX_WINDOWS = 6

# Virtual space
FOV_HORIZONTAL_DEG = 46.0
FOV_VERTICAL_DEG = 25.0
NEAR_PLANE = 0.1
FAR_PLANE = 100.0

# Audio routing
AUDIO_ENABLED = True
GLASSES_AUDIO_DEVICE = "SmartGlasses"  # substring match for output device name
AUDIO_BUFFER_FRAMES = 1024
AUDIO_SAMPLE_RATE = 48000

# Global hotkeys (modifier, key) — only active when game has focus
# Modifiers: 0x0001=ALT, 0x0002=CTRL, 0x0004=SHIFT, 0x0008=WIN
MOD_CTRL = 0x0002
MOD_ALT = 0x0001
MOD_SHIFT = 0x0004
HOTKEYS = {
    'recenter':       (MOD_CTRL | MOD_ALT, ord('R')),
    'toggle_hud':     (MOD_CTRL | MOD_ALT, ord('H')),
    'toggle_tracking':(MOD_CTRL | MOD_ALT, ord('T')),
    'focus_game':     (MOD_CTRL | MOD_ALT | MOD_SHIFT, ord('F')),
    'invert_yaw':     (MOD_CTRL | MOD_ALT, ord('I')),
    'zoom_in':        (MOD_CTRL | MOD_ALT, 0xBB),  # Ctrl+Alt+=  (VK_OEM_PLUS)
    'zoom_out':       (MOD_CTRL | MOD_ALT, 0xBD),  # Ctrl+Alt+-  (VK_OEM_MINUS)
    'zoom_reset':     (MOD_CTRL | MOD_ALT, ord('0')),
    'toggle_pitch':   (MOD_CTRL | MOD_ALT, ord('P')),
    'panel_left':     (MOD_CTRL | MOD_ALT, 0x25),  # Ctrl+Alt+Left arrow (VK_LEFT)
    'panel_right':    (MOD_CTRL | MOD_ALT, 0x27),  # Ctrl+Alt+Right arrow (VK_RIGHT)
    'quit':           (MOD_CTRL | MOD_ALT, ord('Q')),
    'toggle_stabilizer': (MOD_CTRL | MOD_ALT, ord('S')),
}

# Zoom settings
ZOOM_DEFAULT = 1.0
ZOOM_STEP = 0.1
ZOOM_MIN = 0.5
ZOOM_MAX = 3.0

# Panel spacing (pixels between panels)
PANEL_GAP = 50

# V0.3.5 gravity (tilt) correction of the 3DoF quaternion.
# KP: how fast pitch/roll are pulled back to the accelerometer's vertical
# (rad/s per rad of error). KI: how fast the residual gyro bias is learned.
GRAVITY_CORRECTION = True
GRAVITY_KP = 0.5
GRAVITY_KI = 0.05

# V0.3.5 stabilisation (adaptive One Euro filter on the head orientation).
# MIN_CUTOFF (Hz): smoothing when the head is still (lower = steadier, more lag).
# BETA: how fast smoothing disappears when the head moves (higher = less lag).
STABILIZER_ENABLED = True
STABILIZER_MIN_CUTOFF = 0.6
STABILIZER_BETA = 20.0

# V0.4 multi-screen layout. Panels are placed on an arc around the viewer.
# screen: "left" | "center" | "right" (left/right = Parsec virtual displays)
# yaw_deg: None = automatic (side by side with PANEL_GAP_DEG between them)
# pitch_deg: + = higher; distance in metres; scale multiplies the size.
PANEL_GAP_DEG = 2.0
PANEL_BASE_WIDTH_FRACTION = 0.72   # centre panel width as a fraction of the glasses' FOV
PANELS = [
    {"screen": "left",   "yaw_deg": None, "pitch_deg": 0.0, "distance": 3.0, "scale": 1.0},
    {"screen": "center", "yaw_deg": 0.0,  "pitch_deg": 0.0, "distance": 3.0, "scale": 1.0},
    {"screen": "right",  "yaw_deg": None, "pitch_deg": 0.0, "distance": 3.0, "scale": 1.0},
]
CAPTURE_FPS = 30
