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
import uuid
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Body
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # prototype only; lock down to your Vercel domain later
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory working state for in-progress sessions (capture stage only).
# Final results live in persistent storage, not here.
SESSIONS = {}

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
# ---------------------------------------------------------------------------
@app.post("/api/session")
def create_session():
    ref = uuid.uuid4().hex[:12]
    SESSIONS[ref] = {"reference_id": ref, "status": STATUS_CREATED}
    _tmp_dir(ref)
    return {"reference_id": ref, "status": STATUS_CREATED}


@app.get("/api/session/{reference_id}")
def get_session(reference_id: str):
    """
    Status only. Deliberately does NOT return scores or decision — the tester
    must not see verification details. Used by the laptop to know when the
    phone has finished so it can show the 'submitted' screen.
    """
    sess = SESSIONS.get(reference_id)
    if not sess:
        # Could be a finished+persisted session; report complete if it exists.
        if storage.get_submission(reference_id):
            return {"reference_id": reference_id, "status": STATUS_COMPLETE}
        raise HTTPException(404, "Unknown session")
    return {"reference_id": reference_id, "status": sess.get("status", STATUS_CREATED)}


@app.post("/api/document")
async def upload_document(reference_id: str = Form(...),
                          doc_type: str = Form(...),
                          file: UploadFile = File(...)):
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sdir = _tmp_dir(reference_id)
    doc_path = os.path.join(sdir, "document.jpg")
    with open(doc_path, "wb") as f:
        f.write(await file.read())

    data = ocr.extract_document(doc_path, doc_type)
    SESSIONS[reference_id]["doc_data"] = data
    SESSIONS[reference_id]["doc_image"] = doc_path
    SESSIONS[reference_id]["status"] = STATUS_DOCUMENT
    # Return only minimal acknowledgement (no decision involved here).
    return {"ok": True}


@app.post("/api/verify")
async def verify(reference_id: str = Form(...),
                 frames: list[UploadFile] = File(...)):
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sess = SESSIONS[reference_id]
    if "doc_image" not in sess:
        raise HTTPException(400, "Upload document first")

    sess["status"] = STATUS_VERIFYING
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

    liveness = face.check_liveness(frame_paths)
    face_result = face.match_faces(sess["doc_image"], selfie_path)

    sess["selfie_image"] = selfie_path
    sess["liveness"] = liveness
    sess["face_result"] = face_result
    # NOTE: results are NOT returned to the tester.
    return {"ok": True}


@app.post("/api/submit")
def submit(reference_id: str = Form(...)):
    """
    Finalize the session: generate the PDF report, persist the images +
    report + record to storage, and clear the working session. Returns only
    a simple acknowledgement to the tester.
    """
    sess = SESSIONS.get(reference_id)
    if not sess:
        raise HTTPException(404, "Unknown session")
    for r in ["doc_data", "face_result", "liveness", "doc_image", "selfie_image"]:
        if r not in sess:
            raise HTTPException(400, f"Missing step: {r}")

    # Build the PDF into a temp file.
    sdir = _tmp_dir(reference_id)
    pdf_path = os.path.join(sdir, "report.pdf")
    report_mod.generate_report(
        pdf_path,
        doc_data=sess["doc_data"],
        face_result=sess["face_result"],
        liveness=sess["liveness"],
        doc_image=sess["doc_image"],
        selfie_image=sess["selfie_image"],
        reference_id=reference_id,
    )

    # Auto verification outcome (face match + liveness). This is the SYSTEM
    # result; the admin can still override via approve/reject.
    auto_pass = bool(sess["face_result"].get("match") and sess["liveness"].get("live"))

    # Persist files.
    doc_key = storage.save_file(reference_id, "document", sess["doc_image"], "image/jpeg")
    selfie_key = storage.save_file(reference_id, "selfie", sess["selfie_image"], "image/jpeg")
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
        "auto_result": "PASS" if auto_pass else "FAIL",
        "admin_decision": "pending",   # pending | approved | rejected
        "files": {"document": doc_key, "selfie": selfie_key, "report": report_key},
    })

    sess["status"] = STATUS_COMPLETE
    # Tester sees nothing but success.
    return {"ok": True, "reference_id": reference_id}


# ---------------------------------------------------------------------------
# Admin-facing endpoints  (TODO: protect these before any real use)
# ---------------------------------------------------------------------------
@app.get("/api/admin/submissions")
def admin_list():
    return {"submissions": storage.list_submissions()}


@app.get("/api/admin/submissions/{reference_id}")
def admin_detail(reference_id: str):
    rec = storage.get_submission(reference_id)
    if not rec:
        raise HTTPException(404, "Not found")
    return rec


@app.get("/api/admin/file/{reference_id}/{kind}")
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


@app.post("/api/admin/submissions/{reference_id}/decision")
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
