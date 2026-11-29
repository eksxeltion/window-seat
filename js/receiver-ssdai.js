// Window Seat SSDAI embed experiment receiver (receiver-ssdai.html). Test Cast app CEB296EE only; the production
// receiver (receiver.html, js/receiver.js, app 48BEB59E) does not load this file. See docs/cast-ssdai-experiment.md.
//
// What differs from the production receiver, on purpose:
//   - one YT.Player only (the cam), no music player; mix and rotation commands are ignored
//   - player host https://www.youtube.com (production: youtube-nocookie), no `origin` in playerVars
//   - explicit Referrer-Policy (meta tag here, header in vercel.json)
//   - it auto-loads one known server-stitched ad (SSDAI) cam that production marks web-only (?vid= overrides)
//   - an always-on, couch-readable debug strip with the player state, loaded fraction, last error and a verdict
//     (PLAYING versus STALL), and `ssdai_experiment` telemetry events
// Query: ?strip=1 (accepted, the strip is always on here), ?debug=1 (laptop: no CAF, window.__ssdai drives it),
// ?vid=<11 char id>, ?stallMs=<ms> (default 8000), ?pauseWarnMs= / ?pauseEndMs= (paused this long: shown, then stop).
import { initTelemetry, capture, receiverTelemetryMessage, flushTelemetry, telemetryActive } from "./telemetry.js";

export const BUILD = "2026-11-28.ssdai1"; // experiment build, shown on the TV
export const EXPERIMENT = "ssdai_embed";
export const DEFAULT_VID = "uvNVpMKG8rw"; // New Chitose Airport Terminal: in_rotation TRUE, cast=web-only (Cams sheet, read 2026-11-28)
const DEFAULT_TITLE = "New Chitose Airport Terminal";
export const HOST = "https://www.youtube.com";
const NAMESPACE = "urn:x-cast:com.windowseat";
const CAF_URL = "https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js";
const YT_URL = "https://www.youtube.com/iframe_api";
const STATE_NAMES = { "-1": "UNSTARTED", 0: "ENDED", 1: "PLAYING", 2: "PAUSED", 3: "BUFFERING", 5: "CUED" };
const YS = { UNSTARTED: -1, ENDED: 0, PLAYING: 1, PAUSED: 2, BUFFERING: 3, CUED: 5 };
const VID_RE = /^[A-Za-z0-9_-]{11}$/;
const TICK_MS = 500;
const SAMPLE_MS = 15000; // periodic telemetry sample...
const SAMPLE_UNTIL_MS = 3 * 60 * 1000; // ...for the first 3 minutes of each load

const PARAMS = new URLSearchParams(location.search);
const DEBUG = PARAMS.get("debug") === "1";
function msParam(name, fallback) {
  const n = Number(PARAMS.get(name));
  return PARAMS.has(name) && Number.isFinite(n) && n > 0 ? n : fallback;
}
const STALL_MS = msParam("stallMs", 8000);
const PAUSE_WARN_MS = msParam("pauseWarnMs", 25 * 60 * 1000);
const PAUSE_END_MS = msParam("pauseEndMs", 30 * 60 * 1000);
const START_VID = VID_RE.test(PARAMS.get("vid") || "") ? PARAMS.get("vid") : DEFAULT_VID;

const $ = (id) => document.getElementById(id);
const quietly = (fn) => {
  try {
    return fn();
  } catch {
    return undefined;
  }
};
const fin = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

/* ---------------------------------------------------------------- telemetry */

let context = null;
let cafStarted = false;
let injected = false; // test hook: a mocked context stands in for CAF
initTelemetry({
  surface: "receiver",
  build: BUILD,
  castSessionId: () => quietly(() => context.getApplicationData().sessionId),
});

const sentLog = []; // what this page asked telemetry to record (test hook, last 50)
function emit(phase, extra = {}) {
  const props = {
    experiment: EXPERIMENT,
    phase,
    video_id: x.vid,
    host: HOST,
    player_state: x.state,
    state_name: stateName(x.state),
    loaded_frac: x.loaded === null ? undefined : Math.round(x.loaded * 1000) / 1000,
    error_code: x.errorCode === null ? undefined : x.errorCode,
    verdict: x.verdict,
    ms_since_load: x.loadAt ? Date.now() - x.loadAt : undefined,
    ever_playing: x.firstPlayingMs !== null,
    states: x.trace.slice(-24).join(","),
    ...extra,
  };
  sentLog.push(props);
  if (sentLog.length > 50) sentLog.shift();
  capture("ssdai_experiment", props);
}

