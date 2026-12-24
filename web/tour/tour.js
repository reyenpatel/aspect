// Tour planner calculations: GPX, sampling a drawn line, climb, time, slope and exposure along it.
// No page access here, so tests/test_tour.py runs this file directly in Node.
// Points are [lon, lat]. Distances are metres along the ground, seen from above (map distance).
const Tour = (() => {
  const R = 6371008.8, RAD = Math.PI / 180;
  // Ups and downs smaller than this are elevation-model noise, not climbing.
  const TURN_M = 5;
  // Time is added up over stretches of about this length, each counted as up, gentle or down.
  const STRETCH_M = 200;
  const GENTLE_GRADE = 0.03;
  // Munter method, in units per hour (1 unit = 1 km of distance or 100 m of height).
  const MUNTER = { up: 4, gentle: 6, down: 10 };

  function dist(a, b) {
    const s = Math.sin((b[1] - a[1]) * RAD / 2) ** 2 +
      Math.cos(a[1] * RAD) * Math.cos(b[1] * RAD) * Math.sin((b[0] - a[0]) * RAD / 2) ** 2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
  }
  const length = pts => pts.reduce((t, p, i) => i ? t + dist(pts[i - 1], p) : 0, 0);

  // ---- GPX ----
  const unxml = s => s.replace(/<!\[CDATA\[([\s\S]*?)\]\]>|&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);/gi, (m, cdata, e) => {
    if (cdata !== undefined) return cdata;
    if (e[0] !== "#") return { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" }[e.toLowerCase()];
    const n = /^#x/i.test(e) ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : "";
  });
  const blocks = (s, tag) => [...s.matchAll(new RegExp(`<(?:\\w+:)?${tag}(?:\\s[^>]*)?>([\\s\\S]*?)</(?:\\w+:)?${tag}\\s*>`, "gi"))].map(m => m[1]);
  function pointsOf(s, tag) {
    const out = [];
    for (const [, attrs] of s.matchAll(new RegExp(`<(?:\\w+:)?${tag}\\s([^>]*)>`, "gi"))) {
      const at = k => { const m = attrs.match(new RegExp(`(?:^|\\s)${k}\\s*=\\s*["']([^"']*)["']`, "i")); return m && m[1].trim() !== "" ? Number(m[1]) : NaN; };
      const lon = at("lon"), lat = at("lat");
      if (!(Math.abs(lat) <= 90 && Math.abs(lon) <= 180)) throw new Error("The file has a point without a valid position.");
      out.push([lon, lat]);
    }
    return out;
  }
  // Reads one line: the longest track, or the longest route when there is no track.
  // Points that change the line by less than a metre are dropped, so long recordings stay editable.
  function parseGpx(text) {
    const s = String(text).replace(/<!--[\s\S]*?-->/g, "");
    if (!/<(?:\w+:)?gpx[\s>]/i.test(s)) throw new Error("This is not a GPX file.");
    const lines = kind => blocks(s, kind).map(b => {
      const segs = kind === "trk" ? blocks(b, "trkseg").map(x => pointsOf(x, "trkpt")).filter(x => x.length) : [pointsOf(b, "rtept")];
      const head = b.split(/<(?:\w+:)?(?:trkseg|rtept|trkpt)[\s>]/i)[0];
      return { name: unxml(blocks(head, "name")[0] || "").trim(), points: segs.flat(), segments: segs.length };
    }).filter(l => l.points.length > 1);
    const all = [lines("trk"), lines("rte")].find(l => l.length);
    if (!all) throw new Error("The file has no track or route with at least two points.");
    all.forEach(l => { l.length = length(l.points); });
    const best = all.reduce((a, b) => b.length > a.length ? b : a);
    const notes = [];
    if (all.length > 1) notes.push(`The file holds ${all.length} lines; the longest was loaded.`);
    if (best.segments > 1) notes.push(`The track has ${best.segments} separate pieces; straight lines join them.`);
    return { name: best.name, points: simplify(best.points, 1), notes };
  }
  const xml = s => String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replace(/[<>&"']/g, c => `&#${c.charCodeAt(0)};`);
  // samples: [{ p: [lon, lat], ele: metres or null }]
  function toGpx(name, samples) {
    const pts = samples.map(({ p, ele }) =>
      `<trkpt lat="${p[1].toFixed(6)}" lon="${p[0].toFixed(6)}">${ele == null ? "" : `<ele>${ele.toFixed(1)}</ele>`}</trkpt>`);
    return `<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Aspect" xmlns="http://www.topografix.com/GPX/1/1">\n` +
      `<trk><name>${xml(name)}</name><trkseg>\n${pts.join("\n")}\n</trkseg></trk>\n</gpx>\n`;
  }

  // Douglas-Peucker, tolerance in metres.
  function simplify(pts, tol) {
    if (pts.length < 3) return pts.slice();
    const kx = R * RAD * Math.cos(pts[0][1] * RAD), ky = R * RAD;
    const xy = pts.map(p => [p[0] * kx, p[1] * ky]);
    const keep = new Uint8Array(pts.length);
    keep[0] = keep[pts.length - 1] = 1;
    const todo = [[0, pts.length - 1]];
    while (todo.length) {
      const [a, b] = todo.pop();
      let worst = tol, at = -1;
      for (let i = a + 1; i < b; i++) {
        const d = toSegment(xy[i], xy[a], xy[b]).d;
        if (d > worst) { worst = d; at = i; }
      }
      if (at > 0) { keep[at] = 1; todo.push([a, at], [at, b]); }
    }
    return pts.filter((_, i) => keep[i]);
  }
  function toSegment(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
    const t = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) : 0;
    return { d: Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy), t };
  }

  // Samples every `step` metres or closer; every drawn point is itself a sample.
  function sample(pts, step = 10, max = 8000) {
    const s = Math.max(step, length(pts) / max), out = [];
    let d = 0;
    pts.forEach((p, i) => {
      if (i) {
        const a = pts[i - 1], l = dist(a, p), n = Math.max(1, Math.ceil(l / s));
        for (let k = 1; k < n; k++) out.push({ p: [a[0] + (p[0] - a[0]) * k / n, a[1] + (p[1] - a[1]) * k / n], d: d + l * k / n });
        d += l;
      }
      out.push({ p, d, vertex: i });
    });
    return out;
  }

  // Indices where the line turns from climbing to descending or back, ignoring noise under TURN_M.
  function turns(e) {
    const out = [0];
    let dir = 0, hi = 0, lo = 0;
    for (let i = 1; i < e.length; i++) {
      if (e[i] > e[hi]) hi = i;
      if (e[i] < e[lo]) lo = i;
      if (dir >= 0 && e[hi] - e[i] >= TURN_M) { if (hi) out.push(hi); dir = -1; lo = i; hi = i; }
      else if (dir <= 0 && e[i] - e[lo] >= TURN_M) { if (lo) out.push(lo); dir = 1; hi = i; lo = i; }
    }
    const last = dir > 0 ? hi : dir < 0 ? lo : 0;
    if (last > out.at(-1)) out.push(last);
    if (e.length - 1 > out.at(-1)) out.push(e.length - 1);
    return out;
  }

  // samples: [{ d, ele, ates, slope, aspect, release, reached }], null where there is no data.
  // opts: { steep: degrees, rates: { up, gentle, down } units/h, pace: factor, breaks: minutes per hour }
  function analyze(samples, opts = {}) {
    const steep = opts.steep ?? 30, rates = { ...MUNTER, ...opts.rates }, pace = opts.pace ?? 1;
    const n = samples.length, total = n ? samples[n - 1].d : 0;
    const res = { distance: total, climb: 0, descent: 0, low: null, high: null, noElevation: 0, moving: 0,
      byClass: [0, 0, 0, 0, 0], noClass: 0, steepLength: 0, release: 0, reached: 0, maxSlope: null, sections: [] };
    let run = [];
    const flush = () => { if (run.length > 1) addRun(run, res, rates, pace); run = []; };
    let sec = null, gap = 0;
    for (let i = 0; i < n; i++) {
      const s = samples[i];
      if (s.ele == null) flush();
      else {
        run.push(s);
        res.low = Math.min(res.low ?? Infinity, s.ele); res.high = Math.max(res.high ?? -Infinity, s.ele);
      }
      // each sample stands for half the way to each neighbour
      const from = i ? (samples[i - 1].d + s.d) / 2 : s.d, to = i + 1 < n ? (s.d + samples[i + 1].d) / 2 : s.d, w = to - from;
      if (s.ele == null) res.noElevation += w;
      if (s.ates == null) res.noClass += w; else res.byClass[s.ates] += w;
      if (s.release) res.release += w;
      if (s.reached) res.reached += w;
      if (s.slope != null) res.maxSlope = Math.max(res.maxSlope ?? 0, s.slope);
      if (s.slope != null && s.slope >= steep) {
        res.steepLength += w;
        if (sec && gap <= 20) { sec.to = to; sec.length += w; }
        else { sec = { from, to, length: w, maxSlope: 0 }; res.sections.push(sec); }
        gap = 0;
        if (s.slope > sec.maxSlope || !sec.at) { sec.maxSlope = s.slope; sec.at = s.p; sec.aspect = s.aspect ?? null; }
        sec.ates = Math.max(sec.ates ?? 0, s.ates ?? 0);
      } else gap += w;
    }
    flush();
    const breaks = Math.min(45, Math.max(0, opts.breaks ?? 0));
    res.time = res.moving * 60 / (60 - breaks);  // hours; `breaks` minutes of every hour out are standing still
    return res;
  }
  function addRun(run, res, rates, pace) {
    const e = run.map(s => s.ele), t = turns(e);
    for (let i = 1; i < t.length; i++) {
      const a = t[i - 1], b = t[i], dz = e[b] - e[a];
      if (dz > 0) res.climb += dz; else res.descent -= dz;
      const len = run[b].d - run[a].d, parts = Math.max(1, Math.round(len / STRETCH_M));
      let from = a;
      for (let k = 1; k <= parts; k++) {
        let to = b;
        if (k < parts) { to = from; while (to < b && run[to].d < run[a].d + len * k / parts) to++; }
        if (to === from) continue;
        const km = (run[to].d - run[from].d) / 1000, up = e[to] - e[from];
        const grade = km ? up / (km * 1000) : 0;
        const rate = grade > GENTLE_GRADE ? rates.up : grade < -GENTLE_GRADE ? rates.down : rates.gentle;
        res.moving += (km + Math.abs(up) / 100) / (rate * pace);
        from = to;
      }
    }
  }
  function hm(hours) {
    const m = Math.round(hours * 12) * 5;  // nearest 5 minutes: the method is no finer than that
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
  }
  return { MUNTER, dist, length, parseGpx, toGpx, simplify, toSegment, sample, turns, analyze, hm };
})();
