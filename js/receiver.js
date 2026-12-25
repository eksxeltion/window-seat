// Window Seat Cast receiver: one full-screen cam that rotates, plus a visible music player.
// Runs on the Cast device. With ?debug=1 it runs in any browser without starting the Cast context.
// The debug strip is hidden unless Debug mode is on: {type:"debug", on:true} from the phone, ?debug=1, or ?strip=1
// (a test hook that shows the strip but still starts CAF).
// Launch custom data: the web sender (CastContext.requestSession) has no way to pass custom launch data to the
// receiver without changing how sessions are created, so a TV whose channel never connects is diagnosed by
// loading receiver.html?debug=1 (or ?strip=1) instead. The registered receiver URL stays unchanged.
import { CAMS, MIXES } from "./data.js";
import { applyConfig, refreshFromSheet, listInfo, parseWebOnly } from "./config.js";
import { VIDEO_MODES, MUSIC_MODES, videoModeAvailable, videoRows, musicMixes, effectiveVideoMode, effectiveMusicMode, startSeconds, randomOther, weightedOther, preferLong, END_GUARD_S } from "./modes.js";
import { camLocalTime, placeLine, rotationPool } from "./localtime.js";
import { initTelemetry, capture, captureError, receiverTelemetryMessage, flushTelemetry, telemetryActive } from "./telemetry.js";

export const BUILD = "2026-12-24.59"; // shown on the TV; bump on every receiver change
const NAMESPACE = "urn:x-cast:com.windowseat";
const CAF_URL = "https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js";
const YT_URL = "https://www.youtube.com/iframe_api";
const YS = { UNSTARTED: -1, ENDED: 0, PLAYING: 1, PAUSED: 2, BUFFERING: 3, CUED: 5 };

const FADE_MS = 400;
const CAM_LOAD_MS = 12000; // pending cam in a state that is not a wait (not UNSTARTED, BUFFERING or an ad) this long: skipped
const CAM_PATIENT_MS_DEFAULT = 60000; // pending cam still UNSTARTED or BUFFERING on its own id (or playing an ad): wait this long in total
// Pending cam that has loaded nothing at all (getVideoLoadedFraction exactly 0, current time not advancing, no ad) while
// UNSTARTED or BUFFERING on its own id: fail it after this long and go straight to the next cam. Seen on Cast for every
// server-stitched ad (SSDAI) live cam, which never plays in the IFrame player there (docs/cast-ssdai.md). Anything that
// shows media is moving (loaded fraction above 0, current time advancing, an ad) keeps the CAM_PATIENT_MS ceiling.
const CAM_NO_MEDIA_MS_DEFAULT = 8000;
const LOADING_CARD_MS = 3000; // pending this long: the "Loading cam..." card replaces the black field
const ERR5_RETRY_MS = 2000; // error 5 while pending: reload the same id once after this delay
const STALL_NUDGE_MS = 20000; // visible cam not PLAYING this long: nudge playVideo
const STALL_SKIP_MS = 15000; // still not PLAYING this long after the nudge: skip it
const RETRY_ALL_FAILED_MS = 60000;
const FLASH_MS = 1800; // on-TV confirmation of a phone command
const PIN_FLASH_MS = 5000; // the pin-on toast stays longer so it can be read from the couch
const LOWER_THIRD_MS = 10000; // the lower third shows this long after a cam loads, then fades (800ms) to a quiet TV
const PAUSE_WARN_MS_DEFAULT = 25 * 60 * 1000; // paused this long while casting: warn the phone and the TV pill
const PAUSE_END_MS_DEFAULT = 30 * 60 * 1000; // paused this long while casting: end the session, the TV goes home
const PAUSE_STOP_DELAY_MS = 600; // the pauseTimeout message goes out first, then the receiver stops
const FONTS_URL = "https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght,SOFT,WONK@9..144,600,0,0&family=Plus+Jakarta+Sans:wght@500;600&display=swap";

const PARAMS = new URLSearchParams(location.search);
const DEBUG = PARAMS.get("debug") === "1";
const STRIP_FORCED = DEBUG || PARAMS.get("strip") === "1"; // strip stays on after a session ends
/* Test override for the pause timeout: ?pauseWarnMs=...&pauseEndMs=... (positive numbers), or __receiver.setPauseTimeout. */
const PAUSE_OVERRIDE = PARAMS.has("pauseWarnMs") || PARAMS.has("pauseEndMs"); // shown on the strip: a short-timer session
function msParam(name, fallback) {
  const n = Number(PARAMS.get(name));
  return PARAMS.has(name) && Number.isFinite(n) && n > 0 ? n : fallback;
}
/* Test override for the pending-load patience: ?camPatientMs=... Only a URL that carries the parameter changes it
   (the registered receiver URL never does), same pattern as the pause timeout above. */
const CAM_PATIENT_MS = msParam("camPatientMs", CAM_PATIENT_MS_DEFAULT);
/* Same pattern for the no-media fast fail: ?camNoMediaMs=... (tests only). */
const CAM_NO_MEDIA_MS = msParam("camNoMediaMs", CAM_NO_MEDIA_MS_DEFAULT);
const $ = (id) => document.getElementById(id);
const quietly = (fn) => {
  try {
    return fn();
  } catch {
    return undefined;
  }
};

/* ---------------------------------------------------------------- telemetry */

// Off until a phone sends {type:"telemetry", on:true}; see js/telemetry.js and docs/telemetry.md section 5.
let context = null; // CastReceiverContext, only when running on a Cast device
initTelemetry({
  surface: "receiver",
  build: BUILD,
  castSessionId: () => quietly(() => context.getApplicationData().sessionId),
});
const msSinceLoad = () => Math.round(performance.now());
let firstSenderAt = 0; // first phone connected (seconds_in_session counts from here, else from load)
const secondsInSession = () => Math.round((Date.now() - (firstSenderAt || performance.timeOrigin || Date.now())) / 1000);
let firstFrameSent = false;
let pausedSince = 0;
let shownReason = "start"; // why the pending cam loads, in the telemetry vocabulary
let mixStart = null; // { mixId, userChoice } until that mix first reaches PLAYING
let mixChoice = false; // set by a phone command just before playMix
const AUTO_REASONS = new Set(["start", "rotate", "skip", "retry", "list"]);

/** cam_shown: user navigation always, automatic reasons 1 in 4 with sampled: 4. */
function camShown(camId, reason, extra) {
  const user = !AUTO_REASONS.has(reason);
  if (!user && Math.random() >= 0.25) return;
  capture("cam_shown", { cam_id: camId, reason, mode: "cast", sampled: user ? 1 : 4, ...extra });
}

const LIST_ERRORS = [
  [/too long|timeout/i, "timeout"],
  [/HTTP|private/i, "http"],
  [/not CSV/i, "parse"],
  [/no usable/i, "unusable"],
  [/could not read|network|fetch/i, "network"],
];
function listError(text) {
  for (const [re, code] of LIST_ERRORS) if (re.test(String(text || ""))) return code;
  return "parse";
}

/** Stop the receiver after telling telemetry (sent with sendBeacon, then a flush that also lets a still loading
 *  PostHog send what it queued). No wait when it is off. One stop at a time: a repeated stop while the flush runs
 *  neither schedules a second stop nor counts a second receiver_stop. */
let stopInFlight = false;
function stopWithTelemetry(reason, stop) {
  if (stopInFlight) return;
  capture("receiver_stop", { reason, seconds_in_session: secondsInSession() }, { beacon: true });
  if (!telemetryActive()) return stop();
  stopInFlight = true;
  const done = () => {
    stopInFlight = false;
    stop();
  };
  flushTelemetry(600, 2000).then(done, done);
}

/* ---------------------------------------------------------------- state and log */

let configured = false; // see CONFIGURES and snapshot()
// BL-35: picker eligibility. Not `configured`: a phone whose first reply came late sends its silent setup (cams, pin, ...)
// before its held-back modes, so the TV is configured by that same push. A TV someone set up has had a modes command
// (every phone sends one on push, join and resume) or a command from a tap (not silent), so either one rules it out.
let modesSeen = false;
let setUpByTap = false;
const picker = { open: false, used: false, endAt: 0, timer: 0, tick: 0, closedBy: "" }; // BL-35 first-cast picker (see openPicker)
let initAccepted = null; // BL-35: the one timed-out push batch a fresh TV applies, see handle()
const s = {
  camId: null,
  pinned: false,
  interval: 60,
  mixId: MIXES[0].id,
  volume: 25, // the TV's own default; the phone's local default stays 60
  muted: false,
  paused: false, // the whole feed (cam and music) is paused; independent of pinned
  shuffle: true, // the phone's session-only Shuffle: when a mix ends, pick a random other one (else list order)
  poolIds: null, // cam ids chosen on the phone (Cams filters); null = the default cams
  skipSleeping: true, // time-of-day rules from the phone's Cams sheet (session-only there too)
  onlyDaytime: false,
  includeWebOnly: true, // BL-31: the phone's "Include web-only cams" (default on); off keeps them out of the automatic rotation
  camView: "whole", // BL-32: "whole" (the whole 16:9 picture, default) or "fill" (the old 112% overscale crop)
  videoWant: "live", // modes framework (docs/modes.md): what the phone asked for ...
  musicWant: "chill-rap",
  videoMode: "live", // ... and what is in effect (a mode with no Library content falls back to live / chill-rap)
  musicMode: "chill-rap",
  failed: new Set(),
};
const log = [];
document.documentElement.dataset.camView = s.camView;
/* Never throws: callers such as failCam rely on it to reach the skip and the retry timer. */
function note(type, detail) {
  try {
    log.push({ t: Date.now(), type, detail });
    if (log.length > 500) log.shift();
  } catch {
    // logging never blocks the caller
  }
  if (!DEBUG) return;
  try {
    console.log("[receiver]", type, detail === undefined ? "" : JSON.stringify(detail));
  } catch {
    // logging never blocks the caller
  }
}

/* Modes: a recorded video of the active video mode, shaped like a cam so the one cam pipeline loads it. */
const recActive = () => s.videoMode !== "live" && videoRows(s.videoMode).length > 0;
const asCam = (r) => ({ id: r.id, title: r.title, country: r.country, city: r.city, place: r.city, region: "", type: "", tags: [], channel: r.channel, channelUrl: r.channelUrl, default: true, timezone: "", castable: true, castNote: "", webOnly: false, durationMin: r.durationMin, prioritized: r.prioritized === true });
const recRow = (id) => videoRows(s.videoMode).find((r) => r.id === id) || null;
const mixList = () => musicMixes(s.musicMode);
const camById = (id) => CAMS.find((c) => c.id === id) || (recRow(id) ? asCam(recRow(id)) : null);
/* A cam the sheet's cast column marks "no" (js/config.js parseCastable) never loads on the TV: not in rotation, not as
   the start cam, and a phone request for one is ignored. It still plays on the phone. "web-only" (server-stitched ad
   cams) is castable since the SSDAI embed fix (docs/cast-ssdai.md). */
const isCastable = (c) => !!c && c.castable !== false;
const castableById = (id) => isCastable(camById(id));
/* BL-29: the single source of truth for "web-only" (server-stitched SSDAI) cams. Only these need the music handoff and
   the rotation spacing. js/config.js sets cam.webOnly from the sheet's cast column; a stored or phone cam without the
   field is derived from castNote here. Built-in cams are regular. */
const isWebOnlyCam = (c) => !!c && parseWebOnly(c.castNote ?? c.cast, c.webOnly);
/* A cam queued before the player was ready only counts when it belongs to the active video mode (a live cam in Train mode would never rotate away). */
const wantedFitsMode = (id) => (recActive() ? !!recRow(id) : !!CAMS.find((c) => c.id === id));
const mixById = (id) => mixList().find((m) => m.id === id) || null;

/* BL-32: apply the phone's Cam view live: one attribute on <html> that css/receiver.css reads. "whole" is also the state
   before any phone message. */
function setCamView(v) {
  s.camView = v === "fill" ? "fill" : "whole";
  document.documentElement.dataset.camView = s.camView;
}

let playingMixId = null;

function snapshot() {
  const cam = camById(s.camId);
  const mix = mixById(s.mixId);
  return {
    type: "state",
    build: BUILD,
    camId: s.camId,
    camTitle: cam ? cam.title : "",
    mixId: s.mixId,
    mixTitle: mix ? mix.en : "",
    playingMixId: playingMixId === s.mixId ? playingMixId : null, // the last mix that really reached PLAYING: the phone's drawer shows "Opening" until then
    pinned: s.pinned,
    // True once any sender set up or changed playback: a new phone session then joins instead of pushing its choices.
    configured,
    initAccepted, // BL-35: the timed-out batch this TV took (null if none), so a phone that timed out knows if it was its own
    interval: s.interval,
    volume: s.volume,
    muted: s.muted,
    paused: s.paused,
    shuffle: s.shuffle,
    musicPaused: s.paused, // older name, kept for senders that still read it
    poolIds: s.poolIds,
    skipSleeping: s.skipSleeping,
    onlyDaytime: s.onlyDaytime,
    includeWebOnly: s.includeWebOnly,
    camView: s.camView,
    videoMode: s.videoMode,
    musicMode: s.musicMode,
    tvPicker: picker.open, // BL-35: the first-cast picker is on screen (its countdown is running)
    failedCams: Array.from(s.failed),
    // Pause timeout (receiver owned): true from the warning point until resume, Keep paused or another command.
    pauseWarning: pt.phase === "warning",
    pauseEndsInMs: pt.phase === "running" || pt.phase === "warning" ? Math.max(0, pt.endAt - Date.now()) : null,
    list: { source: listInfo.source, cams: listInfo.cams, mixes: listInfo.mixes },
    // Diagnostics mirrored on the phone's debug panel (small, always sent).
    debug: { strip: stripOn, pause: pauseText(), caf: dbg.caf, cafError: dbg.cafError, readyNs: dbg.readyNs, rx: dbg.rx, tx: dbg.tx, appState: dbg.appState, senders: dbg.senders, error: dbg.error },
  };
}

/* ---------------------------------------------------------------- on-TV debug strip */

// cafError is its own field: later errors (broadcast, handle, sheet) never overwrite the CAF start failure.
const dbg = { caf: "loading", appId: "?", cafError: "", listener: "no", readyNs: "?", rx: 0, tx: 0, appState: "-", senders: 0, lastIn: "none", lastOut: "none", lastKey: "", error: "" };
let injected = false; // test hook: a mocked context stands in for CAF
let cafStarted = false; // context.start() returned without throwing (or a test injected a context)
let stripOn = STRIP_FORCED; // hidden by default: Debug mode on the phone turns it on
function hhmmss() {
  return new Date().toTimeString().slice(0, 8);
}

/* Ring buffer of the last Cast events (readable by tests through window.__receiverDebug). Repeats collapse. */
const EVENTS_MAX = 20;
const events = [];
function castEvent(text) {
  const t = hhmmss();
  const last = events[events.length - 1];
  if (last && last.text === text) {
    last.n = (last.n || 1) + 1;
    last.t = t;
  } else {
    events.push({ t, text: String(text).slice(0, 120) });
    if (events.length > EVENTS_MAX) events.shift();
  }
  if (DEBUG) console.log("[receiver event]", t, text);
}

function renderStrip() {
  const el = $("debug-strip");
  if (!el) return;
  el.hidden = !stripOn;
  if (!stripOn) return;
  const caf = dbg.cafError ? `CAF FAILED (${dbg.cafError})` : `CAF ${dbg.caf}`;
  const out = !cafStarted && dbg.lastOut === "none" ? "none (CAF not started)" : dbg.lastOut;
  const ev = events[events.length - 1];
  const lines = [
    "WINDOW SEAT · DEBUG",
    `build ${BUILD} | app ${dbg.appId} | list ${listInfo.source} ${listInfo.cams}/${listInfo.mixes}`,
    `${caf} | listener ${dbg.listener} | senders ${dbg.senders} | ns windowseat STRING | ready-ns ${dbg.readyNs} | appstate ${dbg.appState}`,
    `rx ${dbg.rx} | tx ${dbg.tx} | last in: ${dbg.lastIn} | last reply: ${out}`,
    `cam ${s.camId || "-"} | mix ${s.mixId || "-"} | music: rebuilt ${musicStats.rebuilds} x, gap ${(musicStats.lastGapMs / 1000).toFixed(1)}s | pause timer ${pauseText()}${PAUSE_OVERRIDE ? ` | override warn ${mmss(pt.warnMs)} end ${mmss(pt.endMs)}` : ""}`,
  ];
  if (ev) lines.push(`ev ${ev.t} ${ev.text}${ev.n ? ` x${ev.n}` : ""}`);
  if (dbg.lastKey) lines.push(`key ${dbg.lastKey}`);
  if (dbg.error) lines.push(`error: ${dbg.error}`);
  el.textContent = lines.join("\n");
  el.classList.toggle("has-error", !!(dbg.error || dbg.cafError));
}
function setDbg(patch) {
  Object.assign(dbg, patch);
  renderStrip();
}

