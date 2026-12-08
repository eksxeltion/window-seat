# BL-27 TV variant experiment (test app CEB296EE only)

Written by Claude Code, 2026-12-05 (round 1 build 2026-12-05.bl27, round 2 build 2026-12-05.bl27r2). Experiment, not a
production fix. Sections marked "(Claude Code)" were written by Claude Code; the round 1 grid and the PostHog comparison
are measurements copied from the TV run and PostHog by the operator (see their labels).

Two sets: round 2 (`?set=2`, the default) and round 1 (`?set=1`, variants A-E, documented below under "Round 1 variants").

## What it is
A separate receiver page, `receiver-bl27.html` with `js/receiver-bl27.js` and `css/receiver-bl27.css`, for the
unpublished test Cast app CEB296EE only. It runs 5 player variants (A-E) x 5 cams by itself, holds each cam for a full
slot, shows a big readout strip while it runs and a summary grid at the end. A bare cast to the test app with no taps is
enough. (This paragraph describes round 1; round 2 runs 7 variants x 4 cams, see below.)

Production receiver app 48BEB59E is untouched: `receiver.html`, `js/receiver.js`, `css/receiver.css`, `index.html`,
`js/app.js`, `js/config.js`, `js/data.js`, `sw.js` and `vercel.json` are byte-identical to origin/main, and so is the
earlier SSDAI experiment (`receiver-ssdai.html`). No header or rewrite rule is needed for the new page (it has the same
`<meta name="referrer" content="strict-origin-when-cross-origin">` as the other receivers). It reuses the already
allowed telemetry event `ssdai_experiment`, with `exp:"bl27"`; `js/telemetry.js` is unchanged.

## The problem
On the TV, live web-only (SSDAI, server-stitched ad) cams from ABC7 News Bay Area and Chamberlin Nature stall silently
(loaded fraction 0, no onError, state trace -1/3/-1/3) on the production receiver. Japan SSDAI cams play on the same TV
and build, and the failing ids play on the phone (youtube-nocookie + origin). Two independent diagnoses were written
(Claude: `/workspace/forge/bl27/diag_claude.md`, Gemini: `/workspace/forge/bl27/diag_gemini.md`); this page tests their
hypotheses side by side. PostHog shows the music player (a second YT.Player) was running both when Japan cams worked
(Dec 4) and when these failed (Dec 5), and the Dec 1 page `receiver-ssdai.html` (one cam player, youtube.com host, no
origin) played 8 SSDAI cams but never these ids.

## Round 1 results (TV run Dec 5 3:38 PM PT, source Stephane's TV, build 2026-12-05.bl27, set 1)
Grid (P = played, first PLAYING seconds; S = stall). Cams: Mori Point iQ7XJDXYSMo, Sharp Park lmec_rcEIL4, Bay Bridge
CXYr04BWvmc, SF Skyline G8RIAgPxaMc, Hokkaido k4M_fmPptxQ (control).

| variant | Mori | Sharp Park | Bay Bridge | SF Skyline | Hokkaido |
|---|---|---|---|---|---|
| A baseline (youtube.com, no origin, no music) | P 4.4 | P 1.6 | P 1.6 | P 1.7 | P 1.8 |
| B music (A + production-style music player started first) | S | S | S | S | S |
| C hd720 | P | P | P | P | P |
| D nocookie+origin | P | P | P | P | P |
| E fresh+nudge | P | P | P | P | P |

(C, D, E: P on all 5; their seconds were not recorded here.) In B every cam stalled, including the Hokkaido control:
cam state traces like -1/3/-1/3, loaded fraction 0 to 0.005, `autoplay_blocked` true on 4 of 5 slots, quality shrank to
medium/large. The music was PLAYING in all 5 slots (`music_active` true). B started the music once at the variant start
and kept it for all 5 cams: slot 1 loaded the cam 0.6 s after the music PLAYING, slots 2-5 reused the cam player with the
music already running for 30 s to 2 min. B music: mix nCtOCLv6eFY (141 min), nocookie host + origin, unMute +
setVolume(50), visible 356x200 box.

Conclusion for round 2: the web-only cams play fine without music in every host/quality/fresh-player config. The music
player's presence (in the way B ran it) is what breaks them. The question is which part of the coexistence matters.

## Production vs round 1 B (PostHog; receiver events, build 2026-12-02.37 on both days)
- Dec 4 19:07 PT, session 5e9446d1: a non-SSDAI cam was shown 19:07:20.8, the music reached PLAYING (mix wJ0qLG0tEuc)
  at 19:07:21.4 (0.6 s later), then web-only Japan cams played with the music running: Hiroshima YnCXegVqpKA first frame
  19:08:23, Hokkaido k4M_fmPptxQ shown 19:09:26 (loaded 0.93). Dec 4 mixes: EYAWYK4Eqxc (123 min), oByV7k9FTcw (77 min),
  wJ0qLG0tEuc (68 min, acoustic).
