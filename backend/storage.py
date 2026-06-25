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
LOCAL_SESSIONS_DB = os.path.join(BASE, "sessions_local.json")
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


def localize(stored_key: str, dest_path: str) -> Optional[str]:
    """
    Ensure a previously saved file is available on the local disk at
    dest_path, downloading from cloud storage if needed. Returns dest_path,
    or None if the source is missing. Used between flow steps so any instance
    can re-read images the previous step uploaded.
    """
    data = get_file_bytes(stored_key)
    if data is None:
        return None
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with open(dest_path, "wb") as f:
        f.write(data)
    return dest_path


# ---------------------------------------------------------------------------
# Submission records
# ---------------------------------------------------------------------------
def _json_load(path: str) -> dict:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _json_save(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)


def _local_load() -> dict:
    return _json_load(LOCAL_DB)


def _local_save(data: dict):
    _json_save(LOCAL_DB, data)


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


# ---------------------------------------------------------------------------
# In-progress session state
#
# Holds the working data for a capture that hasn't been finalized yet (OCR
# result, storage keys for the captured images, status). Kept in the SAME
# persistent backend as submissions so a session survives a backend restart
# and can be resumed by ANY Cloud Run instance — not just the one that started
# it. Cleared on submit.
# ---------------------------------------------------------------------------
def save_session(reference_id: str, data: dict):
    """Create or overwrite the working state for a session."""
    data["reference_id"] = reference_id
    data.setdefault("created_at", datetime.datetime.utcnow().isoformat())
    data["updated_at"] = datetime.datetime.utcnow().isoformat()
    if _USE_CLOUD:
        _db.collection("sessions").document(reference_id).set(data)
        return
    d = _json_load(LOCAL_SESSIONS_DB)
    d[reference_id] = data
    _json_save(LOCAL_SESSIONS_DB, d)


def update_session(reference_id: str, fields: dict):
    """Merge fields into an existing session's working state."""
    fields["updated_at"] = datetime.datetime.utcnow().isoformat()
    if _USE_CLOUD:
        _db.collection("sessions").document(reference_id).set(fields, merge=True)
        return
    d = _json_load(LOCAL_SESSIONS_DB)
    if reference_id in d:
        d[reference_id].update(fields)
    else:
        fields["reference_id"] = reference_id
        d[reference_id] = fields
    _json_save(LOCAL_SESSIONS_DB, d)


def get_session(reference_id: str) -> Optional[dict]:
    if _USE_CLOUD:
        doc = _db.collection("sessions").document(reference_id).get()
        return doc.to_dict() if doc.exists else None
    return _json_load(LOCAL_SESSIONS_DB).get(reference_id)


def delete_session(reference_id: str):
    """Remove the working state once the session is finalized."""
    if _USE_CLOUD:
        _db.collection("sessions").document(reference_id).delete()
        return
    d = _json_load(LOCAL_SESSIONS_DB)
    if reference_id in d:
        del d[reference_id]
        _json_save(LOCAL_SESSIONS_DB, d)
