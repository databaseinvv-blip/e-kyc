"""
main.py — FastAPI backend for the e-KYC prototype.

Tester-facing endpoints (used by the capture flow):
  POST /api/session        -> create a session, returns reference id
  GET  /api/session/{ref}  -> status only (laptop polls; NO scores exposed)
  POST /api/document       -> upload document image, run OCR
  POST /api/verify         -> upload selfie frames, run face match + liveness
  POST /api/submit         -> finalize: build report, persist everything

Admin-facing endpoints (internal review; protection TODO):
  GET   /api/admin/submissions          -> list all submissions
  GET   /api/admin/submissions/{ref}    -> one submission's full detail
  GET   /api/admin/file/{ref}/{kind}    -> stream document/selfie/report
  POST  /api/admin/submissions/{ref}/decision -> approve / reject

Design notes:
  * The tester only ever learns that their KYC was submitted — never the
    scores, decision, or PDF. All verification detail is for admins only.
  * Persistence is handled by storage.py (Cloud Storage + Firestore in the
    cloud; local files + JSON on a laptop).
"""
import os
import json
import uuid
import hmac
from fastapi import (FastAPI, UploadFile, File, Form, HTTPException, Body,
                     Header, Query, Depends)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

import ocr
import face
import report as report_mod
import storage

BASE = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(BASE, "tmp")
os.makedirs(TMP, exist_ok=True)

app = FastAPI(title="e-KYC Prototype API")

# Allowed browser origins (CORS). Set ALLOWED_ORIGINS to a comma-separated list
# of your real frontends in production, e.g.:
#   ALLOWED_ORIGINS=https://e-kyc.vercel.app
# If unset, we fall back to localhost dev origins. Use ALLOWED_ORIGINS=* only
# as a deliberate, temporary escape hatch — it lets ANY site call this API.
_DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
_origins_env = os.environ.get("ALLOWED_ORIGINS", _DEFAULT_ORIGINS).strip()
if _origins_env == "*":
    ALLOWED_ORIGINS = ["*"]
else:
    ALLOWED_ORIGINS = [o.strip() for o in _origins_env.split(",") if o.strip()]
print(f"[cors] allowed origins: {ALLOWED_ORIGINS}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Admin authentication
#
# All /api/admin/* endpoints require a shared secret, set via the ADMIN_TOKEN
# env var. The token may be supplied as the `X-Admin-Token` header (used by the
# admin page's fetch calls) or as a `?token=` query param (needed for <img> and
# PDF links, which the browser can't attach headers to).
#
# If ADMIN_TOKEN is unset the admin API is disabled (fails closed) rather than
# left open. Set it before exposing the service:
#   gcloud run services update ekyc-backend --set-env-vars ADMIN_TOKEN=<secret>
#
# NOTE: query-param tokens can show up in access logs / Referer headers. For a
# prototype that's acceptable; a hardened build should use proper sessions.
# ---------------------------------------------------------------------------
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "").strip()


def require_admin(x_admin_token: str = Header(None),
                  token: str = Query(None)):
    if not ADMIN_TOKEN:
        raise HTTPException(503, "Admin API disabled: ADMIN_TOKEN not set")
    provided = x_admin_token or token or ""
    # Constant-time compare to avoid leaking the token via timing.
    if not hmac.compare_digest(provided, ADMIN_TOKEN):
        raise HTTPException(401, "Invalid or missing admin token")


STATUS_CREATED = "created"
STATUS_DOCUMENT = "document"
STATUS_VERIFYING = "verifying"
STATUS_COMPLETE = "complete"


def _tmp_dir(ref: str) -> str:
    d = os.path.join(TMP, ref)
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Tester-facing flow
#
# In-progress session state lives in persistent storage (storage.get_session
# / update_session), NOT in process memory, so a session survives a backend
# restart and can be continued by any Cloud Run instance. Captured images are
# uploaded to shared storage at each step and re-fetched locally when needed.
# ---------------------------------------------------------------------------
@app.post("/api/session")
def create_session():
    ref = uuid.uuid4().hex[:12]
    storage.save_session(ref, {"reference_id": ref, "status": STATUS_CREATED})
    return {"reference_id": ref, "status": STATUS_CREATED}


