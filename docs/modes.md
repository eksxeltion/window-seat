# Modes

Modes round 2 phase 1 is live on main (build 2026-12-12.44). Phase 2 (BL-35) adds the items marked "Phase 2" below (builds 2026-12-17.45 to .49).

A **video mode** (shown in the app as a **Window**) says what is on screen; a **music mode** says what plays over it.

| Kind | Mode id | Label | Content |
| --- | --- | --- | --- |
| Video | `live` (default) | Live cams | The Cams tab. |
| Video | `train` | Train ride | Library rows, `kind=video`, `mode=train`. |
| Video | `drive` | Night drive | Library rows, `kind=video`, `mode=drive`. |
| Video | `fireplace` | Fireplace | Library rows, `kind=video`, `mode=fireplace`. |
| Music | `chill-rap` (default) | Japanese chill rap | The Mixes tab. |
| Music | `anime-lofi` | Anime lo-fi | Library rows, `kind=music`, `mode=anime-lofi`. |
| Music | `holiday` | Holiday | Library rows, `kind=music`, `mode=holiday`. Shown in December only. |

All four video modes can be picked (`ENABLED_VIDEO` in `js/modes.js`). A recorded window (`train`, `drive`, `fireplace`) is shown only when the Library has in-rotation rows for it; a window with no rows shows as a disabled tile. A music mode shows up as soon as it has content (Holiday also needs the month to be December).

## Library tab

Header: `kind, mode, youtube_id, name, country, city, duration_min, in_rotation, embeddable, channel, channel_url, notes`, plus the optional `decision` column (see Prioritized rows).

- `in_rotation` counts only when it says `TRUE`. `embeddable` defaults to true; `FALSE` keeps a row out.
- Bad ids, unknown kind or mode, and duplicates are skipped.
- `chill-rap` rows in the Library are ignored: that mode always uses the Mixes tab.
- The tab is optional. Missing, failed, header-less (a missing tab can answer with another sheet), or with no in-rotation recorded window: the app behaves as before, Live cams with Japanese chill rap, and the Window tiles are hidden.

## Prioritized rows (Phase 2)

The Library tab and the Mixes tab both accept an optional `decision` column. A row whose `decision` is `prioritize` (trimmed, any case) gets weight 2 in random picks; every other row gets weight 1. Blank, missing or other values are normal rows, and nothing is skipped because of this column.

- Applies on the phone and the TV (`weightedOther` and `PRIORITY_WEIGHT` in `js/modes.js`) to recorded videos (next, start, window switch) and to music (Japanese chill rap mixes and Library music: shuffle next, start, reshuffle, replacing a missing mix).
- A pick never repeats the item just shown or played while 2 or more are eligible.
- Live cams (the Cams tab) are not weighted. Shuffle off, duration filtering and error handling are unchanged.
- The flag travels with the phone's config, so the TV weights the same rows.

## Windows and music

- **Window tiles:** four tiles (Live cams, Train ride, Night drive, Fireplace) on phone Home and on the casting remote, shown only when the Library has a recorded window. Home also has a Music row with the current genre ("Default for Train ride" or "Saved for Train ride") and Change, which opens the Music drawer.
- **Per-window music:** each window remembers its own music genre and mix (`musicByWindow` in localStorage, `{ live: { mode, id }, train: ... }`). Switching windows restores that window's saved music, else its default: `live` and `drive` start with Japanese chill rap, `train` with Anime lo-fi, `fireplace` with Anime lo-fi (Holiday in December). A saved Holiday pick plays only in December; otherwise the window's default plays. A default with no content falls back to Japanese chill rap. An older single choice (`musicModeChosen`) moves to the last window on first load.
- **Remember:** `videoMode`, `musicMode` and `musicByWindow` in localStorage, restored on reload and sent to the TV on cast, join and resume (like `includeWebOnly` and `camView`). A stored mode with no content falls back to Live cams and Japanese chill rap at use; the stored value is kept for when the content returns.
- **Phone player:** the phone's own player plays the chosen window too (recorded videos go through the same local pipeline as cams). While casting, the phone is only a remote and every choice goes to the TV.

## Picker drawers

