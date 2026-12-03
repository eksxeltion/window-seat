// Window Seat SSDAI embed experiment receiver (receiver-ssdai.html). Test Cast app CEB296EE only; the production
// receiver (receiver.html, js/receiver.js, app 48BEB59E) does not load this file. See docs/cast-ssdai-experiment.md.
//
// What differs from the production receiver, on purpose:
//   - one YT.Player only (the cam), no music player; mix and rotation commands are ignored
//   - player host https://www.youtube.com (production: youtube-nocookie), no `origin` in playerVars
//   - explicit Referrer-Policy (meta tag here, header in vercel.json)
//   - by default it cycles a fixed, hardcoded list of 8 web-only cams (CAMS below), CYCLE_MS each (default 45s), then
//     leaves a summary table up; ?vid= loads that one cam only (no cycle). Phone cam picks are ignored in the cycle.
//   - a couch-readable debug strip beside the player (never over it) with the player state, loaded fraction, last
//     error and a verdict (PLAYING versus STALL), and `ssdai_experiment` telemetry events
//   - under CAF it refuses to run as any app other than CEB296EE (shows WRONG APP and stops)
// Query: ?strip=1 (accepted, the strip is always on here), ?debug=1 (laptop: no CAF, window.__ssdai drives it),
// ?vid=<11 char id> (single cam, no cycle), ?cycleMs=<ms> (per-cam hold, default 45000), ?stallMs=<ms> (default 8000), ?ytReadyMs=<ms> (default 15000),
// ?pauseWarnMs= / ?pauseEndMs= (paused this long: the phone is warned, then the session ends).
import { initTelemetry, capture, receiverTelemetryMessage, flushTelemetry, telemetryActive } from "./telemetry.js";

export const BUILD = "2026-12-01.ssdai3"; // experiment build, shown on the TV
export const EXPERIMENT = "ssdai_embed";
export const TEST_APP_ID = "CEB296EE"; // the only Cast app this page may run as
export const DEFAULT_VID = "uvNVpMKG8rw"; // New Chitose Airport Terminal: in_rotation TRUE, cast=web-only (Cams sheet, read 2026-11-28)
const DEFAULT_TITLE = "New Chitose Airport Terminal";
// The cycle list: in_rotation TRUE, cast=web-only, one per country, Cams tab of the sheet read 2026-12-01. Hardcoded on
// purpose: the TV never fetches the sheet.
export const CAMS = [
  { id: "uvNVpMKG8rw", title: "New Chitose Airport Terminal", short: "New Chitose Airport", country: "Japan" },
  { id: "5gVrWGRZo9s", title: "Han River", short: "Han River", country: "South Korea" },
  { id: "ygC5wni2DMQ", title: "Hong Kong International Airport", short: "Hong Kong Airport", country: "Hong Kong" },
  { id: "MW3fisTCXRQ", title: "House of Sanskara, Koh Phangan", short: "House of Sanskara", country: "Thailand" },
  { id: "p6nAlz4_bdI", title: "Saint-Malo Harbour", short: "Saint-Malo Harbour", country: "France" },
  { id: "zKGzYuT5tg0", title: "Grand Canal from Ca' Angeli", short: "Grand Canal", country: "Italy" },
  { id: "zMCea32gpmg", title: "Abbey Road Crossing", short: "Abbey Road", country: "United Kingdom" },
  { id: "KHy_n-EMWY8", title: "Times Square Crossroads", short: "Times Square", country: "United States" },
];
export const HOST = "https://www.youtube.com";
const NAMESPACE = "urn:x-cast:com.windowseat";
const CAF_URL = "https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js";
const YT_URL = "https://www.youtube.com/iframe_api";
const STATE_NAMES = { "-1": "UNSTARTED", 0: "ENDED", 1: "PLAYING", 2: "PAUSED", 3: "BUFFERING", 5: "CUED" };
const YS = { UNSTARTED: -1, ENDED: 0, PLAYING: 1, PAUSED: 2, BUFFERING: 3, CUED: 5 };
// Documented IFrame error codes, with what they mean, so the TV says it in words.
const ERROR_TEXT = { 2: "bad parameter", 5: "HTML5 player error", 100: "not found or private", 101: "embedding not allowed", 150: "embedding not allowed", 153: "client identity / Referer missing" };
const VID_RE = /^[A-Za-z0-9_-]{11}$/;
const TICK_MS = 500;
const PLAY_FRESH_MS = 2500; // PLAYING counts as a success while the playhead moved this recently
const SAMPLE_MS = 15000; // periodic telemetry sample...
const SAMPLE_UNTIL_MS = 3 * 60 * 1000; // ...for the first 3 minutes of each load
const CAF_READY_WAIT_MS = 10000; // no CAF READY this long: start the player anyway (diagnosis), and say so
const WRONG_APP_STOP_MS = 5000; // the WRONG APP message stays this long, then the receiver stops
const PAUSE_STOP_DELAY_MS = 600; // the pauseTimeout message goes out first, then the receiver stops

