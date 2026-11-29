import * as THREE from "./vendor/three.module.min.js";
import { Globe } from "./globe.js";
import { cutOut } from "./segment.js";
import { LANGS, getLang, pickLang, setLang, t } from "./i18n.js";
import { initFrost } from "./frost.js";
import { canRecord, deliver, downloadFile, pickMimeType, recordGlobe, shareFile, snapshot } from "./capture.js";
import { hasSaved, renderHomeStrip, renderShelf, saveToOutbox, saveToShelf } from "./shelf.js";

const meta = (n) => document.querySelector(`meta[name="${n}"]`).content;
const BASE = meta("sg-base");
const VIEW_ID = meta("sg-view");
const PAGE = meta("sg-page");  // home, new, shelf or view: decided by the server
const $ = (id) => document.getElementById(id);
let rerender = () => {};  // re-draws text that is built in code when the language changes

function webglOk() {
  try {
    return !!document.createElement("canvas").getContext("webgl2") ||
      !!document.createElement("canvas").getContext("webgl");
  } catch { return false; }
}

// ---- i18n ----------------------------------------------------------------
const langSel = $("lang");
for (const [code, dict] of Object.entries(LANGS)) {
  const o = document.createElement("option");
  o.value = code; o.textContent = dict._name;
  langSel.appendChild(o);
}
const lang = pickLang(meta("sg-lang"));
langSel.value = lang;
setLang(lang);
langSel.addEventListener("change", () => { setLang(langSel.value); rerender(); });

// ---- shelf mode (no globe, so no WebGL needed) ---------------------------
if (PAGE === "shelf") {
  document.body.classList.add("shelf-page");
  $("panel").hidden = true;
  $("shelfLink").hidden = true;
  $("homeLink").hidden = false;
  $("shelf").hidden = false;
  rerender = () => renderShelf($("shelf"), { t, base: BASE, lang: getLang() });
  rerender();
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register(`${BASE}/sw.js`, { scope: `${BASE}/` }).catch(() => {});
  }
  throw new Error("shelf mode");  // stop here: the rest of this file sets up the globe
}

const status = (key) => { $("status").textContent = key ? t(key) : ""; };

// ---- home page: shelf strip and the call to action (set up before WebGL, they need none) ----
if (PAGE === "home") {
  $("panel").hidden = true;
  $("homeCta").hidden = false;
  rerender = () => renderHomeStrip($("homeStrip"), { t, base: BASE, lang: getLang() });
  rerender();
}

if (!webglOk()) {
  if (PAGE === "home") $("notice").textContent = t("errWebgl");  // #status is inside the hidden panel
  else $("status").textContent = t("errWebgl");
  throw new Error("no webgl");
}

const globe = new Globe($("stage"));

// Free band for the globe on narrow screens: below the title and notice, above the panel.
globe.insets = () => {
  const panel = $("panel");
  const stackBottom = $("stack").getBoundingClientRect().bottom;
  const gift = $("gift");
  if (PAGE === "home") return { top: stackBottom, bottom: $("homeCta").getBoundingClientRect().top };
  if (!gift.hidden) return { top: stackBottom, bottom: gift.getBoundingClientRect().top };
  const rect = panel.getBoundingClientRect();
  const panelShown = getComputedStyle(panel).display !== "none";
  // Only a full-width bottom sheet limits the globe; the side panel (>=800px wide) does not.
  const bottomSheet = panelShown && !window.matchMedia("(min-width:800px)").matches && rect.top > stackBottom;
  return { top: stackBottom, bottom: bottomSheet ? rect.top : window.innerHeight };
};
if (typeof ResizeObserver !== "undefined") {
  const ro = new ResizeObserver(() => { globe.resize(); if (!$("globeSpinner").hidden) placeSpinner(); });
  ro.observe($("stack"));
  ro.observe($("panel"));
  ro.observe($("gift"));
  ro.observe($("homeCta"));
}

