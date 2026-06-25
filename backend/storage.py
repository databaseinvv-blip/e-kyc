"""
storage.py — Persistence layer for the e-KYC backend.

Two backends, chosen automatically:
  * CLOUD  (on Cloud Run): files -> Google Cloud Storage, records -> Firestore.
  * LOCAL  (on your laptop): files -> ./uploads & ./reports, records -> a JSON
           file. This lets local development work without any GCP credentials.

Selection logic: if the GCS bucket env var (GCS_BUCKET) is set AND the google
client libraries import successfully, use CLOUD; otherwise use LOCAL.

Cloud auth: on Cloud Run we rely on the service account the service already
runs as (Application Default Credentials) — no key file needed.
"""
import os
import json
import datetime
from typing import Optional

BASE = os.path.dirname(os.path.abspath(__file__))
LOCAL_UPLOADS = os.path.join(BASE, "uploads")
LOCAL_REPORTS = os.path.join(BASE, "reports")
LOCAL_DB = os.path.join(BASE, "submissions_local.json")
os.makedirs(LOCAL_UPLOADS, exist_ok=True)
os.makedirs(LOCAL_REPORTS, exist_ok=True)

GCS_BUCKET = os.environ.get("GCS_BUCKET", "").strip()

# Try to set up cloud clients; fall back to local if anything is missing.
_USE_CLOUD = False
_db = None
_bucket = None

if GCS_BUCKET:
    try:
        from google.cloud import firestore, storage as gcs
        _db = firestore.Client()
        _bucket = gcs.Client().bucket(GCS_BUCKET)
        _USE_CLOUD = True
        print(f"[storage] CLOUD mode — bucket={GCS_BUCKET}")
    except Exception as e:
        print(f"[storage] Cloud init failed ({e}); using LOCAL mode")
else:
    print("[storage] GCS_BUCKET not set; using LOCAL mode")


def using_cloud() -> bool:
    return _USE_CLOUD


# ---------------------------------------------------------------------------
# File storage
# ---------------------------------------------------------------------------
def save_file(reference_id: str, kind: str, src_path: str,
              content_type: str = "image/jpeg") -> str:
    """
    Save a file (document/selfie/report) for a submission.
    Returns a storage path/key that can later be used to fetch it.
    `kind` is e.g. 'document', 'selfie', 'report'.
    """
    ext = os.path.splitext(src_path)[1] or ".bin"
    object_name = f"{reference_id}/{kind}{ext}"

    if _USE_CLOUD:
        blob = _bucket.blob(object_name)
        blob.upload_from_filename(src_path, content_type=content_type)
        return object_name  # key within the bucket

    # LOCAL: copy into uploads/reports so it persists across reloads.
    target_dir = LOCAL_REPORTS if kind == "report" else LOCAL_UPLOADS
    target_sub = os.path.join(target_dir, reference_id)
    os.makedirs(target_sub, exist_ok=True)
    target = os.path.join(target_sub, f"{kind}{ext}")
    with open(src_path, "rb") as s, open(target, "wb") as d:
        d.write(s.read())
    return target  # absolute local path


def get_file_bytes(stored_path: str) -> Optional[bytes]:
    """Fetch the raw bytes of a previously saved file."""
    if _USE_CLOUD:
        blob = _bucket.blob(stored_path)
        if not blob.exists():
            return None
        return blob.download_as_bytes()
    if os.path.exists(stored_path):
        with open(stored_path, "rb") as f:
            return f.read()
    return None


# ---------------------------------------------------------------------------
# Submission records
# ---------------------------------------------------------------------------
def _local_load() -> dict:
    if os.path.exists(LOCAL_DB):
        with open(LOCAL_DB, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _local_save(data: dict):
    with open(LOCAL_DB, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def save_submission(reference_id: str, record: dict):
    """Create or overwrite a submission record."""
    record["reference_id"] = reference_id
    record.setdefault("created_at", datetime.datetime.utcnow().isoformat())
    record["updated_at"] = datetime.datetime.utcnow().isoformat()

    if _USE_CLOUD:
        _db.collection("submissions").document(reference_id).set(record)
        return

    data = _local_load()
    data[reference_id] = record
    _local_save(data)


def update_submission(reference_id: str, fields: dict):
    """Patch specific fields on an existing submission (e.g. admin decision)."""
    fields["updated_at"] = datetime.datetime.utcnow().isoformat()
    if _USE_CLOUD:
        _db.collection("submissions").document(reference_id).update(fields)
        return
    data = _local_load()
    if reference_id in data:
        data[reference_id].update(fields)
        _local_save(data)


def get_submission(reference_id: str) -> Optional[dict]:
    if _USE_CLOUD:
        doc = _db.collection("submissions").document(reference_id).get()
        return doc.to_dict() if doc.exists else None
    return _local_load().get(reference_id)


def list_submissions() -> list:
    """All submissions, newest first."""
    if _USE_CLOUD:
        docs = (_db.collection("submissions")
                .order_by("created_at", direction="DESCENDING")
                .stream())
        return [d.to_dict() for d in docs]
    data = list(_local_load().values())
    data.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return data
