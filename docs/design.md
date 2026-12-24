# Window Seat design system

This document describes the design that ships in this repo: the bright fog-and-navy phone app, the night-field local player, and the TV receiver, under the Shade brand. The mocks live in the Paper file [Window Seat redesign v1](https://app.paper.design/file/01M7KCRQZVMH15C8SWE16RHQFE).

The full, newer system (Material 3 roles, Android, the 10-foot start, and the remaining audit fixes) lives in the Rams studio Window Seat DESIGN.md. Where the two disagree, that document wins; this one is kept in step as each piece lands here.

The live app keeps the product job (phone as remote, TV as the window) and feels like a polished consumer app: bright, calm, and easy to use one-handed. Local playback is the exception: once a cam is playing on the phone, it goes full screen, with controls overlaid on the picture. The old dark, gold-accent media player and its gold four-pane PWA icon are retired.

## Mood

**Maritime, late afternoon at a harbor window.** Soft sea fog on the walls, deep navy for ink and actions, one horizon-blue accent. The scene is a bright living room with a window open to water and city light, not a cinema or a travel brochure.

This is a deliberate step away from the old black-and-gold look, and also away from the common warm-linen-plus-terracotta palette. Airbnb is a reference for hospitality, spacing, and photography as the hero, not for coral buttons on cream.

On the TV, and on the phone's full-screen local player, the same palette goes nocturnal: the video is the picture, and type sits in a dark water-glass overlay that fades after a change.

## Personality

- Quiet hospitality, not a media-player chrome kit.
- One strong color moment (horizon blue or navy) rather than a rainbow of accents.
- Photography (the live cam) does the visual work. UI stays out of the way.
- Large, obvious controls, usable from the couch and with a thumb on a Pixel.

## Color

### Phone and start (bright)

Used on Home, the cam menu, the mix picker, and the casting remote.

| Token | Hex | Role | Object in the scene |
| --- | --- | --- | --- |
| `--color-canvas` | `#F3F5F7` | Page background | Sea fog on plaster |
| `--color-surface` | `#FFFFFF` | Sheets, menus, cards | Sail canvas |
| `--color-surface-raised` | `#EEF3F6` | Recessed wells, chip tracks | Shallow tide pool |
| `--color-ink` | `#102536` | Primary text, icons | Deep harbor water at dusk |
| `--color-ink-secondary` | `#4A5C68` | Meta, labels | Wet slate |
| `--color-ink-tertiary` | `#5A6B76` | Captions, timestamps (5.06:1 on canvas; was `#7B8B96`, 3.5:1) | Distant haze |
| `--color-line` | `#D5DEE4` | Hairline borders | Horizon mist |
| `--color-primary` | `#102536` | Primary buttons, key actions | Same navy as ink |
| `--color-primary-ink` | `#FFFFFF` | Text on primary | Sail canvas |
| `--color-accent` | `#2F6F8A` | Selected chips, links, playing state | Horizon blue |
| `--color-accent-soft` | `#E4F0F5` | Selected chip fill, pin highlight | Shallow water |
| `--color-focus` | `#2F6F8A` | Focus ring | Horizon blue |
| `--color-success` | `#2C6A4F` | In-rotation, connected | Harbor pine |
| `--color-danger` | `#8F3A3A` | Destructive or excluded | Channel marker |
| `--color-sleeping` | `#5A6B76` | Local times and Sleeping marks for night cams (was `#6B7C89`) | Late harbor haze |

### Night field (local full-screen player and TV)

Used on top of video only: the phone's full-screen local player, the TV lower third, and TV toasts. Never as the phone's default chrome on Home or sheets.

| Token | Value | Role |
| --- | --- | --- |
| `--color-night-field` | `#0A1A26` | Full-screen player field when no still is shown |
| `--color-night-glass` | `rgba(10, 26, 38, 0.78)` | Glass panels and scrims on the local player |
| `--color-accent-night` | `#8CC3D6` | The one night accent: pinned pill, playing or pinned marker, readable on video. Also the receiver's only accent. |
| `--color-on-glass` | `#F3F5F7` | Titles and primary labels on glass |
| `--color-on-glass-secondary` | `#A9B8C3` | Meta on glass |
| `--color-overlay` | `rgba(10, 26, 38, 0.78)` | Glass behind the TV lower third |
| `--color-overlay-strong` | `rgba(10, 26, 38, 0.86)` | TV toasts, Paused pill, command confirmation |
| `--color-overlay-ink` | `#F3F5F7` | Title, unavailable message |
| `--color-overlay-dim` | `#C9D3DA` | City, country, mix line, brand row |
| `--color-overlay-line` | `rgba(255, 255, 255, 0.16)` | Hairline on glass |

`--color-overlay-accent` (`#8EC4D4`) is retired: there is one night accent, `--color-accent-night`. On the receiver, `--color-field` (`#0A1A26`, same as the night field) is the ground for the launch splash, the fade between cams, the pause cover and the unavailable message.

The video itself stays untouched. No colored grade on the cam. A soft bottom scrim exists only while chrome is visible on the local player or the TV lower third is on screen.

### Mapping from the old app (retired)

| Old | Now |
| --- | --- |
| `#000` body, `#ffd27f` gold accent, cream type | Bright fog canvas and navy ink on the phone |
| Glass bar `rgba(18, 18, 24, 0.82)` | White sheets, and night glass only over video |
| Gold as the only accent | Horizon blue for selection and "now playing" only |

## Type

**Display:** Fraunces (soft optical serif). Wordmark, start-screen title, TV cam title. Weight 600 only (opsz axis on, SOFT 0, WONK 0). Tracking slightly tight on large sizes (`-0.02em` at 40px and up).

**UI:** Plus Jakarta Sans. Everything else: buttons, meta, lists, chips, mix titles. Weights 500 and 600 only (700 and the non-existent 650 are no longer used or loaded). Section labels use weight 500 with open tracking (`0.06em`).

**Japanese:** Noto Sans JP 500, for mix Japanese titles only. Cam names stay in the sheet language (almost always English).

**Mono:** Roboto Mono 500, debug surfaces only. It is requested only when Debug mode is turned on.

Web fonts are added after page load and are always optional: a failed or slow request never blocks the page.

If a family is missing at build time, fall back to `Source Serif 4` for display, `system-ui` for UI, and `Noto Sans JP` or `system-ui` for Japanese, and keep the same sizes.

### Phone scale

| Name | Size / line | Weight | Use |
| --- | --- | --- | --- |
| Display | 40 / 48 | Fraunces 600 | Start wordmark |
| Title | 28 / 34 | Plus Jakarta 600 | Sheet titles |
| Title sm | 22 / 28 | Plus Jakarta 600 | Now-playing cam name |
| Body | 16 / 24 | Plus Jakarta 500 | Lists, descriptions |
| Body sm | 14 / 20 | Plus Jakarta 500 | City, country, duration |
| Caption | 12 / 16 | Plus Jakarta 600, tracking 0.02em, sentence case, ink-secondary | "Right now" on the Home hero |
| Section label | 12 / 16 | Plus Jakarta 500, tracking 0.06em | Section labels, type tags |
| Button | 16 / 20 | Plus Jakarta 600 | Buttons |

### TV scale (10-foot, designed at 1920x1080)

Type must read from the couch, about 3 meters away. Sizes are px at 1080p and should scale with the viewport (`vw`, with a px minimum).

| Name | Size / line | Weight | Use |
| --- | --- | --- | --- |
| TV start title | 72 / 84 | Fraunces 600 | "Window Seat" on the 10-foot start (`?tv=1` and TV browsers) |
| TV title | 48 / 56 | Fraunces 600 | Cam name in the lower third |
| TV meta | 24 / 32 | Plus Jakarta 500 | City, country, then the local time in accent-night |
| TV mix | 24 / 32 | Plus Jakarta 500 | Current mix, English title |
| TV brand | 24 / 32 | Plus Jakarta 600, sentence case, no tracking | 24px Shade mark (night colors) plus "Window Seat" |
| TV toast, Paused pill | 32 / 40 | Plus Jakarta 600 | Command confirmation ("Pinned. Staying on this cam."), "Paused" |
| TV unavailable | 32 / 40 | Plus Jakarta 500 | "This window is closed for now. Next window in 5 seconds." |
| TV start line | 32 / 40 | Plus Jakarta 500 | The tagline on the 10-foot start |
| TV button | 32 / 40 | Plus Jakarta 600 | 88px tall pills on the 10-foot start |

Nothing on the TV is under 24px at 1080p, except the Debug strip.

The lower third (TV title, meta, mix, brand) is the exception to the px minimum: its CSS scales with `vh` only, so a 1280x720 TV (most Chromecast and Google TV receivers) shows it at the same share of the screen as 1080p. 720p TVs must not get the 1080p px sizes as floors. With a two-line title the box stays about a quarter of the screen height or less.

## Spacing

4px base. Use only these steps.

| Token | Value |
| --- | --- |
| `--space-4` | 4px |
| `--space-8` | 8px |
| `--space-12` | 12px |
| `--space-16` | 16px |
| `--space-20` | 20px |
| `--space-24` | 24px |
| `--space-32` | 32px |
| `--space-40` | 40px |
| `--space-48` | 48px |
| `--space-64` | 64px |

Rhythm: tight within a control (8 or 12), comfortable between related blocks (16 or 24), generous around a hero or a sheet title (32 or 40). Phone screen padding is 24px. TV safe area is 5% on every side (96px at 1920x1080), and the lower third stays inside it.

## Radii

| Token | Value | Use |
| --- | --- | --- |
| `--radius-sm` | 8px | Chips, small icon buttons |
| `--radius-md` | 16px | Buttons, list rows, inputs |
| `--radius-lg` | 24px | Sheets, video card, transport well |
| `--radius-xl` | 28px | Start card, sheet top corners (matches M3 extraLarge; was 32px) |
| `--radius-pill` | 999px | Primary CTA, cast pill, volume track, pin pill |

## Elevation

Shadows are cool and short, like light from a north window. No heavy 2010s card stacks.

- **Level 0:** flat on canvas, hairline `--color-line` if a boundary is needed.
- **Level 1 (resting card or video frame):** `0 8px 24px rgba(16, 37, 54, 0.08)`.
- **Level 2 (sheet or menu):** `0 16px 40px rgba(16, 37, 54, 0.12)`.
- **Level 3 (toast):** `0 8px 24px rgba(16, 37, 54, 0.18)`.

On TV and on the night field, prefer dim glass over drop shadows. Shadows disappear on a 10-foot dark screen.

## Iconography

Simple 24px line icons, 2px stroke, round caps and joins. Navy on bright surfaces, fog-white on night glass and on primary buttons. Do not use emoji as icons.

Needed set: previous, play, pause, next, volume (music note is acceptable next to the mix slider), pin, pinned, cam, mix, close, search, check, exclude, chevron, fullscreen, fullscreen_exit, Home back.

**Cast icons must be the official Google Cast (Material) glyphs:** a rectangle with signal arcs rising from the lower left. Use `cast` when idle and `cast_connected` when a session is live. Do not invent a substitute glyph.

Hit targets on the phone are at least 48px; the local player play / pause circle is 64px. The collapse (show / hide controls) button is 52px and always sits at the bottom right of the local player.

## Motion

Calm and short. The living room should feel still.

| Motion | Duration | Easing | Use |
| --- | --- | --- | --- |
| Fade | 200ms | ease-out | Sheets, toasts, chips |
| Slide | 280ms | cubic-bezier(0.2, 0.8, 0.2, 1) | Bottom sheets |
| Lower third in | 400ms | cubic-bezier(0.05, 0.7, 0.1, 1) | TV lower third: fade plus a 16px rise (fade only with reduced motion) |
| Cam crossfade | 400ms | ease | Existing cam blackout, keep this |
| Local chrome hold | 6s visible after a tap, then fade, except when paused or a sheet is open |  | Local player only |
| Lower third hold | 10s visible after a cam loads, then 800ms fade out | cubic-bezier(0.2, 0, 0, 1) | TV only |
| Pin toast hold | 5s visible after pinning, then fade |  | TV only |
| Press | 80ms | ease-out | Button scale to 0.98 |

No bounce. No looping decorative motion. The cam is already moving.

## Layout principles

- Phone artboards are Pixel-sized, 412x915, with a status bar except on the full-screen local player, where system bars are hidden.
- Local playback: the cam plays full screen with controls overlaid on the picture. A collapse button shows or hides the chrome. Exit full screen restores system bars and leaves the player.
- Casting: the phone drops the live video and becomes a remote. A clear "Casting to {room}" pill with the official connected Cast icon is always visible. The TV holds the picture.
- TV: full-bleed cam, no chrome except a lower third for the first 10 seconds after a cam loads, a 5-second pin toast, and a persistent Paused pill while paused.

## Component specs

### Wordmark

"Window Seat" in Fraunces 600, sentence case, with the Shade mark to its left: a cabin window with the blind pulled halfway down. The blind is the only color in the mark. On Home the mark uses day colors (frame `#102536`, blind `#2F6F8A`), about 48px tall (1.75 x the wordmark cap height), with a gap of about 0.67 x the cap height. Use the supplied art in `icons/shade/` (`mark.svg` day, `mark-night.svg` night); do not redraw, recolor or re-space it. The old four-pane window and the gold window glyph are retired.

### App icons and favicon

PWA, Apple and favicon art is the Shade mark: fog frame and night-accent blind on an ink `#102536` field.

- `/icons/icon-192.png`, `/icons/icon-512.png`, `/icons/maskable-512.png` (mark inside the 40% safe circle), `/icons/apple-touch-icon.png` (180x180, full-bleed).
- `/favicon.svg` (day colors, switches to fog and night accent under `prefers-color-scheme: dark`), `/favicon-32.png`, `/favicon.ico` (16, 32, 48).
- Manifest `theme_color` and `background_color` are `#F3F5F7`.

### TV launch splash

Until the first cam is playing, the receiver shows a full-screen splash on the night field `#0A1A26`: the stacked Shade lockup and the line "Opening a window", both part of the image (`icons/shade/receiver-splash-1920x1080.png`, with a 1280x720 version for 720p devices). When the first cam reaches PLAYING, the splash fades out over 1200ms (no fade with reduced motion) and does not come back for later cam changes, which keep the 400ms field fade.

### Primary button

Height 52px, pill radius, navy fill, white label in Plus Jakarta 600. Full width on the start screen. Hover and press darken one step toward `#0A1B28`.

### Ghost button

Same height, transparent fill, navy label, no border (or a hairline only if it sits on a busy photo). Used for "About and credits".

### Start screen (Home)

Bright canvas. Wordmark (Shade mark plus "Window Seat"), a one-line tagline, a "Right now" hero, a full-width Start watching button, then Cast to your TV (official Cast icon), then a quieter ghost action for "About and credits". When the Library has a recorded window, the Window tiles and a Music row with Change sit above Start watching (see `docs/modes.md`). There is no "Open in TV browser" button (removed in Modes round 2 phase 1).

This is the phone and desktop Home. TV browsers and `?tv=1` get the 10-foot start below instead.

### 10-foot start (TV browser and `?tv=1`)

When `body` has `.tv`, the phone card is replaced by a two-pane 10-foot layout on the same fog canvas with navy ink (the night field is for video only). Sizes are px at 1920x1080 and scale with the viewport (`min(100vh / 1080, 100vw / 1920)`), so they are exactly these values at 1080p and grow on 4K. Safe inset 5%: 96px left and right, 54px top and bottom.

- Left pane: the "Right now" cam still, 864px wide at 16:9, radius 24, media edge to edge. The "Right now" text card is not shown.
- Right pane: the Shade mark (88px) and "Window Seat" 72/84 Fraunces 600, the tagline 32/40 ink-secondary, then two 88px pills with 32/40 Plus Jakarta 600 labels: "Start watching" (navy, autofocused) and "Cast from your phone" (outlined). "Cast from your phone" opens a panel with a QR for the app, so someone on the couch can open it on a phone and Cast. "About and credits" stays one D-pad step below as a 72px ghost pill.
- Not shown: the phone "Cast to your TV" pill.
- D-pad focus: 4px `#8CC3D6` ring, 2px offset, focused start buttons scale to 1.04 (no scale with reduced motion). The 4px ring applies to every focusable on a TV browser.

Tagline: "Live windows onto the world, with soft music, made for your TV." This is intentionally wider than Japan. About copy can still lead with Japan.

The "Right now" label is sentence case in the Caption role, ink-secondary, not accent (accent is for actions and data only). The hero shows a current cam still, the local time in that city, and a short line about how many windows are awake. Example, for a Monday afternoon in Pacific time: "It's 9:51 AM in Tokyo." and "Morning on the harbor. 33 windows are awake." Counts come from the sheet plus the sleeping-cam rule, not from invented places.

### Local player

Full-screen night field, no status bar.

Follows the v2 Paper artboards "Playing locally", "Playing locally, pinned" and "Playing locally, paused".

- Full-bleed cam on the night field.
- Top scrim, about 120px: a back chevron with the word "Home" on the left (exit back to the start screen); the official Cast icon and fullscreen / fullscreen_exit on the right. All 48px hit targets, no glass circles.
- Bottom night-glass panel, top corners 24, padding 20 / 24 / 88, top to bottom:
  1. Cam title (Plus Jakarta 24/30 600, on-glass), then `{city}, {country} · {local time}` (14/20 500, on-glass-secondary).
  2. A row with the status on the left and a 36px "Pin cam" chip on the right. The status reads "Paused" (13/18 600, on-glass) while paused, otherwise "Next cam in M:SS" or "Pinned. Rotation off." (13/18 500, on-glass-secondary).
  3. A 2px hairline that fills with the rotation clock.
  4. Centered transport: previous, a 64px filled light play / pause circle (`#F3F5F7`, dark glyph), next.
  5. Music line: note icon, 8px volume track, "Music".
  6. Two 44px outline pills, "Cams" and "Mix" (text only, 1px `rgba(255, 255, 255, 0.28)` border), in a compact 280px cluster.
- Cast status stays off the glass unless something is actually wrong (a failed attempt or Cast unavailable).
- Collapse: a 52px night-glass circle with a light ring and a down chevron at the bottom right. It shows or hides the chrome and stays visible while the chrome is hidden. Auto-hide after 6 seconds, except when paused or a sheet is open.
- Exit full screen restores system bars.

### Pause and pin

These are independent controls with independent states: Playing, Pinned, Paused, and Paused and pinned. Never use the word "pause" on the pin control.

**Pause** is the large center transport button, icon only. It pauses the entire feed: the cam and the music. On resume, the cam jumps to the live edge and the mix continues where it stopped. While paused, the local player keeps chrome visible, and the TV shows a persistent "Paused" pill so a frozen frame is not mistaken for a crash.

**Pin** is a 36px chip in the status row (an outline chip with the pin icon on the local player), labeled "Pin cam" when idle (outline) and "Pinned" when on (filled with accent-night on the local player, accent-soft on the bright remote). Pin stops auto rotation and keeps showing the current cam. Music keeps playing. Next and previous while pinned still change the cam and keep the pin. Pin wins over the sleeping-cam skip: a pinned cam stays on screen even after local midnight.

The rotation hairline ("Next cam in 2:14") is visible only when rotation is on. When pinned, the status reads "Pinned. Rotation off." and the hairline hides. When paused (pinned or not), the status reads "Paused" and the hairline freezes.

### Transport controls

A centered cluster, like a music player:

- Previous cam (64px), on the local player only. The casting remote has no Previous cam.
- Pause / play (72px, filled circle, contrasting icon). This pauses or resumes the whole feed, not rotation.
- Next cam (64px).

Rotation interval ("Every 60s") is a quieter control in the cam menu, not in the transport row.

### Volume

A horizontal pill track, 8px tall, 44px hit height, navy fill for the current level, labeled "Music". Value `0` to `100`, step `5`, default `60` on the phone and `25` on a TV cast (saved separately). This slider controls only the mix. Cam audio is always muted. There is no cam volume control and no cam mute toggle. Helper copy in the mix picker: "Cam sound is always off."

### Cast state indicator

Use the official Material Cast icons, never a custom glyph.

- Idle: "Cast to your TV" with the `cast` icon, on Home and in the local player top scrim.
- Connecting: pill, canvas color, "Connecting to TV..."
- Connected: pill, `--color-accent-soft` fill, horizon-blue text, official `cast_connected` icon, "Casting to {room}". The phone shows no live cam. A small still or navy panel can stand in for the current window.
- Failed or "TV found, not connected": the same pill in danger-soft, plus a short status line. Do not hide the failure.

### Cam picker (sheet)

Follows the Rams v1 artboards in the Paper file (https://app.paper.design/file/01M8J84JT51ZW0ZP9R0X37GTZP/p-1-0), "Rams v1 - 1" through "5" plus Notes, including Stephane's comment fixes of 28 Nov 2026. Full-height phone sheet, canvas background. Calm, cinematic, and legible at couch distance. Touch targets are 48dp or more (chips may be 32dp visually with a 48dp hit area).

Header: "Cams", Done, and a short count. While casting, counts follow the TV pool and exclude phone-only cams. Hidden cams are not counted. Example: "77 in rotation. 16 asleep." The standalone line has no trailing period; when a second sentence follows, a period joins the two.

Now playing is pinned under the header: a still, "Now playing", the title, `{city}, {country} · {local time}`, and a 48dp jump-to control that scrolls the list to the current cam. No hunting for the highlighted row.

Filters sit under Now playing: "In rotation", "Region" (a menu of the four regions), and "Type" (a menu of types). These hide or show rows; they do not change checks. They replace the old country and category quick-pick chips.

List header: a count of the cams currently shown ("97 cams", or "11 cams match" while searching), plus All and None. All and None act on the cams shown, so a filter makes them precise (for example, All inside Japan). None shows a snackbar with Undo, through the same `setManyEnabled` path as a single check, for 6 seconds, one at a time. Undo restores exactly the cams that changed.

Regions: one flat list under four region headings, not 25 country accordions. The regions are Japan, Asia Pacific (including Oceania), Europe, and Americas, in that order. Each heading opens or closes its region (BL-35): when the sheet opens, the region of the cam playing is open and the others are closed (the first region with available cams when nothing plays), and a search or filter opens every region so no match hides behind a heading. Jump-to opens the playing cam's region. Each heading also has a tri-state checkbox, aligned with the row checks: checked when every shown cam of the region is in rotation, unchecked when none is, indeterminate when some are. A tap on it puts every shown cam of the region in rotation (or, when all already are, takes them out) through `setManyEnabled`, so a casting TV gets the pool once; it never opens or closes the region or the sheet. A quiet count of the region's cams sits beside the name. Within a region, keep the existing list order (the config sheet is already sorted Japan first, then west by UTC offset, then city and name, and the client does not re-sort). A cam with a blank country goes in Americas if it is clearly in that region, otherwise in Asia Pacific only when that is the honest fit; do not invent a fifth heading. Region headings are quiet typographic lines with a chevron, not sticky accordion cards.

Each row: a 20px checkbox, the name, the city (and the type when a search or type filter makes it useful), and a right-hand local time (14/20 regular, ink-secondary, tabular figures; muted to ink-tertiary when sleeping or unchecked; an "Asleep" mark when relevant). There is no separate play button. The checkbox only changes rotation. Tapping the rest of the row plays that cam now and does not change the checkbox. While casting, that plays the cam on the TV now and rotation continues. Pinning stays on the Pin cam button, never on a row tap. Playing a cam from its row can open a sleeping or unchecked cam. Pinning still wins over the night rule. The current cam is accented in the Now playing card; a Playing label may also appear as an exception on its list row.

Unavailable cams are hidden by default. While casting, phone-only cams (sheet `cast: no`; web-only SSDAI cams play on the TV since 2026-12-02.37) and cams that are unavailable right now stay out of the main list. One quiet row above the dock reads like "57 unavailable, hidden" with a Show action. Show reveals them in their own section at the bottom, disabled, with the reason ("Phone only" or "Unavailable right now"). Hide puts them away again. Hidden cams are not counted while they are hidden. On the phone's own player, cast: no cams look and play like any other cam, so they are not hidden as "Phone only".

Search and Settings sit in a bottom dock, both in thumb reach. Search is a calm 48dp field ("Search 97 cams") that matches title, city, region, country, type and tags. While a search is active the list shows matching rows, and region headings appear only when they have matches. When nothing matches the sheet says `No cams match "query"`. If unavailable cams also match, a quiet line can say so, with Show. Settings opens a modal bottom sheet titled "Rotation settings".

Rotation settings:

- Subtitle while casting: "Applies to the TV while casting."
- Skip sleeping cams is one switch row, on by default, with the caption "Cams where it is midnight to 6 AM sit out." It is session-only and resets each visit. A sleeping cam stays visible in list order, marked with its local time and an "Asleep" label, and sits out of rotation while the switch is on. The phone sends `skipSleeping` to the TV (`onlyDaytime` stays off). It replaced the three-way Time of day control (All hours, Skip night, Daytime) in Modes round 2 phase 1.
- Playback: "Change cam every", 30 s or 60 s, default 60 s, with the caption "How long each cam stays on the TV." (or on this phone when not casting).
- Lite mode is hidden while casting. It remains available for local play only, as a secondary control, with the caption that it is a smaller picture for slow connections on this phone.
- Include web-only cams (BL-31) is a switch row, on by default, with the caption "Web-only cams pause the TV's music while they play. Turn off to keep them out of the TV's automatic rotation. A cam you pick yourself still plays." Cam view (BL-32) is a two-option segmented control (radio pattern, arrow keys move and select): Whole picture (default) and Fill screen. See Cast settings.
- Done closes the sheet.
- Footer: list source and build, for example "List: Sheet, 154 cams, 16 mixes. TV build 2026-11-20.35."

Local times and the sleeping-cam rule use the sheet's `timezone` column, which holds an IANA name such as `Asia/Tokyo`. Country is no longer used to guess the clock. If a cell is blank or not a valid IANA name, the cam shows no local time and is never marked Asleep, so a missing value errs toward showing the cam.

Mock local times in the Rams v1 artboards use a 3:32 PM Pacific phone clock with Japan at 8:32 AM.

### Mix picker (sheet)

Same sheet pattern as the cam menu, following the v2 Mix picker artboard. Header "Music" (Title sm, 22/28 Jakarta 600), subtitle "Tap a mix to try it. Saved for {window}." (14/20 500, secondary), and Done (16/20 600, accent). When 2 or more genres have content, a tab per genre sits under the header. Tapping a mix plays it at once and the sheet stays open; the row reads Opening, then Playing, or Not playing after 20 seconds (see `docs/modes.md`).

**Shuffle is on by default for every session.** When it is on, Window Seat picks a random mix and plays it from the beginning. It does not start partway through a playlist, for now. When a mix ends, shuffle picks another random mix, never the same one twice in a row, and that one also starts at the beginning. The user can turn shuffle off for the current session. With it off, mixes play in sheet order from the current one.

Shuffle is a switch row: "Shuffle" (15/20 600) with the caption "On for every session, so it starts somewhere new." (12/16 500, secondary) and a 44x26 accent toggle.

Under it, the volume line: note icon, 8px track, and the numeric value (14/20, secondary), with the caption "Cam sound is always off." (12/16, tertiary). Mute, Pause and Next mix came after the artboard and stay available as a quiet row of small text controls under the volume line, not in the head of the sheet.

The sheet opens scrolled to the top so Shuffle and the volume line are visible. It does not scroll to the playing mix.

List of the 16 mixes, typographic rows with no card chrome, one current row:

- English title, 15/20 Jakarta 600, ink.
- Japanese title in Noto Sans JP, 13/18 500, secondary.
- Duration such as "141 min", 12/16, tertiary, trailing.
- The playing row is accent-soft with a 16px radius and 12/8 padding, with "Playing" (12/16 600, accent) stacked above the duration.

Tapping a row starts that mix immediately on the phone or, while casting, on the TV. The "Mixes by ..." credit sits at the bottom.

### TV overlay / lower third

Sits in the bottom-left of the 5% safe area. Max width `min(50vw, 960px)`, padding 24 x 32px, radius 24px, on `--color-overlay` glass. Sizes are px at 1080p and scale with `vh` (no px floors); the whole box, two-line title included, is at most about a quarter of the screen height.

- Cam name, TV title, overlay-ink, two lines at most.
- Meta: `{city}, {country}`, then the local time in accent-night after a 16px gap (no mid-dot). No type tag.
- Mix line: "Now playing: {mix}".
- Brand row: the 24px Shade mark in night colors (frame `#F3F5F7`, blind `#8CC3D6`) plus "Window Seat" in sentence case, overlay-dim.

The lower third shows for the first 10 seconds after the cam loads, then fades so more of the video is visible. After it fades, the quiet TV is video only.

A pin toast ("Pinned. Staying on this cam.") appears top-center in the safe area for 5 seconds after pinning, then fades. It is temporary, not persistent.

While the feed is paused, a persistent "Paused" pill stays on the TV, and the night field covers the cam so YouTube's paused UI never shows. The cover lifts when the cam is playing again.

### No YouTube chrome on the TV

The cam player runs with `controls=0`, `disablekb=1`, `fs=0`, `iv_load_policy=3`, `modestbranding=1`, `rel=0` and `playsinline=1`. Under the "Fill screen" Cam view its iframe is overscaled to 112% and centered, so the title bar and the "More videos" strip fall outside the frame; under the default "Whole picture" it is the 16:9 frame fitted inside the screen (no crop) and relies on those player settings, the pause cover and our own unavailable card instead (untested on a real TV). It takes no pointer events either way. The music player stays hidden behind the cam.

When a cam cannot play (a YouTube error such as 100, 101 or 150, no PLAYING within the load timeout, or a stall), the receiver cuts to the night field and shows "This window is closed for now. Next window in 5 seconds." centered, 32/40 Jakarta 500, over any YouTube error card, then moves on to the next cam with the existing skip. The message clears when the next cam is on screen. While a cam is still loading (UNSTARTED, BUFFERING or an unseen ad, up to 60s while anything is loading) the field stays dark, and after 3s a quiet "Loading cam..." card (same 32/40 Jakarta 500) shows in place of the black; it is not a failure and "This window is closed" does not appear. A cam that loads nothing at all for 8s is skipped quietly: no closed message, the Loading card (or the black field) simply stays up until the next cam is on screen. If every cam failed, it reads "This window is closed for now." while the receiver waits a minute before trying again.

No debug strip unless Debug mode is on. See Debug mode.

## Cast settings (BL-31, BL-32)

Two phone settings in the Rotation settings sheet that reach the TV. Both are stored on the phone (`windowSeat.includeWebOnly`,
`windowSeat.camView`), so unlike Skip sleeping cams they survive a reload. The phone sends one command,
`{type:"settings", includeWebOnly:boolean, camView:"whole"|"fill", silent:true}`, when either changes, when a new Cast session
pushes its choices, and on every join of a running TV (the saved values win; a join still never replaces the TV's lists). The
receiver checks each field, ignores anything else, keeps them in its state (and in every `state` reply as `includeWebOnly` and
`camView`) and applies them live. An older receiver ignores the unknown command; an older phone never sends it, so a new
receiver keeps its defaults (web-only cams included, Whole picture).

**Include web-only cams** (default on). Off removes web-only cams from the TV's AUTOMATIC rotation: the timer, the skip after a
failure, the retry, and the next and prev buttons (they walk the pool). The very first cam of a fresh receiver start is picked before the
phone's settings arrive, so it can still be a web-only cam.
Known limit: that first cam stays on for its slot even when the phone then applies the opt-out (no mitigation built).
A manual pick still plays a web-only cam: the `cam` command (a tap on a cam, "Show a cam now", pin). Rules:
- A pool with only web-only cams never gets stuck: the chosen cams, then the regular default cams, then any regular cam stand
  in; if the whole list is web-only the web-only cams are used as before.
- Failed cams never count as healthy. With the switch off the pool tries, in order: healthy checked regular cams, healthy
  regular default cams, any healthy regular cam, then healthy checked cams (web-only allowed), healthy default cams, any
  healthy castable cam. The phone's pool preview mirrors this. The all-failed retry only happens when nothing healthy is left.
- Flipping the switch never cuts what is on screen. A web-only cam that is playing finishes its slot and the rotation then
  moves to a regular cam; flipping back on adds them to the next picks.
- The spacing rule (never two web-only cams back to back) works the same with the switch on.
- It does not touch local phone playback (that never filtered web-only cams). The phone's Cams list keeps web-only cams
  selectable; its "in rotation" count for the TV leaves them out while the switch is off.

**Cam view** (default Whole picture). Whole picture fits the 16:9 cam frame inside the screen, centered, never cropped; any
spare area (a 4:3 screen) is the night field (#0a1a26). Fill screen is the earlier behavior exactly: on the TV an iframe 112% of
the screen at -6%/-6%, on the phone the frame covers the viewport. Whole picture removes the crop that kept YouTube's title bar
and "More videos" strip out of sight, so it depends on the player's own chrome settings (`controls=0`, `iv_load_policy=3`,
`modestbranding=1`, `rel=0`), the pause cover (in Whole picture the receiver also raises it while the cam is ENDED, PAUSED, CUED or UNSTARTED outside a load, and lifts it when the cam is PLAYING again or the next cam commits; Fill screen is unchanged), and our unavailable and loading cards, which are separate full-screen layers
on the night field and are unchanged. That was NOT checked on a real TV: if a YouTube title or end card shows there, set Fill
screen (or switch the default back in css/receiver.css). On the phone the local player follows the same setting (portrait: the
whole picture with bars above and below; Lite mode keeps its smaller render size); the casting remote's still images are
unchanged. No telemetry events are added for either setting.

## Interaction model

These decisions are locked for the v2 and v3 mocks.

1. **Pause pauses the entire feed.** Video and music both stop. Resume jumps the cam to the live edge and continues the mix.
2. **Pin stops auto rotation only.** The current cam stays on screen and music keeps playing. Pin and pause are visually distinct and can combine.
3. **Volume is for the mix only.** Cam audio is always muted, with no control for it.
4. **Inclusion from the full list, plus filters.** The in-rotation cams start checked. Users uncheck from that list, or use All / None on the cams currently shown. In rotation, Region and Type are filters that hide or show rows; they do not change checks. Skip sleeping cams is one session-only switch, on by default (midnight to 6 AM local sits out).

5. **While casting, the phone is a remote.** No live cam on the phone. On a light canvas, top to bottom: the casting pill with the official connected Cast icon and Stop casting beside it, a still of the current cam (navy panel until it loads), the cam title (Title, 22/28 600), and the place and local time ("Tokyo, Japan · 8:32 AM", place only when the time is unknown). Then a 48px Pin cam chip (or "Pinned" when on; hidden in a recorded window), a 72px filled play or pause circle, and Next cam (Next video in a recorded window); there is no Previous cam on the remote (removed in Modes round 2 phase 1). Then a music line (note icon, 8px volume track), the Window tiles when the Library has a recorded window, and two rows, "Cams" (with a count such as "77 in rotation"; "Videos" in a recorded window) and "Music", that open the same drawers as the local player; then a quiet footer of connection status ("Connected") and the TV build ("TV build 2026-12-12.44"). Do not show "Phone is a remote" or "The TV confirms each tap." There is no second cam or mix list on the remote itself. Skip sleeping cams and the rotation interval live in the Rotation settings sheet opened from the Cams dock; mute, shuffle and next mix live in the Music sheet. Lite mode is hidden while casting. On short phones (up to 600px wide and 860px tall, such as 360x740 and 390x844; BL-35) the remote tightens instead of dropping anything: a 150px picture, a 72px transport row, 84px Window tiles, 56px menu rows and 8px gaps, so every control from Stop casting to the footer fits above the fold with no scrolling.

6. **Local play is full screen.** Controls overlay the cam, with a collapse toggle and an exit.

7. **Debug mode is opt-in.** Off by default, toggled in About, resets every session (sessionStorage or in-memory, not localStorage), and synced to the TV while casting.
8. **Shuffle starts mixes from the top.** A random mix, played from the beginning.
9. **A paused TV rests after 30 minutes.** The Cast session ends so the TV can return to its ambient screen.
10. **Local time comes from the sheet's timezone column.** IANA names such as Asia/Tokyo.

Lite mode is hidden while casting. For local play, Lite mode stays available in Rotation settings but is secondary. They are not in the primary transport.

## Debug mode

Debug mode is a calm, opt-in diagnostic surface for the person running the app. It replaces the development-only strip, which was always on or set by a query flag.

- **Default:** off.
- **Where:** a "Debug mode" switch in the "This copy" card in About (opened from Home, About and credits), next to the build and list lines.
- **Helper:** "Shows build, list, and Cast details on this phone and on the TV. Off unless you turn it on. It resets when you reload the app."
- **Persistence:** sessionStorage or in-memory state on the phone, not localStorage. Off by default and on each new app load.
- **Sync:** while casting, the phone sends the existing `debug` command on `urn:x-cast:com.windowseat` (shown as windowseat STRING) with the current value. It sends it when the switch changes and again every time a session starts or resumes. The receiver hides its strip by default and shows it only after `debug` with value true. The strip turns off when the Cast session ends.
- **Off:** hides the phone overlay and the TV strip together.
- **Feedback toasts:** "Debug on." / "Debug on. Showing details on the TV too." / "Debug off."

Required fields:

| Field | Phone | TV |
| --- | --- | --- |
| Build stamp | Phone build, plus TV build while casting | Yes |
| List source and counts, timezone coverage | `sheet 44/16 · tz 44/44` | `List sheet 44/16` |
| Cast state | CAF state, session state, last cast attempt or error | CAF state, appstate, last in, error |
| Namespace | `windowseat STRING`, ns ok | `windowseat STRING`, ready-ns |
| Messages | rx and tx, mirrored from the TV | rx and tx |
| Now | Cam name and id, mix English and Japanese name and id | Cam id, mix id |

**Phone overlay.** A collapsed pill (`DEBUG  {build}`, with a status dot that turns danger red and reads `DEBUG  error` when there is an error). On the local player it sits centered in the top scrim. It stays visible at 70% opacity when the chrome auto-hides, and expands into a night-glass panel that drops from the top and never covers the bottom panel or the floating button. On the casting remote it is a slim row under the casting pill and expands as a white card under it, never over transport or volume. Labels use Caption. Values and ids use Roboto Mono 500 13/18 (debug surfaces only). "Copy details" copies one plain line.

**TV strip.** Bottom right in the 5% safe area, right-aligned, max 38% width. Overlay glass, 24/32 type, overlay-dim text, error text `#E8A3A3`. No auto-fade. It coexists with the lower third (bottom left, 960px max at 1080p) with a 2% gutter. The pin toast is top center and the Paused pill is top right, so there is no overlap. If space is ever contested, the strip moves; guest-facing elements do not. Hidden by default. The strip turns off when the Cast session ends.

## Pause timeout while casting

A Cast session that stays paused for 30 minutes ends so the TV can return to its ambient screen. The receiver owns the timer, so it still works if the phone sleeps. The timer starts when the feed pauses during a live session. Any phone command while paused (next, previous, pin, mix pick, volume) restarts it. Resume, stop casting, or an explicit disconnect from the phone cancels it. A phone that drops off or sleeps does not. Local play has no timeout.

- Remote hairline while paused, above the transport: "Paused. The TV rests after 30 minutes paused."
- At 25 minutes, the TV Paused pill adds "Closing in 5 minutes". Phone toast: "The TV will go back to its home screen in 5 minutes. Tap play to keep watching." A "Keep paused" button on the remote restarts the 30-minute timer without resuming.
- At 30 minutes, the phone Cast pill returns to idle. Toast: "Paused for 30 minutes, so the TV went back to its home screen. Cast again whenever you like."

## Out of scope for this pass

- A native Google TV app, or publishing the Cast app.
- The Android sender APK (comes after the web remote feels right).
- Changing `js/data.js`. The sheet is gaining a `timezone` column; this document describes how the UI uses it, but this PR does not edit the sheet.

