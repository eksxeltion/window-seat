// Window Seat BL-27 TV variant experiment (receiver-bl27.html). Test Cast app CEB296EE only; the production receiver
// (receiver.html, js/receiver.js, app 48BEB59E) does not load this file. See docs/cast-bl27-experiment.md.
//
// Question: why do live web-only (SSDAI) cams from ABC7 and Chamberlin Nature stall silently on the TV (loaded 0, no
// onError) while Japan SSDAI cams play? This page runs VARIANTS x CAMS by itself, holds each cam for a full slot, and
// shows a big strip plus a final summary grid. A bare cast to the test app, with no taps, is enough.
//   A baseline: host youtube.com, no origin, one cam player (as production's cam player), no music player
//   B music: A plus a production-style music player (nocookie + origin) started before the cam loads
//   C hd720: A with suggestedQuality hd720, and setPlaybackQuality("hd720") once after 4s if not playing
//   D nocookie+origin: phone parity (youtube-nocookie host, origin = location.origin)
//   E fresh+nudge: a brand-new YT.Player per cam built with its videoId, and one playVideo() nudge at 3.5s
// ROUND 2 (default, ?set=2): music keeps running, the coexistence changes. Cams: Mori Point, Bay Bridge, SF Skyline,
// Hokkaido (control). Cam player in every variant = round-1 A (youtube.com, no origin, production vars).
//   N no music (reference) | P prod mirror (music first, prodhidden box, short mix, volume 60) | H hidden, long mix
//   F cam first, music 2s after the cam plays | Z music paused while the cam loads, resumed 1.5s after it plays
//   U muted music (video decodes, no audio) | T tiny/offscreen 200x200 music box, setPlaybackQuality("tiny")
// Query: ?strip=1 (accepted, the strip is always on), ?debug=1 (laptop: no CAF, window.__bl27 drives it),
// ?set=1 (round 1: A..E x 5 cams), ?variant=<letter of the chosen set> (that variant only), ?vid=<11 chars> (that cam
// only), ?slotMs=<ms> (per-slot hold, default 18000 in set 2, 30000 in set 1),
// ?ytReadyMs=<ms> (default 15000), ?pauseWarnMs= / ?pauseEndMs= (paused this long: the phone is warned, then it ends).
import { initTelemetry, capture, receiverTelemetryMessage, flushTelemetry, telemetryActive } from "./telemetry.js";

export const BUILD = "2026-12-05.bl27r2"; // experiment build, shown on the TV
export const EXPERIMENT = "bl27";
export const TEST_APP_ID = "CEB296EE"; // the only Cast app this page may run as
export const HOST_YT = "https://www.youtube.com";
export const HOST_NOCOOKIE = "https://www.youtube-nocookie.com";
// Hardcoded on purpose: the TV never fetches the sheet.
export const CAMS = [
  { id: "iQ7XJDXYSMo", short: "Mori Point", channel: "Chamberlin Nature" },
  { id: "lmec_rcEIL4", short: "Sharp Park Beach", channel: "Chamberlin Nature" },
  { id: "CXYr04BWvmc", short: "Bay Bridge", channel: "ABC7" },
  { id: "G8RIAgPxaMc", short: "San Francisco Skyline", channel: "ABC7" },
  { id: "k4M_fmPptxQ", short: "Hokkaido regional cameras", channel: "Japan SSDAI control" },
];
// Same params as the production cam player.
const CAM_VARS = { autoplay: 1, mute: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1 };
// Same params as production's music player (js/receiver.js createMusicPlayer), plus origin added when it is built.
const MUSIC_VARS = { autoplay: 1, controls: 0, disablekb: 1, fs: 0, iv_load_policy: 3, modestbranding: 1, rel: 0, playsinline: 1 };
export const MIX_NCT = "nCtOCLv6eFY"; // MIXES[0] in js/data.js, 141 min (round-1 B)
export const MIX_SHORT = "wJ0qLG0tEuc"; // 68 min acoustic mix, played with web-only cams on production Dec 4
export const MUSIC_MIX = MIX_NCT;
/* Music config: style (box css class), mix, vol (setVolume then unMute; muted: setVolume(0) then mute), order
   (first: music PLAYING, then `lead` ms, then the cam; camfirst / pause: see header), lead, delay, tiny. */
