# NearMiss

**Fix the junction before the crash.** NearMiss turns riders' and pedestrians' phone sensors into an anonymous, live map of *near-misses* (sudden hard braking and swerves), so road authorities can find and fix dangerous spots before anyone is killed there.

Hackathon theme: **Theme 02, Protecting Two-Wheeler Riders and Pedestrians** (Road Safety Hackathon, IIT Madras CoERS).

**Live demo:** https://nearmiss-we8r.onrender.com
(free server: the first load after inactivity can take about a minute to wake). Phone page: https://nearmiss-we8r.onrender.com/rider

> **Honesty note.** The sensor detection and the API are real and live. The heatmap on first launch is filled with **simulated seed data** (every record has `source: "seed"`, and the dashboard shows a banner with the live-vs-simulated split). The detection thresholds are sensible starting values, not yet calibrated on real rides.

## The problem
Two-wheeler riders (46.2%) and pedestrians (20.6%) made up two-thirds of road deaths in 2024. Authorities mostly learn where a junction is dangerous *after* people die there, and crash reports are sparse and slow. Near-misses happen orders of magnitude more often than crashes, but nobody records them.

## How it works
```
 phone (rider page)               Flask API                    MongoDB              dashboard
 accelerometer + gyro + GPS  -->  validate, classify,   -->   events (2dsphere) --> Leaflet heatmap
 detects hard brake / swerve      round coords, store          interventions        top-5 list, before/after
```
1. **Detect (on the phone).** `templates/rider.html` reads motion sensors. A near-miss needs a sustained acceleration spike (>= 150 ms) while the user is actually moving, followed by a real speed drop or a fast swerve. Nothing is sent during normal riding.
2. **Validate (on the server).** `nearmiss/detector.py` re-classifies every event into severity 1-3 and rejects implausible ones (phone drops, handling). Thresholds live in one place, `nearmiss/config.py`, and are served to the phone via `/api/config`.
3. **Map.** `nearmiss/hotspots.py` bins events into ~55 m cells and scores them: severity x a recency weight that halves every 10 days, so a fixed junction cools down.
4. **Measure impact.** Log an intervention (zebra crossing, speed table, signal timing, etc.) on a hotspot; the dashboard shows the near-miss rate per day before vs after. This is the road-safety outcome metric.

## Privacy by design
One anonymous point per near-miss. No account, no device ID, no route history. Coordinates are rounded to ~11 m before storage. A basic per-IP rate limit protects the API.

## Run it (about 2 minutes)
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                                         # http://localhost:5000
```
- With no database configured it runs on an in-memory store and auto-seeds simulated data, so the demo works instantly.
- **MongoDB (recommended):** `docker compose up -d mongo`, then
  `MONGO_URI=mongodb://localhost:27017 python app.py` (Windows PowerShell: `$env:MONGO_URI="mongodb://localhost:27017"; python app.py`).
  Re-seed any time with `python -m nearmiss.seed`.
- **Tests:** `python -m pytest -q` (8 tests: classification, validation, ranking, impact maths, privacy, rate limit, API flow).

### Try it on a real phone
Phone motion sensors need **HTTPS**. Expose your laptop with a tunnel, e.g. `ngrok http 5000` or `cloudflared tunnel --url http://localhost:5000`, open `https://<tunnel-url>/rider` on the phone, choose a mode and tap **Start sensing**. On a laptop, use the **Simulate a near-miss** button, which sends a synthetic event through the same API. Live events appear on the dashboard (`/`) within seconds of a refresh.

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/events` | Submit a candidate near-miss (server classifies it) |
| GET | `/api/hotspots?days=30` | Ranked hotspots with counts, severity, peak hour |
| GET | `/api/heat?days=30` | Points for the heatmap |
| POST / GET | `/api/interventions` | Log a fix / list fixes with before-after impact |
| GET | `/api/config`, `/health` | Thresholds, status |

## Deployment (Render + MongoDB Atlas)
The app is one Flask service that serves both the API and the two web pages, so there is a single deployment.
1. Create a free MongoDB Atlas cluster, add a database user, and allow network access (`0.0.0.0/0` for a demo, since Render's free IPs change).
2. Push the repo to GitHub. On Render create a **Web Service** from the repo:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn "app:create_app()" --bind 0.0.0.0:$PORT --workers 1 --threads 4`
3. Add the environment variable `MONGO_URI` (your Atlas connection string; never commit it).
4. Open `/health`. It must show `"store":"mongodb"`. On first start the empty database is filled with the labelled simulated seed data.

Every push to `main` redeploys automatically. The live URL is HTTPS, so phone motion sensors work without a tunnel.

## Project layout
```
app.py               Flask app and routes
nearmiss/            config, detector, hotspots, store (Mongo + memory), seed
templates/           dashboard.html (map), rider.html (sensor capture)
tests/               pytest suite
docker-compose.yml   local MongoDB
```

## Limitations and next steps
- **Calibrate thresholds** on labelled rides per vehicle type and phone placement (the biggest open item).
- **Exposure normalisation:** impact is currently raw near-misses per day; a pilot should divide by trips passing through the cell.
- **Aggregation at scale:** hotspot scoring runs in Python for clarity; move it to a MongoDB aggregation pipeline for city-scale volumes.
- **Auth for the dashboard** (municipal logins) and an offline queue on the rider page.
- **Verification:** require several independent riders per cell before showing a hotspot, to resist spoofed events.