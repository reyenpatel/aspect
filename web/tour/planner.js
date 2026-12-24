// Tour planner panel for the 3D explorer (web/terrain-viewer/). Draws a line on the map, reads the
// region's own elevation, slope and exposure tiles along it, and keeps tours in this browser only.
// Uses the explorer's globals (map, manifest, tileImage, unpack, ATES, esc, compass) and tour.js.
const Planner = (() => {
  const $ = id => document.getElementById(id);
  const STORE = "aspect-tours", DRAFT = "aspect-tour-draft", PREFS = "aspect-tour-prefs", UNITS = "aspect-units";
  const STEEP = "#ff4fd8";  // not an ATES colour, so it can't be read as a class
  const SNOW = { normal: 1, deep: 0.7 };
  let region, active = false, points = [], samples = [], stats = null, selected = null, current = null;
  let undo = [], redo = [], token = 0, timer = 0, units = "metric", downloads = null, onToggle = () => {};
  let prefs = { steep: 30, pace: 100, snow: "normal", breaks: 10 };

  const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };
  const goodPoint = p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) && Math.abs(p[0]) <= 180 && Math.abs(p[1]) <= 90;
  const tours = () => { const t = read(STORE, []); return Array.isArray(t) ? t.filter(x => x && x.id && Array.isArray(x.points) && x.points.every(goodPoint)) : []; };

  const metric = () => units === "metric";
  const km = m => metric() ? `${(m / 1000).toFixed(m < 9950 ? 1 : 0)} km` : `${(m / 1609.344).toFixed(m < 16000 ? 1 : 0)} mi`;
  const short = m => m >= 950 ? km(m) : metric() ? `${Math.round(m / 10) * 10} m` : `${Math.round(m * 3.28084 / 50) * 50} ft`;
  const height = m => m == null ? "–" : metric() ? `${Math.round(m).toLocaleString("en-US")} m` : `${Math.round(m * 3.28084).toLocaleString("en-US")} ft`;
  const share = m => { const p = 100 * m / stats.distance; return p > 0 && p < 1 ? "<1%" : `${Math.round(p)}%`; };

  const HTML = `
    <button class="hide" id="tourClose">Close planner</button>
    <h1>Plan a tour</h1>
    <div id="tourForecast" class="meta">Check the official avalanche forecast before every trip.</div>
    <p id="tourHelp" class="meta">Click the map to add points. Drag a point to move it, or drag the line to bend it.</p>
    <div class="row tools">
      <button id="tourUndo">Undo</button><button id="tourRedo">Redo</button>
      <button id="tourBack" title="Add the same line in reverse, back to the start">Return same way</button>
      <button id="tourReverse">Reverse</button><button id="tourClear">Clear</button>
    </div>
    <div class="row tools" id="tourPoint" hidden><span id="tourPointName"></span>
      <button id="tourRemove">Remove point</button><button id="tourTo">Continue to here</button></div>
    <p id="tourMsg" role="status"></p>
    <div id="tourStats" hidden>
      <dl id="tourFacts"></dl>
      <p id="tourGap" class="warn" hidden></p>
      <div id="tourProfile"></div>
      <h2>Terrain the line crosses</h2><div id="tourClasses"></div>
      <h2 id="tourSteepTitle"></h2>
      <label>Highlight slopes of <output id="tourSteepVal"></output> and steeper
        <input id="tourSteep" type="range" min="20" max="50" step="1"></label>
      <ol id="tourSections"></ol>
      <h2>Time estimate</h2>
      <label>Your pace <output id="tourPaceVal"></output> <input id="tourPace" type="range" min="50" max="150" step="5"></label>
      <label>Snow <select id="tourSnow"><option value="normal">Track set or easy</option><option value="deep">Breaking trail or difficult (30% slower)</option></select></label>
      <label>Breaks per hour <select id="tourBreaks"><option value="0">none</option><option value="5">5 min</option><option value="10">10 min</option><option value="15">15 min</option><option value="20">20 min</option></select></label>
      <p class="meta" id="tourRates"></p>
    </div>
    <h2>Save and share</h2>
    <label for="tourName">Name</label><input id="tourName" type="text" maxlength="80" placeholder="Untitled tour" autocomplete="off">
    <div class="row tools"><button id="tourSave">Save</button><button id="tourNew">New tour</button>
      <button id="tourExport">Export GPX</button><button id="tourCopy">Copy GPX</button>
      <button id="tourImport">Import GPX</button><input id="tourFile" type="file" accept=".gpx,application/gpx+xml,application/xml,text/xml" hidden></div>
    <p class="meta">Tours stay in this browser and are never uploaded. To share one or put it on a watch, export its GPX file. Clearing browser data deletes saved tours.</p>
    <ul id="tourList"></ul>
    <label>Units <select id="tourUnits"><option value="metric">Metric</option><option value="imperial">Feet and miles</option></select></label>
    <details><summary>How this is worked out, and its limits</summary><ul id="tourLimits"></ul></details>`;

  const CSS = `
    #planner { top: 10px; right: 54px; width: 350px; max-height: calc(100% - 44px); display: none; box-sizing: border-box; }
    #planner h1 { margin-top: 2px; } #planner .tools { margin: 6px 0; gap: 6px; }
    #planner .tools button, #tourOpen { font: inherit; font-size: 13px; min-height: 32px; padding: 4px 10px; color: inherit; background: #1b1d20;
      border: 1px solid #3a3d42; border-radius: 6px; cursor: pointer; }
    #planner button:disabled { opacity: .4; cursor: default; } #tourOpen { margin: 8px 0 2px; min-height: 36px; }
    #planner button:focus-visible, #tourOpen:focus-visible, #planner summary:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
    #planner [hidden] { display: none !important; }
    #planner input[type=text] { font: inherit; width: 100%; box-sizing: border-box; padding: 6px 8px; background: #1b1d20; color: inherit; border: 1px solid #3a3d42; border-radius: 6px; }
    #planner input[type=range] { width: 100%; }
    #tourFacts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px 8px; margin: 12px 0; }
    #tourFacts div { display: flex; flex-direction: column-reverse; } #tourFacts dt { color: #a3a6aa; font-size: 12px; }
    #tourFacts dd { margin: 0; font-size: 18px; font-weight: 600; }
    #tourMsg:empty { display: none; } #tourMsg, #planner .warn { color: #ffd98a; margin: 6px 0; }
    #tourProfile { position: relative; } #tourProfile svg { display: block; width: 100%; height: 170px; touch-action: none; }
    #tourProfile text { fill: #a3a6aa; font-size: 11px; }
    #tourTip { min-height: 2.9em; font-size: 12px; color: #a3a6aa; }
    #tourClasses div { display: flex; gap: 8px; align-items: center; margin: 3px 0; } #tourClasses div span:last-child { margin-left: auto; white-space: nowrap; }
    #tourSections, #tourList { list-style: none; padding: 0; margin: 6px 0; }
    #tourSections button, #tourList button.open { font: inherit; color: inherit; text-align: left; width: 100%; background: none; border: 1px solid #26282c;
      border-radius: 6px; padding: 6px 8px; margin-bottom: 4px; cursor: pointer; }
    #tourSections button:hover, #tourList button.open:hover { border-color: ${STEEP}; }
    #tourList li { display: flex; gap: 6px; } #tourList button.del { font: inherit; font-size: 12px; color: #a3a6aa; background: none; border: 0; cursor: pointer; }
    #planner details { margin-top: 10px; } #tourLimits { font-size: 12px; color: #a3a6aa; }
    body.planning #zones, body.planning #showZones2 { display: none !important; }
    body.planning .maplibregl-canvas-container.maplibregl-interactive { cursor: crosshair; }
    @media (max-width: 900px) { #planner { top: auto; bottom: 0; left: 0; right: 0; width: 100%; max-height: 52%; border-radius: 10px 10px 0 0; }
      body.planning .maplibregl-ctrl-bottom-right, body.planning .maplibregl-ctrl-bottom-left, body.planning #readout { display: none !important; } }`;

  // ---- line editing ----
  function change(next, keepSelection) {
    undo.push(points); if (undo.length > 200) undo.shift();
    redo = [];
    set(next, keepSelection);
  }
  function set(next, keepSelection) {
    points = next;
    if (!keepSelection) selected = null;
    draw();
    write(`${DRAFT}-${region}`, { points, name: $("tourName").value, id: current });
    clearTimeout(timer);
    timer = setTimeout(measure, 120);
  }
  const line = (coords, properties = {}) => ({ type: "Feature", properties, geometry: { type: "LineString", coordinates: coords } });
  const fc = features => ({ type: "FeatureCollection", features });
  function draw() {
    screen = null;
    map.getSource("tour").setData(fc(points.length > 1 ? [line(points)] : []));
    map.getSource("tour-points").setData(fc(points.map((p, i) => ({ type: "Feature", geometry: { type: "Point", coordinates: p },
      properties: { i, end: i === 0 ? "start" : i === points.length - 1 ? "end" : "", sel: i === selected } }))));
    map.getSource("tour-steep").setData(fc([]));
    $("tourUndo").disabled = !undo.length; $("tourRedo").disabled = !redo.length;
    for (const id of ["tourBack", "tourReverse", "tourExport", "tourCopy", "tourSave"]) $(id).disabled = points.length < 2;
    $("tourClear").disabled = !points.length;
    $("tourPoint").hidden = selected === null;
    if (selected !== null) $("tourPointName").textContent = selected === 0 ? "Start" : selected === points.length - 1 ? "End" : `Point ${selected + 1}`;
    $("tourHelp").hidden = points.length > 2;
  }

  function addLayers() {
    for (const id of ["tour", "tour-steep", "tour-points", "tour-cursor"]) map.addSource(id, { type: "geojson", data: fc([]) });
    const round = { "line-cap": "round", "line-join": "round" };
    map.addLayer({ id: "tour-case", type: "line", source: "tour", layout: round, paint: { "line-color": "#000", "line-width": 9 } });
    map.addLayer({ id: "tour-line", type: "line", source: "tour", layout: round, paint: { "line-color": "#fff", "line-width": 4.5 } });
    map.addLayer({ id: "tour-steep", type: "line", source: "tour-steep", layout: round, paint: { "line-color": STEEP, "line-width": 5 } });
    map.addLayer({ id: "tour-points", type: "circle", source: "tour-points", paint: {
      "circle-radius": ["case", ["get", "sel"], 9, ["!=", ["get", "end"], ""], 8, 5.5],
      "circle-color": ["case", ["get", "sel"], STEEP, ["==", ["get", "end"], "start"], "#fff", "#111"],
      "circle-stroke-color": ["case", ["==", ["get", "end"], "start"], "#111", "#fff"], "circle-stroke-width": 2.5 } });
    map.addLayer({ id: "tour-cursor", type: "circle", source: "tour-cursor", paint: {
      "circle-radius": 7, "circle-color": "#fff", "circle-stroke-color": "#000", "circle-stroke-width": 3 } });
  }
  const LAYERS = ["tour-case", "tour-line", "tour-steep", "tour-points", "tour-cursor"];

  // Hit tests use projected positions: MapLibre's own feature query misses thin lines on 3D terrain.
  // Screen positions are kept until the line or the view changes.
  let screen = null;
  function onScreen() {
    if (screen) return screen;
    const at = p => { const q = map.project(p); return [q.x, q.y]; };
    // legs are bent by the ground in 3D, so each is followed in short pieces
    const parts = points.length > 200 ? 1 : 12;
    screen = points.map((p, i) => {
      const next = points[i + 1], leg = [at(p)];
      for (let k = 1; next && k <= parts; k++) leg.push(at([p[0] + (next[0] - p[0]) * k / parts, p[1] + (next[1] - p[1]) * k / parts]));
      return leg;
    });
    return screen;
  }
  function pointAt(pt, r) {
    let best = null, bd = r;
    onScreen().forEach(([q], i) => { const d = Math.hypot(q[0] - pt.x, q[1] - pt.y); if (d <= bd) { bd = d; best = i; } });
    return best;
  }
  // Index of the leg under the pointer (leg i runs from point i to i + 1), or null.
  function legAt(pt, r) {
    let best = null, bd = r;
    onScreen().forEach((leg, i) => {
      for (let k = 1; k < leg.length; k++) { const { d } = Tour.toSegment([pt.x, pt.y], leg[k - 1], leg[k]); if (d <= bd) { bd = d; best = i; } }
    });
    return best;
  }
  function startDrag(ev) {
    if (!active || (ev.originalEvent.touches?.length ?? 1) > 1 || ev.originalEvent.button > 0 || ev.originalEvent.ctrlKey) return;
    const touch = ev.type === "touchstart", from = ev.point, before = points;
    let i = pointAt(from, touch ? 18 : 10), insert = false;
    if (i === null) {
      const leg = legAt(from, touch ? 14 : 7);
      if (leg === null) return;
      insert = true; i = leg + 1;
    }
    ev.preventDefault();  // this drag moves the line, not the map
    const moveEv = touch ? "touchmove" : "mousemove", upEv = touch ? "touchend" : "mouseup";
    let line = null;
    const step = e => {
      if (!line) {
        if (Math.hypot(e.point.x - from.x, e.point.y - from.y) < 5) return;  // still a click
        line = before.slice();
        if (insert) line.splice(i, 0, null);
      }
      line[i] = [e.lngLat.lng, e.lngLat.lat];
      points = line; draw();
    };
    const up = () => {
      map.off(moveEv, step); removeEventListener(upEv, up);
      if (line) { points = before; swallow = true; setTimeout(() => { swallow = false; }, 50); change(line); }
    };
    map.on(moveEv, step);
    addEventListener(upEv, up);  // also when released outside the map
  }
  let swallow = false;
  function click(ev) {
    if (!active || swallow) return;
    const i = pointAt(ev.point, 10);
    if (i !== null) { selected = selected === i ? null : i; draw(); drawSteep(); return; }
    change([...points, [ev.lngLat.lng, ev.lngLat.lat]]);
  }

  // ---- reading the terrain ----
  async function readTerrain(list) {
    const ex = manifest.explore, out = list.map(s => ({ ...s, ele: null, ates: null, slope: null, aspect: null, release: false, reached: false }));
    // Below this the surface is the flat base drawn around the region, not ground.
    const floor = typeof ex.terrain.base_m === "number" ? ex.terrain.base_m + 20 : -500;
    const tile = (z, [lon, lat]) => {
      const n = 2 ** z, s = Math.sin(lat * Math.PI / 180);
      const fx = (lon + 180) / 360 * n, fy = (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n;
      return { x: Math.floor(fx), y: Math.floor(fy), u: fx - Math.floor(fx), v: fy - Math.floor(fy) };
    };
    await Promise.all([["inspect", ex.inspect.tiles, ex.inspect.zoom], ["terrain", ex.terrain.tiles, ex.terrain.maxzoom]].map(async ([layer, tpl, z]) => {
      const at = out.map(s => tile(z, s.p)), imgs = new Map();
      for (const t of at) imgs.set(`${t.x}/${t.y}`, t);
      await Promise.all([...imgs].map(async ([k, t]) => imgs.set(k, await tileImage(layer, tpl, z, t.x, t.y))));
      out.forEach((s, i) => {
        const { x, y, u, v } = at[i], img = imgs.get(`${x}/${y}`);
        if (!img) return;
        const px = (c, r) => { const o = (Math.max(0, Math.min(img.height - 1, r)) * img.width + Math.max(0, Math.min(img.width - 1, c))) * 4; return img.data.subarray(o, o + 3); };
        if (layer === "inspect") {
          const val = unpack(px(Math.floor(u * img.width), Math.floor(v * img.height)), ex.inspect.aspect_bin_deg || 15);
          if (val.ates !== null) Object.assign(s, { ates: val.ates, slope: val.slope, aspect: val.aspect, release: val.release, reached: val.reached });
          return;
        }
        const fx = u * img.width - 0.5, fy = v * img.height - 0.5, c = Math.floor(fx), r = Math.floor(fy);
        const e = [[c, r], [c + 1, r], [c, r + 1], [c + 1, r + 1]].map(([a, b]) => { const q = px(a, b); return q[0] * 256 + q[1] + q[2] / 256 - 32768; });
        if (Math.min(...e) < floor) return;
        const a = fx - c, b = fy - r;
        s.ele = (e[0] * (1 - a) + e[1] * a) * (1 - b) + (e[2] * (1 - a) + e[3] * a) * b;
      });
    }));
    // Outside the mapped area nothing is guessed, even if an elevation pixel exists.
    out.forEach(s => { if (s.ates === null) s.ele = null; });
    return out;
  }
  async function measure() {
    clearTimeout(timer);
    const mine = ++token;
    const got = points.length > 1 ? await readTerrain(Tour.sample(points)) : [];
    if (mine !== token) return;  // the line changed while tiles loaded
    samples = got;
    show();
  }

  // ---- results ----
  function drawSteep() {
    const out = [];
    let run = null;
    samples.forEach((s, i) => {
      if (s.slope !== null && s.slope >= prefs.steep) {
        run ??= i ? [samples[i - 1].p] : [];
        run.push(s.p);
      } else if (run) { if (run.length > 1) out.push(line(run)); run = null; }
    });
    if (run && run.length > 1) out.push(line(run));
    map.getSource("tour-steep").setData(fc(out));
  }
  function show() {
    $("tourSteepVal").textContent = `${prefs.steep}°`; $("tourPaceVal").textContent = `${prefs.pace}%`;
    $("tourStats").hidden = samples.length < 2;
    cursor(null);
    if (samples.length < 2) { stats = null; drawSteep(); return; }
    const pace = prefs.pace / 100 * SNOW[prefs.snow];
    stats = Tour.analyze(samples, { steep: prefs.steep, pace, breaks: prefs.breaks });
    drawSteep();
    const partial = stats.noElevation > 1, known = stats.noElevation < stats.distance - 1;
    $("tourFacts").innerHTML = [["Distance", km(stats.distance)], ["Climb", known ? height(stats.climb) : "–"], ["Descent", known ? height(stats.descent) : "–"],
      ["Time estimate", known ? Tour.hm(stats.time) : "–"], ["Highest", height(stats.high)], ["Steepest slope", stats.maxSlope === null ? "–" : `${stats.maxSlope}°`],
    ].map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
    $("tourGap").hidden = !partial;
    $("tourGap").textContent = partial ? `${short(stats.noElevation)} of this line is outside the mapped area (no data). Climb, descent, time and slopes leave that part out.` : "";
    $("tourClasses").innerHTML = stats.byClass.map((m, i) => [m, i]).filter(([m]) => m > 0).reverse()
      .map(([m, i]) => `<div><span class="pill" style="background:${ATES[i].color}">${i} ${ATES[i].name}</span><span>${short(m)} · ${share(m)}</span></div>`).join("") +
      (stats.noClass > 1 ? `<div><span class="pill" style="background:#444;color:#fff">No data</span><span>${short(stats.noClass)} · ${share(stats.noClass)}</span></div>` : "") +
      `<div><span>In modelled avalanche start zones</span><span>${short(stats.release)}</span></div>` +
      `<div><span>Where modelled avalanches can run out</span><span>${short(stats.reached)}</span></div>`;
    $("tourSteepTitle").textContent = `Steep parts: ${short(stats.steepLength)} at ${prefs.steep}° or more`;
    const list = stats.sections.filter(s => s.length >= 10).sort((a, b) => b.maxSlope - a.maxSlope || b.length - a.length);
    $("tourSections").replaceChildren(...list.slice(0, 12).sort((a, b) => a.from - b.from).map(s => {
      const li = document.createElement("li"), b = document.createElement("button");
      b.innerHTML = `At ${km(s.from)}, for ${short(s.length)}: up to ${s.maxSlope}°${s.aspect === null ? "" : `, ${compass(s.aspect)}-facing`}<br><span class="meta">ATES ${s.ates} ${ATES[s.ates].name}</span>`;
      b.addEventListener("click", () => { cursor(nearestSample((s.from + s.to) / 2)); look(samples.filter(x => x.d >= s.from - 200 && x.d <= s.to + 200)); });
      li.append(b); return li;
    }));
    if (list.length > 12) $("tourSections").insertAdjacentHTML("beforeend", `<li class="meta">The 12 steepest of ${list.length} parts are listed; all are marked on the map and profile.</li>`);
    const r = Tour.MUNTER, f = v => +(v * pace).toFixed(1);
    $("tourRates").textContent = `Munter method: each kilometre and each 100 m of height counts as one unit. Your settings: ${f(r.up)} units an hour uphill, ${f(r.gentle)} on gentle ground, ${f(r.down)} skiing down (standard: 4, 6 and 10). It leaves out transitions, difficult terrain and route-finding.`;
    profile();
  }
  const nearestSample = d => { let a = 0, b = samples.length - 1; while (a < b) { const m = (a + b) >> 1; if (samples[m].d < d) a = m + 1; else b = m; } return a && d - samples[a - 1].d < samples[a].d - d ? a - 1 : a; };

  let chart = null;
  function profile() {
    const box = $("tourProfile"), W = box.clientWidth || 320, H = 170, L = 6, Rr = 6, T = 20, B = 34, D = stats.distance;
    const known = samples.filter(s => s.ele !== null);
    if (!known.length || !D) { box.innerHTML = ""; chart = null; return; }
    // at least 100 m of height, so flat ground does not look like a mountain
    const mid = (stats.low + stats.high) / 2, span = Math.max(100, stats.high - stats.low) * 1.08, lo = mid - span / 2;
    const x = d => L + d / D * (W - L - Rr), y = e => T + (1 - (e - lo) / span) * (H - T - B);
    const runs = (test) => { const out = []; let r = null; samples.forEach((s, i) => { if (test(s)) (r ??= []).push(i); else if (r) { out.push(r); r = null; } }); if (r) out.push(r); return out; };
    const pts = r => r.map(i => `${x(samples[i].d).toFixed(1)},${y(samples[i].ele).toFixed(1)}`);
    const area = (r, fill, op) => r.length > 1 ? `<path d="M${pts(r).join("L")}L${x(samples[r.at(-1)].d).toFixed(1)},${H - B}L${x(samples[r[0]].d).toFixed(1)},${H - B}Z" fill="${fill}" fill-opacity="${op}"/>` : "";
    const path = (r, c, w) => r.length > 1 ? `<path d="M${pts(r).join("L")}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"/>` : "";
    const ok = runs(s => s.ele !== null), steep = runs(s => s.ele !== null && s.slope !== null && s.slope >= prefs.steep);
    const strip = [];
    samples.forEach((s, i) => { const l = strip.at(-1); if (l && l.c === s.ates) l.b = i; else { if (l) l.b = i; strip.push({ c: s.ates, a: i, b: i }); } });
    const hi = known.reduce((a, b) => b.ele > a.ele ? b : a), hx = x(hi.d);
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Elevation profile, ${height(stats.low)} to ${height(stats.high)} over ${km(D)}. Slopes of ${prefs.steep} degrees or more are listed below.">
      ${ok.map(r => area(r, "#e8e8e4", 0.14)).join("")}${steep.map(r => area(r, STEEP, 0.35)).join("")}
      ${ok.map(r => path(r, "#e8e8e4", 2)).join("")}${steep.map(r => path(r, STEEP, 3)).join("")}
      ${strip.map(s => `<rect x="${x(samples[s.a].d).toFixed(1)}" y="${H - B + 3}" width="${Math.max(0.5, x(samples[s.b].d) - x(samples[s.a].d)).toFixed(1)}" height="8" fill="${s.c === null ? "#333" : ATES[s.c].color}"/>`).join("")}
      <text x="${hx}" y="${y(hi.ele) - 6}" text-anchor="${hx < 50 ? "start" : hx > W - 50 ? "end" : "middle"}">${height(hi.ele)}</text>
      <text x="${L}" y="${H - 6}">start</text><text x="${W / 2}" y="${H - 6}" text-anchor="middle">colour strip: ATES class</text><text x="${W - Rr}" y="${H - 6}" text-anchor="end">${km(D)}</text>
      <line id="tourCross" y1="${T - 6}" y2="${H - B + 11}" stroke="#fff" stroke-dasharray="3 3" visibility="hidden"/></svg>
      <div id="tourTip">Move along the profile to read each spot.</div>`;
    chart = { x, inv: px => (px - L) / (W - L - Rr) * D, W };
    const svg = box.querySelector("svg");
    const hover = e => { const r = svg.getBoundingClientRect(); cursor(nearestSample(chart.inv((e.clientX - r.left) * W / r.width))); };
    svg.addEventListener("pointermove", hover); svg.addEventListener("pointerdown", hover);
    svg.addEventListener("pointerleave", () => cursor(null));
  }
  function cursor(i) {
    const s = i === null ? null : samples[i];
    map.getSource("tour-cursor").setData(fc(s ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: s.p } }] : []));
    const l = $("tourCross"), t = $("tourTip");
    if (!l || !chart) return;
    l.setAttribute("visibility", s ? "visible" : "hidden");
    if (!s) { t.textContent = "Move along the profile to read each spot."; return; }
    l.setAttribute("x1", chart.x(s.d)); l.setAttribute("x2", chart.x(s.d));
    t.textContent = `${km(s.d)} · ` + (s.ates === null ? "no data here" : `${height(s.ele)} · slope ${s.slope ?? "–"}°${s.aspect === null ? "" : `, ${compass(s.aspect)}-facing`} · ATES ${s.ates} ${ATES[s.ates].name}` +
      (s.release ? " · start zone" : "") + (s.reached ? " · runout from above" : ""));
  }

  // ---- saving, GPX ----
  const msg = t => { $("tourMsg").textContent = t; };
  function renderList() {
    const all = tours(), here = all.filter(t => t.region === region), others = all.length - here.length;
    $("tourList").replaceChildren(...here.map(t => {
      const li = document.createElement("li"), o = document.createElement("button"), d = document.createElement("button");
      o.className = "open"; o.textContent = `${t.name} · ${km(Tour.length(t.points))}`; o.setAttribute("aria-pressed", t.id === current);
      o.addEventListener("click", () => { load(t.points, t.name, t.id); });
      d.className = "del"; d.textContent = "Delete"; d.setAttribute("aria-label", `Delete ${t.name}`);
      d.addEventListener("click", () => {
        if (d.textContent === "Delete") { d.textContent = "Confirm?"; setTimeout(() => { d.textContent = "Delete"; }, 4000); return; }
        write(STORE, tours().filter(x => x.id !== t.id)); if (current === t.id) current = null; renderList();
      });
      li.append(o, d); return li;
    }));
    if (others) { const li = document.createElement("li"); li.className = "meta"; li.textContent = `${others} more saved in other regions.`; $("tourList").append(li); }
  }
  function load(pts, name, id) {
    current = id; $("tourName").value = name;
    change(pts.map(p => [p[0], p[1]]));
    renderList(); measure().then(() => look(samples));
  }
  // Brings part of the line into the clear part of the map. In 3D the camera is placed from the line's own
  // height: MapLibre's fitBounds frames sea-level-flat ground and can end up behind a ridge.
  async function look(part) {
    if (!part.length) return;
    const wide = innerWidth > 900, b = part.reduce((a, s) => a.extend(s.p), new maplibregl.LngLatBounds(part[0].p, part[0].p));
    const pad = wide ? { top: 80, bottom: 60, left: $("panel").offsetWidth ? 390 : 50, right: 430 } : { top: 60, bottom: innerHeight * 0.55, left: 40, right: 40 };
    const heights = part.map(s => s.ele).filter(e => e !== null);
    if (!$("threeD").checked || !heights.length) {
      map.fitBounds(b, { padding: pad, maxZoom: 15, duration: 1000 });
      return;
    }
    const ex = +$("exag").value, mid = (Math.min(...heights) + Math.max(...heights)) / 2 * ex, c = b.getCenter();
    const kx = 111320 * Math.cos(c.lat * Math.PI / 180), ky = 110540, bearing = map.getBearing() * Math.PI / 180;
    const size = Math.max(600, Tour.dist(b.getSouthWest().toArray(), b.getNorthEast().toArray()) + Math.max(...heights) - Math.min(...heights));
    // metres seen per pixel at the target, for a line that must fit the clear part both ways
    const perPx = size / Math.max(120, Math.min(innerWidth - pad.left - pad.right, (innerHeight - pad.top - pad.bottom) * 1.4));
    const tan = Math.tan(map.getVerticalFieldOfView() * Math.PI / 360), d = perPx * innerHeight / 2 / tan;
    const right = (pad.right - pad.left) / 2 * perPx, back = (pad.bottom - pad.top) / 2 * perPx * 1.4;
    const move = (r, f) => [c.lng + (r * Math.cos(bearing) + f * Math.sin(bearing)) / kx, c.lat + (f * Math.cos(bearing) - r * Math.sin(bearing)) / ky];
    const pitch = 45 * Math.PI / 180, LL = maplibregl.LngLat, cam = move(right, -back - d * Math.sin(pitch)), camAlt = mid + d * Math.cos(pitch);
    // MapLibre keeps the view's centre on the ground, so aim at the spot where this view meets the ground.
    const ray = Array.from({ length: 100 }, (_, i) => { const t = (i + 1) / 40 * d; return { p: move(right, -back - d * Math.sin(pitch) + t * Math.sin(pitch)), alt: camAlt - t * Math.cos(pitch) }; });
    const hit = (await readTerrain(ray)).find(q => q.ele !== null && q.ele * ex >= q.alt);
    const [aim, aimAlt] = hit ? [hit.p, hit.alt] : [move(right, -back), mid];
    if (!active) return;
    const view = map.calculateCameraOptionsFromTo(LL.convert(cam), camAlt, LL.convert(aim), aimAlt);
    // flyTo can end at the old ground height if the terrain there was still loading: settle on ours,
    // unless the flight was cut short by the user.
    map.once("moveend", () => { if (map.getCenter().distanceTo(LL.convert(aim)) < 1) map.jumpTo(view); });
    map.flyTo({ ...view, duration: 1400, essential: true });
  }
  function save() {
    const all = tours(), name = $("tourName").value.trim() || "Untitled tour", old = all.find(t => t.id === current);
    const t = { id: old ? old.id : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`, name, region, points, saved: new Date().toISOString() };
    if (!write(STORE, old ? all.map(x => x.id === t.id ? t : x) : [...all, t])) { msg("This browser is not storing data, so the tour was not saved. Export it as GPX to keep it."); return; }
    current = t.id; $("tourName").value = name;
    write(`${DRAFT}-${region}`, { points, name, id: current });
    msg(`Saved “${name}” in this browser.`); renderList();
  }
  const tourName = () => $("tourName").value.trim() || `Tour in ${manifest.title.split(",")[0]}`;
  // Points every 50 m or closer, so watches get a real elevation profile from the file.
  async function gpx() { return Tour.toGpx(tourName(), await readTerrain(Tour.sample(points, 50))); }
  async function exportGpx() {
    const filename = `${tourName().normalize("NFKD").replace(/[^\w -]+/g, "").trim().replace(/\s+/g, "-").toLowerCase() || "tour"}.gpx`, data = await gpx();
    if (window.claude?.use || window !== window.top) {  // hosted copy: a framed page can't start a download itself
      if (!downloads) { msg("This view can't save files. Use Copy GPX and paste it into a file ending in .gpx."); return; }
      try { await downloads.save({ filename, data }); msg(`Exported ${filename}.`); } catch { msg("The file was not saved. Copy GPX is the other way out."); }
      return;
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([data], { type: "application/gpx+xml" })); a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    msg(`Exported ${filename}.`);
  }
  async function importGpx(file) {
    try {
      if (file.size > 30e6) throw new Error("The file is larger than 30 MB.");
      const g = Tour.parseGpx(await file.text()), [w, s, e, n] = manifest.bbox;
      if (!g.points.some(p => p[0] >= w && p[0] <= e && p[1] >= s && p[1] <= n)) throw new Error(`This line is outside ${manifest.title}. Switch to its region first, then import it.`);
      load(g.points, (g.name || file.name.replace(/\.gpx$/i, "")).slice(0, 80), null);
      msg(["Imported. Climb and slopes come from this map, not from the file.", ...g.notes].join(" "));
    } catch (err) { msg(err.message); }
  }

  // ---- open, close, start ----
  function open(on) {
    active = on;
    document.body.classList.toggle("planning", on);
    $("planner").style.display = on ? "block" : "none";
    $("tourOpen").textContent = on ? "Close tour planner" : "Plan a tour";
    LAYERS.forEach(id => map.setLayoutProperty(id, "visibility", on ? "visible" : "none"));
    map.doubleClickZoom[on ? "disable" : "enable"]();
    if (on && innerWidth < 1100) { $("panel").style.display = "none"; $("showPanel").style.display = "block"; }
    if (!on) return Promise.resolve();
    onToggle();
    renderList(); draw();
    return measure();
  }
  function setPref(k, v) { prefs[k] = v; write(PREFS, prefs); show(); }

  function init(name, wantOpen, toggled = () => {}) {
    region = name; onToggle = toggled;
    const ex = manifest.explore || {};
    if (!ex.inspect || !ex.terrain) return;  // region built before the 3D products: nothing to read along a line
    document.head.appendChild(document.createElement("style")).textContent = CSS;
    const card = document.createElement("div");
    card.id = "planner"; card.className = "card"; card.innerHTML = HTML; document.body.append(card);
    const btn = document.createElement("button");
    btn.id = "tourOpen"; btn.textContent = "Plan a tour"; $("region").after(document.createElement("br"), btn);
    btn.addEventListener("click", () => open(!active)); $("tourClose").addEventListener("click", () => open(false));

    const p = read(PREFS, {}), num = (v, a, b, d) => typeof v === "number" && v >= a && v <= b ? v : d;
    prefs = { steep: num(p.steep, 20, 50, 30), pace: num(p.pace, 50, 150, 100), snow: p.snow in SNOW ? p.snow : "normal", breaks: [0, 5, 10, 15, 20].includes(p.breaks) ? p.breaks : 10 };
    $("tourSteep").value = prefs.steep; $("tourPace").value = prefs.pace; $("tourSnow").value = prefs.snow; $("tourBreaks").value = prefs.breaks;
    try { units = localStorage.getItem(UNITS) === "imperial" ? "imperial" : "metric"; } catch { /* no storage */ }
    $("tourUnits").value = units;
    $("tourSteep").addEventListener("input", e => setPref("steep", +e.target.value));
    $("tourPace").addEventListener("input", e => setPref("pace", +e.target.value));
    $("tourSnow").addEventListener("change", e => setPref("snow", e.target.value));
    $("tourBreaks").addEventListener("change", e => setPref("breaks", +e.target.value));
    $("tourUnits").addEventListener("change", e => { units = e.target.value; try { localStorage.setItem(UNITS, units); } catch { /* no storage */ } show(); renderList(); });

    const back = () => { if (undo.length) { redo.push(points); set(undo.pop()); } }, forth = () => { if (redo.length) { undo.push(points); set(redo.pop()); } };
    $("tourUndo").addEventListener("click", back); $("tourRedo").addEventListener("click", forth);
    $("tourBack").addEventListener("click", () => change([...points, ...points.slice(0, -1).reverse()]));
    $("tourReverse").addEventListener("click", () => change(points.slice().reverse()));
    $("tourClear").addEventListener("click", () => change([]));
    const remove = () => { if (selected !== null) change(points.filter((_, i) => i !== selected)); };
    $("tourRemove").addEventListener("click", remove);
    $("tourTo").addEventListener("click", () => { if (selected !== null && selected !== points.length - 1) change([...points, points[selected]]); });
    addEventListener("keydown", e => {
      if (!active || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) forth(); else back(); }
      else if (e.key === "Delete" || e.key === "Backspace") remove();
    });
    $("tourSave").addEventListener("click", save);
    $("tourNew").addEventListener("click", () => { current = null; $("tourName").value = ""; msg(""); change([]); renderList(); });
    $("tourExport").addEventListener("click", exportGpx);
    $("tourCopy").addEventListener("click", async () => { try { await navigator.clipboard.writeText(await gpx()); msg("GPX copied."); } catch { msg("The browser refused to copy."); } });
    $("tourImport").addEventListener("click", () => $("tourFile").click());
    $("tourFile").addEventListener("change", e => { const f = e.target.files[0]; e.target.value = ""; if (f) importGpx(f); });
    window.claude?.use?.("downloads").then(d => { downloads = d; }).catch(() => {});

    const src = manifest.layers.filter(l => l.id === "ates" || l.id === "slope");
    $("tourLimits").innerHTML = [
      "This describes terrain along a drawn line. It is not today's danger and says nothing about whether to ski it.",
      "Points are joined by straight lines. Slope is read on the line itself; a slope a few metres to the side can be steeper, and slopes above can reach the line.",
      "Slope angle is that of the ground, not of your track across it.",
      "ATES classes are set over wider areas than slope, so a short steep part can lie inside a low class. Read both.",
      "Climb ignores ups and downs under 5 m. Elevation comes from this map; elevations in an imported file are not used.",
      "Time estimates have not been checked against recorded tours.",
      ...src.map(l => `${esc(l.title)}: ${esc(l.source)}. Resolution ${esc(l.resolution_m)} m, generated ${esc(l.date)}.`),
      ...new Set(src.flatMap(l => l.limitations.map(esc)))].map(t => `<li>${t}</li>`).join("");
    const official = manifest.forecast;
    if (official?.url) $("tourForecast").innerHTML = `Official forecast: ${Aspect.link(official.url, official.name || official.url)}`;
    Aspect.load(region).then(doc => { $("tourForecast").innerHTML = `Official forecast: ${Aspect.summary(doc)}`; }).catch(() => {});

    addLayers();
    map.on("mousedown", startDrag); map.on("touchstart", startDrag); map.on("click", click);
    map.on("mousemove", ev => { if (active) map.getCanvas().style.cursor = pointAt(ev.point, 10) !== null || legAt(ev.point, 7) !== null ? "grab" : ""; });
    for (const e of ["move", "idle"]) map.on(e, () => { screen = null; });  // idle: terrain tiles may have arrived
    let w = innerWidth; addEventListener("resize", () => { if (innerWidth !== w) { w = innerWidth; if (active && stats) profile(); } });
    const d = read(`${DRAFT}-${region}`, null);
    if (d && Array.isArray(d.points) && d.points.every(goodPoint)) { points = d.points; current = d.id ?? null; $("tourName").value = typeof d.name === "string" ? d.name : ""; }
    $("tourName").addEventListener("change", () => write(`${DRAFT}-${region}`, { points, name: $("tourName").value, id: current }));
    open(false);
    if (wantOpen) open(true).then(() => look(samples));
  }
  return { init, close: () => { if (active) open(false); }, get active() { return active; } };
})();