const PARAMS = new URLSearchParams(location.search);
const DEBUG = PARAMS.get("debug") === "1";
function msParam(name, fallback) {
  const n = Number(PARAMS.get(name));
  return PARAMS.has(name) && Number.isFinite(n) && n > 0 ? n : fallback;
}
const STALL_MS = msParam("stallMs", 8000);
const YT_READY_MS = msParam("ytReadyMs", 15000);
const PAUSE_WARN_MS = msParam("pauseWarnMs", 25 * 60 * 1000);
const PAUSE_END_MS = msParam("pauseEndMs", 30 * 60 * 1000);
const SINGLE = VID_RE.test(PARAMS.get("vid") || ""); // a valid ?vid= means one cam, no cycle
const CYCLE = !SINGLE;
const CYCLE_MS = msParam("cycleMs", 45000);
const START_VID = SINGLE ? PARAMS.get("vid") : DEFAULT_VID;

const $ = (id) => document.getElementById(id);
const quietly = (fn) => {
  try {
    return fn();
  } catch {
    return undefined;
  }
};
const fin = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const short = (e) => String((e && e.message) || e).slice(0, 60);
const hhmmss = () => new Date().toTimeString().slice(0, 8);
const mmss = (ms) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/* ---------------------------------------------------------------- state */

let context = null;
let cafStarted = false;
let injected = false; // test hook: a mocked context stands in for CAF
const x = {
  vid: START_VID,
  title: START_VID === DEFAULT_VID ? DEFAULT_TITLE : "",
  source: START_VID === DEFAULT_VID ? "default" : "url",
  state: null, // last known player state number (null: none yet)
  stateAt: 0,
  loaded: null, // last getVideoLoadedFraction (null: not reported)
  curTime: null, // last getCurrentTime (null: not reported)
  reportedVid: "", // what the player says it is playing (getVideoData().video_id)
  maxLoaded: 0,
  errorCode: null, // last onError for this load's own video
  errorAt: 0,
  otherError: null, // last onError while the player reported another video (an ad, the previous cam)
  loadAt: 0,
  lastProgressAt: 0, // last time something moved: the load itself, loaded fraction up, or the playhead
  lastPlayAdvanceAt: 0, // last time the playhead moved while PLAYING on this video
  firstPlayingMs: null,
  trace: [], // state@ms since load
  verdict: "STARTING",
  verdictKey: "loading",
  loads: 0,
  paused: false,
  autoplayBlocked: false,
  startupError: "", // the player never came up: iframe_api failed or onReady never fired
  wrongApp: "", // CAF says this page runs as another app
  playerReady: false, // the YouTube player fired onReady
};
const cy = { n: 0, results: [], done: false, started: false, endAt: 0 }; // cycle: n = 1-based cam number (0: none yet)
const dbg = { caf: DEBUG ? "debug (off)" : "loading", appId: "?", keepalive: "-", yt: "loading", senders: 0, rx: 0, tx: 0, lastIn: "none", lastSendFail: "", lastLeft: "", error: "" };
const events = [];
function castEvent(text) {
  events.push({ t: hhmmss(), text: String(text).slice(0, 100) });
  if (events.length > 20) events.shift();
  if (DEBUG) console.log("[ssdai]", text);
}
const stateName = (n) => (n === null || n === undefined ? "-" : STATE_NAMES[String(n)] || `STATE ${n}`);
const errorLabel = (code) => `${code}${ERROR_TEXT[code] ? ` ${ERROR_TEXT[code]}` : ""}`;

/* ---------------------------------------------------------------- telemetry */

initTelemetry({
  surface: "receiver",
  build: BUILD,
  castSessionId: () => quietly(() => context.getApplicationData().sessionId),
});

const sentLog = []; // what this page asked telemetry to record (test hook, last 300)
function emit(phase, extra = {}) {
  const waiting = x.state === YS.BUFFERING || x.state === YS.UNSTARTED || x.state === null;
  const props = {
    experiment: EXPERIMENT,
    phase,
    video_id: x.vid,
    reported_vid: x.reportedVid || undefined,
    host: HOST,
    player_state: x.state === null ? undefined : x.state,
    state_name: stateName(x.state),
    loaded_frac: x.loaded === null ? undefined : Math.round(x.loaded * 1000) / 1000,
    cur_time: x.curTime === null ? undefined : Math.round(x.curTime * 10) / 10,
    zero_signature: waiting && x.loaded === 0, // the SSDAI-on-Cast signature: waiting with nothing loaded
    error_code: x.errorCode === null ? undefined : x.errorCode,
    verdict: x.verdict,
    ms_since_load: x.loadAt ? Date.now() - x.loadAt : undefined,
    ever_playing: x.firstPlayingMs !== null,
    states: x.trace.slice(-24).join(","),
    cycle_n: CYCLE && cy.n ? cy.n : undefined,
    ...extra,
  };
  sentLog.push(props);
  if (sentLog.length > 300) sentLog.shift();
  capture("ssdai_experiment", props);
}

/* ---------------------------------------------------------------- verdict */

/** The verdict for a readout: [key, text]. Keys: playing (green), stall / error (red), loading / starting / other
 *  (amber). Success needs PLAYING on this load's own video, something loaded, and (when the player reports a current
 *  time) a playhead that moved in the last PLAY_FRESH_MS. A stall is UNSTARTED or BUFFERING (or PLAYING with a frozen
 *  playhead) with no progress for STALL_MS; "loaded 0" in the text is the SSDAI signature. An error on this load wins
 *  unless playback was confirmed after it. */