// ---- shake sensors -------------------------------------------------------
function startMotion() {
  let last = 0;
  window.addEventListener("devicemotion", (e) => {
    const a = e.acceleration || e.accelerationIncludingGravity;
    if (!a) return;
    const mag = Math.hypot(a.x || 0, a.y || 0, a.z || 0) - (e.acceleration ? 0 : 9.8);
    const now = performance.now();
    if (mag > 8 && now - last > 150) { last = now; globe.shake(mag / 12); }
  });
}
if (typeof DeviceMotionEvent !== "undefined" && typeof DeviceMotionEvent.requestPermission === "function") {
  // iOS asks on the first touch on the globe. A finger only counts as user activation when it lifts (pointerup).
  // On the gift page the frost layer covers the canvas and takes the touches, so it listens too.
  const targets = [$("stage"), $("frost")];
  const onTouch = async () => {
    try {
      const answer = await DeviceMotionEvent.requestPermission();
      if (answer === "granted" || answer === "denied") {
        for (const el of targets) el.removeEventListener("pointerup", onTouch);
        if (answer === "granted") startMotion();
      }
    } catch { /* no activation this time: ask again on the next touch */ }
  };
  for (const el of targets) el.addEventListener("pointerup", onTouch);
} else if (typeof DeviceMotionEvent !== "undefined") {
  startMotion();
}

// ---- video / photo capture (local only, nothing is uploaded) ------------
const captureMsg = (text) => {
  const el = VIEW_ID ? $("giftStatus") : $("status");
  el.textContent = text;
};
let pendingFile = null;  // recorded file waiting for a fresh tap on "Share"
const setPending = (file) => { pendingFile = file; $("capturePending").hidden = !file; };
async function finishCapture(file) {
  setPending(null);
  const how = await deliver(file);
  if (how === "needs-tap") { setPending(file); captureMsg(t("shareReady")); }
  else captureMsg(how === "cancelled" ? "" : t("captureDone"));
}
function initCapture() {
  const vid = $("recVideo"), pic = $("recPhoto");
  $("shareBtn").addEventListener("click", () => {
    const file = pendingFile;
    if (!file) return;
    // shareFile() reaches navigator.share synchronously, so the tap still counts as a user gesture
    shareFile(file).then((how) => {
      if (how === "shared") { setPending(null); captureMsg(t("captureDone")); }
      else if (how === "needs-tap") captureMsg(t("shareReady"));
    });
  });
  $("saveBtn").addEventListener("click", () => {
    if (!pendingFile) return;
    downloadFile(pendingFile);
    setPending(null);
    captureMsg(t("captureDone"));
  });
  let busy = false;
  const setBusy = (on) => { busy = on; vid.disabled = pic.disabled = on; };
  vid.addEventListener("click", async () => {
    if (busy) return;
    if (!canRecord(globe.renderer.domElement) || !pickMimeType()) return captureMsg(t("errNoRecorder"));
    setBusy(true);
    setPending(null);
    const label = vid.textContent;
    try {
      const file = await recordGlobe({
        globe, seconds: 4,
        onTick: (n) => { vid.classList.add("rec"); vid.textContent = String(n); captureMsg(t("recording").replace("{n}", n)); },
      });
      await finishCapture(file);
    } catch (err) {
      captureMsg(t(err && err.name === "unsupported" ? "errNoRecorder" : "errCapture"));
    } finally {
      vid.classList.remove("rec"); vid.textContent = t("recVideo") || label; setBusy(false);
    }
  });
  pic.addEventListener("click", async () => {
    if (busy) return;
    setBusy(true);
    setPending(null);
    try { await finishCapture(await snapshot(globe)); }
    catch { captureMsg(t("errCapture")); }
    finally { setBusy(false); }
  });
}
initCapture();

// ---- settings ------------------------------------------------------------
const ENGRAVING_MAX = 30;  // characters (code points), same as the server
const choice = { shape: "plaque", base: "" };  // the piece options picked with the chips (base: see initEditor)
function readConfig() {
  const c = {
    shape: choice.shape,
    base: choice.base,
    snow: { amount: +$("amount").value, size: +$("size").value, color: $("color").value },
  };
  const from = $("from").value.trim();
  if (from) c.from = from;
  const engraving = Array.from($("engraving").value.replace(/\s+/g, " ").trim()).slice(0, ENGRAVING_MAX).join("").trim();
  if (engraving) c.engraving = engraving;
  return c;
}
function applyConfig(c) {
  globe.setShape(c.shape);
  globe.setBase(c.base);
  globe.setSnow(c.snow);
  globe.setEngraving(typeof c.engraving === "string" ? c.engraving : "");
}
function placeholder() {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const g = c.getContext("2d");
  const grad = g.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0, "#2a4a9a"); grad.addColorStop(1, "#9ec3ff");
  g.fillStyle = grad; g.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(c);
}