/* Replies go out as JSON text: the namespace is declared as STRING (see startCast). */
function reply(senderId) {
  if (!context || !cafStarted) return; // no sends before CAF started: they would only add noise
  // The real framework throws on a broadcast before READY (its transport is not up yet); the next one works.
  if (!senderId && dbg.caf !== "ready" && !injected) return;
  const kind = senderId ? "direct" : "broadcast";
  try {
    context.sendCustomMessage(NAMESPACE, senderId, JSON.stringify(snapshot()));
    dbg.tx++;
    castEvent(`tx ${kind} ok`);
    setDbg({ lastOut: `${kind} ${hhmmss()}` });
  } catch (e) {
    castEvent(`tx ${kind} FAILED ${String((e && e.message) || e).slice(0, 60)}`);
    setDbg({ lastOut: `${kind} FAILED ${hhmmss()}`, error: String((e && e.message) || e).slice(0, 80) });
  }
}

// While a phone command is handled, broadcasts made on the way (playMix, a cam load) are held and sent once at its end,
// so the phone hears the whole result in one state (BL-35: the new window and tvPicker: false together).
let holdBroadcast = false;
let heldBroadcast = false;
function broadcast() {
  if (holdBroadcast) {
    heldBroadcast = true;
    return;
  }
  reply(undefined);
}

/* One extra message (not the state) to every sender, with the same guards as a broadcast. */
function sendJson(obj) {
  if (!context || !cafStarted) return;
  if (dbg.caf !== "ready" && !injected) return;
  try {
    context.sendCustomMessage(NAMESPACE, undefined, JSON.stringify(obj));
    dbg.tx++;
    castEvent(`tx ${obj.type} ok`);
  } catch (e) {
    castEvent(`tx ${obj.type} FAILED ${String((e && e.message) || e).slice(0, 60)}`);
  }
}

/* Small on-TV confirmation for every phone command, so a tap is visibly received. */
let cmdTimer = 0;
function flash(text, ms = FLASH_MS) {
  const el = $("cmd-toast");
  if (!el || !text) return;
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(cmdTimer);
  cmdTimer = setTimeout(() => el.classList.remove("show"), ms);
}

/* Lower third: cam name, then "{city}, {country}" and the local time in accent-night after a 24px gap (time only
   with a valid IANA timezone; the gap is CSS, and a plain space keeps the text readable). No type tag, no channel.
   It shows for 10 seconds after a cam is committed, then fades; the quiet TV is video only. The TV remote brings it back
   on demand (see the TV remote section). */
let lowerThirdTimer = 0;
function setCaption(cam) {
  $("cap-title").textContent = cam.title;
  const meta = $("cap-meta");
  const place = document.createElement("span");
  place.className = "cap-place";
  place.textContent = placeLine(cam);
  meta.replaceChildren(place);
  const time = camLocalTime(cam);
  if (time) {
    const t = document.createElement("span");
    t.className = "cap-time";
    t.textContent = time;
    meta.append(" ", t);
  }
}
function showLowerThird(ms = LOWER_THIRD_MS) {
  const el = $("caption");
  if (!el) return;
  clearTimeout(lowerThirdTimer);
  el.classList.remove("quiet");
  el.removeAttribute("aria-hidden");
  lowerThirdTimer = setTimeout(hideLowerThird, ms);
}
function hideLowerThird() {
  clearTimeout(lowerThirdTimer);
  const el = $("caption");
  if (!el) return;
  el.classList.add("quiet");
  el.setAttribute("aria-hidden", "true");
}

/* Persistent "Paused" pill while the feed is paused, so a frozen frame never looks like a crash. */
function showPausedPill(on) {
  const el = $("paused-pill");
  if (el) el.hidden = !on;
  const closing = $("paused-closing");
  // Emptied (not just hidden) so the pill reads exactly "Paused" until the warning point.
  if (closing) closing.textContent = on && pt.phase === "warning" ? "Closing in 5 minutes" : "";
}

/* ---------------------------------------------------------------- pause timeout */

// A paused Cast session rests after 30 minutes: warning at 25, then the receiver stops so the TV goes home.
// The receiver owns the timer, so it runs even while the phone sleeps. Resume, the stop command or an explicit
// disconnect from the phone cancels it; a phone command while paused (and Keep paused) restarts it. A phone that
// drops off or sleeps (ERROR or UNKNOWN disconnect) does not cancel it, so a TV paused and forgotten still rests.
const pt = {
  warnMs: msParam("pauseWarnMs", PAUSE_WARN_MS_DEFAULT),
  endMs: msParam("pauseEndMs", PAUSE_END_MS_DEFAULT),
  phase: "off", // off | running | warning | ended
  startedAt: 0,
  warnAt: 0,
  endAt: 0,
  restarts: 0,
  stops: 0, // receiver stops requested by the timeout (tests)
};
let ptWarnTimer = 0;
let ptEndTimer = 0;
let ptStopTimer = 0; // the delayed stopReceiver after pauseTimeout was sent
let ptGen = 0; // bumps on every start or cancel, so a superseded timeout never stops the receiver

function mmss(ms) {
  const sec = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}
function pauseText() {
  if (pt.phase === "running" || pt.phase === "warning") return `${pt.phase} ${mmss(pt.endAt - Date.now())}`;
  return pt.phase;
}

function clearPauseTimers() {
  clearTimeout(ptWarnTimer);
  clearTimeout(ptEndTimer);
  clearTimeout(ptStopTimer);
}

/** Start (or restart) the full timer. Only while the feed is paused. */
function startPauseTimer(why) {
  if (!s.paused) return;
  clearPauseTimers();
  ptGen++;
  const now = Date.now();
  if (pt.phase !== "off") pt.restarts++;
  pt.phase = "running";
  pt.startedAt = now;
  pt.warnAt = now + Math.min(pt.warnMs, pt.endMs);
  pt.endAt = now + pt.endMs;
  ptWarnTimer = setTimeout(pauseWarn, pt.warnAt - now);
  ptEndTimer = setTimeout(pauseEnd, pt.endAt - now);
  note("pauseTimer", { action: "start", why, warnMs: pt.warnMs, endMs: pt.endMs });
  showPausedPill(true);
  renderStrip();
}

function cancelPauseTimer(why) {
  if (pt.phase === "off") return;
  clearPauseTimers();
  ptGen++;
  pt.phase = "off";
  note("pauseTimer", { action: "cancel", why });
  showPausedPill(s.paused);
  renderStrip();
}

function pauseWarn() {
  if (!s.paused || pt.phase !== "running") return;
  pt.phase = "warning";
  note("pauseTimer", { action: "warn" });
  capture("pause_warning_shown", { seconds_paused: pausedSince ? Math.round((Date.now() - pausedSince) / 1000) : undefined });
  castEvent("pause warning");
  showPausedPill(true);
  renderStrip();
  broadcast(); // the phone shows the warning from pauseWarning in the state
}

/* Stop the receiver so the TV returns to its home screen. Guarded: the debug page has no CAF. */
function stopReceiver() {
  const ctx = context || quietly(() => window.cast.framework.CastReceiverContext.getInstance());
  if (ctx && typeof ctx.stop === "function") quietly(() => ctx.stop());
}

function pauseEnd() {
  if (!s.paused || (pt.phase !== "running" && pt.phase !== "warning")) return;
  clearPauseTimers();
  pt.phase = "ended";
  pt.stops++;
  note("pauseTimer", { action: "end" });
  castEvent("pause timeout: stopping");
  // Tell the phone first (it goes idle and explains why), then stop the session.
  sendJson({ type: "pauseTimeout" });
  if (!STRIP_FORCED) stripOn = false;
  renderStrip();
  const gen = ptGen;
  ptStopTimer = setTimeout(() => {
    // Play, Keep paused or stop casting in the delay cancelled or restarted the timer: do not stop.
    if (gen !== ptGen || pt.phase !== "ended") return;
    capture("pause_timeout_fired", { seconds_paused: pausedSince ? Math.round((Date.now() - pausedSince) / 1000) : undefined }, { beacon: true });
    stopWithTelemetry("pause_timeout", stopReceiver);
  }, PAUSE_STOP_DELAY_MS);
}

/* An explicit disconnect from the phone (REQUESTED_BY_SENDER) cancels the pause timer. A phone that drops off
   or sleeps (ERROR, UNKNOWN) does not, so a paused and forgotten TV still rests. Guarded: no CAF on the debug page. */
function isExplicitDisconnect(event) {
  const reasons = quietly(() => window.cast.framework.system.DisconnectReason);
  const explicit = (reasons && reasons.REQUESTED_BY_SENDER) || "REQUESTED_BY_SENDER";
  return !!event && event.reason === explicit;
}

/* ---------------------------------------------------------------- cam */

let camPlayer = null;
let camReady = false;
let token = 0; // bumps on every load so stale events are ignored
let pending = null; // { camId, startedAt, loading, err5 (0 none, 1 retry waiting, 2 reloaded), adSeen, lastPatientAt, cardShown,
//                     mediaAt (no-media clock start), mediaSeen (something loaded: the 60s ceiling applies), noMedia, t0 }
let nextSwapAt = 0;
let stall = null; // { at, nudged } while the visible cam is not PLAYING
let retryTimer = 0;
let rotateReason = "start";
let rotateOrigin = "start"; // what started the current swap; a failed candidate's fallback keeps it
let clampRecheck = null; // {id, start}: a Train start not yet checked against the real length (getDuration was 0 or not ready)
let clampTimer = 0;
const CLAMP_POLLS = 10; // once a second
/* A video can play on with no further state change, so a pending clampRecheck is also polled for a while. */
function pollClamp(left) {
  clearTimeout(clampTimer);
  clampTimer = setTimeout(() => {
    if (!clampRecheck) return;
    if (clampRecheck.id !== s.camId) clampRecheck = null;
    else if (!pending && reportedVid() === clampRecheck.id && clampStart(clampRecheck.id, clampRecheck.start)) clampRecheck = null;
    else if (left > 1) pollClamp(left - 1);
  }, 1000);
}
/* True once the real duration is known (and the start re-picked if it falls in the last END_GUARD_S). */
function clampStart(camId, start) {
  const d = quietly(() => camPlayer.getDuration());
  if (typeof d !== "number" || !(d > 0)) return false;
  if (start > d - END_GUARD_S) quietly(() => camPlayer.seekTo(startSeconds(d / 60), true));
  return true;
}
let deferredSeekId = null; // a recording of unknown length loaded while paused: its random start is applied on resume
let wantedCam = null; // camera requested before the YouTube player was ready
let awaitingRetry = false; // all cams failed: camTick stays idle until the retry timer fires
let noCastableIdle = false; // resting because no cam in the list is castable (a new list looks again at once)
let pausedRemaining = 0; // ms left on the rotation clock when the feed was paused (frozen while paused)

/* Load diagnostics: what the cam player did between loadVideoById and commit or failure, so a cam that times
   out on the TV says why (cam_failed and the camDiag log entry). Reset on every beginLoad; never throws.
   Every SDK value is reduced to an allowlisted primitive first: finite numbers, 11-char video ids, known quality
   names, integer state codes, short numeric error codes. No free text, no author or channel names
   (docs/telemetry.md, privacy rules). */
let trace = null; // { at (null until loadVideoById), states: [], ignoredPlaying, otherVid, errors: [] }
const LATE_ERROR_MS = 1500; // a blank-id error this soon after loadVideoById is the previous cam's
const VID_RE = /^[A-Za-z0-9_-]{11}$/;
const QUALITIES = new Set(["tiny", "small", "medium", "large", "hd720", "hd1080", "hd1440", "hd2160", "highres", "auto", "default", "unknown"]);
const vidOr = (v) => (typeof v === "string" && VID_RE.test(v) ? v : undefined);
const qualityOr = (v) => (typeof v === "string" && QUALITIES.has(v) ? v : undefined);
const fin = (v) => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const roundTo = (v, k) => (v === undefined ? undefined : fin(Math.round(v * k) / k));
const intOr = (v, other) => (Number.isInteger(v) ? v : other);
const errCode = (v) => {
  try {
    const str = String(v);
    return /^\d{1,4}$/.test(str) ? str : "?";
  } catch {
    return "?";
  }
};
/** The video id the cam player reports right now, or "" (none, or the call failed). */
const reportedVid = () => {
  const v = quietly(() => camPlayer.getVideoData().video_id);
  return typeof v === "string" ? v : "";
};
/** Playhead and loaded fraction only count for the requested cam: while the player reports a blank or another id they
 *  belong to the previous video, so they are left out of telemetry rather than reported for this cam. */
const ownSample = (camId, read) => (reportedVid() === camId ? fin(quietly(read)) : undefined);
const sinceLoad = () => (trace && trace.at !== null ? fin(Date.now() - trace.at) : undefined);
/* scope "load": the failure is the pending load of this cam, so the load trace belongs to it.
   scope "snapshot": only the live player state (for example a committed cam that stalled later). */
function camDiag(camId, scope) {
  const data = quietly(() => camPlayer.getVideoData()) || {};
  const vid = vidOr(quietly(() => data.video_id));
  const isLive = quietly(() => data.isLive);
  const t = ownSample(camId, () => camPlayer.getCurrentTime());
  const loadedRaw = ownSample(camId, () => camPlayer.getVideoLoadedFraction());
  const loaded = loadedRaw === undefined ? undefined : Math.min(1, Math.max(0, loadedRaw));
  const muted = quietly(() => camPlayer.isMuted());
  const diag = {
    diag_v: 1,
    trace_scope: scope,
    last_state: intOr(quietly(() => camPlayer.getPlayerState()), undefined),
    vid,
    vid_match: vid !== undefined && vid === camId,
    is_live: typeof isLive === "boolean" ? isLive : undefined,
    t: roundTo(t, 10),
    loaded: roundTo(loaded, 100),
    quality: qualityOr(quietly(() => camPlayer.getPlaybackQuality())),
    levels: intOr(quietly(() => camPlayer.getAvailableQualityLevels().length), undefined),
    muted: typeof muted === "boolean" ? muted : undefined,
    music_state: intOr(quietly(() => musicPlayer.getPlayerState()), undefined),
  };
  if (scope === "load" && trace) {
    diag.ms = sinceLoad();
    diag.states = trace.states.join(",");
    diag.ignored_playing = intOr(trace.ignoredPlaying, 0);
    diag.other_vid = vidOr(trace.otherVid);
    diag.errors = trace.errors.length ? trace.errors.join(",") : undefined;
  }
  return diag;
}

const blackout = $("blackout");
/* Lifting the field (a cam is on screen again) also clears the unavailable message. */
const fadeTo = (on) => {
  blackout.classList.toggle("on", on);
  if (!on) {
    showUnavailable(false);
    showLoading(false);
  }
};

/* Unavailable stream: our own message on the night field, in place of YouTube's error card. Shown when a cam fails
   (player error, load timeout or stall), cleared when the next cam is committed. All cams failed: no countdown,
   since the retry is a minute away. */
const UNAVAILABLE_TEXT = "This window is closed for now. Next window in 5 seconds.";
const ALL_UNAVAILABLE_TEXT = "This window is closed for now.";
let unavailableShown = false;
function showUnavailable(on, text = UNAVAILABLE_TEXT) {
  const el = $("unavailable");
  if (!el || (!on && !unavailableShown)) return;
  unavailableShown = !!on;
  if (on) {
    $("unavailable-msg").textContent = text;
    hideSplash(); // first-cam failures must not stay under the launch splash
    hideLowerThird(); // no cam is on screen, so no caption may name one
  }
  el.hidden = !on;
}

