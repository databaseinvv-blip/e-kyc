import React, { useRef, useState, useEffect, useCallback } from "react";
import { QRCodeCanvas } from "qrcode.react";

const API = process.env.REACT_APP_API_URL || "";

const styles = {
  page: { fontFamily: "system-ui, sans-serif", maxWidth: 760, margin: "0 auto",
          padding: 24, color: "#1a3a5c" },
  card: { border: "1px solid #dfe7ef", borderRadius: 12, padding: 20,
          marginBottom: 20, background: "#fff" },
  btn: { background: "#1a3a5c", color: "#fff", border: "none", padding: "12px 20px",
         borderRadius: 8, cursor: "pointer", fontSize: 16 },
  btnGhost: { background: "#f0f4f8", color: "#1a3a5c", border: "1px solid #dfe7ef",
              padding: "10px 16px", borderRadius: 8, cursor: "pointer", fontSize: 15 },
  btnGreen: { background: "#1a7f3c", color: "#fff", border: "none", padding: "8px 16px",
              borderRadius: 8, cursor: "pointer", fontSize: 14 },
  btnRed: { background: "#b3261e", color: "#fff", border: "none", padding: "8px 16px",
            borderRadius: 8, cursor: "pointer", fontSize: 14 },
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
  table: { width: "100%", borderCollapse: "collapse", fontSize: 14 },
  th: { textAlign: "left", padding: "8px 10px", background: "#1a3a5c", color: "#fff" },
  td: { padding: "8px 10px", borderBottom: "1px solid #eef2f6" },
  badge: (c) => ({ padding: "2px 8px", borderRadius: 12, fontSize: 12,
                   fontWeight: 700, color: "#fff", background: c }),
};

