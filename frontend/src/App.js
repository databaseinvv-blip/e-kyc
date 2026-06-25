import React, { useRef, useState, useEffect, useCallback } from "react";
import { QRCodeCanvas } from "qrcode.react";

// API base:
//   - Local dev: leave REACT_APP_API_URL empty; the dev server proxies /api
//     to the backend on localhost:8000 (see package.json "proxy").
//   - Production (Vercel): set REACT_APP_API_URL to the Cloud Run backend URL,
//     e.g. https://ekyc-backend-xxxx.a.run.app
const API = process.env.REACT_APP_API_URL || "";

const styles = {
  page: { fontFamily: "system-ui, sans-serif", maxWidth: 720, margin: "0 auto",
          padding: 24, color: "#1a3a5c" },
  card: { border: "1px solid #dfe7ef", borderRadius: 12, padding: 20,
          marginBottom: 20, background: "#fff" },
  btn: { background: "#1a3a5c", color: "#fff", border: "none", padding: "12px 20px",
         borderRadius: 8, cursor: "pointer", fontSize: 16 },
  btnGhost: { background: "#f0f4f8", color: "#1a3a5c", border: "1px solid #dfe7ef",
              padding: "12px 20px", borderRadius: 8, cursor: "pointer", fontSize: 16 },
  video: { width: "100%", borderRadius: 8, background: "#000" },
  step: { fontSize: 13, color: "#6b7c8f", marginBottom: 6, textTransform: "uppercase",
          letterSpacing: 1 },
  select: { padding: 10, borderRadius: 6, border: "1px solid #dfe7ef", fontSize: 16 },
  pass: { color: "#1a7f3c", fontWeight: 700 },
  fail: { color: "#b3261e", fontWeight: 700 },
  center: { textAlign: "center" },
  muted: { color: "#6b7c8f" },
  spinner: { display: "inline-block", width: 40, height: 40,
             border: "4px solid #dfe7ef", borderTopColor: "#1a3a5c",
             borderRadius: "50%", animation: "spin 1s linear infinite" },
};

function useCamera(active) {
  const videoRef = useRef(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!active) return;
    let stream;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } })
      .then((s) => {
        stream = s;
        if (videoRef.current) {
          videoRef.current.srcObject = s;
          videoRef.current.play();
          setReady(true);
        }
      })
      .catch(() => {
        // fall back to front camera if rear isn't available
        navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } })
          .then((s) => {
            stream = s;
            if (videoRef.current) {
              videoRef.current.srcObject = s;
              videoRef.current.play();
              setReady(true);
            }
          })
          .catch((e) => console.error("Camera error", e));
      });
    return () => stream && stream.getTracks().forEach((t) => t.stop());
  }, [active]);
  return { videoRef, ready };
}

function captureBlob(video) {
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);
  return new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.92));
}

// ---- Shared capture component (used on phone, or laptop "capture here") ----
function CaptureFlow({ refId, onComplete }) {
  const [step, setStep] = useState(0); // 0 doc, 1 selfie
  const [docType, setDocType] = useState("NRIC");
  const [docData, setDocData] = useState(null);
  const [loading, setLoading] = useState(false);
  const { videoRef, ready } = useCamera(true);

  async function captureDocument() {
    setLoading(true);
    const blob = await captureBlob(videoRef.current);
    const fd = new FormData();
    fd.append("reference_id", refId);
    fd.append("doc_type", docType);
    fd.append("file", blob, "document.jpg");
    const r = await fetch(API + "/api/document", { method: "POST", body: fd });
    const d = await r.json();
    setDocData(d);
    setLoading(false);
    setStep(1);
  }

  async function captureSelfie() {
    setLoading(true);
    const frames = [];
    for (let i = 0; i < 5; i++) {
      frames.push(await captureBlob(videoRef.current));
      await new Promise((res) => setTimeout(res, 300));
    }
    const fd = new FormData();
    fd.append("reference_id", refId);
    frames.forEach((b, i) => fd.append("frames", b, `frame_${i}.jpg`));
    await fetch(API + "/api/verify", { method: "POST", body: fd });
    await fetch(API + "/api/report", {
      method: "POST",
      body: new URLSearchParams({ reference_id: refId }),
    });
    setLoading(false);
    if (onComplete) onComplete();
  }

  return (
    <div>
      <div style={styles.card}>
        <div style={styles.step}>
          Step {step + 1} of 2 &middot; {step === 0 ? "Capture Document" : "Capture Selfie"}
        </div>
        <video ref={videoRef} style={styles.video} muted playsInline />
      </div>

      {step === 0 && (
        <div style={styles.card}>
          <p>Select document type, hold the {docType === "NRIC" ? "MyKad" : "passport"} steady in frame, then capture.</p>
          <select value={docType} onChange={(e) => setDocType(e.target.value)} style={styles.select}>
            <option value="NRIC">NRIC (MyKad)</option>
            <option value="PASSPORT">Passport</option>
          </select>
          <div style={{ marginTop: 14 }}>
            <button style={styles.btn} disabled={!ready || loading} onClick={captureDocument}>
              {loading ? "Processing..." : "Capture Document"}
            </button>
          </div>
        </div>
      )}

      {step === 1 && (
        <div style={styles.card}>
          <p>Now point the camera at your face. Move slightly so we can confirm you're live.</p>
          {docData && (
            <p style={{ fontSize: 14 }}>
              Document read: <strong>{docData.name || "name not found"}</strong>
              {docData.ic_number ? ` (${docData.ic_number})` : ""}
              {docData.passport_number ? ` (${docData.passport_number})` : ""}
            </p>
          )}
          <button style={styles.btn} disabled={!ready || loading} onClick={captureSelfie}>
            {loading ? "Verifying..." : "Capture Selfie & Verify"}
          </button>
        </div>
      )}
    </div>
  );
}

