import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from flask import Flask, jsonify, render_template, request

from nearmiss import config
from nearmiss.detector import classify, validate_event
from nearmiss.hotspots import CELL_RE, cell_id, compute_hotspots, impact_for
from nearmiss.seed import seed
from nearmiss.store import get_store, utcnow

INTERVENTION_TYPES = ["Zebra crossing", "Speed breaker", "Signal timing / signage",
                      "Lighting", "Refuge island / barrier"]
RATE_LIMIT, RATE_WINDOW = 30, 60          # events per IP per minute


def create_app(store=None, auto_seed=True):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    store = store or get_store()
    if auto_seed and os.getenv("AUTO_SEED", "1") == "1" and store.count() == 0:
        seed(store)

    hits, lock = defaultdict(deque), threading.Lock()

    def rate_limited(ip):
        now = time.time()
        with lock:
            q = hits[ip]
            while q and now - q[0] > RATE_WINDOW:
                q.popleft()
            if len(q) >= RATE_LIMIT:
                return True
            q.append(now)
        return False

    def window(days):
        try:
            days = max(1, min(int(days), 365))
        except (TypeError, ValueError):
            days = 30
        return days, utcnow() - timedelta(days=days)

    @app.get("/")
    def dashboard():
        return render_template("dashboard.html", types=INTERVENTION_TYPES)

    @app.get("/rider")
    def rider():
        return render_template("rider.html")

    @app.get("/health")
    def health():
        return jsonify(status="ok", store=store.kind, events=store.count())

    @app.get("/api/config")
    def get_config():
        return jsonify(modes=config.MODES, swerve_yaw_deg_s=config.SWERVE_YAW_DEG_S,
                       cooldown_s=config.COOLDOWN_S, center=config.DEFAULT_CENTER)

    @app.post("/api/events")
    def post_event():
        if rate_limited(request.remote_addr or "?"):
            return jsonify(error="rate limit exceeded"), 429
        try:
            ev = validate_event(request.get_json(silent=True))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        sev = classify(ev["mode"], ev["peak_accel"], ev["speed_before"],
                       ev["speed_drop"], ev["yaw_rate"])
        if sev == 0:
            return jsonify(accepted=False, reason="below near-miss thresholds"), 200
        lat = round(ev["lat"], config.COORD_DECIMALS)
        lon = round(ev["lon"], config.COORD_DECIMALS)
        store.insert_event({
            "ts": utcnow(), "lat": lat, "lon": lon,
            "location": {"type": "Point", "coordinates": [lon, lat]},
            "cell": cell_id(lat, lon), "mode": ev["mode"], "severity": sev,
            "peak_accel": round(ev["peak_accel"], 2),
            "speed_before": round(ev["speed_before"], 2),
            "speed_drop": round(ev["speed_drop"], 2),
            "yaw_rate": round(ev["yaw_rate"], 1), "source": "live",
        })                                   # no device id, no trail: one anonymous point
        return jsonify(accepted=True, severity=sev), 201

    @app.get("/api/hotspots")
    def hotspots():
        days, since = window(request.args.get("days", 30))
        events = store.events_since(since)
        spots = compute_hotspots(events, utcnow(), top=10)
        live = sum(1 for e in events if e.get("source") == "live")
        return jsonify(days=days, total_events=len(events), live_events=live,
                       simulated_events=len(events) - live, hotspots=spots)

    @app.get("/api/heat")
    def heat():
        _, since = window(request.args.get("days", 30))
        return jsonify([[e["lat"], e["lon"], e["severity"]] for e in store.events_since(since)])

    @app.post("/api/interventions")
    def add_intervention():
        body = request.get_json(silent=True) or {}
        cid, kind = str(body.get("cell", "")), str(body.get("type", "")).strip()[:60]
        if not CELL_RE.match(cid) or not kind:
            return jsonify(error="cell and type are required"), 400
        store.add_intervention({"cell": cid, "type": kind,
                                "note": str(body.get("note", ""))[:200],
                                "ts": utcnow(), "source": "live"})
        return jsonify(ok=True), 201

    @app.get("/api/interventions")
    def interventions():
        now = utcnow()
        out = []
        for iv in store.interventions():
            events = store.events_since(iv["ts"] - timedelta(days=15))
            out.append({"cell": iv["cell"], "type": iv["type"], "note": iv.get("note", ""),
                        "date": iv["ts"].date().isoformat(),
                        "simulated": iv.get("source") == "seed",
                        "impact": impact_for(iv, events, now)})
        return jsonify(out)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