const music = (style, mix, extra = {}) => ({ style, mix, vol: 60, muted: false, order: "first", lead: 3000, delay: 0, tiny: false, ...extra });
const CAMV = { host: HOST_YT, origin: false, hd: false, freshEach: false };
export const VARIANTS_1 = [
  { key: "A", label: "baseline", host: HOST_YT, origin: false, music: null, hd: false, freshEach: false },
  { key: "B", label: "music", host: HOST_YT, origin: false, music: music("visible", MIX_NCT, { vol: 50, lead: 600 }), hd: false, freshEach: false },
  { key: "C", label: "hd720", host: HOST_YT, origin: false, music: null, hd: true, freshEach: false },
  { key: "D", label: "nocookie+origin", host: HOST_NOCOOKIE, origin: true, music: null, hd: false, freshEach: false },
  { key: "E", label: "fresh+nudge", host: HOST_YT, origin: false, music: null, hd: false, freshEach: true },
];
export const VARIANTS_2 = [
  { key: "N", label: "no music", ...CAMV, music: null },
  { key: "P", label: "prod mirror", ...CAMV, music: music("prodhidden", MIX_SHORT) },
  { key: "H", label: "hidden, long mix", ...CAMV, music: music("prodhidden", MIX_NCT) },
  { key: "F", label: "cam first", ...CAMV, music: music("prodhidden", MIX_NCT, { order: "camfirst", delay: 2000 }) },
  { key: "Z", label: "pause during load", ...CAMV, music: music("prodhidden", MIX_NCT, { order: "pause", delay: 1500 }) },
  { key: "U", label: "muted music", ...CAMV, music: music("prodhidden", MIX_NCT, { vol: 0, muted: true }) },
  { key: "T", label: "tiny/offscreen", ...CAMV, music: music("offscreen", MIX_NCT, { tiny: true }) },
];
export const SET = new URLSearchParams(location.search).get("set") === "1" ? 1 : 2;
export const VARIANTS = SET === 1 ? VARIANTS_1 : VARIANTS_2;
const NAMESPACE = "urn:x-cast:com.windowseat";
const CAF_URL = "https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js";
const YT_URL = "https://www.youtube.com/iframe_api";
const STATE_NAMES = { "-1": "UNSTARTED", 0: "ENDED", 1: "PLAYING", 2: "PAUSED", 3: "BUFFERING", 5: "CUED" };
const YS = { UNSTARTED: -1, ENDED: 0, PLAYING: 1, PAUSED: 2, BUFFERING: 3, CUED: 5 };
const ERROR_TEXT = { 2: "bad parameter", 5: "HTML5 player error", 100: "not found or private", 101: "embedding not allowed", 150: "embedding not allowed", 153: "client identity / Referer missing" };
const VID_RE = /^[A-Za-z0-9_-]{11}$/;
const TICK_MS = 500;
const PLAY_FRESH_MS = 2500; // PLAYING counts while the playhead moved this recently
const HD_CHECK_MS = 4000; // variant C: not PLAYING by now, ask for hd720 once
const NUDGE_MS = 3500; // variant E: not PLAYING by now, playVideo() once
const MUSIC_WAIT_MS = 6000; // music-first: the settle starts at music PLAYING, or after this long if it never gets there
const CAM_WAIT_MS = 10000; // camfirst / pause: the music starts or resumes after this long if the cam never plays
const ALIVE_FRESH_MS = 1200; // "alive" = PLAYING and the playhead moved this recently (LOST check)
const LOST_MS = 4000; // played once, then not alive for the last 4s of the slot (or half the slot if shorter): LOST
const CAF_READY_WAIT_MS = 10000;
const WRONG_APP_STOP_MS = 5000;
const PAUSE_STOP_DELAY_MS = 600;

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
const SLOT_MS = msParam("slotMs", SET === 1 ? 30000 : 18000);
const VARIANT_PARAM = String(PARAMS.get("variant") || "").toUpperCase();
const ACTIVE_VARIANTS = VARIANTS.filter((v) => !VARIANT_PARAM || v.key === VARIANT_PARAM);
const RUN_VARIANTS = ACTIVE_VARIANTS.length ? ACTIVE_VARIANTS : VARIANTS; // an unknown ?variant= runs everything
const VID_PARAM = VID_RE.test(PARAMS.get("vid") || "") ? PARAMS.get("vid") : "";
const CAMS_2 = [CAMS[0], CAMS[2], CAMS[3], CAMS[4]]; // Mori Point, Bay Bridge, SF Skyline, Hokkaido (control)
export const RUN_CAMS = VID_PARAM ? [CAMS.find((c) => c.id === VID_PARAM) || { id: VID_PARAM, short: VID_PARAM.slice(0, 6), channel: "" }] : SET === 1 ? CAMS : CAMS_2;
const SLOTS = RUN_VARIANTS.flatMap((v) => RUN_CAMS.map((cam) => ({ v, cam })));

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
  vid: "",
  prevVid: "",
  state: null,
  stateAt: 0,
  loaded: null,
  curTime: null,
  reportedVid: "",
  maxLoaded: 0,
  errorCode: null,
  errorAt: 0,
  otherSeen: false, // the player reported a video that is neither this cam nor the previous one (an ad)
  confirmed: false, // PLAYING on this cam's own id with a moving playhead, at least once
  loadAt: 0,
  lastProgressAt: 0,
  lastPlayAdvanceAt: 0,
  lastAliveAt: 0,
  lost: false,
  musicFired: false,
  firstPlayingMs: null,
  trace: [],
  verdict: "STARTING",
  verdictKey: "loading",
  paused: false,
  autoplayBlocked: false,
  startupError: "",
  wrongApp: "",
  playerReady: false,
};
const cy = { i: -1, done: false, started: false, endAt: 0, results: [] }; // i: index into SLOTS (-1: none yet)
const dbg = { caf: DEBUG ? "debug (off)" : "loading", appId: "?", keepalive: "-", yt: "loading", senders: 0, rx: 0, tx: 0, lastIn: "none", lastSendFail: "", lastLeft: "", error: "" };
const events = [];
function castEvent(text) {
  events.push({ t: hhmmss(), text: String(text).slice(0, 100) });
  if (events.length > 20) events.shift();
  if (DEBUG) console.log("[bl27]", text);
}
const stateName = (n) => (n === null || n === undefined ? "-" : STATE_NAMES[String(n)] || `STATE ${n}`);
const errorLabel = (code) => `${code}${ERROR_TEXT[code] ? ` ${ERROR_TEXT[code]}` : ""}`;
const curSlot = () => (cy.i >= 0 ? SLOTS[cy.i] : null);

/* ---------------------------------------------------------------- telemetry */

initTelemetry({
  surface: "receiver",
  build: BUILD,
  castSessionId: () => quietly(() => context.getApplicationData().sessionId),
});

const sentLog = []; // what this page asked telemetry to record (test hook, last 300)
/* One event name (ssdai_experiment, already allow-listed) with exp:"bl27". No titles, no free text. */
function emit(phase, extra = {}) {
  const props = { exp: EXPERIMENT, phase, build: BUILD, slot_ms: SLOT_MS, ...extra };
  sentLog.push(props);
  if (sentLog.length > 300) sentLog.shift();
  capture("ssdai_experiment", props);
}

