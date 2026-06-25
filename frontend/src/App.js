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

// `facing` is "environment" (back) or "user" (front). Changing it restarts
// the stream with the requested camera, falling back to the other if the
// device doesn't have it.
function useCamera(active, facing) {
  const videoRef = useRef(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!active) return;
    setReady(false);
    let stream;
    let cancelled = false;
    const tryCam = (f) =>
      navigator.mediaDevices.getUserMedia({ video: { facingMode: f } });

    (async () => {
      try {
        stream = await tryCam(facing);
      } catch (e) {
        try {
          stream = await tryCam(facing === "user" ? "environment" : "user");
        } catch (e2) {
          console.error("Camera error", e2);
          return;
        }
      }
      if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        videoRef.current.play();
        setReady(true);
      }
    })();

    return () => {
      cancelled = true;
      if (stream) stream.getTracks().forEach((t) => t.stop());
    };
  }, [active, facing]);
  return { videoRef, ready };
}

function captureBlob(video) {
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);
  return new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.92));
}

// Is this a phone/tablet? Phones don't need the QR handoff — they ARE the
// better camera — so they should capture directly instead of being shown a
// QR code to scan (which makes no sense on the same device).
function isMobileDevice() {
  if (typeof navigator === "undefined") return false;
  // Modern, most reliable signal where supported (Chromium).
  if (navigator.userAgentData && typeof navigator.userAgentData.mobile === "boolean") {
    return navigator.userAgentData.mobile;
  }
  const ua = navigator.userAgent || "";
  if (/Android|webOS|iPhone|iPod|BlackBerry|IEMobile|Opera Mini/i.test(ua)) return true;
  // iPadOS 13+ reports as desktop Safari; detect it via touch + platform.
  if (/iPad/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)) {
    return true;
  }
  return false;
}

