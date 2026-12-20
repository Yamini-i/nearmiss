"""Near-miss classification and input validation (server is authoritative)."""
import math
from .config import MODES, MAX_PLAUSIBLE_ACCEL, SWERVE_YAW_DEG_S


def classify(mode, peak_accel, speed_before, speed_drop, yaw_rate=0.0):
    """Return severity 0 (not a near-miss) to 3 (very close call).

    A near-miss needs (a) the user was actually moving, (b) a sharp acceleration
    spike, and (c) either a real speed drop (hard brake) or a fast rotation (swerve).
    """
    t = MODES[mode]
    if peak_accel > MAX_PLAUSIBLE_ACCEL:      # phone drop or real crash, not a near-miss
        return 0
    if speed_before < t["min_speed"] or peak_accel < t["min_peak_accel"]:
        return 0
    if speed_drop < t["min_speed_drop"] and yaw_rate < SWERVE_YAW_DEG_S:
        return 0
    ratio = peak_accel / t["min_peak_accel"]
    if ratio >= 1.9:
        return 3
    if ratio >= 1.45:
        return 2
    return 1


def _num(payload, key, lo, hi, default=None):
    raw = payload.get(key, default)
    if raw is None:
        raise ValueError(f"missing field: {key}")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if not math.isfinite(val) or val < lo or val > hi:
        raise ValueError(f"{key} out of range")
    return val


def validate_event(payload):
    """Return a clean dict or raise ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("JSON object expected")
    mode = payload.get("mode")
    if mode not in MODES:
        raise ValueError("mode must be one of: " + ", ".join(MODES))
    return {
        "mode": mode,
        "lat": _num(payload, "lat", -90, 90),
        "lon": _num(payload, "lon", -180, 180),
        "peak_accel": _num(payload, "peak_accel", 0, 200),
        "speed_before": _num(payload, "speed_before", 0, 70),
        "speed_drop": _num(payload, "speed_drop", -10, 70),
        "yaw_rate": _num(payload, "yaw_rate", 0, 2000, default=0),
    }
