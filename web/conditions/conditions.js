// Shared by the home page, the 3D explorer and the conditions page: loads conditions/<region>.json
// (written by conditions_ingest.run) and draws the official danger rating the same way everywhere.
// Ratings are shown as published. Age is judged here, at viewing time: a file that stopped updating
// must look old, whatever it said about itself when it was written.
const Aspect = (() => {
  const cfg = document.currentScript.dataset;
  const HOUR = 3600e3;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const https = u => /^https:\/\//.test(u || "") ? u : "#";
  const link = (url, text) => `<a href="${esc(https(url))}" target="_blank" rel="noopener">${esc(text)}</a>`;
  // European danger scale (EAWS) numbers and colours; avalanche.org sends its own.
  const EAWS = { low: [1, "#ccff66"], moderate: [2, "#ffff00"], considerable: [3, "#ff9900"], high: [4, "#ff0000"], very_high: [5, "#8b0000"] };

  async function load(region) {
    const r = await fetch(`${cfg.data}${encodeURIComponent(region)}.json`, { cache: "no-store" });
    if (!r.ok) throw new Error(`conditions for ${region}: HTTP ${r.status}`);
    return r.json();
  }
  const time = (iso, tz) => iso ? new Intl.DateTimeFormat("en-US", {
    timeZone: tz, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
  }).format(new Date(iso)) : "time unknown";
  function ago(iso, now = Date.now()) {
    const h = (now - Date.parse(iso)) / HOUR;
    if (!Number.isFinite(h)) return "";
    if (h < 0) return "just now";
    if (h < 1) return `${Math.round(h * 60)} min ago`;
    return h < 48 ? `${Math.round(h)} h ago` : `${Math.round(h / 24)} days ago`;
  }
  const older = (iso, hours, now = Date.now()) => !iso || !(now - Date.parse(iso) <= hours * HOUR);
  const words = s => String(s ?? "").replaceAll("_", " ");

  // One entry per published rating: [{ zone, center, url, danger, level, color, from, until, expired, share }]
  function ratings(doc, now = Date.now()) {
    const d = doc.sources?.forecast?.data;
    if (!d) return [];
    const expired = until => !until || Date.parse(until) < now;
    if (d.kind === "avalanche_org") return d.zones.map(z => ({
      zone: z.name, center: z.center, url: z.url, danger: z.danger, level: z.danger_level > 0 ? z.danger_level : null,
      color: z.color, from: z.valid_from, until: z.valid_until, share: z.map_share, offSeason: z.off_season,
      expired: z.danger_level > 0 && expired(z.valid_until),
    }));
    if (d.kind === "slf") return d.ratings.map(r => ({
      zone: d.zone, center: d.center, url: d.url, danger: words(r.danger), level: EAWS[r.danger]?.[0] ?? null,
      color: EAWS[r.danger]?.[1] ?? "#888", from: d.valid_from, until: d.valid_until, elevation: r.elevation,
      period: r.period, expired: expired(d.valid_until),
    }));
    return [];
  }
  function chip(r) {
    if (r.expired) return `<span class="danger expired">Expired <s>${esc(r.level ?? "")} ${esc(r.danger)}</s></span>`;
    const dark = /^#(8b0000|[0-4])/i.test(r.color) || r.level >= 4;
    const color = /^#[0-9a-f]{3,8}$/i.test(r.color) ? r.color : "#888";
    return `<span class="danger" style="background:${color};color:${dark ? "#fff" : "#111"}">${r.level ? `${esc(r.level)} · ` : ""}${esc(r.danger)}</span>`;
  }
  // One line for pages that are not about conditions: rating(s), validity, source link.
  function summary(doc, now = Date.now()) {
    const tz = doc.timezone, f = doc.sources?.forecast, off = doc.official;
    if (f?.data?.kind === "link") return `${link(off.url, off.name)} (rating on their site only)`;
    const all = ratings(doc, now);
    if (!all.length) return `${link(off.url, off.name)} (rating could not be loaded)`;
    const seen = new Map();  // zones that share a rating and validity read as one
    for (const r of all) { const k = `${r.danger}|${r.expired}|${r.center}`; if (!seen.has(k)) seen.set(k, r); }
    const several = seen.size > 1;
    return [...seen.values()].map(r => `${chip(r)} ${several ? `${esc(r.zone)}: ` : ""}${link(r.url, off.name)}
      <span class="when">${r.until ? `${r.expired ? "expired" : "valid until"} ${esc(time(r.until, tz))}` : "no dates published"}</span>`).join("<br>");
  }
  const style = document.createElement("style");
  style.textContent = `.danger{display:inline-block;padding:1px 9px;font-weight:700;text-transform:capitalize;white-space:nowrap}
    .danger.expired{background:#33302b;color:#e8d9a8;border:1px dashed #a08c50}.danger s{opacity:.75;font-weight:400}.when{opacity:.8}`;
  document.head.append(style);
  return { load, time, ago, older, words, ratings, chip, summary, esc, link, https,
    pageUrl: r => cfg.page + encodeURIComponent(r), explorerUrl: r => cfg.explorer + encodeURIComponent(r) };
})();
