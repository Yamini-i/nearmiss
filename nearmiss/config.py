"""Single source of truth for thresholds. The rider page reads these via /api/config,
so the phone-side detector and the server-side classifier can never drift apart.

NOTE: thresholds are sensible starting points, not calibrated values. Calibrating them
against labelled rides is the first thing a real pilot would do (see README)."""
import os

CELL_DEG = 0.0005             # grid cell size in degrees, roughly 55 m
COORD_DECIMALS = 4            # coordinates are rounded to ~11 m before storage (privacy)
UTC_OFFSET_MIN = int(os.getenv("UTC_OFFSET_MIN", "330"))   # IST, used for hour-of-day
MAX_PLAUSIBLE_ACCEL = 35.0    # m/s^2; above this it is more likely a drop/impact than a near-miss
SWERVE_YAW_DEG_S = 90.0       # rotation rate that counts as an evasive swerve
COOLDOWN_S = 10               # rider page ignores new triggers for this long after one

MODES = {
    "two_wheeler": {"min_speed": 4.0, "min_peak_accel": 4.5, "min_speed_drop": 3.0},
    "pedestrian":  {"min_speed": 0.8, "min_peak_accel": 3.0, "min_speed_drop": 0.8},
}

DEFAULT_CENTER = (20.2961, 85.8245)   # map centre for the demo (Bhubaneswar)
