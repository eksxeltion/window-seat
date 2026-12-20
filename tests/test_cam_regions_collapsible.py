"""BL-35 Phase 2: collapsible regions in the Cams drawer, with a tri-state region checkbox.
a) Opening the drawer opens only the region of the cam playing; the rest start closed (the first region with an available
   cam when nothing plays). A new search query reopens regions closed by hand under the previous query.
b) A tap on a region heading opens or closes it.
c) The region checkbox is checked (all in rotation), unchecked (none) or indeterminate (some); a tap on it puts every cam
   of the region in or out of rotation, without opening or closing the region or the drawer, and a casting TV gets the pool.
d) A tap on a cam plays it at once and the drawer stays open.
A saved copy of the sheet is used (gviz is aborted), so the regions and cams are fixed.
Usage: test_cam_regions_collapsible.py BASE_URL   (the site root, for example http://localhost:8000/)"""
import sys, os, json
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
here = os.path.dirname(os.path.abspath(__file__))
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()

NOON_EU = "2026-11-17T12:30:00Z"
SHINJUKU, NAHA, EIFFEL, ROME, NYC = "u7kCTaCX_J4", "Yzl9offu5g8", "QI-PPEW2Bgc", "RomeCam0001", "NycCam00001"
REGION = {SHINJUKU: "Japan", NAHA: "Japan", EIFFEL: "Europe", ROME: "Europe", NYC: "Americas"}
SAVED = {
    "at": 1,
    "cams": [
        {"id": SHINJUKU, "title": "Shinjuku Station", "country": "Japan", "city": "Tokyo", "place": "Tokyo", "type": "street", "channel": "C", "default": True, "timezone": "Asia/Tokyo"},
        {"id": NAHA, "title": "Naha Airport", "country": "Japan", "city": "Naha", "place": "Naha", "type": "airport", "channel": "C", "default": True, "timezone": "Asia/Tokyo"},
        {"id": EIFFEL, "title": "Eiffel Tower", "country": "France", "city": "Paris", "place": "Paris", "type": "skyline", "channel": "C", "default": True, "timezone": "Europe/Paris"},
        {"id": ROME, "title": "Rome Piazza", "country": "Italy", "city": "Rome", "place": "Rome", "type": "street", "channel": "C", "default": True, "timezone": "Europe/Rome"},
        {"id": NYC, "title": "Times Square", "country": "United States", "city": "New York", "place": "New York", "type": "street", "channel": "C", "default": True, "timezone": "America/New_York"},
    ],
    "mixes": [{"id": "nCtOCLv6eFY", "title": "M1", "en": "Mix one", "minutes": 60}],
}
INIT = "localStorage.setItem('windowSeat.sheetConfig.v2', " + json.dumps(json.dumps(SAVED)) + ")"
fails, logs = [], []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=5000):
    try:
        pg.wait_for_function(js, timeout=ms)
        return True
    except Exception:
        return False


def route(pg):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    pg.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


def sec(region):
    return f'#cams-list .cam-region[data-region="{region}"]'


def row(cid):
    return f'#cams-list .cam-row[data-id="{cid}"]'


def expanded(pg):
    """The regions shown with their list open, in order."""
    return pg.evaluate("""()=>[...document.querySelectorAll('#cams-list .cam-region')].filter(s=>!s.hidden)
      .filter(s=>s.querySelector('[data-action=region-toggle]').getAttribute('aria-expanded')==='true' && s.querySelector('.cam-rows').offsetParent!==null)
      .map(s=>s.dataset.region)""")


def box_state(pg, region):
    return pg.evaluate("(s)=>{const b=document.querySelector(s+' [data-action=region-check]'); return b.indeterminate ? 'mixed' : b.checked ? 'checked' : 'unchecked'}", sec(region))


def on(pg, cid):
    return pg.evaluate(f"()=>__windowSeat.isEnabled('{cid}')")


def open_cams(pg, remote=False):
    pg.click(("#remote" if remote else "#bar") + " [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")


def close_cams(pg):
    pg.click("#panel-cams [data-action=close-panel]")
    pg.wait_for_selector("#panel-cams", state="hidden")