export function computeVerdict(r, now = Date.now()) {
  if (r.wrongApp) return ["error", `WRONG APP ${r.wrongApp} (experiment is for ${TEST_APP_ID} only)`];
  if (r.startupError) return ["error", `NO PLAYER (${r.startupError})`];
  if (!r.playerReady) return ["loading", "STARTING (waiting for CAF and the YouTube player)"];
  const other = !!r.reportedVid && r.reportedVid !== r.vid;
  if (r.errorCode !== null && !(r.lastPlayAdvanceAt > r.errorAt)) return ["error", `ERROR ${errorLabel(r.errorCode)}`];
  if (r.autoplayBlocked && r.state !== YS.PLAYING) return ["error", "AUTOPLAY BLOCKED"];
  if (other && (r.state === YS.PLAYING || r.state === YS.BUFFERING)) return ["other", `OTHER VIDEO ${r.reportedVid} (ad or previous cam)`];
  const idle = Math.round((now - (r.lastProgressAt || r.loadAt || now)) / 1000);
  if (r.state === YS.PLAYING) {
    if (r.loaded === 0) return ["other", "PLAYING (loaded 0)"];
    if (r.curTime === null) return r.loaded !== null ? ["playing", "PLAYING"] : ["starting", "PLAYING (nothing reported)"];
    if (r.lastPlayAdvanceAt && now - r.lastPlayAdvanceAt <= PLAY_FRESH_MS) return ["playing", "PLAYING"];
    const since = now - Math.max(r.lastPlayAdvanceAt || 0, r.stateAt || 0);
    if (since >= STALL_MS) return ["stall", `STALL (PLAYING, playhead frozen ${Math.round(since / 1000)}s)`];
    return ["starting", "PLAYING (checking playhead)"];
  }
  const waiting = r.state === YS.BUFFERING || r.state === YS.UNSTARTED || r.state === null;
  if (waiting) {
    const lf = r.loaded === null ? "n/a" : r.loaded === 0 ? "0" : r.loaded.toFixed(2);
    if (now - (r.lastProgressAt || r.loadAt || now) >= STALL_MS) {
      return ["stall", r.loaded === 0 ? `STALL (${stateName(r.state)}, loaded 0, ${idle}s)` : `STALL (${stateName(r.state)}, loaded ${lf}, no progress ${idle}s)`];
    }
    return ["loading", `LOADING (${stateName(r.state)}, ${Math.round((now - (r.loadAt || now)) / 1000)}s)`];
  }
  if (r.state === YS.PAUSED) return ["other", r.paused ? "PAUSED (phone)" : "PAUSED"];
  return ["other", stateName(r.state)];
}

/* ---------------------------------------------------------------- player readout */

let camPlayer = null;
let camReady = false;

function recordState(st, via) {
  x.state = st;
  x.stateAt = Date.now();
  const ms = x.loadAt ? Date.now() - x.loadAt : 0;
  x.trace.push(`${st}@${ms}`);
  if (x.trace.length > 40) x.trace.shift();
  if (st === YS.PLAYING && x.firstPlayingMs === null && (!x.reportedVid || x.reportedVid === x.vid)) x.firstPlayingMs = ms;
  castEvent(`state ${stateName(st)} (${via})`);
}

/* Read the player. Samples for another video id (an ad, or the previous cam right after a phone pick) are shown but
   never count as progress or playback for this load. */
function readPlayer() {
  if (!camPlayer || !camReady) return;
  const now = Date.now();
  const rv = quietly(() => camPlayer.getVideoData().video_id);
  x.reportedVid = typeof rv === "string" ? rv : "";
  const mine = !x.reportedVid || x.reportedVid === x.vid;
  const st = fin(quietly(() => camPlayer.getPlayerState()));
  if (st !== null && st !== x.state) recordState(st, "poll");
  const loaded = fin(quietly(() => camPlayer.getVideoLoadedFraction()));
  const t = fin(quietly(() => camPlayer.getCurrentTime()));
  if (mine) {
    if (loaded !== null && loaded > (x.loaded || 0) + 1e-6) x.lastProgressAt = now;
    if (t !== null && x.curTime !== null && t > x.curTime + 0.05) {
      x.lastProgressAt = now;
      if (x.state === YS.PLAYING) x.lastPlayAdvanceAt = now;
    }
    if (loaded !== null && loaded > x.maxLoaded) x.maxLoaded = loaded;
  }
  x.loaded = loaded;
  x.curTime = t;
}

let lastSampleAt = 0;
function update(reason) {
  readPlayer();
  const [key, text] = computeVerdict(x);
  const changed = key !== x.verdictKey;
  x.verdictKey = key;
  x.verdict = text;
  if (changed) {
    castEvent(`verdict ${text}`);
    emit("verdict", { reason });
    broadcast();
  }
  const now = Date.now();
  if (x.loadAt && camReady && now - x.loadAt <= SAMPLE_UNTIL_MS && now - lastSampleAt >= SAMPLE_MS) {
    lastSampleAt = now;
    emit("sample");
  }
  render();
}

