# Modes (build 2026-12-12.42)

A **video mode** says what is on the TV; a **music mode** says what plays over it.

| Kind | Modes | Content |
| --- | --- | --- |
| Video | `live` (default), `train`, `drive`, `fireplace` | `live` = the Cams tab. The others = Library rows, `kind=video`. |
| Music | `chill-rap` (default), `anime-lofi`, `holiday` | `chill-rap` = the Mixes tab. The others = Library rows, `kind=music`. |

This build lets people pick `live` and `train` (`ENABLED_VIDEO` in `js/modes.js`). `drive` and `fireplace` stay hidden until a later change adds them there; a music mode shows up as soon as the Library has in-rotation rows for it.

## Library tab

Header: `kind, mode, youtube_id, name, country, city, duration_min, in_rotation, embeddable, channel, channel_url, notes`.
`in_rotation` counts only when it says `TRUE`. `embeddable` defaults to true; `FALSE` keeps a row out. Bad ids, unknown kind or mode, and duplicates are skipped.

Optional `decision` column (Library and Mixes tabs, BL-35): `prioritize` (any case, trimmed) gives the row weight 2 in random picks (normal rows weight 1), on the phone and the TV, via `weightedOther` in js/modes.js. Blank, missing or other values are normal. A pick never repeats the item just shown or played while 2 or more are eligible. Live cams (Cams tab) are not weighted.
`chill-rap` rows in the Library are optional extras and are not used: that mode keeps using the Mixes tab.
The tab is optional. Missing, failed, header-less (a missing tab can answer with another sheet), or without in-rotation rows: the app behaves exactly as before, live and chill rap only, and the picker is hidden.

## Behavior

- **Picker**: phone home (before casting) and the phone remote while casting, two segmented controls (Video mode, Music mode) listing only modes with content. No picker on the TV in this build. The phone's own local player stays on live cams; modes steer the TV.
- **Default music**: choosing a video mode moves music to that mode's default (`DEFAULT_MUSIC`: Train ride starts with `anime-lofi`, the others with chill-rap; a default with no in-rotation Library rows falls back to chill-rap, resolved when the default is applied) unless the user has chosen a music mode themselves (stored as `musicModeChosen`); an explicit music choice is never overridden.
- **Remember**: `videoMode`, `musicMode`, `musicModeChosen` in localStorage, restored on reload and sent to the TV on cast, join and resume (like `includeWebOnly` and `camView`). A stored mode with no content falls back to live / chill-rap at use; the stored value is kept for when the content returns.
- **Messaging**: `{type:"modes", video, music, silent?}` on the existing namespace. The receiver applies it live (no reload), falls back for a mode with no content, and reports `videoMode` and `musicMode` in its state. An older receiver ignores the type.
- **Train ride on the TV**: recorded videos are always muted; the usual music plays over them. Each starts at a random second in `[60, duration - 600]` (duration from `duration_min`; a video too short for that window starts at 0; with no `duration_min` it starts at 0 and jumps once the player reports its length). When one ends, another random train video follows, never the same id twice in a row (with 2 or more). The next video is picked only among rows that are not known to be shorter than 30 minutes (`duration_min` >= 30 or unknown); if every row is known-short, all are eligible. No timer rotation; Next and Previous pick another random video; Pin replays the current one from a new offset when it ends. A failing video is skipped like a failing cam.
- Live mode is unchanged: same pool, rotation, web-only rules and music handoff.
