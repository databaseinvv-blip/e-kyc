# Deployment: GitHub -> Vercel (frontend) + Cloud Run (backend)

The flow: push to GitHub, Vercel auto-builds the frontend, and you deploy the
backend container to Google Cloud Run.

## Step 1 — Create the GitHub repo

```cmd
cd e-kyc
git init
git add .
git commit -m "Initial e-KYC scaffold"
git branch -M main
git remote add origin https://github.com/<your-username>/e-kyc.git
git push -u origin main
```
> The `.gitignore` already excludes venv, node_modules, env files, GCP keys,
> and captured KYC images/PDFs. Double-check none of those got staged.

## Step 2 — Deploy the backend to Google Cloud Run

You need the gcloud CLI installed and logged in (`gcloud auth login`), and a
GCP project selected (`gcloud config set project YOUR_PROJECT_ID`).

From the repo root:
```cmd
cd backend
gcloud run deploy ekyc-backend ^
  --source . ^
  --region asia-southeast1 ^
  --allow-unauthenticated ^
  --memory 4Gi ^
  --cpu 2 ^
  --timeout 300
```
Notes:
- `--source .` makes Cloud Run build the image from the `Dockerfile` for you
  (no need to build/push manually).
- ML libs need memory: 4Gi is a safe starting point. Lower later if it fits.
- `asia-southeast1` (Singapore) is closest to Malaysia. Change if you prefer.
- When it finishes, gcloud prints a **Service URL** like
  `https://ekyc-backend-xxxxx.a.run.app`. Copy it.

## Step 3 — Deploy the frontend to Vercel

1. Go to vercel.com, "Add New Project", import the `e-kyc` GitHub repo.
2. Set the **Root Directory** to `frontend`.
3. Framework preset: Create React App (auto-detected).
4. Add an Environment Variable:
   - Name: `REACT_APP_API_URL`
   - Value: the Cloud Run Service URL from Step 2
     (e.g. `https://ekyc-backend-xxxxx.a.run.app`)
5. Deploy. Vercel gives you a URL like `https://e-kyc.vercel.app`.

## Step 4 — Allow the frontend origin on the backend (CORS)

The backend reads allowed browser origins from the `ALLOWED_ORIGINS`
environment variable (comma-separated). If unset, it defaults to localhost
dev origins. Set it to your Vercel URL when deploying — no code change needed:

```cmd
gcloud run services update ekyc-backend ^
  --region asia-southeast1 ^
  --set-env-vars ALLOWED_ORIGINS=https://e-kyc.vercel.app
```

To allow several origins (e.g. a preview domain too), comma-separate them:
```
ALLOWED_ORIGINS=https://e-kyc.vercel.app,https://e-kyc-preview.vercel.app
```

> Setting `ALLOWED_ORIGINS=*` re-opens the API to every site. It's only a
> temporary escape hatch for debugging, never for production.

### Protect the admin endpoints (ADMIN_TOKEN)

The `/api/admin/*` endpoints expose personal data, so they require a shared
secret via the `ADMIN_TOKEN` env var. If it's unset the admin API is disabled
(returns 503). Set it to a strong random value:

```cmd
gcloud run services update ekyc-backend ^
  --region asia-southeast1 ^
  --set-env-vars ADMIN_TOKEN=<a-long-random-secret>
```

The admin page at `https://e-kyc.vercel.app/admin` will prompt for this token
once and keep it for the browser session. You can set both env vars in one
command by comma-separating them after `--set-env-vars`.

## Step 5 — Test the deployed app

- Open the Vercel URL on your laptop.
- The QR code now encodes the Vercel HTTPS URL, so scanning with your phone
  works without ngrok (Vercel + Cloud Run are already HTTPS).
- Capture on phone -> result + PDF on laptop.

## Ongoing workflow

- Edit + test on localhost.
- `git push` -> Vercel auto-redeploys the frontend.
- Re-run the `gcloud run deploy` command when the backend changes.

## Data layer

Both finished submissions AND in-progress sessions are stored in the shared
persistent backend (Firestore + Cloud Storage when `GCS_BUCKET` is set, local
files + JSON otherwise — see `storage.py`). This means a verification survives
a backend restart and can be continued by any Cloud Run instance, not just the
one that started it. Captured images are uploaded to shared storage at each
step and re-fetched as needed; the container's local disk is only scratch space.

To enable cloud storage, set `GCS_BUCKET` (and grant the service account
Firestore + Storage access):
```cmd
gcloud run services update ekyc-backend ^
  --region asia-southeast1 ^
  --set-env-vars GCS_BUCKET=your-bucket-name
```
See `docs/GCP_DATA_SETUP.md` for the bucket + Firestore setup.

> Still to do for production: PDPA-compliant retention/deletion (auto-expire
> raw images, purge sessions), and stronger liveness / document authenticity.