// ---- add to home screen --------------------------------------------------
// beforeinstallprompt can fire before the frost is wiped, so it is listened for from the start.
let installEvent = null;
let addHomeReady = false;  // set once the globe is unfrosted
const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
function showAddHome() {
  if (!addHomeReady || standalone()) return;
  if (installEvent || isIos()) $("a2hs").hidden = false;
}
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; showAddHome(); });
window.addEventListener("appinstalled", () => {
  installEvent = null;
  $("a2hs").hidden = true; $("a2hsHelp").hidden = true;
});
function initAddHome() {
  addHomeReady = true;
  $("a2hs").addEventListener("click", async () => {
    const ev = installEvent;
    if (ev) {
      installEvent = null;  // prompt() works once per event
      $("a2hs").hidden = true;
      try { await ev.prompt(); } catch { /* dismissed or unavailable */ }
    } else {
      $("a2hsHelp").hidden = !$("a2hsHelp").hidden;
    }
  });
  showAddHome();
}

// ---- view mode -----------------------------------------------------------
function initGift(from) {
  const id = VIEW_ID;
  const saved = () => hasSaved(id);
  const draw = () => {
    $("giftTitle").textContent = from ? t("giftFrom").replace("{name}", from) : t("giftAnon");
    $("save").textContent = t("saveShelf");
  };
  rerender = draw;
  draw();
  $("gift").hidden = false;
  globe.resize();
  const revealed = () => {
    $("giftHint").hidden = true;
    $("save").hidden = saved();  // already on the shelf: nothing to save
    $("makeOwn").hidden = false;
    $("capture").hidden = false;
    initAddHome();
  };
  $("save").addEventListener("click", () => {
    if (saveToShelf(id, from)) { $("save").hidden = true; $("giftStatus").textContent = ""; }
    else $("giftStatus").textContent = t("errSave");
  });
  $("frost").hidden = false;
  initFrost({
    canvas: $("frost"),
    getRegion: () => {
      const { top, bottom } = globe.insets();
      const size = Math.min(window.innerWidth, bottom - top) * 0.8;
      return { x: (window.innerWidth - size) / 2, y: top + (bottom - top - size) / 2, size };
    },
    onReveal: revealed,
  });
}

async function initView() {
  document.body.classList.add("view");
  let from = null;
  try {
    const res = await fetch(`${BASE}/api/globes/${encodeURIComponent(VIEW_ID)}`);
    if (!res.ok) throw new Error(String(res.status));
    const { config } = await res.json();
    globe.setTexture(await new THREE.TextureLoader().loadAsync(`${BASE}/api/globes/${encodeURIComponent(VIEW_ID)}/photo`));
    applyConfig(config);
    from = typeof config.from === "string" ? config.from : "";
  } catch {
    document.body.classList.remove("view");
    $("panel").hidden = true;
    $("status").textContent = t("errNotFound");
    $("notice").textContent = t("errNotFound");
  }
  if (from !== null) initGift(from);
}

// ---- editor mode ---------------------------------------------------------
const MAX_DIM = 1280;
const CUT_MAX_BYTES = 4.5 * 1024 * 1024;  // stay under the server's default 5 MB limit
let photoBlob = null;
let photoCanvas = null;               // the whole photo (plaque / sphere)
let cutCanvas = null, cutBlob = null; // the people only, with alpha (cutout shape)
let job = 0;                          // identifies the latest photo, so a slow cut-out of an older one is dropped

