/* The page docs/stops.html: finds, lists and maps the stops of the stop screen, shows a card for one stop and keeps a site check form.
   No library. The data come from src/stop_page.py: stops_index.json (all stops), cards/ (one file per hundred stop codes) and
   plans/ (scale drawings, drawn by stop_plan.js).

   The first part works without a browser and is tested by Node (tests/test_stop_page.py). h() makes every piece of HTML and escapes all
   text and attribute values, so a name from a table cannot become markup. The second part, start(), connects it to the page. */
(function (root, make) {
  const api = make();
  if (typeof module === "object" && module.exports) module.exports = api;
  else { root.Stops = api; api.start(root); }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const PAGE = 25, SEEN = ["yes", "no", "could not see"], COUNTS = ["minutes_watched", "buses_came", "waited_to_pull_out", "could_not_enter"];
  const ANSWER = {y: ["Flag", "flag"], n: ["No flag", "no"], u: ["Cannot tell", "open"], e: ["Our estimate only", "open"]};
  const TOWARDS = {N: "north", NE: "north-east", E: "east", SE: "south-east", S: "south", SW: "south-west", W: "west", NW: "north-west"};

  // ------------------------------------------------------------------------------------------------ HTML
  function Html(text) { this.text = text; }
  Html.prototype.toString = function () { return this.text; };
  const escape = v => String(v).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
  const inner = kids => kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false && k !== "").map(k => k instanceof Html ? k.text : escape(k)).join("");
  /** h("p", {class: "note"}, "text", h("b", null, "more")) -> Html. Texts and attribute values are escaped; an attribute that is true stands alone, one that is false or null is left out. */
  function h(tag, attributes, ...kids) {
    const at = Object.entries(attributes || {}).filter(([, v]) => v !== null && v !== undefined && v !== false).map(([k, v]) => v === true ? " " + k : " " + k + '="' + escape(v) + '"').join("");
    return new Html("<" + tag + at + ">" + (["input", "br"].includes(tag) ? "" : inner(kids) + "</" + tag + ">"));
  }

  // ------------------------------------------------------------------------------------------------ the stops
  /** The stops of stops_index.json as objects. answers: one letter per problem, or "" for a stop that is not judged (then why). */
  function unpack(index) {
    return index.stops.map(v => ({stop: v[0], name: v[1], road: index.roads[v[2]], lon: v[3] / 1e5, lat: v[4] / 1e5, buses: v[5], answers: typeof v[6] === "string" ? v[6] : "",
      why: typeof v[6] === "string" ? "" : index.left_out[v[6]], flags: v[7].map(f => ({problem: f[0], rank: f[1], sure: f[2], line: f[3]}))}));
  }
  const flagOf = (s, problem) => s.flags.find(f => f.problem === problem);

  /** The flagged stops of one problem by rank. o: {problem, many: more than that many buses an hour or 0, clear: only clear data} */
  function choose(stops, o) {
    return stops.filter(s => { const f = flagOf(s, o.problem); return f && (!o.many || s.buses > o.many) && (!o.clear || f.sure === "c"); }).sort((a, b) => flagOf(a, o.problem).rank - flagOf(b, o.problem).rank);
  }

  /** LTA writes "Upp S'goon Rd"; a reader may type "Upper Serangoon Road". Each word stands for the short form behind it as well. */
  const SHORT = Object.fromEntries(("after aft avenue ave before bef block blk boulevard blvd building bldg bukit bt central ctrl centre ctr church ch commonwealth cwealth complex cplx court ct crescent cres drive dr estate est garden gdn "
    + "gardens gdns home hme hospital hosp house hse industrial ind interchange int jalan jln kampong kg lorong lor market mkt mosque mque north nth opposite opp park pk place pl point pt primary pr road rd school sch secondary sec "
    + "serangoon sgoon singapore spore south sth square sq station stn street st sungei sg tanjong tg temple tp terminal ter terrace terr upper upp walk wk woodlands wlands").split(" ").map((w, i, all) => [w, all[i + 1]]).filter((v, i) => i % 2 === 0));
  const plain = v => String(v).toLowerCase().replace(/['\u2019]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  /** All stops whose code starts with the text, or whose name and road hold the start of each word of it. First those that hold the words side by
      side, then those with more flags, then those with more buses. */
  function find(stops, text) {
    const q = plain(text); if (!q) return [];
    if (/^\d{3,5}$/.test(q)) { const hit = stops.filter(s => s.stop.startsWith(q)); if (hit.length) return hit; }
    const words = q.split(" "), all = s => " " + plain(s.name + " " + s.road), brief = words.map(w => SHORT[w] || w).join(" "), whole = s => all(s).includes(" " + q) || all(s).includes(" " + brief) ? 1 : 0;
    const wanted = words.map(w => [w].concat(w.length < 4 ? [] : Object.keys(SHORT).filter(k => k.startsWith(w)).map(k => SHORT[k])));
    return stops.filter(s => { const have = all(s).split(" "); return wanted.every(any => any.some((w, i) => have.some(v => i ? v === w : v.startsWith(w)))); })
      .sort((a, b) => whole(b) - whole(a) || b.flags.length - a.flags.length || (b.buses || 0) - (a.buses || 0) || (a.stop < b.stop ? -1 : 1));
  }

  /** "#52361" -> the card, "#visit=52361" -> the form, anything else -> the list. */
  function where(hash) {
    const m = /^#(visit=)?(\d{5})$/.exec(hash || ""); return m ? {view: m[1] ? "visit" : "card", stop: m[2]} : {view: "list", stop: ""};
  }

  const fileOf = (stop, folder, version) => folder + "/" + stop.slice(0, 3) + ".json" + (version ? "?v=" + version : "");
  const count = v => String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const about = n => n === null ? "" : n < 0.75 ? "less than 1 bus an hour" : n < 1.5 ? "about 1 bus an hour" : "about " + Math.round(n) + " buses an hour";

  // ------------------------------------------------------------------------------------------------ the list
  const lower = v => v.charAt(0).toLowerCase() + v.slice(1);
  function rowHtml(s, index, o) {
    const f = o.found ? null : flagOf(s, o.problem);
    const line = f ? f.line : s.why ? "Not judged: " + lower(s.why).replace(/^lTA/, "LTA") : s.flags.length ? "Flag: " + s.flags.map(v => lower(index.problems[v.problem][1])).join("; ") : "No flag";
    return h("li", null, h("a", {href: "#" + s.stop, "data-stop": s.stop}, h("span", {class: "rank"}, f ? f.rank : s.stop), h("span", {class: "name"}, h("b", null, s.name || "Stop " + s.stop), " ", h("span", null, f ? s.stop + ", " + s.road : s.road)),
      h("span", {class: "line"}, line, f ? h("span", {class: "sure"}, " Data: " + index.sure[f.sure][0]) : null)));
  }

  /** o: {problem, many, clear, found: the text that was searched, or "", page: from 0} */
  function listHtml(list, index, o) {
    const pages = Math.max(Math.ceil(list.length / PAGE), 1), k = Math.min(Math.max(o.page, 0), pages - 1), part = list.slice(k * PAGE, (k + 1) * PAGE), title = index.problems[o.problem][1];
    const what = o.found ? (list.length === 1 ? "1 stop matches \u201c" : count(list.length) + " stops match \u201c") + o.found + "\u201d" : title;
    const filters = [o.many ? "more than " + o.many + " buses an hour" : "", o.clear ? "no known doubt in the data" : ""].filter(Boolean).join(" and ");
    const say = o.found ? (list.length ? "Among all stops, flagged or not." : "Try a five-digit stop code, a name such as Clementi Stn, or a road.")
      : list.length ? count(list.length) + (list.length === 1 ? " stop" : " stops") + (filters ? " with " + filters : "") + ", " + index.problems[o.problem][3] + "."
        : "No stop with " + filters + "." + (o.clear && !o.many ? " For this problem there is always a doubt, because our reading of the room for buses failed a check." : "");
    const pager = pages < 2 ? null : h("nav", {class: "pager", "aria-label": "Pages of the list"}, h("button", {type: "button", "data-page": k - 1, disabled: k === 0}, "Previous " + PAGE),
      h("span", null, (k * PAGE + 1) + " to " + (k * PAGE + part.length) + " of " + count(list.length)), h("button", {type: "button", "data-page": k + 1, disabled: k === pages - 1}, "Next " + PAGE));
    return h("div", {class: "list"}, h("h2", {id: "title", tabindex: -1}, what), h("p", {class: "note", role: "status"}, say), part.length ? h("ol", null, part.map(s => rowHtml(s, index, o))) : null, pager).text;
  }

  // ------------------------------------------------------------------------------------------------ the card
  const badge = letter => h("span", {class: "badge " + ANSWER[letter][1]}, ANSWER[letter][0]);
  const names = v => v.length < 2 ? v.join("") : v.slice(0, -1).join(", ") + " and " + v[v.length - 1];

  function headHtml(s, card) {
    const facts = card ? ["Buses go " + TOWARDS[card.head], card.services + (card.services === 1 ? " service" : " services"), about(card.am) + " in the morning peak, " + about(card.pm).replace(" buses an hour", "").replace(" bus an hour", "") + " in the evening peak",
      card.lanes ? card.lanes + (card.lanes === 1 ? " lane" : " lanes") + " this way" : "", card.limit ? "limit " + card.limit + " km/h" : ""].filter(Boolean).join(" \u00b7 ") : "";
    return h("header", null, h("h2", {id: "title", tabindex: -1}, h("span", {class: "code"}, s.stop), " ", s.name), h("p", {class: "road"}, s.road), facts ? h("p", {class: "note"}, facts) : null);
  }

  /** "Two of four problems flagged: too close to signals and too short for its buses." */
  function sumHtml(s, index) {
    const n = s.flags.length, word = ["No flag", "One of four problems flagged", "Two of four problems flagged", "Three of four problems flagged", "All four problems flagged"][n];
    return h("p", {class: "sum"}, h("b", null, word), n ? ": " + names(s.flags.map(f => lower(index.problems[f.problem][1]))) + "." : " for any of the four problems.");
  }

  function visitsHtml(card, index) {
    return (card.visits || []).map(v => {
      const facts = [[v.minutes_watched, "minutes watched"], [v.buses_came, "buses came"], [v.waited_to_pull_out, "had to wait to pull out"], [v.could_not_enter, "could not enter the stop"]].filter(x => x[0] !== null).map(x => x[0] + " " + x[1]).join(", ");
      return h("section", {class: "visit"}, h("h3", null, "Seen on site on " + v.visited_on), facts ? h("p", null, facts + ".") : null,
        h("ul", null, index.problems.filter(p => v.flags[p[0]]).map(p => h("li", null, h("b", null, p[1] + ": "), {right: "the drawing was right. ", wrong: "the drawing was wrong. "}[v.flags[p[0]].drawing] || "not told whether the drawing was right. ", v.flags[p[0]].why, v.flags[p[0]].seen ? " Seen: " + v.flags[p[0]].seen : ""))),
        v.older_screen ? h("p", {class: "note"}, "The screen has been counted again since this visit.") : null, v.note ? h("p", null, "Note: " + v.note) : null);
    });
  }

  /** The card of one stop. card: its record in cards/, or null for a stop that is not judged. */
  function cardHtml(s, card, index) {
    const back = h("p", {class: "back"}, h("a", {href: "#", "data-back": 1}, "Back to the list"));
    if (!card) return h("article", {class: "card"}, back, headHtml(s, null), h("p", {class: "sum"}, h("b", null, "Not judged"), ": " + lower(s.why).replace(/^lTA/, "LTA") + ".")).text;
    const answers = index.problems.map((p, i) => {
      const letter = s.answers[i], f = flagOf(s, i), sure = f ? f.sure : letter === "e" ? card.sure : "";
      return h("li", {class: ANSWER[letter][1]}, h("h4", null, p[1], " ", badge(letter)), h("p", null, card.why[i]), sure ? h("p", {class: "note"}, "Data: ", h("b", null, index.sure[sure][0])) : null);
    });
    const measures = (card.measures || []).map(m => h("li", null, h("h4", null, m[0]), h("p", null, h("b", null, "Why: "), m[1]), h("p", null, h("b", null, "Against: "), index.against[m[0]], m[2] ? " " + m[2] : "")));
    const not = (card.not || []).map(m => h("li", null, h("b", null, m[0] + ": "), m[1])), checks = (card.checks || []).map(c => h("li", null, c[1]));
    const form = h("a", {class: "button main", href: "#visit=" + s.stop}, "Open the site check form");
    return h("article", {class: "card"}, back, headHtml(s, card), sumHtml(s, index), checks.length ? h("p", {class: "actions first"}, form) : null,
      h("section", {class: "plan", "aria-label": "Drawing"}, h("div", {id: "plan", class: "drawing"}, h("p", {class: "note"}, "Loading the drawing")),
        h("p", {class: "pair", id: "stretch"}, h("button", {type: "button", "data-stretch": "near", "aria-pressed": "true"}, "At the stop"), h("button", {type: "button", "data-stretch": "all", "aria-pressed": "false"}, "Whole drawing")),
        h("p", {class: "credit", id: "credit"})),
      visitsHtml(card, index),
      h("section", null, h("h3", null, "The four questions"), h("ul", {class: "answers"}, answers), card.doubts ? h("p", null, h("b", null, "Less sure because: "), card.doubts) : null, card.seen ? h("p", null, h("b", null, "Also seen: "), card.seen) : null),
      measures.length || not.length ? h("section", null, h("h3", null, "Measures to consider"), h("p", {class: "note"}, measures.length ? "Picked by rules and listed by problem, not by merit. Nobody has judged them on site." : "None is suggested here."), measures.length ? h("ul", {class: "measures"}, measures) : null,
        not.length ? h("details", {open: !measures.length}, h("summary", null, "Not suggested here, and why"), h("ul", null, not)) : null) : null,
      h("section", null, h("h3", null, "What to check on site"), card.time ? h("p", {class: "note"}, card.time, " The time is our guess.") : null, checks.length ? h("ol", {class: "checks"}, checks) : h("p", null, "The screen has no question for this stop."),
        h("p", {class: "actions"}, form, h("button", {type: "button", class: "button", "data-copy": "link"}, "Copy the link to this card"),
          h("a", {class: "button", href: "https://www.openstreetmap.org/?mlat=" + s.lat + "&mlon=" + s.lon + "#map=19/" + s.lat + "/" + s.lon, rel: "noopener noreferrer"}, "Open in OpenStreetMap"), h("a", {class: "button", href: "speed.html#" + s.stop}, "Morning speed of the road")), h("p", {class: "said", role: "status"}))).text;
  }

  // ------------------------------------------------------------------------------------------------ the site check form
  const keyOf = stop => "stop-visit-" + stop;
  /** An empty visit. checks: [[kind, sentence], ...] of the card. */
  function blank(stop, checks, day, screen) {
    const v = {stop: stop, visited_on: day, start_time: "", minutes_watched: "", buses_came: "", waited_to_pull_out: "", could_not_enter: "", note: "", screen: screen};
    for (let i = 1; i <= 5; i++) { v["check_" + i] = checks[i - 1] ? checks[i - 1][0] : ""; v["answer_" + i] = ""; v["measured_" + i] = ""; }
    return v;
  }
  function keep(store, v) { try { store.setItem(keyOf(v.stop), JSON.stringify(v)); return true; } catch (e) { return false; } }
  function kept(store, stop) { try { const v = JSON.parse(store.getItem(keyOf(stop))); return v && v.stop === stop ? v : null; } catch (e) { return null; } }
  function forget(store, stop) { try { store.removeItem(keyOf(stop)); } catch (e) { /* nothing was kept */ } }
  /** Puts a visit under a key of its own, with its day and hour and, where that key is taken, a number, so that no visit ever writes over another. */
  function setAside(store, v) {
    try {
      const first = [keyOf(v.stop), v.visited_on, v.start_time].join(" "), text = JSON.stringify(v); let key = first; for (let n = 2; store.getItem(key) !== null; n++) key = first + " " + n;
      store.setItem(key, text); return true;
    } catch (e) { return false; }
  }
  /** The checks of a kept visit when its card cannot be loaded: the question of each kind stands for the sentence. */
  const inShort = (v, index) => ({checks: [1, 2, 3, 4, 5].map(i => v["check_" + i]).filter(k => index.checks[k]).map(k => [k, index.checks[k][0]])});
  /** All visits kept in this browser, those set aside included, by stop and day. */
  function all(store) {
    const out = [], order = v => v.stop + v.visited_on + v.start_time;
    for (let i = 0; store && i < store.length; i++) { try { const k = store.key(i), v = JSON.parse(store.getItem(k)); if (v && k.startsWith(keyOf(v.stop))) out.push(v); } catch (e) { /* not a visit */ } }
    return out.sort((a, b) => order(a) < order(b) ? -1 : 1);
  }
  /** Something was filled in, not only the day. */
  const begun = v => [...COUNTS, "start_time", "note", 1, 2, 3, 4, 5].some(k => typeof k === "number" ? v["answer_" + k] || v["measured_" + k] : v[k]);

  const cell = v => /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
  /** One line per visit, in the columns that src/stop_visits.py reads. */
  const csv = (visits, columns) => [columns, ...visits.map(v => columns.map(c => cell(String(v[c] === undefined || v[c] === null ? "" : v[c]))))].map(r => r.join(",")).join("\r\n") + "\r\n";

  /** The visit in words, for a message or an e-mail. */
  function words(v, s, checks, index) {
    const out = ["Site check at bus stop " + v.stop + ", " + s.name + ", " + s.road, [v.visited_on, v.start_time ? "from " + v.start_time : "", v.minutes_watched ? v.minutes_watched + " minutes watched" : ""].filter(Boolean).join(", ")];
    const counts = [["buses_came", "Buses that came"], ["waited_to_pull_out", "Had to wait to pull out"], ["could_not_enter", "Could not enter the stop"]].filter(c => v[c[0]] !== "").map(c => c[1] + ": " + v[c[0]]);
    if (counts.length) out.push(counts.join("; "));
    checks.forEach((c, i) => { const q = index.checks[c[0]], m = v["measured_" + (i + 1)]; out.push((i + 1) + ". " + c[1], "   " + q[0] + " " + (v["answer_" + (i + 1)] || "not answered") + (m ? ". " + q[1] + ": " + m : "")); });
    if (v.note) out.push("Note: " + v.note);
    return out.join("\n") + "\n";
  }

  /** What does not fit together, in words; empty when all is well. */
  function odd(v) {
    const n = k => v[k] === "" ? NaN : Number(v[k]), out = [];
    if (n("waited_to_pull_out") > n("buses_came")) out.push("More buses waited to pull out than came.");
    if (n("could_not_enter") > n("buses_came")) out.push("More buses could not enter than came.");
    if (COUNTS.some(k => n(k) % 1)) out.push("Minutes and buses are whole numbers.");
    if (COUNTS.concat([1, 2, 3, 4, 5].map(i => "measured_" + i)).some(k => n(k) < 0)) out.push("A number is below 0.");
    return out.join(" ");
  }

  /** The time of day for "Started at" when the first entry of today's visit is made; empty for another day or when a time is there. */
  const startsNow = (v, day, clock) => v.start_time || v.visited_on !== day ? "" : clock;

  /** others: are there other visits in this browser? */
  function formHtml(s, card, index, v, others) {
    const checks = card && card.checks || [], number = (name, label, step) => h("div", {class: "count"}, h("label", {for: name}, label), h("div", {class: "steps"}, step ? h("button", {type: "button", "data-step": -1, "data-for": name, "aria-label": "One less: " + label}, "\u2212") : null,
      h("input", {id: name, name: name, type: "number", inputmode: step ? "numeric" : "decimal", min: 0, step: step ? 1 : "any", value: v[name]}), step ? h("button", {type: "button", "data-step": 1, "data-for": name, "aria-label": "One more: " + label}, "+") : null));
    const each = checks.map((c, i) => { const q = index.checks[c[0]], k = i + 1; return h("fieldset", {class: "check"}, h("legend", null, k + ". " + c[1]), h("p", {class: "ask", id: "ask" + k}, q[0]),
      h("div", {class: "choices", role: "radiogroup", "aria-labelledby": "ask" + k}, SEEN.map(a => h("label", null, h("input", {type: "radio", name: "answer_" + k, value: a, checked: v["answer_" + k] === a}), h("span", null, a.charAt(0).toUpperCase() + a.slice(1))))), q[1] ? number("measured_" + k, q[1]) : null); });
    return h("article", {class: "card form"}, h("p", {class: "back"}, h("a", {href: "#" + s.stop}, "Back to the card")), h("header", null, h("h2", {id: "title", tabindex: -1}, "Site check: ", h("span", {class: "code"}, s.stop), " ", s.name), h("p", {class: "road"}, s.road)),
      h("p", {class: "private"}, h("b", null, "Kept only in this browser."), " Nothing is sent anywhere. Copy or download it when you are done. Stay on the footpath, and write no names of people."), h("p", {class: "note", id: "earlier"}),
      card && card.time ? h("p", {class: "note"}, card.time, " The time is our guess.") : null,
      h("form", {id: "visit", autocomplete: "off"},
        h("div", {class: "when"}, h("div", null, h("label", {for: "visited_on"}, "Date"), h("input", {id: "visited_on", name: "visited_on", type: "date", value: v.visited_on})), h("div", null, h("label", {for: "start_time"}, "Started at"), h("input", {id: "start_time", name: "start_time", type: "time", value: v.start_time}))),
        h("h3", null, "While you watch"), number("minutes_watched", "Minutes watched", true), number("buses_came", "Buses that came", true), number("waited_to_pull_out", "Buses that had to wait to pull out", true), number("could_not_enter", "Buses that could not enter the stop", true), h("p", {class: "warn", id: "odd", role: "status"}, odd(v)),
        checks.length ? h("h3", null, "The checks") : null, each, h("div", {class: "free"}, h("label", {for: "note"}, "Note"), h("textarea", {id: "note", name: "note", rows: 3}, v.note))),
      h("details", {class: "look"}, h("summary", null, "Show the drawing"), h("div", {id: "plan", class: "drawing"}), h("p", {class: "credit", id: "credit"})),
      h("p", {class: "actions"}, h("button", {type: "button", class: "button main", "data-copy": "visit"}, "Copy as text"), h("button", {type: "button", class: "button", "data-download": "one"}, "Download CSV"),
        others ? h("button", {type: "button", class: "button", "data-download": "all"}, "Download all kept visits") : null,
        h("button", {type: "button", class: "button", "data-new": 1}, "New visit to this stop"), h("button", {type: "button", class: "button plainer", "data-clear": 1}, "Empty this form")),
      h("p", {class: "said", id: "said", role: "status"}), h("textarea", {id: "byhand", "aria-label": "Text to copy by hand", rows: 8, readonly: true, hidden: true})).text;
  }

  // ------------------------------------------------------------------------------------------------ the map
  /** View {lon, lat: middle; per: pixels per degree} of a map of w by h pixels. A degree of latitude and of longitude are equally long here to 0.03%. */
  const project = (view, w, h, lon, lat) => [w / 2 + (lon - view.lon) * view.per, h / 2 - (lat - view.lat) * view.per];
  const unproject = (view, w, h, x, y) => [view.lon + (x - w / 2) / view.per, view.lat - (y - h / 2) / view.per];
  const LIMITS = {west: 103.6, east: 104.05, south: 1.21, north: 1.48, closest: 60000};
  const whole = (w, h) => ({lon: (LIMITS.west + LIMITS.east) / 2, lat: (LIMITS.south + LIMITS.north) / 2, per: Math.min(w / (LIMITS.east - LIMITS.west), h / (LIMITS.north - LIMITS.south))});
  /** Zooms by a factor and keeps the place under x, y where it is. Never further out than the island, and its middle stays on it. */
  function zoom(view, w, h, x, y, factor) {
    const per = Math.min(Math.max(view.per * factor, whole(w, h).per), LIMITS.closest), [lon, lat] = unproject(view, w, h, x, y);
    return inside({lon: lon - (x - w / 2) / per, lat: lat + (y - h / 2) / per, per: per}, w, h);
  }
  function inside(view, w, h) {
    const all = whole(w, h); if (view.per <= all.per * 1.001) return all;
    return {per: view.per, lon: Math.min(Math.max(view.lon, LIMITS.west), LIMITS.east), lat: Math.min(Math.max(view.lat, LIMITS.south), LIMITS.north)};
  }
  /** The view that shows all of these stops, at least about 6 km wide. */
  function around(stops, w, h) {
    const lon = stops.map(s => s.lon), lat = stops.map(s => s.lat), [a, b, c, d] = [Math.min(...lon), Math.max(...lon), Math.min(...lat), Math.max(...lat)];
    return inside({lon: (a + b) / 2, lat: (c + d) / 2, per: Math.min(0.8 * w / Math.max(b - a, 0.045), 0.8 * h / Math.max(d - c, 0.045))}, w, h);
  }
  /** The stop nearest to x, y within reach pixels, or null. */
  function nearest(stops, view, w, h, x, y, reach) {
    let best = null, d = reach; for (const s of stops) { const p = project(view, w, h, s.lon, s.lat), e = Math.hypot(p[0] - x, p[1] - y); if (e <= d) { d = e; best = s; } }
    return best;
  }

  /** The stretch of road to draw at first, [from, to]: all distances of the card, at least about 100 m of road. On a narrow screen only the nearer distances, so that the drawing stays large. */
  function stretch(marks, wide) {
    let a = wide ? -45 : -30, b = wide ? 65 : 50; for (const m of marks || []) { a = Math.min(a, m[0] - 10); b = Math.max(b, m[1] + 15); }
    return [Math.max(a, -60), Math.min(b, 180)];
  }

  const api = {h: h, Html: Html, unpack: unpack, choose: choose, find: find, where: where, fileOf: fileOf, about: about, listHtml: listHtml, cardHtml: cardHtml, formHtml: formHtml, blank: blank, keep: keep, kept: kept, forget: forget, setAside: setAside, all: all, begun: begun, startsNow: startsNow, inShort: inShort,
    csv: csv, words: words, odd: odd, project: project, unproject: unproject, whole: whole, zoom: zoom, around: around, nearest: nearest, stretch: stretch, PAGE: PAGE, start: start};

  // ================================================================================================ in the browser
  function start(win) {
    const doc = win.document, body = doc.body, $ = id => doc.getElementById(id), panel = $("panel"), canvas = $("map"), narrow = win.matchMedia("(max-width: 999px)");
    const TITLE = doc.title, files = {}, state = {problem: 0, many: false, clear: false, found: "", page: 0, view: "list", stop: ""};
    let index = null, stops = [], by = {}, list = [];                   // the data, the stops by code, the stops that the filters leave
    let mine = null, near = true, from = "", scrolled = 0, sought = false;      // the visit in the form; which stretch is drawn; the stop opened last
    body.dataset.view = where(win.location.hash).view;                   // before the data are there, so that a card sent as a link does not flash the list
    let store = null; try { store = win.localStorage; store.getItem("x"); } catch (e) { store = null; }

    /** A JSON file, asked for once; after a failure the next call tries again. */
    function load(url) {
      if (!files[url]) { files[url] = win.fetch(url).then(r => { if (!r.ok) throw new Error(url + ": " + r.status); return r.json(); }); files[url].then(() => remember(new URL(url, doc.baseURI).href), () => { delete files[url]; }); }
      return files[url];
    }
    const record = (stop, folder, version) => load(fileOf(stop, folder, version)).then(f => f.stops[stop] || null);
    const cardOf = stop => by[stop].answers ? record(stop, "cards", body.dataset.cards) : Promise.resolve(null);
    const planOf = stop => record(stop, "plans", body.dataset.plans);

    // ---------------------------------------------------------------- the list
    const options = () => ({problem: state.problem, many: state.many ? index.start_with : 0, clear: state.clear, found: state.found, page: state.page});
    const onPage = () => { const k = Math.min(state.page, Math.max(Math.ceil(list.length / PAGE) - 1, 0)); return list.slice(k * PAGE, (k + 1) * PAGE); };
    function showList() {
      state.view = "list"; state.stop = ""; body.dataset.view = "list"; doc.title = TITLE;
      panel.innerHTML = listHtml(list, index, options()); map.back();
    }
    /** After "Back to the list": the row that was opened has the focus again, and on a phone the page stands where it stood. */
    function backToList() {
      showList(); const row = from && panel.querySelector('[data-stop="' + from + '"]'); (row || $("title")).focus({preventScroll: true});
      if (narrow.matches) win.scrollTo(0, scrolled);
    }
    /** A problem, a filter or a search was changed: the list starts again. A search looks at all stops, so no problem is chosen then. */
    function choice() {
      list = state.found ? find(stops, state.found) : choose(stops, options()); state.page = 0; from = ""; $("filters").disabled = !!state.found;
      $("means").textContent = state.found ? "A search looks at all stops, flagged or not." : index.problems[state.problem][2];
      buttons.forEach(b => b.setAttribute("aria-pressed", String(!state.found && +b.dataset.problem === state.problem)));
      if (state.view !== "list") { win.history.pushState(null, "", win.location.pathname + win.location.search); map.forget(); }
      showList(); if (state.found && list.length) map.fit(list); else if (sought) map.fit(null); sought = !!state.found;
    }

    // ---------------------------------------------------------------- the card and the form
    const backLink = () => h("p", {class: "back"}, h("a", {href: "#", "data-back": 1}, "Back to the list"));
    const trouble = what => h("p", {class: "warn"}, what + " could not be loaded. Check the connection and try again. What was opened before on this device can be opened without one.");
    const say = text => { const t = $("said") || panel.querySelector(".said"); if (t) t.textContent = text; };

    async function showStop(kind, stop) {
      const s = by[stop]; if (state.view === "list" && narrow.matches) scrolled = win.scrollY;
      state.view = kind; state.stop = stop; body.dataset.view = kind; from = stop; near = true; mine = null;
      if (!s) panel.innerHTML = h("article", {class: "card"}, backLink(), h("h2", {id: "title", tabindex: -1}, "No stop has the code " + stop)).text;
      else {
        doc.title = (kind === "visit" ? "Site check " : "Bus stop ") + stop + " " + s.name;
        panel.innerHTML = h("article", {class: "card"}, backLink(), h("h2", {id: "title", tabindex: -1}, stop + " " + s.name), h("p", {class: "road"}, s.road), h("p", {class: "wait", role: "status"}, "Loading")).text; map.show(s); toTop();
        let card; try { card = await cardOf(stop); } catch (e) { card = undefined; }
        if (state.view !== kind || state.stop !== stop) return;             // the reader went on while the card was on its way
        const old = card === undefined && store && kept(store, stop);
        if (card === undefined && kind === "visit" && old && begun(old)) { showForm(s, inShort(old, index)); $("earlier").textContent = "The card could not be loaded, so the checks are shown in short. Your earlier entries are filled in."; }
        else if (card === undefined) panel.innerHTML = h("article", {class: "card"}, backLink(), h("h2", {id: "title", tabindex: -1}, stop + " " + s.name), trouble("This card"), old && begun(old) ? h("p", {class: "actions"}, h("a", {class: "button main", href: "#visit=" + stop}, "Open the site check that you began here")) : null).text;
        else if (kind === "card") { panel.innerHTML = cardHtml(s, card, index); if (card) drawPlan(s, card); }
        else showForm(s, card);
      }
      toTop();
    }
    function toTop() {
      $("title").focus({preventScroll: true}); const top = panel.getBoundingClientRect().top;
      if (narrow.matches) win.scrollTo(0, 0); else if (top < 0) win.scrollBy(0, top - 12);
    }

    function showForm(s, card) {
      const checks = card && card.checks || [], old = store && kept(store, s.stop), d = new Date(), two = n => String(n).padStart(2, "0");
      const same = old && [0, 1, 2, 3, 4].every(i => old["check_" + (i + 1)] === (checks[i] ? checks[i][0] : ""));
      const aside = old && !same && begun(old) && setAside(store, old); if (aside) forget(store, s.stop);
      mine = same ? old : blank(s.stop, checks, d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()), index.screen);
      panel.innerHTML = formHtml(s, card, index, mine, all(store).some(v => !same || v.stop !== old.stop || v.visited_on !== old.visited_on || v.start_time !== old.start_time));
      if (!store) say("This browser does not keep the form. Copy or download it before you leave the page.");
      else if (aside) say("The checks for this stop have changed since you filled in this form. Your entries are kept: \u201cDownload all kept visits\u201d has them.");
      else if (old && begun(old)) $("earlier").textContent = "Your earlier entries for this stop are filled in.";
      panel.querySelector(".look").addEventListener("toggle", e => { if (e.target.open && !$("plan").firstChild && card) drawPlan(s, card); });
    }

    async function drawPlan(s, card) {
      const box = $("plan"), marks = card.marks || []; let plan; try { plan = await planOf(s.stop); } catch (e) { plan = undefined; } if (!box.isConnected) return;
      if (!plan) { box.innerHTML = (plan === null ? h("p", {class: "note"}, "There is no drawing of this stop.") : trouble("The drawing")).text; return; }
      const [a, b] = near ? stretch(marks, box.clientWidth >= 480) : [-60, 180];
      box.innerHTML = win.StopPlan.svg(plan, {stop: s.stop, name: s.name, width: box.clientWidth || 600, from: a, to: b, distances: marks.map(m => ({from: m[0], to: m[1], label: m[2], asked: m[3] === 1}))});
      $("credit").textContent = win.StopPlan.CREDIT;
    }

    // ---------------------------------------------------------------- what the reader does
    const buttons = [...doc.querySelectorAll(".problem")];
    buttons.forEach(b => b.addEventListener("click", () => { state.found = ""; $("find").value = ""; state.problem = +b.dataset.problem; choice(); }));
    let timer = 0; const search = () => { win.clearTimeout(timer); state.found = $("find").value.trim(); choice(); };
    $("find").addEventListener("input", () => { win.clearTimeout(timer); timer = win.setTimeout(search, 150); });
    $("tools").addEventListener("submit", e => { e.preventDefault(); search(); if (list.length && list[0].stop === state.found) win.location.hash = state.found; });
    for (const k of ["many", "clear"]) $(k).addEventListener("change", e => { state[k] = e.target.checked; choice(); });

    async function copy(text) {
      try { await win.navigator.clipboard.writeText(text); say("Copied."); return; } catch (e) { /* not allowed here */ }
      const t = $("byhand"); if (!t) { say("The browser did not allow copying. The link is " + text); return; }
      t.hidden = false; t.value = text; t.focus(); t.select(); say("The browser did not allow copying. Copy the text below by hand.");
    }
    function download(name, text) {
      const a = doc.createElement("a"); a.href = win.URL.createObjectURL(new win.Blob(["\ufeff" + text], {type: "text/csv;charset=utf-8"})); a.download = name;
      body.append(a); a.click(); a.remove(); win.setTimeout(() => win.URL.revokeObjectURL(a.href), 10000); say("The file is in your downloads.");
    }
    function take(name, value) {
      const now = new Date(), two = n => String(n).padStart(2, "0"), clock = name === "start_time" ? "" : startsNow(mine, now.getFullYear() + "-" + two(now.getMonth() + 1) + "-" + two(now.getDate()), two(now.getHours()) + ":" + two(now.getMinutes()));
      mine[name] = value; if (clock) { mine.start_time = clock; $("start_time").value = clock; } $("odd").textContent = odd(mine);
      if (store) say(keep(store, mine) ? "Saved in this browser." : "This browser does not keep the form. Copy or download it before you leave the page.");
    }
    async function another() {
      const stop = mine.stop; if (!begun(mine)) { say("This form is still empty."); return; }
      if (!setAside(store, mine)) { say("This browser does not keep the form. Copy or download it first, then empty it."); return; }
      forget(store, stop); await showStop("visit", stop); say("The earlier visit is kept: \u201cDownload all kept visits\u201d has it.");
    }
    async function empty() {
      const stop = mine.stop; if (begun(mine) && !win.confirm("Empty this form? The entries for stop " + stop + " are deleted from this browser.")) return;
      if (store) forget(store, stop); await showStop("visit", stop); say("The form is empty.");
    }

    panel.addEventListener("input", e => { if (mine && e.target.name) take(e.target.name, e.target.value); });
    panel.addEventListener("submit", e => e.preventDefault());
    panel.addEventListener("click", async e => {
      const t = e.target.closest("button, a"), d = t ? t.dataset : {};
      if (d.back) { e.preventDefault(); win.history.pushState(null, "", win.location.pathname + win.location.search); backToList(); }
      else if (d.page) { state.page = +d.page; showList(); $("title").focus({preventScroll: true}); $("title").scrollIntoView({block: "nearest"}); }
      else if (d.stretch) { near = d.stretch === "near"; [...$("stretch").children].forEach(b => b.setAttribute("aria-pressed", String(b === t))); drawPlan(by[state.stop], await cardOf(state.stop)); }
      else if (d.step) { const box = $(d.for); box.value = Math.max((+box.value || 0) + +d.step, 0); take(d.for, box.value); }
      else if (d.copy === "link") copy(win.location.href);
      else if (d.copy === "visit") { let card; try { card = await cardOf(mine.stop); } catch (e) { card = inShort(mine, index); } copy(words(mine, by[mine.stop], card && card.checks || [], index)); }
      else if (d.download === "one") download("stop-visit-" + mine.stop + "-" + mine.visited_on + ".csv", csv([mine], index.columns));
      else if (d.download === "all") download("stop-visits.csv", csv(all(store), index.columns));
      else if (d.new) another(); else if (d.clear) empty();
    });
    for (const kind of ["pointerover", "focusin"]) panel.addEventListener(kind, e => { const row = e.target.closest("[data-stop]"); map.point(row ? row.dataset.stop : ""); });

    // ---------------------------------------------------------------- the map
    const map = (function () {
      let base = null, view = null, before = null, pointed = "", waiting = false, drag = null, pinch = null, tap = null, timer = 0;
      const size = () => { const r = canvas.getBoundingClientRect(); return [r.width, r.height]; };
      const place = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
      const paint = () => { if (!waiting) { waiting = true; win.requestAnimationFrame(() => { waiting = false; draw(); }); } };
      const move = next => { view = inside(next, ...size()); paint(); };

      function draw() {
        const [w, H] = size(); if (!w || !base) return; view = inside(view || whole(w, H), w, H);
        const dpr = win.devicePixelRatio || 1, css = win.getComputedStyle(body), c = k => css.getPropertyValue("--" + k).trim(), g = canvas.getContext("2d"), at = (lon, lat) => project(view, w, H, lon, lat);
        if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(H * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(H * dpr); }
        g.setTransform(dpr, 0, 0, dpr, 0, 0); g.lineJoin = "round"; const closer = view.per / whole(w, H).per, bigger = Math.min(1 + Math.log2(closer) * 0.35, 2);
        const trace = p => p.forEach((q, i) => { const xy = at(q[0], q[1]); if (i) g.lineTo(xy[0], xy[1]); else g.moveTo(xy[0], xy[1]); });
        g.fillStyle = c("sea"); g.fillRect(0, 0, w, H); g.beginPath(); base.land.forEach(trace); g.fillStyle = c("land"); g.fill("evenodd"); g.strokeStyle = c("coast"); g.lineWidth = 1; g.stroke();
        for (const [kind, wide] of [["3", 0.7], ["2", 1.1], ["1", 2]]) {
          if (kind === "3" && closer < 2) continue;                       // secondary roads only when there is room for them
          g.beginPath(); base.roads[kind].forEach(trace); g.strokeStyle = c(kind === "1" ? "road1" : "road2"); g.lineWidth = wide * Math.min(Math.max(closer / 2, 1), 2.5); g.stroke();
        }
        const dot = (s, r, fill, rim, wide) => { const p = at(s.lon, s.lat); g.beginPath(); g.arc(p[0], p[1], r, 0, 7); if (fill) { g.fillStyle = fill; g.fill(); } if (rim) { g.strokeStyle = rim; g.lineWidth = wide; g.stroke(); } };
        const now = onPage(), here = new Set(now.map(s => s.stop)); for (const s of list) if (!here.has(s.stop)) dot(s, 2.2 * bigger, c("rest"));
        for (const s of now) dot(s, 4.2 * bigger, c("now"), c("land"), 1.5);
        g.font = (closer > 3 ? "13px " : "11px ") + css.fontFamily; g.textAlign = "center"; const taken = [];
        for (const [name, lon, lat] of index.areas) {                     // names of areas, the largest first, where they do not cover each other
          const [x, y] = at(lon, lat), half = g.measureText(name).width / 2 + 3, b = [x - half, y - 11, x + half, y + 5];
          if (b[0] < 2 || b[2] > w - 2 || b[1] < 2 || b[3] > H - 2 || taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1])) continue;
          taken.push(b); g.strokeStyle = c("land"); g.lineWidth = 3; g.strokeText(name, x, y); g.fillStyle = c("place"); g.fillText(name, x, y);
        }
        const o = by[state.stop] || by[pointed]; if (o) { dot(o, 8, null, c("land"), 6); dot(o, 8, c("now"), c("ink"), 3); }
      }
      function tip(text, x, y) {
        const t = $("tip"), [w] = size(); t.hidden = !text; if (!text) return;
        t.textContent = text; t.style.left = Math.min(Math.max(x, 100), w - 100) + "px"; t.style.top = (y < 60 ? y + 18 : y - 44) + "px";
      }
      function hint(text) { const t = $("hint"); t.textContent = text; t.hidden = false; win.clearTimeout(timer); timer = win.setTimeout(() => { t.hidden = true; }, 1800); }
      const under = (p, reach) => { const [w, H] = size(); return view && nearest(by[state.stop] ? [...list, by[state.stop]] : list, view, w, H, p[0], p[1], reach); };
      const open = (p, reach) => { const s = under(p, reach); if (s) win.location.hash = s.stop; };
      function closer(factor, p) {                                        // about a place, the open stop or the middle
        const [w, H] = size(), o = by[state.stop], q = p || (o ? project(view, w, H, o.lon, o.lat) : [w / 2, H / 2]); view = zoom(view, w, H, q[0], q[1], factor); paint();
      }

      $("in").addEventListener("click", () => closer(1.8)); $("out").addEventListener("click", () => closer(1 / 1.8)); $("all").addEventListener("click", () => move(whole(...size())));
      canvas.addEventListener("keydown", e => {
        const [w, H] = size(), step = {ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, -60], ArrowDown: [0, 60]}[e.key];
        if (step) { const m = unproject(view, w, H, w / 2 + step[0], H / 2 + step[1]); move({lon: m[0], lat: m[1], per: view.per}); }
        else if (e.key === "+" || e.key === "=") closer(1.8); else if (e.key === "-") closer(1 / 1.8); else return;
        e.preventDefault();
      });
      canvas.addEventListener("wheel", e => {
        if (!e.ctrlKey && !e.metaKey) { hint("Hold Ctrl and turn the wheel to zoom, or use the buttons"); return; }
        e.preventDefault(); closer(Math.exp(-e.deltaY * 0.004), place(e));
      }, {passive: false});
      canvas.addEventListener("pointerdown", e => { if (e.pointerType !== "touch" && e.button === 0) { drag = {at: place(e), view: view, moved: false}; canvas.setPointerCapture(e.pointerId); } });
      canvas.addEventListener("pointermove", e => {
        if (e.pointerType === "touch") return; const p = place(e);
        if (!drag) { const s = under(p, 9); canvas.style.cursor = s ? "pointer" : "grab"; tip(s ? s.stop + " " + s.name : "", p[0], p[1]); return; }
        const dx = p[0] - drag.at[0], dy = p[1] - drag.at[1]; if (Math.hypot(dx, dy) > 4) drag.moved = true;
        if (drag.moved) { tip(""); move({lon: drag.view.lon - dx / drag.view.per, lat: drag.view.lat + dy / drag.view.per, per: drag.view.per}); }
      });
      canvas.addEventListener("pointerup", e => { if (drag && !drag.moved) open(place(e), 9); drag = null; });
      canvas.addEventListener("pointercancel", () => { drag = null; }); canvas.addEventListener("pointerleave", () => tip(""));
      // touch: one finger scrolls the page, two fingers move and zoom the map, a tap opens the stop
      const middle = t => { const a = place(t[0]), b = place(t[1]); return {x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, apart: Math.hypot(a[0] - b[0], a[1] - b[1])}; };
      canvas.addEventListener("touchstart", e => { tap = e.touches.length === 1 ? place(e.touches[0]) : null; if (e.touches.length === 2) { e.preventDefault(); pinch = middle(e.touches); } }, {passive: false});
      canvas.addEventListener("touchmove", e => {
        if (e.touches.length === 2 && pinch) {
          e.preventDefault(); const m = middle(e.touches); move({lon: view.lon - (m.x - pinch.x) / view.per, lat: view.lat + (m.y - pinch.y) / view.per, per: view.per}); closer(m.apart / pinch.apart, [m.x, m.y]); pinch = m;
        } else if (tap) { const p = place(e.touches[0]); if (Math.hypot(p[0] - tap[0], p[1] - tap[1]) > 8) { tap = null; hint("Two fingers move the map"); } }
      }, {passive: false});
      canvas.addEventListener("touchend", e => { if (tap && !e.touches.length) open(tap, 22); tap = null; if (e.touches.length < 2) pinch = null; });

      return {
        paint: paint,
        start: m => {                                                     // docs/basemap.json: steps from point to point
          const line = p => { const out = []; let x = 0, y = 0; for (let k = 0; k + 1 < p.length; k += 2) { x += p[k]; y += p[k + 1]; out.push([x * m.unit_deg, y * m.unit_deg]); } return out; };
          base = {land: m.land.map(line), roads: Object.fromEntries(Object.entries(m.roads).map(([k, v]) => [k, v.map(line)]))};
        },
        point: stop => { if (stop !== pointed) { pointed = stop; paint(); } },
        /** Goes near an open stop and remembers where the map was. On a narrow screen the map is hidden then. */
        show: s => { const [w] = size(); if (w) { before = before || view || whole(...size()); move({lon: s.lon, lat: s.lat, per: Math.max(view ? view.per : 0, w / 0.06)}); } },
        fit: some => move(some ? around(some, ...size()) : whole(...size())),
        back: () => { pointed = ""; if (before) { view = before; before = null; } paint(); },
        forget: () => { before = null; }
      };
    })();

    // ---------------------------------------------------------------- start
    /** docs/stops_offline.js keeps what was opened, for the way to a stop without a connection. On the first visit the page had its files before that script
        ran, so it is told of each one, the card and the drawing of a stop opened from a link included. Later it sees them itself. */
    const worker = win.navigator.serviceWorker, isNew = worker && !worker.controller;
    function remember(...files) { if (isNew) worker.ready.then(r => r.active.postMessage({loaded: files})).catch(() => {}); }
    function offline() {
      if (worker) worker.register("stops_offline.js").catch(() => {});
      remember(win.location.href.split("#")[0], ...win.performance.getEntriesByType("resource").map(v => v.name));
    }
    /** After loading a page again it stands where it stood, with the drawing of the form open if it was open. */
    const PLACE = "stops-place", shelf = (() => { try { return win.sessionStorage; } catch (e) { return null; } })();
    win.addEventListener("pagehide", () => { const look = panel.querySelector(".look"); try { shelf.setItem(PLACE, JSON.stringify({hash: win.location.hash, y: win.scrollY, open: !!(look && look.open)})); } catch (e) { /* not kept here */ } });
    function sameplace() {
      let was = null; try { was = JSON.parse(shelf.getItem(PLACE)); } catch (e) { /* nothing was kept */ } const again = win.performance.getEntriesByType("navigation")[0];
      if (!was || was.hash !== win.location.hash || !again || again.type !== "reload") return;
      const look = panel.querySelector(".look"); if (look && was.open) look.open = true; win.scrollTo(0, was.y);
    }
    const route = () => { const w = where(win.location.hash); if (w.view !== "list") return showStop(w.view, w.stop); backToList(); return null; };
    let wide = win.innerWidth;
    win.addEventListener("resize", () => {
      map.paint(); if (win.innerWidth === wide) return; wide = win.innerWidth; const s = by[state.stop];          // on a phone the height changes with every scroll
      if (s && $("plan") && $("plan").firstChild) cardOf(s.stop).then(card => { if (card) drawPlan(s, card); }).catch(() => {});
    });
    win.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", map.paint);
    Promise.all([load(body.dataset.index), load(body.dataset.map)]).then(([i, m]) => {
      index = i; stops = unpack(i); by = Object.fromEntries(stops.map(s => [s.stop, s])); map.start(m);
      const w = where(win.location.hash), s = by[w.stop]; if (s && s.flags.length) state.problem = [...s.flags].sort((a, b) => a.rank - b.rank)[0].problem;      // a card sent as a link: the map and the list show its problem
      choice(); win.addEventListener("hashchange", route); offline(); if (w.view !== "list") route().then(sameplace);
    }).catch(() => { panel.innerHTML = trouble("The list of stops").text; });
  }
  return api;
});
