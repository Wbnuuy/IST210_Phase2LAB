"""
Polyglot Persistence Layer (Week 13-2 Extra Credit) for XYZ Urgent Care LOB App.

Combines three complementary persistence paradigms:
  1. Relational (SQL / 3NF via db.py): ACID system-of-record for patients, doctors,
     appointments, invoices, and line items.
  2. Document Store (MongoDB or local atomic JSON Document Store): Schema-flexible
     clinical triage/intake packets & append-only operational audit event stream.
  3. Key-Value Store (Redis or local TTL Key-Value Store): Sub-millisecond walk-in
     waiting queue, doctor availability cache, and TTL-governed KPI snapshots.
"""

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args, **kwargs):
        return False

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DOC_STORE_FILE = DATA_DIR / "nosql_documents.json"
KV_STORE_FILE = DATA_DIR / "kv_store.json"

_doc_lock = threading.Lock()
_kv_lock = threading.Lock()

try:
    from pymongo import MongoClient
except ImportError:
    MongoClient = None

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp_path.replace(path)


# ==============================================================================
# 1. DOCUMENT STORE (MongoDB or Local JSON Document Collections)
# ==============================================================================

class DocumentStore:
    """Manages schema-flexible clinical intake documents and audit event logs."""

    def __init__(self):
        self.backend = os.getenv("DOC_BACKEND", "local").strip().lower()
        self.mongo_uri = os.getenv("MONGODB_URI", "").strip()
        self.mongo_db_name = os.getenv("MONGODB_DB", "xyz_urgent_care_nosql").strip()
        self._mongo_db = None

        if self.backend == "mongodb" and self.mongo_uri and MongoClient is not None:
            try:
                client = MongoClient(self.mongo_uri, serverSelectionTimeoutMS=2500)
                client.admin.command("ping")
                self._mongo_db = client[self.mongo_db_name]
            except Exception:
                # Fall back safely to local document store if MongoDB is unreachable
                self.backend = "local"
                self._mongo_db = None
        else:
            self.backend = "local"

        self._seed_if_empty()

    def status_info(self) -> dict:
        if self.backend == "mongodb" and self._mongo_db is not None:
            return {
                "engine": "MongoDB (Document Store)",
                "mode": "cloud/server",
                "target": self.mongo_db_name,
            }
        return {
            "engine": "JSON Document Store (MongoDB-Compatible)",
            "mode": "local",
            "target": str(DOC_STORE_FILE.relative_to(BASE_DIR)) if DOC_STORE_FILE.is_relative_to(BASE_DIR) else str(DOC_STORE_FILE),
        }

    def _load_local(self) -> dict:
        if not DOC_STORE_FILE.exists():
            return {"clinical_intake_docs": [], "audit_event_stream": []}
        try:
            data = json.loads(DOC_STORE_FILE.read_text(encoding="utf-8"))
            data.setdefault("clinical_intake_docs", [])
            data.setdefault("audit_event_stream", [])
            return data
        except Exception:
            return {"clinical_intake_docs": [], "audit_event_stream": []}

    def _save_local(self, data: dict) -> None:
        _atomic_write_json(DOC_STORE_FILE, data)

    def _seed_if_empty(self) -> None:
        """Populate realistic heterogeneous clinical intake docs & audit events on first boot."""
        existing = self.get_collection("clinical_intake_docs", limit=1)
        if existing:
            return

        initial_intakes = [
            {
                "_id": "doc-intake-appt-21",
                "appointment_id": 21,
                "patient_id": 6,
                "visit_profile": "Orthopedic / Injury",
                "triage_priority": "Standard",
                "vitals": {"bp": "124/78", "hr": 76, "temp_f": 98.4, "spo2": 99},
                "injury_assessment": {
                    "anatomical_site": "Left Thumb (MCP Joint)",
                    "mechanism": "Fall on outstretched hand",
                    "pain_scale_1_10": 6,
                    "swelling_present": True,
                    "tetanus_up_to_date": True,
                },
                "allergies": ["Penicillin"],
                "created_at": "2026-12-07T12:45:00Z",
            },
            {
                "_id": "doc-intake-appt-22",
                "appointment_id": 22,
                "patient_id": 11,
                "visit_profile": "Respiratory / Infectious",
                "triage_priority": "Priority",
                "vitals": {"bp": "116/72", "hr": 94, "temp_f": 101.3, "spo2": 96},
                "respiratory_screen": {
                    "symptom_onset_days": 3,
                    "symptoms": ["Fever", "Dry Cough", "Sore Throat"],
                    "rapid_swabs_requested": ["Strep A", "Influenza A/B", "COVID-19"],
                    "isolation_mask_provided": True,
                },
                "allergies": ["None Known (NKDA)"],
                "created_at": "2026-12-07T14:05:00Z",
            },
            {
                "_id": "doc-intake-appt-23",
                "appointment_id": 23,
                "patient_id": 13,
                "visit_profile": "Dermatology / Allergic Reaction",
                "triage_priority": "Standard",
                "vitals": {"bp": "118/74", "hr": 82, "temp_f": 98.7, "spo2": 99},
                "allergy_reaction_details": {
                    "trigger_suspected": "New laundry detergent",
                    "airway_compromise": False,
                    "rash_distribution": ["Left Forearm", "Right Forearm"],
                },
                "allergies": ["Sulfa Drugs"],
                "created_at": "2026-12-06T15:50:00Z",
            },
        ]

        initial_events = [
            {
                "_id": "evt-seed-001",
                "event_type": "SYSTEM_POLYGLOT_INIT",
                "actor": "System Bootstrap",
                "entity": "PolyglotArchitecture",
                "entity_id": 0,
                "status": "COMMITTED",
                "details": {
                    "message": "Initialized 3-paradigm Polyglot Persistence (SQL + Document Store + Key-Value Cache)."
                },
                "timestamp": _utc_iso(),
            },
            {
                "_id": "evt-seed-002",
                "event_type": "CLINICAL_INTAKE_CAPTURED",
                "actor": "Front Desk Receptionist",
                "entity": "Appointment",
                "entity_id": 21,
                "status": "COMMITTED",
                "details": {"visit_profile": "Orthopedic / Injury", "triage_priority": "Standard"},
                "timestamp": "2026-12-07T12:45:00Z",
            },
            {
                "_id": "evt-seed-003",
                "event_type": "RECORD_FINALIZED",
                "actor": "Dr. Sarah Jenkins",
                "entity": "Appointment",
                "entity_id": 23,
                "status": "COMMITTED",
                "details": {"diagnosis": "Acute Contact Urticaria", "rule_3_verified": True},
                "timestamp": "2026-12-06T16:28:00Z",
            },
        ]

        if self.backend == "mongodb" and self._mongo_db is not None:
            self._mongo_db["clinical_intake_docs"].insert_many(initial_intakes)
            self._mongo_db["audit_event_stream"].insert_many(initial_events)
        else:
            with _doc_lock:
                data = self._load_local()
                data["clinical_intake_docs"] = initial_intakes
                data["audit_event_stream"] = initial_events
                self._save_local(data)

    def upsert_intake_doc(self, appointment_id: int, doc: dict) -> dict:
        doc_payload = dict(doc)
        doc_payload["_id"] = f"doc-intake-appt-{appointment_id}"
        doc_payload["appointment_id"] = int(appointment_id)
        doc_payload["updated_at"] = _utc_iso()
        doc_payload.setdefault("created_at", doc_payload["updated_at"])

        if self.backend == "mongodb" and self._mongo_db is not None:
            self._mongo_db["clinical_intake_docs"].replace_one(
                {"_id": doc_payload["_id"]}, doc_payload, upsert=True
            )
            return doc_payload

        with _doc_lock:
            data = self._load_local()
            docs = [d for d in data["clinical_intake_docs"] if d.get("appointment_id") != int(appointment_id)]
            docs.insert(0, doc_payload)
            data["clinical_intake_docs"] = docs
            self._save_local(data)
        return doc_payload

    def get_intake_by_appointment(self, appointment_id: int) -> dict | None:
        if self.backend == "mongodb" and self._mongo_db is not None:
            return self._mongo_db["clinical_intake_docs"].find_one({"appointment_id": int(appointment_id)})
        with _doc_lock:
            data = self._load_local()
            for d in data["clinical_intake_docs"]:
                if d.get("appointment_id") == int(appointment_id):
                    return d
        return None

    def log_audit_event(
        self,
        event_type: str,
        actor: str,
        entity: str,
        entity_id: int | str,
        status: str,
        details: dict | None = None,
    ) -> dict:
        event = {
            "_id": f"evt-{uuid.uuid4().hex[:10]}",
            "event_type": event_type,
            "actor": actor,
            "entity": entity,
            "entity_id": entity_id,
            "status": status,
            "details": details or {},
            "timestamp": _utc_iso(),
        }
        if self.backend == "mongodb" and self._mongo_db is not None:
            self._mongo_db["audit_event_stream"].insert_one(event)
            return event

        with _doc_lock:
            data = self._load_local()
            data["audit_event_stream"].insert(0, event)
            # Keep bounded recent history for clean UI rendering
            data["audit_event_stream"] = data["audit_event_stream"][:200]
            self._save_local(data)
        return event

    def get_collection(self, collection_name: str, limit: int = 50) -> list[dict]:
        if self.backend == "mongodb" and self._mongo_db is not None:
            cursor = self._mongo_db[collection_name].find().sort("_id", -1).limit(limit)
            return list(cursor)
        with _doc_lock:
            data = self._load_local()
            return list(data.get(collection_name, [])[:limit])

    def counts(self) -> dict:
        if self.backend == "mongodb" and self._mongo_db is not None:
            return {
                "clinical_intake_docs": self._mongo_db["clinical_intake_docs"].count_documents({}),
                "audit_event_stream": self._mongo_db["audit_event_stream"].count_documents({}),
            }
        with _doc_lock:
            data = self._load_local()
            return {
                "clinical_intake_docs": len(data.get("clinical_intake_docs", [])),
                "audit_event_stream": len(data.get("audit_event_stream", [])),
            }


