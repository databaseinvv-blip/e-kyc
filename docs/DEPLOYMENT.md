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

The backend currently allows all origins (fine for prototype). For production,
restrict it in `backend/main.py`:
```python
allow_origins=["https://e-kyc.vercel.app"],
```
Redeploy the backend after changing.

## Step 5 — Test the deployed app

- Open the Vercel URL on your laptop.
- The QR code now encodes the Vercel HTTPS URL, so scanning with your phone
  works without ngrok (Vercel + Cloud Run are already HTTPS).
- Capture on phone -> result + PDF on laptop.

## Ongoing workflow

- Edit + test on localhost.
- `git push` -> Vercel auto-redeploys the frontend.
- Re-run the `gcloud run deploy` command when the backend changes.

## Next (data layer — planned)

Right now sessions are in memory and files are on the container's local disk
(which is ephemeral on Cloud Run — lost when the instance restarts). The next
build step is to store:
- captured images + PDFs in **Google Cloud Storage**
- session records in **Firestore**
This is required before any real use, and for PDPA-compliant retention/deletion.
