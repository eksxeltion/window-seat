"""BL-35 P2 (Kent's PR #66 note): on short phones the casting remote fits above the fold. At 360x740 and 390x844, with
the TV set up and playing: every remote control is still there and visible, Stop casting is fully on screen with
scrollY 0 (bottom <= the viewport height), the whole remote needs no scrolling, and nothing overlaps, spills past the
edges or clips its own text. Tap targets stay comfortable. Mock Cast sender, stubbed YouTube, no stills, no web fonts.
Usage: test_remote_fold.py PHONE_URL"""
import sys, os
from playwright.sync_api import sync_playwright
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

url = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


STOP = '#remote [data-cmd="stop"]'
# Every control on the phone remote, top to bottom. None may be dropped to save space.
CONTROLS = [
    ("casting pill", "#remote .remote-pill"),
    ("Stop casting", STOP),
    ("picture", "#remote .remote-picture"),
    ("cam title", "#remote-cam"),
    ("Pin cam", "#remote-pin"),
    ("Play/Pause", "#remote-play"),
    ("Next", '#remote [data-cmd="next"]'),
    ("music volume", "#remote-volume"),
    ("Window tiles", "#remote-modes"),
    ("Cams row", '#remote [data-action="open-cams"]'),
    ("Music row", '#remote [data-action="open-music"]'),
    ("footer", "#remote .remote-foot"),
]
# Pairs that sit side by side or stacked and must never overlap.
NO_OVERLAP = ["#remote .remote-pill", STOP, "#remote .remote-picture", "#remote-pin", "#remote-play", '#remote [data-cmd="next"]',
              "#remote .remote-music", "#remote-modes", '#remote [data-action="open-cams"]', '#remote [data-action="open-music"]',
              "#remote .remote-foot"]
TAPS = [STOP, "#remote-pin", "#remote-play", '#remote [data-cmd="next"]', '#remote [data-action="open-cams"]',
        '#remote [data-action="open-music"]', "#remote-modes .tile"]

BOX = """(sel)=>{const e=document.querySelector(sel); if(!e) return null; const r=e.getBoundingClientRect();
  return {l:r.left, t:r.top, r:r.right, b:r.bottom, w:r.width, h:r.height}}"""
CLIPPED = """(sel)=>[...document.querySelectorAll(sel)].filter(e=>e.offsetParent!==null)
  .filter(e=>e.scrollWidth>e.clientWidth+1 || e.scrollHeight>e.clientHeight+1).map(e=>e.className||e.id)"""
TILE_TEXT = """()=>[...document.querySelectorAll('#remote-modes .tile')].map(t=>{const a=t.getBoundingClientRect(),
  x=t.querySelector('.tile-text').getBoundingClientRect(); return {v:t.dataset.value, ok:x.top>=a.top-0.5 && x.bottom<=a.bottom+0.5 && x.left>=a.left-0.5 && x.right<=a.right+0.5}})"""
TV = ("()=>__mockCast.reply({type:'state',configured:true,build:'2026-12-17.49',videoMode:'live',camId:'hlbh4P0Mz8M',"
      "camTitle:'Odaiba and Rainbow Bridge',mixId:'nCtOCLv6eFY',mixTitle:'Running mix',volume:40,paused:false})")


