# SSDAI embed experiment receiver (test app CEB296EE only)

Written by Claude Code, 2026-11-28; multi-cam cycle added 2026-12-01 (build 2026-12-01.ssdai3). Experiment, not a production fix. Background: docs/cast-ssdai.md (ranked option 1).
The pre-experiment state is tagged `backup/pre-ssdai-experiment-20261128` (build 2026-11-20.35).

## What it is
A separate receiver page, `receiver-ssdai.html` with `js/receiver-ssdai.js` and `css/receiver-ssdai.css`. It is meant
to be the registered receiver URL of the unpublished test Cast app CEB296EE only, for example:

    https://<host>/receiver-ssdai.html?strip=1&pauseWarnMs=60000&pauseEndMs=120000

Production is untouched: `receiver.html`, `js/receiver.js` and `css/receiver.css` are byte-identical to the
pre-experiment build (tests/test_receiver_ssdai.py checks this against origin/main), their `?v=` stamps are unchanged,
and production app 48BEB59E keeps its receiver URL. The only shared-file change is one added name,
`ssdai_experiment`, in the telemetry allow-list in `js/telemetry.js`; nothing in production sends it.

## What is different from the production receiver
| | production `receiver.html` | experiment `receiver-ssdai.html` |
|---|---|---|
| player host | `https://www.youtube-nocookie.com` | `https://www.youtube.com` |
| `origin` playerVar | `location.origin` | not passed |
| Referrer-Policy | browser default | `strict-origin-when-cross-origin` (meta tag, plus a vercel.json header for this path only) |
| YouTube players | cam plus music | cam only; mix, music, volume, rotation commands are ignored |
| cam | rotation, web-only cams skipped | cycles the 8 hardcoded web-only cams below, 45s each, then a summary; `?vid=<id>` loads that one cam only (no cycle). Phone cam picks (silent sync and explicit) are ignored during the cycle and after it |
| debug strip | hidden unless Debug mode | always on, large, in its own right-hand column (player on the left 66%; nothing is drawn over the player) |
| app check | none | under CAF it runs only as CEB296EE: any other app id shows WRONG APP, creates no player, answers nothing and stops after 5s |

Other playerVars match the production cam player: `autoplay 1, mute 1, controls 0, disablekb 1, fs 0, iv_load_policy 3,
modestbranding 1, rel 0, playsinline 1`. CAF starts as in production (STRING namespace `urn:x-cast:com.windowseat`,
listener after `start()`, keep-alive media element, idle timeout off). The state message says `configured: true`, so a
connecting phone joins and does not push its own cam or mix; the connect-time silent cam sync is ignored as well.
Pause from the phone pauses the cam; `pauseEndMs` paused ends the session (simplified pause timer). `?debug=1` runs
without CAF (laptop) with `window.__ssdai` hooks; `?strip=1` is accepted (the strip is on anyway); `?stallMs=` changes
the stall threshold (default 8000), `?ytReadyMs=` the YouTube startup deadline (default 15000). Under CAF the
player starts at READY once the app id is confirmed (or after 10s without READY, for diagnosis).

## The 8-cam cycle (build 2026-12-01.ssdai3)
Stephane confirmed on the TV (2026-12-01 9:51 PM PT) that this receiver played New Chitose (state PLAYING 1, first
PLAYING 3.6s, loaded 0.929, no error). This build tests more cams in one Cast session with no extra taps.

Hardcoded list (in_rotation TRUE, cast web-only, one per country, Cams tab of sheet
1tw0g6C7S2HftYwe0hgKdAVgFFBeXga6uNIJNdD_JN94 read 2026-12-01; the TV never fetches the sheet):

| n | id | cam | country |
|---|---|---|---|
| 1 | `uvNVpMKG8rw` | New Chitose Airport Terminal (control, already played) | Japan |
| 2 | `5gVrWGRZo9s` | Han River | South Korea |
| 3 | `ygC5wni2DMQ` | Hong Kong International Airport | Hong Kong |
| 4 | `MW3fisTCXRQ` | House of Sanskara, Koh Phangan | Thailand |
| 5 | `p6nAlz4_bdI` | Saint-Malo Harbour | France |
| 6 | `zKGzYuT5tg0` | Grand Canal from Ca' Angeli | Italy |
| 7 | `zMCea32gpmg` | Abbey Road Crossing | United Kingdom |
| 8 | `KHy_n-EMWY8` | Times Square Crossroads | United States |

How it runs:
- With no `?vid=`, cam 1 loads as soon as the player is ready (CAF READY as CEB296EE; at once with `?debug=1`).
- Each cam is held for `?cycleMs=` (default 45000, so the whole cycle is 8 x 45s = 6 minutes). A stall or error does
  not skip the hold: the cam stays up for the full slot so the strip can be read.
- During a cam the strip shows `cam n of 8 | country | slot Ns left`, the id and title, and the live verdict
  (PLAYING / STALL / ERROR / OTHER VIDEO ...) with first PLAYING (or never) and the loaded fraction. The verdict rules are
  unchanged (requested id, moving playhead, stall timed from last progress, an error wins until playback moves).
- At the end of a slot the cam's final verdict is recorded (PLAYING, STALL, ERROR or OTHER) and the next cam loads.
- After cam 8 the cycle stops and a summary table stays up for the rest of the session: n, id, short title and
  country, verdict, first PLAYING time or never, loaded fraction, error code, and a tally such as
  `PLAYING 5, STALL 2, ERROR 1`. The player column shrinks to the left 30% (still well over 200x200, nothing drawn
  over it) and the table takes the right side, in large type.
