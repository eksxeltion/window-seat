"""Cams sheet region sections (Rams v1): one flat list under four region headings in list order, each heading opens or closes
its region (BL-35: only the playing cam's region starts open),
search, All and None on the cams shown with Undo, and the rows working under a heading (local player and casting remote).
No live sheet: gviz is aborted, so the built-in list (or a saved copy) is used.
Usage: test_cam_sections.py BASE_URL   (the site root, for example http://localhost:8000/)"""
import sys, os, json
from playwright.sync_api import sync_playwright
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
here = os.path.dirname(os.path.abspath(__file__))
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()

NOON_EU = "2026-11-17T12:30:00Z"
SHINJUKU = "u7kCTaCX_J4"
EIFFEL = "QI-PPEW2Bgc"
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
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


def ws(pg, expr):
    return pg.evaluate(f"()=>__windowSeat.{expr}")


def start(pg):
    pg.click("#start-btn")
    return wait_until(pg, "()=>__windowSeat.currentCamId() && !__windowSeat.state.pending && __yt.cam().state===1", 8000)


def open_cams(pg, remote=False):
    pg.click(("#remote" if remote else "#bar") + " [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")


def close_cams(pg):
    pg.click("#panel-cams [data-action=close-panel]")
    pg.wait_for_selector("#panel-cams", state="hidden")


def row(cid):
    return f'#cams-list .cam-row[data-id="{cid}"]'


def checked(pg, cid):
    return pg.get_attribute(f'{row(cid)} [data-action="toggle-cam"]', "aria-checked") == "true"


def region_of(pg, cid):
    return pg.evaluate("(id)=>document.querySelector(`#panel-cams .cam-row[data-id=\"${id}\"]`).closest('.cam-region')?.dataset.region || ''", cid)


def show_row(pg, cid):
    """Open the region heading that holds a cam (BL-35: only the playing cam's region starts open)."""
    sec = f'#cams-list .cam-region:has(.cam-row[data-id="{cid}"])'
    if pg.get_attribute(f"{sec} [data-action=region-toggle]", "aria-expanded") == "false":
        pg.click(f"{sec} [data-action=region-toggle]")


def visible_rows(pg):
    return pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-row')].filter(r=>!r.hidden && r.offsetParent!==null).map(r=>r.dataset.id)")


def in_view(pg, selector):
    return pg.evaluate("""(s)=>{const b=document.querySelector('#panel-cams .panel-body').getBoundingClientRect(); const r=document.querySelector(s).getBoundingClientRect();
      return r.height>0 && r.top>=b.top-1 && r.bottom<=b.bottom+1}""", selector)


def play_cam(pg, cid, remote=False):
    """Play a cam with a tap on its row and wait until it is the one showing."""
    show_row(pg, cid)
    pg.click(f"{row(cid)} [data-action=watch]")
    if remote:
        pg.wait_for_timeout(150)
        return True
    ok = wait_until(pg, f"()=>__windowSeat.currentCamId()==='{cid}' && !__windowSeat.state.pending && __yt.cam().state===1", 6000)
    return ok and pg.is_visible("#panel-cams")  # the drawer stays open on tap


SAVED = {
    "at": 1,
    "cams": [
        {"id": SHINJUKU, "title": "Shinjuku Station", "country": "Japan", "city": "Tokyo", "place": "Tokyo", "type": "street", "channel": "C", "default": True, "timezone": "Asia/Tokyo"},
        {"id": EIFFEL, "title": "Eiffel Tower", "country": "France", "city": "Paris", "place": "Paris", "type": "skyline", "channel": "C", "default": True, "timezone": "Europe/Paris"},
        {"id": "Yzl9offu5g8", "title": "Naha Airport", "country": "Japan", "city": "Naha", "place": "Naha", "type": "airport", "channel": "C", "default": True, "timezone": "Asia/Tokyo"},
    ],
    "mixes": [{"id": "nCtOCLv6eFY", "title": "M1", "en": "Mix one", "minutes": 60}],
}