/* "Loading cam..." card: after LOADING_CARD_MS of a pending load the black field gets a calm card, so a slow cam (a
   hidden ad, a live stream that takes its time) does not look like a dead TV. Not over the launch splash (it already
   says "Opening a window"). Cleared with the field when the cam commits, and swapped for the unavailable message on a
   real failure. The player itself stays hidden: no YouTube spinner, ad or error card ever shows. */
function showLoading(on) {
  const el = $("loading");
  if (on) {
    // The previous cam's lower third sits above the card (same z-index, later in the DOM): fade it out now.
    hideLowerThird();
  }
  if (el) el.hidden = !on;
}

/* Pause cover: the night field over the cam while the feed is paused, so YouTube's paused UI never shows. On resume
   it stays until the cam reports PLAYING again (or a new cam is committed). */
function setPauseCover(on) {
  const el = $("pause-cover");
  if (el) el.classList.toggle("on", !!on);
}

/* Launch splash: fades out (1200ms, CSS) the first time a cam is committed, then is removed from layout for good.
   Later cam swaps only use the blackout above. */
const SPLASH_FADE_MS = 1200;
let splashDone = false;
function hideSplash() {
  if (splashDone) return;
  splashDone = true;
  const el = $("splash");
  if (!el) return;
  el.classList.add("gone");
  setTimeout(() => { el.hidden = true; }, SPLASH_FADE_MS + 100);
}

/* Cam audio is always off: every cam play path goes through these. */
function camMute() {
  quietly(() => camPlayer.mute());
  quietly(() => camPlayer.setVolume(0));
}
function camPlay() {
  camMute();
  quietly(() => camPlayer.playVideo());
  camMute();
}
/*
 * Resume the cam. A live stream jumps to the live edge (its duration), not where it froze.
 * A recording (archive, VOD) resumes from the pause point: seeking it to its duration would land
 * on the end, fire ENDED and get the cam skipped as failed, even when pinned.
 * Live check: getVideoData().isLive (exposed by the IFrame player, not documented). Only an explicit
 * true counts as live; a missing or non-boolean flag is treated as a recording, so a finite video is
 * never sent to its end. The worst case for a live cam is resuming slightly behind the edge.
 */
function camIsLive() {
  const data = quietly(() => camPlayer.getVideoData());
  return !!data && data.isLive === true;
}
function camToLiveEdge() {
  camMute();
  if (camIsLive()) {
    const d = quietly(() => camPlayer.getDuration());
    if (typeof d === "number" && d > 0) quietly(() => camPlayer.seekTo(d, true));
  }
  camPlay();
}

/* The rotation pool: the phone's checked cams (or the defaults), minus failed ones, minus sleeping cams (and
   non-daytime cams when Only daytime is on). If the rules leave nothing, the checked cams are used anyway.
   A cam that falls asleep while on screen is left at the next scheduled swap; a pinned cam never rotates. */
function pool() {
  if (recActive()) return preferLong(videoRows(s.videoMode).filter((r) => !s.failed.has(r.id))).map(asCam); // recorded videos: no time-of-day or web-only rules
  const picked = s.poolIds && s.poolIds.length ? CAMS.filter((c) => s.poolIds.includes(c.id)) : CAMS.filter((c) => c.default);
  // Web-only cams never rotate on the TV (shuffle start, in-order, time-of-day fallback alike). If every chosen cam is
  // web-only, the castable default cams stand in, then any castable cam; with none at all the pool is empty.
  let chosen = picked.filter(isCastable);
  if (!chosen.length) chosen = CAMS.filter((c) => c.default && isCastable(c));
  if (!chosen.length) chosen = CAMS.filter(isCastable);
  // BL-31: with "Include web-only cams" off, the automatic rotation (timer, skip, next, shuffle start) leaves web-only cams
  // out. Healthy cams only count at each step, so a failed regular cam never hides a healthy fallback. A pool that would
  // still be empty keeps the web-only cams (never stuck); a manual "cam" command never goes through pool().
  if (!s.includeWebOnly) {
    const ok = (c) => !isWebOnlyCam(c) && !s.failed.has(c.id);
    let regular = chosen.filter(ok);
    // Degraded, not deliberate: the chosen tier had several regular cams and failures left exactly one. Keep it and add the
    // healthy default regular cams, then any healthy regular cam, so rotation still moves. A tier of one from the start stays.
    if (regular.length === 1 && chosen.filter((c) => !isWebOnlyCam(c)).length > 1) {
      const keep = regular[0];
      const defs = CAMS.filter((c) => c !== keep && c.default && isCastable(c) && ok(c));
      const more = defs.length ? defs : CAMS.filter((c) => c !== keep && isCastable(c) && ok(c));
      regular = [keep, ...more];
    }
    if (!regular.length) regular = CAMS.filter((c) => c.default && isCastable(c) && ok(c));
    if (!regular.length) regular = CAMS.filter((c) => isCastable(c) && ok(c));
    // No healthy regular cam anywhere: healthy web-only cams (checked, then default, then any) beat an empty pool.
    const live = (c) => isCastable(c) && !s.failed.has(c.id);
    if (!regular.length) regular = chosen.filter(live);
    if (!regular.length) regular = CAMS.filter((c) => c.default && live(c));
    if (!regular.length) regular = CAMS.filter(live);
    if (regular.length) chosen = regular;
  }
  return rotationPool(chosen.filter((c) => !s.failed.has(c.id)), { skipSleeping: s.skipSleeping, onlyDaytime: s.onlyDaytime });
}

/* No castable cam to show (every cam in the list is web-only): the night field with the calm closed message, and one
   new look a minute later (a newer list may have arrived). Never a tight loop: camTick stays idle meanwhile. */
function idleNoCastable() {
  note("noCastableCams", { cams: CAMS.length });
  noCastableIdle = true;
  musicFbResolve("superseded");
  castEvent("no castable cams");
  token++;
  pending = null;
  stall = null;
  awaitingRetry = true;
  clearTimeout(retryTimer);
  fadeTo(true);
  showLoading(false);
  showUnavailable(true, ALL_UNAVAILABLE_TEXT);
  retryTimer = setTimeout(() => loadNextCastable("retry", s.camId), RETRY_ALL_FAILED_MS);
  musicNoCamLoading();
}

/** Load the next castable cam after fromId, or rest on the night field when there is none. */
function loadNextCastable(reason, fromId) {
  const next = pick(fromId, 1, true);
  if (next) beginLoad(next, reason);
  else idleNoCastable();
}

/** One step in list order from fromId inside list (no spacing rule). */
function stepFrom(list, fromId, dir) {
  const i = list.findIndex((c) => c.id === fromId);
  if (i !== -1) return list[(i + dir + list.length) % list.length].id;
  // fromId is outside the pool (asleep, unchecked or failed): continue from its place in the full list.
  const n = CAMS.length;
  const at = CAMS.findIndex((c) => c.id === fromId);
  if (at === -1) return (dir > 0 ? list[0] : list[list.length - 1]).id;
  for (let k = 1; k <= n; k++) {
    const cam = CAMS[(((at + dir * k) % n) + n) % n];
    if (list.includes(cam)) return cam.id;
  }
  return list[0].id;
}

/** Next usable cam after fromId in the given direction (1 or -1), in list order.
 *  BL-29 spacing: with auto true (rotation timer, skip after a failure, retry or list change; never a button or a pick
 *  from the remote) and the cam just shown or loading web-only, web-only candidates are skipped in pool order until a
 *  regular cam is found, so two web-only cams are never back to back. With no regular cam in the pool the plain next cam
 *  is returned (never stuck). Manual next/prev presses call pick without auto: they are honored literally (next = the
 *  next cam in the list), as are "cam" commands, which do not call pick at all. */
function pick(fromId, dir, auto = false) {
  const list = pool();
  if (!list.length) return null;
  if (recActive()) return weightedOther(list, fromId || s.camId); // prioritized count twice, never the same video twice in a row
  const first = stepFrom(list, fromId, dir);
  const prevWeb = isWebOnlyCam(camById(fromId)) || isWebOnlyCam(camById(s.camId));
  if (!auto || dir < 0 || !prevWeb || !isWebOnlyCam(camById(first))) return first;
  let cur = first;
  for (let k = 0; k < list.length; k++) {
    if (!isWebOnlyCam(camById(cur))) return cur;
    cur = stepFrom(list, cur, dir);
  }
  return first;
}

/* A live cam loads by id only (as always); a recording may start partway. */
function loadCam(camId, start) {
  if (start > 0) quietly(() => camPlayer.loadVideoById({ videoId: camId, startSeconds: start }));
  else quietly(() => camPlayer.loadVideoById(camId));
}

function beginLoad(camId, reason = "rotate", origin = reason) {
  if (!camById(camId)) return;
  if (!castableById(camId)) {
    // Every caller picks from pool() or checks first; this is the last guard so a web-only cam is never even tried.
    note("castSkip", { camId, why: "web-only", reason });
    return;
  }
  if (!camReady) {
    wantedCam = camId; // YouTube not ready yet: onReady loads this instead of a random cam
    return;
  }
  wantedCam = null;
  awaitingRetry = false;
  noCastableIdle = false;
  clearTimeout(retryTimer);
  clearTimeout(clampTimer);
  clampRecheck = null;
  const my = ++token;
  rotateReason = reason;
  rotateOrigin = origin;
  shownReason = reason === "cam" ? "pick" : reason;
  // Every per-cam baseline starts empty here (t0, mediaSeen, noMedia, stall, trace). prevId is the video the player
  // still shows until it reports the new id; its samples and callbacks are not evidence for this cam. When the new
  // cam is the same video as the one on screen, nothing counts until the player reports a non-PLAYING state for
  // the new load (fresh), because a late PLAYING callback of the old playback looks identical.
  const prevId = reportedVid() || s.camId || "";
  const row = recRow(camId);
  const start = row ? startSeconds(row.durationMin) : 0; // recordings start at a random offset (js/modes.js)
  pending = { camId, start, prevId, fresh: prevId !== camId, startedAt: Date.now(), loading: false, err5: 0, adSeen: false, lastPatientAt: Date.now(), cardShown: false, mediaAt: Date.now(), mediaSeen: false, noMedia: false, t0: undefined };
  trace = { at: null, states: [], ignoredPlaying: 0, otherVid: undefined, errors: [] };
  stall = null;
  showLoading(false);
  fadeTo(true);
  // BL-27 + BL-29: cam first, music after, for web-only (SSDAI) cams only. A newer cam load cancels the previous cycle's
  // rebuild and fades. A web-only load fades the music out while the blackout comes up and only runs loadVideoById once
  // the music player is destroyed (at most about 2s after this call; no wait when no music is playing). A regular cam
  // leaves a live music player completely alone (no fade, no destroy, no volume change, same as build .37); when the
  // music is already gone (a web-only cam took it) the regular load does not wait and the music is rebuilt soon after
  // the cam is PLAYING; the very first regular cam starts the music at once.
  musicFbResolve("superseded");
  const web = isWebOnlyCam(camById(camId));
  const leaveMusic = !web && !!musicPlayer && !musicOut; // regular cam, live music: hands off
  if (!leaveMusic) {
    musicCycleCancel();
    if (web) musicTeardownStart();
  }
  if (!web && !musicPlayer && !musicOut && !musicEver && !musicHeld) musicScheduleRebuild("cam_playing", 0); // first cam: music at once
  setTimeout(() => {
    if (my !== token) return;
    // Re-read the class at dispatch: a list update during the blackout may have changed the cam's webOnly flag.
    const webNow = isWebOnlyCam(camById(camId));
    if (webNow && !web && musicPlayer && !musicOut) {
      musicCycleCancel();
      musicTeardownStart();
    }
    const go = () => {
      if (my !== token) return;
      pending.loading = true;
      pending.startedAt = Date.now();
      pending.lastPatientAt = pending.startedAt;
      pending.mediaAt = pending.startedAt;
      camMute();
      trace.at = Date.now();
      camCycle = { camId, loadAt: trace.at, playedAt: 0, settleMs: webNow ? MUSIC_SETTLE_MS : MUSIC_REGULAR_SETTLE_MS };
      if (!musicPlayer) musicArmFallback(reason);
      loadCam(camId, pending.start);
      camMute();
    };
    // A regular cam never waits for the music, except for a fade-out a web-only load already started (it must finish).
    if (web || webNow || musicOut) whenMusicGone(go);
    else go();
  }, s.camId ? FADE_MS : 0);
}

/* The wait, as telemetry fields for cam_shown and cam_failed (never throws). */
function loadFields(mine) {
  const t = ownSample(mine.camId, () => camPlayer.getCurrentTime());
  const loadedRaw = ownSample(mine.camId, () => camPlayer.getVideoLoadedFraction());
  const loaded = loadedRaw === undefined ? undefined : Math.min(1, Math.max(0, loadedRaw));
  return {
    load_ms: sinceLoad(),
    cur_time: roundTo(t, 10),
    loaded_frac: roundTo(loaded, 100),
    states: trace ? trace.states.join(",") : undefined,
    ad_suspected: mine && (mine.adSeen || (trace && trace.ignoredPlaying > 0)) ? 1 : 0,
    err5_retried: mine && mine.err5 === 2 ? 1 : 0, // 2 = the reload was actually made
    nudged: 0, // no playVideo while pending any more; the field stays for continuity
    retried: mine && mine.err5 === 2 ? 1 : 0, // the only reload is the error 5 one (same as err5_retried)
  };
}

function commitPending() {
  const cam = camById(pending.camId);
  if (!cam) { // left the list while loading
    pending = null;
    return;
  }
  const loadDiag = { ...loadFields(pending), ignored_playing: trace ? intOr(trace.ignoredPlaying, 0) : undefined };
  s.camId = cam.id;
  if (pending.musicRetried) musicFbResolve("recovered");
  const loadedStart = pending.start || 0;
  pending = null;
  stall = null;
  musicOnCamPlaying();
  nextSwapAt = Date.now() + s.interval * 1000;
  if (s.paused) {
    // Changed cam while paused: show its first frame, then hold it (no autoplay).
    pausedRemaining = s.interval * 1000;
    camMute();
    quietly(() => camPlayer.pauseVideo());
  }
  const row = recRow(cam.id);
  if (row && !row.durationMin && !s.paused) {
    // No duration in the sheet: it started at 0; now the player knows the length, jump to a random offset in the window.
    const d = quietly(() => camPlayer.getDuration());
    const at = typeof d === "number" && d > 0 ? startSeconds(d / 60) : 0;
    if (at > 0) quietly(() => camPlayer.seekTo(at, true));
  } else if (row && !row.durationMin && s.paused) deferredSeekId = cam.id; // loaded while paused: seek on resume
  else {
    deferredSeekId = null;
    if (row && loadedStart > 0) {
      // The sheet's duration_min can be overstated: when the real length says the start is outside the window, re-pick one.
      if (!clampStart(cam.id, loadedStart)) {
        clampRecheck = { id: cam.id, start: loadedStart }; // duration not known yet: retry by poll and on a state change
        pollClamp(CLAMP_POLLS);
      }
    }
  }
  setCaption(cam);
  showLowerThird();
  keepFocus();
  fadeTo(false);
  if (!s.paused) setPauseCover(false);
  hideSplash();
  note("rotate", { camId: cam.id, reason: rotateReason });
  camShown(cam.id, shownReason, loadDiag);
  // Time to first frame: the first cam after load that is not the random start cam (TV clock).
  if (!firstFrameSent && rotateReason !== "start") {
    firstFrameSent = true;
    capture("receiver_first_frame", { ms_since_load: msSinceLoad(), cam_id: cam.id });
  }
  renderStrip();
  broadcast();
}

/* why: "error", "load timeout", "stalled" or "no_media_fast_fail". The fast fail goes straight to the next cam: no
   "window closed" message (the Loading card stays up when it already was, else the black field or the splash). */
