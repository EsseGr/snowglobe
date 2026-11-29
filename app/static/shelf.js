// "Shelf": globes the recipient chose to keep, stored only on this device (localStorage).
// Each entry holds just the id, the sender's name and the save date.
// The outbox ("sg-outbox") holds the globes this device created, in the same shape.
const KEY = "sg-shelf";
const OUTBOX_KEY = "sg-outbox";
const ID_RE = /^[A-Za-z0-9_-]{16,64}$/;
const MAX_ENTRIES = 500;

function valid(e) {
  return e && typeof e === "object" && typeof e.id === "string" && ID_RE.test(e.id) &&
    typeof e.from === "string" && e.from.length <= 40 &&
    typeof e.saved === "string" && e.saved.length <= 32;
}

function load(key) {
  try {
    const list = JSON.parse(localStorage.getItem(key) || "[]");
    if (!Array.isArray(list)) return [];
    return list.filter(valid).slice(0, MAX_ENTRIES).map((e) => ({ id: e.id, from: e.from, saved: e.saved }));
  } catch { return []; }
}

export function loadShelf() { return load(KEY); }
export function loadOutbox() { return load(OUTBOX_KEY); }

export function hasSaved(id) {
  return loadShelf().some((e) => e.id === id);
}

// Returns true when the globe is on the shelf afterwards.
export function saveToShelf(id, from) {
  if (!ID_RE.test(id)) return false;
  const list = loadShelf();
  if (list.some((e) => e.id === id)) return true;
  const saved = new Date().toISOString();
  list.unshift({ id, from: from || "", saved });
  try {
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX_ENTRIES)));
    return true;
  } catch { return false; }
}

// Remembers a link this device created. Returns true when it is stored afterwards.
export function saveToOutbox(id, from) {
  if (!ID_RE.test(id)) return false;
  const list = loadOutbox();
  if (list.some((e) => e.id === id)) return true;
  const saved = new Date().toISOString();
  list.unshift({ id, from: (from || "").slice(0, 40), saved });
  try {
    localStorage.setItem(OUTBOX_KEY, JSON.stringify(list.slice(0, MAX_ENTRIES)));
    return true;
  } catch { return false; }
}

// Local-time date in the page language's format (29/11/2026 for el). Old entries are plain
// YYYY-MM-DD and are read as a local calendar date; new ones are full timestamps.
export function formatDate(saved, lang) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(saved);
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(saved);
  if (isNaN(d)) return saved;
  try {
    return new Intl.DateTimeFormat(lang, { day: "2-digit", month: "2-digit", year: "numeric" }).format(d);
  } catch { return saved; }
}

// Groups by sender name (case-insensitive); unnamed ones form one group, listed last.
export function groupBySender(list) {
  const groups = new Map();
  for (const e of list) {
    const key = e.from.trim().toLocaleLowerCase();
    if (!groups.has(key)) groups.set(key, { name: e.from.trim(), items: [] });
    groups.get(key).items.push(e);
  }
  const out = [...groups.values()];
  return [...out.filter((g) => g.name), ...out.filter((g) => !g.name)];
}

// The globe's icon; old globes have none (404), so it falls back once to their photo.
// onFail runs only when both failed. Nothing is ever removed from storage because of it.
function thumb(base, id, onFail) {
  const img = document.createElement("img");
  img.className = "thumb";
  img.alt = "";
  img.loading = "lazy";
  img.width = img.height = 192;
  const api = `${base}/api/globes/${encodeURIComponent(id)}`;
  let fellBack = false;
  img.addEventListener("error", () => {
    if (fellBack) { img.hidden = true; if (onFail) onFail(); return; }
    fellBack = true;
    img.src = `${api}/photo`;
  });
  img.src = `${api}/icon?size=192`;
  return img;
}

function row(e, { base, lang }, onHide) {
  const li = document.createElement("li");
  const a = document.createElement("a");
  a.href = `${base}/g/${encodeURIComponent(e.id)}`;
  a.appendChild(thumb(base, e.id, () => { li.hidden = true; if (onHide) onHide(); }));
  const label = document.createElement("span");
  label.className = "thumb-label";
  const who = e.from.trim();
  if (who) {
    const name = document.createElement("span");
    name.className = "thumb-name";
    name.textContent = who;
    label.appendChild(name);
  }
  const date = document.createElement("span");
  date.className = "thumb-date";
  date.textContent = formatDate(e.saved, lang);
  label.appendChild(date);
  a.appendChild(label);
  li.appendChild(a);
  return li;
}