/* ---------------------------------------------------------------- verdict */

/** Live verdict for the strip: [key, text]. Success needs PLAYING on this cam's own video and a moving playhead. */
export function computeVerdict(r, now = Date.now()) {
  if (r.wrongApp) return ["error", `WRONG APP ${r.wrongApp} (experiment is for ${TEST_APP_ID} only)`];
  if (r.startupError) return ["error", `NO PLAYER (${r.startupError})`];
  if (!r.playerReady) return ["loading", "STARTING (waiting for CAF and the YouTube player)"];
  const other = !!r.reportedVid && r.reportedVid !== r.vid && r.reportedVid !== r.prevVid;
  if (r.errorCode !== null && !(r.lastPlayAdvanceAt > r.errorAt)) return ["error", `ERROR ${errorLabel(r.errorCode)}`];
  if (r.autoplayBlocked && r.state !== YS.PLAYING) return ["error", "AUTOPLAY BLOCKED"];
  if (other && (r.state === YS.PLAYING || r.state === YS.BUFFERING)) return ["other", `OTHER VIDEO ${r.reportedVid}`];
  const idle = Math.round((now - (r.lastProgressAt || r.loadAt || now)) / 1000);
  if (r.state === YS.PLAYING) {
    if (r.curTime === null) return ["playing", "PLAYING"];
    if (r.lastPlayAdvanceAt && now - r.lastPlayAdvanceAt <= PLAY_FRESH_MS) return ["playing", "PLAYING"];
    const since = now - Math.max(r.lastPlayAdvanceAt || 0, r.stateAt || 0);
    if (since >= STALL_MS) return ["stall", `STALL (PLAYING, playhead frozen ${Math.round(since / 1000)}s)`];
    return ["starting", "PLAYING (checking playhead)"];
  }
  const waiting = r.state === YS.BUFFERING || r.state === YS.UNSTARTED || r.state === null || r.state === YS.CUED;
  if (waiting) {
    const lf = r.loaded === null ? "n/a" : r.loaded === 0 ? "0" : r.loaded.toFixed(2);
    if (now - (r.lastProgressAt || r.loadAt || now) >= STALL_MS) return ["stall", `STALL (${stateName(r.state)}, loaded ${lf}, ${idle}s)`];
    return ["loading", `LOADING (${stateName(r.state)}, ${Math.round((now - (r.loadAt || now)) / 1000)}s)`];
  }
  if (r.state === YS.PAUSED) return ["other", r.paused ? "PAUSED (phone)" : "PAUSED"];
  return ["other", stateName(r.state)];
}

/** The slot's final one-letter verdict: ever confirmed playing wins, then an error on this id, then another video. */
export function finalVerdict(r) {
  if (r.confirmed) return r.lost ? "LOST" : "PLAYING"; // LOST: it played, then was not alive for the last 4s of the slot
  if (r.errorCode !== null) return "ERROR";
  if (r.otherSeen) return "OTHER";
  return "STALL";
}

/* ---------------------------------------------------------------- player readout */

let camPlayer = null;
let camReady = false;
let camSeq = 0;

function refreshReportedVid() {
  if (!camPlayer) return;
  const rv = quietly(() => camPlayer.getVideoData().video_id);
  x.reportedVid = typeof rv === "string" ? rv : "";
}

/** This slot's own cam (not a leftover from the previous load). An empty id is only trusted on the first cam of a fresh player. */
function isThisCam() {
  if (x.reportedVid) return x.reportedVid === x.vid;
  return !x.prevVid;
}

function recordState(st, via) {
  x.state = st;
  x.stateAt = Date.now();
  const ms = x.loadAt ? Date.now() - x.loadAt : 0;
  x.trace.push(`${st}@${ms}`);
  if (x.trace.length > 40) x.trace.shift();
  if (st === YS.PLAYING && x.firstPlayingMs === null && isThisCam()) {
    x.firstPlayingMs = ms;
    camFirstPlaying();
  }
  castEvent(`state ${stateName(st)} (${via})`);
}

function readPlayer() {
  if (!camPlayer || !camReady) return;
  const now = Date.now();
  refreshReportedVid();
  const mine = isThisCam();
  if (x.reportedVid && !mine && x.reportedVid !== x.prevVid && (x.state === YS.PLAYING || x.state === YS.BUFFERING)) x.otherSeen = true;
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
    if (x.state === YS.PLAYING && (t === null || x.lastPlayAdvanceAt >= x.stateAt)) x.confirmed = true;
    if (camAlive(now, t)) x.lastAliveAt = now;
  }
  x.loaded = loaded;
  x.curTime = t;
}

/** Alive: PLAYING on this cam's own video. If a playhead has ever been reported, it must have moved in the last 1.2s. */
function camAlive(now, t) {
  if (!isThisCam() || x.state !== YS.PLAYING) return false;
  const seenTime = t !== null || x.curTime !== null || !!x.lastPlayAdvanceAt;
  if (seenTime) return !!x.lastPlayAdvanceAt && now - x.lastPlayAdvanceAt <= ALIVE_FRESH_MS;
  return true;
}

function update(reason) {
  readPlayer();
  const [key, text] = computeVerdict(x);
  const changed = key !== x.verdictKey;
  x.verdictKey = key;
  x.verdict = text;
  if (changed) {
    castEvent(`verdict ${text}`);
    broadcast();
  }
  render();
}

function pauseLine() {
  if (!x.paused) return "";
  if (pt.phase === "running" || pt.phase === "warning") return `paused | ${pt.phase === "warning" ? "WARNING, " : ""}ends in ${mmss(pt.endAt - Date.now())}`;
  return `paused | timer ${pt.phase}`;
}