// WebP with alpha; browsers that cannot encode WebP return PNG from toBlob on their own.
// Shrinks the picture until it fits under the upload limit.
async function encodeCutout(canvas) {
  let c = canvas, blob = null;
  for (let i = 0; i < 4; i++) {
    blob = await new Promise((r) => c.toBlob(r, "image/webp", 0.9));
    if (!blob) throw new Error("encode");
    if (blob.size <= CUT_MAX_BYTES) break;
    const n = document.createElement("canvas");
    n.width = Math.max(1, Math.round(c.width * 0.75)); n.height = Math.max(1, Math.round(c.height * 0.75));
    n.getContext("2d").drawImage(c, 0, 0, n.width, n.height);
    c = n;
  }
  return blob;
}

// Shows the picture that belongs to the selected shape: the cut-out for "cutout", the whole photo otherwise.
function showPhoto() {
  const shape = choice.shape;
  globe.setShape(shape);
  globe.setTexture(new THREE.CanvasTexture(shape === "cutout" && cutCanvas ? cutCanvas : photoCanvas));
}

function setCutoutAvailable(on) {
  chip("shape", "cutout").disabled = !on;
}

// ---- piece options (chips) -----------------------------------------------
const chip = (kind, value) => document.querySelector(`.chip[data-kind="${kind}"][data-value="${value}"]`);

function select(kind, value) {
  choice[kind] = value;
  for (const el of document.querySelectorAll(`.chip[data-kind="${kind}"]`)) {
    el.setAttribute("aria-checked", String(el.dataset.value === value));
  }
}

// Which options are premium comes from the server (one list there). If it cannot be loaded, no badges are shown.
function addBadge(parent) {
  const b = document.createElement("span");
  b.className = "badge";
  b.dataset.i18n = "premium";
  b.textContent = t("premium");
  parent.appendChild(document.createTextNode(" "));
  parent.appendChild(b);
}
async function showPremiumBadges() {
  try {
    const res = await fetch(`${BASE}/api/options`);
    if (!res.ok) return;
    const { premium } = await res.json();
    for (const el of document.querySelectorAll(".chip")) {
      const list = premium[el.dataset.kind];
      if (Array.isArray(list) && list.includes(el.dataset.value)) addBadge(el);
    }
    if (premium.engraving === true) addBadge($("engravingLabel"));
  } catch { /* no badges, everything still works */ }
}

// ---- steps ---------------------------------------------------------------
const STEPS = 5;
const STEP_KEY = { 1: "stepPhoto", 2: "stepFigure", 3: "stepSnow", 4: "stepRingBase", 5: "stepDone" };
const STEP_PART = { 1: "figure", 2: "figure", 3: "glass", 4: "ring", 5: undefined };  // what the open view focuses on
const PART_STEP = { ring: 4, base: 4 };  // a tap on a piece jumps to its step; figure and glass do nothing
let step = 1;
let segmenting = false, uploading = false;  // the only things (besides the photo) that keep "share" off
let engravingTouched = false;               // the person changed or cleared the engraving themselves

function drawStep() {
  $("stepInd").textContent = `${step}/${STEPS} · ${t(STEP_KEY[step])}`;
}

function showStep(n) {
  const prev = step;
  step = Math.max(1, Math.min(STEPS, n));
  // Messages like "Copied" belong to the step they appeared on; a running task's message stays.
  if (step !== prev) status(segmenting ? "segmenting" : uploading ? "uploading" : "");
  for (const el of document.querySelectorAll(".step")) el.hidden = +el.dataset.step !== step;
  $("back").hidden = step === 1;
  $("back").classList.toggle("subtle", step === STEPS);
  $("next").hidden = step === STEPS;
  globe.setOpen(step === 4);   // only the ring/base step takes the globe apart
  globe.setAuto(step !== 4);   // all steps but 4 (open glass): closed globe that snows by itself
  if (step !== 5) closeCaptureMenu();
  globe.focus(STEP_PART[step]);
  drawStep();
}

function updateShare() {
  $("share").disabled = !photoBlob || segmenting || uploading;
}