function pauseLine() {
  if (!x.paused) return "";
  if (pt.phase === "running" || pt.phase === "warning") return `paused | ${pt.phase === "warning" ? "WARNING, " : ""}ends in ${mmss(pt.endAt - Date.now())}`;
  return `paused | timer ${pt.phase}`;
}

function render() {
  const v = $("ssdai-verdict");
  const el = $("ssdai-lines");
  if (!v || !el) return;
  if (CYCLE && cy.done) {
    v.hidden = true;
    el.hidden = true;
    return renderSummary();
  }
  v.textContent = x.verdict;
  v.className = `v-${x.verdictKey}`;
  const lf = x.loaded === null ? "n/a" : x.loaded.toFixed(3);
  const since = x.loadAt ? Math.round((Date.now() - x.loadAt) / 1000) : 0;
  const other = x.reportedVid && x.reportedVid !== x.vid;
  const err = x.errorCode === null ? "none" : `${errorLabel(x.errorCode)} at ${Math.round((x.errorAt - x.loadAt) / 1000)}s`;
  const ev = events[events.length - 1];
  const lines = [
    ...(CYCLE && cy.n ? [`cam ${cy.n} of ${CAMS.length} | ${CAMS[cy.n - 1].country} | slot ${Math.max(0, Math.round((cy.endAt - Date.now()) / 1000))}s left`] : []),
    `video ${x.vid}${x.title ? ` (${x.title})` : ""}`,
    `player reports ${x.reportedVid || "-"}${other ? " (OTHER)" : ""}`,
    `state ${stateName(x.state)} ${x.state === null ? "" : x.state}`.trim(),
    `loaded ${lf} | max ${x.maxLoaded.toFixed(3)} | t ${x.curTime === null ? "n/a" : x.curTime.toFixed(1)}`,
    `error ${err}${x.otherError !== null ? ` | other video error ${x.otherError}` : ""}`,
    `since load ${since}s | first PLAYING ${x.firstPlayingMs === null ? "never" : `${(x.firstPlayingMs / 1000).toFixed(1)}s`}`,
    "host www.youtube.com | no origin | referrer strict-origin-when-cross-origin",
    `SSDAI EXPERIMENT ${BUILD}`,
    `app ${dbg.appId} | CAF ${dbg.caf} | YT ${dbg.yt} | keepalive ${dbg.keepalive}`,
    `senders ${dbg.senders} | rx ${dbg.rx} tx ${dbg.tx} | last in ${dbg.lastIn}`,
  ];
  if (dbg.lastSendFail) lines.push(`send failed: ${dbg.lastSendFail}`);
  if (dbg.lastLeft) lines.push(`sender left: ${dbg.lastLeft}`);
  const pl = pauseLine();
  if (pl) lines.push(pl);
  if (x.trace.length) lines.push(`states ${x.trace.slice(-8).join(" ")}`);
  if (ev) lines.push(`ev ${ev.t} ${ev.text}`);
  if (dbg.error) lines.push(`page error: ${dbg.error}`);
  el.textContent = lines.join("\n");
}

/* ---------------------------------------------------------------- the one YouTube player */

function loadVid(vid, source) {
  x.vid = vid;
  x.source = source;
  if (source === "cycle") x.title = CAMS.find((c) => c.id === vid)?.title || "";
  else if (vid === DEFAULT_VID) x.title = DEFAULT_TITLE;
  else if (source !== "phone") x.title = "";
  Object.assign(x, { state: null, stateAt: 0, loaded: null, curTime: null, reportedVid: "", maxLoaded: 0, errorCode: null, errorAt: 0, otherError: null, firstPlayingMs: null, trace: [], autoplayBlocked: false, lastPlayAdvanceAt: 0 });
  x.loadAt = Date.now();
  x.lastProgressAt = x.loadAt;
  x.loads++;
  lastSampleAt = Date.now();
  x.verdictKey = "";
  castEvent(`load ${vid} (${source})`);
  // Paused (a pause that arrived before the player was ready): cue it, so nothing autoplays behind a paused state.
  if (camReady) quietly(() => (x.paused ? camPlayer.cueVideoById(vid) : camPlayer.loadVideoById(vid)));
  emit("load", { source });
  update("load");
}

let ytDeadline = 0;
let ytStarted = false;
function startYouTube(why) {
  if (ytStarted || x.wrongApp) return;
  ytStarted = true;
  castEvent(`youtube start (${why})`);
  const previous = window.onYouTubeIframeAPIReady;
  window.onYouTubeIframeAPIReady = () => {
    if (typeof previous === "function") quietly(previous);
    dbg.yt = "api ready";
    try {
      createCamPlayer();
    } catch (e) {
      x.startupError = `YT.Player failed: ${short(e)}`;
      emit("startup", { kind: "player_exception" });
      update("startup");
    }
  };
  ytDeadline = setTimeout(() => {
    if (camReady || x.startupError || x.wrongApp) return;
    x.startupError = `YouTube player not ready after ${Math.round(YT_READY_MS / 1000)}s`;
    dbg.yt = "no onReady";
    emit("startup", { kind: "yt_not_ready" });
    update("startup");
  }, YT_READY_MS);
  if (window.YT && window.YT.Player) window.onYouTubeIframeAPIReady();
  else
    loadScript(YT_URL).catch(() => {
      x.startupError = "iframe_api failed to load";
      dbg.yt = "api load failed";
      emit("startup", { kind: "yt_api_load" });
      update("startup");
    });
}

