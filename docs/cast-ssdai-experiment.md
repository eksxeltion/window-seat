# SSDAI embed experiment receiver (test app CEB296EE only)

Written by Claude Code, 2026-11-28. Experiment, not a production fix. Background: docs/cast-ssdai.md (ranked option 1).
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
| cam | rotation, web-only cams skipped | auto-loads `uvNVpMKG8rw` (New Chitose Airport Terminal, `in_rotation` TRUE, `cast` web-only, Cams sheet read 2026-11-28); `?vid=` overrides; an explicit (non-silent) cam pick from the phone overrides too |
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
Event `ssdai_experiment` (app `window-seat`, surface `receiver`, build `2026-11-28.ssdai2`), sent only when the phone
has telemetry on, like every receiver event. Properties: `experiment: "ssdai_embed"`, `phase` (`load`, `state`, `error`,
`verdict`, `sample` every 15s for the first 3 minutes, `ready`, `startup`, `autoplay_blocked`, `wrong_app`, `stop`),
`video_id`, `reported_vid`, `host`, `player_state`, `state_name`, `loaded_frac`, `cur_time`, `zero_signature`,
`error_code`, `verdict`, `ms_since_load`, `ever_playing`, `states`. No secrets, no URLs.

## Not done
- The phone still treats `uvNVpMKG8rw` as web-only and will not send it to the TV (item 9 skipped: it would change
  js/app.js / js/cast.js, which production uses). The experiment page auto-loads it, so a bare Cast is enough.
- No live CrKey or real YouTube check was run. Whether youtube.com plus no origin plays SSDAI on CrKey is unknown.
- Pointing the CEB296EE Cast console receiver URL at this page is a human step (Cast console, not done here).

## YouTube terms
The page keeps the documented IFrame API, a visible player at least 200x200 px with nothing drawn over it, autoplay
muted as in production, no stream extraction and no ad blocking. Dropping `origin` and switching to youtube.com changes
the embed context; YouTube requires client identification (Referer), which the explicit referrer policy keeps. Error
153 on the strip would mean that identification is missing.
