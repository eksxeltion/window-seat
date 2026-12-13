// Modes framework (docs/modes.md): a video mode (what is on screen) and a music mode (what plays over it).
// Shared by the phone (js/app.js, js/cast.js) and the TV (js/receiver.js). Pure helpers over MIXES and LIBRARY.
import { MIXES } from "./data.js";
import { LIBRARY } from "./config.js";

export const VIDEO_MODES = [
  { id: "live", label: "Live cams" },
  { id: "train", label: "Train ride" },
  { id: "drive", label: "Night drive" },
  { id: "fireplace", label: "Fireplace" },
];
export const MUSIC_MODES = [
  { id: "chill-rap", label: "Japanese chill rap" },
  { id: "anime-lofi", label: "Anime lo-fi" },
  { id: "holiday", label: "Holiday" },
];
/** Video modes this build lets people pick (when the Library has rows). */
export const ENABLED_VIDEO = ["live", "train", "drive", "fireplace"];
/** The music a video mode starts with unless the user chose a music mode themselves. A default with no in-rotation
 *  Library rows falls back to chill-rap (musicAfterVideo resolves it through effectiveMusicMode). */
export const DEFAULT_MUSIC = { live: "chill-rap", train: "anime-lofi", drive: "chill-rap", fireplace: "anime-lofi" };
export const isDecember = (now = new Date()) => now.getMonth() === 11;
/** The raw default of a window: Fireplace is Holiday in December, lo-fi otherwise. */
export const defaultMusic = (video, now = new Date()) => (video === "fireplace" && isDecember(now) ? "holiday" : DEFAULT_MUSIC[video] || "chill-rap");
/** What a window should play: its saved pick (Holiday only in December, silently), else its default. Raw: the Library may
 *  not have arrived yet, so content is not checked here (effectiveMusicMode does that). */
export const wantedMusic = (video, pick, now = new Date()) => (pick && (pick !== "holiday" || isDecember(now)) ? pick : defaultMusic(video, now));
export const DEFAULT_VIDEO = "live";
export const DEFAULT_MUSIC_MODE = "chill-rap";

export const START_MIN_S = 60; // a recording never starts before this
export const END_GUARD_S = 600; // ... and never later than this long before its end

const playable = (kind, mode) => LIBRARY.filter((r) => r.kind === kind && r.mode === mode && r.inRotation && r.embeddable);

/** Recorded videos of a mode that may play (in rotation and embeddable). */
export const videoRows = (mode) => playable("video", mode);

/** The music list of a mode in the shape of a mix: chill-rap is the Mixes tab; the others come from the Library. */
export function musicMixes(mode) {
  if (mode === DEFAULT_MUSIC_MODE) return MIXES;
  return playable("music", mode).map((r) => ({ id: r.id, title: r.title, en: r.title, minutes: r.durationMin || 60 }));
}

export function videoModeAvailable(mode) {
  if (mode === "live") return true;
  return ENABLED_VIDEO.includes(mode) && videoRows(mode).length > 0;
}
export const musicModeAvailable = (mode) => MUSIC_MODES.some((m) => m.id === mode) && (mode !== "holiday" || isDecember()) && musicMixes(mode).length > 0;

/** A stored or received mode that has no content falls back to live / chill-rap. */
export const effectiveVideoMode = (mode) => (videoModeAvailable(mode) ? mode : DEFAULT_VIDEO);
export const effectiveMusicMode = (mode) => (musicModeAvailable(mode) ? mode : DEFAULT_MUSIC_MODE);

/** Random start for a recording, in seconds: inside [60, duration - 600]. A video too short for that window (or of
 *  unknown length) starts at 0. */
export function startSeconds(durationMin, rand = Math.random) {
  const dur = Math.round(Number(durationMin) * 60);
  if (!Number.isFinite(dur) || dur <= 0) return 0;
  const hi = dur - END_GUARD_S;
  if (hi < START_MIN_S) return 0;
  return Math.floor(START_MIN_S + rand() * (hi - START_MIN_S));
}

/** A random id from ids, never avoidId when there is another one. */
export function randomOther(ids, avoidId, rand = Math.random) {
  const rest = ids.length > 1 ? ids.filter((id) => id !== avoidId) : ids;
  return rest.length ? rest[Math.floor(rand() * rest.length)] : null;
}

export const TRAIN_MIN_MINUTES = 30;
/** Rows worth picking next: known durations under 30 min are left out while any other row (30+ or unknown length) exists. */
export function preferLong(rows) {
  const ok = rows.filter((r) => !(Number(r.durationMin) > 0 && Number(r.durationMin) < TRAIN_MIN_MINUTES));
  return ok.length ? ok : rows;
}