- Dec 5 09:44, 09:57 and 10:07 sessions: the music started first (mixes 36pepc9RDQg 180 min; nCtOCLv6eFY 141 min, twice),
  non-web-only cams played, ALL web-only cams (Chamberlin, ABC7, Teleport, UW, Ozolio) failed with loaded 0.0 while the
  music was PLAYING.
- Production music player: nocookie host + origin, autoplay 1, loaded by playMix() in onReady, applyAudio()
  (setVolume(volume) then unMute), CSS `#music` fixed at left 0 top 0, z-index 0, 356x200, opacity 0 (hidden behind the cam,
  still in the DOM); the production cam is full screen.
- Round 1 B differed from production in: a visible 356x200 box (production: opacity 0 behind the cam), mix nCtOCLv6eFY
  (Dec 4 played with the short mixes), the music started first and kept for 5 cams (Dec 4: the cam first, music 0.6 s
  later), unMute + setVolume(50) (production 60). Hokkaido played with music on Dec 4 (production) but stalled with music
  on Dec 5 (B).

## Round 2 variants (`?set=2`, the default) (Claude Code)
Music keeps running; what changes is how the two players coexist. Cams (4, in this order): iQ7XJDXYSMo Mori Point,
CXYr04BWvmc Bay Bridge, G8RIAgPxaMc SF Skyline, k4M_fmPptxQ Hokkaido (control, played with music on Dec 4).
`?vid=` may also pick lmec_rcEIL4 (Sharp Park). Default slot 18 s: 7 variants x 4 cams x 18 s = 8.4 min, plus 3 s music
settle per music-first variant (5 x 3 s, plus up to 6 s each if the music never plays) = about 9 min.

Cam player in every variant: host `https://www.youtube.com`, no origin, production cam playerVars (round 1 A), a fresh
player at the start of each variant, `loadVideoById` reuse inside the variant. Music player where present: host
`https://www.youtube-nocookie.com`, `origin: location.origin`, production music playerVars, `loadVideoById` after
onReady, `setVolume(60)` then `unMute()`, 356x200 unless stated. "Music-first": the music is created and PLAYING (or 6 s
timeout), then the cam loads 3 s later; the music persists for all 4 cams of the variant.

Styles: `prodhidden` = production CSS exactly (`#music` fixed, left 0, top 0, z-index 0, 356x200, opacity 0,
pointer-events none; the cam sits above it, full height of its column). `offscreen` = 200x200 at left -400px, fixed.
`visible` = round 1 B styling (set 1 only). Mixes: MIX_NCT nCtOCLv6eFY (141 min), MIX_SHORT wJ0qLG0tEuc (68 min).

| | label | behavior | tests |
|---|---|---|---|
| N | no music | cam only (round 1 A) | Reference |
| P | prod mirror | music-first, prodhidden, MIX_SHORT, volume 60 | Mirrors Dec 4 production. If P plays, the hidden box with a short mix is fine |
| H | hidden, long mix | music-first, prodhidden, MIX_NCT | Isolates the mix: P and H differ only in the mix. H vs round 1 B differ only in box (hidden vs visible) and volume (60 vs 50) |
| F | cam first | per slot the music is torn down; the cam loads first; 2 s after the cam first PLAYING (or 10 s if it never does) the music starts (prodhidden, MIX_NCT) | Dec 4 ordering (cam first, music after). Records whether the cam is still playing at slot end |
| Z | pause during load | music-first (prodhidden, MIX_NCT) once at variant start; per slot `pauseVideo()` on the music at slot start, load the cam, 1.5 s after the cam first PLAYING (or 10 s) `playVideo()` on the music | Music paused during the cam load, resumed after |
| U | muted music | music-first, prodhidden, MIX_NCT, `setVolume(0)` + `mute()` | Audio pipeline vs video decode contention (video still decodes, no audio) |
| T | tiny/offscreen | music-first, offscreen 200x200, MIX_NCT, `setPlaybackQuality("tiny")` once after the music PLAYING | Music size/decode load. The quality call may be a no-op; quality now and levels are recorded |

Run order: N, P, H, F, Z, U, T.

### How to read the round 2 grid
- N is the reference: it should play all 4 cams (as A in round 1).
- P vs H: only the mix differs. P plays and H stalls: the long mix is the cause.
- H vs round 1 B: only the box (hidden vs visible) and volume (60 vs 50) differ. H plays where B stalled: the visible
  box or volume mattered.
