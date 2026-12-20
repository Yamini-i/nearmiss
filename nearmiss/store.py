"""Storage layer. MongoDB when MONGO_URI is set and reachable, otherwise an in-memory
store so the demo still runs with zero setup."""
import os
import threading
from datetime import datetime, timezone, timedelta

from .config import UTC_OFFSET_MIN


def local_hour(ts):
    return (ts + timedelta(minutes=UTC_OFFSET_MIN)).hour


class MemoryStore:
    kind = "memory"

    def __init__(self):
        self._events, self._interventions = [], []
        self._lock = threading.Lock()

    def insert_event(self, doc):
        doc = dict(doc, hour=local_hour(doc["ts"]))
        with self._lock:
            self._events.append(doc)

    def insert_many(self, docs):
        for d in docs:
            self.insert_event(d)

    def events_since(self, since):
        with self._lock:
            return [dict(e) for e in self._events if e["ts"] >= since]

    def count(self):
        return len(self._events)

    def clear_source(self, source):
        with self._lock:
            self._events = [e for e in self._events if e.get("source") != source]
            self._interventions = [i for i in self._interventions if i.get("source") != source]

    def add_intervention(self, doc):
        with self._lock:
            self._interventions.append(dict(doc))

    def interventions(self):
        with self._lock:
            return [dict(i) for i in self._interventions]


class MongoStore:
    kind = "mongodb"

    def __init__(self, uri, db="nearmiss"):
        from pymongo import MongoClient, ASCENDING, GEOSPHERE
        self.client = MongoClient(uri, tz_aware=True, serverSelectionTimeoutMS=2500)
        self.client.admin.command("ping")           # fail fast if unreachable
        self.db = self.client[db]
        self.events = self.db.events
        self.ivs = self.db.interventions
        self.events.create_index([("ts", ASCENDING)])
        self.events.create_index([("location", GEOSPHERE)])
        self.events.create_index([("cell", ASCENDING), ("ts", ASCENDING)])

    def insert_event(self, doc):
        self.events.insert_one(dict(doc, hour=local_hour(doc["ts"])))

    def insert_many(self, docs):
        docs = [dict(d, hour=local_hour(d["ts"])) for d in docs]
        if docs:
            self.events.insert_many(docs)

    def events_since(self, since):
        return list(self.events.find({"ts": {"$gte": since}}, {"_id": 0}))

    def count(self):
        return self.events.estimated_document_count()

    def clear_source(self, source):
        self.events.delete_many({"source": source})
        self.ivs.delete_many({"source": source})

    def add_intervention(self, doc):
        self.ivs.insert_one(dict(doc))

    def interventions(self):
        return list(self.ivs.find({}, {"_id": 0}))


def get_store():
    uri = os.getenv("MONGO_URI")
    if uri:
        try:
            return MongoStore(uri)
        except Exception as exc:  # noqa: BLE001
            print(f"[nearmiss] MongoDB unavailable ({exc}); using in-memory store")
    return MemoryStore()


def utcnow():
    return datetime.now(timezone.utc)