- Phone cam picks (the silent connect-time sync and explicit picks) are ignored during the cycle and after it, so
  the sequence and the first paint stay on the list. Pause from the phone still pauses the player (the slot clock keeps
  running).

Query parameters: `?vid=<11 char id>` single cam, no cycle (laptop check of one id); `?cycleMs=<ms>` hold per cam
(default 45000; tests use 1500); `?stallMs=<ms>` (default 8000); `?ytReadyMs=<ms>` (default 15000); `?debug=1` laptop mode
without CAF; `?strip=1` accepted; `?pauseWarnMs=` / `?pauseEndMs=`.

TV steps:
1. Cast console: the test app CEB296EE (not 48BEB59E) must point at
   `https://<host>/receiver-ssdai.html?strip=1&pauseWarnMs=60000&pauseEndMs=120000` (human step, already done for the
   earlier test).
2. From the phone, Cast to the test app and do nothing else. No cam pick, no tap.
3. Watch about 6.5 minutes. The strip should show `cam 1 of 8 | Japan` first, then each cam in order every 45s.
   Telemetry on the phone is optional; events go out only when it is on.
4. Read the strip per cam, then the summary table at the end (it stays up). Note each verdict, first PLAYING time and
   loaded fraction. Also glance at whether the picture is the cam and not an ad (the verdict cannot tell).

## Cycle telemetry
Same event `ssdai_experiment` (no new allow-list name). `phase: "cycle_cam"` is sent when a cam's slot ends, with the
usual fields at that moment (`video_id`, `verdict` text, `loaded_frac`, `error_code`, `ever_playing`, `states`) plus
`cycle_n`, `cycle_total`, `cycle_verdict` (PLAYING, STALL, ERROR or OTHER), `first_playing_ms` (absent: never),
`max_loaded`, `cycle_ms`. `phase: "cycle_summary"` is sent once after cam 8 with `cycle_ids`, `cycle_verdicts`,
`cycle_first_playing_ms` (null: never), `cycle_loaded`, `cycle_errors` (null: none), `tally` (text), `tally_playing`,
`tally_stall`, `tally_error`, `tally_other`. Other events during the cycle carry `cycle_n`. No URLs, no identifiers beyond
what this receiver already sends. The shared telemetry layer rate-limits at 60 events a minute; the cycle sends well
under that.

## Debug strip
Top line, large: the verdict.
- `PLAYING` (green): state PLAYING on the requested video id, loaded fraction above 0, and the playhead moved in the
  last 2.5s.
- `STALL (BUFFERING, loaded 0, Ns)` (red): UNSTARTED or BUFFERING with `getVideoLoadedFraction()` exactly 0 and no
  progress for 8s. This is the SSDAI-on-Cast signature. `STALL (BUFFERING, loaded 0.20 / n/a, no progress Ns)` is a
  different stall (something loaded, or nothing reported). `STALL (PLAYING, playhead frozen Ns)`: PLAYING but the clock
  does not move. Stalls count from the last progress, so a short rebuffer after playback is `LOADING` first.
- `ERROR <code> <meaning>` (red): `onError` for this load (153 reads "client identity / Referer missing"). It stays
  until the playhead moves after it; the error line keeps the code either way.
- `OTHER VIDEO <id> (ad or previous cam)` (amber): the player reports a different video id (a pre-roll ad, or the
  previous cam just after a phone pick). Never counted as a success.
- `AUTOPLAY BLOCKED`, `NO PLAYER (iframe_api failed to load)`, `NO PLAYER (YouTube player not ready after 15s)`,
  `WRONG APP <id>` (red); `STARTING`, `LOADING (...)`, `PLAYING (checking playhead)`, `PLAYING (loaded 0)` (amber).
Below: requested video id and title, the id the player reports, state name and number, loaded fraction (and max seen),
current time, last error code and when, seconds since load, time to first PLAYING, host, build, app id, CAF / YouTube /
keepalive status, senders, rx / tx, last command in, last send failure, last sender-left reason, pause countdown, the
state trace (`state@ms`) and the last event.

The verdict describes embed playback only. Whether the picture is the cam (and not an ad) still needs a human look at
the TV; the "player reports" line helps.

## Telemetry
Event `ssdai_experiment` (app `window-seat`, surface `receiver`, build `2026-12-01.ssdai3`), sent only when the phone
has telemetry on, like every receiver event. Properties: `experiment: "ssdai_embed"`, `phase` (`load`, `state`, `error`,
`verdict`, `sample` every 15s for the first 3 minutes of each load, `ready`, `startup`, `autoplay_blocked`, `wrong_app`, `stop`, `cycle_cam`, `cycle_summary`),
`video_id`, `reported_vid`, `host`, `player_state`, `state_name`, `loaded_frac`, `cur_time`, `zero_signature`,
`error_code`, `verdict`, `ms_since_load`, `ever_playing`, `states`. No secrets, no URLs.

## Not done
- The phone still treats these cams as web-only and will not send them to the TV (it would change js/app.js /
  js/cast.js, which production uses). The experiment page loads them itself, so a bare Cast is enough.
- Nothing is ported to the production receiver.
- No live CrKey or real YouTube check was run. Whether youtube.com plus no origin plays SSDAI on CrKey is unknown.
- Pointing the CEB296EE Cast console receiver URL at this page is a human step (Cast console, not done here).

## YouTube terms
The page keeps the documented IFrame API, a visible player at least 200x200 px with nothing drawn over it, autoplay
muted as in production, no stream extraction and no ad blocking. Dropping `origin` and switching to youtube.com changes
the embed context; YouTube requires client identification (Referer), which the explicit referrer policy keeps. Error
153 on the strip would mean that identification is missing.