- F: ordering. F plays while H stalls: the cam must load before the music. Look for `L` cells: the cam played, then died
  after the music joined.
- Z: pause. Z plays while H stalls: pausing the music during the cam load is enough.
- U: audio. U plays while H stalls: the audio pipeline, not video decode, is what conflicts.
- T: size. T plays while H stalls: the music's video surface size or quality is what conflicts.
- If all music variants stall and only N plays, the coexistence itself is the problem on this TV and the fix is to not run
  the music player next to a web-only cam (a product decision). If P also plays, the Dec 5 failures need the Dec 5
  conditions (long mix, music first).
- Hokkaido is the control; if it fails where it played on Dec 4, that variant is broken on this TV.

Verdicts: PLAYING, STALL, ERROR, OTHER, and LOST: the cam reached PLAYING but had no moving playhead (or state != 1)
for the last 4 s of the slot (half the slot if shorter). Grid cell `L<first-PLAYING s>s`, e.g. `L1.6s`. Legend line under
the grid: `P <s> = played, first PLAYING | L <s> = played, then lost | S = stall | E<code> = error | O = other video`.

Strip line (round 2): `music: state N | PLAYING at X s | mix <first 6 chars> | style <name>`, or `music: off`. X counts from
the music's creation (music-first variants) or from the slot start (F, where the music is created inside the slot).

Telemetry slot fields added in round 2 (`set`, `music_state_end`, `music_first_playing_ms` with `music_ms_basis`
`music_start` or `slot_start`, `cam_state_end`, `cam_alive_end`, `lost_after_music`, `music_style`, `music_mix`,
`music_muted`, `music_paused_during_load`, `music_resumed`, `music_err`, `music_quality_end`, `music_levels_n`). No titles
or free text; the two mix ids are sent.

## Round 2 TV steps (Claude Code)
1. In the Cast console, point the test app CEB296EE at
   `https://<preview-host>/receiver-bl27.html?strip=1&pauseWarnMs=600000&pauseEndMs=1200000` (set 2 is the default; do
   not touch 48BEB59E). To re-run round 1 use `...&set=1`.
2. Cast to the test app from the phone. No taps.
3. Watch about 9 minutes (28 slots of 18 s). Read or photograph the summary grid when it appears.
4. Single checks: `&variant=H`, `&vid=k4M_fmPptxQ`, `&slotMs=30000`.

## Round 1 variants (`?set=1`) and the hypothesis each tests (Claude Code)
Every variant starts with a fresh cam player (the previous one is destroyed, new div). Within a variant the player is
reused with `loadVideoById`, except E.

| | label | config | tests |
|---|---|---|---|
| A | baseline | host `https://www.youtube.com`, no origin, playerVars `autoplay 1, mute 1, controls 0, disablekb 1, fs 0, iv_load_policy 3, modestbranding 1, rel 0, playsinline 1` (the production cam player), no music player | Control: does the production cam config still stall these ids when nothing else runs (BL-26 state)? Reference for the others |
| B | music | A plus a production-style music player: host `https://www.youtube-nocookie.com`, `origin: location.origin`, production music playerVars, visible 356x200 box, mix `nCtOCLv6eFY` (MIXES[0]), started before the cam loads | Decoder or memory contention between two YT.Players on the CrKey (the PostHog music observation). Claude H1, Gemini rank 2 |
| C | hd720 | A, but `loadVideoById({videoId, suggestedQuality:"hd720"})`, and if not PLAYING after 4s, `setPlaybackQuality("hd720")` once | Codec or resolution ceiling: the stitched stream starts too high (VP9/AV1, 1080p+) for the device. Claude H2, Gemini rank 2 |
| D | nocookie+origin | host `https://www.youtube-nocookie.com`, `origin: location.origin`, A's playerVars | Phone parity: the config under which these ids play on the phone (embed host, origin and referrer identity). Claude H4, Gemini rank 3 |
| E | fresh+nudge | host `https://www.youtube.com`, no origin, a brand-new YT.Player per cam constructed with `videoId` (no `loadVideoById`), and one `playVideo()` at 3.5s if not PLAYING | Player reuse and autoplay: a reused player stuck after a previous load, or an ad-pod start that needs a play nudge. Claude H5 and H8, Gemini rank 4 and 5 |

Reading the grid: if only B differs from A, contention is the cause; only C, a quality ceiling; only D, host/origin
identity; only E, reuse/autoplay. If every variant stalls on the 4 US cams while Hokkaido plays everywhere, the cause is
in the stream itself (US ad stitching or ad pods: Claude H3, Gemini rank 1) and not in the player config; no variant
tests it directly. Hokkaido (k4M_fmPptxQ) is the known good
control; if it fails somewhere, that variant is broken on this TV regardless of the US cams.