/* ---------------------------------------------------------------- player readout */

const x = {
  vid: START_VID,
  title: START_VID === DEFAULT_VID ? DEFAULT_TITLE : "",
  source: START_VID === DEFAULT_VID ? "default" : "url",
  state: null, // last known player state number
  loaded: null, // last getVideoLoadedFraction (null: not reported)
  curTime: null,
  maxLoaded: 0,
  errorCode: null,
  errorAt: 0,
  loadAt: 0,
  firstPlayingMs: null,
  trace: [], // state@ms since load
  verdict: "LOADING",
  verdictKey: "loading",
  loads: 0,
  paused: false,
};
const dbg = { caf: DEBUG ? "debug (off)" : "loading", appId: "?", senders: 0, rx: 0, tx: 0, lastIn: "none", error: "" };
const events = [];
function castEvent(text) {
  events.push({ t: new Date().toTimeString().slice(0, 8), text: String(text).slice(0, 100) });
  if (events.length > 20) events.shift();
  if (DEBUG) console.log("[ssdai]", text);
}

function stateName(n) {
  return n === null || n === undefined ? "-" : STATE_NAMES[String(n)] || `STATE ${n}`;
}

/** PLAYING (with something loaded) wins; then an error; then a stall: UNSTARTED or BUFFERING with a loaded fraction
 *  of exactly 0 for STALL_MS since the load. */
export function computeVerdict(r, now = Date.now()) {
  const since = r.loadAt ? now - r.loadAt : 0;
  if (r.state === YS.PLAYING) return r.loaded !== null && r.loaded > 0 ? ["playing", "PLAYING"] : ["other", "PLAYING (loaded 0)"];
  if (r.errorCode !== null) return ["error", `ERROR ${r.errorCode}`];
  const waiting = r.state === YS.BUFFERING || r.state === YS.UNSTARTED || r.state === null;
  if (waiting && r.loaded === 0 && since >= STALL_MS) return ["stall", `STALL (${stateName(r.state)}, loaded 0, ${Math.round(since / 1000)}s)`];
  if (waiting) return ["loading", `LOADING (${stateName(r.state)}, ${Math.round(since / 1000)}s)`];
  if (r.state === YS.PAUSED) return ["other", x.paused ? "PAUSED (phone)" : "PAUSED"];
  return ["other", stateName(r.state)];
}

function readPlayer() {
  if (!camPlayer) return;
  const st = fin(quietly(() => camPlayer.getPlayerState()));
  if (st !== null && st !== x.state) recordState(st, "poll");
  x.loaded = fin(quietly(() => camPlayer.getVideoLoadedFraction()));
  x.curTime = fin(quietly(() => camPlayer.getCurrentTime()));
  if (x.loaded !== null && x.loaded > x.maxLoaded) x.maxLoaded = x.loaded;
}

function recordState(st, via) {
  x.state = st;
  const ms = x.loadAt ? Date.now() - x.loadAt : 0;
  x.trace.push(`${st}@${ms}`);
  if (x.trace.length > 40) x.trace.shift();
  if (st === YS.PLAYING && x.firstPlayingMs === null) x.firstPlayingMs = ms;
  castEvent(`state ${stateName(st)} (${via})`);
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
  if (x.loadAt && now - x.loadAt <= SAMPLE_UNTIL_MS && now - lastSampleAt >= SAMPLE_MS) {
    lastSampleAt = now;
    emit("sample");
  }
  render();
}

function render() {
  const v = $("ssdai-verdict");
  const el = $("ssdai-lines");
  if (!v || !el) return;
  v.textContent = x.verdict;
  v.className = `v-${x.verdictKey}`;
  const lf = x.loaded === null ? "n/a" : x.loaded.toFixed(3);
  const since = x.loadAt ? Math.round((Date.now() - x.loadAt) / 1000) : 0;
  const lines = [
    `video ${x.vid}${x.title ? ` (${x.title})` : ""}`,
    `state ${stateName(x.state)} ${x.state === null ? "" : x.state}`.trim(),
    `loaded ${lf} | max ${x.maxLoaded.toFixed(3)} | t ${x.curTime === null ? "n/a" : x.curTime.toFixed(1)}`,
    `error ${x.errorCode === null ? "none" : `${x.errorCode} at ${Math.round((x.errorAt - x.loadAt) / 1000)}s`}`,
    `since load ${since}s | first PLAYING ${x.firstPlayingMs === null ? "never" : `${(x.firstPlayingMs / 1000).toFixed(1)}s`}`,
    `host www.youtube.com | no origin | referrer strict-origin-when-cross-origin`,
    `SSDAI EXPERIMENT ${BUILD} | app ${dbg.appId} | CAF ${dbg.caf} | senders ${dbg.senders} | rx ${dbg.rx} tx ${dbg.tx}`,
  ];
  if (x.paused) lines.push(`paused by phone | warn ${Math.round(PAUSE_WARN_MS / 1000)}s end ${Math.round(PAUSE_END_MS / 1000)}s`);
  if (x.trace.length) lines.push(`states ${x.trace.slice(-8).join(" ")}`);
  if (dbg.error) lines.push(`page error: ${dbg.error}`);
  el.textContent = lines.join("\n");
}