function createCamPlayer() {
  if (camPlayer || x.wrongApp) return; // one player, ever
  camPlayer = new window.YT.Player("cam-player", {
    host: HOST,
    width: "100%",
    height: "100%",
    // Same conservative params as the production cam player, minus `origin`.
    playerVars: { autoplay: 1, mute: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1 },
    events: {
      onReady: () => {
        if (x.wrongApp) return;
        camReady = true;
        x.playerReady = true;
        clearTimeout(ytDeadline);
        x.startupError = "";
        dbg.yt = "ready";
        quietly(() => camPlayer.mute());
        if (CYCLE) startCycle();
        else loadVid(x.vid, x.source);
      },
      onStateChange: (e) => {
        if (!camReady) return;
        const st = fin(e && e.data);
        if (st !== null && st !== x.state) recordState(st, "event");
        readPlayer();
        emit("state");
        update("state");
      },
      onError: (e) => {
        const code = e && e.data !== undefined ? e.data : "?";
        const rv = quietly(() => camPlayer.getVideoData().video_id);
        castEvent(`onError ${code}${rv ? ` on ${rv}` : ""}`);
        if (rv && rv !== x.vid) x.otherError = code; // a late error for an ad or the previous cam: not this load's
        else {
          x.errorCode = code;
          x.errorAt = Date.now();
        }
        readPlayer();
        emit("error", { error_vid: rv || undefined, error_code: code });
        update("error");
      },
      onAutoplayBlocked: () => {
        x.autoplayBlocked = true;
        castEvent("autoplay blocked");
        emit("autoplay_blocked");
        update("autoplay");
      },
    },
  });
}

/* ---------------------------------------------------------------- the 8-cam cycle */

let cycleTimer = 0;
const verdictLabel = (key) => (key === "playing" ? "PLAYING" : key === "stall" ? "STALL" : key === "error" ? "ERROR" : "OTHER");

function startCycle() {
  if (cy.started) return; // the player came up once; a repeat onReady must not restart the sequence
  cy.started = true;
  loadCycleCam(1);
}

function loadCycleCam(n) {
  cy.n = n;
  cy.endAt = Date.now() + CYCLE_MS;
  const cam = CAMS[n - 1];
  x.title = cam.title;
  loadVid(cam.id, "cycle");
  clearTimeout(cycleTimer);
  cycleTimer = setTimeout(endCycleSlot, CYCLE_MS);
}

/* The slot is over: record the cam's final verdict (even after a stall or error: the full hold was kept so the strip
   could be read), tell telemetry, then load the next cam or show the summary. */
function endCycleSlot() {
  update("slot_end");
  const cam = CAMS[cy.n - 1];
  const res = {
    n: cy.n,
    id: cam.id,
    title: cam.title,
    short: cam.short,
    country: cam.country,
    verdict: verdictLabel(x.verdictKey),
    verdictText: x.verdict,
    firstPlayingMs: x.firstPlayingMs,
    loaded: x.loaded === null ? (x.maxLoaded || null) : x.loaded,
    maxLoaded: x.maxLoaded,
    error: x.errorCode,
  };
  cy.results.push(res);
  emit("cycle_cam", { cycle_total: CAMS.length, cycle_verdict: res.verdict, first_playing_ms: res.firstPlayingMs === null ? undefined : res.firstPlayingMs, max_loaded: Math.round(res.maxLoaded * 1000) / 1000, cycle_ms: CYCLE_MS });
  if (cy.n < CAMS.length) return loadCycleCam(cy.n + 1);
  finishCycle();
}

export function tally(results) {
  const t = { PLAYING: 0, STALL: 0, ERROR: 0, OTHER: 0 };
  for (const r of results) t[r.verdict]++;
  return t;
}
const tallyText = (t) => Object.entries(t).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(", ") || "none";
const loadedText = (v) => (v === null || v === undefined ? "n/a" : v.toFixed(2));
const firstText = (ms) => (ms === null || ms === undefined ? "never" : `${(ms / 1000).toFixed(1)}s`);

function finishCycle() {
  cy.done = true;
  clearTimeout(cycleTimer);
  const t = tally(cy.results);
  emit("cycle_summary", {
    cycle_total: CAMS.length,
    cycle_ms: CYCLE_MS,
    cycle_ids: cy.results.map((r) => r.id),
    cycle_verdicts: cy.results.map((r) => r.verdict),
    cycle_first_playing_ms: cy.results.map((r) => r.firstPlayingMs),
    cycle_loaded: cy.results.map((r) => (r.loaded === null ? null : Math.round(r.loaded * 1000) / 1000)),
    cycle_errors: cy.results.map((r) => r.error),
    tally: tallyText(t),
    tally_playing: t.PLAYING,
    tally_stall: t.STALL,
    tally_error: t.ERROR,
    tally_other: t.OTHER,
  });
  castEvent(`cycle done: ${tallyText(t)}`);
  broadcast();
  render();
}

