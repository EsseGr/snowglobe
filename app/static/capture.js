// Video / photo of the globe. Everything happens locally in the browser: nothing is uploaded.
// H.264 first: Chrome writes plain mp4 as VP9, which iPhone/Mac/Instagram cannot open.
const MIME_ORDER = ["video/mp4;codecs=avc1", "video/mp4", "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];

// First container the browser says it can record; "" when MediaRecorder (or any type) is missing.
export function pickMimeType(MR = typeof MediaRecorder !== "undefined" ? MediaRecorder : undefined) {
  if (!MR || typeof MR.isTypeSupported !== "function") return "";
  for (const m of MIME_ORDER) {
    try { if (MR.isTypeSupported(m)) return m; } catch { /* try the next one */ }
  }
  return "";
}

export function extFor(mime) { return /mp4/i.test(mime || "") ? "mp4" : "webm"; }

export function canRecord(canvas) {
  return typeof MediaRecorder !== "undefined" && !!canvas && typeof canvas.captureStream === "function";
}

function unsupported() { const e = new Error("unsupported"); e.name = "unsupported"; return e; }

// Shakes the globe and records `seconds` of its canvas. Resolves with a File.
export function recordGlobe({ globe, seconds = 4, onTick = () => {} }) {
  const canvas = globe.renderer.domElement;
  if (!canRecord(canvas)) return Promise.reject(unsupported());
  const picked = pickMimeType();
  if (!picked) return Promise.reject(unsupported());
  return new Promise((resolve, reject) => {
    let rec, stream, timer, tick, done = false;
    const cleanup = () => {
      clearTimeout(timer); clearInterval(tick);
      document.removeEventListener("visibilitychange", onHide);
      if (stream) stream.getTracks().forEach((tr) => tr.stop());
    };
    const fail = (err) => { if (done) return; done = true; cleanup(); reject(err); };
    const onHide = () => { if (document.hidden && rec && rec.state === "recording") rec.stop(); };
    try {
      stream = canvas.captureStream(30);
      rec = new MediaRecorder(stream, { mimeType: picked, videoBitsPerSecond: 2500000 });
    } catch (err) { return fail(err); }
    const chunks = [];
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    rec.onerror = (e) => fail(e.error || new Error("record"));
    rec.onstop = () => {
      if (done) return;
      done = true; cleanup();
      const type = rec.mimeType || picked;
      const blob = new Blob(chunks, { type });
      if (!blob.size) return reject(new Error("empty"));
      resolve(new File([blob], `snowglobe.${extFor(type)}`, { type: blob.type }));
    };
    try {
      rec.start(250);
      globe.shakeBurst(1.2);
    } catch (err) { return fail(err); }
    let left = seconds;
    onTick(left);
    tick = setInterval(() => { left = Math.max(0, left - 1); onTick(left); }, 1000);
    timer = setTimeout(() => { if (rec.state === "recording") rec.stop(); }, seconds * 1000);
    document.addEventListener("visibilitychange", onHide);
  });
}

// Renders and reads the canvas in the same tick, so a WebGL canvas without preserveDrawingBuffer is not blank.
export function snapshot(globe) {
  const canvas = globe.renderer.domElement;
  globe.renderer.render(globe.scene, globe.camera);
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (!blob) return reject(new Error("empty"));
      resolve(new File([blob], "snowglobe.png", { type: "image/png" }));
    }, "image/png");
  });
}

export function downloadFile(file) {
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url; a.download = file.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export function canShareFile(file) {
  try {
    return typeof navigator !== "undefined" && typeof navigator.canShare === "function" &&
      typeof navigator.share === "function" && navigator.canShare({ files: [file] });
  } catch { return false; }
}

// Opens the share sheet. Returns "shared", "cancelled" (AbortError, not an error) or "needs-tap"
// (any other failure, e.g. NotAllowedError because the user gesture is gone after recording).
// Call it synchronously from a click handler so the tap still counts.
export async function shareFile(file) {
  try {
    await navigator.share({ files: [file] });
    return "shared";
  } catch (err) {
    if (err && err.name === "AbortError") return "cancelled";
    return "needs-tap";
  }
}

// Share sheet when the browser can share the file; a download only when sharing files is not supported at all.
// Returns "shared", "cancelled", "needs-tap" or "downloaded". Never downloads after a failed share.
export async function deliver(file) {
  if (!canShareFile(file)) {
    downloadFile(file);
    return "downloaded";
  }
  return shareFile(file);
}
