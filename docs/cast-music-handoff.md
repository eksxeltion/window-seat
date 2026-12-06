# Cast receiver: cam first, music after (BL-27, build 2026-12-05.38)

## Why
On the real TV (test app CEB296EE, rounds 1 and 2, 2026-12-05) a web-only (SSDAI) cam stalls (loaded 0, no error)
whenever a music YT.Player already exists when the cam loads, even if that music is paused, muted, offscreen or tiny. Cams
play fine with no music player. A FRESH music player created after the cam reached PLAYING (+2 s) coexists: the cam keeps
playing (round 2 variant F, 4 of 4). Music then took 8 to 11 s from the slot start to PLAYING.

## What the receiver does (js/receiver.js, music section)
Every cam load (`beginLoad`) runs one cycle:
1. The previous cycle's rebuild timers and fades are cancelled. Never more than one rebuild per cam load.
2. Fade out: when the music is PLAYING, audible (not paused, not muted, volume above 0), `setVolume` ramps down from the
   current volume to 0 in 125 ms steps over 1.7 s, starting with the blackout (the cam swap transition). Anything else
   (paused, muted, volume 0, not PLAYING) is destroyed at once.
3. The music player is destroyed, then `camPlayer.loadVideoById` runs. The load therefore starts at most about 2 s after
   `beginLoad` (1.7 s with music playing, the usual 400 ms fade otherwise, 0 for the first cam of a page). Before the
   destroy the receiver saves the mix id and `getCurrentTime()`; volume, mute and pause are read from the state `s` at
   rebuild time.
4. When the cam reaches PLAYING (`commitPending`) the receiver waits 2 s (`MUSIC_SETTLE_MS`), then creates a FRESH music
   player. If the cam never reaches PLAYING, the music is rebuilt anyway 10 s after the cam load was issued
   (`MUSIC_FALLBACK_MS`). A chain of failed cams (failCam skip) shares one 10 s deadline from the first load, so music is
   not held back for as long as cams keep failing. When every cam failed or nothing is castable the music returns after
   0.5 s, and a pin that drops a pending rotation brings it back after the settle time.
5. The rebuilt player starts silent (`setVolume(0)` before any load), loads the same mix with `startSeconds` = the saved
   position (floored, kept 5 s inside the video), then fades in over 2.5 s to the current `s.volume`. A phone volume or
   mute change, a pause or a mix change cancels the ramp and applies directly; the ramp ends exactly at `s.volume`.
   While the feed is paused the player is only cued at the position and stays paused (no autoplay).
6. If the fresh player is not PLAYING 8 s after creation (and was not paused or erroring), it is destroyed and created
   once more. The second failure sends `music_rebuild_failed` and the cam carries on without music; the next cam load
   starts a new cycle as usual.

While the player is gone (the gap) `musicReady` is false and every `musicPlayer` call is guarded. Phone commands (mix,
nextMix, prevMix, volume, mute, pause, join, getState) update `s` and broadcast, so the phone keeps showing the mix and
volume. A mix changed in the gap starts at 0 on the rebuilt player; ENDED arriving from the fading player picks the next
mix. Callbacks of a destroyed or replaced player are ignored (player identity guard), so a destroy never triggers
`onError` or `onStateChange` handling. The old error handling (`musicErrors`, `nextMix`, `RETRY_ALL_FAILED_MS`) works on
the rebuilt player unchanged.

## Scope decision: every cam load
The receiver cannot tell SSDAI cams from other cams: the sheet's `web-only` value is informational and
`parseCastable` folds it into `castable: true`; no cam object carries an SSDAI flag (js/config.js, js/data.js). BL-26 did
not need one. So the handoff applies to every cam load. Cost: a gap of several seconds of music each rotation (fade out
1.7 s, cam load, 2 s settle, music load, fade in 2.5 s), softened by the fades. If the sheet ever carries a real SSDAI flag,
`beginLoad` can skip `musicTeardownStart` for cams without it.

## Debug strip and telemetry
The debug strip line "cam ... | mix ..." ends with `music: rebuilt N x, gap Xs` (rebuild count, last gap). Nothing is
added to the normal TV view. Events (docs/telemetry.md): `music_rebuild`, `music_rebuild_failed`, `cam_lost_after_music`.
`mix_started` still fires once per mix selection (a rebuild of the same mix never re-arms it).

## Tests
tests/test_cam_first_music.py (fake YouTube with a recording layer, real time, about 2.5 minutes) covers the order, fades,
position resume, gap commands, fallback, retry and telemetry. Nothing here was checked on a live CrKey: the TV evidence is
rounds 1 and 2 of the BL-27 experiment.