// ===================== Active liveness (MediaPipe) =====================
// Loaded from CDN at runtime so there's nothing to bundle/install. Requires
// internet in the browser (fine for a deployed web app). If it fails to load,
// the selfie step falls back to a simple multi-frame capture.
const VISION_VER = "0.10.14";
const VISION_CDN = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VISION_VER}`;
const FACE_MODEL =
  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";

let _landmarkerPromise = null;
function getFaceLandmarker() {
  if (!_landmarkerPromise) {
    _landmarkerPromise = (async () => {
      const vision = await import(/* webpackIgnore: true */ VISION_CDN + "/vision_bundle.mjs");
      const fileset = await vision.FilesetResolver.forVisionTasks(VISION_CDN + "/wasm");
      return vision.FaceLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: FACE_MODEL },
        runningMode: "VIDEO",
        numFaces: 1,
        outputFaceBlendshapes: true,
      });
    })();
  }
  return _landmarkerPromise;
}

const CHALLENGE_LABELS = {
  left: "Slowly turn your head to the LEFT",
  right: "Slowly turn your head to the RIGHT",
  blink: "Blink your eyes",
};

// How far a head turn must go (normalized) and how shut the eyes must be.
const YAW_TURN = 0.06;
const BLINK_SHUT = 0.55;
const BLINK_OPEN = 0.2;
// If LEFT and RIGHT feel swapped on your device, flip this to +1.
const LEFT_SIGN = -1;

function shuffle(arr) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

// Horizontal offset of the nose from the face centre, normalized by face
// width. Shifts as the head turns left/right. A simple, tunable yaw proxy.
function headYawRatio(lm) {
  const nose = lm[1], left = lm[234], right = lm[454];
  const w = Math.abs(right.x - left.x) || 1e-6;
  return (nose.x - (left.x + right.x) / 2) / w;
}

function blinkScore(blendshapes) {
  if (!blendshapes || !blendshapes.length) return 0;
  const cats = blendshapes[0].categories || [];
  const g = (n) => (cats.find((c) => c.categoryName === n)?.score ?? 0);
  return (g("eyeBlinkLeft") + g("eyeBlinkRight")) / 2;
}

// The liveness step: runs a randomized turn/blink challenge sequence, capturing
// a proof frame as each is satisfied, then a final frontal selfie. Calls
// onComplete(frameBlobs, meta) — frameBlobs ends with the frontal selfie.
function LivenessStep({ videoRef, ready, onComplete }) {
  const [sequence] = useState(() => shuffle(["left", "right", "blink"]));
  const [idx, setIdx] = useState(0);
  const [phase, setPhase] = useState("loading"); // loading|running|submitting|fallback
  const idxRef = useRef(0);
  const proofRef = useRef([]);      // [{challenge, blob}]
  const blinkOpenRef = useRef(false);
  const busyRef = useRef(false);

  // Load the model; fall back to plain capture if it can't load.
  useEffect(() => {
    let cancelled = false;
    getFaceLandmarker()
      .then(() => { if (!cancelled) setPhase("running"); })
      .catch((e) => { console.error("liveness model load failed", e); if (!cancelled) setPhase("fallback"); });
    return () => { cancelled = true; };
  }, []);

  async function finish() {
    busyRef.current = true;
    setPhase("submitting");
    const selfie = await captureBlob(videoRef.current);
    const proofs = proofRef.current;
    const meta = {
      mode: "active",
      sequence,
      results: proofs.map((p) => ({ challenge: p.challenge, passed: true })),
      client_live: proofs.length === sequence.length,
    };
    onComplete(proofs.map((p) => p.blob).concat(selfie), meta);
  }

  async function advance(blob) {
    proofRef.current.push({ challenge: sequence[idxRef.current], blob });
    const next = idxRef.current + 1;
    idxRef.current = next;
    blinkOpenRef.current = false;
    if (next >= sequence.length) {
      await finish();
    } else {
      setIdx(next);
      busyRef.current = false;
    }
  }

  // Detection loop.
  useEffect(() => {
    if (phase !== "running" || !ready) return;
    let stop = false, raf = 0, lm = null;
    (async () => {
      lm = await getFaceLandmarker();
      const tick = async () => {
        if (stop) return;
        const video = videoRef.current;
        if (!busyRef.current && video && video.readyState >= 2) {
          let res = null;
          try { res = lm.detectForVideo(video, performance.now()); } catch (e) { /* ignore */ }
          if (res && res.faceLandmarks && res.faceLandmarks.length) {
            const cur = sequence[idxRef.current];
            let satisfied = false;
            if (cur === "blink") {
              const s = blinkScore(res.faceBlendshapes);
              if (s < BLINK_OPEN) blinkOpenRef.current = true;
              satisfied = blinkOpenRef.current && s > BLINK_SHUT;
            } else {
              const y = headYawRatio(res.faceLandmarks[0]);
              const need = cur === "left" ? LEFT_SIGN : -LEFT_SIGN;
              satisfied = Math.sign(y) === need && Math.abs(y) > YAW_TURN;
            }
            if (satisfied) {
              busyRef.current = true;
              const blob = await captureBlob(video);
              await advance(blob);
            }
          }
        }
        if (!stop) raf = requestAnimationFrame(tick);
      };
      tick();
    })();
    return () => { stop = true; if (raf) cancelAnimationFrame(raf); };
  }, [phase, ready]);

  // Fallback: original simple multi-frame capture.
  async function fallbackCapture() {
    setPhase("submitting");
    const frames = [];
    for (let i = 0; i < 5; i++) {
      frames.push(await captureBlob(videoRef.current));
      await new Promise((r) => setTimeout(r, 300));
    }
    onComplete(frames, { mode: "fallback", sequence: [], results: [], client_live: null });
  }

  if (phase === "fallback") {
    return (
      <div style={styles.card}>
        <p>Face check unavailable on this device. Point the camera at your face and capture.</p>
        <button style={styles.btn} disabled={!ready} onClick={fallbackCapture}>
          Capture Selfie & Submit
        </button>
      </div>
    );
  }

  if (phase === "submitting") {
    return (
      <div style={{ ...styles.card, ...styles.center }}>
        <div style={styles.spinner} />
        <p style={{ marginTop: 12 }}>Submitting…</p>
      </div>
    );
  }

  return (
    <div style={styles.card}>
      <div style={styles.step}>
        Liveness check &middot; {idx + 1} of {sequence.length}
      </div>
      {phase === "loading" ? (
        <p style={styles.muted}>Loading face check…</p>
      ) : (
        <>
          <p style={{ fontSize: 18, fontWeight: 700 }}>{CHALLENGE_LABELS[sequence[idx]]}</p>
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            {sequence.map((c, i) => (
              <span key={c} style={styles.badge(i < idx ? "#1a7f3c" : i === idx ? "#b07d00" : "#9fb0c0")}>
                {i < idx ? "✓ " : ""}{c}
              </span>
            ))}
          </div>
          <p style={{ ...styles.muted, fontSize: 13, marginTop: 12 }}>
            Keep your face in frame and follow the instruction above.
          </p>
          <button style={{ ...styles.btnGhost, marginTop: 8 }} onClick={fallbackCapture}>
            Having trouble? Capture a plain selfie instead
          </button>
        </>
      )}
    </div>
  );
}

// ---- Capture flow (tester). Ends by submitting; shows no results. ----
function CaptureFlow({ refId, onComplete }) {
  const [step, setStep] = useState(0);
  const [docType, setDocType] = useState("NRIC");
  const [loading, setLoading] = useState(false);
  // Document -> back camera; selfie -> front camera. User can still override.
  const [facing, setFacing] = useState("environment");
  const { videoRef, ready } = useCamera(true, facing);

  const toggleCamera = () =>
    setFacing((f) => (f === "user" ? "environment" : "user"));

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
    setFacing("user");  // selfie defaults to the front camera
  }

  // Called by LivenessStep with the captured frames (last = frontal selfie)
  // and the challenge metadata. Uploads, then finalizes.
  async function submitLiveness(frames, meta) {
    const fd = new FormData();
    fd.append("reference_id", refId);
    frames.forEach((b, i) => fd.append("frames", b, `frame_${i}.jpg`));
    fd.append("challenges", JSON.stringify(meta));
    await fetch(API + "/api/verify", { method: "POST", body: fd });
    await fetch(API + "/api/submit", {
      method: "POST",
      body: new URLSearchParams({ reference_id: refId }),
    });
    if (onComplete) onComplete();
  }

  return (
    <div>
      <div style={styles.card}>
        <div style={styles.step}>
          Step {step + 1} of 2 &middot; {step === 0 ? "Capture Document" : "Liveness & Selfie"}
        </div>
        <video
          ref={videoRef}
          style={{ ...styles.video, transform: facing === "user" ? "scaleX(-1)" : "none" }}
          muted
          playsInline
        />
        <div style={{ marginTop: 10, textAlign: "right" }}>
          <button style={styles.btnGhost} onClick={toggleCamera} disabled={loading}>
            Switch camera ({facing === "user" ? "front" : "back"})
          </button>
        </div>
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
        <LivenessStep videoRef={videoRef} ready={ready} onComplete={submitLiveness} />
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
  const [token, setToken] = useState(() => sessionStorage.getItem("ekyc_admin_token") || "");
  const [tokenInput, setTokenInput] = useState("");
  const [authError, setAuthError] = useState("");
  const [rows, setRows] = useState(null);
  const [openRef, setOpenRef] = useState(null);

  // Append the token to file URLs (<img>/<a> can't send headers).
  const fileUrl = (ref, kind) =>
    API + `/api/admin/file/${ref}/${kind}?token=${encodeURIComponent(token)}`;

  const load = useCallback(async () => {
    if (!token) { setRows(null); return; }
    const r = await fetch(API + "/api/admin/submissions", {
      headers: { "X-Admin-Token": token },
    });
    if (r.status === 401 || r.status === 503) {
      setAuthError(r.status === 503
        ? "Admin API is disabled (ADMIN_TOKEN not set on the backend)."
        : "Invalid token.");
      sessionStorage.removeItem("ekyc_admin_token");
      setToken("");
      setRows(null);
      return;
    }
    setAuthError("");
    const d = await r.json();
    setRows(d.submissions || []);
  }, [token]);
  useEffect(() => { load(); }, [load]);

  function unlock(e) {
    e.preventDefault();
    const t = tokenInput.trim();
    if (!t) return;
    sessionStorage.setItem("ekyc_admin_token", t);
    setToken(t);
    setTokenInput("");
  }

  function lock() {
    sessionStorage.removeItem("ekyc_admin_token");
    setToken("");
    setRows(null);
  }

  async function decide(ref, decision) {
    await fetch(API + `/api/admin/submissions/${ref}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Admin-Token": token },
      body: JSON.stringify({ decision }),
    });
    load();
  }

  // Not unlocked yet — show the token gate.
  if (!token) {
    return (
      <div style={styles.page}>
        <h1>e-KYC Admin</h1>
        <p style={styles.muted}>Internal review &middot; <a href="/">back to verification</a></p>
        <form style={styles.card} onSubmit={unlock}>
          <div style={styles.step}>Enter admin token</div>
          {authError && <p style={styles.fail}>{authError}</p>}
          <input
            type="password"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="Admin token"
            style={{ ...styles.select, width: "100%", boxSizing: "border-box", marginBottom: 12 }}
          />
          <button type="submit" style={styles.btn} disabled={!tokenInput.trim()}>Unlock</button>
        </form>
      </div>
    );
  }

  const decisionColor = (d) =>
    d === "approved" ? "#1a7f3c" : d === "rejected" ? "#b3261e" : "#b07d00";

  return (
    <div style={styles.page}>
      <style>{"@keyframes spin{to{transform:rotate(360deg)}}"}</style>
      <h1>e-KYC Admin</h1>
      <p style={styles.muted}>
        Internal review &middot; <a href="/">back to verification</a> &middot;{" "}
        <a href="#" onClick={(e) => { e.preventDefault(); lock(); }}>lock</a>
      </p>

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
                                 src={fileUrl(r.reference_id, "document")} />
                          </div>
                          <div>
                            <div style={styles.step}>Selfie</div>
                            <img alt="selfie" style={{ width: 220, borderRadius: 8 }}
                                 src={fileUrl(r.reference_id, "selfie")} />
                          </div>
                          <div style={{ minWidth: 200 }}>
                            <div style={styles.step}>Checks</div>
                            <ul style={{ lineHeight: 1.7, paddingLeft: 18 }}>
                              <li>Face: {r.face_match ? "MATCH" : "NO MATCH"} ({r.face_score}%)</li>
                              <li>Liveness: {r.liveness ? "LIVE" : "NOT LIVE"} ({r.motion_score})</li>
                              <li>
                                Challenges:{" "}
                                {r.liveness_challenges && r.liveness_challenges.sequence?.length
                                  ? r.liveness_challenges.sequence.join(" → ") +
                                    (r.liveness_challenges.client_live === false ? " (incomplete)" : "")
                                  : r.liveness_challenges?.mode === "fallback"
                                  ? "plain selfie (fallback)"
                                  : "—"}
                              </li>
                              <li>Type: {r.document_type}</li>
                            </ul>
                            <a href={fileUrl(r.reference_id, "report")}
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
  // A phone opening the link directly (no QR scan) should also capture here,
  // not be shown a QR to scan its own screen. Only laptops/desktops get the
  // QR-handoff choice.
  const mobile = isMobileDevice();

  const [ref, setRef] = useState(urlRef || null);
  const [mode, setMode] = useState(isPhone || mobile ? "capture" : "choose");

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
