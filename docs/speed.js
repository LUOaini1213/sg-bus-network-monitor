/* Morning speeds on bus roads: a canvas map, a list of ten and a card. No library. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id), canvas = $("map"), panel = $("panel");
  const SPEED = [[15, "under 15", "c1", 4.2], [25, "15 to 24", "c2", 3.4], [35, "25 to 34", "c3", 2.6], [45, "35 to 44", "c4", 2], [999, "45 km/h or more", "c5", 1.5]];
  const WATCH = [[5, "up to 5 mornings", "c5", 1.6], [10, "6 to 10", "c4", 2.2], [20, "11 to 20", "c2", 3], [999, "more than 20", "c1", 3.8]];
  const QUIET = [[0, "10:00 to 17:00: below 80% of night speed", "c1", 3.4], [1, "in between", "c4", 2], [2, "90% or more", "c5", 1.6]];
  const MEANS = {
    speed: "The mean speed of all traffic on a school-term morning at the time chosen below.",
    holiday: "08:00 to 09:00 in the school holidays against school term. 279 stretches are clearly faster, 58 clearly slower; on the other 2,856 no difference shows.",
    watch: "To show that a change made a stretch 3 km/h faster, this many mornings are needed before it and as many after it.",
    quiet: "Traffic by the hour against its own night speed: a first look at when road works would be in the way least. On 436 stretches every hour from 10:00 to 17:00 runs below 80% of the night speed; on 507 every hour runs at 90% or more. For the other 2,250, count the traffic first.",
    both: "Three things at once: 40 buses an hour or more, 30 km/h or less at 08:00, and at one end a stop bay where LTA's drawings show no help to pull out. A place to look first, not a finding."};
  let D, C, links = [], base, view = null, mode = "speed", slot = 2, open = -1, over = -1, waiting = false, drag = null, pinch = 0;

  const kind = (table, v) => table.find(r => v < r[0]) || table[table.length - 1];
  const look = l => mode === "speed" ? kind(SPEED, l.v[slot]) : mode === "watch" ? WATCH.find(r => l.n <= r[0])
    : mode === "quiet" ? QUIET.find(r => l.day <= r[0]) : mode === "both" ? (l.both ? [0, "", "down", 5] : [0, "", "none", 0.8]) : l.sure ? [0, "", l.d > 0 ? "up" : "down", 3.4] : [0, "", "none", 1];
  const time = i => { const m = 450 + i * 15; return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0"); };
  const place = l => { const s = D.stops[l.from]; return (s[1] || "").replace(/&/g, "and"); };
  const stops = l => "from " + D.stops[l.from][0] + " to " + D.stops[l.to][0];
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };

  /* ---- map */
  const size = () => { const r = canvas.getBoundingClientRect(); return [r.width, r.height]; };
  const whole = (w, h) => { const k = Math.min(w / 4500, h / 2900); return {k, x: 2170, y: 1480}; };   // units of 0.0001 degree from 103.6 E, 1.2 N
  const at = (x, y, w, h) => [w / 2 + (x - view.x) * view.k, h / 2 - (y - view.y) * view.k];
  const paint = () => { if (!waiting) { waiting = true; requestAnimationFrame(() => { waiting = false; draw(); }); } };
  function hold() { const [w, h] = size(), k0 = whole(w, h).k; view.k = Math.min(Math.max(view.k, k0), k0 * 60); view.x = Math.min(Math.max(view.x, 0), 4500); view.y = Math.min(Math.max(view.y, 0), 2900); }
  function closer(f, p) {
    const [w, h] = size(), q = p || [w / 2, h / 2], x = view.x + (q[0] - w / 2) / view.k, y = view.y - (q[1] - h / 2) / view.k;
    view.k *= f; hold(); view.x = x - (q[0] - w / 2) / view.k; view.y = y + (q[1] - h / 2) / view.k; hold(); paint();
  }
  const near = (x1, y1, x2, y2) => {   // to the left of the direction of travel, as traffic drives
    const dx = x2 - x1, dy = y2 - y1, n = Math.hypot(dx, dy) || 1, [w, h] = size(), off = Math.min(1 + Math.log2(view.k / whole(w, h).k), 4); return [dy / n * off, -dx / n * off];
  };
  function draw() {
    const [w, h] = size(); if (!w || !base) return; if (!view) view = whole(w, h); hold();
    const dpr = devicePixelRatio || 1, css = getComputedStyle(document.body), c = k => css.getPropertyValue("--" + k).trim(), g = canvas.getContext("2d");
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.lineJoin = g.lineCap = "round";
    const much = view.k / whole(w, h).k, fat = Math.min(0.62 + Math.log2(much) * 0.34, 2.4);
    const trace = p => p.forEach((q, i) => { const a = at(q[0], q[1], w, h); if (i) g.lineTo(a[0], a[1]); else g.moveTo(a[0], a[1]); });
    g.fillStyle = c("sea"); g.fillRect(0, 0, w, h); g.beginPath(); base.land.forEach(trace); g.fillStyle = c("land"); g.fill("evenodd"); g.strokeStyle = c("coast"); g.lineWidth = 1; g.stroke();
    for (const [r, wide] of [["3", 0.7], ["2", 1], ["1", 1.8]]) { if (r === "3" && much < 3) continue; g.beginPath(); base.roads[r].forEach(trace); g.strokeStyle = c(r === "1" ? "road1" : "road2"); g.lineWidth = wide; g.stroke(); }
    const groups = new Map();
    for (const l of links) { const k = look(l), key = k[2] + k[3]; if (!groups.has(key)) groups.set(key, [k, []]); groups.get(key)[1].push(l); }
    const line = l => { const a = at(l.x1, l.y1, w, h), b = at(l.x2, l.y2, w, h), o = near(a[0], a[1], b[0], b[1]); if (Math.max(a[0], b[0]) < -9 || Math.min(a[0], b[0]) > w + 9 || Math.max(a[1], b[1]) < -9 || Math.min(a[1], b[1]) > h + 9) return; g.moveTo(a[0] + o[0], a[1] + o[1]); g.lineTo(b[0] + o[0], b[1] + o[1]); };
    for (const [k, some] of [...groups.values()].sort((a, b) => a[0][3] - b[0][3])) { g.beginPath(); some.forEach(line); g.strokeStyle = c(k[2]); g.lineWidth = k[3] * fat; g.stroke(); }
    for (const i of [over, open]) if (i >= 0) { const l = links[i]; g.beginPath(); line(l); g.strokeStyle = c("land"); g.lineWidth = 13; g.stroke(); g.beginPath(); line(l); g.strokeStyle = c("ink"); g.lineWidth = 9; g.stroke(); g.beginPath(); line(l); g.strokeStyle = c(look(l)[2]); g.lineWidth = 5; g.stroke(); }
  }
  function under(p, reach) {
    const [w, h] = size(); let best = -1, least = reach;
    links.forEach((l, i) => {
      const a = at(l.x1, l.y1, w, h), b = at(l.x2, l.y2, w, h), o = near(a[0], a[1], b[0], b[1]), dx = b[0] - a[0], dy = b[1] - a[1], x = p[0] - a[0] - o[0], y = p[1] - a[1] - o[1];
      const t = Math.min(Math.max((x * dx + y * dy) / (dx * dx + dy * dy || 1), 0), 1), d = Math.hypot(x - t * dx, y - t * dy); if (d < least) { least = d; best = i; }
    }); return best;
  }
  const short = l => mode === "speed" ? Math.round(l.v[slot]) + " km/h" : mode === "holiday" ? (l.sure ? (l.d > 0 ? "+" : "\u2212") + Math.abs(l.d).toFixed(1) + " km/h" : "no clear change") : mode === "quiet" ? ["busy all day", "count first", "quiet all day"][l.day] : mode === "both" ? l.v[2] + " km/h, " + l.buses + " buses" : l.n > 40 ? "over 40 mornings" : l.n + " mornings";
  function tip(i, p) {
    const t = $("tip"), [w] = size(); t.hidden = i < 0; if (i < 0) return; t.textContent = place(links[i]) + ": " + short(links[i]);
    t.style.left = Math.min(Math.max(p[0], 100), w - 100) + "px"; t.style.top = (p[1] < 60 ? p[1] + 18 : p[1] - 44) + "px";
  }

  /* ---- list and card */
  const busy = l => l.buses >= 40;
  const top = () => links.map((l, i) => i).filter(i => busy(links[i]) && (mode !== "holiday" || links[i].sure) && (mode !== "both" || links[i].both) && (mode !== "quiet" || !links[i].day)).sort((a, b) => {
    const p = links[a], q = links[b]; return mode === "both" || mode === "quiet" ? q.buses - p.buses : mode === "speed" ? p.v[slot] - q.v[slot] : mode === "holiday" ? Math.abs(q.d) - Math.abs(p.d) : p.v[2] - q.v[2]; }).slice(0, mode === "both" ? 99 : 10);
  function list() {
    panel.replaceChildren(el("h2", mode === "speed" ? "The ten slowest at " + time(slot) : mode === "holiday" ? "The ten largest changes" : mode === "both" ? top().length + " stretches to look at first" : mode === "quiet" ? "Busy all day, most buses first" : "The ten slowest, and how long to watch them"), el("p", "Stretches with 40 buses an hour or more.", "sub"));
    const ol = el("ol"); for (const i of top()) { const li = el("li"), b = el("button"), s = el("span", place(links[i])); b.type = "button"; b.dataset.i = i; s.append(el("small", stops(links[i]))); b.append(s, el("b", short(links[i]))); li.append(b); ol.append(li); } panel.append(ol);
  }
  function chart(v, label, ticks, start) {   // one line, speed by quarter hour or by hour
    const W = 420, H = 190, L = 34, R = 12, T = 12, B = 26, n = v.length - 1, hi = Math.max(40, Math.ceil(Math.max(...v) / 10) * 10), x = i => L + i * (W - L - R) / n, y = u => T + (H - T - B) * (1 - u / hi), ns = "http://www.w3.org/2000/svg";
    const s = (tag, a, text) => { const e = document.createElementNS(ns, tag); for (const k in a) e.setAttribute(k, a[k]); if (text !== undefined) e.textContent = text; return e; };
    const svg = s("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Speed in km/h: " + v.map((u, i) => label(i) + " " + Math.round(u)).join(", ")});
    for (let u = 0; u <= hi; u += hi > 60 ? 20 : 10) svg.append(s("line", {x1: L, x2: W - R, y1: y(u), y2: y(u), stroke: "var(--line)"}), s("text", {x: L - 6, y: y(u) + 4, "text-anchor": "end"}, u));
    for (const i of ticks) svg.append(s("text", {x: x(i), y: H - 8, "text-anchor": i === n ? "end" : i ? "middle" : "start"}, label(i)));
    svg.append(s("polyline", {points: v.map((u, i) => x(i) + "," + y(u)).join(" "), fill: "none", stroke: "var(--c3)", "stroke-width": 2, "stroke-linejoin": "round"}));
    const dot = s("circle", {r: 5, fill: "var(--c3)", stroke: "var(--paper)", "stroke-width": 2}), say = s("text", {"text-anchor": "middle", style: "fill:var(--ink);font-weight:600;paint-order:stroke;stroke:var(--paper);stroke-width:5px"}); svg.append(dot, say);
    const show = i => { dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(v[i])); say.setAttribute("x", Math.min(Math.max(x(i), 70), W - 60)); say.setAttribute("y", y(v[i]) < 34 ? y(v[i]) + 22 : y(v[i]) - 12); say.textContent = Math.round(v[i]) + " km/h at " + label(i); };
    show(start); svg.addEventListener("pointermove", e => { const r = svg.getBoundingClientRect(); show(Math.min(Math.max(Math.round(((e.clientX - r.left) / r.width * W - L) / ((W - L - R) / n)), 0), n)); }); svg.addEventListener("pointerleave", () => show(start)); return svg;
  }
  const hour = h => String(h).padStart(2, "0") + ":00";
  function spans(q) {   // "111000..." to "22:00 to 06:00, 11:00 to 13:00", through midnight
    if (!q.includes("0")) return "the whole day"; if (!q.includes("1")) return "at no hour";
    const out = []; let h = q.indexOf("0"); for (let k = 0; k < 24;) { const at = (h + k) % 24; if (q[at] === "0") { k++; continue; } let n = 1; while (q[(at + n) % 24] === "1") n++; out.push(hour(at) + " to " + hour((at + n) % 24)); k += n; } return out.join(", ");
  }
  function card(i) {
    const l = links[i], back = el("button", "Back to the list", "back"); back.type = "button"; back.dataset.back = 1;
    const dl = el("dl"), fact = (t, d) => dl.append(el("dt", t), el("dd", d));
    fact("Quiet hours", spans(l.quiet) + ".");
    fact("School holidays, 08:00 to 09:00", l.sure ? Math.abs(l.d).toFixed(1) + " km/h " + (l.d > 0 ? "faster" : "slower") + " than in term, a clear difference." : "No clear difference (" + (l.d > 0 ? "+" : l.d < 0 ? "\u2212" : "") + Math.abs(l.d).toFixed(1) + " km/h).");
    fact("To show a gain of 3 km/h", l.n > 40 ? "More than 40 mornings before and after: this stretch changes too much from day to day." : "Watch " + l.n + " mornings before the change and " + l.n + " after it.");
    const both = el("dd"); for (const s of [l.from, l.to]) {
      const [name, , flags] = D.stops[s], p = el("p"), a = el("a", name + " (" + s + ")"); if (flags) a.href = "stops.html#" + s;
      p.append(flags ? a : name + " (" + s + ")", flags ? ": " + (flags.length ? flags.map(i => D.problems[i]).join("; ") : "none of the four problems found") : ": not checked"); both.append(p); }
    dl.append(el("dt", "The stops at both ends, checked from maps"), both);
    fact("Buses", l.buses + " an hour in the timetable, " + l.m + " m between the stops.");
    panel.replaceChildren(back, el("h2", place(l)), el("p", stops(l) + " (" + l.from + " to " + l.to + ")", "sub"), el("p", mode === "quiet" ? "Speed in km/h by hour, school-term weekdays" : "Usual speed in km/h, school-term mornings", "sub"),
      mode === "quiet" ? chart(l.hours, hour, [0, 6, 12, 18, 23], 12) : chart(l.v, time, [0, 2, 4, 6, 8, 10], slot), dl);
  }
  /* #11079 opens the busiest stretch that starts at that stop, or else ends there */
  function route() {
    const s = decodeURIComponent(location.hash.slice(1)); if (!/^\d{5}$/.test(s)) return;
    const at = k => links.map((l, i) => i).filter(i => links[i][k] === s).sort((a, b) => links[b].buses - links[a].buses)[0], i = at("from") ?? at("to");
    if (i !== undefined) { choose(i, true); return; }
    open = -1; list(); panel.prepend(el("p", "There is no usable speed for the road at stop " + s + ".", "sub")); paint();
  }
  function choose(i, go) { if (i >= 0 && go && !view) view = whole(...size()); open = i; if (i < 0) list(); else { card(i); if (go) { const l = links[i], [w, h] = size(); view.x = (l.x1 + l.x2) / 2; view.y = (l.y1 + l.y2) / 2; view.k = Math.max(view.k, whole(w, h).k * 7); } } paint(); }
  function legend() {
    const rows = mode === "speed" ? SPEED : mode === "watch" ? WATCH : mode === "quiet" ? QUIET : mode === "both" ? [[0, "all three", "down", 4], [0, "the other stretches", "none", 1]] : [[0, "clearly faster in the holidays", "up", 3.4], [0, "clearly slower", "down", 3.4], [0, "no clear difference", "none", 1]];
    $("legend").replaceChildren(...rows.map(r => { const s = el("span"), b = el("i", undefined, "bar"); b.style.background = "var(--" + r[2] + ")"; b.style.height = Math.max(r[3] * 1.6, 2) + "px"; s.append(b, r[1]); return s; }));
  }
  function set() {
    document.querySelectorAll(".views button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.view === mode)));
    $("means").textContent = MEANS[mode]; $("clock").hidden = mode !== "speed"; $("now").textContent = time(slot); legend(); if (open < 0) list(); else card(open); paint();
  }

  /* ---- events */
  const spot = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  document.querySelector(".views").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { mode = b.dataset.view; open = -1; set(); } });
  $("time").addEventListener("input", e => { slot = +e.target.value; set(); });
  panel.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.back) choose(-1); else choose(+b.dataset.i, true); });
  $("in").addEventListener("click", () => closer(1.8)); $("out").addEventListener("click", () => closer(1 / 1.8)); $("all").addEventListener("click", () => { view = null; paint(); });
  canvas.addEventListener("wheel", e => { e.preventDefault(); closer(Math.exp(-e.deltaY * 0.0015), spot(e)); }, {passive: false});
  canvas.addEventListener("keydown", e => {
    const s = {ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60]}[e.key];
    if (s) { e.preventDefault(); view.x += s[0] / view.k; view.y += s[1] / view.k; hold(); paint(); } else if (e.key === "+" || e.key === "=") closer(1.8); else if (e.key === "-") closer(1 / 1.8);
  });
  const fingers = new Map();
  canvas.addEventListener("pointerdown", e => { canvas.setPointerCapture(e.pointerId); fingers.set(e.pointerId, spot(e)); drag = {at: spot(e), moved: false}; pinch = 0; });
  canvas.addEventListener("pointermove", e => {
    const p = spot(e);
    if (!fingers.size) { const i = under(p, 9); if (i !== over) { over = i; paint(); } tip(i, p); canvas.style.cursor = i < 0 ? "grab" : "pointer"; return; }
    if (!fingers.has(e.pointerId)) return;
    fingers.set(e.pointerId, p); const f = [...fingers.values()];
    if (f.length > 1) { const d = Math.hypot(f[0][0] - f[1][0], f[0][1] - f[1][1]); if (pinch) closer(d / pinch, [(f[0][0] + f[1][0]) / 2, (f[0][1] + f[1][1]) / 2]); pinch = d; drag.moved = true; return; }
    const dx = p[0] - drag.at[0], dy = p[1] - drag.at[1]; if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    drag.moved = true; drag.at = p; view.x -= dx / view.k; view.y += dy / view.k; hold(); tip(-1); paint();
  });
  const up = e => { const was = fingers.delete(e.pointerId); if (was && !fingers.size && drag && !drag.moved && e.type === "pointerup") { const i = under(spot(e), e.pointerType === "touch" ? 22 : 9); if (i >= 0) choose(i); } if (fingers.size < 2) pinch = 0; };
  canvas.addEventListener("pointerup", up); canvas.addEventListener("pointercancel", up); canvas.addEventListener("pointerleave", () => { over = -1; tip(-1); paint(); });
  addEventListener("resize", paint); matchMedia("(prefers-color-scheme: dark)").addEventListener("change", paint);

  const undo = p => { const q = []; let x = 0, y = 0; for (let i = 0; i < p.length; i += 2) { x += p[i]; y += p[i + 1]; q.push([x - 1036000, y - 12000]); } return q; };
  Promise.all(["speed.json", "basemap.json"].map(u => fetch(u).then(r => { if (!r.ok) throw new Error(u); return r.json(); }))).then(([d, b]) => {
    D = d; C = Object.fromEntries(d.columns.map((k, i) => [k, i])); const first = C["0730"];
    links = d.links.map(r => ({from: r[C.from], to: r[C.to], x1: r[C.x1], y1: r[C.y1], x2: r[C.x2], y2: r[C.y2], buses: r[C.buses_per_hour], m: r[C.metres], v: r.slice(first, first + 11), d: r[C.holiday_change], sure: r[C.holiday_sure], n: r[C.mornings_for_3kmh], hours: r.slice(C.hour_0, C.hour_0 + 24), quiet: r[C.quiet_hours], day: r[C.day_class]}));
    links.forEach(l => { l.both = l.buses >= 40 && l.v[2] <= 30 && [l.from, l.to].some(s => (d.stops[s][2] || []).includes(0)); });
    base = {land: b.land.map(undo), roads: Object.fromEntries(Object.entries(b.roads).map(([k, v]) => [k, v.map(undo)]))}; set(); route(); addEventListener("hashchange", route);
  }).catch(() => { panel.replaceChildren(el("p", "The data did not load. Please reload the page.")); });
})();
