// Optional Google Sheet config: the cam and mix lists can come from a sheet anyone with the link can view.
// js/data.js stays the built-in fallback. Importing this module applies the last good sheet config
// (saved in localStorage) to the CAMS and MIXES arrays right away, before the app reads them.
import { CAMS, MIXES } from "./data.js";

export const SHEET_ID = "1tw0g6C7S2HftYwe0hgKdAVgFFBeXga6uNIJNdD_JN94";
export const SHEET_URL = `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit`;
export const csvUrl = (tab) => `https://docs.google.com/spreadsheets/d/${SHEET_ID}/gviz/tq?tqx=out:csv&sheet=${encodeURIComponent(tab)}&headers=1`;

export const STORE_KEY = "windowSeat.sheetConfig.v2"; // bumped so a pre-fix last-good list is not reused as-is
const FETCH_MS = 8000;
const LIBRARY_MS = 4000; // the optional Library tab gets its own, shorter wait
const ID_RE = /^[A-Za-z0-9_-]{11}$/;

/** Library tab (modes framework, docs/modes.md): recorded videos (train, drive, fireplace) and extra music by mode.
 *  Applied in place like CAMS and MIXES; empty when the tab is missing, so the app behaves as without modes. */
export const LIBRARY = [];
export const VIDEO_MODE_IDS = ["train", "drive", "fireplace"];
export const MUSIC_MODE_IDS = ["chill-rap", "anime-lofi", "holiday"];

const BUILTIN = { cams: CAMS.map((c) => ({ ...c })), mixes: MIXES.map((m) => ({ ...m })) };

/** RFC 4180 style CSV: quoted fields, doubled quotes, commas and newlines inside quotes, CRLF. */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  const s = String(text || "").replace(/^\uFEFF/, "");
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (quoted) {
      if (ch === '"') {
        if (s[i + 1] === '"') {
          field += '"';
          i++;
        } else quoted = false;
      } else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && s[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else field += ch;
  }
  if (field !== "" || row.length) {
    row.push(field);
    rows.push(row);
  }
  return rows.filter((r) => r.some((c) => c.trim() !== ""));
}

/** Header row to objects keyed by lowercased, trimmed header names. */
function toObjects(rows) {
  if (!rows.length) return [];
  const head = rows[0].map((h) => h.trim().toLowerCase().replace(/\s+/g, "_"));
  return rows.slice(1).map((r) => Object.fromEntries(head.map((h, i) => [h, (r[i] || "").trim()])));
}

const truthy = (v, dflt) => {
  const t = String(v ?? "").trim().toLowerCase();
  if (!t) return dflt;
  return ["true", "yes", "y", "1", "x", "on"].includes(t);
};

/** The Cams tab's `cast` column: only the explicit value "no" (any case or spacing) keeps a cam off the TV. Blank,
 *  missing, "yes", "web-only" or anything else means castable, so an older sheet without the column keeps every cam on
 *  the TV. "web-only" marks server-stitched ad (SSDAI) cams; since the www.youtube.com embed fix (docs/cast-ssdai.md)
 *  they play on the TV like any other cam, so the value is informational and no longer excludes a cam.
 *  `note` is the original column (castNote or cast) when a stored cam also has a boolean flag. A bare boolean false
 *  (pre-fix last-good list or older phone sender) cannot tell web-only from no, so it is treated as castable. */
export function parseCastable(v, note) {
  // Only a string note counts (Array#map would otherwise pass the index as the second argument).
  const src = typeof note === "string" && note.trim() !== "" ? note : v;
  if (typeof src === "boolean") return true;
  const t = String(src ?? "").trim().toLowerCase().replace(/[\s_-]+/g, "");
  return t !== "no";
}

/** BL-29: true only when the cast column is exactly "web-only" (case, spacing, "_" and "-" variants ignored). An explicit
 *  boolean flag (set by buildConfig, kept in saved lists and phone messages) wins, so a long note truncated in castNote
 *  cannot flip it; a cam without the field (older saved list) is derived from the text note. parseCastable is unchanged. */
export function parseWebOnly(note, flag) {
  if (typeof flag === "boolean") return flag;
  if (typeof note === "string" && note.trim() !== "") return note.trim().toLowerCase().replace(/[\s_-]+/g, "") === "webonly";
  return false;
}

/** Split a tags cell on commas or pipes: trimmed, lowercase, no empties. */
const parseTags = (v) => (Array.isArray(v) ? v : String(v || "").split(/[,|]/)).map((t) => String(t).trim().toLowerCase().slice(0, 40)).filter(Boolean).slice(0, 12);

