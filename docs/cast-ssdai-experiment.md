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
| debug strip | hidden unless Debug mode | always on, large, top left |

Other playerVars match the production cam player: `autoplay 1, mute 1, controls 0, disablekb 1, fs 0, iv_load_policy 3,
modestbranding 1, rel 0, playsinline 1`. CAF starts as in production (STRING namespace `urn:x-cast:com.windowseat`,
listener after `start()`, keep-alive media element, idle timeout off). The state message says `configured: true`, so a
connecting phone joins and does not push its own cam or mix; the connect-time silent cam sync is ignored as well.
Pause from the phone pauses the cam; `pauseEndMs` paused ends the session (simplified pause timer). `?debug=1` runs
without CAF (laptop) with `window.__ssdai` hooks; `?strip=1` is accepted (the strip is on anyway); `?stallMs=` changes
the stall threshold (default 8000).

## Debug strip
Top line, large: the verdict. `PLAYING` (green): state PLAYING with loaded fraction above 0. `STALL (BUFFERING, loaded 0,
Ns)` (red): UNSTARTED or BUFFERING with `getVideoLoadedFraction()` exactly 0 for 8s or more since the load. `ERROR <code>`
(red): an `onError` fired and the player is not playing. `LOADING (...)` (amber) before that. `PLAYING (loaded 0)` (amber)
is not counted as a success. Below: video id and title, state name and number, loaded fraction (and max seen), current
time, last error code and when, seconds since load, time to first PLAYING, host, app id, CAF status, senders, and the
last state trace (`state@ms`).

## Telemetry
Event `ssdai_experiment` (app `window-seat`, surface `receiver`, build `2026-11-28.ssdai1`), sent only when the phone
has telemetry on, like every receiver event. Properties: `experiment: "ssdai_embed"`, `phase` (`load`, `state`, `error`,
`verdict`, `sample` every 15s for the first 3 minutes, `ready`, `stop`), `video_id`, `host`, `player_state`, `state_name`,
`loaded_frac`, `error_code`, `verdict`, `ms_since_load`, `ever_playing`, `states`. No secrets, no URLs.

## Not done
- The phone still treats `uvNVpMKG8rw` as web-only and will not send it to the TV (item 9 skipped: it would change
  js/app.js / js/cast.js, which production uses). The experiment page auto-loads it, so a bare Cast is enough.
- No live CrKey or real YouTube check was run. Whether youtube.com plus no origin plays SSDAI on CrKey is unknown.
- Pointing the CEB296EE Cast console receiver URL at this page is a human step (Cast console, not done here).