# ==============================================================================
# 2. KEY-VALUE CACHE & WAITING QUEUE STORE (Redis or Local TTL KV Store)
# ==============================================================================

class KVStore:
    """Manages fast TTL-governed caches and the live digital walk-in waiting queue."""

    def __init__(self):
        self.backend = os.getenv("KV_BACKEND", "local").strip().lower()
        self.redis_url = os.getenv("REDIS_URL", "").strip()
        self._redis = None

        if self.backend == "redis" and self.redis_url and redis_lib is not None:
            try:
                client = redis_lib.from_url(self.redis_url, decode_responses=True, socket_timeout=2)
                client.ping()
                self._redis = client
            except Exception:
                self.backend = "local"
                self._redis = None
        else:
            self.backend = "local"

        self._seed_queue_if_empty()

    def status_info(self) -> dict:
        if self.backend == "redis" and self._redis is not None:
            return {
                "engine": "Redis (Key-Value Store)",
                "mode": "cloud/server",
                "target": self.redis_url.split("@")[-1],
            }
        return {
            "engine": "TTL Key-Value Store (Redis-Compatible)",
            "mode": "local",
            "target": str(KV_STORE_FILE.relative_to(BASE_DIR)) if KV_STORE_FILE.is_relative_to(BASE_DIR) else str(KV_STORE_FILE),
        }

    def _load_local(self) -> dict:
        if not KV_STORE_FILE.exists():
            return {"keys": {}, "stats": {"hits": 0, "misses": 0, "writes": 0}}
        try:
            data = json.loads(KV_STORE_FILE.read_text(encoding="utf-8"))
            data.setdefault("keys", {})
            data.setdefault("stats", {"hits": 0, "misses": 0, "writes": 0})
            return data
        except Exception:
            return {"keys": {}, "stats": {"hits": 0, "misses": 0, "writes": 0}}

    def _save_local(self, data: dict) -> None:
        _atomic_write_json(KV_STORE_FILE, data)

    def _seed_queue_if_empty(self) -> None:
        if self.get("clinic:waiting_queue") is not None:
            return
        initial_queue = [
            {
                "appointment_id": 21,
                "patient_name": "Ethan Kim",
                "doctor_name": "Dr. David Alvarez",
                "priority": "Standard",
                "checked_in_at": "12:45 PM",
                "room_status": "In Triage",
            },
            {
                "appointment_id": 22,
                "patient_name": "Harper Singh",
                "doctor_name": "Dr. Rachel Goldstein",
                "priority": "Priority",
                "checked_in_at": "02:05 PM",
                "room_status": "Waiting Room",
            },
        ]
        self.set("clinic:waiting_queue", initial_queue, ttl_seconds=86400)

    def get(self, key: str):
        if self.backend == "redis" and self._redis is not None:
            raw = self._redis.get(key)
            if raw is None:
                self._redis.hincrby("kv:stats", "misses", 1)
                return None
            self._redis.hincrby("kv:stats", "hits", 1)
            return json.loads(raw)

        with _kv_lock:
            data = self._load_local()
            entry = data["keys"].get(key)
            now = time.time()
            if entry is None or (entry.get("expires_at") and now > entry["expires_at"]):
                if entry is not None:
                    del data["keys"][key]
                data["stats"]["misses"] += 1
                self._save_local(data)
                return None
            data["stats"]["hits"] += 1
            self._save_local(data)
            return entry["value"]

    def set(self, key: str, value, ttl_seconds: int = 120) -> None:
        if self.backend == "redis" and self._redis is not None:
            self._redis.set(key, json.dumps(value, default=str), ex=ttl_seconds)
            self._redis.hincrby("kv:stats", "writes", 1)
            return

        with _kv_lock:
            data = self._load_local()
            now = time.time()
            data["keys"][key] = {
                "value": value,
                "ttl_seconds": ttl_seconds,
                "updated_at": _utc_iso(),
                "expires_at": now + ttl_seconds if ttl_seconds > 0 else None,
            }
            data["stats"]["writes"] += 1
            self._save_local(data)

    def delete(self, key: str) -> None:
        if self.backend == "redis" and self._redis is not None:
            self._redis.delete(key)
            return
        with _kv_lock:
            data = self._load_local()
            if key in data["keys"]:
                del data["keys"][key]
                self._save_local(data)

    def push_to_waiting_queue(self, entry: dict) -> None:
        queue = self.get("clinic:waiting_queue") or []
        queue = [item for item in queue if item.get("appointment_id") != entry.get("appointment_id")]
        queue.insert(0, entry)
        self.set("clinic:waiting_queue", queue[:25], ttl_seconds=86400)

    def remove_from_waiting_queue(self, appointment_id: int) -> None:
        queue = self.get("clinic:waiting_queue") or []
        updated = [item for item in queue if item.get("appointment_id") != int(appointment_id)]
        self.set("clinic:waiting_queue", updated, ttl_seconds=86400)

    def inspect_all(self) -> dict:
        if self.backend == "redis" and self._redis is not None:
            keys_out = []
            for k in self._redis.keys("*"):
                if k == "kv:stats":
                    continue
                ttl = self._redis.ttl(k)
                keys_out.append({"key": k, "ttl_remaining": ttl, "value": self._redis.get(k)})
            stats = self._redis.hgetall("kv:stats") or {"hits": 0, "misses": 0, "writes": 0}
            return {"keys": keys_out, "stats": stats}

        with _kv_lock:
            data = self._load_local()
            now = time.time()
            keys_out = []
            for k, entry in data["keys"].items():
                exp = entry.get("expires_at")
                remaining = int(max(0, exp - now)) if exp else -1
                if exp and now > exp:
                    continue
                keys_out.append({
                    "key": k,
                    "ttl_remaining": remaining,
                    "updated_at": entry.get("updated_at"),
                    "value": entry.get("value"),
                })
            return {"keys": keys_out, "stats": data.get("stats", {"hits": 0, "misses": 0, "writes": 0})}


# Singleton instances shared across Flask routes
doc_store = DocumentStore()
kv_store = KVStore()
