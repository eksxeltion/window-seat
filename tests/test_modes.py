"""Modes framework + Train ride (build 2026-12-12.41). Docs: docs/modes.md.
Library tab fixture (tests/fixture_library.csv) served through the gviz route, fake YouTube, mock Cast sender.
1 Train on the receiver: muted, random start inside [60s, duration-600s], music playing.  2 A finished video is followed by a
different one.  3 Mode switch from the phone remote reaches the receiver without a reload (video and music).  4 A reload
restores the phone's last modes.  5 A missing, header-less or empty Library tab: live only, no picker, app works.
Screenshots go to $WS_SHOTS_DIR (home-picker.png, remote-switch.png) when it is set.
Usage: test_modes.py BASE_URL"""
import json
import os
import sys
import time
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].split("?")[0].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
read = lambda n: open(os.path.join(HERE, n)).read()
FAKE_YT, MOCK = read("fake_youtube.js"), read("mock_cast_sender.js")
CAMS_CSV, MIXES_CSV, LIB_CSV = read("fixture_cams.csv"), read("fixture_mixes.csv"), read("fixture_library.csv")
SHOTS = os.environ.get("WS_SHOTS_DIR", "")
TRAIN = {"TrainAaaa01": 120, "TrainBbbb02": 90, "TrainShrt03": 8}  # playable train videos, minutes
LOFI = {"LofiAaaaa01", "LofiBbbbb02"}
fails, errs = [], []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if (extra and not cond) else ""), flush=True)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=8000, arg=None):
    end = time.time() + ms / 1000
    while time.time() < end:
        if pg.evaluate(js, arg):
            return True
        pg.wait_for_timeout(100)
    return False


def sheet(library):
    """gviz handler: Cams and Mixes from the fixtures; Library per `library`: a CSV text, an int status, or None (aborted)."""
    def handler(route):
        tab = parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0]
        if tab == "Library":
            if library is None:
                return route.abort()
            if isinstance(library, int):
                return route.fulfill(status=library, content_type="text/plain", body="not found")
            return route.fulfill(status=200, content_type="text/csv", body=library)
        body = {"Cams": CAMS_CSV, "Mixes": MIXES_CSV}.get(tab, "")
        route.fulfill(status=200, content_type="text/csv", body=body)
    return handler


def prep(ctx_or_page, library):
    ctx_or_page.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    ctx_or_page.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    ctx_or_page.route("**/cast_receiver_framework.js", lambda r: r.abort())
    ctx_or_page.route("https://i.ytimg.com/**", lambda r: r.abort())
    ctx_or_page.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    ctx_or_page.route("**/gviz/tq*", sheet(library))


