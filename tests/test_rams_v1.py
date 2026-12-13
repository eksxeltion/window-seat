"""Rams v1 Cams menu at 412x915 (docs/design.md, Cam picker): casting and local states. Now playing on top, four region
headings, unavailable cams hidden behind one Show row, search and Settings in the bottom dock, the Rotation settings
sheet with one Time of day control, Lite mode only for local play, row tap plays now, the checkbox only changes
rotation, filters, All and None on the cams shown, and the quiet remote footer. Mock Cast sender, stubbed YouTube, no
sheet (gviz aborted, a saved copy of the built-in list is used).
Usage: test_rams_v1.py BASE_URL. Set WS_SHOT_DIR to also write built-*-412x915.png screenshots there."""
import sys, os, re, json
from playwright.sync_api import sync_playwright
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
here = os.path.dirname(os.path.abspath(__file__))
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()
SHOTS = os.environ.get("WS_SHOT_DIR", "")
STORE = "windowSeat.sheetConfig.v2"
# Monday 16 November 2026, 11:32 PM UTC: 8:32 AM in Tokyo, 12:32 AM in Paris (asleep), 3:32 PM in Los Angeles.
CLOCK = "2026-11-16T23:32:00Z"
TV_BUILD = "2026-12-12.41"
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=5000, arg=None):
    try:
        pg.wait_for_function(js, arg=arg, timeout=ms)
        return True
    except Exception:
        return False


def route(pg):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    pg.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())  # no sheet: the saved copy below is the list
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