/* ---------------------------------------------------------------- the one YouTube player */

let camPlayer = null;
let camReady = false;

function loadVid(vid, source) {
  x.vid = vid;
  x.source = source;
  if (vid === DEFAULT_VID) x.title = DEFAULT_TITLE;
  else if (source !== "phone") x.title = "";
  x.state = null;
  x.loaded = null;
  x.curTime = null;
  x.maxLoaded = 0;
  x.errorCode = null;
  x.errorAt = 0;
  x.firstPlayingMs = null;
  x.trace = [];
  x.loadAt = Date.now();
  x.loads++;
  lastSampleAt = Date.now();
  x.verdictKey = "";
  castEvent(`load ${vid} (${source})`);
  if (camReady) quietly(() => camPlayer.loadVideoById(vid));
  emit("load", { source });
  update("load");
}

function createCamPlayer() {
  if (camPlayer) return; // one player, ever
  camPlayer = new window.YT.Player("cam-player", {
    host: HOST,
    width: "100%",
    height: "100%",
    // Same conservative params as the production cam player, minus `origin`.
    playerVars: { autoplay: 1, mute: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1 },
    events: {
      onReady: () => {
        camReady = true;
        quietly(() => camPlayer.mute());
        loadVid(x.vid, x.source);
      },
      onStateChange: (e) => {
        const st = fin(e && e.data);
        if (st !== null && st !== x.state) recordState(st, "event");
        readPlayer();
        emit("state");
        update("state");
      },
      onError: (e) => {
        x.errorCode = e && e.data !== undefined ? e.data : "?";
        x.errorAt = Date.now();
        castEvent(`onError ${x.errorCode}`);
        readPlayer();
        emit("error");
        update("error");
      },
    },
  });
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
    pauseWarning: x.paused && pauseWarned,
    pauseEndsInMs: x.paused && pauseEndAt ? Math.max(0, pauseEndAt - Date.now()) : null,
    list: { source: "experiment", cams: 1, mixes: 0 },
    debug: { strip: true, caf: dbg.caf, cafError: "", readyNs: "?", rx: dbg.rx, tx: dbg.tx, appState: "-", senders: dbg.senders, error: dbg.error },
    ssdai: { experiment: EXPERIMENT, host: HOST, vid: x.vid, state: x.state, stateName: stateName(x.state), loaded: x.loaded, error: x.errorCode, verdict: x.verdict },
  };
}

