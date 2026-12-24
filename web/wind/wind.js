// Wind-loading calculations: how much snow a wind can carry, and how that adds up per direction.
// No page access, so tests run it in Node (tests/test_wind.py). The terrain half is
// pipeline/src/terrain_pipeline/wind.py.
const Wind = (() => {
  const DIRS = 16, SECTOR = 360 / DIRS, NODATA = 15;
  const THRESHOLD = 24;   // km/h: below this, wind carries almost no snow
  const REFERENCE = 36;   // km/h (10 m/s): one hour of it counts as 1 unit of transport
  const SATURATION = 20;  // units on a fully sheltered slope that fill about two thirds of the scale
  const MAX_HOLD = 6;     // hours a reading stands for when the next ones are missing
  const LEVELS = [[0.08, "none marked"], [0.35, "light"], [0.7, "moderate"], [Infinity, "heavy"]];

  // Snow carried in one hour, in units. Transport grows with about the fourth power of wind speed.
  const transport = kmh => kmh >= THRESHOLD ? (kmh / REFERENCE) ** 4 : 0;

  // [{ at (ms), hours, kmh, gust, dir }] from table rows; each row lasts until the next one, up to MAX_HOLD.
  function hours(rows, col, stepHours) {
    const known = rows.filter(r => Number.isFinite(r[col.wind]) && Number.isFinite(r[col.dir]));
    return known.map((r, i) => {
      const at = Date.parse(r[col.at]), next = known[i + 1] ? Date.parse(known[i + 1][col.at]) : at + stepHours * 3600e3;
      return { at, hours: Math.min(MAX_HOLD, (next - at) / 3600e3), kmh: r[col.wind], gust: r[col.gust] ?? null, dir: ((r[col.dir] % 360) + 360) % 360 };
    });
  }
  // Units of transport per wind sector over some hours. A direction between two sectors is shared between them.
  function rose(list, factor = 1) {
    const w = new Float64Array(DIRS);
    for (const h of list) {
      const amount = transport(h.kmh * factor) * h.hours;
      if (!amount) continue;
      const s = h.dir / SECTOR, k = Math.floor(s), f = s - k;
      w[k % DIRS] += amount * (1 - f);
      w[(k + 1) % DIRS] += amount * f;
    }
    return w;
  }
  const strength = units => 1 - Math.exp(-units / SATURATION);  // 0..1, for colour and words
  const word = s => LEVELS.find(([max]) => s < max)[1];

  // Drift potential 0..14 (15 = no data) of pixel i for sector k, from the RGBA images of the pipeline.
  const level = (images, i, k) => (images[k / 6 | 0][i * 4 + ((k % 6) >> 1)] >> (4 * (k % 2))) & 15;
  // Strength at pixel i for a rose, or null where any needed sector has no data.
  function at(images, i, weights, levels = 14) {
    let sum = 0;
    for (let k = 0; k < DIRS; k++) {
      const v = level(images, i, k);
      if (v === NODATA) return null;
      sum += v / levels * weights[k];
    }
    return strength(sum);
  }
  // Paints strengths for the whole region into RGBA pixels: colour table of 256 entries, clear outside the region.
  function paint(images, weights, table, out, levels = 14) {
    const used = [];
    for (let k = 0; k < DIRS; k++) if (weights[k] > 0) used.push([images[k / 6 | 0], (k % 6) >> 1, 4 * (k % 2), Float32Array.from({ length: 16 }, (_, v) => v === NODATA ? NaN : v / levels * weights[k])]);
    const n = out.length / 4;
    let marked = 0;
    for (let i = 0; i < n; i++) {
      let sum = 0;
      for (const [img, ch, shift, value] of used) sum += value[(img[i * 4 + ch] >> shift) & 15];
      const s = sum > 0 ? Math.round(strength(sum) * 255) : 0;  // NaN (no data) stays clear
      if (s) marked++;
      const o = i * 4, t = s * 4;
      out[o] = table[t]; out[o + 1] = table[t + 1]; out[o + 2] = table[t + 2]; out[o + 3] = table[t + 3];
    }
    return marked;
  }
  // The direction most snow came from (degrees), or null when none moved.
  function mainDirection(weights) {
    let e = 0, n = 0;
    weights.forEach((w, k) => { const a = k * SECTOR * Math.PI / 180; e += w * Math.sin(a); n += w * Math.cos(a); });
    return Math.hypot(e, n) > 1e-9 ? (Math.atan2(e, n) * 180 / Math.PI + 360) % 360 : null;
  }
  const NAMES = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  const name = deg => NAMES[Math.round((((deg % 360) + 360) % 360) / 22.5) % 16];
  return { DIRS, NODATA, THRESHOLD, transport, hours, rose, strength, word, level, at, paint, mainDirection, name };
})();
