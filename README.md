# Window Seat

Ambient TV for your living room: public Japan live cams that rotate on their own, with Tokyo Chill Lab mixes playing underneath.

**Live:** https://window-seat-lemon.vercel.app

Open it in a TV browser or cast a Chrome tab to an Android TV, pick a mix, and let it run.

- Cams: a curated set of public YouTube live cams across Japan, rotating every 30 or 60 seconds. Pin a feed to stay on it, or skip any feed.
- Music: long mixes from [TOKYO CHILL LAB](https://www.youtube.com/channel/UCfsmpGXkHvQzOLAhCPML91Q). When one ends, the next starts.
- Modes: when the sheet's optional Library tab has content, four Window tiles (Live cams, Train ride, Night drive, Fireplace) switch what is on screen, and each window remembers its own music (Japanese chill rap, Anime lo-fi, or Holiday in December). See [Modes](#modes) and `docs/modes.md`.
- Everything is embedded with the official YouTube player. Nothing is downloaded or restreamed. All video and music belong to their creators; see the credits on the page.

## Use it on your TV

- **Android TV or Google TV browser:** open the site, press Start with the OK button, and leave it running.
- **Cast from Chrome:** open the site in Chrome on a computer, press Start, then choose Cast, Cast tab, and pick your TV. Press F for fullscreen.
- Sound needs one press of Start because browsers block autoplay with sound. If music still does not start, press "Tap to play music".

## Controls

On the phone's own player, the controls fade 6 seconds after a tap, except while paused or while a drawer is open. A tap, a mouse move or a key brings them back. The first key press with the controls hidden only shows them, so nothing happens by accident. The chevron button at the bottom right shows or hides them.

Remote:

- Arrows: move around
- OK: choose
- Back: close a panel, then hide the controls

Local player, top to bottom: Home, Cast and Fullscreen at the top; the cam title and place; the status line with the Pin cam chip; Previous, Pause or Play (the cam and the music), Next; the music volume; Cams and Mix. The cam is always muted.

Rotation settings (the Settings button in the Cams drawer): Skip sleeping cams (on by default, resets each visit), Change cam every 30 s or 60 s, Lite mode (local play only), Include web-only cams, and Cam view (Whole picture or Fill screen).

Lite mode (saved in your browser, off by default) makes the page much lighter on a laptop. It asks for lower quality where YouTube allows (YouTube makes the final choice) and renders the cam in a smaller 1280x720 viewport that is scaled up to fill the screen, which nudges automatic quality down. It also fixes rotation at 60 s and turns off all animations, transitions and gradient overlays.

Keyboard:

| Key | Action |
| --- | --- |
| N or Next track | Next cam |
| Previous track | Previous cam |
| P | Pin or unpin the current cam |
| M | Show or hide the controls |
| U | Mute or unmute music |
| Space or Play/Pause | Play or pause the cam and the music (Space only when no button is focused) |
| F | Fullscreen |
| Esc, Backspace or Back | Close a panel, then hide the controls |

While casting, the shortcut keys that work are N, P, U, Space and the media keys, and they act on the TV.

The Cams drawer lets you choose which cams are in the rotation (one region at a time or cam by cam), watch any cam now, and open Rotation settings. The Music drawer (the Mix button) lets you pick a genre and a mix, set the music volume, and shuffle. Tapping a cam or a mix plays it at once and the drawer stays open. Your choices are saved in the browser.

## Modes

Modes need the sheet's optional Library tab; without it the app plays Live cams with Japanese chill rap as before. Full details are in `docs/modes.md`.

- **Windows:** Live cams (`live`), Train ride (`train`), Night drive (`drive`) and Fireplace (`fireplace`), as tiles on Home and on the casting remote. Recorded windows play muted videos from a random point, one after another.
- **Music:** Japanese chill rap (`chill-rap`, the Mixes tab), Anime lo-fi (`anime-lofi`) and Holiday (`holiday`, December only). Each window remembers its own genre and mix (`musicByWindow`).
- **Picker drawers:** a tap plays at once and the drawer stays open. A mix row reads Opening, then Playing, or Not playing after 20 seconds; a cam that fails shows Unavailable right now.
- **Cams drawer regions:** each region opens or closes, with a tri-state checkbox that puts the whole region in or out of rotation. The region of the playing cam starts open.
- **TV picker on first cast:** if you cast without picking anything on the phone first, the TV shows the windows with a 5 second countdown, then starts your remembered modes. Picking on the phone, or joining a TV that is already running, skips it.
- **Prioritized rows:** a `decision` column set to `prioritize` on the Library tab or the Mixes tab makes that row twice as likely in random picks, never the same item twice in a row.

## Install as an app

Window Seat is an installable web app. In Chrome or Edge, use the install icon in the address bar (or menu, Install Window Seat). On Android, use Add to Home screen. It opens fullscreen and follows how you hold the phone, upright or sideways. A small service worker (`sw.js`) caches only the app shell (page, styles, scripts, icons); YouTube video and music are never cached or intercepted. After changing a shell file, bump `CACHE_VERSION` at the top of `sw.js` so installed copies update.

## TV mode

TV mode turns on with `?tv=1`, and automatically on Android TV, Google TV and other smart TV browsers (or a large screen without a fine pointer). `?tv=0` forces it off. In TV mode the controls are larger, focus rings are thick and high contrast, Start is focused and tries fullscreen, and Lite mode is on by default (unless you have already chosen Lite on or off yourself).

## Cast to TV (personal spike)

Chrome on Android can cast Window Seat to a Google TV so the TV itself plays the cam and music (the phone can sleep) and the phone page becomes a remote.

- Receiver URL: https://window-seat-lemon.vercel.app/receiver.html (registered as a Custom Receiver in the Google Cast SDK Developer Console).
- It needs a registered Cast Application ID, and your Cast device must be registered as a test device until the app is published.
- Put the App ID in `js/cast-config.js` (`CAST_APP_ID`). While it is still the placeholder, the Cast button is hidden and the Cast SDK is not loaded.
- The phone is only a remote whenever Cast is connecting or connected: it never plays locally then, and every control goes to the TV. To tell which build each side runs, see "Build" in About on the phone and the debug strip on the TV.
- The casting remote shows the casting pill and Stop casting, a still of what is on the TV, Pin cam, Play or Pause, Next cam (Next video in a recorded window), the music volume, the Window tiles, the Cams (or Videos) and Music rows, and a footer with the connection status and TV build. It has no Previous cam button. On short phones such as 360x740 the layout tightens so every control, Stop casting included, fits above the fold.
- The TV's own remote works too. Left and Right change the cam, OK plays or pauses, Up opens a playback bar (Previous, Play or Pause, Next), and Down shows what is on: the cam and the music. Down or Back closes either one, and both close by themselves after 7 seconds. While the first-cast picker is up, the TV remote is ignored. In Debug mode the TV strip shows the last key it received.
  - Since build 2026-12-24.59, Down no longer closes the info card: pressing it again keeps the card up for another 7 seconds. Back still closes it. Down still closes the playback bar.
- Joining a TV that is already running keeps what it plays: the phone adopts the TV's window, music and cam. If the TV answers slowly, the phone's catch-up commands are tagged so a running TV ignores them and only a fresh TV applies them.
- Debug the receiver in any browser with `receiver.html?debug=1`. It skips the Cast context and exposes `window.__receiver` (`state`, `send(cmd)`, `log`).
- The service worker ignores the receiver files.

## Telemetry

Window Seat sends anonymous usage events to PostHog and JavaScript errors to Sentry, so Cast problems can be found and fixed. The full plan, with every event, is in `docs/telemetry.md`.

- **What is sent:** Cast connect attempts, results and session ends, which cams and mixes play, button and panel use, player and list errors, and uncaught errors. Each event carries the build, the surface (browser tab, installed app or TV), a coarse device class, the Cast state, and the region part of the browser language (`US` from `en-US`). One random ID per browser (PostHog's anonymous ID, in localStorage) ties events together; it is never linked to a person.
- **Never sent:** names, accounts, free text, Cast device names, URL query strings or fragments, or IP addresses: the client sends no IP or user and tells Sentry never to infer one. Sentry's server-side "Prevent storing of IP addresses" setting is left off, so this relies on those client-side controls; a live test error from build 2026-11-17.14 was stored with no IP and no city (Sentry still recorded the country, derived at ingestion). Two test events from build 2026-11-17.13, before the fix, still hold an IP. No session replay, autocapture or feature flags.
- **About switch:** "Share anonymous usage and errors" in About, This copy. On by default; turning it off is saved, drops anything not yet sent, removes PostHog's ID, and tells a casting TV to stop too. When off, the SDKs are not even downloaded.
- **Do Not Track and Global Privacy Control:** if the browser sends either, telemetry is off, the switch is disabled, and no URL parameter can turn it on.
- **The TV** follows the phone through a `{type: "telemetry"}` message on the Cast channel and sends nothing until it gets one. `receiver.html?debug=1` sends nothing unless `&telemetry=1` is added.
- **Testing:** add `?telemetry_test=1` to mark events as test data (`test: true`, Sentry environment `verification`). The Playwright tests stub both hosts (`tests/telemetry_guard.py`), so they never reach the real services.

## Run locally

It is a plain static site with no build step. Serve the folder with any static server:

```sh
python3 -m http.server 8000
```

Then open http://localhost:8000. Opening index.html straight from disk will not work, because ES modules and the YouTube player need a real http origin. To deploy, put the folder on any static host (for example Vercel) at the root.

## Add or change cams

Edit `js/data.js`:

- `CAMS`: each entry has the YouTube video `id`, a `title`, a `place`, the `channel` name and `channelUrl`, and `default` (true means it is in the rotation by default). The credits are built from this list.
- `MIXES`: each entry has the video `id`, the original `title`, a short English gloss `en`, and the length in `minutes`.

Use live streams that allow embedding. A cam that fails to load is marked "Unavailable right now" for the session and skipped.

## Credits

- Live cams belong to their channels: ANNnewsCH, TBS NEWS DIG Powered by JNN, Kyodo News LiveCamera, ODAIBA TOKYO LIVE, MBS NEWS, Mainichi Shimbun SPORTS, Television OSAKA NEWS, Kyoto City Tourism Association Live, Kawaguchiko Cable Television, STV Sapporo Television, RBC NEWS (Ryukyu Broadcasting), Mine Hills cam, FNN Prime Online, Cross Shinjuku Vision (official), Kyoto Sightseeing Crowd Live, Sapporo Moiwa Ropeway (official), Alfa Live, and Kodama life / Shinkansen Live Broadcast. Links to each channel are on the About page.
- Music: [TOKYO CHILL LAB](https://www.youtube.com/channel/UCfsmpGXkHvQzOLAhCPML91Q).
- Everything is played through the official YouTube IFrame Player. Please support the creators on YouTube.
