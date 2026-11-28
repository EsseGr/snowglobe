// "Shelf": globes the recipient chose to keep, stored only on this device (localStorage).
// Each entry holds just the id, the sender's name and the save date.
const KEY = "sg-shelf";
const ID_RE = /^[A-Za-z0-9_-]{16,64}$/;
const MAX_ENTRIES = 500;

function valid(e) {
  return e && typeof e === "object" && typeof e.id === "string" && ID_RE.test(e.id) &&
    typeof e.from === "string" && e.from.length <= 40 &&
    typeof e.saved === "string" && e.saved.length <= 32;
}

export function loadShelf() {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) || "[]");
    if (!Array.isArray(list)) return [];
    return list.filter(valid).slice(0, MAX_ENTRIES).map((e) => ({ id: e.id, from: e.from, saved: e.saved }));
  } catch { return []; }
}

export function hasSaved(id) {
  return loadShelf().some((e) => e.id === id);
}

// Returns true when the globe is on the shelf afterwards.
export function saveToShelf(id, from) {
  if (!ID_RE.test(id)) return false;
  const list = loadShelf();
  if (list.some((e) => e.id === id)) return true;
  const saved = new Date().toISOString().slice(0, 10);
  list.unshift({ id, from: from || "", saved });
  try {
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX_ENTRIES)));
    return true;
  } catch { return false; }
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

// Renders the shelf into `root`. Names are only ever set through textContent.
export function renderShelf(root, { t, base }) {
  root.textContent = "";
  const list = loadShelf();
  if (!list.length) {
    const p = document.createElement("p");
    p.className = "shelf-empty";
    p.textContent = t("shelfEmpty");
    root.appendChild(p);
    return;
  }
  for (const group of groupBySender(list)) {
    const sec = document.createElement("section");
    sec.className = "shelf-group";
    const h = document.createElement("h2");
    h.textContent = group.name || t("unknownSender");
    sec.appendChild(h);
    const ul = document.createElement("ul");
    for (const e of group.items) {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = `${base}/g/${encodeURIComponent(e.id)}`;
      const d = new Date(e.saved);
      a.textContent = isNaN(d) ? e.saved : d.toLocaleDateString();
      li.appendChild(a);
      ul.appendChild(li);
    }
    sec.appendChild(ul);
    root.appendChild(sec);
  }
}
