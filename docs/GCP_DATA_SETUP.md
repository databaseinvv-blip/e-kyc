# Google Cloud Data Layer Setup (Firestore + Cloud Storage)

The backend now persists every submission:
- **document image, selfie, PDF report** -> Cloud Storage bucket
- **submission record** (name, IC, scores, auto result, admin decision) -> Firestore

On Cloud Run, the backend authenticates as its own service account (no key
file). You just need to (1) create the bucket, (2) enable Firestore, (3) give
the Cloud Run service account permission, and (4) tell the backend the bucket
name via an env var.

Run these once. Project: `e-kyc-500506`.

## 1. Enable the APIs

```cmd
gcloud services enable firestore.googleapis.com storage.googleapis.com
```

## 2. Create the storage bucket

Bucket names are globally unique. Use something like `ekyc-500506-data`:

```cmd
gcloud storage buckets create gs://ekyc-500506-data --location=asia-southeast1 --uniform-bucket-level-access
```

(If the name is taken, pick another and use it consistently below.)

## 3. Create the Firestore database

Firestore needs a one-time database creation in Native mode:

```cmd
gcloud firestore databases create --location=asia-southeast1
```

> If it says a database already exists, that's fine — continue.

## 4. Grant the Cloud Run service account access

Cloud Run runs as the Compute service account
`713074779456-compute@developer.gserviceaccount.com`. Give it read/write to
Firestore and the bucket:

```cmd
gcloud projects add-iam-policy-binding e-kyc-500506 --member="serviceAccount:713074779456-compute@developer.gserviceaccount.com" --role="roles/datastore.user"
```

```cmd
gcloud storage buckets add-iam-policy-binding gs://ekyc-500506-data --member="serviceAccount:713074779456-compute@developer.gserviceaccount.com" --role="roles/storage.objectAdmin"
```

## 5. Redeploy the backend WITH the bucket env var

The `GCS_BUCKET` env var switches the backend from local mode to cloud mode:

```cmd
cd C:\AI\e-kyc\backend
gcloud run deploy ekyc-backend --source . --region asia-southeast1 --allow-unauthenticated --memory 4Gi --cpu 2 --timeout 300 --set-env-vars GCS_BUCKET=ekyc-500506-data
```

After deploy, visit the backend URL root (`https://ekyc-backend-...run.app/`).
It should report `"storage":"cloud"`. If it says `"local"`, the bucket env var
or permissions aren't right.

## 6. Verify end to end

- Tester flow: open the Vercel site, do a verification -> you should see only
  "KYC Submitted".
- Admin: open `https://<your-vercel>.vercel.app/admin` -> the submission
  appears, with document/selfie images, the PDF report, and Approve/Reject.

## Notes

- Local development still works with NO GCP setup: if `GCS_BUCKET` is unset,
  the backend stores everything on local disk + a JSON file.
- The admin route is currently UNPROTECTED. Add authentication before any real
  use (planned).
- PDPA: this now stores real personal data in the cloud. Define retention and
  deletion, restrict bucket/Firestore access, and keep the bucket private
  (uniform bucket-level access + no public read — which the steps above ensure).