/** BL-35: the optional `decision` column (Library and Mixes tabs). Only "prioritize" (any case or spacing) marks a row
 *  as prioritized, which gives it twice the weight in random picks. Blank, missing or any other value is a normal row. */
export const parseDecision = (v) => String(v == null ? "" : v).trim().toLowerCase() === "prioritize";

/** Library tab to validated rows. Needs the kind and mode columns (a missing tab can come back as another sheet's CSV,
 *  which has neither). in_rotation counts only when it says true; embeddable defaults to true when blank. */
export function buildLibrary(csv) {
  const rows = parseCsv(csv);
  if (!rows.length) return [];
  const head = rows[0].map((h) => h.trim().toLowerCase().replace(/\s+/g, "_"));
  if (!head.includes("kind") || !head.includes("mode")) return [];
  const out = [];
  for (const r of toObjects(rows)) {
    const item = cleanLibraryRow({ ...r, id: r.youtube_id, durationMin: r.duration_min, inRotation: String(r.in_rotation || "").trim().toLowerCase() === "true", embeddable: truthy(r.embeddable, true), channelUrl: r.channel_url, title: r.name, prioritized: parseDecision(r.decision) });
    if (item && !out.some((o) => o.kind === item.kind && o.mode === item.mode && o.id === item.id)) out.push(item);
  }
  return out;
}

/** One Library row (from the sheet, storage or the phone) or null when it is not valid. */
function cleanLibraryRow(r) {
  if (!r || !ID_RE.test(r.id)) return null;
  const kind = String(r.kind || "").trim().toLowerCase();
  const mode = String(r.mode || "").trim().toLowerCase();
  if (!(kind === "video" ? VIDEO_MODE_IDS : kind === "music" ? MUSIC_MODE_IDS : []).includes(mode)) return null;
  const dur = Number(r.durationMin);
  return {
    kind,
    mode,
    id: r.id,
    title: String(r.title || r.id).slice(0, 200),
    country: String(r.country || "").slice(0, 60),
    city: String(r.city || "").slice(0, 60),
    durationMin: Number.isFinite(dur) && dur > 0 ? dur : 0,
    inRotation: r.inRotation === true,
    embeddable: r.embeddable !== false,
    channel: String(r.channel || "YouTube").slice(0, 120),
    channelUrl: /^https:\/\//.test(r.channelUrl || "") ? r.channelUrl : `https://www.youtube.com/watch?v=${r.id}`,
    prioritized: r.prioritized === true,
  };
}

/** Build validated lists from the CSV texts (the Library text is optional: undefined leaves the library as it is). Bad rows (missing or malformed IDs, duplicates) are skipped. */
export function buildConfig(camsCsv, mixesCsv, libraryCsv) {
  const known = new Map(BUILTIN.cams.map((c) => [c.id, c]));
  const knownMix = new Map(BUILTIN.mixes.map((m) => [m.id, m]));
  const cams = [];
  const seen = new Set();
  let skipped = 0;
  for (const r of toObjects(parseCsv(camsCsv))) {
    const id = r.youtube_id || r.id || "";
    if (!ID_RE.test(id) || seen.has(id)) {
      skipped++;
      continue;
    }
    seen.add(id);
    const base = known.get(id) || {};
    const title = r.name || r.title || base.title || id;
    cams.push({
      id,
      title,
      country: r.country || base.country || "",
      city: r.city || base.city || base.place || "",
      place: r.city || base.place || "Japan",
      region: r.region || "",
      type: (r.type || base.type || "").toLowerCase(),
      tags: r.tags ? parseTags(r.tags) : parseTags(base.tags),
      channel: r.channel || base.channel || "YouTube",
      channelUrl: r.channel_url || base.channelUrl || `https://www.youtube.com/watch?v=${id}`,
      default: truthy(r.in_rotation, true),
      timezone: String(r.timezone || base.timezone || "").trim().slice(0, 64),
      castable: parseCastable(r.cast), // blank or missing column: castable
      castNote: String(r.cast || "").trim().slice(0, 40),
      webOnly: parseWebOnly(r.cast),
    });
  }
  const mixes = [];
  const seenMix = new Set();
  for (const r of toObjects(parseCsv(mixesCsv))) {
    const id = r.youtube_id || r.id || "";
    if (!ID_RE.test(id) || seenMix.has(id)) {
      skipped++;
      continue;
    }
    seenMix.add(id);
    if (!truthy(r.enabled, true)) continue;
    const base = knownMix.get(id) || {};
    const minutes = Number(r.minutes) || base.minutes || 60;
    mixes.push({ id, title: r.title || base.title || id, en: r.title_en || base.en || r.title || id, minutes, prioritized: parseDecision(r.decision) });
  }
  return { cams, mixes, library: typeof libraryCsv === "string" ? buildLibrary(libraryCsv) : undefined, skipped };
}

