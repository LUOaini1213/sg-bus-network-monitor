/* Draws one record of docs/plans/ (written by src/stop_plan.py) as an SVG, to scale. No library.

   const file = await (await fetch(StopPlan.file("52361"))).json();
   box.innerHTML = StopPlan.svg(file.stops["52361"], {
     stop: "52361", name: "Blk 1", width: box.clientWidth, from: -60, to: 120,
     distances: [{from: 8, to: 82.5, label: "74 m to the stop line"},
                 {from: 8, to: 168, label: "160 m asked for a new bay", asked: true}]
   });

   Options, all optional
     stop, name   for the text alternative
     width        width of the drawing in pixels: pass the width of its box, so that the letters keep their size (default 720)
     from, to     stretch of road to draw, metres from the stop, positive ahead of the bus (default: what the distances need)
     distances    [{from, to, label, asked}] along the road, metres from the stop. asked: true draws a broken line, for a
                  distance that a rule asks for and that is not there
     bus          false: no bus; a number or a list of numbers: metres of the front of each bus from the stop
     theme        "light" or "dark"; without it the drawing follows the reader's system
     key          false: no key under the drawing
     id           start of the ids inside the drawing (default: from the stop code)
   StopPlan.text(record, options) gives the text alternative alone. Labels and names are escaped. */
