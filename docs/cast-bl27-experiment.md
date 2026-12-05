# BL-27 TV variant experiment (test app CEB296EE only)

Written by Claude Code, 2026-12-05 (build 2026-12-05.bl27). Experiment, not a production fix.

## What it is
A separate receiver page, `receiver-bl27.html` with `js/receiver-bl27.js` and `css/receiver-bl27.css`, for the
unpublished test Cast app CEB296EE only. It runs 5 player variants (A-E) x 5 cams by itself, holds each cam for a full
slot, shows a big readout strip while it runs and a summary grid at the end. A bare cast to the test app with no taps is
enough.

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

## Variants and the hypothesis each tests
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
- `?variant=A..E` runs that variant only. `?vid=<11 chars>` runs that cam only. They combine.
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
3. Watch about 13 minutes (25 slots of 30s). Read or photograph the summary grid when it appears.
4. Optional single checks: add `&variant=D` or `&vid=iQ7XJDXYSMo`.

Tests: `tests/test_receiver_bl27.py` (fake YouTube, mocked CAF, telemetry guard).