function renderSummary() {
  const strip = $("ssdai-strip");
  const box = $("ssdai-summary");
  if (!strip || !box) return;
  document.body.classList.add("summary");
  strip.classList.add("summary");
  const t = tally(cy.results);
  box.hidden = false;
  box.textContent = "";
  const h = document.createElement("div");
  h.id = "ssdai-sum-head";
  h.textContent = `CYCLE DONE | ${tallyText(t)} | ${BUILD}`;
  box.append(h);
  const table = document.createElement("table");
  const head = table.createTHead().insertRow();
  for (const c of ["#", "id", "cam", "verdict", "1st PLAY", "loaded", "err"]) head.insertCell().textContent = c;
  const body = table.createTBody();
  for (const r of cy.results) {
    const row = body.insertRow();
    row.className = `v-${r.verdict.toLowerCase()}`;
    const vals = [String(r.n), r.id, `${r.short}\n${r.country}`, r.verdict, firstText(r.firstPlayingMs), loadedText(r.loaded), r.error === null ? "-" : String(r.error)];
    vals.forEach((v) => (row.insertCell().textContent = v));
  }
  box.append(table);
}

/* ---------------------------------------------------------------- pause (simplified production timer) */

const pt = { phase: "idle", endAt: 0, gen: 0 }; // idle | running | warning | ended | cancelled
let ptWarnTimer = 0;
let ptEndTimer = 0;
let ptStopTimer = 0;
function clearPauseTimers() {
  clearTimeout(ptWarnTimer);
  clearTimeout(ptEndTimer);
  clearTimeout(ptStopTimer);
  pt.gen++;
}
function startPauseTimer() {
  clearPauseTimers();
  pt.phase = "running";
  pt.endAt = Date.now() + PAUSE_END_MS;
  const gen = pt.gen;
  ptWarnTimer = setTimeout(() => {
    if (gen !== pt.gen || !x.paused) return;
    pt.phase = "warning";
    castEvent("pause warning");
    broadcast(); // the phone shows the warning from pauseWarning in the state
    render();
  }, Math.min(PAUSE_WARN_MS, PAUSE_END_MS));
  ptEndTimer = setTimeout(() => {
    if (gen !== pt.gen || !x.paused) return;
    pt.phase = "ended";
    castEvent("pause timeout: stopping");
    send(undefined, { type: "pauseTimeout" });
    render();
    // Play or Keep paused in this short delay bumps pt.gen and cancels the stop.
    ptStopTimer = setTimeout(() => gen === pt.gen && x.paused && pt.phase === "ended" && stopReceiver("pause_timeout"), PAUSE_STOP_DELAY_MS);
  }, PAUSE_END_MS);
}
function setPaused(on) {
  x.paused = !!on;
  if (x.paused) {
    quietly(() => camPlayer.pauseVideo());
    startPauseTimer();
  } else {
    clearPauseTimers();
    pt.phase = "idle";
    quietly(() => camPlayer.playVideo());
  }
}
/* An explicit disconnect from the phone (REQUESTED_BY_SENDER) cancels the pause timer, as in production. */
function isExplicitDisconnect(event) {
  const reasons = quietly(() => window.cast.framework.system.DisconnectReason);
  const explicit = (reasons && reasons.REQUESTED_BY_SENDER) || "REQUESTED_BY_SENDER";
  return !!event && event.reason === explicit;
}

/* ---------------------------------------------------------------- Cast channel */

function snapshot() {
  return {
    type: "state",
    build: BUILD,
    camId: x.vid,
    camTitle: x.title,
    mixId: null,
    mixTitle: "",
    pinned: true,
    configured: true, // a phone joins this TV instead of pushing its own cam and mix
    interval: 60,
    volume: 0,
    muted: true,
    paused: x.paused,
    shuffle: false,
    musicPaused: x.paused,
    poolIds: null,
    skipSleeping: false,
    onlyDaytime: false,
    failedCams: [],
    pauseWarning: x.paused && pt.phase === "warning",
    pauseEndsInMs: x.paused && (pt.phase === "running" || pt.phase === "warning") ? Math.max(0, pt.endAt - Date.now()) : null,
    list: { source: "experiment", cams: CYCLE ? CAMS.length : 1, mixes: 0 },
    debug: { strip: true, pause: pauseLine() || "-", caf: dbg.caf, cafError: dbg.caf === "FAILED" ? dbg.error : "", readyNs: "?", rx: dbg.rx, tx: dbg.tx, appState: "-", senders: dbg.senders, error: dbg.error || dbg.lastSendFail },
    ssdai: { experiment: EXPERIMENT, host: HOST, vid: x.vid, reportedVid: x.reportedVid, state: x.state, stateName: stateName(x.state), loaded: x.loaded, error: x.errorCode, verdict: x.verdict, cycle: CYCLE ? { n: cy.n, total: CAMS.length, done: cy.done } : null },
  };
}

function send(senderId, obj) {
  if (!context || !cafStarted) return;
  if (!senderId && dbg.caf !== "ready" && !injected) return;
  try {
    context.sendCustomMessage(NAMESPACE, senderId, JSON.stringify(obj));
    dbg.tx++;
  } catch (e) {
    dbg.lastSendFail = `${obj.type} ${senderId ? "direct" : "broadcast"} ${hhmmss()}: ${short(e)}`;
    castEvent(`tx FAILED ${short(e)}`);
  }
}
const reply = (senderId) => send(senderId, snapshot());
const broadcast = () => send(undefined, snapshot());