(function (root, make) {
  const api = make();
  if (typeof module === "object" && module.exports) module.exports = api; else root.StopPlan = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const BUS_LONG = 18, BUS_WIDE = 2.55, BOX_WIDE = 3, LETTER = 12, ROW = 26, WALK = 10;     // WALK: metres that src/stop_plan.py draws behind the kerb (LEFT)

  // kind in the record: [name in the key, line width in pixels, dashes]. Drawn in this order, the last one on top.
  const KINDS = {
    o: ["line on another level", 1, "1 3"],
    m: ["solid white line", 1.1, ""],
    w: ["lane line", 1.2, "7 5"],
    c: ["centre line", 2, "11 3"],
    e: ["edge line", 1.2, "2.5 3"],
    g: ["give-way line", 1.8, "3 2.5"],
    z: ["zigzag before a zebra crossing", 1.2, ""],
    n: ["yellow box", 1.2, ""],
    s: ["outline of the stop", 2.2, ""],
    v: ["yellow line along the kerb", 3.4, ""],
    b: ["bus lane", 2.6, "16 3"],
    f: ["full-day bus lane", 2.6, "14 3 3 3"],
    p: ["bus priority box", 1.6, "3 3"],
    q: ["give-way to buses line", 3.2, "4 3"],
    x: ["crossing with signals", 1.8, "2 2"],
    k: ["kerb", 1.9, ""],
    t: ["stop line", 3.6, ""]
  };
  const LIGHT = {ink: "#1d2730", soft: "#4a5864", ground: "#eef0ed", k: "#1d2730", w: "#6c7a86", c: "#6c7a86", m: "#7a8791", e: "#6c7a86", g: "#4a5864", z: "#7a8791",
    t: "#1d2730", x: "#0b6b78", s: "#8f6400", v: "#8f6400", b: "#8f6400", f: "#b3261e", p: "#8f6400", q: "#8f6400", n: "#8f6400", o: "#7a8791",
    bay: "#c9dcee", bus: "#1f5f99", buslabel: "#ffffff", halo: "#ffffff"};
  const DARK = {ink: "#eef1f4", soft: "#b8c3cc", ground: "#20272e", k: "#eef1f4", w: "#97a5b1", c: "#97a5b1", m: "#7f8d99", e: "#97a5b1", g: "#b8c3cc", z: "#7f8d99",
    t: "#eef1f4", x: "#5cc6d6", s: "#e8b93c", v: "#e8b93c", b: "#e8b93c", f: "#ff8a80", p: "#e8b93c", q: "#e8b93c", n: "#e8b93c", o: "#7f8d99",
    bay: "#2b4a66", bus: "#7cb7ea", buslabel: "#10161b", halo: "#12171c"};

  const escape = s => String(s).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
  const number = v => typeof v === "number" && isFinite(v);
  const fix = v => (Math.round(v * 10) / 10 || 0).toString();

  /** [x, y, dx, dy, ...] in tenths of a metre -> [[x, y], ...] in metres. x: along the travel of the bus, y: to its left. */
  function points(numbers) {
    const out = []; let x = 0, y = 0;
    for (let i = 0; i + 1 < numbers.length; i += 2) { x += numbers[i]; y += numbers[i + 1]; out.push([x / 10, y / 10]); }
    return out;
  }

  /** The road line of a record: at(s, d) is the place s metres along it from the stop and d metres to its left; joints: metres of its corners. */
  function road(record) {
    const p = points(record.way), s = [record.from];
    for (let i = 1; i < p.length; i++) s.push(s[i - 1] + Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]));
    const at = function (where, d) {
      let i = 0; while (i < p.length - 2 && s[i + 1] < where) i++;
      const long = s[i + 1] - s[i], ux = (p[i + 1][0] - p[i][0]) / long, uy = (p[i + 1][1] - p[i][1]) / long, t = where - s[i];
      return [p[i][0] + ux * t - uy * (d || 0), p[i][1] + uy * t + ux * (d || 0)];
    };
    return {at: at, joints: s, first: s[0], last: s[s.length - 1]};
  }

  /** Places every 4 m from a to b at d metres to the left. */
  function along(way, a, b, d) {
    const out = [way.at(a, d)];
    for (let s = Math.ceil((a + 0.01) / 4) * 4; s < b; s += 4) out.push(way.at(s, d));
    out.push(way.at(b, d)); return out;
  }

  /** The drawn strip between a and b, as triangles that all turn the same way. (One outline would leave holes where the road bends sharply.) */
  function strip(record, way, a, b) {
    const out = [], left = record.side[0], right = record.side[1], s = [a].concat(way.joints.filter(v => v > a && v < b), [b]);
    const add = (p, q, r) => { const turn = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]); if (turn) out.push(turn > 0 ? [p, q, r] : [p, r, q]); };
    for (let i = 1; i < s.length; i++) {
      const e = Math.min(1e-6, (s[i] - s[i - 1]) / 3), p = way.at(s[i - 1] + e, left), q = way.at(s[i - 1] + e, right), r = way.at(s[i] - e, left), t = way.at(s[i] - e, right);
      add(p, q, r); add(q, t, r);
      if (i + 1 < s.length) {                                   // the wedge on the outer side of a corner; on the inner side the two pieces overlap
        const c = way.at(s[i], 0), v = way.at(s[i] + e, left), w = way.at(s[i] + e, right), bend = (r[0] - t[0]) * (v[1] - w[1]) - (r[1] - t[1]) * (v[0] - w[0]);
        if (bend < 0 && left > 0) { if (right < 0) add(c, r, v); else { add(r, v, t); add(v, w, t); } }
        if (bend > 0 && right < 0) { if (left > 0) add(c, t, w); else { add(r, v, t); add(v, w, t); } }
      }
    }
    return out;
  }

  /** The stretch of road to draw. Without from and to: the stop, the bus and every distance, and a little more. */
  function stretch(record, options, way) {
    let a = -40, b = 60;
    for (const x of options.distances || []) { a = Math.min(a, x.from - 12, x.to - 12); b = Math.max(b, x.from + 18, x.to + 18); }
    a = number(options.from) ? options.from : a; b = number(options.to) ? options.to : b;
    a = Math.max(a, way.first); b = Math.min(b, way.last);
    return b - a >= 10 ? [a, b] : [way.first, way.last];
  }

  /** Front ends of the buses to draw, metres from the stop. */
  function buses(record, options) {
    if (options.bus === false || !record.bus) return [];
    if (Array.isArray(options.bus)) return options.bus.filter(number);
    return [number(options.bus) ? options.bus : record.bus[0]];
  }

  /** Kinds of line that can be seen between a and b. */
  function seen(record, way, a, b) {
    const box = bounds(strip(record, way, a, b).flat());
    return Object.keys(KINDS).filter(k => (record.lines[k] || []).some(line => points(line).some((p, i, all) => {
      const q = all[Math.max(i - 1, 0)];
      return Math.max(p[0], q[0]) > box[0] && Math.min(p[0], q[0]) < box[2] && Math.max(p[1], q[1]) > box[1] && Math.min(p[1], q[1]) < box[3];
    })));
  }

  const bounds = p => [Math.min(...p.map(v => v[0])), Math.min(...p.map(v => v[1])), Math.max(...p.map(v => v[0])), Math.max(...p.map(v => v[1]))];
  const list = names => names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];

  /** Text alternative: what the drawing shows, in sentences. */
  function text(record, options) {
    options = options || {}; const way = road(record), ab = stretch(record, options, way), out = [];
    const here = [options.stop ? "stop " + options.stop : "the stop", options.name].filter(Boolean).join(", ");
    out.push("Plan of the road at " + here + ", drawn to scale and seen from above. Buses travel from left to right. The stop is on the upper side of the road, on the left of the bus.");
    out.push("It shows the road from " + Math.round(Math.max(-ab[0], 0)) + " m before to " + Math.round(Math.max(ab[1], 0)) + " m after the stop.");
    if (record.bay) out.push("The stop is a bay: the kerb is set back from the lanes.");
    if (buses(record, options).length) out.push("A bus 18 m long is drawn at the stop for size.");
    const names = seen(record, way, ab[0], ab[1]).filter(k => !"mcezgo".includes(k)).map(k => k === "k" ? "" : KINDS[k][0]).filter(Boolean).reverse();
    if (names.length) out.push("Besides the kerb, LTA's map layers show here: " + list(names) + ".");
    for (const x of options.distances || []) out.push((x.asked ? "Asked for: " : "Marked: ") + x.label + ".");
    return out.join(" ");
  }

  /** A round length for the scale bar that takes 50 to 130 pixels. */
  const bar = scale => [100, 50, 20, 10, 5, 2, 1].find(m => m * scale <= 130) || 1;

  /** About how wide a text is, pixels. */
  const wide = (s, size) => String(s).length * size * 0.56;

  function svg(record, options) {
    options = options || {};
    const W = Math.max(240, options.width || 720), way = road(record), ab = stretch(record, options, way), a = ab[0], b = ab[1], pad = 6;
    const zone = strip(record, way, a, b), marks = (options.distances || []).filter(x => number(x.from) && number(x.to));
    const reach = marks.reduce((all, x) => all.concat(along(way, Math.max(x.from, a), Math.max(Math.min(x.to, b), x.from), record.side[0])), []), box = bounds(zone.flat().concat(reach));
    const scale = (W - 2 * pad) / Math.max(box[2] - box[0], 1), id = String(options.id || "plan-" + (options.stop || "stop")).replace(/[^\w-]/g, "-");

    // the distances run along the road outside the drawn strip, one row each
    const rows = marks.map((x, i) => ({x: x, d: record.side[0] + (12 + i * ROW) / scale, from: Math.max(x.from, a), to: Math.min(x.to, b)})).filter(r => r.to - r.from > 0.5);
    let high = box[3]; for (const r of rows) for (const p of along(way, r.from, r.to, r.d)) high = Math.max(high, p[1] + 20 / scale);
    const X = x => pad + (x - box[0]) * scale, Y = y => pad + (high - y) * scale, P = p => fix(X(p[0])) + "," + fix(Y(p[1]));
    const line = (p, close) => "M" + p.map(P).join("L") + (close ? "Z" : ""), floor = Y(box[1]);
    const say = (x, y, s, more) => '<text x="' + fix(x) + '" y="' + fix(y) + '" ' + (more || "") + ">" + escape(s) + "</text>";
    const out = [];

    out.push('<use class="ground" href="#' + id + '-z"/><g clip-path="url(#' + id + '-c)">');
    if (record.bay) out.push('<path class="bay" d="' + line(points(record.bay), true) + '"/>');
    // LTA stores a bus priority box as one line along the middle of its lane; it is shown 3 m wide
    if (record.lines.p) out.push('<path class="band" stroke-width="' + fix(BOX_WIDE * scale) + '" d="' + record.lines.p.map(v => line(points(v))).join("") + '"/>');
    for (const k of Object.keys(KINDS)) if (record.lines[k]) out.push('<path class="l ' + k + '" d="' + record.lines[k].map(v => line(points(v))).join("") + '"/>');
    for (const front of buses(record, options)) {
      const turn = record.bus[3] * Math.PI / 180, ux = Math.cos(turn), uy = Math.sin(turn), on = front - record.bus[0], x = record.bus[1] + ux * on, y = record.bus[2] + uy * on;
      const corner = (s, w) => [x - ux * s + uy * w, y - uy * s - ux * w], mid = corner(BUS_LONG * 0.58, BUS_WIDE / 2);
      out.push('<path class="bus" d="' + line([corner(BUS_LONG, 0), corner(0.9, 0), corner(0, BUS_WIDE / 2), corner(0.9, BUS_WIDE), corner(BUS_LONG, BUS_WIDE)], true) + '"/>');
      if (BUS_WIDE * scale >= 10 && BUS_LONG * scale >= 60) out.push(say(X(mid[0]), Y(mid[1]) + 3.4, "18 m bus", 'class="onbus" transform="rotate(' + fix(-Math.atan2(uy, ux) * 57.29578) + " " + fix(X(mid[0])) + " " + fix(Y(mid[1])) + ')"'));
    }
    out.push("</g>");

    if (a <= 0 && b >= 0) {                                     // the stop, its name on the footpath
      const x = X(record.stop[0]), y = Y(record.stop[1]), kerb = Y(way.at(0, record.side[0] - WALK)[1]), left = x > W - 70;
      out.push('<circle class="stop" cx="' + fix(x) + '" cy="' + fix(y) + '" r="4.5"/>' + say(x + (left ? -8 : 8), Math.min(y - 4, kerb - 6), "Stop", 'class="name"' + (left ? ' text-anchor="end"' : "")));
    }
    for (const r of rows) {                                     // the distances
      const p = along(way, r.from, r.to, r.d), kind = r.x.asked ? " asked" : "", long = wide(r.x.label, LETTER);
      const end = (s, shown) => shown ? '<path class="end" d="' + line([way.at(s, r.d + 4 / scale), way.at(s, record.side[0] - WALK - 2)]) + '"/>' : "";
      const q = way.at(r.to - 5 / scale, r.d + 4 / scale), o = way.at(r.to - 5 / scale, r.d - 4 / scale);      // runs on past the drawing: an arrow head
      const past = r.x.to > b ? '<path class="end" d="' + line([q, p[p.length - 1], o]) + '"/>' : "";
      out.push(end(r.from, r.x.from >= a) + end(r.to, r.x.to <= b) + past + '<path class="mark' + kind + '" d="' + line(p) + '"/>');
      out.push(say(Math.max(Math.min(X(p[0][0]) + 6, W - long - pad), pad), Y(p[0][1]) - 5, r.x.label, 'class="label"'));
    }

    // foot: scale bar, direction of travel, north, key
    let y = floor + 20; const m = bar(scale), long = m * scale, h = record.deg * Math.PI / 180, nx = Math.cos(h), ny = -Math.sin(h), cx = W - 16;
    out.push('<path class="rule" d="M' + pad + "," + fix(y - 4) + "v4h" + fix(long) + 'v-4"/>' + say(pad + long + 6, y + 1, m + " m", 'class="foot"'));
    out.push('<path class="arrow north" d="M' + fix(cx - nx * 8) + "," + fix(y - 3 - ny * 8) + "L" + fix(cx + nx * 8) + "," + fix(y - 3 + ny * 8) + "M" + fix(cx + nx * 8 - (nx + ny) * 4) + "," + fix(y - 3 + ny * 8 - (ny - nx) * 4)
      + "L" + fix(cx + nx * 8) + "," + fix(y - 3 + ny * 8) + "L" + fix(cx + nx * 8 - (nx - ny) * 4) + "," + fix(y - 3 + ny * 8 - (ny + nx) * 4) + '"/>' + say(cx - 14, y + 1, "N", 'class="foot" text-anchor="end"'));
    const travel = "Buses travel this way", room = Math.max(pad + long + 50, W / 2 - wide(travel, LETTER) / 2 - 12), fits = room + wide(travel, LETTER) + 76 < W, at = fits ? room : pad;
    if (!fits) y += 20;                                         // on a phone it goes to its own row
    out.push(say(at, y + 1, travel, 'class="foot"') + '<path class="arrow way" d="M' + fix(at + wide(travel, LETTER) + 2) + "," + fix(y - 3) + 'h22m-5,-4l5,4l-5,4"/>');
    if (options.key !== false) {
      const items = [["k", ""]].concat(record.bay ? [["bay", "bay"]] : [], buses(record, options).length ? [["bus", "bus 18 m long, for size"]] : []).concat(seen(record, way, a, b).filter(k => k !== "k").reverse().map(k => [k, ""]));
      let x = pad; y += 24;
      for (const it of items) {
        const name = it[1] || KINDS[it[0]][0] + (it[0] === "p" ? ", shown 3 m wide" : ""), w = 28 + wide(name, LETTER) + 14;
        if (x > pad && x + w > W) { x = pad; y += 19; }
        out.push((it[1] ? '<rect class="' + it[0] + '" x="' + fix(x) + '" y="' + fix(y - 9) + '" width="22" height="10"/>' : '<path class="l ' + it[0] + '" d="M' + fix(x) + "," + fix(y - 4) + 'h22"/>') + say(x + 28, y, name, 'class="foot"')); x += w;
      }
    }
    const H = y + 10, colours = c => Object.keys(c).map(k => "--" + k + ":" + c[k]).join(";"), me = "." + id, theme = options.theme;
    const style = me + "{" + colours(theme === "dark" ? DARK : LIGHT) + ";font:" + LETTER + "px system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}"
      + (theme ? "" : "@media(prefers-color-scheme:dark){" + me + "{" + colours(DARK) + "}}")
      + me + " .ground{fill:var(--ground);stroke:var(--ground);stroke-width:.7}" + me + " .bay{fill:var(--bay)}" + me + " .l{fill:none;stroke-linejoin:round}" + me + " .band{fill:none;stroke:var(--p);opacity:.4}"
      + Object.keys(KINDS).map(k => me + " ." + k + "{stroke:var(--" + k + ");stroke-width:" + KINDS[k][1] + (KINDS[k][2] ? ";stroke-dasharray:" + KINDS[k][2] : "") + "}").join("")
      + me + " .bus{fill:var(--bus);stroke:var(--ground);stroke-width:1}" + me + " .stop{fill:var(--halo);stroke:var(--ink);stroke-width:2.5}"
      + me + " text{fill:var(--ink);paint-order:stroke;stroke:var(--halo);stroke-width:3px;stroke-linejoin:round}" + me + " text.onbus{fill:var(--buslabel);stroke:none;font-size:10px;font-weight:600;text-anchor:middle}"
      + me + " text.name," + me + " text.label{font-weight:600}" + me + " text.foot{stroke:none;fill:var(--soft)}"
      + me + " .mark{fill:none;stroke:var(--ink);stroke-width:2}" + me + " .asked{stroke-dasharray:6 4}" + me + " .end{fill:none;stroke:var(--ink);stroke-width:1}"
      + me + " .rule," + me + " .arrow{fill:none;stroke:var(--soft);stroke-width:1.5}";
    return '<svg xmlns="http://www.w3.org/2000/svg" class="' + id + '" role="img" aria-labelledby="' + id + "-t " + id + '-d" viewBox="0 0 ' + fix(W) + " " + fix(H) + '" width="100%" style="max-width:' + fix(W) + 'px;height:auto;display:block">'
      + '<title id="' + id + '-t">' + escape("Plan of " + (options.stop ? "stop " + options.stop : "the stop") + ", to scale") + '</title><desc id="' + id + '-d">' + escape(text(record, options)) + "</desc><style>" + style + '</style><defs><path id="' + id + '-z" d="' + zone.map(t => line(t, true)).join("") + '"/><clipPath id="' + id + '-c"><use href="#' + id + '-z"/></clipPath></defs>'
      + out.join("") + "</svg>";
  }

  return {
    svg: svg, text: text, points: points, road: road, strip: (record, a, b) => strip(record, road(record), a, b), KINDS: KINDS,
    /** Address of the file that holds a stop. */
    file: (stop, folder) => (folder || "plans/") + String(stop).slice(0, 3) + ".json",
    CREDIT: "Kerb lines and road markings: LTA, September 2026, Singapore Open Data Licence. Road line: \u00a9 OpenStreetMap contributors."
  };
});