const qualityNow = () => quietly(() => camPlayer.getPlaybackQuality()) || "n/a";
const levelsNow = () => {
  const l = quietly(() => camPlayer.getAvailableQualityLevels());
  return Array.isArray(l) ? l.map(String) : null;
};

function render() {
  const v = $("bl-verdict");
  const el = $("bl-lines");
  if (!v || !el) return;
  if (cy.done) {
    v.hidden = true;
    el.hidden = true;
    return renderSummary();
  }
  const sl = curSlot();
  v.textContent = x.verdict;
  v.className = `v-${x.verdictKey}`;
  const lf = x.loaded === null ? "n/a" : x.loaded.toFixed(3);
  const err = x.errorCode === null ? "none" : `${errorLabel(x.errorCode)} at ${Math.round((x.errorAt - x.loadAt) / 1000)}s`;
  const lv = levelsNow();
  const ev = events[events.length - 1];
  const lines = [];
  if (sl) {
    const left = Math.max(0, Math.round((cy.endAt - Date.now()) / 1000));
    lines.push(`VARIANT ${sl.v.key} ${sl.v.label} | cam ${(cy.i % RUN_CAMS.length) + 1} of ${RUN_CAMS.length} | slot ${left}s left`);
    lines.push(`${x.vid} ${sl.cam.short}${x.reportedVid && x.reportedVid !== x.vid && x.reportedVid !== x.prevVid ? ` (player reports ${x.reportedVid})` : ""}`);
  } else lines.push("VARIANT - | waiting for the player", "-");
  lines.push(`state ${stateName(x.state)} ${x.state === null ? "" : x.state} | loaded ${lf} (max ${x.maxLoaded.toFixed(3)}) | t ${x.curTime === null ? "n/a" : x.curTime.toFixed(1)}`.replace("  ", " "));
  lines.push(`${x.verdict} | first PLAYING ${x.firstPlayingMs === null ? "never" : `${x.firstPlayingMs} ms`}`);
  lines.push(`last onError ${err}${x.otherSeen ? " | other video seen" : ""}`);
  lines.push(`quality ${qualityNow()} | available ${lv ? (lv.length ? lv.join(" ") : "none") : "n/a"}`);
  if (sl) lines.push(musicLine(sl.v.music));
  lines.push("");
  if (sl) lines.push(`config set ${SET} | host ${sl.v.host.replace("https://", "")} | origin ${sl.v.origin ? "location.origin" : "none"} | music ${sl.v.music ? "on" : "off"}`);
  lines.push(`BL-27 EXPERIMENT ${BUILD}`);
  lines.push(`app ${dbg.appId} | CAF ${dbg.caf} | YT ${dbg.yt} | keepalive ${dbg.keepalive}`);
  lines.push(`senders ${dbg.senders} | rx ${dbg.rx} tx ${dbg.tx} | last in ${dbg.lastIn}`);
  if (dbg.lastSendFail) lines.push(`send failed: ${dbg.lastSendFail}`);
  if (dbg.lastLeft) lines.push(`sender left: ${dbg.lastLeft}`);
  const pl = pauseLine();
  if (pl) lines.push(pl);
  if (x.trace.length) lines.push(`states ${x.trace.slice(-8).join(" ")}`);
  if (ev) lines.push(`ev ${ev.t} ${ev.text}`);
  if (dbg.error) lines.push(`page error: ${dbg.error}`);
  el.textContent = lines.join("\n");
}

/* ---------------------------------------------------------------- players */

function destroyCam() {
  const old = camPlayer;
  camPlayer = null;
  camReady = false;
  if (old) quietly(() => old.destroy());
  for (const d of Array.from($("cam").children)) d.remove(); // the iframe (or the div the player never replaced)
}

let musicPlayer = null;
let musicState = null;
let musicEverPlayed = false;
let musicStartAt = 0;
let musicFirstMs = null; // ms from the music's basis (its creation, or the slot start for camfirst) to its first PLAYING
let musicFirstAt = 0;
let musicErr = null;
let musicTinyAsked = false;
function destroyMusic() {
  const old = musicPlayer;
  musicPlayer = null;
  musicState = null;
  musicEverPlayed = false;
  musicFirstMs = null;
  musicFirstAt = 0;
  musicErr = null;
  musicTinyAsked = false;
  if (old) quietly(() => old.destroy());
  for (const d of Array.from($("music").children)) d.remove();
  $("music").className = "";
}

/** The strip line: music: state N | PLAYING at X s | mix <short id> | style <name>, or music: off. */
function musicLine(mu) {
  if (!mu) return "music: off";
  const st = musicPlayer ? quietly(() => musicPlayer.getPlayerState()) : null;
  const n = typeof st === "number" ? st : musicState;
  return `music: state ${n === null || n === undefined ? "-" : n} | PLAYING at ${musicFirstMs === null ? "never" : `${(musicFirstMs / 1000).toFixed(1)} s`} | mix ${mu.mix.slice(0, 6)} | style ${mu.style}`;
}

/** The music player: production's (nocookie host, origin, production vars, loadVideoById after onReady, setVolume then
    unMute). `done` (music-first) is called MUSIC settle ms after the first PLAYING, or after MUSIC_WAIT_MS. basis is
    "music_start" or "slot_start" (what musicFirstMs counts from). */