function failCam(camId, why) {
  note("camError", { camId, why });
  const fast = why === "no_media_fast_fail";
  const mine = pending && pending.camId === camId ? pending : null;
  const recovery = mine && mine.loading ? quietly(() => loadFields(mine)) : { nudged: 0, retried: 0 };
  const isLoadWait = why === "load timeout" || fast;
  if (isLoadWait && mine && musicSafetyNet(mine, why)) return; // BL-29: regular cam stalled next to live music: one retry
  if (mine && mine.musicRetried) musicFbResolve("failed");
  const scope = isLoadWait && pending && pending.camId === camId ? "load" : "snapshot";
  const diag = isLoadWait || why === "stalled" ? quietly(() => camDiag(camId, scope)) : undefined;
  if (diag) {
    try {
      note("camDiag", { camId, why, ...diag });
    } catch {
      // diagnostics never block the skip
    }
  }
  if (!s.failed.has(camId)) {
    try {
      capture("cam_failed", { ...diag, ...recovery, cam_id: camId, why: /^error/.test(why) ? "error" : String(why).replace(/\s+/g, "_") });
    } catch {
      // diagnostics never block the skip
    }
  }
  s.failed.add(camId);
  const from = pending && pending.camId === camId ? rotateOrigin : "skip";
  pending = null;
  stall = null;
  const next = pick(camId, 1, true);
  const cardWasUp = !!(mine && mine.cardShown);
  showLoading(false);
  if (fast && next) showUnavailable(false);
  else showUnavailable(true, next ? UNAVAILABLE_TEXT : ALL_UNAVAILABLE_TEXT);
  if (next) {
    beginLoad(next, "skip", from);
    if (fast && cardWasUp && pending && pending.camId === next) {
      // Keep the calm Loading card on screen through the swap instead of flashing back to black.
      pending.cardShown = true;
      showLoading(true);
    }
  } else {
    // Every default cam failed: black screen, forget the failures and try again in a minute.
    note("allFailed");
    capture("cams_all_failed", { mode: "cast" });
    s.failed.clear();
    token++;
    awaitingRetry = true;
    fadeTo(true);
    retryTimer = setTimeout(() => loadNextCastable("retry", s.camId), RETRY_ALL_FAILED_MS);
    musicNoCamLoading();
  }
  broadcast();
}

function onCamState(e) {
  const code = e.data;
  if (code === YS.PLAYING || code === YS.BUFFERING) camMute();
  if (code === YS.PLAYING && !s.paused) setPauseCover(false);
  if (clampRecheck && code === YS.PLAYING && !pending && reportedVid() === s.camId) {
    if (clampRecheck.id !== s.camId) clampRecheck = null;
    else if (clampStart(clampRecheck.id, clampRecheck.start)) clampRecheck = null;
  }
  // BL-32: Whole picture has no crop to hide YouTube's title and end cards, so any settled non-playing state seen outside
  // a pending load (ENDED, PAUSED, CUED, UNSTARTED; never BUFFERING) is covered with the night field until the cam is
  // PLAYING again (lifted above, unless the user paused) or the next cam commits (commitPending lifts it). Fill screen is unchanged.
  if (s.camView === "whole" && !pending && (code === YS.ENDED || code === YS.PAUSED || code === YS.CUED || code === YS.UNSTARTED)) setPauseCover(true);
  if (code === YS.ENDED && !pending && !s.paused && s.camId && recRow(s.camId) && recActive() && reportedVid() === s.camId) {
    // A recording ended: another random one (never the same twice in a row); pinned replays this one from a new offset.
    const next = s.pinned ? s.camId : pick(s.camId, 1, true);
    if (next) beginLoad(next, s.pinned ? "retry" : "rotate");
    return;
  }
  if (!(pending && pending.loading)) return;
  // Which video is this callback about? Only the player's reported id says. A blank id, or the id of the cam being
  // replaced, is the previous slot's evidence: it is not traced, not an ad, and never commits the new cam.
  const vid = reportedVid();
  if (vid !== pending.camId && (!vid || vid === pending.prevId)) return;
  if (trace && trace.states.length < 24) trace.states.push(intOr(code, "?") + "@" + sinceLoad());
  if (vid === pending.camId) {
    if (code !== YS.PLAYING) pending.fresh = true;
    else if (pending.fresh) commitPending();
  } else if (code === YS.PLAYING && trace) {
    trace.ignoredPlaying++;
    trace.otherVid = vidOr(vid);
    pending.adSeen = true;
    pending.mediaSeen = true; // an ad seen between watchdog ticks still counts: no no-media fast fail
  }
}

function onCamError(e) {
  // 2, 5, 100, 101, 150, 153 and anything else: the cam cannot play, skip it.
  // Ignore late errors while waiting out the all-failed backoff.
  if (awaitingRetry) return;
  const camId = pending ? pending.camId : s.camId;
  // Only fail the cam the player actually reports, so a late error from a replaced video is ignored.
  const reported = quietly(() => camPlayer.getVideoData().video_id);
  const code = errCode(quietly(() => e.data));
  if (reported && camId && reported !== camId) {
    // Not captured as player_error: keep it for the load diagnostics.
    if (pending && pending.loading && trace && trace.errors.length < 8) trace.errors.push(code);
    return;
  }
  // A pending cam whose load has not been issued yet (the fade), or one issued under 1.5s ago while the player still
  // reports no id, cannot own this error: it is the replaced cam's, arriving late. Never fails or retries the new cam.
  if (pending && (!pending.loading || (!reported && trace && trace.at !== null && Date.now() - trace.at < LATE_ERROR_MS))) {
    if (pending.loading && trace && trace.errors.length < 8) trace.errors.push(code);
    return;
  }
  if (camId) {
    try {
      capture("player_error", { player: "cam", cam_id: camId, code, mode: "cast" });
    } catch {
      // telemetry never blocks the skip
    }
    // Error 5 (HTML5 player error) while this cam loads: reload the same id once after a short delay. A second error 5
    // fails the cam (err5 only ever goes 0 -> 1 -> 2, so it cannot loop). 2, 100, 101, 150, 153 and the rest fail at once.
    if (code === "5" && pending && pending.loading && pending.camId === camId) {
      if (pending.err5 === 0) {
        const mine = pending;
        mine.err5 = 1;
        note("err5Retry", { camId, ms: sinceLoad() });
        setTimeout(() => {
          if (pending !== mine || mine.err5 !== 1) return;
          // BL-27: a music player the fallback rebuilt while this cam was still pending goes first (fade out, destroy),
          // so the reload never runs next to a live music player. err5 stays 1 meanwhile (the watchdog keeps waiting).
          const reload = () => {
            if (pending !== mine || mine.err5 !== 1) return;
            mine.err5 = 2;
            // The reload is a fresh attempt: it gets its own CAM_NO_MEDIA_MS no-media clock (the 60s cap still counts
            // from the first load). mediaSeen stays: a stream that already showed media keeps the patient ceiling.
            mine.mediaAt = Date.now();
            mine.noMedia = false;
            mine.t0 = undefined;
            camMute();
            if (!musicPlayer) musicArmFallback("retry");
            loadCam(camId, mine.start);
            camMute();
          };
          // BL-29: a regular cam's reload leaves the music alone; only a web-only cam waits for the music to be gone.
          if (isWebOnlyCam(camById(camId))) whenMusicGone(reload);
          else reload();
        }, ERR5_RETRY_MS);
        return;
      }
      if (pending.err5 === 1) return; // a repeat while the reload is waiting
    }
    failCam(camId, "error");
  }
}

/* A pending load that is stuck rather than broken: the player is UNSTARTED or BUFFERING on this cam's own video id
   (or reports none). Seen on the TV for some live cams that never leave BUFFERING or UNSTARTED until poked.
   PLAYING for another id (an ad) and other states do not qualify. An error for this cam's own id fails the cam at
   once in onCamError, so it never gets here; trace.errors only holds errors for OTHER ids (a late error from the
   previous cam) and must not veto the retry. */
function pendingStalled() {
  const st = quietly(() => camPlayer.getPlayerState());
  if (st !== YS.UNSTARTED && st !== YS.BUFFERING) return false;
  const vid = reportedVid();
  if (vid && vid !== pending.camId && vid !== pending.prevId) return false; // another video: an ad, not a stuck load
  if (vid === pending.camId) pending.fresh = true; // UNSTARTED or BUFFERING on its own id: the new load has started
  return true;
}

/* An ad (or anything that is not this cam) is playing in the player: it reports another video id while PLAYING or
   BUFFERING. The player is hidden behind the field, so the ad plays unseen and must be waited out. */
function pendingOtherVideo() {
  const st = quietly(() => camPlayer.getPlayerState());
  if (st !== YS.PLAYING && st !== YS.BUFFERING) return false;
  const vid = reportedVid();
  return !!vid && vid !== pending.camId && vid !== pending.prevId; // the replaced cam still showing is not an ad
}

/* Pending load watchdog. No playVideo while pending (it kills the pre-roll ad some live cams start with). A load that
   is UNSTARTED or BUFFERING on its own id, or playing an ad, is waited out for CAM_PATIENT_MS in total, measured from
   the first loadVideoById (the trace clock). A load in any other state (PAUSED, ENDED, CUED, PLAYING on its own id
   is a commit already) for CAM_LOAD_MS in a row is not going to recover and fails at once. No timeout reload: it
   would restart the ad and the buffering; the only reload is the single error 5 one in onCamError. */
/* Sample whether the pending cam shows any media (only called while it is UNSTARTED or BUFFERING on its own id).
   Loaded fraction above 0, or current time moving past its first sample, marks mediaSeen for the rest of the load.
   noMedia is true only when the player positively reports a loaded fraction of exactly 0 AND a current time that has
   been sampled at least twice without moving: a player without either call (or one that throws) never fast-fails, it
   keeps the 60s ceiling. */
function sampleMedia(mine) {
  // Not this cam's own video yet (blank id, the replaced cam, or a same-id reload that has not restarted): the
  // playhead and loaded fraction are the previous video's, so they are neither a baseline nor evidence of media.
  if (!mine.fresh || reportedVid() !== mine.camId) {
    mine.noMedia = false;
    return;
  }
  if (mine.idAt === undefined) {
    // The player reports this cam's own id for the first time: its no-media clock starts now, not at loadVideoById.
    mine.idAt = Date.now();
    mine.mediaAt = mine.idAt;
  }
  const loaded = fin(quietly(() => camPlayer.getVideoLoadedFraction()));
  const t = fin(quietly(() => camPlayer.getCurrentTime()));
  let timeFrozen = false;
  if (t !== undefined) {
    if (mine.t0 === undefined) mine.t0 = t;
    else if (t > mine.t0 + 0.05) mine.mediaSeen = true;
    else timeFrozen = true;
  }
  if (loaded !== undefined && loaded > 0) mine.mediaSeen = true;
  mine.noMedia = loaded === 0 && timeFrozen;
}

function pendingTick(now) {
  if (!pending.loading) return;
  const age = now - pending.startedAt;
  const ad = pendingOtherVideo();
  if (ad) pending.adSeen = true;
  if (ad || pending.adSeen) pending.mediaSeen = true; // an ad is media: wait it out under the patient ceiling
  // The player may have reported PLAYING before it reported the new id (that callback was ignored) and then stay
  // PLAYING: commit from the watchdog once it shows the cam's own id playing. A same-id reload needs fresh evidence or
  // 2s since the load, so the old playback's state cannot commit it.
  if (quietly(() => camPlayer.getPlayerState()) === YS.PLAYING && reportedVid() === pending.camId && (pending.fresh || (trace && trace.at !== null && now - trace.at > 2000))) {
    commitPending();
    return;
  }
  const stalled = !ad && pendingStalled();
  if (stalled) sampleMedia(pending);
  // A scheduled error 5 reload has priority over the state cutoff (it must get to run); the total cap still applies.
  if (ad || pending.err5 === 1 || stalled) pending.lastPatientAt = now;
  // Nothing at all after CAM_NO_MEDIA_MS (never while an error 5 reload waits): fail fast, next cam at once.
  if (stalled && !pending.mediaSeen && pending.noMedia && pending.err5 !== 1 && now - pending.mediaAt >= CAM_NO_MEDIA_MS) {
    failCam(pending.camId, "no_media_fast_fail");
    return;
  }
  if (age > CAM_PATIENT_MS || now - pending.lastPatientAt > Math.min(CAM_LOAD_MS, CAM_PATIENT_MS)) {
    failCam(pending.camId, "load timeout");
    return;
  }
  if (!pending.cardShown && age >= LOADING_CARD_MS && splashDone) {
    pending.cardShown = true;
    showUnavailable(false);
    showLoading(true);
  }
}

function camTick() {
  if (!camReady || awaitingRetry) return;
  const now = Date.now();
  lostTick(now);
  if (pending) {
    pendingTick(now);
    return;
  }
  if (!s.camId) return;
  if (s.paused) return; // paused: no stall watchdog and no rotation
  const live = quietly(() => camPlayer.getPlayerState());
  if (live === YS.PLAYING) {
    stall = null;
  } else if (live != null) {
    if (!stall) stall = { at: now, nudged: false };
    if (!stall.nudged && now - stall.at > STALL_NUDGE_MS) {
      stall = { at: now, nudged: true };
      note("stall", { camId: s.camId, action: "nudge" });
      camPlay();
    } else if (stall.nudged && now - stall.at > STALL_SKIP_MS) {
      note("stall", { camId: s.camId, action: "skip" });
      failCam(s.camId, "stalled");
    }
    return;
  }
  if (!s.pinned && !recActive() && now >= nextSwapAt) { // recordings advance when they end, not on the timer
    const next = pick(s.camId, 1, true);
    if (next && next !== s.camId) beginLoad(next);
    else nextSwapAt = now + s.interval * 1000;
  }
}

function createCamPlayer() {
  if (camPlayer) return; // never a second cam player
  camPlayer = new window.YT.Player("cam-player", {
    // SSDAI cams only load from www.youtube.com with no origin playerVar (TV-tested, docs/cast-ssdai.md). The page's
    // Referrer-Policy meta tag (receiver.html) supplies the referrer the embed needs. Exactly one cam player exists.
    host: "https://www.youtube.com",
    width: "100%",
    height: "100%",
    playerVars: { autoplay: 1, mute: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1 },
    events: {
      onReady: () => {
        camReady = true;
        keepFocus();
        camMute();
        const list = pool();
        const wanted = wantedCam && castableById(wantedCam) && wantedFitsMode(wantedCam) ? wantedCam : null;
        const first = wanted || (recActive() ? weightedOther(list) : (list[Math.floor(Math.random() * list.length)] || {}).id);
        if (first) beginLoad(first, wanted ? "cam" : "start");
        else idleNoCastable();
      },
      onStateChange: onCamState,
      onError: onCamError,
    },
  });
}

/* ---------------------------------------------------------------- music */

/* BL-27: cam first, music after. On the TV (TV-tested, docs/cast-music-handoff.md) any live music YT.Player at the
   moment a server-stitched (SSDAI) cam loads makes that cam stall, even when the music is paused, muted or tiny; a
   FRESH music player created after the cam reached PLAYING coexists with it. The receiver cannot tell SSDAI cams from
   other cams (the sheet's "web-only" value is informational and parseCastable folds it into castable), so the handoff
   applies to EVERY cam load. Cost: a gap of several seconds of music per rotation, softened by a fade out and in.
   Per cam load (beginLoad): fade the mix out (setVolume ramp), save mix, position, then destroy the player BEFORE
   camPlayer.loadVideoById; once the cam is PLAYING (+ MUSIC_SETTLE_MS), or MUSIC_FALLBACK_MS after the cam load when it
   never plays, create a fresh player at the saved position and fade it in. The first cam at start follows the same
   order (the music player does not exist before it). While the player is gone (the gap) the state s and the phone
   keep working: commands update s and take effect on the rebuilt player. */
const MUSIC_SETTLE_MS = 2000; // cam PLAYING this long before the fresh music player is created
const MUSIC_REGULAR_SETTLE_MS = 500; // BL-29: after a regular cam, the music comes back this soon (nothing to protect)
const MUSIC_FALLBACK_MS = 10000; // cam load issued this long ago and still not PLAYING: rebuild the music anyway
const MUSIC_FADE_OUT_MS = 1700; // ramp down before destroy, in step with the 400ms blackout and the cam swap
const MUSIC_FADE_IN_MS = 2500; // ramp up on the rebuilt player
const MUSIC_FADE_STEP_MS = 125;
const MUSIC_PLAY_WAIT_MS = 8000; // a fresh player not PLAYING after this long: destroy it and try once more
const MUSIC_LOST_WATCH_MS = 60000; // cam_lost_after_music looks at the cam this long after a rebuild
const MUSIC_LOST_DEAD_MS = 6000; // cam not PLAYING, or its playhead frozen, this long = lost

