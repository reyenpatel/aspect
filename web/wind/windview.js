// Wind-loading panel for the 3D explorer (web/terrain-viewer/): marks slopes where a forecast, measured
// or chosen wind could have piled up snow. Uses the explorer's globals (map, manifest, baseUrl, esc,
// readPixel) with conditions.js and wind.js.
const WindView = (() => {
  const $ = id => document.getElementById(id);
  const W = { at: 0, wind: 2, gust: 3, dir: 4 }, F = { at: 0, wind: 3, gust: 4, dir: 5 };  // columns: weather, stations
  const REQUIRED = ["title", "files", "width", "height", "corners", "source", "resolution_m", "date", "method", "limitations"];
  // Aqua to white: not an ATES colour, and not the planner's magenta.
  const RAMP = [[0, 38, 160, 158, 0], [0.08, 38, 160, 158, 0], [0.2, 38, 175, 170, 0.5], [0.5, 80, 225, 212, 0.8], [1, 238, 255, 252, 0.96]];
  const RIDGE = { forecast: 1.5, station: 1 };
  let meta, region, doc = null, active = false, images = null, loading = null, canvas, ctx, pixels, table;
  let sources = [], src = null, list = [], index = 0, playing = 0, weights = new Float64Array(Wind.DIRS), factor = 1.5, units = "metric", onToggle = () => {};
  let own = { dir: 270, kmh: 50, hours: 6 };

  const speed = kmh => units === "metric" ? `${Math.round(kmh)} km/h` : `${Math.round(kmh / 1.609344)} mph`;
  const height = m => units === "metric" ? `${Math.round(m).toLocaleString("en-US")} m` : `${Math.round(m * 3.28084).toLocaleString("en-US")} ft`;
  const when = ms => Aspect.time(new Date(ms).toISOString(), doc?.timezone);

  const HTML = `
    <button class="hide" id="windClose">Close wind view</button>
    <h1>Wind loading</h1>
    <p class="note"><strong>An approximation.</strong> It marks slopes where this wind could pile up snow, judged from the shape of the
      ground. It is not a measurement, and unmarked slopes can hold wind slabs too.</p>
    <div id="windForecast" class="meta">Check the official avalanche forecast before every trip.</div>
    <h2><label for="windSource">Wind from</label></h2>
    <select id="windSource"></select>
    <p id="windMsg" role="status"></p>
    <div id="windOwn" hidden>
      <label>Blowing from <output id="ownDirVal"></output><input id="ownDir" type="range" min="0" max="337.5" step="22.5"></label>
      <label>Speed on the ridges <output id="ownKmhVal"></output><input id="ownKmh" type="range" min="10" max="120" step="5"></label>
      <label>For <output id="ownHoursVal"></output><input id="ownHours" type="range" min="1" max="48" step="1"></label>
    </div>
    <div id="windSeries">
      <div id="windNow"><svg id="windArrow" viewBox="-20 -20 40 40" width="44" height="44" aria-hidden="true"><circle r="19" fill="none" stroke="#3a3d42"/><path d="M0 14L-8 -10L0 -5L8 -10Z" fill="#e8e8e4"/></svg>
        <div><div id="windRead"></div><div id="windTime" class="meta"></div></div></div>
      <div id="windChart"></div>
      <div class="row play"><button id="windPlay">Play</button>
        <input id="windSlide" type="range" min="0" step="1" aria-label="Time"></div>
      <label>Show <select id="windMode"><option value="sum">Snow moved since the start</option><option value="hour">This moment's wind only</option></select></label>
      <label id="ridgeRow">Wind on the ridges <output id="ridgeVal"></output><input id="ridge" type="range" min="1" max="2.5" step="0.1"></label>
      <p class="meta" id="ridgeNote"></p>
    </div>
    <h2>Likely loading</h2>
    <div id="windLegend"></div><div class="ticks"><span>light</span><span>moderate</span><span>heavy</span></div>
    <p id="windSum" class="meta" role="status"></p>
    <label><input id="windAtes" type="checkbox"> Show the exposure or slope colours underneath</label>
    <h2>Measured wind now</h2><div id="windStations" class="meta"></div>
    <label>Units <select id="windUnits"><option value="metric">Metric</option><option value="imperial">Feet and mph</option></select></label>
    <details><summary>How this is worked out, and its limits</summary><div id="windLimits"></div></details>`;

  const CSS = `
    #wind { top: 10px; right: 54px; width: 340px; max-height: calc(100% - 44px); display: none; box-sizing: border-box; }
    #wind .note { background: #10282a; border: 1px solid #2b6a69; border-radius: 6px; padding: 8px; margin: 6px 0 8px; color: #d6f3f0; }
    #wind [hidden] { display: none !important; } #wind input[type=range], #windSource { width: 100%; box-sizing: border-box; }
    #wind input { accent-color: #50e1d4; } #windMsg { color: #ffd98a; margin: 6px 0; } #windMsg:empty { display: none; }
    #windNow { display: flex; gap: 12px; align-items: center; margin: 10px 0 4px; } #windRead { font-size: 17px; font-weight: 600; }
    #windArrow { flex: none; } #windArrow path { transition: transform .2s; }
    #windChart svg { display: block; width: 100%; height: 92px; } #windChart text { fill: #a3a6aa; font-size: 11px; paint-order: stroke; stroke: #0c0d0f; stroke-width: 3px; }
    #wind .play { flex-wrap: nowrap; } #windPlay, #windOpen { font: inherit; font-size: 13px; min-height: 32px; padding: 4px 10px; color: inherit;
      background: #1b1d20; border: 1px solid #3a3d42; border-radius: 6px; cursor: pointer; } #windPlay { min-width: 64px; }
    #windOpen { margin: 8px 0 2px 6px; min-height: 36px; }
    #wind button:focus-visible, #windOpen:focus-visible, #wind summary:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
    #windLegend { height: 12px; border-radius: 3px; border: 1px solid #3a3d42; } #wind .ticks { display: flex; justify-content: space-between; font-size: 12px; color: #a3a6aa; }
    #wind details { margin-top: 10px; } #windLimits { font-size: 12px; color: #a3a6aa; } #windForecast .problem { margin: 6px 0; color: #e8e8e4; }
    body.winding #zones, body.winding #showZones2 { display: none !important; }
    @media (max-width: 900px) { #wind { top: auto; bottom: 0; left: 0; right: 0; width: 100%; max-height: 52%; border-radius: 10px 10px 0 0; }
      body.winding .maplibregl-ctrl-bottom-right, body.winding .maplibregl-ctrl-bottom-left, body.winding #readout { display: none !important; } }
    @media (prefers-reduced-motion: reduce) { #windArrow path { transition: none; } }`;

  // ---- colour ----
  function colour(v) {
    const s = Math.min(1, v);
    const i = Math.max(1, RAMP.findIndex(r => r[0] >= s)), [a, b] = [RAMP[i - 1], RAMP[i]], f = (s - a[0]) / (b[0] - a[0]);
    return [1, 2, 3, 4].map(c => a[c] + (b[c] - a[c]) * f);
  }
  function colourTable() {
    const t = new Uint8ClampedArray(256 * 4);
    for (let v = 0; v < 256; v++) { const [r, g, b, a] = colour(v / 255); t.set([r, g, b, a * 255], v * 4); }
    return t;
  }

  // ---- data ----
  async function loadImages() {
    const all = await Promise.all(meta.files.map(async f => {
      const r = await fetch(new URL(f, baseUrl));
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      // the bytes are data, not colours: no premultiplication or colour conversion
      const bmp = await createImageBitmap(await r.blob(), { premultiplyAlpha: "none", colorSpaceConversion: "none" });
      if (bmp.width !== meta.width || bmp.height !== meta.height) throw new Error("unexpected image size");
      const c = new OffscreenCanvas(bmp.width, bmp.height).getContext("2d", { willReadFrequently: true });
      c.drawImage(bmp, 0, 0);
      return c.getImageData(0, 0, bmp.width, bmp.height).data;
    }));
    canvas = document.createElement("canvas"); canvas.width = meta.width; canvas.height = meta.height;
    ctx = canvas.getContext("2d"); pixels = ctx.createImageData(meta.width, meta.height); table = colourTable();
    map.addSource("wind", { type: "canvas", canvas, coordinates: meta.corners, animate: false });
    map.addLayer({ id: "wind", type: "raster", source: "wind", paint: { "raster-resampling": "linear", "raster-fade-duration": 0 } },
      map.getLayer("hillshade") ? "hillshade" : undefined);
    images = all;
  }
  function buildSources() {
    sources = [];
    const w = doc?.sources?.weather, st = doc?.sources?.stations;
    // highest first: ridge wind matters here, not wind in the village
    for (const p of [...(w?.data?.points ?? [])].sort((a, b) => b.elevation_m - a.elevation_m)) {
      const hours = Wind.hours(p.hourly, W, 1);
      if (hours.length) sources.push({ kind: "forecast", id: `f:${p.name}`, group: "Forecast", name: p.name, elevation: p.elevation_m, issued: p.issued, url: p.url, hours });
    }
    for (const s of st?.data?.stations ?? []) {
      const hours = Wind.hours(s.series ?? [], F, 0.5);
      if (hours.length > 6) sources.push({ kind: "station", id: `s:${s.name}`, group: "Measured, past days", name: s.name, elevation: s.elevation_m, url: s.url, hours });
    }
    sources.push({ kind: "own", id: "own", group: "Your own", name: "Set the wind myself", hours: [] });
    const groups = Map.groupBy ? Map.groupBy(sources, s => s.group) : sources.reduce((m, s) => m.set(s.group, [...(m.get(s.group) ?? []), s]), new Map());
    $("windSource").innerHTML = [...groups].map(([g, all]) => `<optgroup label="${esc(g)}">${all.map(s =>
      `<option value="${esc(s.id)}">${esc(s.name)}${s.elevation ? `, ${height(s.elevation)}` : ""}</option>`).join("")}</optgroup>`).join("");
  }
  function choose(id) {
    stop();
    src = sources.find(s => s.id === id) || sources[0];
    $("windSource").value = src.id;
    const mine = src.kind === "own";
    $("windOwn").hidden = !mine; $("windSeries").hidden = mine;
    let note = "";
    if (src.kind === "forecast") {
      const last = src.hours.at(-1).at, issued = Aspect.ago(src.issued);
      note = last < Date.now() ? `This forecast has run out: it ended ${when(last)}. Set the wind yourself, or refresh the conditions.`
        : Aspect.older(src.issued, 18) ? `Old forecast, issued ${issued}.` : "";
    } else if (src.kind === "station" && Aspect.older(new Date(src.hours.at(-1).at).toISOString(), 6)) note = `Old readings: the last one is from ${when(src.hours.at(-1).at)}.`;
    $("windMsg").textContent = note;
    if (!mine) {
      list = src.hours; index = list.length - 1;
      factor = RIDGE[src.kind]; $("ridge").value = factor;
      $("windSlide").max = list.length - 1;
      $("ridgeNote").textContent = src.kind === "forecast"
        ? "Forecasts average the wind over wide areas and read low on ridges. 1.5 times is our assumption; change it if you know better."
        : "Used as measured. Raise it if the station sits lower or more sheltered than the ridges.";
    }
    update();
  }

  // ---- drawing ----
  function update() {
    if (!src) return;
    let parts = list;
    if (src.kind === "own") {
      parts = [{ dir: own.dir, kmh: own.kmh, hours: own.hours }];
      $("ownDirVal").textContent = Wind.name(own.dir); $("ownKmhVal").textContent = speed(own.kmh);
      $("ownHoursVal").textContent = `${own.hours} hour${own.hours === 1 ? "" : "s"}`;
      weights = Wind.rose(parts);
    } else {
      const h = list[index], hour = $("windMode").value === "hour";
      // a single moment is drawn as six hours of that wind, so its pattern can be seen
      parts = hour ? [{ ...h, hours: 6 }] : list.slice(0, index + 1);
      weights = Wind.rose(parts, factor);
      $("windSlide").value = index; $("windSlide").setAttribute("aria-valuetext", when(h.at));
      $("windRead").textContent = `${Wind.name(h.dir)} ${speed(h.kmh)}${h.gust ? `, gusts ${speed(h.gust)}` : ""}`;
      $("windTime").textContent = `${when(h.at)} · ${src.kind === "forecast" ? "forecast" : "measured"}`;
      $("windArrow").querySelector("path").style.transform = `rotate(${h.dir - map.getBearing()}deg)`;
      $("ridgeVal").textContent = factor === 1 ? "as given" : `${factor.toFixed(1)} times as strong`;
      chart();
    }
    const total = weights.reduce((a, b) => a + b, 0), from = Wind.mainDirection(weights);
    $("windSum").textContent = !total
      ? `Nothing is marked: this wind stays below about ${speed(Wind.THRESHOLD)}, the speed at which loose snow starts to drift. Choose “Set the wind myself” to try a stronger one.`
      : `Wind mostly from the ${Wind.name(from)}: look below ridges on ${Wind.name(from + 180)}-facing slopes. ` +
        (src.kind !== "own" && $("windMode").value === "hour" ? "Drawn as if this wind blew for six hours." : "");
    if (!active || !images) return;
    Wind.paint(images, weights, table, pixels.data, meta.levels);
    ctx.putImageData(pixels, 0, 0);
    const s = map.getSource("wind");
    s.play(); s.pause();  // uploads the canvas once
    map.triggerRepaint();
  }
  function chart() {
    const Wd = $("windChart").clientWidth || 310, H = 92, B = 18, t0 = list[0].at, t1 = Math.max(t0 + 1, list.at(-1).at);
    const top = Math.max(40, ...list.map(h => h.kmh * factor)) * 1.1;
    const x = t => 2 + (t - t0) / (t1 - t0) * (Wd - 4), y = v => 4 + (1 - v / top) * (H - B - 4);
    const line = list.map(h => `${x(h.at).toFixed(1)},${y(h.kmh * factor).toFixed(1)}`).join("L");
    const step = Math.max(1, Math.ceil(list.length / 14)), limit = y(Wind.THRESHOLD);
    $("windChart").innerHTML = `<svg viewBox="0 0 ${Wd} ${H}" role="img" aria-label="Ridge wind over time, up to ${speed(top / 1.1)}">
      <path d="M${line}L${x(t1)},${H - B}L${x(t0)},${H - B}Z" fill="#50e1d4" fill-opacity=".14"/><path d="M${line}" fill="none" stroke="#50e1d4" stroke-width="1.8"/>
      <line x1="0" x2="${Wd}" y1="${limit}" y2="${limit}" stroke="#a3a6aa" stroke-dasharray="3 4"/><text x="${Wd - 2}" y="${limit - 4}" text-anchor="end">snow drifts above ${speed(Wind.THRESHOLD)}</text>
      ${list.filter((_, i) => i % step === step >> 1).map(h => `<path transform="translate(${x(h.at).toFixed(1)} ${H - 7}) rotate(${h.dir})" d="M0 6L-3.5 -4.5L0 -2.5L3.5 -4.5Z" fill="#a3a6aa"/>`).join("")}
      <line x1="${x(list[index].at)}" x2="${x(list[index].at)}" y1="0" y2="${H - B}" stroke="#fff" stroke-width="1.5"/></svg>`;
  }
  function stop() { clearInterval(playing); playing = 0; $("windPlay").textContent = "Play"; }
  function play() {
    if (playing) { stop(); return; }
    if (index >= list.length - 1) index = -1;
    const step = Math.max(1, Math.round(list.length / 72));  // the whole period in about 15 seconds
    $("windPlay").textContent = "Pause";
    playing = setInterval(() => { index = Math.min(list.length - 1, index + step); update(); if (index >= list.length - 1) stop(); }, 200);
  }

  // ---- official forecast and measured wind, beside the estimate ----
  function official() {
    const off = manifest.forecast;
    if (!doc) { if (off?.url) $("windForecast").innerHTML = `Official forecast: ${Aspect.link(off.url, off.name || off.url)}`; return; }
    const d = doc.sources?.forecast?.data;
    let html = `Official forecast: ${Aspect.summary(doc)}`;
    if (d?.kind === "slf" && !Aspect.ratings(doc).some(r => r.expired)) {
      const wind = (d.problems ?? []).filter(p => p.type === "wind_slab");
      html += wind.length ? wind.map(p => `<div class="problem"><strong>Wind slab problem in the bulletin</strong><br>${esc(p.core_zone || p.aspects.join(", "))}<details><summary>Read the bulletin's text</summary>${esc(p.comment)}</details></div>`).join("")
        : `<div class="problem">The bulletin lists no wind slab problem.</div>`;
    } else html += `<div class="problem">Read there whether wind slabs are a listed problem today.</div>`;
    $("windForecast").innerHTML = html;
  }
  function stations() {
    const rows = (doc?.sources?.stations?.data?.stations ?? []).filter(s => s.latest?.wind_kmh);
    $("windStations").innerHTML = rows.map(s => {
      const w = s.latest.wind_kmh, g = s.latest.gust_kmh, d = s.latest.wind_dir;
      return `<div>${esc(s.name)}, ${height(s.elevation_m)}: <strong>${d ? `${Wind.name(d.value)} ` : ""}${speed(w.value)}</strong>${g ? `, gusts ${speed(g.value)}` : ""} · ${esc(Aspect.ago(w.at))}${Aspect.older(w.at, 6) ? " (old)" : ""}</div>`;
    }).join("") || "None of the snow stations used here reports wind, so there is nothing to compare the forecast with.";
  }
  function limits() {
    $("windLimits").innerHTML = `<p>${esc(meta.method)}</p><p>Source: ${esc(meta.source)}<br>Resolution: ${esc(meta.resolution_m)} m · Generated: ${esc(meta.date)}</p><ul>${meta.limitations.map(t => `<li>${esc(t)}</li>`).join("")}</ul>`;
  }

  // ---- open, close, start ----
  function under() {  // the class colours step aside, so the loading reads on natural ground
    const show = !active || $("windAtes").checked, picked = [...document.querySelectorAll("#layers input")].findIndex(i => i.checked);
    layerIds.forEach((id, i) => map.setLayoutProperty(id, "visibility", show && i === picked ? "visible" : "none"));
    const v = show && $("showZones").checked ? "visible" : "none";
    for (const id of ["zones-fill", "zones-line"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", v);
  }
  let layerIds = [];
  async function open(on) {
    if (on === active) return;
    active = on;
    document.body.classList.toggle("winding", on);
    $("wind").style.display = on ? "block" : "none";
    $("windOpen").textContent = on ? "Close wind view" : "Wind loading";
    under();
    // on a phone the panel covers the lower half: keep the view's centre in the half that stays visible
    if (innerWidth <= 900) map.easeTo({ padding: { top: 0, left: 0, right: 0, bottom: on ? innerHeight * 0.5 : 0 }, duration: 400 });
    if (map.getLayer("wind")) map.setLayoutProperty("wind", "visibility", on ? "visible" : "none");
    if (!on) { stop(); return; }
    onToggle();
    if (innerWidth < 1100) { $("panel").style.display = "none"; $("showPanel").style.display = "block"; }
    update();
    try { await (loading ??= loadImages()); } catch (err) {
      loading = null; $("windMsg").textContent = `The wind layer could not load (${err.message}).`; return;
    }
    map.setLayoutProperty("wind", "visibility", active ? "visible" : "none");
    update();
  }
  // For the click popup: what this view says about one spot, or "" when it is closed.
  function describe(ll) {
    if (!active || !images) return "";
    const [w, n] = meta.corners[0], [e, s] = meta.corners[2], merc = lat => Math.asinh(Math.tan(lat * Math.PI / 180));
    const x = Math.floor((ll.lng - w) / (e - w) * meta.width), y = Math.floor((merc(n) - merc(ll.lat)) / (merc(n) - merc(s)) * meta.height);
    if (x < 0 || y < 0 || x >= meta.width || y >= meta.height) return "";
    const v = Wind.at(images, y * meta.width + x, weights, meta.levels);
    return `<p class="where"><strong>Wind loading: ${v === null ? "no data" : Wind.word(v)}</strong> <span class="meta">(approximation for the wind shown)</span></p>`;
  }

  function init(name, ids, wantOpen, toggled) {
    meta = manifest.explore?.wind; region = name; layerIds = ids; onToggle = toggled;
    // Safety principle 3: without source, date and limitations the layer is not offered.
    if (!meta || !REQUIRED.every(k => meta[k]) || !meta.limitations.length) return;
    document.head.appendChild(document.createElement("style")).textContent = CSS;
    const card = document.createElement("div");
    card.id = "wind"; card.className = "card"; card.innerHTML = HTML; document.body.append(card);
    const btn = document.createElement("button");
    btn.id = "windOpen"; btn.textContent = "Wind loading"; ($("tourOpen") || $("region")).after(btn);
    btn.addEventListener("click", () => open(!active)); $("windClose").addEventListener("click", () => open(false));
    $("windLegend").style.background = `linear-gradient(90deg, ${Array.from({ length: 11 }, (_, i) => { const c = colour(0.08 + 0.92 * i / 10); return `rgba(${c.slice(0, 3).map(Math.round)},${c[3].toFixed(2)})`; }).join(",")}), #2a2f28`;
    try { units = localStorage.getItem("aspect-units") === "imperial" ? "imperial" : "metric"; } catch { /* no storage */ }
    $("windUnits").value = units;
    $("ownDir").value = own.dir; $("ownKmh").value = own.kmh; $("ownHours").value = own.hours;
    for (const [id, key] of [["ownDir", "dir"], ["ownKmh", "kmh"], ["ownHours", "hours"]]) $(id).addEventListener("input", e => { own[key] = +e.target.value; update(); });
    $("windSource").addEventListener("change", e => choose(e.target.value));
    $("windSlide").addEventListener("input", e => { stop(); index = +e.target.value; update(); });
    $("windPlay").addEventListener("click", play); $("windMode").addEventListener("change", update);
    $("ridge").addEventListener("input", e => { factor = +e.target.value; update(); });
    $("windAtes").addEventListener("change", under);
    $("layers").addEventListener("change", under); $("showZones").addEventListener("change", under);
    $("windUnits").addEventListener("change", e => {
      units = e.target.value; try { localStorage.setItem("aspect-units", units); } catch { /* no storage */ }
      const id = src.id, keep = { index, factor }; buildSources(); choose(id); ({ index, factor } = keep); $("ridge").value = factor; stations(); update();
    });
    map.on("rotate", () => { if (active && src?.kind !== "own") $("windArrow").querySelector("path").style.transform = `rotate(${list[index].dir - map.getBearing()}deg)`; });
    const ready = () => { official(); stations(); limits(); buildSources(); choose(sources[0].id); };
    return Aspect.load(region).then(d => { doc = d; }).catch(() => {}).then(() => { ready(); if (wantOpen) return open(true); });
  }
  return { init, describe, under, close: () => open(false), get active() { return active; } };
})();