function startMusic(mu, done, basis = "music_start") {
  destroyMusic();
  const div = document.createElement("div");
  div.id = "music-player";
  $("music").className = `m-${mu.style}`;
  $("music").append(div);
  musicStartAt = Date.now();
  const t0 = basis === "slot_start" ? x.loadAt : musicStartAt;
  let armed = false;
  const arm = () => {
    if (armed || !done) return;
    armed = true;
    setTimeout(done, mu.lead);
  };
  if (done) setTimeout(arm, MUSIC_WAIT_MS);
  castEvent(`music player start (${mu.style}, ${mu.mix.slice(0, 6)})`);
  const size = mu.style === "offscreen" ? 200 : 356;
  const me = new window.YT.Player("music-player", {
    host: HOST_NOCOOKIE,
    width: size,
    height: 200,
    playerVars: { ...MUSIC_VARS, origin: location.origin },
    events: {
      onReady: () => {
        if (me !== musicPlayer) return;
        quietly(() => me.setVolume(mu.vol));
        quietly(() => (mu.muted ? me.mute() : me.unMute()));
        quietly(() => me.loadVideoById({ videoId: mu.mix, startSeconds: 0 }));
      },
      onStateChange: (e) => {
        if (me !== musicPlayer) return;
        musicState = fin(e && e.data);
        if (musicState === YS.PLAYING) {
          if (!musicEverPlayed) {
            musicEverPlayed = true;
            musicFirstAt = Date.now();
            musicFirstMs = musicFirstAt - t0;
            if (mu.tiny && !musicTinyAsked) {
              musicTinyAsked = true;
              castEvent('music setPlaybackQuality tiny');
              quietly(() => me.setPlaybackQuality("tiny"));
            }
          }
          arm();
        }
      },
      onError: (e) => {
        if (me !== musicPlayer) return;
        musicErr = e && e.data !== undefined ? e.data : "?";
        castEvent(`music onError ${musicErr}`);
      },
    },
  });
  musicPlayer = me;
}

/** camfirst: start the music; pause: resume it. Once per slot, from the cam's first PLAYING (+delay) or the 10s fallback. */
function fireMusic(sl, g) {
  const mu = sl.v.music;
  if (!mu || g !== slotGen || x.musicFired) return;
  x.musicFired = true;
  cancelMusicFallback();
  if (mu.order === "camfirst") startMusic(mu, null, "slot_start");
  else if (mu.order === "pause") {
    castEvent("music resume");
    sl.musicResumed = false;
    quietly(() => musicPlayer && musicPlayer.playVideo());
    const t0 = Date.now();
    const tick = () => {
      if (g !== slotGen) return;
      const st = musicPlayer ? fin(quietly(() => musicPlayer.getPlayerState())) : null;
      if (st === YS.PLAYING) {
        sl.musicResumed = true;
        musicResumedAt = Date.now();
        musicState = st;
        return;
      }
      if (Date.now() - t0 < 1500) later(tick, 50);
    };
    tick();
  }
}
function camFirstPlaying() {
  const sl = curSlot();
  const mu = sl && sl.v.music;
  if (!mu || (mu.order !== "camfirst" && mu.order !== "pause")) return;
  const g = slotGen;
  cancelMusicFallback(); // a real PLAYING on this cam replaces the 10s fallback, so a 9s play still gets the full delay
  later(() => fireMusic(sl, g), mu.delay);
}

function createCam(v, videoId) {
  const curSlotGen = slotGen;
  const div = document.createElement("div");
  div.id = `cam-player-${++camSeq}`;
  $("cam").append(div);
  camReady = false;
  x.playerReady = false;
  const cfg = {
    host: v.host,
    width: "100%",
    height: "100%",
    playerVars: v.origin ? { ...CAM_VARS, origin: location.origin } : { ...CAM_VARS },
    events: {
      onReady: () => {
        if (me !== camPlayer || x.wrongApp) return;
        camReady = true;
        x.playerReady = true;
        clearTimeout(ytDeadline);
        x.startupError = "";
        dbg.yt = "ready";
        quietly(() => me.mute());
        if (!v.freshEach) loadVid();
        armSlotTimers(v, curSlotGen);
        update("ready");
      },
      onStateChange: (e) => {
        if (me !== camPlayer || !camReady) return;
        refreshReportedVid();
        const st = fin(e && e.data);
        if (st !== null && st !== x.state) recordState(st, "event");
        update("state");
      },
      onError: (e) => {
        if (me !== camPlayer) return;
        const code = e && e.data !== undefined ? e.data : "?";
        const rv = quietly(() => me.getVideoData().video_id);
        castEvent(`onError ${code}${rv ? ` on ${rv}` : ""}`);
        if (!(rv && rv !== x.vid && rv !== x.prevVid)) {
          x.errorCode = code;
          x.errorAt = Date.now();
        }
        update("error");
      },
      onAutoplayBlocked: () => {
        if (me !== camPlayer) return;
        x.autoplayBlocked = true;
        castEvent("autoplay blocked");
        update("autoplay");
      },
    },
  };
  if (videoId) cfg.videoId = videoId; // variant E: constructed with the video, no loadVideoById
  const me = new window.YT.Player(div.id, cfg);
  camPlayer = me;
}

/* Variant C and E one-shot checks run from the moment the player is ready (a slow onReady must not skip them). */
function armSlotTimers(v, g) {
  if (v.hd) {
    later(() => {
      if (g !== slotGen || !camReady || x.state === YS.PLAYING || x.hdAsked) return;
      x.hdAsked = true;
      castEvent("setPlaybackQuality hd720");
      quietly(() => camPlayer.setPlaybackQuality("hd720"));
    }, HD_CHECK_MS);
  }
  if (v.freshEach) {
    later(() => {
      if (g !== slotGen || !camReady || x.state === YS.PLAYING || x.nudged || x.paused) return;
      x.nudged = true;
      castEvent("playVideo nudge");
      quietly(() => camPlayer.playVideo());
    }, NUDGE_MS);
  }
}