let musicPlayer = null;
let musicReady = false;
let musicErrors = 0;
let musicRetryTimer = 0;
let musicHeld = null; // { mixId, pos, valid } saved when the teardown starts; valid = the mix was not changed since
let musicPlan = null; // the attempt in flight: { pos, played, errored, fadeIn, attempt, reason }
let musicOut = null; // fade-out in progress: { timer, waiters }
let musicInTimer = 0; // fade-in ramp
let musicSettleTimer = 0;
let musicFallbackTimer = 0;
let musicWatchTimer = 0; // the fresh player must reach PLAYING
let musicChainAt = 0; // fallback deadline shared by a chain of failed cams (skip), so music is not left dead
let musicGapAt = Date.now();
let musicEver = false; // a music player was created at least once
const musicStats = { rebuilds: 0, lastGapMs: 0 };
let camCycle = null; // { camId, loadAt, playedAt } of the cam load in flight or on screen
let lostWatch = null; // cam_lost_after_music
let musicDown = false; // every mix failed (the retry wait is running), or this cam goes on without music

/* The lower third says "Now playing" only once the player on hand has confirmed this mix. playingMixId alone is not
   enough: it stays set while the player is rebuilt for a cam load, when nothing is audible. */
function showMixTitle() {
  const mix = mixById(s.mixId);
  $("music-title").textContent = mix ? mix.en : "";
  const confirmed = playingMixId === s.mixId && !!musicPlan && musicPlan.confirmed;
  let line = "";
  if (mix) {
    if (s.paused) line = `Music paused: ${mix.en}`;
    else if (s.muted || s.volume === 0) line = `Music muted: ${mix.en}`;
    else if (musicDown) line = "Music unavailable";
    else line = `${confirmed ? "Now playing" : "Opening"}: ${mix.en}`;
  }
  $("cap-music").textContent = line;
}

function playMix(id) {
  if (!mixById(id)) return;
  clearTimeout(musicRetryTimer); // a newer selection supersedes any pending all-failed retry
  s.mixId = id;
  if (playingMixId !== id) playingMixId = null;
  musicDown = false;
  if (musicPlan) musicPlan.confirmed = false; // until this load reaches PLAYING
  showMixTitle();
  mixStart = { mixId: id, userChoice: mixChoice };
  mixChoice = false;
  if (musicReady) {
    if (musicPlan) musicPlan.pos = 0; // a retry of this player starts the new mix at its beginning, not the old offset
    cancelFadeIn();
    applyAudio();
    // Every mix starts at its beginning, never partway (a pick from the phone, shuffle, or the next in order).
    quietly(() => musicPlayer.loadVideoById({ videoId: id, startSeconds: 0 }));
  } else {
    // In the gap (or before the fresh player is ready): the rebuilt player starts this mix at its beginning.
    if (musicHeld) musicHeld.valid = false;
    if (musicPlan) musicPlan.pos = 0;
  }
  broadcast();
}

/** Shuffle: a random mix, never the current one twice in a row. Off: the next one in sheet order. */
function nextMix() {
  const mixes = mixList();
  if (s.shuffle && mixes.length > 1) return playMix(weightedOther(mixes, s.mixId));
  const i = mixes.findIndex((m) => m.id === s.mixId);
  playMix(mixes[(i + 1) % mixes.length].id);
}

function onMusicState(e) {
  if (e.data === YS.PLAYING) {
    // A late PLAYING of an earlier pick must not confirm the newer one: the player's own video id decides.
    const vid = quietly(() => musicPlayer.getVideoData().video_id);
    if (vid !== s.mixId) return; // no id, or another one: not a confirmation
    if (playingMixId !== s.mixId) {
      playingMixId = s.mixId;
      broadcast();
    }
    if (musicPlan) musicPlan.confirmed = true;
    musicDown = false;
    showMixTitle();
    musicErrors = 0;
    clearTimeout(musicRetryTimer);
    // mix_started fires once per mix selection (mixStart), never again for a rebuild of the same mix.
    if (mixStart && mixStart.mixId === s.mixId) {
      capture("mix_started", { mix_id: s.mixId, shuffle: s.shuffle, user_choice: mixStart.userChoice, mode: "cast" });
      mixStart = null;
    }
  }
  if (e.data === YS.ENDED) {
    note("mixEnded", { mixId: s.mixId });
    nextMix();
  }
}

function onMusicError(e) {
  note("mixError", { mixId: s.mixId, code: e.data });
  capture("player_error", { player: "music", mix_id: s.mixId, code: e.data, mode: "cast" });
  playingMixId = null; // it is not playing
  showMixTitle();
  if (s.paused) return broadcast(); // paused: Play restarts the mix
  musicErrors++;
  if (musicErrors >= mixList().length) {
    // Every mix failed in a row: wait a minute before trying again.
    musicErrors = 0;
    clearTimeout(musicRetryTimer);
    musicRetryTimer = setTimeout(nextMix, RETRY_ALL_FAILED_MS);
    musicDown = true;
    showMixTitle();
    broadcast();
    return;
  }
  nextMix();
}

/* The placeholder div is consumed by YT.Player (and removed again by destroy), so a fresh player needs a fresh div. */
function ensureMusicHost() {
  if ($("music-player")) return;
  const frame = $("music-frame");
  if (!frame) return;
  const el = document.createElement("div");
  el.id = "music-player";
  frame.append(el);
}

/** Playhead of a player that is playing s.mixId (floor, clamped inside the video), else 0. */
function readMusicPos(me) {
  const vid = quietly(() => me.getVideoData().video_id);
  const st = quietly(() => me.getPlayerState());
  const t = quietly(() => me.getCurrentTime());
  if (vid !== s.mixId || st === YS.UNSTARTED || !Number.isFinite(t) || t <= 0) return 0;
  const d = quietly(() => me.getDuration());
  const max = Number.isFinite(d) && d > 0 ? Math.max(0, d - 5) : Infinity;
  return Math.max(0, Math.floor(Math.min(t, max)));
}

function cancelFadeIn() {
  clearInterval(musicInTimer);
  musicInTimer = 0;
  if (musicPlan) musicPlan.fadeIn = false;
}

/** Ramp the fresh player from 0 to the current s.volume. A phone volume or mute change, a pause, a mix change or a
 *  newer cam load cancels it (the change applies directly). Ends exactly at s.volume. */
function startFadeIn() {
  cancelFadeIn();
  const me = musicPlayer;
  if (!me || !musicReady) return;
  if (s.paused || s.muted || s.volume <= 0) return applyAudio();
  const target = s.volume;
  const steps = Math.max(1, Math.round(MUSIC_FADE_IN_MS / MUSIC_FADE_STEP_MS));
  let i = 0;
  musicInTimer = setInterval(() => {
    if (musicPlayer !== me || s.volume !== target || s.muted || s.paused) return cancelFadeIn();
    i++;
    if (i >= steps) {
      cancelFadeIn();
      applyAudio();
    } else quietly(() => me.setVolume(Math.round((target * i) / steps)));
  }, MUSIC_FADE_STEP_MS);
}

function clearMusicTimers() {
  clearTimeout(musicSettleTimer);
  clearTimeout(musicFallbackTimer);
  clearTimeout(musicWatchTimer);
  musicSettleTimer = musicFallbackTimer = musicWatchTimer = 0;
}

/** Destroy the music player now (no ramp). hold: this is a teardown for a cam load (save the position, start the gap);
 *  false: a failed fresh attempt being replaced. Runs whoever waits for the player to be gone. */
function musicDestroy(hold = true) {
  const me = musicPlayer;
  if (!me) return;
  const waiters = musicOut ? musicOut.waiters : [];
  if (musicOut) clearInterval(musicOut.timer);
  musicOut = null;
  cancelFadeIn();
  clearTimeout(musicWatchTimer);
  if (hold && musicHeld && musicHeld.valid && !musicHeld.fixed) musicHeld.pos = readMusicPos(me);
  musicPlayer = null; // first: callbacks of the old player are ignored from here on (identity guard)
  musicReady = false;
  musicPlan = null;
  quietly(() => me.destroy());
  const el = $("music-player");
  if (el && el.tagName === "IFRAME") quietly(() => el.remove()); // a destroy that left its iframe behind
  if (hold) musicGapAt = Date.now();
  note("musicDestroyed", { hold });
  for (const f of waiters) quietly(f);
  // Torn down for a load that was dropped meanwhile (pin): nothing else will bring the music back.
  if (hold && !pending) musicScheduleRebuild(awaitingRetry ? "fallback" : "cam_playing", awaitingRetry ? 500 : MUSIC_SETTLE_MS);
}

/** Start taking the music away for a cam load: ramp down when it is audible, destroy at once otherwise. */
function musicTeardownStart() {
  const me = musicPlayer;
  if (!me || musicOut) return;
  clearTimeout(musicSettleTimer);
  clearTimeout(musicFallbackTimer);
  clearTimeout(musicWatchTimer);
  const vol = quietly(() => me.getVolume());
  const audible = musicReady && quietly(() => me.getPlayerState()) === YS.PLAYING && !s.paused && !s.muted && s.volume > 0 && Number.isFinite(vol) && vol > 0;
  cancelFadeIn();
  // A replacement that never played has no playhead worth reading: keep the position it was created with (a mix
  // change since then already zeroed it).
  const fixed = !!musicPlan && !musicPlan.played;
  musicHeld = { mixId: s.mixId, pos: fixed ? musicPlan.pos : 0, valid: true, fixed };
  musicReady = false; // the gap starts now: commands only update s, the rebuilt player applies them
  musicPlan = null;
  showMixTitle();
  if (!audible) return musicDestroy(true);
  const steps = Math.max(1, Math.round(MUSIC_FADE_OUT_MS / MUSIC_FADE_STEP_MS));
  let i = 0;
  const out = { timer: 0, waiters: [] };
  out.timer = setInterval(() => {
    if (musicPlayer !== me || musicOut !== out) return clearInterval(out.timer);
    i++;
    quietly(() => me.setVolume(i >= steps ? 0 : Math.round((vol * (steps - i)) / steps)));
    if (i >= steps) musicDestroy(true);
  }, MUSIC_FADE_STEP_MS);
  musicOut = out;
}

/** cb runs once no music player exists (at once when none does). */
function whenMusicGone(cb) {
  if (!musicPlayer) return cb();
  musicTeardownStart();
  if (!musicPlayer) return cb();
  if (musicOut) musicOut.waiters.push(cb);
}

function musicScheduleRebuild(reason, ms) {
  clearTimeout(musicSettleTimer);
  musicSettleTimer = setTimeout(() => musicRebuild(reason), ms);
}

/** One cam load is starting: drop the previous cycle's rebuild timers and fades (the player teardown continues). */
function musicCycleCancel() {
  clearMusicTimers();
  cancelFadeIn();
  lostWatch = null;
}

function captureRebuild(reason, plan) {
  const cam = camCycle;
  capture("music_rebuild", {
    reason,
    gap_ms: Math.max(0, Date.now() - musicGapAt),
    resumed_s: Math.round(plan.pos),
    mix_id: s.mixId,
    cam_id: cam ? cam.camId : undefined,
    cam_ms: cam && cam.playedAt ? cam.playedAt - cam.loadAt : null,
    mode: "cast",
  });
}

/** Create the fresh music player (once per cam load, plus one retry). */
function musicRebuild(reason) {
  if (musicPlayer || musicOut || !window.YT || !window.YT.Player) {
    clearTimeout(musicSettleTimer); // stale timers of an earlier cycle; a live player keeps its own watch timer
    clearTimeout(musicFallbackTimer);
    return;
  }
  clearMusicTimers();
  musicChainAt = 0;
  const held = musicHeld;
  musicHeld = null;
  const pos = held && held.valid && held.mixId === s.mixId ? Math.max(0, Math.floor(held.pos)) : 0;
  const first = !musicEver; // the very first music player of this receiver
  const why = reason === "cam_playing" && first ? "start" : reason;
  musicEver = true;
  musicStats.rebuilds++;
  musicStats.lastGapMs = Math.max(0, Date.now() - musicGapAt);
  const plan = { pos, played: false, errored: false, fadeIn: false, attempt: 1, reason: why, first };
  captureRebuild(why, plan);
  renderStrip();
  createMusicPlayer(plan);
  startLostWatch();
}

/** The player is fading out for a cam load and the phone has picked another mix since: its callbacks (a late ENDED or
 *  PLAYING) are about the old selection and must not advance or consume the new one. */
const outgoingChanged = () => !!musicOut && !!musicHeld && musicHeld.mixId !== s.mixId;

function createMusicPlayer(plan) {
  ensureMusicHost();
  let me = null;
  const mine = () => !!me && musicPlayer === me;
  musicPlan = plan;
  musicReady = false;
  musicDown = false; // a fresh attempt
  showMixTitle();
  try {
    me = new window.YT.Player("music-player", {
      host: "https://www.youtube-nocookie.com",
      width: 356,
      height: 200,
      playerVars: { autoplay: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1, origin: location.origin },
      events: {
        onReady: () => {
          if (!mine()) return;
          musicReady = true;
          keepFocus();
          onMusicReady(plan);
        },
        onStateChange: (e) => {
          if (!mine() || outgoingChanged()) return; // a destroyed or replaced player never touches the state
          if (e.data === YS.PLAYING) {
            plan.played = true;
            if (plan.fadeIn) {
              plan.fadeIn = false;
              startFadeIn();
            }
          }
          onMusicState(e);
        },
        onError: (e) => {
          if (!mine() || outgoingChanged()) return;
          plan.errored = true;
          onMusicError(e);
        },
      },
    });
  } catch {
    me = null;
  }
  musicPlayer = me;
  clearTimeout(musicWatchTimer);
  musicWatchTimer = setTimeout(() => musicAttemptCheck(plan, me), MUSIC_PLAY_WAIT_MS);
  if (!me) musicAttemptCheck(plan, me);
}

/** Ready: silent first (volume 0 before any load), then the saved mix at the saved position. */
function onMusicReady(plan) {
  const me = musicPlayer;
  quietly(() => me.setVolume(0));
  if (s.muted || s.volume === 0) quietly(() => me.mute());
  else quietly(() => me.unMute());
  // Only the first player ever counts the mix as started; a rebuild of the same mix never re-arms mix_started.
  if (plan.first && !mixStart) mixStart = { mixId: s.mixId, userChoice: false };
  const video = { videoId: s.mixId, startSeconds: plan.pos };
  if (s.paused) {
    // Paused feed: cue at the position and stay paused (no autoplay); the volume is set for the later resume.
    applyAudio();
    quietly(() => me.cueVideoById(video));
    return;
  }
  quietly(() => me.loadVideoById(video));
  if (s.muted || s.volume === 0) applyAudio();
  else plan.fadeIn = true; // the ramp starts at the first PLAYING and ends at s.volume
}

/** The fresh player did not reach PLAYING: destroy it and retry once, then continue without music for this cam. */
function musicAttemptCheck(plan, me) {
  if (me && musicPlayer !== me) return;
  if (me && (plan.played || plan.errored || (s.paused && musicReady))) return; // working, handled by the error logic, or cued on purpose
  musicDestroy(false);
  const cam = camCycle;
  if (plan.attempt < 2 && window.YT && window.YT.Player) {
    const next = { pos: plan.pos, played: false, errored: false, fadeIn: false, attempt: 2, reason: "retry", first: plan.first };
    captureRebuild("retry", next);
    note("musicRetry", { mixId: s.mixId });
    createMusicPlayer(next);
    return;
  }
  capture("music_rebuild_failed", { cam_id: cam ? cam.camId : undefined, mix_id: s.mixId, attempts: plan.attempt, mode: "cast" });
  note("musicRebuildFailed", { mixId: s.mixId });
  musicPlan = null;
  playingMixId = null;
  musicDown = true;
  showMixTitle();
  broadcast();
  renderStrip();
}