@app.get("/api/session/{reference_id}")
def get_session(reference_id: str):
    """
    Status only. Deliberately does NOT return scores or decision — the tester
    must not see verification details. Used by the laptop to know when the
    phone has finished so it can show the 'submitted' screen.
    """
    sess = storage.get_session(reference_id)
    if sess:
        return {"reference_id": reference_id, "status": sess.get("status", STATUS_CREATED)}
    # Session cleared after submit: report complete if a submission exists.
    if storage.get_submission(reference_id):
        return {"reference_id": reference_id, "status": STATUS_COMPLETE}
    raise HTTPException(404, "Unknown session")


@app.post("/api/document")
async def upload_document(reference_id: str = Form(...),
                          doc_type: str = Form(...),
                          file: UploadFile = File(...)):
    if not storage.get_session(reference_id):
        raise HTTPException(404, "Unknown session")
    sdir = _tmp_dir(reference_id)
    doc_path = os.path.join(sdir, "document.jpg")
    with open(doc_path, "wb") as f:
        f.write(await file.read())

    data = ocr.extract_document(doc_path, doc_type)
    # Upload to shared storage so any instance can re-read it later.
    doc_key = storage.save_file(reference_id, "document", doc_path, "image/jpeg")
    storage.update_session(reference_id, {
        "doc_data": data,
        "doc_key": doc_key,
        "status": STATUS_DOCUMENT,
    })
    # Return only minimal acknowledgement (no decision involved here).
    return {"ok": True}


@app.post("/api/verify")
async def verify(reference_id: str = Form(...),
                 frames: list[UploadFile] = File(...),
                 challenges: str = Form(None)):
    sess = storage.get_session(reference_id)
    if not sess:
        raise HTTPException(404, "Unknown session")
    if "doc_key" not in sess:
        raise HTTPException(400, "Upload document first")

    # Active-liveness metadata from the browser (which challenges were issued
    # and whether the client believed they passed). Stored for the admin and
    # for the backend re-verification step (added later in the hybrid build).
    liveness_challenges = None
    if challenges:
        try:
            liveness_challenges = json.loads(challenges)
        except (ValueError, TypeError):
            liveness_challenges = None

    storage.update_session(reference_id, {"status": STATUS_VERIFYING})
    sdir = _tmp_dir(reference_id)
    frame_paths = []
    for i, fr in enumerate(frames):
        p = os.path.join(sdir, f"frame_{i}.jpg")
        with open(p, "wb") as f:
            f.write(await fr.read())
        frame_paths.append(p)

    selfie_path = os.path.join(sdir, "selfie.jpg")
    with open(frame_paths[-1], "rb") as src, open(selfie_path, "wb") as dst:
        dst.write(src.read())

    # The document image may have been captured on a different instance;
    # fetch it from shared storage if it isn't on this instance's disk.
    doc_local = os.path.join(sdir, "document.jpg")
    if not os.path.exists(doc_local):
        storage.localize(sess["doc_key"], doc_local)

    liveness = face.check_liveness(frame_paths)
    face_result = face.match_faces(doc_local, selfie_path)

    selfie_key = storage.save_file(reference_id, "selfie", selfie_path, "image/jpeg")
    storage.update_session(reference_id, {
        "selfie_key": selfie_key,
        "liveness": liveness,
        "face_result": face_result,
        "liveness_challenges": liveness_challenges,
    })
    # NOTE: results are NOT returned to the tester.
    return {"ok": True}