function loadVid() {
  const sl = curSlot();
  if (!sl || !camReady) return;
  castEvent(`load ${sl.cam.id}`);
  if (x.paused) return quietly(() => camPlayer.cueVideoById(sl.cam.id));
  if (sl.v.hd) quietly(() => camPlayer.loadVideoById({ videoId: sl.cam.id, suggestedQuality: "hd720" }));
  else quietly(() => camPlayer.loadVideoById(sl.cam.id));
}

/* ---------------------------------------------------------------- the variants x cams run */

let ytDeadline = 0;
let ytStarted = false;
let slotTimers = [];
let slotGen = 0;
let musicFallbackTimer = 0;
let musicResumedAt = 0;
const later = (fn, ms) => slotTimers.push(setTimeout(fn, ms));
const clearSlotTimers = () => {
  slotTimers.forEach(clearTimeout);
  slotTimers = [];
  cancelMusicFallback();
};
function cancelMusicFallback() {
  if (musicFallbackTimer) clearTimeout(musicFallbackTimer);
  musicFallbackTimer = 0;
}
function armMusicFallback(sl, g) {
  cancelMusicFallback();
  musicFallbackTimer = setTimeout(() => fireMusic(sl, g), CAM_WAIT_MS);
}

function startRun() {
  if (cy.started || x.wrongApp) return;
  cy.started = true;
  startSlot(0);
}

function startSlot(i) {
  cy.i = i;
  const g = ++slotGen;
  clearSlotTimers();
  const sl = SLOTS[i];
  const mu = sl.v.music;
  const first = i === 0 || SLOTS[i - 1].v.key !== sl.v.key;
  sl.fresh = first || sl.v.freshEach;
  sl.musicActive = !!mu;
  musicResumedAt = 0;
  if (sl.fresh) destroyCam();
  if ((first && !mu) || (mu && mu.order === "camfirst")) destroyMusic(); // camfirst: a new music player every slot
  resetSlotState(sl);
  x.loadAt = Date.now();
  x.lastProgressAt = x.loadAt;
  cy.endAt = x.loadAt + SLOT_MS;
  const go = () => g === slotGen && beginSlot(sl, g);
  if (first && mu && mu.order !== "camfirst") startMusic(mu, go);
  else go();
}

function resetSlotState(sl) {
  Object.assign(x, {
    vid: sl.cam.id,
    prevVid: cy.i > 0 ? SLOTS[cy.i - 1].cam.id : "",
    state: null, stateAt: 0, loaded: null, curTime: null, reportedVid: "", maxLoaded: 0, errorCode: null, errorAt: 0,
    otherSeen: false, confirmed: false, firstPlayingMs: null, trace: [], autoplayBlocked: false, lastPlayAdvanceAt: 0,
    nudged: false, hdAsked: false, lastAliveAt: 0, lost: false, musicFired: false,
  });
}

function beginSlot(sl, g) {
  resetSlotState(sl);
  x.loadAt = Date.now();
  x.lastProgressAt = x.loadAt;
  x.verdictKey = "";
  cy.endAt = x.loadAt + SLOT_MS;
  later(() => g === slotGen && endSlot(), SLOT_MS);
  const startCam = () => {
    if (g !== slotGen) return;
    if (sl.fresh) createCam(sl.v, sl.v.freshEach ? sl.cam.id : "");
    else {
      loadVid();
      armSlotTimers(sl.v, g); // a reused player is already ready
    }
    update("slot_start");
  };
  const mu = sl.v.music;
  if (mu && (mu.order === "camfirst" || mu.order === "pause")) {
    armMusicFallback(sl, g); // cancelled if this cam reaches PLAYING first
    if (mu.order === "pause") {
      castEvent("music pause (cam load)");
      sl.musicPausedLoad = false;
      quietly(() => musicPlayer && musicPlayer.pauseVideo());
      const t0 = Date.now();
      const tick = () => {
        if (g !== slotGen) return;
        const st = musicPlayer ? fin(quietly(() => musicPlayer.getPlayerState())) : null;
        if (st === YS.PAUSED || st === YS.CUED) {
          sl.musicPausedLoad = true;
          musicState = st;
          return startCam();
        }
        if (Date.now() - t0 >= 800) return startCam(); // do not hold the cam forever if pause never reports
        later(tick, 50);
      };
      tick();
      return;
    }
  }
  startCam();
}

/* The slot is over: record the final verdict (even after a stall or error: the full hold was kept so the strip could be
   read), tell telemetry, then start the next slot or show the summary. */
