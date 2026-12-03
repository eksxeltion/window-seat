"""Cams sheet (cam menu, Rams v1): the one Time of day control (All hours, Skip night, Daytime) in Rotation settings, All
and None, rows with local time and an Asleep mark, row tap plays now, Pin over the night rule, persistence of checks only,
and the same pool on the TV (the cams command keeps skipSleeping and onlyDaytime).
Runs against the stubbed YouTube IFrame API (tests/fake_youtube.js) and the mock Cast sender, with a fixed clock.
Usage: test_cam_menu.py BASE_URL   (the site root, for example http://localhost:8000/)"""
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

# Monday 16 November 2026, 4:51 PM Pacific: 9:51 AM in Tokyo, 11:51 AM in Sydney, 8:51 AM in Hong Kong,
# 1:51 AM in Paris and Rome (sleeping), 12:51 AM in London (sleeping).
NIGHT_EU = "2026-11-17T00:51:00Z"
# 12:30 UTC: 9:30 PM in Tokyo and 11:30 PM in Sydney (awake, not daytime), 1:30 PM in Paris and 12:30 PM in London.
NOON_EU = "2026-11-17T12:30:00Z"
SHINJUKU = "u7kCTaCX_J4"  # Tokyo, street
SHIODOME = "VM18f-IIUTw"  # Tokyo, skyline
EIFFEL = "QI-PPEW2Bgc"  # Paris, skyline
SAVED = {
    "at": 1,
    "cams": [
        {"id": SHINJUKU, "title": "Shinjuku Station", "country": "Japan", "city": "Tokyo", "place": "Tokyo", "type": "street", "channel": "C", "default": True, "timezone": "Asia/Tokyo"},
        {"id": EIFFEL, "title": "Eiffel Tower", "country": "France", "city": "Paris", "place": "Paris", "type": "skyline", "channel": "C", "default": True, "timezone": "Europe/Paris"},
        {"id": "Yzl9offu5g8", "title": "Naha Airport", "country": "Japan", "city": "Naha", "place": "Naha", "type": "airport", "channel": "C", "default": True, "timezone": ""},
        {"id": "z3OUPSoABJk", "title": "Sapporo City", "country": "Japan", "city": "Sapporo", "place": "Sapporo", "type": "skyline", "channel": "C", "default": True, "timezone": "Mars/Olympus"},
    ],
    "mixes": [{"id": "nCtOCLv6eFY", "title": "M1", "en": "Mix one", "minutes": 60}],
}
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
    pg.route("**/gviz/tq*", lambda r: r.abort())  # no sheet: the built-in list (or a saved copy) is used
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


def ws(pg, expr):
    return pg.evaluate(f"()=>__windowSeat.{expr}")


def start(pg):
    pg.click("#start-btn")
    return wait_until(pg, "()=>__windowSeat.currentCamId() && !__windowSeat.state.pending && __yt.cam().state===1", 8000)


def open_cams(pg):
    pg.click("#bar [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")


def row(pg, cam_id):
    return f'#cams-list .cam-row[data-id="{cam_id}"]'


def checked(pg, cam_id):
    return pg.get_attribute(f'{row(pg, cam_id)} [data-action="toggle-cam"]', "aria-checked") == "true"


def pressed(pg, sel):
    return pg.get_attribute(sel, "aria-pressed") == "true"



def all_rows_visible(pg):
    """Every row is shown (no filter hides one)."""
    return pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-row')].every(r=>!r.hidden)")


def open_settings(pg):
    pg.click('#panel-cams [data-action="open-settings"]')
    pg.wait_for_selector("#rotation-settings:not([hidden])")


def close_settings(pg):
    pg.click("#rotation-settings .settings-done")
    pg.wait_for_selector("#rotation-settings", state="hidden")


def tod(pg):
    """The selected Time of day: all, skip or day."""
    return pg.get_attribute('#cams-time-of-day [aria-checked="true"]', "data-value")


def set_tod(pg, value):
    open_settings(pg)
    pg.click(f'#cams-time-of-day [data-value="{value}"]')
    close_settings(pg)