- **Cams drawer** (Live cams) and **Videos drawer** (a recorded window, with a Region filter) list what can play; the **Music drawer** lists the mixes of the window's genre, with a tab per genre when 2 or more have content.
- Tapping a row plays it at once (on the TV while casting) and the drawer stays open. Done closes it.
- The tapped row reads **Opening** until the player (the TV's report while casting) confirms that id, then **Playing**. A mix not confirmed within 20 seconds reads **Not playing**; a cam that fails reads "Unavailable right now". Mixes are confirmed by video id.
- A Phone only cam tapped while casting changes nothing on the TV, so it never shows Opening.

### Collapsible regions in the Cams drawer (Phase 2)

- Each region heading (Japan, Asia Pacific, Europe, Americas) opens or closes its list, with a chevron and a quiet cam count.
- When the drawer opens, only the region of the playing cam is open (the first region with available cams when nothing plays). A search or filter opens every region; a new search query reopens them all. Jump-to opens the playing cam's region.
- Each heading has a tri-state checkbox: checked when every shown cam of the region is in rotation, unchecked when none is, indeterminate when some are. A tap puts them all in (or, when all already are, takes them all out) through `setManyEnabled`, so a casting TV gets the new pool once. It never opens or closes the region.

## Casting remote

Top to bottom: the casting pill and Stop casting, a still of what is on the TV with its title and place, then Pin cam, Play or Pause, and Next cam (Next video in a recorded window, where Pin is hidden), the music volume, the Window tiles, the Cams (or Videos) and Music rows, and a quiet footer with connection status and the TV build.

- Previous cam is gone from the remote. The local player and the Previous track media key still go back a cam.
- Rotation settings (opened from the Cams drawer) has one **Skip sleeping cams** switch ("Cams where it is midnight to 6 AM sit out."), on by default and reset each visit. It replaces the earlier three-way Time of day control.
- Home has no "Open in TV browser" button. A TV browser's own start screen keeps "Cast from your phone", which shows a QR code for the app.
- **Compact layout (Phase 2):** on short phones (up to 600px wide and 860px tall, such as 360x740 and 390x844) the remote tightens instead of dropping controls: a 150px picture, a 72px transport row, 84px Window tiles, 56px menu rows and 8px gaps. Every control, Stop casting included, fits above the fold with no scrolling, with tap targets of 48px or more. 412x915 is unchanged.

## TV mode picker on first cast (Phase 2)

- Shown only when the phone casts to a fresh TV without a pick in this page's life. A pick is any window, video, cam or mix tapped on the phone. The phone then adds `pickOnTv: true` to its first modes command (older receivers ignore it).
- The TV shows a calm picker over the picture: the windows with content, the remembered one highlighted with its music, and a 5, 4, 3, 2, 1 countdown ring. The remembered modes play underneath, and the countdown lifts the picker.
- A non-silent modes, cam, mix, next or previous command from the phone closes it at once, including a tap on the window already highlighted. Silent setup messages never close it.
- Skipped when the phone picked first, and when joining a TV that is already running. It shows at most once per TV page life. The receiver reports `tvPicker` in its state.

## Joining a running TV

- On connect the phone probes the TV. A TV that is already set up keeps its window, music and cam; the phone adopts the TV's window and music.
- **Slow-join init gate (Phase 2):** if the probe times out, the phone still pushes its choices, but stamps every command of that push with one random `init` tag. The first command of the batch decides for all of it: a TV that was already set up skips the whole batch and broadcasts its real state, which the phone adopts; a fresh TV applies the whole batch. A TV accepts only one init batch, so a second phone's interleaved batch cannot cut it short. Later taps never carry the tag.

## Messaging

`{type: "modes", video, music, silent?, pickOnTv?}` on the existing namespace. The receiver applies it live (no reload), falls back for a mode with no content, and reports `videoMode`, `musicMode` and `tvPicker` in its state. An older receiver ignores the type and the extra fields.

## Recorded videos on the TV

Train ride, Night drive and Fireplace behave the same way.

- Recorded videos are always muted; the window's music plays over them.
- Each starts at a random second in `[60, duration - 600]` (duration from `duration_min`). A video too short for that window starts at 0; with no `duration_min` it starts at 0 and jumps once the player reports its length.
- When one ends, another random video of the window follows, never the same id twice in a row (with 2 or more), weighted by `decision` (Phase 2). Rows known to be shorter than 30 minutes are left out while any row of 30+ minutes or unknown length exists.
- No timer rotation. Next picks another random video. A failing video is skipped like a failing cam.
- Live cams are unchanged: same pool, rotation, web-only rules and music handoff.