function endSlot() {
  update("slot_end");
  const sl = curSlot();
  const now = Date.now();
  refreshReportedVid();
  const camAliveEnd = camAlive(now, fin(quietly(() => camPlayer && camPlayer.getCurrentTime())));
  x.lost = x.confirmed && now - x.lastAliveAt >= Math.min(LOST_MS, SLOT_MS / 2);
  const mu = sl.v.music;
  const mPl = musicPlayer;
  const mState = mPl ? fin(quietly(() => mPl.getPlayerState())) ?? musicState : null;
  const mMuted = mPl ? quietly(() => mPl.isMuted()) : undefined;
  const mLevels = mPl ? quietly(() => mPl.getAvailableQualityLevels()) : undefined;
  const lv = levelsNow();
  const dur = fin(quietly(() => camPlayer.getDuration()));
  const live = quietly(() => camPlayer.getVideoData().isLive);
  const res = {
    i: cy.i,
    variant: sl.v.key,
    id: sl.cam.id,
    short: sl.cam.short,
    verdict: finalVerdict(x),
    firstPlayingMs: x.firstPlayingMs,
    maxLoaded: x.maxLoaded,
    error: x.errorCode,
    quality: qualityNow(),
    levels: lv,
    duration: dur,
    isLive: typeof live === "boolean" ? live : null,
    lost: x.lost,
  };
  cy.results.push(res);
  emit("slot", {
    variant: sl.v.key,
    vid: CAMS.some((c) => c.id === sl.cam.id) ? sl.cam.id : "custom", // an arbitrary ?vid= is never sent
    verdict: res.verdict,
    first_playing_ms: res.firstPlayingMs === null ? undefined : res.firstPlayingMs,
    loaded_frac_max: Math.round(res.maxLoaded * 1000) / 1000,
    err: res.error === null ? undefined : res.error,
    states: x.trace.slice(-24).join(","),
    quality_end: res.quality,
    levels_n: lv ? lv.length : undefined,
    levels: lv ? lv.join(" ") : undefined,
    duration: res.duration === null ? undefined : Math.round(res.duration),
    is_live: res.isLive === null ? undefined : res.isLive,
    music_active: !!sl.musicActive && musicEverPlayed,
    music_requested: !!sl.musicActive,
    set: SET,
    music_state_end: mState === null ? undefined : mState,
    music_first_playing_ms: musicFirstMs === null || !mu ? undefined : musicFirstMs,
    music_ms_basis: mu ? (mu.order === "camfirst" ? "slot_start" : "music_start") : undefined, // music_start (sustained music) or slot_start (camfirst)
    cam_state_end: x.state === null ? undefined : x.state,
    cam_alive_end: camAliveEnd,
    lost_after_music: x.lost && !!mu && musicEverPlayed && (mu.order === "pause"
      ? !!sl.musicResumed && musicResumedAt && x.lastAliveAt >= musicResumedAt
      : musicFirstAt && musicFirstAt <= x.lastAliveAt + ALIVE_FRESH_MS),
    music_style: mu ? mu.style : undefined,
    music_mix: mu ? mu.mix : undefined,
    music_muted: mu ? (typeof mMuted === "boolean" ? mMuted : mu.muted) : undefined,
    music_paused_during_load: !!sl.musicPausedLoad,
    music_resumed: mu && mu.order === "pause" ? !!sl.musicResumed : undefined,
    music_err: musicErr === null ? undefined : musicErr,
    music_quality_end: mu && mPl ? quietly(() => mPl.getPlaybackQuality()) || "n/a" : undefined,
    music_levels_n: Array.isArray(mLevels) ? mLevels.length : undefined,
    nudged: x.nudged,
    hd_asked: x.hdAsked,
    autoplay_blocked: x.autoplayBlocked,
    fresh_player: !!sl.fresh,
    host: sl.v.host,
    origin_set: sl.v.origin,
  });
  if (cy.i + 1 < SLOTS.length) return startSlot(cy.i + 1);
  finishRun();
}

export function cell(r) {
  if (!r) return "-";
  if (r.verdict === "PLAYING") return `P ${r.firstPlayingMs === null ? "?" : (r.firstPlayingMs / 1000).toFixed(1)}s`;
  if (r.verdict === "LOST") return `L${r.firstPlayingMs === null ? "?" : (r.firstPlayingMs / 1000).toFixed(1)}s`;
  if (r.verdict === "ERROR") return `E${r.error}`;
  return r.verdict === "OTHER" ? "O" : "S";
}
export function tally(results) {
  const t = { P: 0, L: 0, S: 0, E: 0, O: 0 };
  for (const r of results) t[r.verdict === "PLAYING" ? "P" : r.verdict === "LOST" ? "L" : r.verdict === "ERROR" ? "E" : r.verdict === "OTHER" ? "O" : "S"]++;
  return t;
}
const tallyText = (t) => Object.entries(t).filter(([, n]) => n).map(([k, n]) => `${k}${n}`).join(" ") || "-";

function finishRun() {
  cy.done = true;
  clearSlotTimers();
  destroyMusic();
  const rows = RUN_VARIANTS.map((v) => cy.results.filter((r) => r.variant === v.key));
  emit("summary", {
    set: SET,
    variants: RUN_VARIANTS.map((v) => v.key).join(""),
    vids: RUN_CAMS.map((c) => (CAMS.some((k) => k.id === c.id) ? c.id : "custom")).join(","),
    cells: rows.map((r, i) => `${RUN_VARIANTS[i].key}:${r.map(cell).join("/")}`).join(" "),
    tallies: rows.map((r, i) => `${RUN_VARIANTS[i].key}:${tallyText(tally(r))}`).join(" "),
  });
  castEvent("run done");
  broadcast();
  render();
}

let summaryBuilt = false;
function renderSummary() {
  if (summaryBuilt) return;
  summaryBuilt = true;
  const strip = $("bl-strip");
  const box = $("bl-summary");
  if (!strip || !box) return;
  document.body.classList.add("summary");
  strip.classList.add("summary");
  box.hidden = false;
  box.textContent = "";
  const h = document.createElement("div");
  h.id = "bl-sum-head";
  h.textContent = `RUN DONE | set ${SET} | slot ${Math.round(SLOT_MS / 1000)}s | ${BUILD} | app ${dbg.appId}`;
  box.append(h);
  const table = document.createElement("table");
  const head = table.createTHead().insertRow();
  const th = (text) => {
    const c = document.createElement("th");
    c.textContent = text;
    head.append(c);
  };
  th("variant");
  for (const c of RUN_CAMS) th(`${c.short}\n${c.id}`);
  th("tally");
  const body = table.createTBody();
  for (const v of RUN_VARIANTS) {
    const row = body.insertRow();
    row.dataset.variant = v.key;
    const rs = cy.results.filter((r) => r.variant === v.key);
    row.insertCell().textContent = `${v.key} ${v.label}`;
    RUN_CAMS.forEach((c) => {
      const r = rs.find((q) => q.id === c.id);
      const td = row.insertCell();
      td.textContent = cell(r);
      td.className = r ? `c-${cell(r)[0].toLowerCase()}` : "";
    });
    row.insertCell().textContent = tallyText(tally(rs));
  }
  box.append(table);
  const legend = document.createElement("div");
  legend.id = "bl-legend";
  legend.textContent = "P <s> = played, first PLAYING | L <s> = played, then lost | S = stall | E<code> = error | O = other video";
  box.append(legend);
}