Note for slots shorter than 3.5s (only with a small `?slotMs=`): E's nudge never fires, so E reads S. The default 30s slot
is fine.

## Known limits (Codex review, 2026-12-05)
- C: YouTube has deprecated `suggestedQuality` and documents `setPlaybackQuality()` as a no-op on the IFrame API, and the
  quality getters may report nothing. The calls are made as specified and the strip and telemetry record what the API
  returns, but a C result equal to A does not refute the codec/resolution hypothesis if the quality hint was ignored.
- B starts a second autoplaying player next to the cam on purpose: production's receiver already does the same, and this
  is an unpublished test app; it is the contention test, not a recommended configuration.
- The CAF app-id check follows `receiver-ssdai.js`: a READY with a different app id refuses; if READY never comes
  (10s) the run starts anyway for diagnosis and a later READY still checks the id.
- Telemetry shares the existing module (install id, Cast session id as on every receiver). `?vid=` ids that are not in
  the cam list are sent as `custom`. `music_active` is true only if the music player actually reached PLAYING;
  `music_requested`, `nudged`, `hd_asked` and `autoplay_blocked` record what really happened in the slot.

## Cams (hardcoded, in this order; the TV never fetches the sheet)
1. iQ7XJDXYSMo Mori Point (Chamberlin Nature)
2. lmec_rcEIL4 Sharp Park Beach (Chamberlin Nature)
3. CXYr04BWvmc Bay Bridge (ABC7)
4. G8RIAgPxaMc San Francisco Skyline (ABC7)
5. k4M_fmPptxQ Hokkaido regional cameras (Japan SSDAI control)

## Query parameters
- `?strip=1` accepted (the strip is always on).
- `?set=1` round 1 (A-E, 5 cams, default slot 30000); default set 2 (N P H F Z U T, 4 cams, default slot 18000). `?variant=<letter of the chosen set>` runs that variant only (a letter from the other set runs everything). `?vid=<11 chars>` runs that cam only. They combine.
- `?slotMs=<ms>` hold per cam, default 30000 (the full run is 25 slots, about 13 minutes plus the music lead in B).
- `?stallMs=<ms>` (live STALL threshold, default 8000), `?ytReadyMs=<ms>` (default 15000).
- `?pauseWarnMs=` / `?pauseEndMs=` pause timers as on the other receivers.
- `?debug=1` runs in a laptop browser without CAF; `window.__bl27` test hooks exist only then.

## What the strip and the grid show
Strip (own column, never over a player; cam player at least 400x225; music box under it in B):
1. `VARIANT B music | cam 3 of 5 | slot 21s left`
2. video id and short title
3. state name and number, loaded fraction (and max), current time
4. verdict so far and first PLAYING in ms or `never`
5. last onError code (with meaning) or `none`
6. playback quality now and the available levels

Each slot is held for the full time even after a stall or error. Per-slot verdict: PLAYING (state 1 on the requested id
with a moving playhead), STALL (never), ERROR <code> (onError on the requested id), OTHER VIDEO (another id, e.g. an ad).
After the run the summary grid stays up: rows A-E, columns the 5 cams, cells `P <first-PLAYING s>` / `S` / `E<code>` /
`O`, plus a tally per variant, the build stamp `2026-12-05.bl27` and the app id.

Telemetry (`ssdai_experiment`, `exp:"bl27"`, app window-seat): one `slot` event per slot (variant, vid, verdict,
first_playing_ms, loaded_frac_max, err, states, quality_end, levels_n, levels, duration, is_live, music_active,
fresh_player, host, origin_set) and one `summary` event per run. No titles, no free text.

## App check
Under CAF the page runs only as CEB296EE. Any other app id shows WRONG APP, creates no player, answers nothing and stops
after 5s. Phone cam, mix and volume commands are ignored; the state message says `configured: true` so a joining phone
does not push its own cam. Pause from the phone pauses the cam; stop ends the session.

## TV steps
1. Point the test app CEB296EE at
   `https://<preview-host>/receiver-bl27.html?strip=1&pauseWarnMs=600000&pauseEndMs=1200000`
   in the Cast console (this is a registration change on the test app only; do not touch 48BEB59E).
2. Cast to the test app from the phone. No taps.
3. Watch about 13 minutes (25 slots of 30s; this is the round 1 procedure, `&set=1`). Read or photograph the summary grid when it appears.
4. Optional single checks: add `&variant=D` or `&vid=iQ7XJDXYSMo`.

Tests: `tests/test_receiver_bl27.py` (fake YouTube, mocked CAF, telemetry guard).