export function parseCommand(raw) {
  let cmd = raw;
  if (typeof cmd === "string") cmd = quietly(() => JSON.parse(cmd));
  if (typeof cmd === "string") cmd = quietly(() => JSON.parse(cmd));
  return cmd && typeof cmd === "object" && typeof cmd.type === "string" ? cmd : null;
}

let stopping = false;
function stopReceiver(reason) {
  if (stopping) return;
  stopping = true;
  emit("stop", { reason });
  const stop = () => {
    const ctx = context || quietly(() => window.cast.framework.CastReceiverContext.getInstance());
    if (ctx && typeof ctx.stop === "function") quietly(() => ctx.stop());
  };
  if (!telemetryActive()) return stop();
  flushTelemetry(600, 2000).then(stop, stop);
}

/** Commands from the phone. Only the few that matter for the experiment do anything; the rest are noted and ignored. */
function handle(raw, senderId) {
  const cmd = parseCommand(raw);
  if (!cmd) return;
  if (x.wrongApp && cmd.type !== "stop") return; // running as the wrong app: answer nothing
  switch (cmd.type) {
    case "telemetry":
      receiverTelemetryMessage(cmd, senderId);
      return;
    case "getState":
      return;
    case "cam":
      // An explicit pick from the phone overrides the test cam (and resumes a paused feed); the connect-time sync
      // (silent) never does, so the first paint stays on the SSDAI test cam.
      if (CYCLE) castEvent(`ignored cam (cycle${cmd.silent ? ", silent" : ""})`); // the cycle owns the player
      else if (!cmd.silent && VID_RE.test(String(cmd.id || ""))) {
        x.title = typeof cmd.title === "string" ? cmd.title.slice(0, 80) : "";
        if (x.paused) {
          x.paused = false;
          clearPauseTimers();
          pt.phase = "idle";
        }
        loadVid(String(cmd.id), "phone");
      } else castEvent(`ignored cam${cmd.silent ? " (silent sync)" : ""}`);
      break;
    case "pause":
      setPaused("value" in cmd ? !!cmd.value : !x.paused);
      break;
    case "keepPaused":
      if (x.paused) startPauseTimer();
      break;
    case "stop":
      castEvent("stop from phone");
      stopReceiver("sender_stop");
      return;
    default:
      // mix, nextMix, prevMix, playMusic, volume, mute, next, prev, pin, interval, cams, config, shuffle, debug...
      castEvent(`ignored ${cmd.type}`);
      return;
  }
  render();
  broadcast();
}

function onCustomMessage(event) {
  dbg.rx++;
  const cmd = parseCommand(event && event.data);
  dbg.lastIn = `${cmd ? cmd.type : "unreadable"} ${hhmmss()}`;
  castEvent(`rx ${cmd ? cmd.type : "unreadable"}`);
  try {
    handle(cmd, event && event.senderId);
  } catch (e) {
    dbg.error = `handle: ${short(e)}`;
  }
  if (event && event.senderId && !x.wrongApp) reply(event.senderId);
  render();
}

/* Silent looping clip in the keep-alive <video>: gives CAF a media element, as on the production receiver. */
function silentWavUrl() {
  const rate = 8000;
  const n = rate;
  const buf = new ArrayBuffer(44 + n);
  const v = new DataView(buf);
  const str = (o, t) => Array.from(t).forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + n, true);
  str(8, "WAVEfmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, 1, true);
  v.setUint32(24, rate, true);
  v.setUint32(28, rate, true);
  v.setUint16(32, 1, true);
  v.setUint16(34, 8, true);
  str(36, "data");
  v.setUint32(40, n, true);
  new Uint8Array(buf, 44).fill(0x80);
  return URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
}

function prepareKeepAlive() {
  const video = $("keepalive");
  video.addEventListener("error", () => {
    dbg.keepalive = `error ${quietly(() => video.error.code) || "?"}`;
    render();
  });
  video.src = silentWavUrl();
  dbg.keepalive = "starting";
  const p = quietly(() => video.play());
  if (p && typeof p.then === "function") {
    p.then(
      () => {
        dbg.keepalive = "playing";
        render();
      },
      (e) => {
        dbg.keepalive = `play failed ${(e && e.name) || "?"}`;
        render();
      },
    );
  }
  return video;
}

/* Running as any app other than the test app (a mistaken console URL): no player, no replies, then stop. */
function refuseWrongApp(appId) {
  x.wrongApp = appId;
  castEvent(`WRONG APP ${appId}`);
  clearTimeout(ytDeadline);
  if (camPlayer) quietly(() => camPlayer.destroy());
  camPlayer = null;
  camReady = false;
  x.playerReady = false;
  emit("wrong_app", { app_id: appId });
  update("wrong_app");
  setTimeout(() => stopReceiver("wrong_app"), WRONG_APP_STOP_MS);
}