function useCamera(active) {
  const videoRef = useRef(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!active) return;
    let stream;
    const tryCam = (facing) =>
      navigator.mediaDevices.getUserMedia({ video: { facingMode: facing } });
    tryCam("environment")
      .then((s) => { stream = s; if (videoRef.current) { videoRef.current.srcObject = s; videoRef.current.play(); setReady(true); } })
      .catch(() => tryCam("user")
        .then((s) => { stream = s; if (videoRef.current) { videoRef.current.srcObject = s; videoRef.current.play(); setReady(true); } })
        .catch((e) => console.error("Camera error", e)));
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

// ---- Capture flow (tester). Ends by submitting; shows no results. ----
function CaptureFlow({ refId, onComplete }) {
  const [step, setStep] = useState(0);
  const [docType, setDocType] = useState("NRIC");
  const [loading, setLoading] = useState(false);
  const { videoRef, ready } = useCamera(true);

  async function captureDocument() {
    setLoading(true);
    const blob = await captureBlob(videoRef.current);
    const fd = new FormData();
    fd.append("reference_id", refId);
    fd.append("doc_type", docType);
    fd.append("file", blob, "document.jpg");
    await fetch(API + "/api/document", { method: "POST", body: fd });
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
    await fetch(API + "/api/submit", {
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
          <p>Now point the camera at your face. Move slightly so we can confirm you're present.</p>
          <button style={styles.btn} disabled={!ready || loading} onClick={captureSelfie}>
            {loading ? "Submitting..." : "Capture Selfie & Submit"}
          </button>
        </div>
      )}
    </div>
  );
}

// ---- Tester "done" screen ----
function SubmittedView() {
  return (
    <div style={{ ...styles.card, ...styles.center }}>
      <div style={{ fontSize: 48, marginBottom: 8 }}>✓</div>
      <h2 style={styles.pass}>KYC Submitted</h2>
      <p>Thank you. Your verification has been submitted successfully.</p>
    </div>
  );
}

// ================= ADMIN VIEW =================
function AdminView() {
  const [rows, setRows] = useState(null);
  const [openRef, setOpenRef] = useState(null);

  const load = useCallback(async () => {
    const r = await fetch(API + "/api/admin/submissions");
    const d = await r.json();
    setRows(d.submissions || []);
  }, []);
  useEffect(() => { load(); }, [load]);

  async function decide(ref, decision) {
    await fetch(API + `/api/admin/submissions/${ref}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    load();
  }

  const decisionColor = (d) =>
    d === "approved" ? "#1a7f3c" : d === "rejected" ? "#b3261e" : "#b07d00";

  return (
    <div style={styles.page}>
      <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
      <h1>e-KYC Admin</h1>
      <p style={styles.muted}>Internal review &middot; <a href="/">back to verification</a></p>

      {rows === null && <div style={styles.spinner} />}
      {rows && rows.length === 0 && (
        <div style={styles.card}><p>No submissions yet.</p></div>
      )}

      {rows && rows.length > 0 && (
        <div style={styles.card}>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.th}>Name</th>
                <th style={styles.th}>ID</th>
                <th style={styles.th}>Auto</th>
                <th style={styles.th}>Decision</th>
                <th style={styles.th}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <React.Fragment key={r.reference_id}>
                  <tr>
                    <td style={styles.td}>{r.name || "—"}</td>
                    <td style={styles.td}>{r.ic_number || r.passport_number || "—"}</td>
                    <td style={styles.td}>
                      <span style={styles.badge(r.auto_result === "PASS" ? "#1a7f3c" : "#b3261e")}>
                        {r.auto_result}
                      </span>
                    </td>
                    <td style={styles.td}>
                      <span style={styles.badge(decisionColor(r.admin_decision))}>
                        {r.admin_decision}
                      </span>
                    </td>
                    <td style={styles.td}>
                      <button style={styles.btnGhost}
                        onClick={() => setOpenRef(openRef === r.reference_id ? null : r.reference_id)}>
                        {openRef === r.reference_id ? "Hide" : "View"}
                      </button>
                    </td>
                  </tr>
                  {openRef === r.reference_id && (
                    <tr>
                      <td style={styles.td} colSpan={5}>
                        <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
                          <div>
                            <div style={styles.step}>Document</div>
                            <img alt="document" style={{ width: 220, borderRadius: 8 }}
                                 src={API + `/api/admin/file/${r.reference_id}/document`} />
                          </div>
                          <div>
                            <div style={styles.step}>Selfie</div>
                            <img alt="selfie" style={{ width: 220, borderRadius: 8 }}
                                 src={API + `/api/admin/file/${r.reference_id}/selfie`} />
                          </div>
                          <div style={{ minWidth: 200 }}>
                            <div style={styles.step}>Checks</div>
                            <ul style={{ lineHeight: 1.7, paddingLeft: 18 }}>
                              <li>Face: {r.face_match ? "MATCH" : "NO MATCH"} ({r.face_score}%)</li>
                              <li>Liveness: {r.liveness ? "LIVE" : "NOT LIVE"} ({r.motion_score})</li>
                              <li>Type: {r.document_type}</li>
                            </ul>
                            <a href={API + `/api/admin/file/${r.reference_id}/report`}
                               target="_blank" rel="noreferrer">
                              <button style={styles.btn}>Open PDF Report</button>
                            </a>
                          </div>
                        </div>
                        <div style={{ marginTop: 14, display: "flex", gap: 10 }}>
                          <button style={styles.btnGreen} onClick={() => decide(r.reference_id, "approved")}>Approve</button>
                          <button style={styles.btnRed} onClick={() => decide(r.reference_id, "rejected")}>Reject</button>
                          <button style={styles.btnGhost} onClick={() => decide(r.reference_id, "pending")}>Reset</button>
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ================= TESTER / MAIN APP =================
function VerificationApp() {
  const params = new URLSearchParams(window.location.search);
  const urlRef = params.get("ref");
  const isPhone = params.get("mode") === "phone";

  const [ref, setRef] = useState(urlRef || null);
  const [mode, setMode] = useState(isPhone ? "capture" : "choose");

  useEffect(() => {
    if (!isPhone && !ref) {
      fetch(API + "/api/session", { method: "POST" })
        .then((r) => r.json())
        .then((d) => setRef(d.reference_id));
    }
  }, [isPhone, ref]);

  const pollStatus = useCallback(async () => {
    if (!ref) return;
    const r = await fetch(API + "/api/session/" + ref);
    const d = await r.json();
    if (d.status === "complete") setMode("submitted");
  }, [ref]);

  useEffect(() => {
    if (mode !== "waiting") return;
    const id = setInterval(pollStatus, 2000);
    return () => clearInterval(id);
  }, [mode, pollStatus]);

  const phoneUrl = ref ? `${window.location.origin}/?ref=${ref}&mode=phone` : "";

  if (isPhone) {
    return (
      <div style={styles.page}>
        <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
        <h1>e-KYC Verification</h1>
        <p style={styles.muted}>On your phone &middot; Ref: <strong>{ref}</strong></p>
        {mode === "capture" && <CaptureFlow refId={ref} onComplete={() => setMode("submitted")} />}
        {mode === "submitted" && <SubmittedView />}
      </div>
    );
  }

  return (
    <div style={styles.page}>
      <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
      <h1>e-KYC Identity Verification</h1>
      <p style={styles.muted}>Reference: <strong>{ref || "..."}</strong></p>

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
          <p style={styles.muted}>This screen updates automatically when you're done.</p>
        </div>
      )}

      {mode === "capture" && <CaptureFlow refId={ref} onComplete={() => setMode("submitted")} />}
      {mode === "submitted" && <SubmittedView />}
    </div>
  );
}

export default function App() {
  // Tiny router: /admin shows the admin view, everything else is the tester app.
  const path = window.location.pathname;
  if (path.startsWith("/admin")) return <AdminView />;
  return <VerificationApp />;
}
