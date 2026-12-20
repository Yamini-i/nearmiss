"""Grid-cell hotspot scoring and before/after intervention impact."""
import math
import re
from collections import Counter, defaultdict
from datetime import timedelta

from .config import CELL_DEG

CELL_RE = re.compile(r"^-?\d+_-?\d+$")


def cell_id(lat, lon):
    return f"{round(lat / CELL_DEG)}_{round(lon / CELL_DEG)}"


def cell_center(cid):
    i, j = cid.split("_")
    return int(i) * CELL_DEG, int(j) * CELL_DEG


def compute_hotspots(events, now, half_life_days=10.0, top=10):
    """Risk score = sum over events of severity * recency weight.

    Recency weight halves every `half_life_days`, so a junction that was fixed
    cools down on the map instead of staying red forever."""
    groups = defaultdict(list)
    for e in events:
        groups[e["cell"]].append(e)

    spots = []
    for cid, evs in groups.items():
        score = 0.0
        for e in evs:
            age = max((now - e["ts"]).total_seconds() / 86400, 0)
            score += e["severity"] * math.pow(0.5, age / half_life_days)
        hours = Counter(e["hour"] for e in evs)
        peak_hour = hours.most_common(1)[0][0]
        lat, lon = cell_center(cid)
        modes = Counter(e["mode"] for e in evs)
        spots.append({
            "id": cid, "lat": lat, "lon": lon,
            "score": round(score, 2),
            "events": len(evs),
            "avg_severity": round(sum(e["severity"] for e in evs) / len(evs), 2),
            "two_wheeler": modes.get("two_wheeler", 0),
            "pedestrian": modes.get("pedestrian", 0),
            "peak_hour": f"{peak_hour:02d}:00-{(peak_hour + 1) % 24:02d}:00",
        })
    spots.sort(key=lambda s: s["score"], reverse=True)
    for rank, s in enumerate(spots[:top], start=1):
        s["rank"] = rank
    return spots[:top]


def impact_for(intervention, events, now, window_days=14):
    """Near-miss rate per day in the cell before vs after an intervention.

    Raw counts: no exposure normalisation yet (README lists it as the next step)."""
    cell, t0 = intervention["cell"], intervention["ts"]
    after_days = min(window_days, (now - t0).total_seconds() / 86400)
    if after_days < 1:
        return {"status": "too_early"}
    before_start = t0 - timedelta(days=window_days)
    after_end = t0 + timedelta(days=after_days)
    before = sum(1 for e in events if e["cell"] == cell and before_start <= e["ts"] < t0)
    after = sum(1 for e in events if e["cell"] == cell and t0 <= e["ts"] < after_end)
    rate_b, rate_a = before / window_days, after / after_days
    change = round((rate_a - rate_b) / rate_b * 100, 1) if rate_b > 0 else None
    return {
        "status": "ok", "before_events": before, "after_events": after,
        "before_per_day": round(rate_b, 2), "after_per_day": round(rate_a, 2),
        "change_pct": change, "after_days": round(after_days, 1),
    }
