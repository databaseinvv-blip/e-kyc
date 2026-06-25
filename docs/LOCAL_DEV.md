# Local Development

Test everything on localhost before pushing to GitHub.

## First-time setup

### Backend
```cmd
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
> First run downloads EasyOCR + DeepFace models (a few hundred MB). Cached after.

### Frontend
```cmd
cd frontend
npm install
```

## Running (two windows)

### Window 1 — backend
```cmd
cd backend
venv\Scripts\activate
set ADMIN_TOKEN=devsecret
uvicorn main:app --reload --port 8000
```
Wait for `Application startup complete.`

> `ADMIN_TOKEN` protects the `/api/admin/*` endpoints. If it's not set, the
> admin API is disabled (returns 503) and the admin page can't load. Use any
> value locally; the admin page at http://localhost:3000/admin will ask for it.

### Window 2 — frontend
```cmd
cd frontend
npm start
```
Opens http://localhost:3000

In local dev, `frontend/.env.local` leaves `REACT_APP_API_URL` empty, so the
dev server proxies `/api` calls to the backend on port 8000 automatically.

## QR handoff (phone capture) on localhost

For testing the phone handoff locally you still need HTTPS for the phone's
camera. See `docs/QR_HANDOFF_SETUP.md` (ngrok). Once deployed, Vercel + Cloud
Run already provide HTTPS, so ngrok is only a local-testing tool.

## Before pushing to GitHub

- Confirm the full flow works on localhost.
- Make sure no personal data or secrets are staged:
  `backend/uploads/`, `backend/reports/`, `.env*`, and any GCP key files are
  already gitignored.