function time(saved) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(saved);
  const n = (m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(saved)).getTime();
  return isNaN(n) ? 0 : n;
}

// Home page row: received and outgoing globes together, newest first, thumbnails only.
// The whole strip is hidden when there is nothing on the shelf, or when none of the thumbnails loads.
export function renderHomeStrip(root, { t, base, lang }) {
  const seen = new Set();
  const list = [...loadShelf(), ...loadOutbox()].filter((e) => !seen.has(e.id) && seen.add(e.id));
  list.sort((a, b) => time(b.saved) - time(a.saved));
  const ul = root.querySelector("ul");
  ul.textContent = "";
  root.hidden = !list.length;
  let failed = 0;
  for (const e of list) {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = `${base}/g/${encodeURIComponent(e.id)}`;
    const who = e.from.trim();
    a.setAttribute("aria-label", who ? `${who} · ${formatDate(e.saved, lang)}` : formatDate(e.saved, lang));
    a.appendChild(thumb(base, e.id, () => {
      li.hidden = true;
      if (++failed === list.length) root.hidden = true;
    }));
    li.appendChild(a);
    ul.appendChild(li);
  }
  const title = root.querySelector(".home-title [data-i18n]");
  if (title) title.textContent = t("yourGlobes");
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch {}
  const ta = document.createElement("textarea");
  ta.value = text;
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch {}
  ta.remove();
  return ok;
}

function empty(root, text) {
  const p = document.createElement("p");
  p.className = "shelf-empty";
  p.textContent = text;
  root.appendChild(p);
}

function renderOutbox(root, { t, base, lang }) {
  const list = loadOutbox();
  if (!list.length) { empty(root, t("outboxEmpty")); return; }
  const ul = document.createElement("ul");
  ul.className = "outbox grid";
  for (const e of list) {
    const li = row(e, { base, lang });
    const url = new URL(`${base}/g/${encodeURIComponent(e.id)}`, location.origin).href;
    const actions = document.createElement("div");
    actions.className = "outbox-actions";
    const copy = document.createElement("button");
    copy.textContent = t("copyLink");
    copy.addEventListener("click", async () => {
      if (await copyText(url)) {
        copy.textContent = t("copied");
        setTimeout(() => { copy.textContent = t("copyLink"); }, 1500);
      }
    });
    actions.appendChild(copy);
    if (typeof navigator.share === "function") {
      const share = document.createElement("button");
      share.textContent = t("shareLink");
      share.addEventListener("click", () => { Promise.resolve(navigator.share({ url })).catch(() => {}); });
      actions.appendChild(share);
    }
    li.appendChild(actions);
    ul.appendChild(li);
  }
  root.appendChild(ul);
}

function renderReceived(root, { t, base, lang }) {
  const list = loadShelf();
  if (!list.length) { empty(root, t("shelfEmpty")); return; }
  for (const group of groupBySender(list)) {
    const sec = document.createElement("section");
    sec.className = "shelf-group";
    const h = document.createElement("h2");
    h.textContent = group.name || t("unknownSender");
    sec.appendChild(h);
    const ul = document.createElement("ul");
    ul.className = "grid";
    let hidden = 0;
    const onHide = () => { if (++hidden === group.items.length) sec.hidden = true; };
    for (const e of group.items) ul.appendChild(row(e, { base, lang }, onHide));
    sec.appendChild(ul);
    root.appendChild(sec);
  }
}

let activeTab = location.hash === "#outbox" ? "outbox" : "received";

// Renders the tabs and the active list into `root`. Texts are only ever set through textContent.
export function renderShelf(root, { t, base, lang, tab }) {
  if (tab === "received" || tab === "outbox") activeTab = tab;
  root.textContent = "";
  const tabs = document.createElement("div");
  tabs.className = "tabs";
  tabs.setAttribute("role", "tablist");
  for (const [name, key] of [["received", "tabReceived"], ["outbox", "tabOutbox"]]) {
    const b = document.createElement("button");
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(name === activeTab));
    if (name === activeTab) b.classList.add("active");
    b.textContent = t(key);
    b.addEventListener("click", () => {
      history.replaceState(null, "", name === "outbox" ? "#outbox" : location.pathname + location.search);
      renderShelf(root, { t, base, lang, tab: name });
    });
    tabs.appendChild(b);
  }
  root.appendChild(tabs);
  (activeTab === "outbox" ? renderOutbox : renderReceived)(root, { t, base, lang });
}
