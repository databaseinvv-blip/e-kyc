# e-KYC Identity Verification

A web-based e-KYC prototype that verifies whether an identity document
(Malaysian NRIC/MyKad or Passport) belongs to a real, physically present
person. It performs OCR extraction, face matching, and basic liveness, then
produces a downloadable PDF verification report. Supports a QR handoff so the
capture can happen on a phone (better camera) while the result shows on the
laptop.

## Architecture

```
React frontend  ──►  Vercel              (static hosting)
       │
       ▼  HTTPS (REACT_APP_API_URL)
FastAPI + ML backend  ──►  Google Cloud Run   (containerized, runs the ML libs)
       │
       ▼
Captured images / reports  ──►  Google Cloud Storage + Firestore  (planned)
```

- **Frontend:** React (Create React App). Deploys to **Vercel**.
- **Backend:** Python FastAPI with EasyOCR, DeepFace (Facenet), ReportLab.
  Containerized via `backend/Dockerfile`, deploys to **Google Cloud Run**.
- **Data (planned):** Google Cloud Storage for images/PDFs, Firestore for
  session records (replacing the current in-memory store).

## Repository layout

```
e-kyc/
├── frontend/            React app (→ Vercel)
│   ├── src/
│   ├── public/
│   ├── vercel.json
│   └── .env.example
├── backend/             FastAPI + ML (→ Cloud Run)
│   ├── main.py          API endpoints + session handling
│   ├── ocr.py           NRIC + Passport (MRZ) extraction
│   ├── face.py          Face matching + liveness
│   ├── report.py        PDF report generator
│   ├── Dockerfile       container for Cloud Run
│   └── requirements.txt
├── docs/
│   ├── LOCAL_DEV.md     run + test on localhost
│   └── DEPLOYMENT.md    push to GitHub -> Vercel + Cloud Run
└── .gitignore
```

## Workflow

This project follows: **local test -> GitHub -> Vercel + Cloud Run**.

1. Develop and test on localhost (see `docs/LOCAL_DEV.md`).
2. Commit and push to the `e-kyc` GitHub repo.
3. Vercel auto-deploys the frontend; Cloud Run hosts the backend
   (see `docs/DEPLOYMENT.md`).

## Status

Working prototype: capture -> OCR -> face match -> liveness -> PDF report, plus
QR handoff to phone. Hardening for production (proper liveness, document
authenticity, GCP data storage, PDPA controls) is in progress.

## Important

This is a prototype, not certified e-KYC. Handle all personal data in line
with the Malaysian PDPA 2010. Regulated use (banking/fintech) must follow
Bank Negara Malaysia e-KYC guidelines.