// ---- Result component ----
function ResultView({ result, onRestart }) {
  return (
    <div style={styles.card}>
      <div style={styles.step}>Result</div>
      <h2 style={result.decision === "PASS" ? styles.pass : styles.fail}>{result.decision}</h2>
      {result.doc_data && (
        <p style={{ fontSize: 14 }}>
          <strong>{result.doc_data.name || "name not found"}</strong>
          {result.doc_data.ic_number ? ` · ${result.doc_data.ic_number}` : ""}
          {result.doc_data.passport_number ? ` · ${result.doc_data.passport_number}` : ""}
        </p>
      )}
      <ul style={{ lineHeight: 1.8 }}>
        <li>Face match: <strong>{result.face_result?.match ? "MATCH" : "NO MATCH"}</strong> ({result.face_result?.score}%)</li>
        <li>Liveness: <strong>{result.liveness?.live ? "LIVE" : "NOT LIVE"}</strong> (motion {result.liveness?.motion_score})</li>
      </ul>
      <a href={API + result.download_url} target="_blank" rel="noreferrer">
        <button style={styles.btn}>Download PDF Report</button>
      </a>
      <button style={{ ...styles.btnGhost, marginLeft: 10 }} onClick={onRestart}>Start Over</button>
    </div>
  );
}

export default function App() {
  // Read URL params: phone arrives via QR with ?ref=...&mode=phone
  const params = new URLSearchParams(window.location.search);
  const urlRef = params.get("ref");
  const isPhone = params.get("mode") === "phone";

  const [ref, setRef] = useState(urlRef || null);
  // laptop modes: "choose" (QR or capture-here), "waiting" (phone capturing),
  //               "capture" (capture on laptop), "result"
  const [mode, setMode] = useState(isPhone ? "capture" : "choose");
  const [result, setResult] = useState(null);
  const [phoneDone, setPhoneDone] = useState(false);

  // Laptop: create a session on load (phone reuses the ref from the URL).
  useEffect(() => {
    if (!isPhone && !ref) {
      fetch(API + "/api/session", { method: "POST" })
        .then((r) => r.json())
        .then((d) => setRef(d.reference_id));
    }
  }, [isPhone, ref]);

  // Laptop in "waiting": poll session status until phone completes.
  const pollStatus = useCallback(async () => {
    if (!ref) return;
    const r = await fetch(API + "/api/session/" + ref);
    const d = await r.json();
    if (d.status === "complete") {
      setResult(d);
      setMode("result");
    }
  }, [ref]);

  useEffect(() => {
    if (mode !== "waiting") return;
    const id = setInterval(pollStatus, 2000);
    return () => clearInterval(id);
  }, [mode, pollStatus]);

  // The phone URL to encode in the QR. Uses current origin so it works
  // through ngrok automatically (whatever host the laptop is served from).
  const phoneUrl = ref
    ? `${window.location.origin}/?ref=${ref}&mode=phone`
    : "";

  // ---------- PHONE VIEW ----------
  if (isPhone) {
    return (
      <div style={styles.page}>
        <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
        <h1>e-KYC Verification</h1>
        <p style={styles.muted}>On your phone &middot; Reference: <strong>{ref}</strong></p>
        {mode === "capture" && (
          <CaptureFlow refId={ref} onComplete={() => setMode("phonedone")} />
        )}
        {mode === "phonedone" && (
          <div style={{ ...styles.card, ...styles.center }}>
            <h2 style={styles.pass}>Done!</h2>
            <p>Your verification has been submitted.</p>
            <p style={styles.muted}>You can return to the laptop — the result is showing there now.</p>
          </div>
        )}
      </div>
    );
  }

  // ---------- LAPTOP VIEW ----------
  return (
    <div style={styles.page}>
      <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
      <h1>e-KYC Identity Verification</h1>
      <p style={styles.muted}>Prototype &middot; Reference: <strong>{ref || "..."}</strong></p>

      {mode === "choose" && (
        <div style={styles.card}>
          <div style={styles.step}>Choose how to capture</div>
          <p>For best image quality, continue on your phone by scanning this QR code:</p>
          <div style={styles.center}>
            {phoneUrl ? <QRCodeCanvas value={phoneUrl} size={200} /> : <div style={styles.spinner} />}
            <p style={{ ...styles.muted, fontSize: 12, marginTop: 8, wordBreak: "break-all" }}>{phoneUrl}</p>
          </div>
          <div style={{ ...styles.center, marginTop: 16 }}>
            <button style={styles.btn} disabled={!ref} onClick={() => setMode("waiting")}>
              I've scanned it — continue on phone
            </button>
            <div style={{ margin: "12px 0", ...styles.muted }}>or</div>
            <button style={styles.btnGhost} disabled={!ref} onClick={() => setMode("capture")}>
              Capture here on this laptop
            </button>
          </div>
        </div>
      )}

      {mode === "waiting" && (
        <div style={{ ...styles.card, ...styles.center }}>
          <div style={styles.step}>Waiting for phone</div>
          <div style={styles.spinner} />
          <p style={{ marginTop: 16 }}>Complete the capture on your phone.</p>
          <p style={styles.muted}>This screen will update automatically when you're done.</p>
        </div>
      )}

      {mode === "capture" && (
        <CaptureFlow refId={ref} onComplete={pollStatus} />
      )}

      {mode === "result" && result && (
        <ResultView result={result} onRestart={() => window.location.assign("/")} />
      )}
    </div>
  );
}
