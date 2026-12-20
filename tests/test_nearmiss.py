import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["AUTO_SEED"] = "0"

import pytest

from app import create_app
from nearmiss.detector import classify, validate_event
from nearmiss.hotspots import cell_id, compute_hotspots, impact_for
from nearmiss.seed import seed
from nearmiss.store import MemoryStore, utcnow


def test_classify_thresholds():
    assert classify("two_wheeler", 5.0, 9.0, 4.0) == 1
    assert classify("two_wheeler", 7.0, 9.0, 5.0) == 2
    assert classify("two_wheeler", 9.0, 9.0, 6.0) == 3
    assert classify("two_wheeler", 3.0, 9.0, 4.0) == 0          # spike too small
    assert classify("two_wheeler", 6.0, 1.0, 0.5) == 0          # barely moving: phone being handled
    assert classify("two_wheeler", 6.0, 9.0, 0.5) == 0          # spike but no brake or swerve
    assert classify("two_wheeler", 6.0, 9.0, 0.5, yaw_rate=120) >= 1   # swerve counts
    assert classify("two_wheeler", 50.0, 9.0, 8.0) == 0         # implausible: drop or crash


def test_validation_rejects_bad_input():
    good = dict(mode="two_wheeler", lat=20.3, lon=85.8, peak_accel=6, speed_before=8, speed_drop=4)
    assert validate_event(good)["lat"] == 20.3
    for bad in (dict(good, mode="car"), dict(good, lat=200), dict(good, peak_accel="x"),
                dict(good, speed_before=float("nan"))):
        with pytest.raises(ValueError):
            validate_event(bad)
    with pytest.raises(ValueError):
        validate_event(["not", "a", "dict"])


def _ev(lat, lon, sev, age_days, now):
    return {"cell": cell_id(lat, lon), "severity": sev, "ts": now - timedelta(days=age_days),
            "hour": 18, "mode": "two_wheeler"}


def test_ranking_and_recency_decay():
    now = utcnow()
    old_bad = [_ev(20.30, 85.80, 3, 40, now) for _ in range(5)]
    fresh = [_ev(20.31, 85.81, 2, 1, now) for _ in range(4)]
    spots = compute_hotspots(old_bad + fresh, now)
    assert spots[0]["id"] == cell_id(20.31, 85.81)       # fresh beats stale
    assert spots[0]["rank"] == 1 and spots[0]["peak_hour"] == "18:00-19:00"


def test_impact_before_after():
    now = utcnow()
    t0 = now - timedelta(days=14)
    events = [_ev(20.3, 85.8, 1, 20, now) for _ in range(28)] + [_ev(20.3, 85.8, 1, 5, now) for _ in range(14)]
    res = impact_for({"cell": cell_id(20.3, 85.8), "ts": t0}, events, now)
    assert res["before_per_day"] == 2.0 and res["after_per_day"] == 1.0 and res["change_pct"] == -50.0
    assert impact_for({"cell": "1_1", "ts": now}, events, now)["status"] == "too_early"


@pytest.fixture()
def client():
    return create_app(MemoryStore(), auto_seed=False).test_client()


def test_api_flow(client):
    payload = dict(mode="two_wheeler", lat=20.2961, lon=85.8245, peak_accel=7.0,
                   speed_before=9, speed_drop=5)
    r = client.post("/api/events", json=payload)
    assert r.status_code == 201 and r.get_json()["severity"] == 2
    assert client.post("/api/events", json=dict(payload, peak_accel=1)).get_json()["accepted"] is False
    assert client.post("/api/events", json=dict(payload, mode="x")).status_code == 400
    h = client.get("/api/hotspots?days=7").get_json()
    assert h["live_events"] == 1 and h["hotspots"][0]["events"] == 1
    assert client.get("/api/heat").get_json()[0][2] == 2
    assert client.post("/api/interventions", json={"cell": "bad", "type": "x"}).status_code == 400
    assert client.post("/api/interventions", json={"cell": h["hotspots"][0]["id"], "type": "Zebra crossing"}).status_code == 201


def test_privacy_no_identifier_and_rounded_coords(client):
    client.post("/api/events", json=dict(mode="pedestrian", lat=20.296123456, lon=85.824567891,
                                         peak_accel=4.0, speed_before=1.5, speed_drop=1.2))
    spot = client.get("/api/hotspots").get_json()["hotspots"][0]
    assert spot["events"] == 1
    heat = client.get("/api/heat").get_json()[0]
    assert heat[0] == 20.2961 and heat[1] == 85.8246


def test_rate_limit(client):
    payload = dict(mode="two_wheeler", lat=20.3, lon=85.8, peak_accel=6, speed_before=8, speed_drop=4)
    codes = [client.post("/api/events", json=payload).status_code for _ in range(32)]
    assert codes.count(429) >= 2


def test_seed_produces_ranked_hotspots_and_intervention_effect():
    store = MemoryStore()
    n = seed(store)
    assert n > 400
    app = create_app(store, auto_seed=False).test_client()
    h = app.get("/api/hotspots?days=61").get_json()
    assert h["live_events"] == 0 and h["simulated_events"] == n
    iv = app.get("/api/interventions").get_json()[0]
    assert iv["simulated"] and iv["impact"]["change_pct"] < -40