/** Looks like an IANA zone name: Area/Location, maybe nested (Asia/Tokyo, America/Indiana/Indianapolis). */
const TZ_RE = /^[A-Za-z][A-Za-z0-9_+-]*(\/[A-Za-z0-9_+-]+)+$/;
export const isTimezone = (v) => typeof v === "string" && TZ_RE.test(v.trim());

/** Timezone coverage for the debug panel: cams with a valid-looking IANA name, out of all cams. */
export function tzCoverage(cams) {
  const list = Array.isArray(cams) ? cams : [];
  return { valid: list.filter((c) => c && isTimezone(c.timezone)).length, total: list.length };
}

/** A config is usable only with at least one cam in rotation and one mix. */
export function isUsable(cfg) {
  return !!cfg && Array.isArray(cfg.cams) && Array.isArray(cfg.mixes) && cfg.cams.some((c) => c.default) && cfg.mixes.length > 0;
}

/** Validate lists that arrived over the Cast channel or from storage (same rules as the sheet). */
export function sanitize(cfg) {
  if (!cfg || !Array.isArray(cfg.cams) || !Array.isArray(cfg.mixes)) return null;
  const cams = [];
  const seen = new Set();
  for (const c of cfg.cams) {
    if (!c || !ID_RE.test(c.id) || seen.has(c.id)) continue;
    seen.add(c.id);
    cams.push({
      id: c.id,
      title: String(c.title || c.id).slice(0, 120),
      country: String(c.country || "").slice(0, 60),
      city: String(c.city || c.place || "").slice(0, 60),
      place: String(c.place || "Japan").slice(0, 60),
      region: String(c.region || "").slice(0, 60),
      type: String(c.type || "").trim().toLowerCase().slice(0, 40),
      tags: parseTags(c.tags),
      channel: String(c.channel || "YouTube").slice(0, 120),
      channelUrl: /^https:\/\//.test(c.channelUrl || "") ? c.channelUrl : `https://www.youtube.com/watch?v=${c.id}`,
      default: c.default !== false,
      timezone: String(c.timezone || "").trim().slice(0, 64),
      // Prefer the original column (castNote or cast). A bare false from a pre-fix list is treated as castable.
      castable: parseCastable(c.castable === undefined || c.castable === null ? "" : c.castable, c.castNote ?? c.cast),
      castNote: String(c.castNote ?? c.cast ?? "").trim().slice(0, 40),
      // BL-29: derive from the text note (older saved lists have no webOnly field); the boolean is a fallback.
      webOnly: parseWebOnly(c.castNote ?? c.cast, c.webOnly),
    });
  }
  const mixes = [];
  const seenMix = new Set();
  for (const m of cfg.mixes) {
    if (!m || !ID_RE.test(m.id) || seenMix.has(m.id)) continue;
    seenMix.add(m.id);
    mixes.push({ id: m.id, title: String(m.title || m.id).slice(0, 200), en: String(m.en || m.title || m.id).slice(0, 200), minutes: Number(m.minutes) || 60, prioritized: m.prioritized === true });
  }
  const out = { cams, mixes };
  if (Array.isArray(cfg.library)) out.library = cfg.library.map(cleanLibraryRow).filter(Boolean);
  return isUsable(out) ? out : null;
}

/* ---- current list, applied in place so every module that imported CAMS/MIXES sees it ---- */

export const listInfo = { source: "built-in", cams: CAMS.length, mixes: MIXES.length, at: 0 };

function replaceAll(arr, items) {
  arr.splice(0, arr.length, ...items);
}

/** Apply a validated config. source: "sheet", "saved" (localStorage copy) or "phone" (sent over Cast). */
let generation = 0; // bumps on every applied list, so a slow fetch cannot undo a newer one