with sync_playwright() as p:
    b = p.chromium.launch()

    def phone():
        ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        ctx.add_init_script(INIT)
        pg = ctx.new_page()
        pg.clock.set_fixed_time(NOON_EU)
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(800)
        return pg

    # ------------------------------------------------------------ a) only the playing cam's region starts open
    pg = phone()
    pg.click("#start-btn")
    check("started", wait_until(pg, "()=>__windowSeat.currentCamId() && !__windowSeat.state.pending && __yt.cam().state===1", 8000))
    cur = pg.evaluate("()=>__windowSeat.currentCamId()")
    open_cams(pg)
    check(f"a) open: only the playing cam's region ({REGION.get(cur)}) is open", expanded(pg) == [REGION.get(cur)], expanded(pg))
    heads = pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region')].filter(s=>!s.hidden).map(s=>s.dataset.region)")
    check("a) every region with cams keeps its heading, in order", heads == ["Japan", "Europe", "Americas"], heads)
    closed = [r for r in heads if r != REGION.get(cur)]
    check("a) a closed region hides its rows and turns its chevron", all(not pg.is_visible(f"{sec(r)} .cam-rows") and "is-collapsed" in pg.get_attribute(sec(r), "class") for r in closed))
    check("a) each heading shows its cam count", [pg.text_content(f"{sec(r)} .cam-region-count") for r in heads] == ["2", "2", "1"])

    # ------------------------------------------------------------ d) a tap on a cam plays it, the drawer stays open
    target = NYC if REGION.get(cur) != "Americas" else EIFFEL
    tr = REGION[target]
    # ------------------------------------------------------------ b) a heading opens and closes its region
    pg.click(f"{sec(tr)} [data-action=region-toggle]")
    check(f"b) a tap on the {tr} heading opens it", pg.get_attribute(f"{sec(tr)} [data-action=region-toggle]", "aria-expanded") == "true" and pg.is_visible(row(target)))
    check("b) the other open region stays open", set(expanded(pg)) == {REGION.get(cur), tr})
    pg.click(f"{sec(tr)} .cam-region-title")
    check(f"b) a second tap (on the name) closes {tr}", pg.get_attribute(f"{sec(tr)} [data-action=region-toggle]", "aria-expanded") == "false" and not pg.is_visible(row(target)))
    pg.click(f"{sec(tr)} .cam-region-chevron")
    check("b) a tap on the chevron opens it again", pg.is_visible(row(target)) and pg.is_visible("#panel-cams"))

    pg.click(f"{row(target)} [data-action=watch]")
    ok = wait_until(pg, f"()=>__windowSeat.currentCamId()==='{target}' && !__windowSeat.state.pending && __yt.cam().state===1", 6000)
    check("d) a tap on a cam plays it at once", ok)
    check("d) the drawer stays open, the region stays open", pg.is_visible("#panel-cams") and pg.is_visible(row(target)))
    check("d) the tapped cam's check is unchanged", on(pg, target))
    close_cams(pg)
    open_cams(pg)
    check(f"a) reopened: only the new cam's region ({tr}) is open", expanded(pg) == [tr], expanded(pg))
    close_cams(pg)
    pg.evaluate("()=>{__windowSeat.state.currentCamId=null}")
    open_cams(pg)
    check("a) nothing playing: the first region opens", expanded(pg) == ["Japan"], expanded(pg))
    close_cams(pg)
    # Nothing playing and every cam of the first region unavailable: the first region with a usable row opens instead.
    pg.evaluate(f"()=>{{__windowSeat.state.failed.add('{SHINJUKU}'); __windowSeat.state.failed.add('{NAHA}')}}")
    open_cams(pg)
    check("a) nothing playing, Japan all unavailable: Europe opens, not a fully closed list", expanded(pg) == ["Europe"], expanded(pg))
    close_cams(pg)
    pg.evaluate(f"()=>{{__windowSeat.state.failed.delete('{SHINJUKU}'); __windowSeat.state.failed.delete('{NAHA}')}}")
    # A region closed under one search reopens when the query is replaced (no empty value in between).
    open_cams(pg)
    pg.fill("#cams-search", "shinjuku")
    check("search: a query opens the matching region", expanded(pg) == ["Japan"], expanded(pg))
    pg.click(f"{sec('Japan')} [data-action=region-toggle]")
    check("search: the matching region can be closed by hand", expanded(pg) == [], expanded(pg))
    pg.fill("#cams-search", "tokyo")
    check("search: replacing the query reopens the closed region", expanded(pg) == ["Japan"], expanded(pg))
    close_cams(pg)
    pg.evaluate(f"()=>{{__windowSeat.state.currentCamId='{target}'}}")

    # ------------------------------------------------------------ c) tri-state region checkbox
    open_cams(pg)
    pg.click(f"{sec('Japan')} [data-action=region-toggle]")  # open Japan too, to tap a single cam
    exp_before = expanded(pg)
    check("c) all in rotation: Japan is checked", box_state(pg, "Japan") == "checked")
    pg.click(f"{row(SHINJUKU)} [data-action=toggle-cam]")
    check("c) one of two out: Japan is indeterminate", box_state(pg, "Japan") == "mixed" and pg.evaluate(f"()=>document.querySelector('{sec('Japan')} [data-action=region-check]').indeterminate") is True)
    pg.click(f"{sec('Japan')} [data-action=region-check]")
    check("c) a tap on the indeterminate box puts every Japan cam in rotation", on(pg, SHINJUKU) and on(pg, NAHA) and box_state(pg, "Japan") == "checked")
    pg.click(f"{sec('Japan')} [data-action=region-check]")
    check("c) a tap on the checked box takes every Japan cam out", not on(pg, SHINJUKU) and not on(pg, NAHA) and box_state(pg, "Japan") == "unchecked")
    check("c) the row checks follow", pg.get_attribute(f"{row(SHINJUKU)} [data-action=toggle-cam]", "aria-checked") == "false" and pg.get_attribute(f"{row(NAHA)} [data-action=toggle-cam]", "aria-checked") == "false")
    check("c) other regions are untouched", on(pg, EIFFEL) and on(pg, ROME) and on(pg, NYC) and box_state(pg, "Europe") == "checked")
    check("c) the box does not open or close any region, the drawer stays open", expanded(pg) == exp_before and pg.is_visible("#panel-cams"))
    check("c) the checkbox and the heading toggle are separate controls", pg.evaluate("(s)=>{const b=document.querySelector(s+' [data-action=region-check]'); return !b.closest('[data-action=region-toggle]') && !b.querySelector('[data-action=region-toggle]')}", sec("Japan")))
    # A closed region's box works too and leaves it closed.
    closed_r = next(r for r in ("Europe", "Americas") if r not in exp_before)
    pg.click(f"{sec(closed_r)} [data-action=region-check]")
    check(f"c) a closed region's box ({closed_r}) unchecks its cams and it stays closed",
          box_state(pg, closed_r) == "unchecked" and closed_r not in expanded(pg) and all(not on(pg, c) for c, r in REGION.items() if r == closed_r))
    pg.click(f"{sec(closed_r)} [data-action=region-check]")
    check(f"c) and checks them again ({closed_r})", box_state(pg, closed_r) == "checked" and closed_r not in expanded(pg))
    pg.click(f"{sec('Japan')} [data-action=region-check]")
    check("c) Japan back to checked", box_state(pg, "Japan") == "checked")
    hit = pg.locator(f"{sec('Japan')} [data-action=region-check]").bounding_box()
    check(f"c) the box hit area is at least 48dp ({hit['width']}x{hit['height']})", hit["width"] >= 47.5 and hit["height"] >= 47.5)
    pg.context.close()

    # ------------------------------------------------------------ c) casting: the region box sends the pool to the TV once
    pg = phone()
    pg.click("#start-btn")
    wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1", 8000)
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    st = "()=>__mockCast.reply({type:'state',camId:'" + EIFFEL + "',camTitle:'Eiffel',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false})"
    pg.evaluate(st)
    pg.wait_for_timeout(200)
    pg.evaluate(st)
    pg.wait_for_timeout(200)
    open_cams(pg, remote=True)
    check("cast: the TV's cam region (Europe) is the one open", expanded(pg) == ["Europe"], expanded(pg))
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{sec('Europe')} [data-action=region-check]")
    cm = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cm = [m for m in cm if m.get("type") == "cams"]
    check(f"cast: one pool message without the Europe cams ({len(cm)})", len(cm) == 1 and EIFFEL not in cm[0]["ids"] and ROME not in cm[0]["ids"] and SHINJUKU in cm[0]["ids"])
    check("cast: the drawer and Europe stay open", pg.is_visible("#panel-cams") and expanded(pg) == ["Europe"])
    pg.context.close()
    b.close()

print("FAILED:", fails) if fails else print("ALL PASS")
if logs:
    print(logs)
sys.exit(1 if fails or logs else 0)