/** The cam reached PLAYING: its music follows after the settle time. */
function musicOnCamPlaying() {
  if (camCycle) camCycle.playedAt = Date.now();
  clearTimeout(musicFallbackTimer);
  musicChainAt = 0;
  if (!musicPlayer && !musicOut) musicScheduleRebuild("cam_playing", camCycle && camCycle.settleMs !== undefined ? camCycle.settleMs : MUSIC_SETTLE_MS);
}

/** The cam load was issued: if it never reaches PLAYING the music comes back MUSIC_FALLBACK_MS later. A chain of
 *  skipped (failed) cams shares one deadline, so the music is not held back for as long as cams keep failing. */
function musicArmFallback(reason) {
  const now = Date.now();
  if (!(reason === "skip" && musicChainAt)) musicChainAt = now + MUSIC_FALLBACK_MS;
  clearTimeout(musicFallbackTimer);
  musicFallbackTimer = setTimeout(() => musicRebuild("fallback"), Math.max(0, musicChainAt - now));
}

/* BL-29 safety net (Kent's P3 idea): a REGULAR cam whose load stalls (failCam: "load timeout" or "no_media_fast_fail")
   while a music player is alive falls back to the web-only path for that cam: fade out and destroy the music, load the
   same cam once more, and let the normal rebuild (after PLAYING, or the 10s fallback) bring the music back. Once per cam
   load (pending.musicRetried); a web-only cam never uses it (its teardown already ran). A second stall goes through the
   normal failCam skip, and the music still returns (fallback timer, next cam PLAYING, or the all-failed 0.5s rebuild).
   One music_fallback event per fallback, sent when it resolves (outcome recovered, failed or superseded). */
let musicFb = null; // { camId, why } until the event is sent

function musicFbResolve(outcome) {
  const fb = musicFb;
  if (!fb) return;
  musicFb = null;
  note("musicFallbackResult", { camId: fb.camId, outcome });
  capture("music_fallback", { cam_id: fb.camId, why: fb.why, outcome, mode: "cast" });
}

function musicSafetyNet(mine, why) {
  if (mine.musicRetried || !mine.loading || !musicPlayer || mine.err5 === 1) return false; // err5 === 1: its reload is queued
  if (isWebOnlyCam(camById(mine.camId))) return false;
  const my = token;
  mine.musicRetried = true;
  mine.loading = false; // the watchdog and the state handler stand down while the music fades out
  musicFb = { camId: mine.camId, why: String(why).replace(/\s+/g, "_") };
  note("musicFallback", { camId: mine.camId, why });
  musicCycleCancel();
  musicTeardownStart();
  whenMusicGone(() => {
    if (pending !== mine || my !== token) return;
    const now = Date.now();
    mine.loading = true;
    mine.startedAt = mine.lastPatientAt = mine.mediaAt = now;
    mine.fresh = false; // a stale PLAYING from before the retry must not commit it
    mine.prevId = mine.camId;
    mine.idAt = undefined;
    mine.t0 = undefined;
    mine.noMedia = false;
    mine.mediaSeen = false;
    trace = { at: now, states: [], ignoredPlaying: 0, otherVid: undefined, errors: [] };
    camCycle = { camId: mine.camId, loadAt: now, playedAt: 0, settleMs: MUSIC_SETTLE_MS };
    camMute();
    musicArmFallback("retry");
    loadCam(mine.camId, mine.start); // a recording keeps its chosen start offset
    camMute();
  });
  return true;
}

/** No cam is loading and none will (all failed, nothing castable): the music must not stay gone. */
function musicNoCamLoading() {
  if (!musicPlayer && !musicOut) musicScheduleRebuild("fallback", 500);
}

/** cam_lost_after_music: the cam that was PLAYING stops being alive within a minute after a rebuild (once per cam). */
function startLostWatch() {
  lostWatch = camCycle && camCycle.playedAt ? { camId: camCycle.camId, mixId: s.mixId, joinAt: Date.now(), badSince: 0, lastT: undefined, lastMove: Date.now(), moved: false } : null;
}
function lostTick(now) {
  const w = lostWatch;
  if (!w) return;
  if (pending || s.camId !== w.camId || now - w.joinAt > MUSIC_LOST_WATCH_MS) {
    lostWatch = null;
    return;
  }
  if (s.paused) {
    w.badSince = 0;
    w.lastMove = now;
    return;
  }
  const st = quietly(() => camPlayer.getPlayerState());
  const t = fin(quietly(() => camPlayer.getCurrentTime()));
  if (t !== undefined) {
    if (w.lastT !== undefined && Math.abs(t - w.lastT) > 0.05) {
      w.moved = true; // the playhead has been seen moving: only then can "frozen" mean anything
      w.lastMove = now;
    }
    w.lastT = t;
  }
  const frozen = w.moved && now - w.lastMove >= MUSIC_LOST_DEAD_MS;
  if (st === YS.PLAYING) w.badSince = 0;
  else if (!w.badSince) w.badSince = now;
  if (frozen || (w.badSince && now - w.badSince >= MUSIC_LOST_DEAD_MS)) {
    capture("cam_lost_after_music", { cam_id: w.camId, mix_id: w.mixId, ms_after_rebuild: now - w.joinAt, mode: "cast" });
    lostWatch = null;
  }
}

/* ---------------------------------------------------------------- commands */

function setVolume(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return;
  s.volume = Math.min(100, Math.max(0, Math.round(n)));
  if (s.volume > 0) s.muted = false;
  cancelFadeIn(); // a phone volume change wins over a running fade-in
  applyAudio();
  showMixTitle();
  note("volume", { value: s.volume });
}

function applyAudio() {
  if (!musicReady) return; // the gap, or the player is not ready: the rebuilt player applies s when it is
  quietly(() => musicPlayer.setVolume(s.volume));
  if (s.muted || s.volume === 0) quietly(() => musicPlayer.mute());
  else quietly(() => musicPlayer.unMute());
}

function prevMix() {
  const mixes = mixList();
  const i = mixes.findIndex((m) => m.id === s.mixId);
  playMix(mixes[(i - 1 + mixes.length) % mixes.length].id);
}

/* Pause or resume the whole feed: the cam and the music. Pin is separate and untouched.
 * Idempotent: a command for the state the feed is already in (a Cast retry after a lost ack, a
 * second Play) only refreshes the pill. It never reloads the mix, seeks the cam or resets the
 * rotation clock. Returns true only when the state actually changed. */
function setPaused(on, { music = true } = {}) {
  if (!!on === s.paused) {
    showPausedPill(s.paused);
    note("pauseRepeat", { value: s.paused });
    return false;
  }
  const was = s.paused;
  s.paused = !!on;
  pausedSince = s.paused ? Date.now() : 0;
  if (s.paused) {
    clearTimeout(musicRetryTimer); // a paused player must not be restarted by an error retry
    cancelFadeIn(); // a pause cancels a running fade-in; the volume is set so the later resume is not silent
    if (music && musicReady) {
      applyAudio();
      quietly(() => musicPlayer.pauseVideo());
    }
    if (!was) pausedRemaining = Math.max(0, nextSwapAt - Date.now());
    stall = null;
    if (camReady && s.camId && !pending) {
      camMute();
      quietly(() => camPlayer.pauseVideo());
    }
  } else {
    if (music && musicReady) {
      const st = quietly(() => musicPlayer.getPlayerState());
      if (st === YS.PAUSED || st === YS.CUED) quietly(() => musicPlayer.playVideo()); // continue where it stopped
      else if (st !== YS.BUFFERING && st !== YS.PLAYING) playMix(s.mixId); // nothing loaded (or it failed): start the mix again
    }
    if (was) nextSwapAt = Date.now() + pausedRemaining;
    stall = null;
    if (camReady && s.camId && !pending) {
      if (deferredSeekId && deferredSeekId === s.camId) {
        deferredSeekId = null;
        const d = quietly(() => camPlayer.getDuration());
        const at = typeof d === "number" && d > 0 ? startSeconds(d / 60) : 0;
        if (at > 0) quietly(() => camPlayer.seekTo(at, true));
      }
      camToLiveEdge();
    }
  }
  // Cover the cam the moment it pauses; on resume the cover lifts when the cam is PLAYING (see onCamState).
  if (s.paused) setPauseCover(true);
  else if (!camReady || !s.camId || pending || quietly(() => camPlayer.getPlayerState()) === YS.PLAYING) setPauseCover(false);
  if (s.paused) startPauseTimer("pause");
  else cancelPauseTimer("resume");
  showPausedPill(s.paused);
  showMixTitle(); // the lower third says "Music paused" while paused
  renderBar();
  note("pause", { value: s.paused });
  return true;
}

/** Accepts a command object, or JSON text of one (from any sender or namespace type). */
export function parseCommand(raw) {
  let cmd = raw;
  if (typeof cmd === "string") cmd = quietly(() => JSON.parse(cmd));
  if (typeof cmd === "string") cmd = quietly(() => JSON.parse(cmd)); // double-encoded JSON text
  return cmd && typeof cmd === "object" && typeof cmd.type === "string" ? cmd : null;
}

// Commands that set up or change playback. The first one applied marks the receiver configured for the page's life.
const CONFIGURES = new Set(["next", "prev", "pin", "mix", "nextMix", "prevMix", "cam", "cams", "pause", "playMusic", "interval", "volume", "mute"]);

const RESTARTS_PAUSE_TIMER = new Set(["next", "prev", "pin", "mix", "nextMix", "prevMix", "volume", "mute", "cam", "cams", "interval", "shuffle", "keepPaused"]);

function handle(raw, senderId) {
  if (holdBroadcast) return handleCommand(raw, senderId);
  holdBroadcast = true;
  heldBroadcast = false;
  try {
    handleCommand(raw, senderId);
  } finally {
    holdBroadcast = false;
    if (heldBroadcast) {
      heldBroadcast = false;
      broadcast();
    }
  }
}

function handleCommand(raw, senderId) {
  const cmd = parseCommand(raw);
  if (!cmd) return;
  if (cmd.type === "telemetry") {
    // The phone's telemetry setting (docs/telemetry.md section 5). No state change, so no broadcast.
    note("command", { type: "telemetry", on: cmd.on === true });
    receiverTelemetryMessage(cmd, senderId);
    return;
  }
  // BL-35: a phone that timed out waiting for this TV's first state pushes its choices stamped with init. The first
  // command of that batch decides for all of it: a TV already set up skips the whole batch (and replies with its state,
  // which the phone adopts); a fresh TV applies all of it, even after the batch itself has set configured. Only one
  // batch is ever accepted, so another phone's batch interleaved with it is skipped without cutting the accepted one short.
  if (cmd.init) {
    if (!configured && initAccepted === null) initAccepted = cmd.init;
    if (cmd.init !== initAccepted) return broadcast();
  }
  note("command", cmd);
  const quiet = cmd.silent === true; // setup messages sent on connect: no on-TV flash
  // A phone command while paused restarts the pause timeout (setup messages sent on connect do not,
  // so a phone reconnecting during the warning still sees it). Commands that resume cancel it instead.
  const ignoredWebOnly = cmd.type === "cam" && !!camById(cmd.id) && !castableById(cmd.id); // ignored below: no timer restart
  if (s.paused && !ignoredWebOnly && (RESTARTS_PAUSE_TIMER.has(cmd.type) && (!quiet || cmd.type === "cams"))) startPauseTimer(cmd.type);
  // BL-35: Stop ends the picker at once. A pick on the phone during the countdown closes it once applied (below), so the
  // phone hears the new window and the closed picker in one broadcast. Setup messages sent on connect never close it.
  if (picker.open && cmd.type === "stop") closePicker("stop");
  const pickerPick = picker.open && !quiet && PICKER_OVERRIDES.has(cmd.type);
  let ignored = false; // a cam or mix the TV does not know or cannot cast: nothing applied
  switch (cmd.type) {
    case "next":
    case "prev": {
      const dir = cmd.type === "next" ? 1 : -1;
      const target = pick(pending ? pending.camId : s.camId, dir);
      if (target) beginLoad(target, cmd.type);
      if (!quiet) flash(cmd.type === "next" ? "Next cam" : "Previous cam");
      break;
    }
    case "pin": {
      const was = s.pinned;
      s.pinned = !!cmd.value;
      // Pin holds the cam on screen: drop an automatic rotation (or its fallback) still loading. If the player still
      // has the cam (load call not made yet), just lift the fade; otherwise reload it. A cam the list dropped is left.
      // castableById, not camById: a cam the sheet marked web-only while it was on screen is never revealed and held.
      if (s.pinned && pending && rotateOrigin === "rotate" && castableById(s.camId)) {
        if (pending.loading || quietly(() => camPlayer.getVideoData().video_id) !== s.camId) beginLoad(s.camId, "retry");
        else {
          musicFbResolve("superseded");
          token++;
          pending = null;
          fadeTo(false);
          // The dropped rotation had already taken the music away: it comes back after the settle time.
          if (!musicPlayer && !musicOut) musicScheduleRebuild("cam_playing", MUSIC_SETTLE_MS);
        }
      }
      if (!s.pinned) {
        nextSwapAt = Date.now() + s.interval * 1000;
        pausedRemaining = s.interval * 1000;
      }
      if (!quiet && s.pinned && !was) flash("Pinned. Staying on this cam.", PIN_FLASH_MS);
      else if (!quiet) flash(s.pinned ? "Pinned" : "Rotation on");
      break;
    }
    case "mix":
      if (!mixById(cmd.id)) {
        ignored = true;
        break;
      }
      if (s.paused) setPaused(false, { music: false }); // choosing a mix plays the feed again
      mixChoice = !quiet; // the connect-time sync is not a choice
      playMix(cmd.id);
      if (!quiet) flash(`Music: ${(mixById(cmd.id) || {}).en || ""}`);
      break;
    case "nextMix":
    case "prevMix":
      if (s.paused) setPaused(false, { music: false });
      mixChoice = !quiet;
      if (cmd.type === "nextMix") nextMix();
      else prevMix();
      if (!quiet) flash(`Music: ${(mixById(s.mixId) || {}).en || ""}`);
      break;
    case "shuffle":
      // The phone's Shuffle switch (sent on connect, on resume and on every change). Steers only the next mix.
      s.shuffle = cmd.value !== false;
      if (!quiet) flash(s.shuffle ? "Shuffle on" : "Shuffle off");
      break;
    case "interval":
      s.interval = Number(cmd.value) === 30 ? 30 : 60;
      nextSwapAt = Date.now() + s.interval * 1000;
      if (s.paused) pausedRemaining = s.interval * 1000; // resume uses the new period
      if (!quiet) flash(`New cam every ${s.interval}s`);
      break;
    case "volume":
      setVolume(cmd.value);
      if (!quiet) flash(`Volume ${s.volume}`);
      break;
    case "mute":
      s.muted = !!cmd.value;
      cancelFadeIn();
      applyAudio();
      showMixTitle();
      if (!quiet) flash(s.muted ? "Music muted" : `Music on, volume ${s.volume}`);
      break;
    case "pause":
    case "playMusic": {
      // {type:"pause", value:true} pauses; the older {type:"playMusic", value:false} means the same.
      // Both pause or resume the whole feed (cam and music), so phone and TV can never disagree.
      const paused = cmd.type === "pause" ? !!cmd.value : !cmd.value;
      const changed = setPaused(paused);
      if (!quiet && changed && !paused) flash("Playing"); // pausing shows the persistent Paused pill instead
      break;
    }
    case "cams": {
      const ids = Array.isArray(cmd.ids) ? cmd.ids.filter((id) => camById(id)) : [];
      s.poolIds = ids.length ? ids : null;
      if (typeof cmd.skipSleeping === "boolean") s.skipSleeping = cmd.skipSleeping;
      if (typeof cmd.onlyDaytime === "boolean") s.onlyDaytime = cmd.onlyDaytime;
      if (!quiet) flash(`${pool().length} cams in rotation`);
      break;
    }
    case "cam":
      if (!camById(cmd.id) || !!recRow(cmd.id) !== recActive()) {
        ignored = true; // unknown, or a live cam in a recorded mode (or the reverse): ignored
        break;
      }
      if (!castableById(cmd.id)) {
        // Web-only: the TV cannot play it (the phone shows it as Phone only and should not send it). Quietly ignored.
        note("castSkip", { camId: cmd.id, why: "web-only", reason: "phone" });
        castEvent("cam cast-no: ignored");
        ignored = true;
        break;
      }
      s.failed.delete(cmd.id);
      if (cmd.id !== s.camId || pending) beginLoad(cmd.id, "cam");
      if (quiet && pending && pending.camId === cmd.id) shownReason = "start"; // the phone's cam on connect, not a pick
      if (!quiet) flash(camById(cmd.id).title);
      break;
    case "settings":
      // BL-31 / BL-32: the phone's Rotation settings. Each field is optional and checked, so an older or newer phone is safe.
      // No restart of the rotation clock: a web-only cam on screen finishes its slot, the next pick uses the new pool.
      if (typeof cmd.includeWebOnly === "boolean") s.includeWebOnly = cmd.includeWebOnly;
      if (cmd.camView === "whole" || cmd.camView === "fill") setCamView(cmd.camView);
      break;
    case "modes":
      // Modes framework: the phone's video and music mode (on connect, on resume and on every change). Applied live, no reload.
      if (typeof cmd.video === "string") s.videoWant = cmd.video;
      if (typeof cmd.music === "string") s.musicWant = cmd.music;
      applyModes();
      // BL-35: the first cast from a phone where nothing was picked yet: the TV offers its picker over these (remembered)
      // modes, once per page life and only on a TV nobody has set up.
      if (cmd.pickOnTv === true && !modesSeen && !setUpByTap && !picker.used) openPicker();
      modesSeen = true;
      if (!quiet) flash(`${s.videoMode} / ${s.musicMode}`);
      break;
    case "keepPaused":
      // "Keep paused" on the phone: the full timer again, still paused (restarted above). Never resumes.
      break;
    case "stop":
      // The only way to end the receiver: an explicit command from the remote.
      cancelPauseTimer("stop");
      if (!STRIP_FORCED) stripOn = false;
      if (context) stopWithTelemetry("sender_stop", () => quietly(() => context.stop()));
      break;
    case "getState":
      break;
    case "config":
      // The phone fetched the sheet and passes the lists along (works even if the TV cannot reach Google).
      if (applyConfig(cmd, "phone")) {
        capture("list_load", { ok: true, source: listInfo.source, cams: listInfo.cams, mixes: listInfo.mixes });
        afterListChange();
      }
      break;
    case "debug":
      // Toggle the on-TV debug strip from the phone: {on:true|false}, or the older {value:true|false}.
      stripOn = !!("on" in cmd ? cmd.on : cmd.value);
      castEvent(`debug ${stripOn ? "on" : "off"}`);
      renderStrip();
      break;
    default:
      return;
  }
  if (CONFIGURES.has(cmd.type) && !ignored) {
    configured = true;
    if (!quiet) setUpByTap = true;
  }
  if (pickerPick && !ignored) closePicker("phone", false); // the broadcast below carries tvPicker: false
  broadcast();
}