/* ---------------------------------------------------------------- YouTube API */

function startYouTube(why) {
  if (ytStarted || x.wrongApp) return;
  ytStarted = true;
  castEvent(`youtube start (${why})`);
  const previous = window.onYouTubeIframeAPIReady;
  window.onYouTubeIframeAPIReady = () => {
    if (typeof previous === "function") quietly(previous);
    dbg.yt = "api ready";
    try {
      startRun();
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

/* ---------------------------------------------------------------- pause (simplified production timer) */

const pt = { phase: "idle", endAt: 0, gen: 0 };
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
    broadcast();
    render();
  }, Math.min(PAUSE_WARN_MS, PAUSE_END_MS));
  ptEndTimer = setTimeout(() => {
    if (gen !== pt.gen || !x.paused) return;
    pt.phase = "ended";
    castEvent("pause timeout: stopping");
    send(undefined, { type: "pauseTimeout" });
    render();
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
function isExplicitDisconnect(event) {
  const reasons = quietly(() => window.cast.framework.system.DisconnectReason);
  const explicit = (reasons && reasons.REQUESTED_BY_SENDER) || "REQUESTED_BY_SENDER";
  return !!event && event.reason === explicit;
}

/* ---------------------------------------------------------------- Cast channel */

function snapshot() {
  const sl = curSlot();
  return {
    type: "state",
    build: BUILD,
    camId: x.vid,
    camTitle: "",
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
    list: { source: "experiment", cams: RUN_CAMS.length, mixes: 0 },
    debug: { strip: true, pause: pauseLine() || "-", caf: dbg.caf, cafError: dbg.caf === "FAILED" ? dbg.error : "", readyNs: "?", rx: dbg.rx, tx: dbg.tx, appState: "-", senders: dbg.senders, error: dbg.error || dbg.lastSendFail },
    bl27: { experiment: EXPERIMENT, variant: sl ? sl.v.key : null, vid: x.vid, state: x.state, stateName: stateName(x.state), loaded: x.loaded, error: x.errorCode, verdict: x.verdict, run: { i: cy.i, total: SLOTS.length, done: cy.done } },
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

/** Commands from the phone: only telemetry, getState, pause, keepPaused and stop do anything; cam and mix are ignored. */
function handle(raw, senderId) {
  const cmd = parseCommand(raw);
  if (!cmd) return;
  if (x.wrongApp && cmd.type !== "stop") return;
  switch (cmd.type) {
    case "telemetry":
      receiverTelemetryMessage(cmd, senderId);
      return;
    case "getState":
      return;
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
      castEvent(`ignored ${cmd.type}${cmd.silent ? " (silent)" : ""}`); // cam, mix, volume, next, config...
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

/* Running as any app other than the test app: no player, no replies, then stop. */
function refuseWrongApp(appId) {
  x.wrongApp = appId;
  castEvent(`WRONG APP ${appId}`);
  clearTimeout(ytDeadline);
  clearSlotTimers();
  destroyCam();
  destroyMusic();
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
    options.statusText = "Window Seat (BL-27 experiment)";
    options.customNamespaces = { [NAMESPACE]: cast.framework.system.MessageType.STRING };
    context.addEventListener(cast.framework.system.EventType.SENDER_CONNECTED, () => {
      dbg.senders = quietly(() => context.getSenders().length) ?? dbg.senders + 1;
      castEvent("sender connected");
      quietly(() => context.setApplicationState("Window Seat BL-27 experiment"));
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
      startYouTube("no CAF READY"); // app id unknown: run anyway for diagnosis; a later READY still checks it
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
if (SET === 2) document.body.classList.add("s2"); // set 2: the cam gets the full column height (production-like)
x.loadAt = Date.now();
x.lastProgressAt = x.loadAt;
render();

if (!DEBUG) {
  loadScript(CAF_URL).then(startCast, () => {
    dbg.caf = "load failed";
    castEvent("CAF load failed");
    startYouTube("CAF load failed");
    render();
  });
} else startYouTube("debug");

setInterval(() => update("tick"), TICK_MS);

Object.defineProperty(window, "__bl27Debug", {
  value: {
    get readout() { return { ...x, trace: x.trace.slice() }; },
    get strip() { return `${($("bl-verdict") || {}).textContent || ""}\n${($("bl-lines") || {}).textContent || ""}`; },
    get summary() { return ($("bl-summary") || {}).innerText || ""; },
    get verdict() { return x.verdict; },
    get verdictKey() { return x.verdictKey; },
    get pauseTimer() { return { phase: pt.phase, remainingMs: pt.endAt ? pt.endAt - Date.now() : null }; },
    get music() { return { state: musicState, firstMs: musicFirstMs, started: !!musicPlayer, set: SET }; },
    get run() { return { set: SET, i: cy.i, done: cy.done, results: cy.results.map((r) => ({ ...r })), slots: SLOTS.map((s) => `${s.v.key}:${s.cam.id}`) }; },
    dbg,
    events,
    telemetry: sentLog,
    slotMs: SLOT_MS,
    stallMs: STALL_MS,
    pause: { warnMs: PAUSE_WARN_MS, endMs: PAUSE_END_MS },
  },
});

if (DEBUG) {
  Object.defineProperty(window, "__bl27", {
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
