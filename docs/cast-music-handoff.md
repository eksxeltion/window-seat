# Cast receiver: cam first, music after (BL-27, build 2026-12-06.40)

## Why
On the real TV (test app CEB296EE, rounds 1 and 2, 2026-12-05) a web-only (SSDAI) cam stalls (loaded 0, no error)
whenever a music YT.Player already exists when the cam loads, even if that music is paused, muted, offscreen or tiny. Cams
play fine with no music player. A FRESH music player created after the cam reached PLAYING (+2 s) coexists: the cam keeps
playing (round 2 variant F, 4 of 4). Music then took 8 to 11 s from the slot start to PLAYING.

## What the receiver does (js/receiver.js, music section)
Every WEB-ONLY cam load (`beginLoad`, see "Scope" below; a regular cam leaves the music alone) runs one cycle:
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

## Scope (BL-29): web-only cams only, plus a stall safety net
Build .38 applied the handoff to every cam load because the receiver could not tell SSDAI cams apart. TV evidence (Dec 5):
only web-only (SSDAI) cams stall next to a live music player; regular cams were fine with music playing (build .37). The
fade and gap on every regular cam were an unneeded cost, so since build 2026-12-06.40:

- Each cam object has a boolean `webOnly` (js/config.js `parseWebOnly`): true only when the sheet's Cams-tab `cast` value
  is exactly "web-only" (case, spacing, `_` and `-` ignored). `parseCastable` is unchanged (web-only stays castable).
  The flag is set by `buildConfig`, kept by the saved last-good list, and by the phone's `config` message to the TV (cast.js
  sends `currentConfig()`, which carries `webOnly` and `castNote`). `sanitize` keeps an explicit boolean and derives it from `castNote` only when a stored or
  phone cam has no field (older lists), and built-in cams (js/data.js) are `webOnly: false`. `isWebOnlyCam(c)` in
  js/receiver.js is the single place the receiver asks.
- Web-only cam load: the full cycle above (fade out, destroy, load, rebuild after PLAYING + 2 s, 10 s fallback).
- Regular cam load with a live music player: nothing happens to the music (no fade, no destroy, no volume change, no
  timers touched), as in build .37.
- Transitions. Regular to web-only: the music is up, the teardown runs. Web-only to regular: the music is already gone, so
  the regular cam does not wait for it; the music is rebuilt 0.5 s (`MUSIC_REGULAR_SETTLE_MS`) after that cam is PLAYING
  (10 s fallback after the load as before), so it never stays dead. A web-only fade-out still running when a regular cam
  supersedes it is finished first (the regular load waits for the destroy, at most about 1.7 s). The first cam at start: a
  web-only first cam keeps cam first, music after; a regular first cam starts the music at once (`music_rebuild` reason
  `start`). A load superseded by a cam of the other kind leaves exactly one music player: every teardown is followed by
  exactly one rebuild, and every rebuild is guarded against a live player.
- Safety net (Kent's P3 idea): if a REGULAR cam stalls while a music player is alive (`failCam` with why `load timeout`
  or `no_media_fast_fail`), the receiver falls back to the web-only path for that cam: the music fades out and is
  destroyed, the same cam is loaded again ONCE (`pending.musicRetried`), and the normal rebuild after PLAYING (+ 2 s) or
  the 10 s fallback brings the music back. If the retry stalls too, the cam is failed and skipped the normal way and the
  music still returns (fallback, next cam PLAYING or the 0.5 s all-failed rebuild). A web-only cam never uses it. One
  `music_fallback` event per fallback (`cam_id`, `why`, `outcome` = `recovered`, `failed` or `superseded`, `mode`), sent
  when it resolves, plus `musicFallback` and `musicFallbackResult` debug notes. This is separate from the error 5
  reload (PR 51): for a regular cam that reload leaves the music alone, and the safety net does not start while the error 5
  reload is queued. The class is re-read when the load is dispatched, so a list update that marks the loading cam web-only
  during the blackout still gets the teardown. Known gap (inherited): if both music rebuild attempts fail while a cam stays
  pinned, the music returns at the next cam load.

## Rotation spacing (BL-30)
Never two web-only cams back to back on the TV. `pick(fromId, dir, auto)` in js/receiver.js: with `auto` true (rotation
timer, skip after a failed cam, the all-failed retry, a list change) and the cam just shown or loading web-only, web-only
candidates are skipped in pool order until a regular cam is found. A pool without a regular cam (all web-only, or the
regular cams failed, asleep or off) falls back to the plain next cam, so rotation never stops. A manual pick is always
honored exactly: the `cam` command (a tap, "Show a cam now", pin) never goes through `pick`, and the next and prev buttons
count as MANUAL: they call `pick` without `auto`, so next is the next cam in the list as before. Only the timer and the
skip are spaced. Phone-only local playback has no music handoff and is not spaced.

## Include web-only cams (BL-31)
The phone can turn web-only cams out of the TV's automatic rotation (docs/design.md, Cast settings). The music handoff and the
spacing rule above only matter for web-only cams that do play: with the switch off they only happen for a cam picked by hand,
and when the whole list is web-only the receiver keeps rotating them as before.

## Debug strip and telemetry
The debug strip line "cam ... | mix ..." ends with `music: rebuilt N x, gap Xs` (rebuild count, last gap). Nothing is
added to the normal TV view. Events (docs/telemetry.md): `music_rebuild`, `music_rebuild_failed`, `cam_lost_after_music`, `music_fallback` (BL-29).
`mix_started` still fires once per mix selection (a rebuild of the same mix never re-arms it).

## Tests
tests/test_cam_first_music.py (fake YouTube with a recording layer, real time, about 2.5 minutes; its list is all web-only) covers the order, fades,
position resume, gap commands, fallback, retry and telemetry. tests/test_bl29_music_scope.py covers webOnly parsing, regular
cams, the transitions, the safety net and the spacing. Nothing here was checked on a live CrKey: the TV evidence is
rounds 1 and 2 of the BL-27 experiment.