/* ---------------------------------------------------------------- first-cast picker (BL-35) */

// Shown when a phone casts to a fresh TV without having picked anything yet: the windows this TV has content for, the
// remembered one highlighted, and a 5 second countdown. Playback of the remembered modes already runs under it, so the
// end of the countdown just lifts the picker. Every control stays on the phone: a pick there closes it at once.
const PICKER_MS = 5000;
const PICKER_OVERRIDES = new Set(["modes", "cam", "mix", "nextMix", "prevMix", "next", "prev"]);
const PICKER_ART = { live: "live", train: "train", drive: "night", fireplace: "fire" };

function pickerCount() {
  return Math.min(PICKER_MS / 1000, Math.max(1, Math.ceil((picker.endAt - Date.now()) / 1000)));
}

function renderPicker() {
  const root = $("tv-picker");
  if (!root) return;
  const modes = VIDEO_MODES.filter((m) => videoModeAvailable(m.id));
  const music = (MUSIC_MODES.find((m) => m.id === s.musicMode) || {}).label || "";
  const key = modes.map((m) => m.id).join(",") + "|" + s.videoMode + "|" + music;
  const row = $("tv-picker-tiles");
  if (row.dataset.key !== key) {
    row.dataset.key = key;
    row.replaceChildren(
      ...modes.map((m) => {
        const on = m.id === s.videoMode;
        const tile = document.createElement("div");
        tile.className = "tvp-tile" + (on ? " on" : "");
        tile.dataset.value = m.id;
        if (on) tile.setAttribute("aria-current", "true");
        const img = document.createElement("img");
        img.src = `icons/windows/${PICKER_ART[m.id]}.jpg`;
        img.alt = "";
        img.decoding = "async";
        const title = document.createElement("span");
        title.className = "tvp-title";
        title.textContent = m.label;
        tile.append(img, title);
        if (on && music) {
          const sub = document.createElement("span");
          sub.className = "tvp-sub";
          sub.textContent = music;
          tile.append(sub);
        }
        return tile;
      }),
    );
  }
  const count = String(pickerCount());
  const num = $("tv-picker-count");
  if (num.textContent !== count) num.textContent = count;
}

function openPicker() {
  const root = $("tv-picker");
  if (!root) return;
  closeBar(); // WS-16: the TV remote's playback bar never sits under the picker
  picker.used = true;
  picker.open = true;
  picker.closedBy = "";
  picker.endAt = Date.now() + PICKER_MS;
  root.style.setProperty("--tvp-ms", `${PICKER_MS}ms`);
  renderPicker();
  root.hidden = false;
  document.documentElement.classList.add("tvp-open"); // the lower third waits under the picker
  root.classList.remove("gone");
  void root.offsetWidth; // restart the ring animation
  root.classList.add("on");
  clearInterval(picker.tick);
  picker.tick = setInterval(() => picker.open && renderPicker(), 200);
  clearTimeout(picker.timer);
  picker.timer = setTimeout(() => closePicker("timeout"), PICKER_MS);
  note("picker", { open: true, video: s.videoMode, music: s.musicMode });
  castEvent("picker open");
}

function closePicker(reason, announce = true) {
  if (!picker.open) return;
  picker.open = false;
  picker.closedBy = reason;
  clearTimeout(picker.timer);
  clearInterval(picker.tick);
  const root = $("tv-picker");
  document.documentElement.classList.remove("tvp-open");
  root.classList.remove("on");
  root.classList.add("gone");
  setTimeout(() => {
    if (!picker.open) root.hidden = true;
  }, 700);
  note("picker", { open: false, reason, video: s.videoMode, music: s.musicMode });
  castEvent(`picker ${reason}`);
  if (announce) broadcast(); // the phone hears the picker is gone (the timeout has no command of its own)
}

/* ---------------------------------------------------------------- TV remote (WS-16) */

// The TV's own remote reaches this page as keydown events. Every action goes through handle() as the same command the
// phone sends, so the phone hears the result in the usual state broadcast.
//   Bar closed: Left/Right = previous/next cam, OK = play/pause, Up = playback bar, Down = info card (the lower third);
//               Back hides that card, Down never does.
//   Bar open:   Left/Right = move, OK = press, Down/Back = close. Media keys always act directly.
// Back with nothing of ours on screen is left alone, so it still leaves the app. While the first-cast picker is up every
// key is ignored (and logged): next/prev would close it, and the bar or card would sit on top of it.
const BAR_MS = 7000; // the playback bar closes this long after the last key
const CARD_MS = 7000; // the info card, when asked for from the remote
const KEY_TWIN_MS = 60; // the same key from the other listener within this time is the same press
const KEYS = new Map([
  ["ArrowUp", "up"], ["ArrowDown", "down"], ["ArrowLeft", "left"], ["ArrowRight", "right"],
  ["Enter", "ok"], ["NumpadEnter", "ok"],
  ["BrowserBack", "back"], ["GoBack", "back"], ["Escape", "back"], ["Backspace", "back"],
  ["MediaPlayPause", "toggle"], ["MediaPlay", "play"], ["MediaPause", "pause"],
  ["MediaTrackNext", "next"], ["MediaTrackPrevious", "prev"],
]);
// Some TVs report key "Unidentified" (or none) with only the older keyCode.
const KEY_CODES = new Map([
  [38, "up"], [40, "down"], [37, "left"], [39, "right"], [13, "ok"], [166, "back"], [27, "back"], [8, "back"],
  [179, "toggle"], [250, "play"], [176, "next"], [177, "prev"],
]);
const BAR_ACTS = ["prev", "toggle", "next"];
const bar = { open: false, focus: 1, timer: 0, fadeTimer: 0 };
// How long the closing bar stays visible: the #tv-bar.quiet fade in css/receiver.css, plus a few frames.
const barFadeMs = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? 150 : 400) + 50;

/* The YouTube iframes must never hold the focus: a focused iframe swallows the remote's keys. The focus is only taken
   back when one of them really has it. */
const PLAYER_FRAMES = "#cam iframe, #music iframe";
function keepFocus() {
  quietly(() => document.querySelectorAll(PLAYER_FRAMES).forEach((f) => f.setAttribute("tabindex", "-1")));
  const el = document.activeElement;
  if (!el || !el.matches(PLAYER_FRAMES)) return;
  quietly(() => el.blur());
  quietly(() => window.focus());
}

function renderBar() {
  const el = $("tv-bar");
  el.classList.toggle("quiet", !bar.open);
  el.classList.toggle("paused", s.paused);
  if (bar.open) el.removeAttribute("aria-hidden");
  else el.setAttribute("aria-hidden", "true");
  $("tvb-toggle").textContent = s.paused ? "Play" : "Pause";
  el.querySelectorAll(".tvb-btn").forEach((b) => b.classList.toggle("on", b.dataset.act === BAR_ACTS[bar.focus]));
}
/** Open the bar, or keep it open for another BAR_MS. */
function touchBar() {
  if (!bar.open) bar.focus = 1; // Play/Pause
  bar.open = true;
  clearTimeout(bar.fadeTimer);
  document.documentElement.classList.add("tvb-open"); // the lower third rises above the bar
  clearTimeout(bar.timer);
  bar.timer = setTimeout(closeBar, BAR_MS);
  renderBar();
}
function closeBar() {
  if (!bar.open) return;
  clearTimeout(bar.timer);
  bar.open = false;
  renderBar();
  // The lower third comes back down only when the bar has faded out, never under it.
  bar.fadeTimer = setTimeout(() => document.documentElement.classList.remove("tvb-open"), barFadeMs());
}

const cardShown = () => !$("caption").classList.contains("quiet");
/** The lower third on demand, with the text as of now. It names the committed cam, never one still opening (that one may
 *  fail). False when there is none (launch), or when the Loading card or the unavailable message is up instead of a cam. */
function showCard() {
  const cam = s.camId && camById(s.camId);
  if (!cam || unavailableShown || !$("loading").hidden) return false;
  setCaption(cam);
  showMixTitle();
  showLowerThird(CARD_MS);
  return true;
}

/** Runs one mapped key. Returns { used, did }: used = ours (the browser default is prevented), did = text for the log. */
function remoteAction(name) {
  if (picker.open) return { used: false, did: "ignored: picker open" };
  const act = (a) => {
    if ((a === "play" && !s.paused) || (a === "pause" && s.paused)) return `ignored: already ${s.paused ? "paused" : "playing"}`;
    if (a === "next" || a === "prev") {
      handle({ type: a });
      return a === "next" ? "next cam" : "previous cam";
    }
    handle({ type: "pause", value: !s.paused });
    return s.paused ? "pause" : "play";
  };
  const direct = !["up", "down", "left", "right", "ok", "back"].includes(name);
  if (bar.open) {
    if (name === "down" || name === "back") {
      closeBar();
      return { used: true, did: "bar closed" };
    }
    if (name === "left" || name === "right") bar.focus = Math.min(BAR_ACTS.length - 1, Math.max(0, bar.focus + (name === "left" ? -1 : 1)));
    touchBar();
    if (name === "ok") return { used: true, did: `bar: ${act(BAR_ACTS[bar.focus])}` };
    return { used: true, did: direct ? act(name) : `bar: on ${BAR_ACTS[bar.focus]}` };
  }
  if (direct) return { used: true, did: act(name) };
  if (name === "left") return { used: true, did: act("prev") };
  if (name === "right") return { used: true, did: act("next") };
  if (name === "ok") return { used: true, did: act("toggle") };
  if (name === "up") {
    touchBar();
    return { used: true, did: "bar opened" };
  }
  if (name === "back") {
    if (!cardShown()) return { used: false, did: "ignored: nothing to close, left to the TV" };
    hideLowerThird();
    return { used: true, did: "card hidden" };
  }
  // Down opens the card or restarts its CARD_MS, never hides it: some TV remotes send one press twice (BL-39).
  return { used: true, did: showCard() ? "card shown" : "ignored: no cam on screen" };
}

const seenKeys = new WeakSet();
let lastPress = null; // { name, source, at, used } of the last key event, for its twin
let heldUsed = {}; // key name -> true while a press we used is held, whatever other keys arrive in between
const keyName = (e) => KEYS.get(e.key) || KEYS.get(e.code) || KEY_CODES.get(e.keyCode);
function onRemoteKeyUp(e) {
  const name = keyName(e);
  if (name) heldUsed[name] = false;
}
function onRemoteKey(e) {
  if (seenKeys.has(e)) return; // the same event passing the second listener
  seenKeys.add(e);
  checkTouchLayer();
  const name = keyName(e);
  const label = `${e.key || "?"}/${e.code || "-"}/${e.keyCode || 0}`;
  const source = touchLayer && e.composedPath().includes(touchLayer) ? "layer" : "page";
  const now = performance.now();
  const same = !!name && !!lastPress && lastPress.name === name;
  if (same && lastPress.source !== source && now - lastPress.at < KEY_TWIN_MS) {
    // A separate event for the same press, sent to the other listener.
    if (lastPress.used) e.preventDefault();
    note("key", { key: e.key, code: e.code, did: "ignored: duplicate" });
    return;
  }
  let result;
  // A held key acts once; its repeats follow the first press, so holding Back to close the bar does not also leave the app.
  if (e.repeat) result = { used: !!name && !!heldUsed[name], did: "ignored: held" };
  else if (!name) result = { used: false, did: "ignored: not mapped" };
  else result = remoteAction(name);
  if (name) {
    lastPress = { name, source, at: now, used: result.used };
    heldUsed[name] = result.used;
  }
  if (result.used) e.preventDefault();
  note("key", { key: e.key, code: e.code, keyCode: e.keyCode, did: result.did });
  castEvent(`key ${label}: ${result.did}`);
  setDbg({ lastKey: `${label}: ${result.did}` }); // its own strip line: the next Cast event does not replace it
}
document.addEventListener("keydown", onRemoteKey, true); // capture: seen even if something below stops it
document.addEventListener("keyup", onRemoteKeyUp, true);
window.addEventListener("blur", () => {
  heldUsed = {}; // the keyup may never arrive here
  setTimeout(keepFocus, 0); // after the focus has moved, in case a player iframe took it
});

/* The Cast framework may put its touch-controls layer over the page, and that layer can take the keys. It can appear late
   or be replaced at any time, so look for it for the life of the page: every TOUCH_CHECK_MS and on each key. The same
   listener added twice to one element still runs once. */
const TOUCH_CHECK_MS = 2000;
let touchLayer = null;
function checkTouchLayer() {
  const host = document.querySelector("touch-controls");
  const layer = host && host.shadowRoot && host.shadowRoot.querySelector(".touch-layer");
  if (!layer || layer === touchLayer) return;
  touchLayer = layer;
  layer.addEventListener("keydown", onRemoteKey);
  layer.addEventListener("keyup", onRemoteKeyUp);
  castEvent("touch layer: keys on");
}
checkTouchLayer();
setInterval(checkTouchLayer, TOUCH_CHECK_MS);

/* ---------------------------------------------------------------- keep alive (Cast) */

// Known workaround: a Cast receiver with no media session is treated as idle and the device may close it,
// even with disableIdleTimeout. Playing a looping silent clip in a hidden <video> gives CAF something to
// play. YouTube iframes are not CAF media, so they do not count. Unverified here; test on a real device.
function silentWavUrl() {
  const rate = 8000;
  const n = rate; // 1 second, 8-bit mono, silence is 0x80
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
  video.src = silentWavUrl();
  video.loop = true;
  video.muted = true;
  video.autoplay = true;
  video.playsInline = true;
  quietly(() => video.play());
  return video;
}