@app.post("/api/submit")
def submit(reference_id: str = Form(...)):
    """
    Finalize the session: generate the PDF report, persist the record to
    storage, and clear the working session. Returns only a simple
    acknowledgement to the tester.
    """
    sess = storage.get_session(reference_id)
    if not sess:
        raise HTTPException(404, "Unknown session")
    for r in ["doc_data", "face_result", "liveness", "doc_key", "selfie_key"]:
        if r not in sess:
            raise HTTPException(400, f"Missing step: {r}")

    # Ensure both images are on local disk (re-fetch from shared storage if
    # this instance didn't capture them) so the report can embed them.
    sdir = _tmp_dir(reference_id)
    doc_local = os.path.join(sdir, "document.jpg")
    selfie_local = os.path.join(sdir, "selfie.jpg")
    if not os.path.exists(doc_local):
        storage.localize(sess["doc_key"], doc_local)
    if not os.path.exists(selfie_local):
        storage.localize(sess["selfie_key"], selfie_local)

    # Build the PDF into a temp file.
    pdf_path = os.path.join(sdir, "report.pdf")
    report_mod.generate_report(
        pdf_path,
        doc_data=sess["doc_data"],
        face_result=sess["face_result"],
        liveness=sess["liveness"],
        doc_image=doc_local,
        selfie_image=selfie_local,
        reference_id=reference_id,
    )

    # Auto verification outcome (face match + liveness). This is the SYSTEM
    # result; the admin can still override via approve/reject.
    auto_pass = bool(sess["face_result"].get("match") and sess["liveness"].get("live"))

    # The images are already in shared storage from earlier steps; just store
    # the report and reuse the existing image keys.
    report_key = storage.save_file(reference_id, "report", pdf_path, "application/pdf")

    # Persist the record.
    storage.save_submission(reference_id, {
        "document_type": sess["doc_data"].get("document_type"),
        "name": sess["doc_data"].get("name"),
        "ic_number": sess["doc_data"].get("ic_number"),
        "passport_number": sess["doc_data"].get("passport_number"),
        "nationality": sess["doc_data"].get("nationality"),
        "face_match": sess["face_result"].get("match"),
        "face_score": sess["face_result"].get("score"),
        "liveness": sess["liveness"].get("live"),
        "motion_score": sess["liveness"].get("motion_score"),
        "liveness_challenges": sess.get("liveness_challenges"),
        "auto_result": "PASS" if auto_pass else "FAIL",
        "admin_decision": "pending",   # pending | approved | rejected
        "files": {"document": sess["doc_key"], "selfie": sess["selfie_key"],
                  "report": report_key},
    })

    # Clear the working session — it's been finalized.
    storage.delete_session(reference_id)
    return {"ok": True, "reference_id": reference_id}


# ---------------------------------------------------------------------------
# Admin-facing endpoints  (TODO: protect these before any real use)
# ---------------------------------------------------------------------------
@app.get("/api/admin/submissions", dependencies=[Depends(require_admin)])
def admin_list():
    return {"submissions": storage.list_submissions()}


@app.get("/api/admin/submissions/{reference_id}",
         dependencies=[Depends(require_admin)])
def admin_detail(reference_id: str):
    rec = storage.get_submission(reference_id)
    if not rec:
        raise HTTPException(404, "Not found")
    return rec


@app.get("/api/admin/file/{reference_id}/{kind}",
         dependencies=[Depends(require_admin)])
def admin_file(reference_id: str, kind: str):
    rec = storage.get_submission(reference_id)
    if not rec:
        raise HTTPException(404, "Submission not found")
    key = rec.get("files", {}).get(kind)
    if not key:
        raise HTTPException(404, f"No {kind} file")
    data = storage.get_file_bytes(key)
    if data is None:
        raise HTTPException(404, "File missing in storage")
    media = "application/pdf" if kind == "report" else "image/jpeg"
    disp = f'inline; filename="{reference_id}_{kind}"'
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": disp})


@app.post("/api/admin/submissions/{reference_id}/decision",
          dependencies=[Depends(require_admin)])
def admin_decision(reference_id: str, decision: str = Body(..., embed=True)):
    if decision not in ("approved", "rejected", "pending"):
        raise HTTPException(400, "decision must be approved|rejected|pending")
    if not storage.get_submission(reference_id):
        raise HTTPException(404, "Not found")
    storage.update_submission(reference_id, {"admin_decision": decision})
    return {"ok": True, "reference_id": reference_id, "admin_decision": decision}


@app.get("/")
def health():
    return {"status": "ok", "service": "e-KYC Prototype API",
            "storage": "cloud" if storage.using_cloud() else "local"}