// Spinner over the globe while the people are being searched for.
function placeSpinner() {
  const { top, bottom } = globe.insets();
  const sp = $("globeSpinner");
  sp.style.left = `${window.innerWidth / 2}px`;
  sp.style.top = `${top + (bottom - top) / 2}px`;
}
function setSegmenting(on) {
  segmenting = on;
  $("globeSpinner").hidden = !on;
  if (on) placeSpinner();
  updateShare();
}

// Step 5: the video / image choices open from the arrow next to "Create link".
let closeCaptureMenu = () => {};
function initCaptureMenu() {
  const menu = $("captureMenu"), more = $("shareMore");
  $("captureSlot").append($("capture"));
  $("capture").hidden = false;  // the menu's own hidden state controls it here
  $("recPhoto").dataset.i18n = "recImage";
  setLang(getLang());
  menu.setAttribute("role", "menu");
  menu.hidden = true;
  for (const b of menu.querySelectorAll("button")) b.setAttribute("role", "menuitem");
  const setOpen = (on) => { menu.hidden = !on; more.setAttribute("aria-expanded", String(on)); };
  closeCaptureMenu = () => setOpen(false);
  more.addEventListener("click", () => setOpen(menu.hidden));
  menu.addEventListener("click", (e) => { if (e.target.closest("button")) setOpen(false); });
  document.addEventListener("click", (e) => {
    if (!menu.hidden && !menu.contains(e.target) && !more.contains(e.target)) setOpen(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.hidden) { setOpen(false); more.focus(); }
  });
}

