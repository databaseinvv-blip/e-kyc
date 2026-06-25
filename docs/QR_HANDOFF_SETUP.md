# QR Handoff Setup (laptop → phone via ngrok)

This lets a user start on the laptop, scan a QR code, and do the actual
document + selfie capture on their **phone** (better camera). The laptop
shows a waiting screen and **auto-advances to the result + PDF** once the
phone finishes.

## How it works

- Laptop opens the app, creates a session, and shows a QR code.
- The QR encodes a URL like `https://<your-ngrok>.ngrok-free.app/?ref=SESSIONID&mode=phone`.
- Phone scans it, opens that URL, and runs the full capture for the SAME session.
- Laptop polls the backend every 2s; when the phone completes, the laptop
  switches to the result screen with the downloadable PDF.

Because the phone uses the camera, it **must** be served over HTTPS. ngrok
provides that automatically.

## One-time: install ngrok

1. Make a free account at https://ngrok.com and sign in.
2. Download ngrok for Windows, unzip `ngrok.exe` somewhere (e.g. `C:\ngrok`).
3. Connect your account token (copy it from the ngrok dashboard):
   ```cmd
   C:\ngrok\ngrok.exe config add-authtoken YOUR_TOKEN_HERE
   ```

## Each time you want to run with phone handoff

You'll need **three** command windows.

### Window 1 — backend
```cmd
cd C:\Users\maiga\e-KYC
venv\Scripts\activate
cd backend
uvicorn main:app --reload --port 8000
```

### Window 2 — frontend
First install the new QR library (one time only):
```cmd
cd C:\Users\maiga\e-KYC\frontend
npm install
```
Then start it:
```cmd
npm start
```
> The browser won't auto-open now (we set BROWSER=none). That's fine.

### Window 3 — ngrok (point it at the FRONTEND, port 3000)
```cmd
C:\ngrok\ngrok.exe http 3000
```
ngrok prints a line like:
```
Forwarding   https://abc123.ngrok-free.app -> http://localhost:3000
```

### Open the app
- On the **laptop**, open the ngrok HTTPS URL (e.g. `https://abc123.ngrok-free.app`).
  (Use the ngrok URL, NOT localhost, so the QR encodes a phone-reachable address.)
- The page shows a QR code. **Scan it with your phone camera.**
- Phone opens the capture flow; do document then selfie.
- Laptop automatically jumps to the result + PDF.

> First time you open an ngrok free URL it may show a warning page —
> click "Visit Site" to continue. This happens on both laptop and phone.

## Why one tunnel (port 3000) and not two

The React dev server proxies `/api` calls to the backend on port 8000
(set in `package.json`). So the phone only needs to reach the frontend;
React forwards the API calls internally. One ngrok tunnel is enough.

## Notes / limitations

- Free ngrok URLs change every restart — re-open the new URL on the laptop.
- Sessions are stored in memory; restarting the backend clears them.
- The `DANGEROUSLY_DISABLE_HOST_CHECK=true` in `.env` is needed for the
  dev server to accept the ngrok host. It's fine for a prototype; a real
  deployment would use a production build behind a proper web server.