def state_rules(pg):
    return pg.evaluate("()=>[__windowSeat.state.skipSleeping, __windowSeat.state.onlyDaytime]")


    def phone(clock, init=None):
        ctx = b.new_context(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True)
        if init:
            ctx.add_init_script(init)
        pg = ctx.new_page()
        pg.clock.set_fixed_time(clock)
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(800)
        return pg

    # ------------------------------------------------------------ built-in list carries timezones
    pg = phone(NIGHT_EU)
    zones = pg.evaluate("""async()=>{const {CAMS}=await import('/js/data.js'); const lt=await import('/js/localtime.js');
      return {n: CAMS.length, typed: CAMS.every(c=>typeof c.timezone==='string' && c.timezone.length>0), valid: CAMS.filter(c=>lt.isValidZone(c.timezone)).length,
              shinjuku: CAMS.find(c=>c.id==='u7kCTaCX_J4').timezone, eiffel: CAMS.find(c=>c.id==='QI-PPEW2Bgc').timezone}}""")
    check(f"data.js: every fallback cam has an IANA timezone string ({zones})", zones["typed"] and zones["valid"] == zones["n"] and zones["shinjuku"] == "Asia/Tokyo" and zones["eiffel"] == "Europe/Paris")
    hero = pg.text_content("#hero-time")
    check(f"home: hero shows local time from the built-in list without a sheet ({hero})", re.fullmatch(r"It's \d{1,2}:\d\d (AM|PM) in .+\.", hero) is not None)
    check("home: list is the built-in one", "built-in" in pg.text_content("#panel-cams .list-status"))

    # ------------------------------------------------------------ fresh load defaults
    check("player: started", start(pg))
    open_cams(pg)
    check("sheet: header reads Cams with a Done control", pg.text_content("#cams-title") == "Cams" and pg.text_content("#panel-cams [data-action=close-panel]").strip() == "Done")
    check("fresh load: Time of day is Skip night (skipSleeping on, onlyDaytime off)", tod(pg) == "skip" and state_rules(pg) == [True, False])
    exp = pg.evaluate("""async()=>{const {CAMS}=await import('/js/data.js'); const lt=await import('/js/localtime.js'); const d=new Date();
      const on=CAMS.filter(c=>c.default); return {awake: on.filter(c=>!lt.isSleeping(c,d)).length, asleep: on.filter(c=>lt.isSleeping(c,d)).length}}""")
    count = pg.text_content("#cams-count")
    check(f"sheet: count '{exp['awake']} in rotation. {exp['asleep']} asleep.' ({count})", count == f"{exp['awake']} in rotation. {exp['asleep']} asleep." and exp["asleep"] > 0)
    now = pg.evaluate("()=>({title: document.querySelector('#cams-now-title').textContent, cur: document.querySelector('#cams-list .cam-row.is-current .cam-title').textContent, focus: document.activeElement.dataset.action})")
    check(f"sheet: opens at the top, Now playing names the Playing cam, focus on Done ({now})", now["title"] == now["cur"] and now["focus"] == "close-panel"
          and pg.evaluate("()=>document.querySelector('#panel-cams .panel-body').scrollTop") == 0)
    open_settings(pg)
    labels = pg.evaluate("()=>[...document.querySelectorAll('#rotation-settings .settings-label')].map(e=>e.textContent)")
    check(f"settings: labels read Time of day and Playback ({labels})", labels == ["Time of day", "Playback"])
    check("settings: one helper line for the control", pg.text_content("#tod-help") == "Skip night: midnight to 6 AM local sits out. Daytime is 7 AM to 7 PM.")
    check("settings: the old two switches and their captions are gone", pg.locator("#cams-skip-sleeping, #cams-only-daytime").count() == 0
          and "Skip sleeping cams" not in pg.inner_text("#panel-cams") and "Only daytime" not in pg.inner_text("#panel-cams"))
    segs = pg.evaluate("()=>[...document.querySelectorAll('#cams-time-of-day [role=radio]')].map(b=>[b.textContent.trim(), b.getBoundingClientRect().height])")
    check(f"settings: three 48dp segments ({segs})", [x[0] for x in segs] == ["All hours", "Skip night", "Daytime"] and all(x[1] >= 47.5 for x in segs))
    check("settings: Interval and Lite live in the settings sheet", pg.locator("#rotation-settings [data-action=set-interval]").count() == 2 and pg.locator("#rotation-settings [data-action=lite]").count() == 1)
    close_settings(pg)

    # ------------------------------------------------------------ rows
    check("rows: the whole list (44)", pg.locator("#cams-list .cam-row").count() == 44 and all_rows_visible(pg))
    check("rows: name", "Shinjuku Station" in pg.text_content(f"{row(pg, SHINJUKU)} .cam-title"))
    check(f"rows: the city only ({pg.text_content(row(pg, SHINJUKU) + ' .cam-where')})", pg.text_content(f"{row(pg, SHINJUKU)} .cam-where") == "Tokyo")
    check("rows: local time 9:51 AM in Tokyo", pg.text_content(f"{row(pg, SHINJUKU)} .cam-clock") == "9:51 AM")
    check("rows: an awake cam has no Asleep mark", not pg.is_visible(f"{row(pg, SHINJUKU)} .sleep-mark"))
    check("rows: Paris shows 1:51 AM and Asleep", pg.text_content(f"{row(pg, EIFFEL)} .cam-clock") == "1:51 AM" and pg.is_visible(f"{row(pg, EIFFEL)} .sleep-mark") and pg.text_content(f"{row(pg, EIFFEL)} .sleep-mark") == "Asleep")
    check("rows: every row plays on tap (one watch target per row)", pg.locator("#cams-list .cam-row [data-action=watch]").count() == 44)
    label = pg.get_attribute(f"{row(pg, SHINJUKU)} [data-action=watch]", "aria-label")
    check(f"rows: the row keeps the accessible name 'Play Shinjuku Station now' ({label})", label == "Play Shinjuku Station now")
    check("rows: no play circle and no visible 'Play now' text", pg.locator("#panel-cams .cam-play-dot").count() == 0 and "Play now" not in pg.inner_text("#panel-cams"))
    stack = pg.evaluate(f"""()=>{{const r=document.querySelector('{row(pg, EIFFEL)}'); const t=r.querySelector('.cam-time'); const c=r.querySelector('.cam-clock').getBoundingClientRect(); const s=r.querySelector('.sleep-mark').getBoundingClientRect();
      const info=r.querySelector('.cam-info').getBoundingClientRect(); return {{inStack: !!t && t.contains(r.querySelector('.sleep-mark')) && t.contains(r.querySelector('.cam-clock')), under: s.top >= c.bottom - 1, right: c.left >= info.right - 1}}}}""")
    check(f"rows: local time and Asleep stack on the right ({stack})", stack["inStack"] and stack["under"] and stack["right"])
    check("rows: the sleeping cam stays checked", checked(pg, EIFFEL))

    pool = ws(pg, "rotationIds()")
    check("pool: Skip night keeps the sleeping Paris cam out of rotation", EIFFEL not in pool and SHINJUKU in pool)
    set_tod(pg, "all")
    check("pool: All hours puts the sleeping cam back (both flags off)", tod(pg) == "all" and state_rules(pg) == [False, False] and EIFFEL in ws(pg, "rotationIds()"))
    check("sheet: row still visible and still labeled Asleep with All hours", pg.is_visible(f"{row(pg, EIFFEL)} .sleep-mark"))
    set_tod(pg, "skip")
    check("pool: Skip night again takes it out", tod(pg) == "skip" and EIFFEL not in ws(pg, "rotationIds()"))

    # ------------------------------------------------------------ Daytime (7 AM to 7 PM local)
    pg.clock.set_fixed_time(NOON_EU)
    set_tod(pg, "day")
    pool = ws(pg, "rotationIds()")
    check("daytime: on (onlyDaytime on, skipSleeping stays on)", tod(pg) == "day" and state_rules(pg) == [True, True])
    check("daytime: Tokyo at 9:30 PM is out, Paris at 1:30 PM is in", SHINJUKU not in pool and SHIODOME not in pool and EIFFEL in pool)
    check("daytime: rows are not hidden", pg.locator("#cams-list .cam-row").count() == 44 and all_rows_visible(pg))
    set_tod(pg, "skip")
    check("daytime: Skip night puts the evening Tokyo cams back", SHINJUKU in ws(pg, "rotationIds()"))
    pg.clock.set_fixed_time(NIGHT_EU)

    # ------------------------------------------------------------ All and None (no filter: every cam shown)
    pg.click("#cams-none")
    check("None: every checkbox off, every row still visible", pg.evaluate("()=>[...document.querySelectorAll('#cams-list [data-action=toggle-cam]')].every(b=>b.getAttribute('aria-checked')==='false')") and all_rows_visible(pg))
    check("None: a snackbar with Undo", pg.is_visible("#cams-snack") and pg.is_visible('#cams-snack [data-action="undo-bulk"]'))
    all_ids = pg.evaluate("async()=>(await import('/js/data.js')).CAMS.map(c=>c.id)")
    check(f"None: sheet says rotation uses every cam ({pg.text_content('#cams-count')})", pg.text_content("#cams-count") == "No cams checked. Rotation uses every cam.")
    pool = ws(pg, "rotationIds()")
    # Inclusion is every usable cam; the time-of-day rules (Skip night) still apply, as on the TV.
    want = pg.evaluate("""async()=>{const {CAMS}=await import('/js/data.js'); const lt=await import('/js/localtime.js'); const s=__windowSeat.state;
      const rules={skipSleeping:s.skipSleeping, onlyDaytime:s.onlyDaytime}; const d=new Date(); const usable=CAMS.filter(c=>!s.failed.has(c.id));
      return {phone: lt.rotationPool(usable, rules, d).map(c=>c.id), sleeping: usable.filter(c=>lt.isSleeping(c,d)).map(c=>c.id)}}""")
    check(f"None: phone pool is rotationPool(every usable cam, rules, clock) ({len(pool)} of {len(all_ids)})", sorted(pool) == sorted(want["phone"]) and len(all_ids) == 44 and pool)
    check(f"None: Skip night keeps sleeping cams out ({len(want['sleeping'])} sleeping)", want["sleeping"] and EIFFEL not in pool and not set(pool) & set(want["sleeping"]))
    tv = pg.evaluate("""async(ids)=>{const {CAMS}=await import('/js/data.js'); const lt=await import('/js/localtime.js'); const s=__windowSeat.state;
      const chosen=ids.length ? CAMS.filter(c=>ids.includes(c.id)) : CAMS.filter(c=>c.default);
      return lt.rotationPool(chosen.filter(c=>!s.failed.has(c.id)), {skipSleeping:s.skipSleeping, onlyDaytime:s.onlyDaytime}, new Date()).map(c=>c.id)}""", all_ids)
    check(f"None: phone pool equals what the TV rotates from every cam id and the same rules ({len(tv)})", sorted(pool) == sorted(tv))
    pg.click("#cams-all")
    all_pool = ws(pg, "rotationIds()")
    check(f"All and None: same rotation pool under the same rules and clock ({len(all_pool)} vs {len(pool)})", sorted(all_pool) == sorted(pool))
    pg.click("#cams-none")
    check("None again: pool unchanged", sorted(ws(pg, "rotationIds()")) == sorted(pool))

    # ------------------------------------------------------------ fallback pool count: every checked cam is out by the rules
    pg.click(f"{row(pg, EIFFEL)} [data-action=toggle-cam]")
    pool = ws(pg, "rotationIds()")
    count = pg.text_content("#cams-count")
    check(f"fallback: only the sleeping Paris cam checked, Skip night, it still rotates ({pool})", pool == [EIFFEL] and tod(pg) == "skip")
    check(f"fallback: count matches the fallback pool, not 0 ({count})", count == "1 in rotation. 1 asleep.")
    pg.click(f"{row(pg, EIFFEL)} [data-action=toggle-cam]")
    pg.clock.set_fixed_time(NOON_EU)
    pg.click(f"{row(pg, SHINJUKU)} [data-action=toggle-cam]")
    pg.click(f"{row(pg, SHIODOME)} [data-action=toggle-cam]")
    set_tod(pg, "day")
    pool = ws(pg, "rotationIds()")
    count = pg.text_content("#cams-count")
    check(f"fallback: Daytime with only evening Tokyo cams checked keeps both rotating ({pool})", sorted(pool) == sorted([SHINJUKU, SHIODOME]))
    check(f"fallback: daytime count matches the fallback pool, not 0 ({count})", count == "2 in rotation")
    set_tod(pg, "skip")
    pg.click("#cams-none")
    pg.clock.set_fixed_time(NIGHT_EU)
    # Region: Japan plus All checks exactly the Japan cams (the old Japan quick pick).
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value="Japan"]')
    pg.click("#cams-all")
    jp = pg.evaluate("""()=>[...document.querySelectorAll('#cams-list .cam-row')].map(x=>({c: x.closest('.cam-region').dataset.region==='Japan', on: x.querySelector('[data-action=toggle-cam]').getAttribute('aria-checked')==='true'}))""")
    check("Region Japan + All: checks exactly the Japan cams", all(x["on"] == x["c"] for x in jp) and any(x["c"] for x in jp))
    pg.click("#cams-none")
    check("Region Japan + None: unchecks Japan only", not checked(pg, SHINJUKU) and all(not x for x in pg.evaluate("()=>[...document.querySelectorAll('#cams-list .cam-row')].map(x=>x.querySelector('[data-action=toggle-cam]').getAttribute('aria-checked')==='true')")))
    pg.click("#cams-f-region")
    pg.click('#cams-filter-menu [data-value=""]')
    pg.click("#cams-all")
    check("All: every checkbox on, every row visible", pg.evaluate("()=>[...document.querySelectorAll('#cams-list [data-action=toggle-cam]')].every(b=>b.getAttribute('aria-checked')==='true')") and all_rows_visible(pg))

    # ------------------------------------------------------------ persistence: checks survive, Time of day does not
    pg.click(f"{row(pg, SHINJUKU)} [data-action=toggle-cam]")
    check("uncheck Shinjuku from the row", not checked(pg, SHINJUKU) and SHINJUKU not in ws(pg, "rotationIds()"))
    set_tod(pg, "day")
    check("Time of day set to Daytime before reload", tod(pg) == "day")
    keys = pg.evaluate("()=>Object.keys(localStorage)")
    check(f"no time-of-day key in localStorage ({keys})", not any(re.search(r"sleep|daytime|night|timeofday", k, re.I) for k in keys))
    pg.reload()
    pg.wait_for_timeout(800)
    check("reload: started again", start(pg))
    open_cams(pg)
    check("reload: Time of day is Skip night again", tod(pg) == "skip" and state_rules(pg) == [True, False])
    check("reload: unchecked Shinjuku stays unchecked, All picks stay checked", not checked(pg, SHINJUKU) and checked(pg, EIFFEL) and checked(pg, SHIODOME))

    # ------------------------------------------------------------ Play now (tap the row)
    before_eiffel = checked(pg, EIFFEL)
    pg.click(f"{row(pg, EIFFEL)} [data-action=watch]")
    check("Play now: plays the sleeping Paris cam", wait_until(pg, f"()=>__windowSeat.currentCamId()==='{EIFFEL}' && !__windowSeat.state.pending && __yt.cam().state===1", 6000))
    check("Play now: checkbox unchanged", ws(pg, f"isEnabled('{EIFFEL}')") == before_eiffel)
    open_cams(pg)
    pg.click(f"{row(pg, SHINJUKU)} [data-action=watch]")
    check("Play now: plays an unchecked cam", wait_until(pg, f"()=>__windowSeat.currentCamId()==='{SHINJUKU}' && !__windowSeat.state.pending && __yt.cam().state===1", 6000))
    check("Play now: unchecked cam stays unchecked", ws(pg, f"isEnabled('{SHINJUKU}')") is False)

    # ------------------------------------------------------------ Pin wins over the night rule
    open_cams(pg)
    pg.click(f"{row(pg, EIFFEL)} [data-action=watch]")
    wait_until(pg, f"()=>__windowSeat.currentCamId()==='{EIFFEL}' && !__windowSeat.state.pending", 6000)
    check("Play now: does not pin", ws(pg, "pinned()") is False)
    pg.click("#pin-pill")
    pg.evaluate("()=>{__windowSeat.state.nextSwapAt=0}")
    pg.wait_for_timeout(2200)
    check("pin: the sleeping cam stays on screen with Skip night", ws(pg, "currentCamId()") == EIFFEL and ws(pg, "pinned()") is True)
    pg.click("#pin-pill")
    pg.evaluate("()=>{__windowSeat.state.nextSwapAt=0}")
    check("unpinned: rotation leaves the sleeping cam", wait_until(pg, f"()=>__windowSeat.currentCamId()!=='{EIFFEL}' && !__windowSeat.state.pending", 5000))
    check("unpinned: the next cam is awake and in the pool", ws(pg, "currentCamId()") in ws(pg, "rotationIds()"))

    # ------------------------------------------------------------ casting: the TV gets the same pool
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")  # probe reply: a fresh TV gets the phone's choices
    pg.wait_for_timeout(200)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cams = [m for m in msgs if m.get("type") == "cams"]
    check(f"cast: connect sends the checked pool and Skip night ({cams[:1]})", cams and cams[0].get("skipSleeping") is True and cams[0].get("onlyDaytime") is False and SHINJUKU not in cams[0]["ids"] and EIFFEL in cams[0]["ids"])
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click("#remote [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")
    check("cast: the Cams sheet opens over the remote", pg.is_visible("#cams-list") and pg.is_visible('#panel-cams [data-action="open-settings"]'))
    set_tod(pg, "all")
    pg.click(f"{row(pg, SHINJUKU)} [data-action=toggle-cam]")
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cams = [m for m in msgs if m.get("type") == "cams"]
    check(f"cast: All hours and a check go to the TV ({[(c['skipSleeping'], c['onlyDaytime'], len(c['ids'])) for c in cams]})", len(cams) == 2 and cams[0]["skipSleeping"] is False and cams[0]["onlyDaytime"] is False
          and cams[1]["skipSleeping"] is False and SHINJUKU in cams[1]["ids"])
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.click(f"{row(pg, EIFFEL)} [data-action=watch]")
    pg.wait_for_timeout(200)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    check(f"cast: a row tap plays on the TV ({msgs})", any(m.get("type") == "cam" and m.get("id") == EIFFEL for m in msgs) and not any(m.get("type") == "pin" for m in msgs))
    check("cast: the row tap leaves the checkbox alone", ws(pg, f"isEnabled('{EIFFEL}')") is True)
    pg.evaluate("()=>__mockCast.sent.length=0")
    if not pg.is_visible("#panel-cams"):
        pg.click("#remote [data-action=open-cams]")
        pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.click("#cams-none")
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cams = [m for m in msgs if m.get("type") == "cams"]
    check(f"cast: None sends every cam id, not an empty list ({[len(c['ids']) for c in cams]})", len(cams) == 1 and sorted(cams[0]["ids"]) == sorted(all_ids))
    pg.context.close()

    # ------------------------------------------------------------ casting: "Playing" follows the TV, not the stopped local player
    def now_showing(pg):
        return pg.evaluate("""()=>({cur: [...document.querySelectorAll('#cams-list .cam-row.is-current')].map(r=>r.dataset.id),
          badges: [...document.querySelectorAll('#cams-list .cam-row')].filter(r=>{const b=r.querySelector('.badge'); return !b.hidden && b.textContent==='Playing'}).map(r=>r.dataset.id)})""")

    def tv_state(pg, cam_id, title):
        pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{cam_id}',camTitle:'{title}',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false}})")
        pg.wait_for_timeout(100)

    pg = phone(NIGHT_EU)
    check("cast badge: started", start(pg))
    local = ws(pg, "currentCamId()")
    tv_cam = SHIODOME if local != SHIODOME else SHINJUKU
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.click("#remote [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")
    tv_state(pg, tv_cam, "TV cam")
    ns = now_showing(pg)
    check(f"cast badge: the TV's cam is Playing, not the stale local one (local {local}, tv {tv_cam}, {ns})", ns == {"cur": [tv_cam], "badges": [tv_cam]})
    tv_state(pg, EIFFEL, "Eiffel Tower")
    ns = now_showing(pg)
    check(f"cast badge: a later TV state moves the badge and Now playing ({ns})", ns == {"cur": [EIFFEL], "badges": [EIFFEL]} and pg.text_content("#cams-now-title") == "Eiffel Tower")
    pick = SHINJUKU if tv_cam != SHINJUKU else SHIODOME
    pg.click(f"{row(pg, pick)} [data-action=watch]")
    pg.wait_for_timeout(100)
    if not pg.is_visible("#panel-cams"):
        pg.click("#remote [data-action=open-cams]")
        pg.wait_for_selector("#panel-cams:not([hidden])")
    tv_state(pg, pick, "Picked")
    ns = now_showing(pg)
    check(f"cast badge: Play now that the TV confirms moves the badge ({ns})", ns == {"cur": [pick], "badges": [pick]})
    pg.click("#panel-cams [data-action=close-panel]")
    pg.wait_for_selector("#panel-cams", state="hidden")
    pg.click("#remote [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.click("#cams-jump")
    pg.wait_for_timeout(600)
    opened = pg.evaluate("()=>({inView: (()=>{const b=document.querySelector('#panel-cams .panel-body').getBoundingClientRect(); const r=document.querySelector('#cams-list .cam-row.is-current').getBoundingClientRect(); return r.top>=b.top-1 && r.bottom<=b.bottom+1})(), row: (document.activeElement.closest('.cam-row')||{dataset:{}}).dataset.id || null, cur: [...document.querySelectorAll('#cams-list .cam-row.is-current')].map(r=>r.dataset.id)})")
    check(f"cast badge: reopening keeps the TV's cam current, and jump-to brings it into view with focus ({opened})", opened == {"inView": True, "row": pick, "cur": [pick]})
    pg.context.close()

    # ------------------------------------------------------------ missing or invalid timezone errs toward showing the cam
    pg = phone(NIGHT_EU, init=f"localStorage.setItem('windowSeat.sheetConfig.v2', {json.dumps(json.dumps(SAVED))})")
    check("saved list: started", start(pg))
    open_cams(pg)
    for cid, label in (("Yzl9offu5g8", "blank"), ("z3OUPSoABJk", "invalid")):
        check(f"{label} timezone: no local time and no Asleep mark", pg.text_content(f"{row(pg, cid)} .cam-clock") == "" and not pg.is_visible(f"{row(pg, cid)} .sleep-mark"))
    set_tod(pg, "day")
    pool = ws(pg, "rotationIds()")
    check(f"blank and invalid timezones stay in rotation with Daytime ({pool})", "Yzl9offu5g8" in pool and "z3OUPSoABJk" in pool and EIFFEL not in pool)
    check(f"count: 3 in rotation. 1 asleep. ({pg.text_content('#cams-count')!r})", pg.text_content("#cams-count") == "3 in rotation. 1 asleep.")
    pg.context.close()

    # ------------------------------------------------------------ TV honors the pool and the rules
    rx = b.new_context(viewport={"width": 1920, "height": 1080}).new_page()
    rx.clock.set_fixed_time(NIGHT_EU)
    route(rx)
    rx.goto(base + "/receiver.html?debug=1")
    check("tv: a cam is playing", wait_until(rx, "()=>__receiver.state.camId && __yt.cam() && __yt.cam().state===1", 8000))
    rx.evaluate(f"()=>__receiver.send({{type:'cams', ids:['{SHINJUKU}','{SHIODOME}','{EIFFEL}'], skipSleeping:true, onlyDaytime:false}})")
    st = rx.evaluate("()=>__receiver.state")
    check("tv: state reports the rules", st["skipSleeping"] is True and st["onlyDaytime"] is False)
    seen = set()
    for _ in range(4):
        cur = rx.evaluate("()=>__receiver.state.camId")
        rx.evaluate("()=>__receiver.send({type:'next'})")
        wait_until(rx, f"()=>__receiver.state.camId!=='{cur}' && __yt.cam().state===1", 4000)
        seen.add(rx.evaluate("()=>__receiver.state.camId"))
    check(f"tv: next stays on awake checked cams, never the sleeping one ({seen})", seen <= {SHINJUKU, SHIODOME} and seen)
    rx.evaluate(f"()=>__receiver.send({{type:'cams', ids:['{SHINJUKU}','{SHIODOME}','{EIFFEL}'], skipSleeping:false, onlyDaytime:false}})")
    seen = set()
    for _ in range(4):
        cur = rx.evaluate("()=>__receiver.state.camId")
        rx.evaluate("()=>__receiver.send({type:'next'})")
        wait_until(rx, f"()=>__receiver.state.camId!=='{cur}' && __yt.cam().state===1", 4000)
        seen.add(rx.evaluate("()=>__receiver.state.camId"))
    check(f"tv: Skip off lets the sleeping cam rotate in ({seen})", EIFFEL in seen)
    rx.evaluate(f"()=>__receiver.send({{type:'cams', ids:['{SHINJUKU}','{SHIODOME}','{EIFFEL}'], skipSleeping:true}})")
    rx.evaluate(f"()=>__receiver.send({{type:'cam', id:'{EIFFEL}'}})")
    check("tv: a picked sleeping cam plays (Play now)", wait_until(rx, f"()=>__receiver.state.camId==='{EIFFEL}' && __yt.cam().state===1", 4000))
    rx.evaluate("()=>__receiver.send({type:'next'})")
    check("tv: next from the sleeping cam goes to an awake one", wait_until(rx, f"()=>['{SHINJUKU}','{SHIODOME}'].includes(__receiver.state.camId) && __yt.cam().state===1", 4000))
    rx.context.close()
    b.close()

print("FAILED:", fails) if fails else print("ALL PASS")
if logs:
    print(logs)
sys.exit(1 if fails or logs else 0)