function startCast() {
  const cast = window.cast;
  if (!cast || !cast.framework) {
    dbg.caf = "missing";
    castEvent("CAF missing");
    startYouTube("no CAF");
    return render();
  }
  try {
    context = cast.framework.CastReceiverContext.getInstance();
    const options = new cast.framework.CastReceiverOptions();
    options.mediaElement = $("keepalive");
    options.disableIdleTimeout = true;
    options.maxInactivity = 3600;
    options.statusText = "Window Seat (SSDAI experiment)";
    options.customNamespaces = { [NAMESPACE]: cast.framework.system.MessageType.STRING };
    context.addEventListener(cast.framework.system.EventType.SENDER_CONNECTED, () => {
      dbg.senders = quietly(() => context.getSenders().length) ?? dbg.senders + 1;
      castEvent("sender connected");
      quietly(() => context.setApplicationState("Window Seat SSDAI experiment"));
      if (!x.wrongApp) broadcast();
      render();
    });
    context.addEventListener(cast.framework.system.EventType.SENDER_DISCONNECTED, (event) => {
      dbg.senders = quietly(() => context.getSenders().length) ?? Math.max(0, dbg.senders - 1);
      dbg.lastLeft = `${String((event && event.reason) || "unknown").slice(0, 40)} ${hhmmss()}`;
      castEvent(`sender left ${(event && event.reason) || ""}`.trim());
      if (isExplicitDisconnect(event) && (pt.phase === "running" || pt.phase === "warning")) {
        clearPauseTimers();
        pt.phase = "cancelled";
      }
      render();
    });
    context.addEventListener(cast.framework.system.EventType.READY, () => {
      const appId = quietly(() => context.getApplicationData().id);
      dbg.caf = "ready";
      if (appId) dbg.appId = String(appId);
      castEvent("CAF ready");
      if (appId && String(appId).toUpperCase() !== TEST_APP_ID) return refuseWrongApp(String(appId));
      emit("ready", { app_id: appId ? String(appId) : undefined });
      startYouTube("CAF ready");
      render();
    });
    try {
      const keepAlive = prepareKeepAlive();
      const pm = context.getPlayerManager();
      if (typeof pm.setMediaElement === "function") pm.setMediaElement(keepAlive);
    } catch (e) {
      dbg.keepalive = `setup failed ${short(e)}`;
    }
    dbg.caf = "starting";
    context.start(options);
    cafStarted = true;
    // After start(), in the same block (a listener added before start() makes the namespace JSON and start throws).
    context.addCustomMessageListener(NAMESPACE, onCustomMessage);
    if (dbg.caf === "starting") dbg.caf = "started (waiting for ready)";
    setTimeout(() => {
      if (dbg.caf === "ready" || x.wrongApp) return;
      dbg.caf = `no READY after ${CAF_READY_WAIT_MS / 1000}s`;
      castEvent(dbg.caf);
      emit("startup", { kind: "caf_no_ready" });
      startYouTube("no CAF READY"); // app id unknown: play anyway for diagnosis; a later READY still checks it
      render();
    }, CAF_READY_WAIT_MS);
  } catch (e) {
    dbg.caf = "FAILED";
    dbg.error = `CAF ${short(e)}`;
    castEvent("CAF FAILED");
    startYouTube("CAF failed");
  }
  render();
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const el = document.createElement("script");
    el.src = src;
    el.async = true;
    el.onload = resolve;
    el.onerror = reject;
    document.head.append(el);
  });
}

/* ---------------------------------------------------------------- boot */

window.addEventListener("error", (e) => {
  dbg.error = String(e.message || "script error").slice(0, 80);
  render();
});
x.loadAt = Date.now(); // until the player is ready, the clocks run from page load
x.lastProgressAt = x.loadAt;
render();

// Under CAF the player starts only once READY confirmed the test app (or READY never came); ?debug=1 starts it now.
if (!DEBUG) {
  loadScript(CAF_URL).then(startCast, () => {
    dbg.caf = "load failed";
    castEvent("CAF load failed");
    startYouTube("CAF load failed");
    render();
  });
} else startYouTube("debug");

setInterval(() => update("tick"), TICK_MS);

// Read-only diagnostics (always) and test hooks (debug mode only).
Object.defineProperty(window, "__ssdaiDebug", {
  value: {
    get readout() { return { ...x, trace: x.trace.slice() }; },
    get strip() { return `${($("ssdai-verdict") || {}).textContent || ""}\n${($("ssdai-lines") || {}).textContent || ""}`; },
    get verdict() { return x.verdict; },
    get verdictKey() { return x.verdictKey; },
    get pauseTimer() { return { phase: pt.phase, remainingMs: pt.endAt ? pt.endAt - Date.now() : null }; },
    get cycle() { return { n: cy.n, done: cy.done, results: cy.results.map((r) => ({ ...r })), tally: tally(cy.results) }; },
    cycleMs: CYCLE_MS,
    cams: CAMS,
    dbg,
    events,
    telemetry: sentLog,
    host: HOST,
    stallMs: STALL_MS,
    pause: { warnMs: PAUSE_WARN_MS, endMs: PAUSE_END_MS },
  },
});

if (DEBUG) {
  Object.defineProperty(window, "__ssdai", {
    value: {
      get state() { return snapshot(); },
      send: (raw, senderId) => handle(raw, senderId),
      message: (event) => onCustomMessage(event),
      useContext: (ctx) => {
        context = ctx;
        cafStarted = true;
        injected = true;
      },
      update: () => update("test"),
    },
  });
}