with sync_playwright() as p:
    b = p.chromium.launch()

    def phone(init=None):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        if init:
            ctx.add_init_script(init)
        pg = ctx.new_page()
        pg.clock.set_fixed_time(NOON_EU)
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(800)
        return pg

    # ------------------------------------------------------------ 1. order, headings, no accordions
    pg = phone()
    cams = pg.evaluate("""async()=>{const {regionOf}=await import('/js/regions.js'); return (await import('/js/data.js')).CAMS.map(c=>({id:c.id,country:c.country,default:!!c.default,
      title:c.title,city:c.city,region:c.region||'',type:c.type||'',tags:c.tags||[],r:regionOf(c)}))}""")
    regions = ["Japan", "Asia Pacific", "Europe", "Americas"]
    have = [r for r in regions if any(c["r"] == r for c in cams)]
    check("started", start(pg))
    open_cams(pg)
    names = pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region')].filter(s=>!s.hidden).map(s=>s.querySelector('.cam-region-title').textContent)")
    check(f"headings: the regions with cams, in the fixed order ({names})", names == have and names[0] == "Japan")
    check("headings: every region section is in the DOM, none extra", pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region')].map(s=>s.dataset.region)") == regions)
    check(f"rows: every cam is in the DOM under #cams-list .cam-row ({len(cams)})", pg.locator("#cams-list .cam-row").count() == len(cams))
    for r in have:
        ids = pg.evaluate("(r)=>[...document.querySelectorAll(`#cams-list .cam-region[data-region=\"${r}\"] .cam-row`)].map(x=>x.dataset.id)", r)
        check(f"rows: {r} keeps the list order ({len(ids)})", ids == [c["id"] for c in cams if c["r"] == r])
    check("no country accordions; the only open/close controls are the region headings; no saved open state",
          pg.locator("#cams-list .cam-country, #cams-list .cam-country-head").count() == 0
          and pg.locator("#cams-list [aria-expanded]").count() == pg.locator("#cams-list [data-action=region-toggle]").count() == len(regions)
          and pg.evaluate("()=>localStorage.getItem('windowSeat.camsOpen')") is None)
    look = pg.evaluate("()=>{const t=document.querySelector('#cams-list .cam-region-title').closest('h3'); return [t.tagName, getComputedStyle(t).position]}")
    check(f"headings are typographic h3s, not sticky buttons ({look})", look[0] == "H3" and look[1] != "sticky")
    check("count: the standalone line has no trailing period and reads 'N in rotation'", pg.evaluate("()=>/^\\d+ in rotation(\\. \\d+ asleep\\.)?$/.test(document.querySelector('#cams-count').textContent)"))
    pg.context.close()

    # ------------------------------------------------------------ 2. the playing cam is easy to find
    pg = phone()
    check("playing: started", start(pg))
    open_cams(pg)
    paris = next(c["id"] for c in cams if c["id"] == EIFFEL)
    check("playing: play the Paris cam from its row", play_cam(pg, paris))
    check("playing: it is under Europe and marked Playing", region_of(pg, EIFFEL) == "Europe" and pg.is_visible(f"{row(EIFFEL)} .badge-now"))
    check("playing: Now playing names it", pg.text_content("#cams-now-title") == next(c["title"] for c in cams if c["id"] == EIFFEL))
    pg.evaluate("()=>{document.querySelector('#panel-cams .panel-body').scrollTop=0}")
    pg.click("#cams-jump")
    pg.wait_for_timeout(700)
    check("playing: jump-to scrolls its row into view", in_view(pg, row(EIFFEL)))
    pg.context.close()

    # ------------------------------------------------------------ 3. rows: local player
    pg = phone()
    check("local: started", start(pg))
    open_cams(pg)
    show_row(pg, SHINJUKU)
    before = checked(pg, SHINJUKU)
    pg.click(f"{row(SHINJUKU)} [data-action=toggle-cam]")
    check("local: the rotation checkbox toggles", checked(pg, SHINJUKU) != before and not ws(pg, f"isEnabled('{SHINJUKU}')"))
    pg.click(f"{row(SHINJUKU)} [data-action=toggle-cam]")
    check("local: and toggles back", checked(pg, SHINJUKU))
    check("local: play now from a row", play_cam(pg, SHINJUKU))
    close_cams(pg)
    pg.click("#pin-pill")
    check("local: pin from the player still works", ws(pg, "pinned()") is True)
    pg.click("#pin-pill")
    pg.context.close()

    # ------------------------------------------------------------ 3b. rows: casting remote
    pg = phone()
    check("remote: started", start(pg))
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>__mockCast.reply({type:'state',camId:'" + SHINJUKU + "',camTitle:'Shinjuku',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false})")
    pg.wait_for_timeout(200)
    # That reply answered the probe (the phone pushed); the TV then reports what it plays.
    pg.evaluate("()=>__mockCast.reply({type:'state',camId:'" + SHINJUKU + "',camTitle:'Shinjuku',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false})")
    pg.wait_for_timeout(200)
    open_cams(pg, remote=True)
    check("remote: the TV's cam is marked Playing and Now playing names it", pg.get_attribute(row(SHINJUKU), "class").find("is-current") >= 0 and pg.text_content("#cams-now-title") == "Shinjuku Station")
    ital = next(c["id"] for c in cams if c["country"] == "Italy")
    pg.evaluate("()=>__mockCast.sent.length=0")
    show_row(pg, ital)
    pg.click(f"{row(ital)} [data-action=toggle-cam]")
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cm = [m for m in msgs if m.get("type") == "cams"]
    check(f"remote: unchecking a cam sends the pool to the TV with both time flags ({len(cm)})", len(cm) == 1 and ital not in cm[0]["ids"] and not checked(pg, ital)
          and cm[0].get("skipSleeping") is True and cm[0].get("onlyDaytime") is False)
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{row(ital)} [data-action=watch]")
    pg.wait_for_timeout(200)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    check("remote: a row tap plays on the TV, does not pin, leaves the check", any(m.get("type") == "cam" and m.get("id") == ital for m in msgs)
          and not any(m.get("type") == "pin" for m in msgs) and not checked(pg, ital))
    pg.context.close()

    # ------------------------------------------------------------ 4. search
    pg = phone()
    check("search: started", start(pg))
    open_cams(pg)
    check("search: the field sits in the bottom dock, below the list", pg.evaluate("()=>document.querySelector('#cams-search').getBoundingClientRect().top >= document.querySelector('#panel-cams .panel-body').getBoundingClientRect().bottom - 1"))
    q = "harbor"
    exp = [c["id"] for r in regions for c in cams if c["r"] == r and q in " ".join([c["title"], c["city"], c["region"], c["country"], c["type"], *c["tags"]]).lower()]
    pg.fill("#cams-search", q)
    pg.wait_for_timeout(300)
    vis = visible_rows(pg)
    check(f"search '{q}': only the matching rows show, by region then list order ({len(vis)} of {len(exp)})", vis == exp and len(exp) >= 2)
    secs = pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region')].filter(s=>!s.hidden).map(s=>s.dataset.region)")
    check(f"search: only regions with matches show ({secs})", set(secs) == {c["r"] for c in cams if c["id"] in exp})
    check(f"search: the list line says N cams match ({pg.text_content('#cams-shown')!r})", pg.text_content("#cams-shown") == f"{len(exp)} cams match")
    check("search: the type shows on rows while searching", pg.is_visible(f"{row(exp[0])} .cam-type"))
    check("search: the clear control shows", pg.is_visible('#panel-cams [data-action="clear-search"]'))
    check("search: no empty line while there are matches", not pg.is_visible("#cams-empty"))
    pg.fill("#cams-search", "zzzq")
    pg.wait_for_timeout(200)
    check(f"search: empty line reads No cams match \"zzzq\" ({pg.text_content('#cams-empty')!r})", pg.is_visible("#cams-empty") and pg.text_content("#cams-empty") == 'No cams match "zzzq"' and not visible_rows(pg))
    check("search: All and None are disabled with nothing shown", pg.is_disabled("#cams-all") and pg.is_disabled("#cams-none"))
    pg.fill("#cams-search", "  ZZZQ ")
    check("search: the empty line shows the query as typed, trimmed", pg.text_content("#cams-empty") == 'No cams match "ZZZQ"')
    pg.click('#panel-cams [data-action="clear-search"]')
    check("search: clear empties the field and shows every row", pg.input_value("#cams-search") == "" and len(visible_rows(pg)) == len(cams))
    pg.focus("#cams-search")
    pg.keyboard.type("m n p")
    check("search: typing letters does not trigger player shortcuts or close the sheet", pg.is_visible("#panel-cams") and pg.input_value("#cams-search") == "m n p" and not ws(pg, "pinned()"))
    pg.context.close()

    # ------------------------------------------------------------ 5. All and None on the cams shown, with Undo
    pg = phone("localStorage.setItem('windowSeat.sheetConfig.v2', " + json.dumps(json.dumps(SAVED)) + ")")
    check("bulk: started", start(pg))
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>__mockCast.reply({type:'state',camId:'" + SHINJUKU + "',camTitle:'S',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false})")
    pg.wait_for_timeout(200)
    open_cams(pg, remote=True)
    check("bulk: saved copy gives Japan and Europe headings", pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-region')].filter(s=>!s.hidden).map(s=>s.dataset.region)") == ["Japan", "Europe"])
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Japan"]')
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click("#cams-none")
    check("bulk: None inside Region: Japan unchecks only the Japan cams", not checked(pg, SHINJUKU) and not checked(pg, "Yzl9offu5g8") and ws(pg, f"isEnabled('{EIFFEL}')"))
    snack = pg.text_content("#cams-snack-text")
    check(f"bulk: snackbar says '2 cams removed.' with Undo ({snack})", pg.is_visible("#cams-snack") and snack == "2 cams removed." and pg.is_visible("#cams-snack [data-action=undo-bulk]"))
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cm = [m for m in msgs if m.get("type") == "cams"]
    check(f"bulk: one pool message to the TV, the setManyEnabled path ({len(cm)})", len(cm) == 1 and SHINJUKU not in cm[0]["ids"] and EIFFEL in cm[0]["ids"])
    pg.click("#cams-snack [data-action=undo-bulk]")
    check("bulk: Undo restores the previous checks and hides the snackbar", checked(pg, SHINJUKU) and checked(pg, "Yzl9offu5g8") and not pg.is_visible("#cams-snack"))
    pg.click(row(SHINJUKU) + " [data-action=toggle-cam]")  # Japan is now 1 of 2
    pg.click("#cams-all")
    check(f"bulk: All on a partly checked view adds the rest, singular line ({pg.text_content('#cams-snack-text')!r})", pg.text_content("#cams-snack-text") == "1 cam added." and checked(pg, SHINJUKU))
    pg.click("#cams-snack [data-action=undo-bulk]")
    check("bulk: Undo of an All unchecks only the cam it added", not checked(pg, SHINJUKU) and checked(pg, "Yzl9offu5g8") and not pg.is_visible("#cams-snack"))
    pg.click("#cams-all")
    pg.click("#cams-all")
    check(f"bulk: All with every shown cam on changes nothing and says so ({pg.text_content('#toast')!r})", "already in rotation" in (pg.text_content("#toast") or ""))
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Europe"]')
    pg.click("#cams-none")
    check(f"bulk: one pending Undo at a time, the newest wins ({pg.text_content('#cams-snack-text')!r})", pg.text_content("#cams-snack-text") == "1 cam removed." and pg.locator("#cams-snack").count() == 1)
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click("#cams-snack [data-action=undo-bulk]")
    cm = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cm = [m for m in cm if m.get("type") == "cams"]
    check(f"bulk: Undo sends the restored pool to the TV once ({len(cm)})", len(cm) == 1 and EIFFEL in cm[0]["ids"])
    check("bulk: that Undo only restores Europe", checked(pg, EIFFEL) and checked(pg, SHINJUKU))
    pg.click("#cams-none")
    pg.focus("#cams-snack [data-action=undo-bulk]")
    pg.wait_for_timeout(5400)
    still = pg.is_visible("#cams-snack")
    pg.wait_for_timeout(900)
    check(f"bulk: the snackbar stays about 6 seconds then goes ({still})", still and not pg.is_visible("#cams-snack"))
    check("bulk: focus on Undo returns to None when it goes", pg.evaluate("()=>document.activeElement.dataset.action") in ("cams-none", "close-panel"))
    check("bulk: Undo is a no-op once it is gone, checks stay", not checked(pg, EIFFEL))
    pg.context.close()

    # ------------------------------------------------------------ 6. one row, two targets; quiet subtitles
    pg = phone()
    check("rowtap: started", start(pg))
    open_cams(pg)
    show_row(pg, SHINJUKU)
    tgl = f'{row(SHINJUKU)} [data-action="toggle-cam"]'
    box = lambda sel: pg.locator(sel).bounding_box()
    cb = box(tgl)
    check(f"rowtap: the checkbox hit area is at least 48dp ({cb['width']}x{cb['height']})", cb["width"] >= 47.5 and cb["height"] >= 47.5)
    before = checked(pg, SHINJUKU)
    pg.click(tgl)
    check("rowtap: a tap on the checkbox flips the check", checked(pg, SHINJUKU) != before)
    pg.click(tgl)
    check("rowtap: one toggle and one play target per row, not nested, no play circle",
          pg.evaluate("(s)=>{const r=document.querySelector(s);return r.querySelectorAll('[data-action=toggle-cam]').length===1 && r.querySelectorAll('[data-action=watch]').length===1 && !r.querySelector('[data-action=toggle-cam] [data-action=watch]') && !r.querySelector('.cam-play-dot')}", row(SHINJUKU)))
    wb = box(f"{row(SHINJUKU)} [data-action=watch]")
    rb = box(row(SHINJUKU))
    check(f"rowtap: the play target is the rest of the row ({wb['width']} of {rb['width']})", wb["width"] >= rb["width"] - cb["width"] - 2 and wb["height"] >= 47.5)
    other = next(c["id"] for c in cams if c["id"] != ws(pg, "currentCamId()") and c["country"] == "Japan")
    before = checked(pg, other)
    pg.locator(f"{row(other)} .cam-clock").click()
    ok = wait_until(pg, f"()=>__windowSeat.currentCamId()==='{other}' && !__windowSeat.state.pending", 6000)
    check("rowtap: the drawer stays open", pg.is_visible("#panel-cams"))
    check("rowtap: a tap on the clock plays the cam and leaves the check alone", ok and checked(pg, other) == before and ws(pg, "pinned()") is False)
    wh = pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-row')].filter(r=>!r.hidden).map(r=>r.querySelector('.cam-where').textContent)")
    check("subtitle: the city only, no country, no type", wh and all("·" not in w and "," not in w for w in wh) and "Tokyo" in wh
          and pg.locator("#cams-list .cam-row .cam-type:not([hidden])").count() == 0)
    pg.context.close()

    # ------------------------------------------------------------ 7. the dock stays put while the list scrolls
    pg = phone()
    check("dock: started", start(pg))
    open_cams(pg)
    pg.wait_for_timeout(500)  # the sheet's slide-in
    d0 = pg.evaluate("()=>document.querySelector('#panel-cams .cams-dock').getBoundingClientRect().top")
    pg.evaluate("()=>{const b=document.querySelector('#panel-cams .panel-body'); b.scrollTo(0, b.scrollHeight)}")
    pg.wait_for_timeout(300)
    d1 = pg.evaluate("()=>document.querySelector('#panel-cams .cams-dock').getBoundingClientRect().top")
    check(f"dock: search and Settings stay at the bottom after scrolling ({d0} -> {d1})", abs(d0 - d1) < 1 and pg.is_visible("#cams-search") and pg.is_visible('#panel-cams [data-action="open-settings"]'))
    check("dock: Now playing and the filters stay pinned at the top", pg.is_visible("#cams-now") and pg.is_visible("#cams-f-region"))
    pg.context.close()
    b.close()

print("FAILED:", fails) if fails else print("ALL PASS")
if logs:
    print(logs)
sys.exit(1 if fails or logs else 0)