async function resizePhoto(file) {
  const bmp = await createImageBitmap(file);
  const s = Math.min(1, MAX_DIM / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close && bmp.close();
  const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
  return { canvas: c, blob };
}

// ---- home-screen icons ---------------------------------------------------
const ICON_SIZES = [192, 512];
const ICON_MAX_BYTES = 4.5 * 1024 * 1024;  // under the server's default 5 MB limit (same as the photo)

// Square crops of the globe (centre of the band where it is shown) as PNG blobs, one per ICON_SIZES entry.
// Renders and copies the canvas in the same tick, so a WebGL canvas without preserveDrawingBuffer is not blank.
function captureIcons() {
  const canvas = globe.renderer.domElement;
  globe.renderer.render(globe.scene, globe.camera);
  const k = canvas.width / (canvas.clientWidth || window.innerWidth);  // device pixels per CSS pixel
  const { top, bottom } = globe.insets();
  const side = Math.max(1, Math.round(Math.min(window.innerWidth, bottom - top) * k));
  const sx = Math.max(0, Math.round((canvas.width - side) / 2));
  const sy = Math.max(0, Math.round((top + (bottom - top) / 2) * k - side / 2));
  const s = Math.min(side, canvas.width - sx, canvas.height - sy);
  return ICON_SIZES.map((n) => {
    const c = document.createElement("canvas");
    c.width = c.height = n;
    const g = c.getContext("2d");
    g.fillStyle = "#0b1530"; g.fillRect(0, 0, n, n);  // never transparent: iOS would paint it black
    g.imageSmoothingQuality = "high";
    g.drawImage(canvas, sx, sy, s, s, 0, 0, n, n);
    return new Promise((r) => c.toBlob(r, "image/png"));
  });
}

async function uploadIcons(id, token) {
  try {
    const blobs = await Promise.all(captureIcons());
    const results = await Promise.all(ICON_SIZES.map(async (n, i) => {
      const blob = blobs[i];
      if (!blob || blob.size > ICON_MAX_BYTES) return false;
      const res = await fetch(`${BASE}/api/globes/${encodeURIComponent(id)}/icon?size=${n}`, {
        method: "POST", headers: { "Content-Type": "image/png", "X-Icon-Token": token }, body: blob,
      });
      return res.ok;
    }));
    if (!results.every(Boolean)) throw new Error("icon upload rejected");
  } catch (err) {
    console.warn("home-screen icon not saved", err);
    status("iconFailed");  // the link itself works; the globe just keeps the generic icon
  }
}

function initEditor() {
  globe.setTexture(placeholder());
  select("shape", choice.shape);
  // The default base is the one marked checked in the page.
  select("base", document.querySelector('.chip[data-kind="base"][aria-checked="true"]').dataset.value);
  $("engraving").value = t("engravingDefault");
  applyConfig(readConfig());
  for (const id of ["amount", "size", "color", "engraving"]) {
    $(id).addEventListener("input", () => applyConfig(readConfig()));
  }
  $("engraving").addEventListener("input", () => { engravingTouched = true; });
  rerender = () => {
    drawStep();
    if (!engravingTouched) { $("engraving").value = t("engravingDefault"); applyConfig(readConfig()); }
  };
  for (const el of document.querySelectorAll(".chip")) {
    el.addEventListener("click", () => {
      select(el.dataset.kind, el.dataset.value);
      if (el.dataset.kind === "shape" && photoCanvas) showPhoto(); else applyConfig(readConfig());
    });
  }
  $("back").addEventListener("click", () => showStep(step - 1));
  $("next").addEventListener("click", () => showStep(step + 1));
  globe.onPick = (part) => { if (PART_STEP[part]) showStep(PART_STEP[part]); };
  initCaptureMenu();
  showStep(1);
  showPremiumBadges();
  $("photo").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return status("errType");
    const mine = ++job;
    try {
      const { canvas, blob } = await resizePhoto(file);
      if (mine !== job) return;
      photoBlob = blob; photoCanvas = canvas; cutCanvas = cutBlob = null;
      setCutoutAvailable(false);
      if (choice.shape === "cutout") select("shape", "plaque");
      showPhoto();
      setSegmenting(true);  // until we know whether this becomes a cut-out
      status("segmenting");
      await new Promise((r) => setTimeout(r, 50));  // let the message paint before the heavy work
      let cut = null;
      try {
        cut = await cutOut(canvas, BASE);
        if (cut) cutBlob = await encodeCutout(cut.canvas);
      } catch (err) {
        console.warn("cut-out failed", err);
        if (mine === job) status("errGeneric");
        return;  // the plaque with the original photo stays
      }
      if (mine !== job) return;
      if (!cut) { status("noPeople"); return; }
      cutCanvas = cut.canvas;
      setCutoutAvailable(true);
      select("shape", "cutout");
      showPhoto();
      status("");
    } catch { if (mine === job) status("errGeneric"); }
    finally {
      // Only the latest photo clears the flag; an older job leaves it to the newer one.
      if (mine === job) setSegmenting(false);
    }
  });
  $("share").addEventListener("click", async () => {
    const cutShape = readConfig().shape === "cutout" && cutBlob;
    const body = cutShape ? cutBlob : photoBlob;
    if (!body) return;
    uploading = true; updateShare();
    status("uploading");
    try {
      const q = encodeURIComponent(JSON.stringify(readConfig()));
      const res = await fetch(`${BASE}/api/globes?config=${q}`, {
        method: "POST", headers: { "Content-Type": body.type }, body,
      });
      if (!res.ok) throw new Error(String(res.status));
      const { url, id, icon_token: iconToken } = await res.json();
      const m = /\/g\/([A-Za-z0-9_-]{16,64})\/?$/.exec(url);
      if (m) saveToOutbox(m[1], readConfig().from);  // best effort: the link already exists
      $("link").value = new URL(url, location.origin).href;
      $("result").hidden = false;
      status("done");
      if (id && iconToken) uploadIcons(id, iconToken);  // after the link is shown; a failure never affects it
    } catch (err) {
      const code = +err.message;
      status(code === 413 ? "errTooLarge" : code === 415 ? "errType" : code === 429 ? "errRate" : "errGeneric");
    }
    uploading = false; updateShare();
  });
  $("copy").addEventListener("click", async () => {
    $("link").select();
    try { await navigator.clipboard.writeText($("link").value); status("copied"); } catch { document.execCommand("copy"); }
  });
}

function initHome() {
  globe.setBase("gold");
  globe.setSnow({ amount: 800, size: 1, color: "#ffffff" });  // the server's default snow
  globe.setAuto(true);
  globe.resize();
}

if (PAGE === "home") initHome();
else if (VIEW_ID) initView();
else initEditor();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register(`${BASE}/sw.js`, { scope: `${BASE}/` }).catch(() => {});
}
