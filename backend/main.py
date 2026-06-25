"""
main.py — FastAPI backend for the e-KYC prototype.

Endpoints:
  POST /api/session        -> create a session, returns reference id
  GET  /api/session/{ref}  -> get session status (used by laptop to poll)
  POST /api/document       -> upload document image, run OCR
  POST /api/verify         -> upload selfie frames, run face match + liveness
  POST /api/report         -> generate the final PDF report
  GET  /api/report/{ref}   -> download the generated PDF

QR handoff flow:
  1. Laptop creates a session and shows a QR encoding the phone URL
     (which includes the reference id).
  2. Phone opens that URL, joins the SAME session, and does the full
     capture (document + selfie). Each step updates session "status".
  3. Laptop polls GET /api/session/{ref} and auto-advances to the result
     once status == "complete".
"""
import os
import uuid
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

import ocr
import face
import report as report_mod

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
REPORTS = os.path.join(BASE, "reports")
os.makedirs(UPLOADS, exist_ok=True)
os.makedirs(REPORTS, exist_ok=True)

app = FastAPI(title="e-KYC Prototype API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # prototype only; lock this down in production
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory session store (prototype only; use a DB for real use).
SESSIONS = {}

# Status values a session moves through:
#   created    -> session exists, nothing captured yet
#   document   -> document captured + OCR done
#   verifying  -> selfie received, running checks
#   complete   -> report generated, ready for laptop to show
STATUS_CREATED = "created"
STATUS_DOCUMENT = "document"
STATUS_VERIFYING = "verifying"
STATUS_COMPLETE = "complete"


def _session_dir(ref: str) -> str:
    d = os.path.join(UPLOADS, ref)
    os.makedirs(d, exist_ok=True)
    return d


@app.post("/api/session")
def create_session():
    ref = uuid.uuid4().hex[:12]
    SESSIONS[ref] = {"reference_id": ref, "status": STATUS_CREATED}
    _session_dir(ref)
    return {"reference_id": ref, "status": STATUS_CREATED}


@app.get("/api/session/{reference_id}")
def get_session(reference_id: str):
    """Laptop polls this to learn how far the phone has progressed."""
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sess = SESSIONS[reference_id]
    out = {
        "reference_id": reference_id,
        "status": sess.get("status", STATUS_CREATED),
    }
    # Once complete, include the result summary so the laptop can display it.
    if sess.get("status") == STATUS_COMPLETE:
        out["doc_data"] = sess.get("doc_data")
        out["face_result"] = sess.get("face_result")
        out["liveness"] = sess.get("liveness")
        out["decision"] = sess.get("decision")
        out["download_url"] = f"/api/report/{reference_id}"
    return out


@app.post("/api/document")
async def upload_document(reference_id: str = Form(...),
                          doc_type: str = Form(...),
                          file: UploadFile = File(...)):
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sdir = _session_dir(reference_id)
    doc_path = os.path.join(sdir, "document.jpg")
    with open(doc_path, "wb") as f:
        f.write(await file.read())

    data = ocr.extract_document(doc_path, doc_type)
    SESSIONS[reference_id]["doc_data"] = data
    SESSIONS[reference_id]["doc_image"] = doc_path
    SESSIONS[reference_id]["status"] = STATUS_DOCUMENT
    return data


@app.post("/api/verify")
async def verify(reference_id: str = Form(...),
                 frames: list[UploadFile] = File(...)):
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sess = SESSIONS[reference_id]
    if "doc_image" not in sess:
        raise HTTPException(400, "Upload document first")

    sess["status"] = STATUS_VERIFYING
    sdir = _session_dir(reference_id)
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
    return {"face_result": face_result, "liveness": liveness}


@app.post("/api/report")
def make_report(reference_id: str = Form(...)):
    if reference_id not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    sess = SESSIONS[reference_id]
    required = ["doc_data", "face_result", "liveness", "doc_image", "selfie_image"]
    for r in required:
        if r not in sess:
            raise HTTPException(400, f"Missing step: {r}")

    out_path = os.path.join(REPORTS, f"{reference_id}.pdf")
    report_mod.generate_report(
        out_path,
        doc_data=sess["doc_data"],
        face_result=sess["face_result"],
        liveness=sess["liveness"],
        doc_image=sess["doc_image"],
        selfie_image=sess["selfie_image"],
        reference_id=reference_id,
    )
    decision = "PASS" if (sess["face_result"].get("match")
                          and sess["liveness"].get("live")) else "FAIL"
    sess["decision"] = decision
    sess["status"] = STATUS_COMPLETE
    return {"decision": decision, "download_url": f"/api/report/{reference_id}"}


@app.get("/api/report/{reference_id}")
def download_report(reference_id: str):
    path = os.path.join(REPORTS, f"{reference_id}.pdf")
    if not os.path.exists(path):
        raise HTTPException(404, "Report not generated")
    return FileResponse(path, media_type="application/pdf",
                        filename=f"ekyc_report_{reference_id}.pdf")


@app.get("/")
def health():
    return {"status": "ok", "service": "e-KYC Prototype API"}