export function applyConfig(cfg, source) {
  const clean = sanitize(cfg);
  if (!clean) return false;
  generation++;
  replaceAll(CAMS, clean.cams);
  replaceAll(MIXES, clean.mixes);
  if (clean.library) replaceAll(LIBRARY, clean.library);
  Object.assign(listInfo, { source, cams: CAMS.length, mixes: MIXES.length, at: Date.now() });
  return true;
}

export function listLabel() {
  if (listInfo.source === "built-in") return "List: built-in";
  const src = { sheet: "Sheet", saved: "Sheet (saved copy)", phone: "Sheet (from phone)" }[listInfo.source] || listInfo.source;
  return `List: ${src}, ${listInfo.cams} cams, ${listInfo.mixes} mixes`;
}

/** The current lists, for sending to the TV. */
export function currentConfig() {
  return { cams: CAMS.map((c) => ({ ...c })), mixes: MIXES.map((m) => ({ ...m })), library: LIBRARY.map((l) => ({ ...l })) };
}

function readSaved() {
  try {
    const raw = window.localStorage.getItem(STORE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function save(cfg) {
  try {
    window.localStorage.setItem(STORE_KEY, JSON.stringify({ at: Date.now(), cams: cfg.cams, mixes: cfg.mixes, library: cfg.library }));
  } catch {
    /* storage unavailable */
  }
}

async function fetchText(url, ms) {
  const ctrl = typeof AbortController === "function" ? new AbortController() : null;
  const timer = setTimeout(() => ctrl && ctrl.abort(), ms);
  try {
    let res;
    try {
      res = await fetch(url, { cache: "no-store", credentials: "omit", signal: ctrl ? ctrl.signal : undefined });
    } catch (e) {
      if (e && e.name === "AbortError") throw new Error("the sheet took too long to answer");
      // A private sheet answers with a sign-in page and no CORS header, which the browser reports as a network error.
      throw new Error("could not read the sheet. Is it shared as Anyone with the link, Viewer? Or the device is offline.");
    }
    if (res.status === 401 || res.status === 403) throw new Error(`the sheet is private (HTTP ${res.status}). Share it as Anyone with the link, Viewer.`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const type = res.headers.get("content-type") || "";
    if (!/csv|text\/plain/.test(type)) throw new Error(`not CSV (${type || "no type"}): is the sheet shared as Anyone with the link?`);
    return await res.text();
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Fetch the sheet. On success the lists are applied and saved; on failure the current lists stay
 * (saved copy or built-in). Resolves { ok, changed, error }.
 */
export async function refreshFromSheet(ms = FETCH_MS, onLibrary = null) {
  try {
    const startGen = generation;
    // The Library tab is optional and independent: it never delays or fails Cams/Mixes. A missing tab or failed
    // fetch (after Cams/Mixes succeeded) clears the cached library, so modes fall back to live; a late answer
    // is applied on its own and reported through onLibrary.
    const libraryP = fetchText(csvUrl("Library"), Math.min(ms, LIBRARY_MS)).then((t) => buildLibrary(t), () => []);
    const [camsCsv, mixesCsv] = await Promise.all([fetchText(csvUrl("Cams"), ms), fetchText(csvUrl("Mixes"), ms)]);
    const cfg = buildConfig(camsCsv, mixesCsv);
    if (!isUsable(cfg)) return { ok: false, changed: false, error: "sheet has no usable cams or mixes" };
    // A newer list arrived meanwhile (from the phone): keep it, it came from the same sheet.
    if (generation !== startGen) return { ok: true, changed: false, superseded: true, skipped: cfg.skipped };
    const before = JSON.stringify(currentConfig());
    applyConfig(cfg, "sheet");
    save({ ...cfg, library: LIBRARY.map((l) => ({ ...l })) });
    const appliedGen = generation;
    libraryP.then((lib) => {
      // A newer list (the phone's config, with its Library) landed meanwhile: a late or failed answer must not undo it.
      if (generation !== appliedGen || listInfo.source === "phone") return;
      if (JSON.stringify(lib) === JSON.stringify(LIBRARY)) return;
      replaceAll(LIBRARY, lib);
      generation++;
      save({ cams: CAMS, mixes: MIXES, library: LIBRARY });
      if (typeof onLibrary === "function") onLibrary();
    });
    return { ok: true, changed: JSON.stringify(currentConfig()) !== before, skipped: cfg.skipped };
  } catch (e) {
    return { ok: false, changed: false, error: String((e && e.message) || e) };
  }
}

// Module start: use the last good sheet copy right away (the fresh fetch runs later, without blocking).
const saved = readSaved();
if (saved) applyConfig(saved, "saved");