def overlap(a, b):
    return min(a["r"], b["r"]) - max(a["l"], b["l"]) > 0.5 and min(a["b"], b["b"]) - max(a["t"], b["t"]) > 0.5


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in [(360, 740), (390, 844)]:
        tag = f"{w}x{h}"
        ctx = b.new_context(viewport={"width": w, "height": h}, has_touch=True, is_mobile=True)
        ctx.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
        ctx.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
        ctx.route("https://i.ytimg.com/**", lambda r: r.abort())
        ctx.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))
        pg.goto(url)
        pg.wait_for_timeout(2500)
        pg.evaluate("()=>__mockCast.start()")
        pg.wait_for_timeout(300)
        pg.evaluate(TV)
        pg.wait_for_selector("#remote:not([hidden])")
        pg.wait_for_timeout(500)
        check(f"{tag}: casting remote is showing", pg.is_visible("#remote") and pg.evaluate("()=>document.body.classList.contains('casting')"))

        # (a) every control is still present and visible
        for name, sel in CONTROLS:
            check(f"{tag}: {name} present and visible", pg.locator(sel).count() >= 1 and pg.is_visible(sel))
        check(f"{tag}: four Window tiles", pg.locator("#remote-modes .tile").count() == 4)
        check(f"{tag}: #remote-mix, #remote-status, #remote-debug, #remote-build in the DOM",
              all(pg.locator(s).count() == 1 for s in ("#remote-mix", "#remote-status", "#remote-debug", "#remote-build")))
        check(f"{tag}: Stop casting label", pg.text_content(STOP).strip() == "Stop casting")

        # (b) Stop casting fully above the fold with nothing scrolled; the whole remote fits
        scroll = pg.evaluate("()=>({y:scrollY, rt:document.querySelector('#remote').scrollTop})")
        check(f"{tag}: nothing scrolled ({scroll})", scroll["y"] == 0 and scroll["rt"] == 0)
        stop = pg.evaluate(BOX, STOP)
        check(f"{tag}: Stop casting above the fold ({stop})", stop["t"] >= 0 and stop["b"] <= h and stop["l"] >= 0 and stop["r"] <= w)
        fit = pg.evaluate("()=>{const r=document.querySelector('#remote'); return {sh:r.scrollHeight, ch:r.clientHeight}}")
        check(f"{tag}: the whole remote fits without scrolling ({fit})", fit["sh"] <= fit["ch"])
        for name, sel in CONTROLS:
            r = pg.evaluate(BOX, sel)
            check(f"{tag}: {name} inside the viewport ({r})", r["t"] >= 0 and r["b"] <= h + 0.5 and r["l"] >= -0.5 and r["r"] <= w + 0.5)

        # (c) no overlaps, no spills, no clipped text, comfortable taps
        boxes = {s: pg.evaluate(BOX, s) for s in NO_OVERLAP}
        hits = [(a, c) for i, a in enumerate(NO_OVERLAP) for c in NO_OVERLAP[i + 1:] if overlap(boxes[a], boxes[c])]
        check(f"{tag}: no controls overlap ({hits})", not hits)
        check(f"{tag}: no horizontal overflow", pg.evaluate("()=>document.documentElement.scrollWidth<=innerWidth && document.querySelector('#remote').scrollWidth<=document.querySelector('#remote').clientWidth"))
        clipped = pg.evaluate(CLIPPED, "#remote .remote-pill, #remote .remote-stop, #remote .remote-side button, #remote .remote-menu-title, #remote .tile-title, #remote .modes-label, #remote .remote-foot p")
        check(f"{tag}: no clipped labels ({clipped})", not clipped)
        tiles = pg.evaluate(TILE_TEXT)
        check(f"{tag}: tile titles and lines sit inside their tiles ({tiles})", all(t["ok"] for t in tiles))
        small = [(s, round(r["w"]), round(r["h"])) for s in TAPS for r in [pg.evaluate(BOX, s)] if r["h"] < 48 or r["w"] < 48]
        check(f"{tag}: tap targets at least 48x48 ({small})", not small)
        font = pg.evaluate("()=>[...document.querySelectorAll('#remote .remote-stop, #remote .remote-menu-title, #remote-cam')].map(e=>parseFloat(getComputedStyle(e).fontSize))")
        check(f"{tag}: Stop casting, menu titles and the cam title stay legible ({font})", min(font) >= 16)

        # A pause warning grows the lower half; Stop casting still never leaves the top row
        pg.evaluate("()=>__mockCast.reply({type:'state',paused:true,pauseWarning:true})")
        pg.wait_for_timeout(300)
        stop = pg.evaluate(BOX, STOP)
        check(f"{tag}: with the pause warning, Stop casting still above the fold ({stop})", pg.is_visible(STOP) and stop["t"] >= 0 and stop["b"] <= h)
        ctx.close()
    b.close()
print(logs)
sys.exit(1 if fails or logs else 0)