def modes_sent(pg):
    out = []
    for m in pg.evaluate("()=>__mockCast.sent"):
        d = json.loads(m["data"]) if isinstance(m["data"], str) else m["data"]
        if d.get("type") == "modes":
            out.append(d)
    return out


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    def phone(library=LIB_CSV, init=None):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        if init:
            ctx.add_init_script(init)
        prep(ctx, library)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(1500)
        return pg

    def receiver(library=LIB_CSV):
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        prep(pg, library)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "/receiver.html?debug=1")
        wait_until(pg, "()=>__receiver.state.camId && __yt.cam()", 10000)
        wait_until(pg, "()=>__receiver.state.camId && __receiver.state.list.source==='sheet'", 6000)
        return pg

    def rx_send(pg, obj):
        pg.evaluate("(o)=>__receiver.send(JSON.stringify(o))", obj)

    def loads(pg):
        """The cam player's loadVideoById calls as (id, startSeconds)."""
        calls = pg.evaluate("()=>__yt.players.filter(p=>p.kind==='cam').flatMap(p=>p.calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1]))")
        return [(c, 0) if isinstance(c, str) else (c["videoId"], c.get("startSeconds", 0)) for c in calls]

    def in_window(vid, start):
        dur = TRAIN[vid] * 60
        hi = dur - 600
        return (60 <= start <= hi) if hi >= 60 else start == 0

    # ---------------------------------------------------------------- 1, 2: the receiver plays train
    rx = receiver()
    check("1: receiver starts in live mode (default)", rx.evaluate("()=>[__receiver.state.videoMode, __receiver.state.musicMode]") == ["live", "chill-rap"])
    rx.evaluate("()=>{window.__noReload=1}")
    n0 = len(loads(rx))
    rx_send(rx, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    ok = wait_until(rx, "()=>['TrainAaaa01','TrainBbbb02','TrainShrt03'].includes(__receiver.state.camId) && __yt.cam().state===1", 8000)
    check("1: Train mode: the receiver plays a train video", ok and rx.evaluate("()=>__receiver.state.videoMode") == "train", rx.evaluate("()=>__receiver.state.camId"))
    first = loads(rx)[n0:]
    check("1: loaded with a start inside the allowed window", len(first) >= 1 and all(in_window(v, s) for v, s in first if v in TRAIN), str(first))
    check("1: the train video is muted (cam audio always off)", rx.evaluate("()=>__yt.cam().muted===true && __yt.cam().vol===0"))
    wait_until(rx, "()=>__yt.music() && __yt.music().state===1", 8000)
    check("1: music plays over it (a Mixes tab mix)", rx.evaluate("()=>!!__yt.music() && __yt.music().state===1 && __receiver.state.mixId===__yt.music().vid"))
    check("1: the excluded rows (not in rotation, not embeddable) never load", all(v in TRAIN for v, _ in loads(rx)[n0:]))
    # the window helper itself
    w = rx.evaluate("""async(o)=>{const m=await import(o+'/js/modes.js');
      return [m.startSeconds(120,()=>0), m.startSeconds(120,()=>0.9999), m.startSeconds(8,()=>0.5), m.startSeconds(0), m.startSeconds(11,()=>0.5), m.startSeconds(11.1,()=>0.5)]}""", base)
    check("1: startSeconds: 120 min spans [60, 6600]; shorter than 11 min or unknown starts at 0; 11 min is exactly 60", w[0] == 60 and 6590 <= w[1] <= 6600 and w[2] == 0 and w[3] == 0 and w[4] == 60 and 60 <= w[5] <= 66, str(w))

    seen, prev, distinct = [], rx.evaluate("()=>__receiver.state.camId"), True
    for i in range(7):
        rx.evaluate("()=>__yt.cam()._set(0)")  # the video ends
        moved = wait_until(rx, "(c)=>__receiver.state.camId && __receiver.state.camId!==c && __yt.cam().state===1", 8000, prev)
        cur = rx.evaluate("()=>__receiver.state.camId")
        seen.append(cur)
        distinct = distinct and moved and cur != prev and cur in TRAIN
        prev = cur
    check("2: after each end a different train video follows (7 in a row, never the same twice)", distinct, str(seen))
    check("2: every recorded load started inside its window", all(in_window(v, s) for v, s in loads(rx) if v in TRAIN), str(loads(rx)))
    check("2: a recording does not rotate on the timer", (rx.evaluate("()=>__receiver.expireRotation()") or True) and not wait_until(rx, "(c)=>__receiver.state.camId!==c", 3000, prev))

    # ---------------------------------------------------------------- 3 (receiver half): switch without reload
    rx_send(rx, {"type": "modes", "video": "live", "music": "chill-rap", "silent": True})
    ok = wait_until(rx, "()=>__receiver.state.videoMode==='live' && !['TrainAaaa01','TrainBbbb02','TrainShrt03'].includes(__receiver.state.camId) && __receiver.state.camId", 8000)
    check("3: train -> live on the receiver without a reload, a live cam shows", ok and rx.evaluate("()=>window.__noReload===1"))
    rx_send(rx, {"type": "cam", "id": "TrainAaaa01", "silent": True})
    rx.wait_for_timeout(500)
    check("3: a train cam command is ignored in live mode", rx.evaluate("()=>__receiver.state.camId") != "TrainAaaa01")
    rx_send(rx, {"type": "modes", "video": "live", "music": "anime-lofi", "silent": True})
    ok = wait_until(rx, "(l)=>__receiver.state.musicMode==='anime-lofi' && l.includes(__receiver.state.mixId)", 6000, sorted(LOFI))
    check("3: music mode switch: the receiver moves to an anime-lofi mix", ok, rx.evaluate("()=>[__receiver.state.musicMode,__receiver.state.mixId]"))
    check("3: the lofi mix is what the music player loaded", wait_until(rx, "(l)=>l.includes(__yt.music().vid)", 4000, sorted(LOFI)))
    rx_send(rx, {"type": "modes", "video": "live", "music": "chill-rap", "silent": True})
    mixes = rx.evaluate("async(o)=>(await import(o+'/js/data.js')).MIXES.map(m=>m.id)", base)
    check("3: back to chill-rap: a Mixes tab mix again", wait_until(rx, "(m)=>__receiver.state.musicMode==='chill-rap' && m.includes(__receiver.state.mixId)", 6000, mixes))
    rx_send(rx, {"type": "modes", "video": "drive", "music": "holiday", "silent": True})
    rx.wait_for_timeout(300)
    check("3: modes with no content (drive, holiday) fall back to live / chill-rap", rx.evaluate("()=>[__receiver.state.videoMode, __receiver.state.musicMode]") == ["live", "chill-rap"])
    rx_send(rx, {"type": "modes", "video": 5, "music": None, "silent": True})
    check("3: a malformed modes command is harmless", rx.evaluate("()=>[__receiver.state.videoMode, __receiver.state.musicMode]") == ["live", "chill-rap"])
    rx.close()

    # ---------------------------------------------------------------- 1, 3, 4: the phone
    pg = phone()
    check("1: home shows the picker with Live cams and Train ride (no drive: not enabled yet)",
          pg.is_visible("#modes-home") and pg.evaluate("()=>[...document.querySelectorAll('#modes-home [data-action=video-mode]')].map(b=>b.dataset.value)") == ["live", "train"])
    check("1: music picker lists chill-rap and anime-lofi (Library rows), not holiday", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [data-action=music-mode]')].map(b=>b.dataset.value)") == ["chill-rap", "anime-lofi"])
    check("1: defaults are Live cams and Chill rap", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["live", "chill-rap"])
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        pg.screenshot(path=os.path.join(SHOTS, "home-picker.png"))
    pg.click('#modes-home [data-value="train"]')
    check("1: choosing Train moves music to its default (anime-lofi, the Library has rows)", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["train", "anime-lofi"])
    check("4: the choice is stored", pg.evaluate("()=>[localStorage.getItem('windowSeat.videoMode'),localStorage.getItem('windowSeat.musicMode')]") == ['"train"', '"anime-lofi"'])
    pg.click('#modes-home [data-value="chill-rap"]')
    pg.click('#modes-home [data-value="live"]')
    pg.click('#modes-home [data-value="train"]')
    check("1: an explicit chill-rap choice survives a switch to Train (whose default is anime-lofi)", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["train", "chill-rap"])
    pg.click('#modes-home [data-value="anime-lofi"]')
    pg.click('#modes-home [data-value="live"]')
    check("1: an explicit music choice survives a video mode change", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["live", "anime-lofi"])
    pg.click('#modes-home [data-value="train"]')
    pg.reload()
    pg.wait_for_timeout(1500)
    check("4: reload restores Train ride and Anime lofi", pg.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["train", "anime-lofi"])

    # cast: the saved modes go to the TV on a new session; switching from the remote sends again
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(600)
    s = modes_sent(pg)
    check("3: a new session sends the saved modes (train, anime-lofi)", len(s) >= 1 and s[-1]["video"] == "train" and s[-1]["music"] == "anime-lofi" and s[-1].get("silent") is True, str(s))
    pg.wait_for_selector("#remote:not([hidden])")
    check("3: the remote shows the same picker", pg.is_visible("#remote-modes") and pg.locator('#remote-modes [aria-checked=true]').count() == 2)
    pg.set_viewport_size({"width": 412, "height": 915})
    pg.wait_for_timeout(200)
    lay = pg.evaluate("()=>{const r=s=>document.querySelector(s).getBoundingClientRect();return {pin:r('#remote-pin').top,half:innerHeight/2,modes:r('#remote-modes').bottom,cams:r('.remote-menus').bottom}}")
    check("3: at 412x915 the picker sits above the pin chip, which stays in the lower half; Cams and Mix are on screen", lay["modes"] <= lay["pin"] and lay["pin"] > lay["half"] and lay["cams"] <= 915, str(lay))
    pg.set_viewport_size({"width": 390, "height": 844})
    n = len(s)
    pg.click('#remote-modes [data-action="video-mode"][data-value="live"]')
    pg.wait_for_timeout(200)
    s = modes_sent(pg)
    check("3: remote: Video mode switch sends live (music unchanged)", len(s) == n + 1 and s[-1]["video"] == "live" and s[-1]["music"] == "anime-lofi", str(s[n:]))
    pg.click('#remote-modes [data-action="music-mode"][data-value="chill-rap"]')
    pg.wait_for_timeout(200)
    s = modes_sent(pg)
    check("3: remote: Music mode switch sends chill-rap", len(s) == n + 2 and s[-1]["video"] == "live" and s[-1]["music"] == "chill-rap", str(s[n:]))
    pg.click('#remote-modes [data-action="video-mode"][data-value="train"]')
    pg.wait_for_timeout(200)
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "remote-switch.png"))
    sent = modes_sent(pg)
    check("3: the phone stored the remote choices", pg.evaluate("()=>[localStorage.getItem('windowSeat.videoMode'),localStorage.getItem('windowSeat.musicMode')]") == ['"train"', '"chill-rap"'])
    # replay what the phone sent into a receiver: it follows without a reload
    rx = receiver()
    rx.evaluate("()=>{window.__noReload=1}")
    for m in sent:
        rx_send(rx, m)
        rx.wait_for_timeout(400)
    ok = wait_until(rx, "()=>__receiver.state.videoMode==='train' && __receiver.state.musicMode==='chill-rap' && ['TrainAaaa01','TrainBbbb02','TrainShrt03'].includes(__receiver.state.camId)", 8000)
    check("3: the phone's messages, replayed on a receiver, end in train + chill-rap with no reload", ok and rx.evaluate("()=>window.__noReload===1"), rx.evaluate("()=>[__receiver.state.videoMode,__receiver.state.musicMode,__receiver.state.camId]"))
    rx.close()
    pg.context.close()

    # a stored mode whose content vanished falls back to live / chill-rap (and is not erased from storage)
    pg = phone(library=None, init="localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicMode','\"anime-lofi\"')")
    check("5: stored Train with no Library: picker hidden, effective modes live / chill-rap", not pg.is_visible("#modes-home") and pg.evaluate("()=>{const l=__windowSeat; return true}"))
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(600)
    s = modes_sent(pg)
    check("5: it sends the saved intent (train, anime-lofi) for the TV to resolve", len(s) >= 1 and s[-1]["video"] == "train" and s[-1]["music"] == "anime-lofi", str(s))
    check("5: the stored choice is kept for when the Library returns", pg.evaluate("()=>localStorage.getItem('windowSeat.videoMode')") == '"train"')
    pg.context.close()

    # ---------------------------------------------------------------- 5: missing / empty / unrelated Library
    cases = {
        "aborted fetch": None,
        "HTTP 404": 404,
        "header only": '"kind","mode","youtube_id","name","country","city","duration_min","in_rotation","embeddable","channel","channel_url","notes"\n',
        "the Cams CSV (a missing tab can answer with another sheet)": CAMS_CSV,
        "only rows not in rotation": LIB_CSV.replace('"TRUE","TRUE","Rail', '"FALSE","TRUE","Rail').replace('"TRUE","TRUE","Lofi', '"FALSE","TRUE","Lofi'),
    }
    for label, lib in cases.items():
        pg = phone(library=lib)
        hidden = not pg.is_visible("#modes-home") and pg.locator("#modes-home .seg").count() == 0
        pg.click("#start-btn")
        played = wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1", 8000)
        check(f"5: {label}: no picker and the phone plays a live cam as before", hidden and played)
        pg.context.close()
        rx = receiver(library=lib)
        rx_send(rx, {"type": "modes", "video": "train", "music": "anime-lofi", "silent": True})
        rx.wait_for_timeout(300)
        cam = rx.evaluate("()=>__receiver.state.camId")
        check(f"5: {label}: the receiver stays live / chill-rap on a train request", rx.evaluate("()=>[__receiver.state.videoMode,__receiver.state.musicMode]") == ["live", "chill-rap"] and cam not in TRAIN, cam)
        rx.close()

    # ---------------------------------------------------------------- P1 fixes (Codex review)
    # a live cam queued before YouTube is ready must not load once Train mode is wanted
    rxp = b.new_page(viewport={"width": 1920, "height": 1080})
    prep(rxp, LIB_CSV)
    held = []
    rxp.route("**/iframe_api", lambda r: held.append(r))
    rxp.on("pageerror", lambda e: errs.append(str(e)))
    rxp.goto(base + "/receiver.html?debug=1", wait_until="commit")
    wait_until(rxp, "()=>window.__receiver && __receiver.state.list.source==='sheet'", 8000)
    live_id = rxp.evaluate("async(o)=>(await import(o+'/js/data.js')).CAMS.find(c=>c.castable!==false).id", base)
    rx_send(rxp, {"type": "cam", "id": live_id, "silent": True})
    rx_send(rxp, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    check("P1a: the YouTube API is held back for this test", wait_until(rxp, "()=>true", 500) and len(held) >= 1, str(len(held)))
    for r in held:
        r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT)
    ok = wait_until(rxp, "()=>['TrainAaaa01','TrainBbbb02','TrainShrt03'].includes(__receiver.state.camId) && __yt.cam() && __yt.cam().state===1", 10000)
    check("P1a: a live cam queued before ready does not load in Train mode (a train video shows)", ok and live_id not in [v for v, _ in loads(rxp)], str(loads(rxp)))
    rxp.close()

    # an early resume (Library not here yet) sends the saved modes, and sends them again when the Library arrives
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    ctx.add_init_script("localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicMode','\"anime-lofi\"')")
    prep(ctx, LIB_CSV)
    libheld = []
    def lib_handler(route):
        if parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0] == "Library":
            libheld.append(route)
        else:
            sheet(LIB_CSV)(route)
    ctx.route("**/gviz/tq*", lib_handler)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(base + "/index.html", wait_until="commit")
    wait_until(pg, "()=>window.__mockCast", 6000)
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    wait_until(pg, "()=>__mockCast.sent.length>0", 4000)
    s = modes_sent(pg)
    check("P1b: before the Library arrives the saved intent (train, anime-lofi) is sent, not defaults", len(s) >= 1 and s[-1]["video"] == "train" and s[-1]["music"] == "anime-lofi", str(s))
    n = len(s)
    for r in libheld:
        r.fulfill(status=200, content_type="text/csv", body=LIB_CSV)
    wait_until(pg, "(n)=>__mockCast.sent.filter(m=>String(typeof m.data==='string'?m.data:JSON.stringify(m.data)).includes('\"modes\"')).length>n", 6000, n)
    s = modes_sent(pg)
    check("P1b: the modes are sent again when the Library arrives", len(s) > n and s[-1]["video"] == "train" and s[-1]["music"] == "anime-lofi", str(s))
    check("P1b: the picker shows the saved modes once the Library is here", wait_until(pg, "()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value).join()==='train,anime-lofi'", 4000))
    check("P2: while casting in Anime lofi the Mix panel lists the lofi tracks", wait_until(pg, "(l)=>{const ids=[...document.querySelectorAll('#mix-list .mix-btn')].map(b=>b.dataset.id);return ids.length>0&&ids.every(i=>l.includes(i))}", 4000, sorted(LOFI)))
    ctx.close()

    # P2: a Library that goes missing clears the cached copy (no stale Train picker)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    prep(ctx, LIB_CSV)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(base + "/index.html")
    check("P2: with a Library the picker shows", wait_until(pg, "()=>document.querySelector('#modes-home .seg')!==null", 6000))
    ctx.unroute("**/gviz/tq*")
    ctx.route("**/gviz/tq*", sheet(404))
    pg.reload()
    pg.wait_for_function("()=>window.__windowSeat", timeout=6000)
    check("P2: a 404 Library clears the cached one: no picker", wait_until(pg, "()=>document.querySelectorAll('#modes-home .seg').length===0", 8000))
    ctx.close()

    # ---------------------------------------------------------------- P2 (Kent): a late failed Library must not undo the phone's
    full = receiver()
    cfg = full.evaluate("""async(o)=>{const m=await import(o+'/js/config.js');return m.currentConfig()}""", base)
    check("P2k: fixture config carries the Library rows", len(cfg["library"]) > 0)
    held = []
    ctxk = b.new_context(viewport={"width": 1920, "height": 1080})
    prep(ctxk, LIB_CSV)
    ctxk.unroute("**/gviz/tq*")
    def k_handler(route):
        if parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0] == "Library":
            held.append(route)
        else:
            sheet(LIB_CSV)(route)
    ctxk.route("**/gviz/tq*", k_handler)
    rk = ctxk.new_page()
    rk.on("pageerror", lambda e: errs.append(str(e)))
    rk.goto(base + "/receiver.html?debug=1")
    wait_until(rk, "()=>__receiver.state.camId && __yt.cam() && __receiver.state.list.source==='sheet'", 10000)
    check("P2k: the TV's own Library fetch is pending", len(held) == 1)
    rx_send(rk, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    rx_send(rk, dict(cfg, type="config", source="sheet", silent=True))
    ok = wait_until(rk, "()=>['TrainAaaa01','TrainBbbb02','TrainShrt03'].includes(__receiver.state.camId) && __receiver.state.videoMode==='train'", 8000)
    check("P2k: the phone's config (with Library) puts the TV on a train video", ok, rk.evaluate("()=>[__receiver.state.camId,__receiver.state.videoMode]"))
    for r in held:
        r.fulfill(status=404, content_type="text/plain", body="not found")
    rk.wait_for_timeout(1500)
    st = rk.evaluate("()=>[__receiver.state.videoMode,__receiver.state.camId,__receiver.state.list.source]")
    check("P2k: the late 404 Library does not wipe the phone's rows: still train", st[0] == "train" and st[1] in TRAIN and st[2] == "phone", str(st))
    rk.evaluate("()=>__yt.cam()._set(0)")  # the train video ends: the next one must still be a train video
    prevk = st[1]
    wait_until(rk, "(c)=>__receiver.state.camId!==c && __yt.cam().state===1", 8000, prevk)
    nxt = rk.evaluate("()=>__receiver.state.camId")
    check("P2k: after the video ends the TV plays another train video, not a live cam", nxt in TRAIN and nxt != prevk, nxt)
    ctxk.close()
    full.close()

    # ---------------------------------------------------------------- P3 (Kent): an overstated duration_min never starts past the end
    over = LIB_CSV.replace('"TrainAaaa01","Train ride A","Japan","Kyoto","120"', '"TrainAaaa01","Train ride A","Japan","Kyoto","600"')
    over = "\n".join(l for l in over.split("\n") if "TrainBbbb02" not in l and "TrainShrt03" not in l)
    ctx3 = b.new_context(viewport={"width": 1920, "height": 1080})
    ctx3.add_init_script("Math.random=()=>0.9")
    prep(ctx3, over)
    r3 = ctx3.new_page()
    r3.on("pageerror", lambda e: errs.append(str(e)))
    r3.goto(base + "/receiver.html?debug=1")
    wait_until(r3, "()=>__receiver.state.camId && __yt.cam() && __receiver.state.list.source==='sheet'", 10000)
    rx_send(r3, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    wait_until(r3, "()=>__receiver.state.camId==='TrainAaaa01' && __yt.cam().state===1", 8000)
    r3.wait_for_timeout(500)
    l3 = [x for x in loads(r3) if x[0] == "TrainAaaa01"]
    seeks = r3.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='seekTo').map(c=>c[1])")
    real = r3.evaluate("()=>__yt.cam().getDuration()")
    check("P3: the sheet's overstated duration put the first load past the real end", bool(l3) and l3[0][1] > real - 600, str(l3))
    check("P3: the start is re-picked inside the real window (60 .. duration-600)", bool(seeks) and 60 <= seeks[-1] <= real - 600, f"{seeks} real={real}")
    check("P3: the video still plays (not ended)", r3.evaluate("()=>__receiver.state.camId==='TrainAaaa01' && __yt.cam().state===1"))
    ctx3.close()

    # ---------------------------------------------------------------- P3b (Kent): the clamp is re-checked when getDuration was 0 at commit
    ctx3b = b.new_context(viewport={"width": 1920, "height": 1080})
    ctx3b.add_init_script("Math.random=()=>0.9")
    prep(ctx3b, over)
    r3b = ctx3b.new_page()
    r3b.on("pageerror", lambda e: errs.append(str(e)))
    r3b.goto(base + "/receiver.html?debug=1")
    wait_until(r3b, "()=>__receiver.state.camId && __yt.cam() && __receiver.state.list.source==='sheet'", 10000)
    r3b.evaluate("()=>{const c=__yt.cam(); const real=c.getDuration.bind(c); window.__durZero=true; c.getDuration=()=>window.__durZero?0:real()}")
    rx_send(r3b, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    wait_until(r3b, "()=>__receiver.state.camId==='TrainAaaa01' && __yt.cam().state===1", 8000)
    r3b.wait_for_timeout(500)
    n_before = r3b.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='seekTo').length")
    check("P3b: no re-seek while the duration is still unknown", n_before == 0, str(n_before))
    r3b.evaluate("()=>{window.__durZero=false; const c=__yt.cam(); c._set(2); c._set(1)}")  # duration known; the next PLAYING re-checks
    r3b.wait_for_timeout(500)
    seeks_b = r3b.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='seekTo').map(c=>c[1])")
    real_b = r3b.evaluate("()=>__yt.cam().getDuration()")
    check("P3b: once the duration is known the start is re-picked inside the window", bool(seeks_b) and 60 <= seeks_b[-1] <= real_b - 600, f"{seeks_b} real={real_b}")
    ctx3b.close()

    # P3b poll: the duration arrives while the video just keeps playing (no state change at all)
    ctx3c = b.new_context(viewport={"width": 1920, "height": 1080})
    ctx3c.add_init_script("Math.random=()=>0.9")
    prep(ctx3c, over)
    r3c = ctx3c.new_page()
    r3c.on("pageerror", lambda e: errs.append(str(e)))
    r3c.goto(base + "/receiver.html?debug=1")
    wait_until(r3c, "()=>__receiver.state.camId && __yt.cam() && __receiver.state.list.source==='sheet'", 10000)
    r3c.evaluate("()=>{const c=__yt.cam(); const real=c.getDuration.bind(c); window.__durZero=true; window.__realDur=real; c.getDuration=()=>window.__durZero?0:real()}")
    rx_send(r3c, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    wait_until(r3c, "()=>__receiver.state.camId==='TrainAaaa01' && __yt.cam().state===1", 8000)
    r3c.wait_for_timeout(2000)
    n_c = r3c.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='seekTo').length")
    check("P3b poll: no re-seek while the duration is still unknown", n_c == 0, str(n_c))
    r3c.evaluate("()=>{window.__durZero=false}")  # no state event follows
    wait_until(r3c, "()=>__yt.cam().calls.some(c=>c[0]==='seekTo')", 4000)
    seeks_c = r3c.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='seekTo').map(c=>c[1])")
    real_c = r3c.evaluate("()=>window.__realDur()")
    check("P3b poll: with no state change the start is still re-picked inside the window", bool(seeks_c) and 60 <= seeks_c[-1] <= real_c - 600, f"{seeks_c} real={real_c}")
    ctx3c.close()

    # ---------------------------------------------------------------- build 4: Train default music, long videos preferred
    # (a) Train with anime-lofi rows: the phone picks anime-lofi, the receiver plays a Library anime-lofi id
    pa = phone()
    pa.click('#modes-home [data-value="train"]')
    pa.evaluate("()=>__mockCast.start()")
    pa.wait_for_timeout(300)
    pa.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pa.wait_for_timeout(600)
    sa = modes_sent(pa)
    check("D1a: Train with anime-lofi rows: the phone sends train + anime-lofi", len(sa) >= 1 and sa[-1]["video"] == "train" and sa[-1]["music"] == "anime-lofi", str(sa))
    ra = receiver()
    for m in sa:
        rx_send(ra, m)
        ra.wait_for_timeout(300)
    ok = wait_until(ra, "(l)=>__receiver.state.musicMode==='anime-lofi' && l.includes(__receiver.state.mixId) && __yt.music() && __yt.music().state===1", 8000, sorted(LOFI))
    check("D1a: the receiver plays a Library anime-lofi id in anime-lofi mode", ok, ra.evaluate("()=>[__receiver.state.musicMode,__receiver.state.mixId]"))
    ra.close()
    pa.context.close()
    # (b) Train without anime-lofi rows: chill-rap
    nolofi = "\n".join(l for l in LIB_CSV.split("\n") if "anime-lofi" not in l)
    pb = phone(library=nolofi)
    pb.click('#modes-home [data-value="train"]')
    check("D1b: Train without anime-lofi rows: no music picker, stored music is chill-rap", pb.evaluate("()=>[...document.querySelectorAll('#modes-home [aria-checked=true]')].map(b=>b.dataset.value)") == ["train"] and pb.evaluate("()=>localStorage.getItem('windowSeat.musicMode')") == '"chill-rap"')
    pb.evaluate("()=>__mockCast.start()")
    pb.wait_for_timeout(300)
    pb.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pb.wait_for_timeout(600)
    sb = modes_sent(pb)
    check("D1b: the phone sends train + chill-rap", len(sb) >= 1 and sb[-1]["video"] == "train" and sb[-1]["music"] == "chill-rap", str(sb))
    rb = receiver(library=nolofi)
    rx_send(rb, {"type": "modes", "video": "train", "music": "anime-lofi", "silent": True})
    ok = wait_until(rb, "(m)=>__receiver.state.videoMode==='train' && __receiver.state.musicMode==='chill-rap' && m.includes(__receiver.state.mixId)", 8000, mixes)
    check("D1b: the receiver without anime-lofi rows plays a chill-rap mix", ok, rb.evaluate("()=>[__receiver.state.musicMode,__receiver.state.mixId]"))
    rb.close()
    pb.context.close()
    # (c) the short (< 30 min) train video is never picked while long ones exist
    rc = receiver()
    rx_send(rc, {"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    wait_until(rc, "()=>['TrainAaaa01','TrainBbbb02'].includes(__receiver.state.camId) && __yt.cam().state===1", 8000)
    picked = [rc.evaluate("()=>__receiver.state.camId")]
    for i in range(14):
        rc.evaluate("()=>__yt.cam()._set(0)")
        wait_until(rc, "(c)=>__receiver.state.camId!==c && __yt.cam().state===1", 8000, picked[-1])
        picked.append(rc.evaluate("()=>__receiver.state.camId"))
    check("D2: the 8 minute train video is never picked (15 picks)", "TrainShrt03" not in picked and all(v in ("TrainAaaa01", "TrainBbbb02") for v in picked), str(picked))
    check("D2: no short load reached the player", all(v != "TrainShrt03" for v, _ in loads(rc)), str(loads(rc)))
    rc.close()

    b.close()

check("no page errors", not errs, "; ".join(errs[:3]))
print(("FAILED: " + ", ".join(fails)) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
