// Frosted glass layer: a canvas above the globe that the recipient wipes clear with finger or mouse.
// The cleared share is tracked on a coarse grid (pure arithmetic, no pixel read-back) over the globe area.
export const REVEAL_AT = 0.5;
const GRID = 24;

// Grid over the globe area; only cells whose centre lies inside the inscribed circle count.
export function createGrid(n = GRID) {
  const inside = new Uint8Array(n * n);
  let total = 0;
  for (let j = 0; j < n; j++) {
    for (let i = 0; i < n; i++) {
      const dx = (i + 0.5) / n - 0.5, dy = (j + 0.5) / n - 0.5;
      if (dx * dx + dy * dy <= 0.25) { inside[j * n + i] = 1; total++; }
    }
  }
  return { n, inside, cleared: new Uint8Array(n * n), total, count: 0 };
}

// Marks the cells touched by a round brush; `region` = {x, y, size} square in canvas pixels. Returns cleared share 0..1.
export function markCleared(grid, region, cx, cy, r) {
  const { n } = grid, cell = region.size / n;
  const i0 = Math.max(0, Math.floor((cx - r - region.x) / cell)), i1 = Math.min(n - 1, Math.floor((cx + r - region.x) / cell));
  const j0 = Math.max(0, Math.floor((cy - r - region.y) / cell)), j1 = Math.min(n - 1, Math.floor((cy + r - region.y) / cell));
  for (let j = j0; j <= j1; j++) {
    for (let i = i0; i <= i1; i++) {
      const k = j * n + i;
      if (!grid.inside[k] || grid.cleared[k]) continue;
      const dx = region.x + (i + 0.5) * cell - cx, dy = region.y + (j + 0.5) * cell - cy;
      if (dx * dx + dy * dy <= r * r) { grid.cleared[k] = 1; grid.count++; }
    }
  }
  return grid.total ? grid.count / grid.total : 0;
}

function paintFrost(canvas) {
  const g = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  g.globalCompositeOperation = "source-over";
  const grad = g.createLinearGradient(0, 0, w, h);
  grad.addColorStop(0, "rgba(232,240,250,0.93)");
  grad.addColorStop(0.5, "rgba(246,249,253,0.95)");
  grad.addColorStop(1, "rgba(220,232,246,0.93)");
  g.fillStyle = grad;
  g.fillRect(0, 0, w, h);
  const specks = Math.round((w * h) / 90);
  for (let i = 0; i < specks; i++) {
    const light = Math.random() < 0.6;
    g.fillStyle = light ? "rgba(255,255,255,0.55)" : "rgba(150,175,205,0.18)";
    const s = 1 + Math.random() * 2.5;
    g.fillRect(Math.random() * w, Math.random() * h, s, s);
  }
}

// opts: {canvas, getRegion: () => {x, y, size} in CSS px, onReveal}. Returns {destroy}.
export function initFrost({ canvas, getRegion, onReveal }) {
  const grid = createGrid();
  const strokes = [];  // {fx, fy, fr}: viewport fractions, replayed after a resize
  let revealed = false, last = null;

  const brush = () => Math.max(18, Math.min(window.innerWidth, window.innerHeight) * 0.06);

  function erase(x, y, r) {
    const g = canvas.getContext("2d");
    g.globalCompositeOperation = "destination-out";
    g.beginPath();
    g.arc(x, y, r, 0, Math.PI * 2);
    g.fill();
  }

  function layout() {
    canvas.width = Math.max(1, Math.round(window.innerWidth));
    canvas.height = Math.max(1, Math.round(window.innerHeight));
    paintFrost(canvas);
    grid.cleared.fill(0); grid.count = 0;
    const region = getRegion(), w = canvas.width, h = canvas.height;
    for (const s of strokes) {
      erase(s.fx * w, s.fy * h, s.fr * Math.min(w, h));
      markCleared(grid, region, s.fx * w, s.fy * h, s.fr * Math.min(w, h));
    }
  }

  function reveal() {
    if (revealed) return;
    revealed = true;
    canvas.style.pointerEvents = "none";
    const done = () => { canvas.hidden = true; onReveal(); };
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { done(); return; }
    canvas.classList.add("reveal");
    let fired = false;
    const once = () => { if (!fired) { fired = true; done(); } };
    canvas.addEventListener("transitionend", once, { once: true });
    setTimeout(once, 1500);
  }

  function wipe(e) {
    if (revealed) return;
    const r = brush();
    const pts = last ? [last, [e.clientX, e.clientY]] : [[e.clientX, e.clientY]];
    const [ax, ay] = pts[0], [bx, by] = pts[pts.length - 1];
    const steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / (r / 3)));
    const region = getRegion(), w = canvas.width, h = canvas.height;
    let share = 0;
    for (let i = 1; i <= steps; i++) {
      const x = ax + ((bx - ax) * i) / steps, y = ay + ((by - ay) * i) / steps;
      erase(x, y, r);
      share = markCleared(grid, region, x, y, r);
      if (strokes.length < 4000) strokes.push({ fx: x / w, fy: y / h, fr: r / Math.min(w, h) });
    }
    last = [e.clientX, e.clientY];
    if (share >= REVEAL_AT) reveal();
  }

  const down = (e) => { canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId); last = null; wipe(e); };
  const move = (e) => { if (e.buttons || e.pointerType === "touch" || e.pointerType === "pen") wipe(e); };
  const up = () => { last = null; };
  canvas.addEventListener("pointerdown", down);
  canvas.addEventListener("pointermove", move);
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  const onResize = () => { if (!revealed) layout(); };
  window.addEventListener("resize", onResize);

  canvas.hidden = false;
  layout();
  return {
    destroy() { window.removeEventListener("resize", onResize); },
    layout: onResize,
  };
}