def shot(pg, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        pg.screenshot(path=os.path.join(SHOTS, name))
        print("wrote", os.path.join(SHOTS, name))


def row(cam_id):
    return f'#panel-cams .cam-row[data-id="{cam_id}"]'


def checked(pg, cam_id):
    return pg.get_attribute(f'{row(cam_id)} [data-action="toggle-cam"]', "aria-checked") == "true"


def tod_now(pg):
    return pg.get_attribute('#cams-time-of-day [aria-checked="true"]', "data-value")


def visible_rows(pg):
    return pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-row')].filter(r=>!r.hidden && r.offsetParent!==null).map(r=>r.dataset.id)")


IN_DOCK = """(sel)=>{const e=document.querySelector(sel); const d=document.querySelector('#panel-cams .cams-dock'); if(!e||!d) return false;
  const r=e.getBoundingClientRect(), dr=d.getBoundingClientRect(); return d.contains(e) && r.height>0 && dr.bottom<=window.innerHeight+1 && dr.top>window.innerHeight*0.75}"""
BOX = "(sel)=>{const e=document.querySelector(sel); if(!e) return null; const r=e.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height,top:r.top,bottom:r.bottom}}"


def menu_structure(pg, tag, casting):
    """The shared Rams v1 structure, casting or not. The 48dp Show/Hide button check applies while casting because the
    fixture has a sheet "no" cam, the only thing that makes #cams-hidden-btn appear."""
    check(f"{tag}: Now playing card shown under the header, above the filters",
          pg.is_visible("#cams-now") and pg.evaluate("()=>{const n=document.querySelector('#cams-now').getBoundingClientRect(), h=document.querySelector('#panel-cams .panel-head').getBoundingClientRect(), f=document.querySelector('#panel-cams .cams-filters').getBoundingClientRect(); return n.top>=h.bottom-1 && n.bottom<=f.top+1}"))
    check(f"{tag}: Now playing says Now playing and the playing cam's title",
          "Now playing" in pg.text_content("#cams-now-label") and pg.text_content("#cams-now-title") == pg.evaluate("()=>document.querySelector('#cams-list .cam-row.is-current .cam-title')?.textContent"))
    heads = pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region-title')].filter(h=>h.offsetParent!==null).map(h=>h.textContent)")
    check(f"{tag}: four region headings, in order ({heads})", heads == ["Japan", "Asia Pacific", "Europe", "Americas"])
    check(f"{tag}: no country accordions or toggles", pg.locator("#panel-cams .cam-country, #panel-cams .cam-country-head, #panel-cams [aria-expanded].cam-region-title").count() == 0)
    check(f"{tag}: no old two time-of-day toggles or quick picks", pg.locator("#cams-skip-sleeping, #cams-only-daytime, #cams-quick").count() == 0)
    check(f"{tag}: no separate play button in a row", pg.locator("#panel-cams .cam-play, #panel-cams .cam-play-dot").count() == 0)
    check(f"{tag}: search in the bottom dock", pg.evaluate(IN_DOCK, "#cams-search"))
    check(f"{tag}: Settings in the bottom dock", pg.evaluate(IN_DOCK, '#panel-cams [data-action="open-settings"]'))
    for sel in ("#cams-search", '#panel-cams [data-action="open-settings"]', "#panel-cams .cam-row:not([hidden]) [data-action=toggle-cam]", "#panel-cams .cam-row:not([hidden]) [data-action=watch]", "#cams-jump") + (("#cams-hidden-btn",) if casting else ()):
        b = pg.evaluate(BOX, sel)
        check(f"{tag}: {sel} is 48dp or more tall ({b and b['h']})", b is not None and b["h"] >= 47.5)


with sync_playwright() as p:
    b = p.chromium.launch()

    probe = b.new_page()
    route(probe)
    probe.goto(base + "/receiver.html?debug=1")
    cams = probe.evaluate("async()=>(await import('./js/data.js')).CAMS.map(c=>({...c}))")
    regions = probe.evaluate("async()=>{const {regionOf}=await import('./js/regions.js'); const {CAMS}=await import('./js/data.js'); return Object.fromEntries(CAMS.map(c=>[c.id, regionOf(c)]))}")
    probe.close()
    check(f"regions: every built-in cam maps to one of the four regions ({sorted(set(regions.values()))})", set(regions.values()) <= {"Japan", "Asia Pacific", "Europe", "Americas"})
    # The built-in list has no Americas cam yet: add one so all four headings show.
    NYC = "AmErIcAs001"
    cams.append({"id": NYC, "title": "Times Square", "country": "United States", "city": "New York", "place": "New York", "type": "street",
                 "channel": "C", "default": True, "timezone": "America/New_York"})
    regions[NYC] = "Americas"
    japan = [c for c in cams if regions[c["id"]] == "Japan"]
    # Web-only / SSDAI cams are castable since BL-26: they sit in the main TV list while casting. Only the sheet's
    # explicit cast "no" keeps a cam off the TV (Phone only, hidden behind the Show row). A bare castable:false without
    # the original column is treated as castable, so the not-castable cam is marked through castNote.
    WEB = [japan[-1]["id"], japan[-2]["id"]]
    NOCAST = [japan[-3]["id"]]
    for c in cams:
        if c["id"] in WEB:
            c["castable"], c["castNote"] = True, "web-only"
        elif c["id"] in NOCAST:
            c["castable"], c["castNote"] = False, "no"
        else:
            c["castable"] = True
    cfg = {"at": 1, "cams": cams, "mixes": [{"id": "nCtOCLv6eFY", "title": "M1", "en": "Mix one", "minutes": 60}]}

    def phone():
        ctx = b.new_context(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True, device_scale_factor=1)
        ctx.add_init_script(f"localStorage.setItem({json.dumps(STORE)}, {json.dumps(json.dumps(cfg))})")
        pg = ctx.new_page()
        pg.clock.set_fixed_time(CLOCK)
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(800)
        return pg

    # ------------------------------------------------------------ (2) local player
    pg = phone()
    pg.click("#start-btn")
    check("local: started", wait_until(pg, "()=>__windowSeat.currentCamId() && !__windowSeat.state.pending && __yt.cam().state===1", 8000))
    pg.click("#bar [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.wait_for_timeout(300)
    menu_structure(pg, "local", False)
    check("local: web-only cams sit in the main list, not hidden as Phone only",
          all(pg.evaluate("(s)=>{const r=document.querySelector(s); return !r.hidden && !r.classList.contains('is-unavailable') && r.closest('#cams-list')!==null}", row(w)) for w in WEB)
          and pg.locator("#panel-cams .phone-mark:not([hidden])").count() == 0)
    check("local: nothing unavailable, so no hidden row", pg.is_hidden("#cams-hidden-row"))
    shot(pg, "built-local-412x915.png")
    pg.click('#panel-cams [data-action="open-settings"]')
    pg.wait_for_selector("#rotation-settings:not([hidden])")
    check("local: Rotation settings sheet opens", pg.text_content("#settings-title") == "Rotation settings")
    check("local: Lite mode is offered for local play", pg.is_visible("#cams-lite-row") and pg.is_visible("#cams-lite"))
    check("local: settings subtitle is about this phone", pg.text_content("#settings-sub") == "Applies to this phone.")
    for value, rules in (("all", [False, False]), ("day", [True, True]), ("skip", [True, False])):
        pg.click(f'#cams-time-of-day [data-value="{value}"]')
        got = pg.evaluate("()=>[__windowSeat.state.skipSleeping, __windowSeat.state.onlyDaytime]")
        check(f"local: {value} sets the phone's own rules {rules} ({got})", got == rules)
    pg.click("#cams-lite")
    lite = pg.evaluate("()=>({dis:[...document.querySelectorAll('#cams-interval [role=radio]')].every(b=>b.disabled), cap:document.querySelector('#interval-caption').textContent})")
    check(f"local: Lite mode locks the interval at 60 s ({lite})", lite["dis"] and "60 s" in lite["cap"])
    pg.click("#cams-lite")
    check("local: Lite off frees the interval", not pg.is_disabled('#cams-interval [data-value="30"]'))
    pg.click('#rotation-settings [data-action="close-settings"].settings-done')
    check("local: settings closes and focus returns to Settings", pg.is_hidden("#rotation-settings")
          and pg.evaluate("()=>document.activeElement.dataset.action") == "open-settings")
    cur_id = pg.evaluate("()=>__windowSeat.currentCamId()")
    other_region = next(r for r in ("Europe", "Asia Pacific", "Americas") if r != regions[cur_id])
    pg.click("#cams-f-region")
    pg.click(f'#cams-filter-menu [data-value="{other_region}"]')
    check("local: a Region filter hides the playing row", cur_id not in visible_rows(pg))
    pg.click("#cams-jump")
    pg.wait_for_timeout(700)
    jumped = pg.evaluate(f"""()=>{{const r=document.querySelector('{row(cur_id)}'), b=document.querySelector('#panel-cams .panel-body').getBoundingClientRect(), rr=r.getBoundingClientRect();
      return {{inView: rr.top>=b.top-1 && rr.bottom<=b.bottom+1, focus: r.contains(document.activeElement), chip: document.querySelector('#cams-f-region .chip-label').textContent}}}}""")
    check(f"local: jump-to clears the filter, scrolls to the playing row and focuses it ({jumped})", jumped == {"inView": True, "focus": True, "chip": "Region"})

    # Row tap plays now and leaves the checkbox alone; the checkbox only changes rotation.
    target = next(c["id"] for c in japan if c["id"] != pg.evaluate("()=>__windowSeat.currentCamId()") and c["id"] not in WEB)
    before = checked(pg, target)
    pg.click(f"{row(target)} [data-action=watch]")
    check("local: row tap plays that cam now", wait_until(pg, f"()=>__windowSeat.currentCamId()==='{target}' && __yt.cam().state===1", 6000))
    check("local: row tap does not flip the checkbox", checked(pg, target) == before)
    check("local: row tap does not pin", pg.evaluate("()=>__windowSeat.pinned()") is False)
    if not pg.is_visible("#panel-cams"):
        pg.click("#bar [data-action=open-cams]")
        pg.wait_for_selector("#panel-cams:not([hidden])")
    cur = pg.evaluate("()=>__windowSeat.currentCamId()")
    pg.click(f"{row(target)} [data-action=toggle-cam]")
    check("local: the checkbox toggles rotation", checked(pg, target) != before and pg.evaluate(f"()=>__windowSeat.isEnabled('{target}')") == (not before))
    check("local: the checkbox does not change the cam on screen", pg.evaluate("()=>__windowSeat.currentCamId()") == cur)
    pg.click(f"{row(target)} [data-action=toggle-cam]")
    check("local: the checkbox toggles back", checked(pg, target) == before)

    # Filters: Region, Type and In rotation hide and show rows without changing checks.
    checks0 = pg.evaluate("()=>[...document.querySelectorAll('#panel-cams [data-action=toggle-cam]')].map(c=>c.getAttribute('aria-checked')).join()")
    all_rows = visible_rows(pg)
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Japan"]')
    shown = visible_rows(pg)
    check(f"filters: Region: Japan shows only Japan cams ({len(shown)})", shown and all(regions[i] == "Japan" for i in shown) and len(shown) < len(all_rows))
    check("filters: the chip says Region: Japan", pg.text_content("#cams-f-region .chip-label") == "Region: Japan")
    check("filters: the count line says how many match", re.fullmatch(r"\d+ cams? match(es)?", pg.text_content("#cams-shown") or "") is not None)
    # All and None act on the cams shown.
    pg.click("#cams-none")
    pg.wait_for_timeout(100)
    check("filters: None unchecks only the Japan cams shown", all(not checked(pg, i) for i in shown)
          and all(checked(pg, c["id"]) == pg.evaluate(f"()=>__windowSeat.isEnabled('{c['id']}')") for c in cams[:3])
          and any(pg.evaluate(f"()=>__windowSeat.isEnabled('{c['id']}')") for c in cams if regions[c["id"]] != "Japan"))
    check("filters: None shows a snackbar with Undo", pg.is_visible("#cams-snack") and pg.is_visible('#cams-snack [data-action="undo-bulk"]'))
    pg.click('#cams-snack [data-action="undo-bulk"]')
    pg.wait_for_timeout(100)
    pg.click("#cams-f-type")
    first_type = pg.get_attribute('#cams-filter-menu [data-value]:not([data-value=""])', "data-value")
    pg.click(f'#cams-filter-menu [data-value="{first_type}"]')
    shown_t = visible_rows(pg)
    check(f"filters: Region plus Type {first_type} narrows further", all(regions[i] == "Japan" and next(c for c in cams if c["id"] == i)["type"] == first_type for i in shown_t))
    pg.click("#cams-f-type")
    pg.click('#cams-filter-menu [data-value=""]')
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value=""]')
    check("filters: clearing Region and Type shows every row again", visible_rows(pg) == all_rows)
    off = shown[0]
    pg.click(f"{row(off)} [data-action=toggle-cam]")
    pg.click("#cams-f-rotation")
    check("filters: In rotation hides the unchecked cam", off not in visible_rows(pg) and pg.get_attribute("#cams-f-rotation", "aria-pressed") == "true")
    pg.click("#cams-f-rotation")
    check("filters: In rotation off shows it again", off in visible_rows(pg))
    pg.click(f"{row(off)} [data-action=toggle-cam]")
    checks1 = pg.evaluate("()=>[...document.querySelectorAll('#panel-cams [data-action=toggle-cam]')].map(c=>c.getAttribute('aria-checked')).join()")
    check("filters: no filter changed a check", checks0 == checks1)
    # Search lives in the dock and narrows the list.
    pg.fill("#cams-search", japan[0]["city"] or japan[0]["title"])
    pg.wait_for_timeout(100)
    check("search: narrows the list", 0 < len(visible_rows(pg)) < len(all_rows))
    pg.click('#panel-cams [data-action="clear-search"]')

    # ------------------------------------------------------------ (1) casting
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(300)
    on_tv = next(c["id"] for c in japan if c["id"] not in NOCAST)
    pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{on_tv}',camTitle:'X',mixId:'nCtOCLv6eFY',mixTitle:'Mix one',pinned:false,interval:60,volume:60,muted:false,paused:false,build:'{TV_BUILD}',failedCams:[]}})")
    pg.wait_for_timeout(300)
    check("casting: body.casting on, remote shown", pg.evaluate("()=>document.body.classList.contains('casting')") and pg.is_visible("#remote"))
    # (4) Remote footer
    foot = pg.inner_text("#remote .remote-foot")
    print("remote footer:", repr(foot))
    check(f"remote: footer shows Connected ({pg.text_content('#remote-status')!r})", pg.text_content("#remote-status") == "Connected" and pg.is_visible("#remote-status"))
    check(f"remote: footer shows TV build {TV_BUILD}", pg.is_visible("#remote-build") and pg.text_content("#remote-build") == f"TV build {TV_BUILD}")
    check("remote: footer has Stop casting", pg.is_visible('#remote .remote-foot [data-cmd="stop"]') and pg.text_content('#remote .remote-foot [data-cmd="stop"]').strip() == "Stop casting")
    text = pg.inner_text("#remote")
    check("remote: no 'Phone is a remote' and no 'TV confirms each tap'", "Phone is a remote" not in text and "confirms each tap" not in text and "Phone is a remote" not in pg.content())
    pin, play = pg.evaluate(BOX, "#remote-pin"), pg.evaluate(BOX, "#remote-play")
    check("remote: Pin cam sits in the lower half, just above the transport", pin["top"] > 915 / 2 and pin["bottom"] <= play["top"])
    cams_btn = pg.text_content('#remote [data-action="open-cams"]')
    check(f"remote: Cams shows the rotation count ({cams_btn!r})", re.fullmatch(r"Cams\s*\d+ in rotation", cams_btn.strip()) is not None)

    if not pg.is_visible("#panel-cams"):
        pg.click('#remote [data-action="open-cams"]')
        pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.wait_for_timeout(300)
    menu_structure(pg, "casting", True)
    check("casting: Now playing follows the TV's cam", pg.text_content("#cams-now-title") == next(c["title"] for c in cams if c["id"] == on_tv))
    # Unavailable cams hidden by default behind one Show row.
    check("casting: only the sheet no cam is hidden by default, web-only cams sit in the main list", all(not pg.is_visible(row(w)) for w in NOCAST) and pg.is_hidden("#cams-unavail") and all(pg.evaluate("(s)=>{const r=document.querySelector(s); return r.closest('#cams-list')!==null && !r.closest('#cams-unavail')}", row(w)) for w in WEB))
    hid = pg.text_content("#cams-hidden-text")
    check(f"casting: one quiet row says how many are hidden ({hid!r})", pg.is_visible("#cams-hidden-row") and hid == f"{len(NOCAST)} unavailable, hidden" and pg.text_content("#cams-hidden-btn") == "Show")
    hr, dock = pg.evaluate(BOX, "#cams-hidden-row"), pg.evaluate(BOX, "#panel-cams .cams-dock")
    check("casting: the hidden row sits just above the dock", hr["bottom"] <= dock["top"] + 1)
    # Counts follow the TV pool and exclude phone-only cams.
    count = pg.text_content("#cams-count")
    n = int(count.split()[0])
    in_pool = pg.evaluate("()=>[...document.querySelectorAll('#panel-cams .cam-row[data-in-pool=true]')].map(r=>r.dataset.id)")
    print("casting count:", count, len(in_pool))
    check(f"casting: header count matches the TV pool and includes web-only cams and excludes the no cam ({count!r})",
          re.fullmatch(r"\d+ in rotation(\. \d+ asleep\.)?", count) is not None and n == len(in_pool) and not set(NOCAST) & set(in_pool) and all((w in in_pool) == bool(next(c for c in cams if c['id'] == w).get('default')) for w in WEB))
    shown_n = int(pg.text_content("#cams-shown").split()[0])
    check(f"casting: the list count leaves the hidden cams out ({shown_n})", shown_n == len(cams) - len(NOCAST))
    check("casting: the search placeholder counts only shown cams", pg.get_attribute("#cams-search", "placeholder") == f"Search {len(cams) - len(NOCAST)} cams")
    shot(pg, "built-casting-412x915.png")
    # Show reveals the disabled Unavailable section.
    pg.click("#cams-hidden-btn")
    pg.wait_for_timeout(150)
    check("casting: Show reveals the Unavailable section", pg.is_visible("#cams-unavail") and pg.text_content("#cams-unavail-title") == "Unavailable")
    look = [pg.evaluate("(s)=>{const r=document.querySelector(s); return {inSec: !!r.closest('#cams-unavail'), shown: r.offsetParent!==null, dis: r.querySelector('[data-action=toggle-cam]').getAttribute('aria-disabled'), mark: r.querySelector('.phone-mark').hidden ? '' : r.querySelector('.phone-mark').textContent}}", row(w)) for w in NOCAST]
    check(f"casting: Phone only rows are in that section, disabled, labeled ({look})", all(l["inSec"] and l["shown"] and l["dis"] == "true" and l["mark"] == "Phone only" for l in look))
    check("casting: the row now reads Showing N unavailable with Hide", pg.text_content("#cams-hidden-text") == f"Showing {len(NOCAST)} unavailable" and pg.text_content("#cams-hidden-btn") == "Hide")
    w_before = checked(pg, NOCAST[0])
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{row(NOCAST[0])} [data-action=toggle-cam]", force=True)
    pg.click(f"{row(NOCAST[0])} [data-action=watch]", force=True)
    pg.wait_for_timeout(300)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    check("casting: a Phone only row's checkbox does not change", checked(pg, NOCAST[0]) == w_before)
    check("casting: a Phone only row tap sends no cam to the TV and explains", not any(m.get("type") == "cam" for m in msgs) and "Phone only" in (pg.text_content("#toast") or ""))
    pg.click("#cams-hidden-btn")
    check("casting: Hide hides them again", pg.is_hidden("#cams-unavail") and pg.text_content("#cams-hidden-btn") == "Show")
    # A cam the TV reports as failed: hidden as Unavailable right now, and out of the count.
    bad = next(c["id"] for c in cams if regions[c["id"]] == "Europe" and c.get("default"))
    n_before = int(pg.text_content("#cams-count").split()[0])
    was_in_pool = pg.get_attribute(row(bad), "data-in-pool") == "true"
    pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{on_tv}',camTitle:'X',failedCams:['{bad}'],build:'{TV_BUILD}'}})")
    pg.wait_for_timeout(200)
    n_after = int(pg.text_content("#cams-count").split()[0])
    check(f"casting: a TV-failed cam is hidden and counted out ({n_before} -> {n_after}, {pg.text_content('#cams-hidden-text')!r})",
          not pg.is_visible(row(bad)) and pg.text_content("#cams-hidden-text") == f"{len(NOCAST) + 1} unavailable, hidden"
          and n_after == n_before - (1 if was_in_pool else 0))
    pg.click("#cams-hidden-btn")
    reason = pg.text_content(f"{row(bad)} .badge")
    check(f"casting: Show lists it with its reason ({reason!r})", pg.is_visible(row(bad)) and reason == "Unavailable right now"
          and pg.get_attribute(f"{row(bad)} [data-action=toggle-cam]", "aria-disabled") == "true")
    pg.click("#cams-hidden-btn")
    # The summary follows Region and Type, not only search: Show never opens an empty section.
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Americas"]')
    check("casting: Region with no unavailable matches hides the summary row", pg.is_hidden("#cams-hidden-row"))
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Japan"]')
    check(f"casting: Region: Japan counts only its unavailable cams ({pg.text_content('#cams-hidden-text')!r})", pg.text_content("#cams-hidden-text") == f"{len(NOCAST)} unavailable match{'' if len(NOCAST) == 1 else 'es'}, hidden")
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value=""]')
    pg.fill("#cams-search", next(c["title"] for c in cams if c["id"] == NOCAST[0]))
    pg.click("#cams-hidden-btn")
    check("casting: a search matching only a Phone only cam shows it after Show, with no empty line", pg.is_visible(row(NOCAST[0])) and pg.is_hidden("#cams-empty"))
    pg.click("#cams-hidden-btn")
    pg.click('#panel-cams [data-action="clear-search"]')
    pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{on_tv}',camTitle:'X',failedCams:[],build:'{TV_BUILD}'}})")
    pg.wait_for_timeout(200)
    # (3) Row tap while casting plays on the TV now, keeps rotation, does not pin or flip the checkbox.
    tap = next(c["id"] for c in japan if c["id"] not in NOCAST and c["id"] != on_tv)
    before = checked(pg, tap)
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{row(tap)} [data-action=watch]")
    pg.wait_for_timeout(300)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    print("row tap sent:", msgs)
    check("casting: row tap sends that cam to the TV", any(m.get("type") == "cam" and m.get("id") == tap for m in msgs))
    check("casting: row tap does not pin", not any(m.get("type") == "pin" and m.get("value") is True for m in msgs))
    check("casting: row tap does not flip the checkbox", checked(pg, tap) == before)
    if not pg.is_visible("#panel-cams"):
        pg.click('#remote [data-action="open-cams"]')
        pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{row(tap)} [data-action=toggle-cam]")
    pg.wait_for_timeout(300)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    check("casting: the checkbox sends the new pool to the TV, not a cam", checked(pg, tap) != before
          and any(m.get("type") == "cams" for m in msgs) and not any(m.get("type") == "cam" for m in msgs))
    pg.click(f"{row(tap)} [data-action=toggle-cam]")
    pg.wait_for_timeout(200)
    # Jump-to scrolls the list to the cam on the TV.
    pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{tap}',camTitle:'X',mixId:'nCtOCLv6eFY',mixTitle:'Mix one',pinned:false,interval:60,volume:60,muted:false,paused:false,build:'{TV_BUILD}',failedCams:[]}})")
    pg.wait_for_timeout(200)
    pg.evaluate("()=>{document.querySelector('#panel-cams .panel-body').scrollTop=99999}")
    pg.click("#cams-jump")
    pg.wait_for_timeout(700)
    inview = pg.evaluate(f"()=>{{const r=document.querySelector('{row(tap)}').getBoundingClientRect(), b=document.querySelector('#panel-cams .panel-body').getBoundingClientRect(); return r.top>=b.top-1 && r.bottom<=b.bottom+1}}")
    check("casting: jump-to scrolls the list to the current cam", inview)
    pg.evaluate("()=>{document.querySelector('#panel-cams .panel-body').scrollTop=0}")
    # Rotation settings sheet.
    pg.click('#panel-cams [data-action="open-settings"]')
    pg.wait_for_selector("#rotation-settings:not([hidden])")
    pg.wait_for_timeout(300)
    check("settings: Rotation settings sheet opens from the dock", pg.text_content("#settings-title") == "Rotation settings" and pg.get_attribute("#rotation-settings", "role") == "dialog")
    check("settings: applies to the TV while casting", pg.text_content("#settings-sub") == "Applies to the TV while casting.")
    segs = pg.evaluate("()=>[...document.querySelectorAll('#cams-time-of-day [role=radio]')].map(b=>[b.textContent.trim(), b.getAttribute('aria-checked')])")
    check(f"settings: Time of day is one segmented control, Skip night selected ({segs})", pg.locator("#rotation-settings [role=radiogroup]#cams-time-of-day").count() == 1
          and segs == [["All hours", "false"], ["Skip night", "true"], ["Daytime", "false"]])
    check("settings: the helper line", pg.text_content("#tod-help") == "Skip night: midnight to 6 AM local sits out. Daytime is 7 AM to 7 PM.")
    check("settings: Change cam every 30 s or 60 s", pg.is_visible("#cams-interval") and "Change cam every" in pg.text_content("#interval-title"))
    check("settings: Lite mode is not present while casting", not pg.is_visible("#cams-lite-row") and not pg.is_visible("#cams-lite") and "Lite mode" not in pg.inner_text("#rotation-settings"))
    check("settings: no old two toggles", pg.locator("#rotation-settings .switch").filter(has_text=re.compile("sleeping|daytime", re.I)).count() == 0)
    check(f"settings: the footer has the TV build", f"TV build {TV_BUILD}" in pg.text_content("#rotation-settings .settings-foot"))
    shot(pg, "built-settings-412x915.png")

    def last_cams():
        m = [json.loads(x["data"]) for x in pg.evaluate("()=>__mockCast.sent")]
        m = [x for x in m if x.get("type") == "cams"]
        return m[-1] if m else None

    for value, skip, day in (("all", False, False), ("day", True, True), ("skip", True, False)):
        pg.evaluate("()=>__mockCast.sent.length=0")
        pg.click(f'#cams-time-of-day [data-value="{value}"]')
        pg.wait_for_timeout(200)
        m = last_cams()
        check(f"settings: {value} sends skipSleeping={skip}, onlyDaytime={day} on the cams command ({m and (m.get('skipSleeping'), m.get('onlyDaytime'))})",
              m is not None and m.get("skipSleeping") is skip and m.get("onlyDaytime") is day
              and pg.get_attribute(f'#cams-time-of-day [data-value="{value}"]', "aria-checked") == "true")
    # Keyboard: each radiogroup is one tab stop; arrows move and select within it.
    tabbable = pg.evaluate("()=>[...document.querySelectorAll('#rotation-settings [role=radiogroup]')].map(g=>[...g.querySelectorAll('[role=radio]')].filter(b=>b.tabIndex>=0).map(b=>b.dataset.value))")
    check(f"settings: one tab stop per radiogroup, on the selected segment ({tabbable})", tabbable == [["skip"], ["60"], ["whole"]])
    pg.focus('#cams-time-of-day [data-value="skip"]')
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(150)
    m = last_cams()
    check("settings: ArrowRight moves to Daytime, selects it and sends it", tod_now(pg) == "day" and pg.evaluate("()=>document.activeElement.dataset.value") == "day"
          and m is not None and m.get("onlyDaytime") is True)
    pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(150)
    check("settings: ArrowRight wraps to All hours", tod_now(pg) == "all" and pg.evaluate("()=>document.activeElement.dataset.value") == "all")
    pg.keyboard.press("ArrowLeft")
    pg.keyboard.press("ArrowLeft")
    pg.wait_for_timeout(150)
    check("settings: ArrowLeft goes back to Skip night, focus stays in the group", tod_now(pg) == "skip" and pg.evaluate("()=>document.activeElement.closest('#cams-time-of-day')!==null"))
    pg.keyboard.press("Tab")
    check("settings: Tab leaves the group for the interval's selected segment", pg.evaluate("()=>document.activeElement.closest('#cams-interval')!==null && document.activeElement.getAttribute('aria-checked')==='true'"))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    check("settings: Escape closes the sheet and leaves the Cams sheet open", pg.is_hidden("#rotation-settings") and pg.is_visible("#panel-cams"))
    pg.close()

    check("nothing left the page", not telemetry_guard.hits)
    telemetry_guard.assert_no_leaks()
    b.close()

print("page errors:", logs)
print("FAILED:" if fails else "ALL PASS", fails)
sys.exit(1 if fails or logs else 0)