function send(senderId, obj) {
  if (!context || !cafStarted) return;
  if (!senderId && dbg.caf !== "ready" && !injected) return;
  try {
    context.sendCustomMessage(NAMESPACE, senderId, JSON.stringify(obj));
    dbg.tx++;
  } catch (e) {
    castEvent(`tx FAILED ${String((e && e.message) || e).slice(0, 60)}`);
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

let pauseWarnTimer = 0;
let pauseEndTimer = 0;
let pauseWarned = false;
let pauseEndAt = 0;
function setPaused(on) {
  x.paused = !!on;
  clearTimeout(pauseWarnTimer);
  clearTimeout(pauseEndTimer);
  pauseWarned = false;
  pauseEndAt = 0;
  if (x.paused) {
    quietly(() => camPlayer.pauseVideo());
    pauseEndAt = Date.now() + PAUSE_END_MS;
    pauseWarnTimer = setTimeout(() => {
      pauseWarned = true;
      castEvent("pause warning");
      broadcast();
    }, PAUSE_WARN_MS);
    pauseEndTimer = setTimeout(() => {
      castEvent("pause timeout: stopping");
      send(undefined, { type: "pauseTimeout" });
      setTimeout(() => stopReceiver("pause_timeout"), 600);
    }, PAUSE_END_MS);
  } else quietly(() => camPlayer.playVideo());
}

/** Commands from the phone. Only the few that matter for the experiment do anything; the rest are noted and ignored. */
function handle(raw, senderId) {
  const cmd = parseCommand(raw);
  if (!cmd) return;
  switch (cmd.type) {
    case "telemetry":
      receiverTelemetryMessage(cmd, senderId);
      return;
    case "getState":
      return;
    case "cam":
      // An explicit pick from the phone overrides the test cam; the connect-time sync (silent) never does, so the
      // first paint stays on the SSDAI test cam.
      if (!cmd.silent && VID_RE.test(String(cmd.id || ""))) {
        x.title = typeof cmd.title === "string" ? cmd.title.slice(0, 80) : "";
        loadVid(String(cmd.id), "phone");
      } else castEvent(`ignored cam${cmd.silent ? " (silent sync)" : ""}`);
      break;
    case "pause":
      setPaused("value" in cmd ? !!cmd.value : !x.paused);
      break;
    case "keepPaused":
      if (x.paused) setPaused(true);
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
  dbg.lastIn = cmd ? cmd.type : "unreadable";
  castEvent(`rx ${dbg.lastIn}`);
  try {
    handle(cmd, event && event.senderId);
  } catch (e) {
    dbg.error = `handle: ${String((e && e.message) || e).slice(0, 80)}`;
  }
  if (event && event.senderId) reply(event.senderId);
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

function startCast() {
  const cast = window.cast;
  if (!cast || !cast.framework) {
    dbg.caf = "missing";
    castEvent("CAF missing");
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
      broadcast();
      render();
    });
    context.addEventListener(cast.framework.system.EventType.SENDER_DISCONNECTED, (event) => {
      dbg.senders = quietly(() => context.getSenders().length) ?? Math.max(0, dbg.senders - 1);
      castEvent(`sender left ${(event && event.reason) || ""}`.trim());
      render();
    });
    context.addEventListener(cast.framework.system.EventType.READY, () => {
      const appId = quietly(() => context.getApplicationData().id);
      dbg.caf = "ready";
      if (appId) dbg.appId = String(appId);
      castEvent("CAF ready");
      emit("ready", { app_id: appId ? String(appId) : undefined });
      render();
    });
    try {
      const video = $("keepalive");
      video.src = silentWavUrl();
      quietly(() => video.play());
      const pm = context.getPlayerManager();
      if (typeof pm.setMediaElement === "function") pm.setMediaElement(video);
    } catch (e) {
      dbg.error = `keepalive: ${String((e && e.message) || e).slice(0, 60)}`;
    }
    dbg.caf = "starting";
    context.start(options);
    cafStarted = true;
    // After start(), in the same block (a listener added before start() makes the namespace JSON and start throws).
    context.addCustomMessageListener(NAMESPACE, onCustomMessage);
    if (dbg.caf === "starting") dbg.caf = "started (waiting for ready)";
  } catch (e) {
    dbg.caf = "FAILED";
    dbg.error = `CAF ${String((e && e.message) || e).slice(0, 80)}`;
    castEvent("CAF FAILED");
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
x.loadAt = Date.now(); // until the player is ready, the clock runs from page load
render();

if (!DEBUG) {
  loadScript(CAF_URL).then(startCast, () => {
    dbg.caf = "load failed";
    castEvent("CAF load failed");
    render();
  });
}

const previous = window.onYouTubeIframeAPIReady;
window.onYouTubeIframeAPIReady = () => {
  if (typeof previous === "function") quietly(previous);
  createCamPlayer();
};
if (window.YT && window.YT.Player) window.onYouTubeIframeAPIReady();
else
  loadScript(YT_URL).catch(() => {
    dbg.error = "YouTube iframe_api failed to load";
    castEvent("yt load failed");
    render();
  });

setInterval(() => update("tick"), TICK_MS);

// Read-only diagnostics (always) and test hooks (debug mode only).
Object.defineProperty(window, "__ssdaiDebug", {
  value: {
    get readout() { return { ...x, trace: x.trace.slice() }; },
    get strip() { return `${($("ssdai-verdict") || {}).textContent || ""}\n${($("ssdai-lines") || {}).textContent || ""}`; },
    get verdict() { return x.verdict; },
    get verdictKey() { return x.verdictKey; },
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
