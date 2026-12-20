"""Simulated demo data. Every seeded record carries source="seed" so the dashboard can
always tell simulated events apart from live ones. Nothing here claims to be real."""
import math
import random
from datetime import timedelta

from .config import MODES, DEFAULT_CENTER, UTC_OFFSET_MIN, COORD_DECIMALS
from .detector import classify
from .hotspots import cell_id
from .store import utcnow

# (name, lat offset, lon offset, near-misses/day before, after intervention)
HOTSPOTS = [
    ("A", +0.006, -0.010, 3.0, 1.0),    # gets the simulated intervention
    ("B", -0.012, +0.008, 2.6, 2.6),
    ("C", +0.015, +0.012, 2.0, 2.0),
    ("D", -0.004, -0.015, 1.6, 1.6),
    ("E", +0.002, +0.004, 1.3, 1.3),
    ("F", -0.016, -0.006, 1.0, 1.0),
    ("G", +0.010, -0.002, 0.7, 0.7),
    ("H", -0.008, +0.016, 0.5, 0.5),
]
INTERVENTION_DAYS_AGO = 21


def _poisson(rng, lam):
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _make_event(rng, lat, lon, ts):
    mode = "two_wheeler" if rng.random() < 0.75 else "pedestrian"
    t = MODES[mode]
    ratio = 1 + abs(rng.gauss(0, 0.55))
    peak = t["min_peak_accel"] * ratio
    if mode == "two_wheeler":
        speed_before = rng.uniform(5, 14)
        drop = rng.uniform(t["min_speed_drop"], max(t["min_speed_drop"], speed_before))
    else:
        speed_before = rng.uniform(1.0, 2.2)
        drop = rng.uniform(t["min_speed_drop"], max(t["min_speed_drop"], speed_before))
    sev = classify(mode, peak, speed_before, drop)
    if sev == 0:
        return None
    return {
        "ts": ts, "lat": round(lat, COORD_DECIMALS), "lon": round(lon, COORD_DECIMALS),
        "location": {"type": "Point", "coordinates": [round(lon, COORD_DECIMALS), round(lat, COORD_DECIMALS)]},
        "cell": cell_id(lat, lon), "mode": mode, "severity": sev,
        "peak_accel": round(peak, 2), "speed_before": round(speed_before, 2),
        "speed_drop": round(drop, 2), "yaw_rate": 0.0, "source": "seed",
    }


def _random_ts(rng, now, days_ago):
    peak = rng.random() < 0.55
    hour = rng.choice([8, 9, 17, 18, 19]) if peak else rng.randint(6, 22)
    base = (now - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
    return base + timedelta(hours=hour, minutes=rng.randint(0, 59) - UTC_OFFSET_MIN)


def seed(store, days=60, rng_seed=7):
    rng = random.Random(rng_seed)
    now = utcnow()
    store.clear_source("seed")
    clat, clon = DEFAULT_CENTER
    docs = []
    for d in range(days, -1, -1):
        for _, dlat, dlon, before, after in HOTSPOTS:
            lam = before if d > INTERVENTION_DAYS_AGO else after
            for _ in range(_poisson(rng, lam)):
                ts = _random_ts(rng, now, d)
                if ts > now:
                    continue
                ev = _make_event(rng, clat + dlat + rng.gauss(0, 0.0002),
                                 clon + dlon + rng.gauss(0, 0.0002), ts)
                if ev:
                    docs.append(ev)
        for _ in range(_poisson(rng, 4)):                # scattered background
            ts = _random_ts(rng, now, d)
            if ts > now:
                continue
            ev = _make_event(rng, clat + rng.uniform(-0.02, 0.02),
                             clon + rng.uniform(-0.02, 0.02), ts)
            if ev:
                docs.append(ev)
    store.insert_many(docs)
    _, dlat, dlon, _, _ = HOTSPOTS[0]
    store.add_intervention({
        "cell": cell_id(clat + dlat, clon + dlon), "type": "Zebra crossing + speed table",
        "note": "Simulated intervention for the demo",
        "ts": now - timedelta(days=INTERVENTION_DAYS_AGO), "source": "seed",
    })
    return len(docs)


if __name__ == "__main__":
    from .store import get_store
    s = get_store()
    print(f"Seeded {seed(s)} simulated events into the {s.kind} store")