function onCustomMessage(event) {
  dbg.rx++;
  const raw = event && event.data;
  const cmd = parseCommand(raw);
  castEvent(`rx ${cmd ? cmd.type : "unreadable"}${event && event.senderId ? ` from ${String(event.senderId).slice(0, 24)}` : ""}`);
  setDbg({ lastIn: `${cmd ? cmd.type : "unreadable " + typeof raw} ${hhmmss()}` });
  if (!cmd) {
    capture("receiver_error", { kind: "message_parse", code: typeof raw });
    captureError(new Error(`Unreadable Cast message (${typeof raw})`), { kind: "message_parse" });
  }
  try {
    handle(cmd, event && event.senderId);
  } catch (e) {
    setDbg({ error: `handle: ${String((e && e.message) || e).slice(0, 80)}` });
  }
  // Also answer the sender directly, in case a broadcast does not reach it.
  if (event && event.senderId) reply(event.senderId);
}

/* Ask the platform to send a fresh receiver status, so senders re-read the app's namespace list. */
let appStateGeneration = 0;
function refreshAppState() {
  if (!context || !cafStarted) return;
  try {
    context.setApplicationState(`Window Seat ready ${++appStateGeneration}`);
    castEvent("appstate ok");
    setDbg({ appState: "ok" });
  } catch (e) {
    castEvent("appstate FAILED");
    setDbg({ appState: "fail", error: `appstate: ${String((e && e.message) || e).slice(0, 60)}` });
  }
}

/* Observe (never alter) the outgoing system "ready" message to see whether it lists our namespace. */
function watchOutgoing() {
  const look = (payload) => {
    try {
      const m = typeof payload === "string" ? JSON.parse(payload) : payload;
      if (!m || typeof m.namespace !== "string" || !m.namespace.endsWith("com.google.cast.system")) return;
      const d = typeof m.data === "string" ? JSON.parse(m.data) : m.data;
      if (d && d.type === "ready") {
        const list = Array.isArray(d.activeNamespaces) ? d.activeNamespaces : [];
        castEvent(`system ready: windowseat ${list.includes(NAMESPACE) ? "listed" : "not listed"} (${list.length} ns)`);
        setDbg({ readyNs: list.includes(NAMESPACE) ? "yes" : "no" });
      }
    } catch {
      /* diagnostics only */
    }
  };
  try {
    const ch = window.cast && window.cast.__platform__ && window.cast.__platform__.channel;
    if (ch && typeof ch.send === "function") {
      const orig = ch.send;
      ch.send = function (...args) {
        look(args[0]);
        return orig.apply(this, args);
      };
      return;
    }
    const proto = window.WebSocket && window.WebSocket.prototype;
    const orig = proto.send;
    proto.send = function (data) {
      try {
        if (String(this.url).includes("/v2/ipc")) look(data);
      } catch {
        /* ignore */
      }
      return orig.apply(this, arguments);
    };
  } catch {
    /* diagnostics only */
  }
}

function startCast() {
  const cast = window.cast;
  if (!cast || !cast.framework) {
    note("castUnavailable");
    castEvent("CAF missing");
    setDbg({ caf: "missing" });
    return;
  }
  try {
    context = cast.framework.CastReceiverContext.getInstance();
    const options = new cast.framework.CastReceiverOptions();
    options.mediaElement = $("keepalive");
    options.disableIdleTimeout = true;
    options.maxInactivity = 3600;
    options.statusText = "Window Seat";
    // STRING: CAF hands us the raw text and we parse it ourselves (parseCommand accepts objects too),
    // so a JSON parse quirk in the framework can never drop a command.
    options.customNamespaces = { [NAMESPACE]: cast.framework.system.MessageType.STRING };
    // NOTE: the custom message listener goes on AFTER start() (see below). In the real framework a listener
    // added before start() creates the namespace as JSON, and start() then throws "Invalid messageType".
    // A sender leaving (phone asleep, app closed, user disconnects) never stops playback.
    // Only an explicit {type:'stop'} command calls context.stop().
    context.addEventListener(cast.framework.system.EventType.SENDER_DISCONNECTED, (event) => {
      note("senderDisconnected", { reason: event && event.reason });
      castEvent(`senderDisconnected ${(event && event.reason) || ""}`.trim());
      const left = quietly(() => context.getSenders().length) ?? dbg.senders;
      // The Cast session is over for this TV: the debug strip goes back to hidden (unless forced by the URL).
      if (left === 0 && !STRIP_FORCED) stripOn = false;
      setDbg({ senders: left });
      capture("receiver_sender_left", { reason: String((event && event.reason) || "unknown"), senders_left: left, seconds_in_session: secondsInSession(), paused: s.paused });
      if (isExplicitDisconnect(event)) cancelPauseTimer("disconnect");
    });
    context.addEventListener(cast.framework.system.EventType.SENDER_CONNECTED, (event) => {
      castEvent(`senderConnected ${String((event && event.senderId) || "").slice(0, 24)}`.trim());
      if (!firstSenderAt) firstSenderAt = Date.now();
      setDbg({ senders: quietly(() => context.getSenders().length) ?? dbg.senders + 1 });
      refreshAppState();
      broadcast();
    });
    context.addEventListener(cast.framework.system.EventType.READY, () => {
      castEvent("CAF ready");
      // The registered app this receiver runs as (production or the test app), for the strip only.
      const appId = quietly(() => context.getApplicationData().id);
      setDbg({ caf: "ready", listener: "ready", ...(appId ? { appId: String(appId) } : {}) });
      capture("receiver_ready", { ms_since_load: msSinceLoad() });
      refreshAppState();
    });
    // Keep-alive media element is optional: a failure here must never prevent start().
    try {
      const keepAlive = prepareKeepAlive();
      const playerManager = context.getPlayerManager();
      if (typeof playerManager.setMediaElement === "function") playerManager.setMediaElement(keepAlive);
    } catch (e) {
      setDbg({ error: `keepalive: ${String((e && e.message) || e).slice(0, 60)}` });
    }
    setDbg({ caf: "starting" });
    watchOutgoing();
    castEvent("CAF start");
    context.start(options);
    cafStarted = true;
    // Same synchronous block as start(): no message can arrive before the listener exists.
    context.addCustomMessageListener(NAMESPACE, onCustomMessage);
    setDbg({ listener: dbg.caf === "ready" ? "ready" : "registered" });
    if (dbg.caf === "starting") setDbg({ caf: "started (waiting for ready)" });
    setTimeout(() => {
      if (dbg.caf !== "ready") {
        castEvent("CAF no READY after 10s");
        setDbg({ caf: "started, no READY after 10s" });
        capture("receiver_start_failed", { kind: "no_ready" });
      }
    }, 10000);
  } catch (e) {
    const name = (e && e.name) || "Error";
    castEvent(`CAF FAILED ${name}: ${String((e && e.message) || e).slice(0, 60)}`);
    setDbg({ caf: "FAILED", cafError: `${name}: ${String((e && e.message) || e).slice(0, 80)}` });
    capture("receiver_start_failed", { kind: "start_exception" });
    captureError(e, { kind: "caf_start" });
  }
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

function startYouTube() {
  const previous = window.onYouTubeIframeAPIReady;
  window.onYouTubeIframeAPIReady = () => {
    if (typeof previous === "function") quietly(previous);
    createCamPlayer();
    // Cam first: the music player is created after the first cam is PLAYING (see musicOnCamPlaying), or here after the
    // fallback time when no cam ever gets loaded.
    musicArmFallback("start");
  };
  if (window.YT && window.YT.Player) window.onYouTubeIframeAPIReady();
  else loadScript(YT_URL).catch(() => note("ytLoadFailed"));
}

renderStrip();
window.addEventListener("error", (e) => setDbg({ error: String(e.message || "script error").slice(0, 80) }));

// Cast first: the message channel must come up even if YouTube is slow or failing.
if (!DEBUG) {
  castEvent("CAF loading");
  loadScript(CAF_URL).then(startCast, () => {
    note("castUnavailable");
    castEvent("CAF load failed");
    setDbg({ caf: "load failed" });
    capture("receiver_start_failed", { kind: "framework_load" });
  });
} else {
  setDbg({ caf: "debug (off)" });
}

/* Apply the wanted modes (a mode with no content on this TV falls back). A changed video mode loads a video of the new
   mode at once; a changed music mode moves to a mix of the new mode when the current one is not in it. */
function applyModes() {
  const video = effectiveVideoMode(s.videoWant);
  const music = effectiveMusicMode(s.musicWant);
  const videoChanged = video !== s.videoMode;
  s.videoMode = video;
  s.musicMode = music;
  if (videoChanged) s.pinned = false; // Pin belongs to Live cams; it must not hold a recording on repeat
  if (picker.open) renderPicker(); // the Library may have just arrived: more windows to show
  if (wantedCam && !wantedFitsMode(wantedCam)) wantedCam = null;
  if (!mixById(s.mixId)) {
    const id = weightedOther(mixList(), s.mixId);
    if (id && s.paused) {
      // Paused stays paused: just cue the replacement.
      clearTimeout(musicRetryTimer);
      s.mixId = id;
      playingMixId = null;
      if (musicReady) quietly(() => musicPlayer.cueVideoById(id));
      showMixTitle();
    } else if (id) playMix(id);
  }
  if (videoChanged && camReady) {
    token++; // drop callbacks of a load for the other mode
    pending = null;
    const list = pool();
    const id = recActive() ? weightedOther(list, s.camId) : randomOther(list.map((c) => c.id), s.camId);
    if (id) beginLoad(id, "cam");
    else idleNoCastable();
  }
}

/* After the cam or mix list changed: drop vanished picks, keep playing what still exists. */
function afterListChange() {
  applyModes(); // the Library may have just arrived: a wanted mode that had no content yet takes effect
  if (s.poolIds) s.poolIds = s.poolIds.filter((id) => camById(id));
  if (!s.poolIds || !s.poolIds.length) s.poolIds = null;
  for (const id of Array.from(s.failed)) if (!camById(id)) s.failed.delete(id);
  if (!mixById(s.mixId)) {
    if (s.paused) {
      // Paused stays paused: just cue the replacement.
      clearTimeout(musicRetryTimer);
      s.mixId = mixList()[0].id;
      playingMixId = null;
      if (musicReady) quietly(() => musicPlayer.cueVideoById(s.mixId));
      showMixTitle();
    } else playMix(mixList()[0].id);
  } else showMixTitle();
  // A cam that left the list, or that the sheet now marks web-only, is replaced like a cam that is gone.
  const gone = pending ? !castableById(pending.camId) : s.camId && !castableById(s.camId);
  if (gone) {
    token++; // drop callbacks of a load for a cam that no longer exists
    pending = null;
    let next = pick(null, 1, true);
    if (!next) {
      // Only failed cams are left: forget the failures and try again now rather than stay black.
      s.failed.clear();
      next = pick(null, 1, true);
    }
    if (next) beginLoad(next, "list");
    else idleNoCastable();
  } else if (noCastableIdle && camReady) {
    loadNextCastable("list", s.camId); // a new list while resting with nothing castable: look again now
  } else if (s.camId && !pending) {
    setCaption(camById(s.camId)); // same cam, maybe renamed in the sheet (the lower third is not shown again)
  }
  renderStrip();
  broadcast();
}

// The TV fetches the sheet itself too; a failure just keeps the saved copy or the built-in list.
const listStartedAt = Date.now();
refreshFromSheet(undefined, applyModes).then((r) => {
  const listProps = { ok: !!r.ok, source: listInfo.source, ms: Date.now() - listStartedAt, cams: listInfo.cams, mixes: listInfo.mixes };
  if (!r.ok) listProps.error = listError(r.error);
  capture("list_load", listProps);
  if (!r.ok) capture("receiver_error", { kind: "list_load", code: listProps.error });
  if (r.ok) {
    if (r.changed) afterListChange();
    else renderStrip();
  } else setDbg({ error: `sheet: ${String(r.error).slice(0, 60)}` });
});

showMixTitle();
setInterval(camTick, 1000);
// Web fonts after load, so a failed or slow request never holds up the TV (the CSS stacks fall back).
window.addEventListener("load", () => {
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = FONTS_URL;
  document.head.append(link);
});
try {
  startYouTube();
} catch (e) {
  setDbg({ error: `youtube: ${String((e && e.message) || e).slice(0, 60)}` });
}

// Read-only diagnostics for tests and remote debugging (also without ?debug=1).
Object.defineProperty(window, "__receiverDebug", {
  value: {
    events,
    dbg,
    get stripOn() { return stripOn; },
    get strip() { return ($("debug-strip") || {}).textContent || ""; },
    // Pause timeout durations and phase (also with ?strip=1, where __receiver does not exist).
    get pause() { return { warnMs: pt.warnMs, endMs: pt.endMs, phase: pt.phase, stops: pt.stops }; },
    // Launch splash: true once the first cam was committed and the splash started fading out.
    get splashDone() { return splashDone; },
    // Unavailable message and pause cover currently on screen.
    get unavailable() { return unavailableShown; },
    // BL-35 first-cast picker: on screen, the number shown, the highlighted window, and what closed it.
    get picker() {
      const on = document.querySelector("#tv-picker .tvp-tile.on");
      return { open: picker.open, used: picker.used, visible: !!$("tv-picker") && !$("tv-picker").hidden, count: picker.open ? pickerCount() : null, shown: ($("tv-picker-count") || {}).textContent || "", highlighted: on ? on.dataset.value : null, windows: Array.from(document.querySelectorAll("#tv-picker .tvp-tile")).map((e) => e.dataset.value), closedBy: picker.closedBy };
    },
    // WS-16 TV remote: the playback bar, its focused control, and whether the lower third (info card) is on screen.
    get remote() { return { bar: bar.open, focus: BAR_ACTS[bar.focus], card: cardShown() }; },
    get pauseCover() { return !!($("pause-cover") && $("pause-cover").classList.contains("on")); },
  },
});

if (DEBUG) {
  // No Cast context in debug mode: same player logic, driven through window.__receiver.send.
  Object.defineProperty(window, "__receiver", {
    value: {
      get state() { return snapshot(); },
      send: (raw, senderId) => handle(raw, senderId),
      // Test hooks: the real Cast message path with a mocked context.
      message: (event) => onCustomMessage(event),
      useContext: (ctx) => {
        context = ctx;
        cafStarted = true;
        injected = true;
      },
      log,
      events,
      // Test probes for the soak run.
      music: () => ({ state: quietly(() => musicPlayer.getPlayerState()), time: quietly(() => musicPlayer.getCurrentTime()), vol: quietly(() => musicPlayer.getVolume()), muted: quietly(() => musicPlayer.isMuted()) }),
      cam: () => ({ state: quietly(() => camPlayer.getPlayerState()), muted: quietly(() => camPlayer.isMuted()), vol: quietly(() => camPlayer.getVolume()) }),
      // Test hook: make the rotation clock due now (as if the interval passed).
      expireRotation: () => {
        nextSwapAt = 0;
        pausedRemaining = 0;
      },
      // Test probe: ms left on the rotation clock (the frozen value while paused).
      rotationRemaining: () => (s.paused ? pausedRemaining : nextSwapAt - Date.now()),
      // Pause timeout: current timer state, and an override of the durations (applies to the next start).
      pauseTimer: () => ({ ...pt, remainingMs: pt.phase === "running" || pt.phase === "warning" ? Math.max(0, pt.endAt - Date.now()) : null }),
      // Test hook: the pause timer side of SENDER_DISCONNECTED (the CAF listener is not registered here).
      senderDisconnected: (event) => {
        if (isExplicitDisconnect(event)) cancelPauseTimer("disconnect");
        return pt.phase;
      },
      setPauseTimeout: ({ warnMs, endMs } = {}) => {
        if (Number.isFinite(warnMs) && warnMs > 0) pt.warnMs = warnMs;
        if (Number.isFinite(endMs) && endMs > 0) pt.endMs = endMs;
        return { warnMs: pt.warnMs, endMs: pt.endMs };
      },
    },
  });
}
