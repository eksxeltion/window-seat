"""Modes round 2 phase 1 (DESIGN.md 15.7): casting remote with every home control, picker drawers that play on tap and
stay open (Opening, then Playing), Night drive and Fireplace, per-window music, December-only Holiday, one Skip sleeping
cams toggle. Fake YouTube, mock Cast sender, tests/fixture_library.csv. Screenshots go to $WS_SHOTS_DIR when set.
Usage: test_modes2.py BASE_URL"""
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
CSV = {"Cams": read("fixture_cams.csv"), "Mixes": read("fixture_mixes.csv"), "Library": read("fixture_library.csv")}
SHOTS = os.environ.get("WS_SHOTS_DIR", "")
DRIVE = {"DriveAaaa01", "DriveBbbb02", "DriveCccc03"}
fails, errs = [], []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if (extra and not cond) else ""), flush=True)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=6000, arg=None):
    end = time.time() + ms / 1000
    while time.time() < end:
        if pg.evaluate(js, arg):
            return True
        pg.wait_for_timeout(100)
    return False


def month(y, m, d):
    """Shift Date to the given day (timers keep running)."""
    return f"""(()=>{{const R=Date, off=new R({y},{m - 1},{d},15,0).getTime()-R.now();
      window.Date=class extends R{{constructor(...a){{ a.length?super(...a):super(R.now()+off) }} static now(){{return R.now()+off}} }};}})()"""


DEC, JAN = month(2026, 12, 12), month(2027, 1, 12)


def sheet(route):
    tab = parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0]
    route.fulfill(status=200, content_type="text/csv", body=CSV.get(tab, ""))


def shot(pg, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        pg.screenshot(path=os.path.join(SHOTS, name + ".png"))


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    def page(path="/index.html", init=DEC, viewport=(412, 915), scale=2):
        ctx = b.new_context(viewport={"width": viewport[0], "height": viewport[1]}, device_scale_factor=scale, has_touch=True, is_mobile=viewport[0] < 600)
        ctx.add_init_script(init)
        ctx.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
        ctx.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
        ctx.route("**/cast_receiver_framework.js", lambda r: r.abort())
        ctx.route("https://i.ytimg.com/**", lambda r: r.abort())
        ctx.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        ctx.route("**/gviz/tq*", sheet)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + path)
        pg.wait_for_timeout(1500)
        return pg

    def sent(pg, kind=None):
        out = [json.loads(m["data"]) if isinstance(m["data"], str) else m["data"] for m in pg.evaluate("()=>__mockCast.sent")]
        return [d for d in out if kind is None or d.get("type") == kind]

    tv = {"type": "state", "configured": True, "build": "2026-12-19.54", "videoMode": "live", "musicMode": "chill-rap", "camId": None, "mixId": None, "playingMixId": None, "volume": 60, "interval": 60}

    def reply(pg, **patch):
        tv.update(patch)
        pg.evaluate("(m)=>__mockCast.reply(m)", tv)
        pg.wait_for_timeout(150)

    def cast(pg):
        pg.evaluate("()=>__mockCast.start()")
        pg.wait_for_timeout(300)
        pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
        pg.wait_for_selector("#remote:not([hidden])")
        pg.wait_for_timeout(300)

    mark = lambda pg, i: pg.evaluate("(i)=>{const e=document.querySelector(`[data-id=\"${i}\"] .row-mark, .mix-btn[data-id=\"${i}\"] .mix-playing`);return e&&!e.hidden?e.textContent:''}", i)
    tile = lambda pg, w: pg.click(f'#remote-modes [data-value="{w}"]')

    # ---- home
    pg = page()
    check("home: no Open in TV browser button", pg.locator("#start-tv").count() == 0 and "Open in TV browser" not in pg.inner_text("#start"))
    check("home: four window tiles and the Music row", pg.locator("#modes-home .tile").count() == 4 and pg.is_visible("#modes-home .music-row"))
    tvp = page("/index.html?tv=1", viewport=(1920, 1080), scale=1)
    check("?tv=1 still loads the TV view", tvp.evaluate("()=>document.body.classList.contains('tv')") and tvp.is_visible("#start-phone"))

    # ---- casting remote
    cast(pg)
    reply(pg, camId=pg.evaluate("async()=>(await import('/js/data.js')).CAMS[0].id"), camTitle="A live cam")
    for name, sel in [("picture", ".remote-picture"), ("Pin cam", "#remote-pin"), ("Pause", "#remote-play"), ("Next", '#remote [data-cmd="next"]'), ("volume", "#remote-volume"), ("Cams row", '#remote [data-action="open-cams"]'), ("Music row", '#remote [data-action="open-music"]'), ("cast pill", ".remote-pill"), ("Stop casting", '#remote [data-cmd="stop"]')]:
        check(f"casting: {name} is on the remote", pg.is_visible(sel))
    check("casting: the four window tiles", pg.eval_on_selector_all("#remote-modes .tile", "a=>a.map(e=>e.dataset.value)") == ["live", "train", "drive", "fireplace"])
    html = pg.content()
    check("casting: removed strings are gone", "Phone is a remote" not in html and "confirms each tap" not in html)
    check("casting: TV build line", pg.text_content("#remote-build") == "TV build 2026-12-19.54")
    shot(pg, "1-casting-home")

    # ---- night drive
    tile(pg, "drive")
    m = sent(pg, "modes")[-1]
    check("night drive: tile sends the window with chill rap by default", m["video"] == "drive" and m["music"] == "chill-rap", str(m))
    check("night drive: Pin cam hidden, Next video", not pg.is_visible("#remote-pin") and pg.text_content("#remote-next-label") == "Next video")
    reply(pg, videoMode="drive", camId="DriveAaaa01", camTitle="Tokyo expressway at night")
    pg.click("#remote-list-btn")
    titles = pg.eval_on_selector_all("#videos-list .video-title", "a=>a.map(e=>e.textContent)")
    check("night drive drawer: sheet titles", titles == ["Tokyo expressway at night", "Osaka after dark", "Manhattan night drive"], str(titles))
    check("night drive drawer: City, Country", pg.eval_on_selector_all("#videos-list .video-sub", "a=>a.map(e=>e.textContent)")[0] == "Tokyo, Japan")
    pg.click("#videos-region")
    pg.click('#videos-region-menu [data-value="Japan"]')
    check("night drive drawer: region filter narrows", pg.locator("#videos-list li:visible").count() == 2 and "Region: Japan" in pg.inner_text("#videos-region"))
    n = len(sent(pg, "cam"))
    pg.click('#videos-list [data-id="DriveBbbb02"]')
    c = sent(pg, "cam")
    check("tap: sends the play command", len(c) == n + 1 and c[-1]["id"] == "DriveBbbb02", str(c[n:]))
    check("tap: drawer stays open, row shows Opening", pg.is_visible("#panel-videos") and mark(pg, "DriveBbbb02") == "Opening" and mark(pg, "DriveAaaa01") == "Playing")
    shot(pg, "2-videos-opening")
    reply(pg, camId="DriveAaaa01")
    check("tap: still Opening while the TV reports the old video", mark(pg, "DriveBbbb02") == "Opening")
    reply(pg, camId="DriveBbbb02", camTitle="Osaka after dark")
    check("tap: Playing once the TV reports it, previous marker dropped", mark(pg, "DriveBbbb02") == "Playing" and mark(pg, "DriveAaaa01") == "")
    shot(pg, "3-videos-playing")
    n = len(sent(pg))
    pg.click('#panel-videos [data-action="close-panel"]')
    check("Done closes and reverts nothing", not pg.is_visible("#panel-videos") and len(sent(pg)) == n and pg.get_attribute('#remote-modes [data-value="drive"]', "aria-checked") == "true")
    pg.click("#remote-list-btn")
    pg.mouse.click(200, 20)
    check("scrim tap closes and reverts nothing", not pg.is_visible("#panel-videos") and len(sent(pg)) == n)
    pg.click('#remote [data-cmd="next"]')
    check("Next stays in the window (a next command, no mode change)", sent(pg)[-1]["type"] == "next" and len(sent(pg)) == n + 1)

    # ---- music drawer
    pg.click('#remote [data-action="open-music"]')
    tabs = pg.eval_on_selector_all("#music-tabs .music-tab", "a=>a.map(e=>e.textContent)")
    check("December: tabs include Holiday", tabs == ["Japanese chill rap", "Anime lo-fi", "Holiday"], str(tabs))
    shot(pg, "4-music")
    pg.click('#music-tabs [data-value="anime-lofi"]')
    pg.click('#mix-list [data-id="LofiBbbbb02"]')
    last = sent(pg)[-2:]
    check("mix tap: genre then mix go to the TV", [d["type"] for d in last] == ["modes", "mix"] and last[1]["id"] == "LofiBbbbb02", str(last))
    check("mix tap: drawer stays open, Opening", pg.is_visible("#panel-music") and mark(pg, "LofiBbbbb02") == "Opening")
    reply(pg, musicMode="anime-lofi", mixId="LofiBbbbb02", playingMixId="LofiBbbbb02")
    check("mix: Playing after the TV reports", mark(pg, "LofiBbbbb02") == "Playing")
    pg.click('#panel-music [data-action="close-panel"]')
    saved = pg.evaluate("()=>JSON.parse(localStorage.getItem('windowSeat.musicByWindow'))")
    check("music saved per window", saved == {"drive": {"mode": "anime-lofi", "id": "LofiBbbbb02"}}, str(saved))

    # ---- fireplace, train
    tile(pg, "fireplace")
    check("fireplace in December: Holiday by default", sent(pg, "modes")[-1]["music"] == "holiday")
    tile(pg, "train")
    check("train: anime lo-fi by default", sent(pg, "modes")[-1]["music"] == "anime-lofi")
    tile(pg, "drive")
    d = sent(pg)[-2:]
    check("back to night drive: its saved music returns", d[0]["music"] == "anime-lofi" and d[1].get("id") == "LofiBbbbb02", str(d))
    tile(pg, "fireplace")
    reply(pg, videoMode="fireplace", camId="FireAaaaa01", camTitle="Stone hearth")
    pg.click("#remote-list-btn")
    check("fireplace drawer: list, titles only, no filter", pg.locator("#videos-list li:visible").count() == 2 and not pg.is_visible("#videos-region") and pg.locator("#videos-list .video-sub").count() == 0)
    box = pg.evaluate("()=>{const r=document.querySelector('#panel-videos .panel-head').getBoundingClientRect();return [r.x+60,r.y+20]}")
    pg.mouse.move(*box)
    pg.mouse.down()
    pg.mouse.move(box[0], box[1] + 160, steps=5)
    pg.mouse.up()
    check("swipe down closes", not pg.is_visible("#panel-videos"))

    # ---- one toggle
    tile(pg, "live")
    pg.click('#remote [data-action="open-cams"]')
    pg.click('#panel-cams [data-action="open-settings"]')
    check("settings: Skip sleeping cams on by default", pg.get_attribute("#cams-skip-night", "aria-pressed") == "true" and "Skip sleeping cams" in pg.inner_text("#rotation-settings"))
    check("settings: Only daytime is gone", "Only daytime" not in pg.content() and "Daytime" not in pg.inner_text("#rotation-settings") and pg.locator("#cams-time-of-day").count() == 0)
    pg.click("#cams-skip-night")
    c = sent(pg, "cams")[-1]
    check("settings: off goes to the TV", c["skipSleeping"] is False and c["onlyDaytime"] is False, str(c))

    # ---- outside December
    jan = page(init=JAN + ";localStorage.setItem('windowSeat.videoMode','\"live\"');localStorage.setItem('windowSeat.musicByWindow',JSON.stringify({live:{mode:'holiday',id:'HolyAaaaa01'},fireplace:{mode:'holiday'}}))")
    cast(jan)
    check("January: a saved Holiday pick falls back to the window default", sent(jan, "modes")[-1]["music"] == "chill-rap")
    tile(jan, "fireplace")
    check("January: fireplace plays lo-fi", sent(jan, "modes")[-1]["music"] == "anime-lofi")
    jan.click('#remote [data-action="open-music"]')
    check("January: no Holiday tab", "Holiday" not in jan.inner_text("#music-tabs"))

    # ---- not casting: the local player
    lp = page(init=DEC + ";localStorage.setItem('windowSeat.videoMode','\"drive\"')")
    lp.click("#start-btn")
    check("local: Start plays a night drive video", wait_until(lp, "(d)=>d.includes(__windowSeat.state.currentCamId)", 8000, sorted(DRIVE)))
    cur = lp.evaluate("()=>__windowSeat.state.currentCamId")
    lp.click("#btn-next")
    check("local: Next stays in the window", wait_until(lp, "([d,c])=>d.includes(__windowSeat.state.currentCamId)&&__windowSeat.state.currentCamId!==c", 8000, [sorted(DRIVE), cur]))
    cur = lp.evaluate("()=>__windowSeat.state.currentCamId")
    lp.evaluate("()=>__yt.cam()._set(0)")
    check("local: an ended recording is followed by another, not marked failed", wait_until(lp, "([d,c])=>d.includes(__windowSeat.state.currentCamId)&&__windowSeat.state.currentCamId!==c&&__windowSeat.state.failed.size===0", 8000, [sorted(DRIVE), cur]))
    lp.click('[data-action="open-videos"]')
    other = sorted(DRIVE - {lp.evaluate("()=>__windowSeat.state.currentCamId")})[0]
    lp.click(f'#videos-list [data-id="{other}"]')
    check("local: tap plays with the drawer open, then Playing", wait_until(lp, "(i)=>document.querySelector(`#videos-list [data-id=\"${i}\"] .row-mark`).textContent==='Playing'", 8000, other) and lp.is_visible("#panel-videos"))

    # ---- PR 66 review: join adopts the TV, the remote follows the TV, confirmation by video id
    jn = page(init=DEC + ";localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicByWindow',JSON.stringify({train:{mode:'anime-lofi',id:'LofiBbbbb02'}}))")
    jn.evaluate("()=>__mockCast.start()")
    jn.wait_for_timeout(300)
    tv.update(configured=True, videoMode="fireplace", musicMode="holiday", camId="FireAaaaa01", camTitle="Stone hearth", mixId="HolyAaaaa01", playingMixId="HolyAaaaa01")
    reply(jn)
    jn.wait_for_timeout(3000)  # past the probe timeout
    types = [d["type"] for d in sent(jn)]
    check("join: the phone pushes no modes, mix or cam", not {"modes", "mix", "cam"} & set(types), str(types))
    check("join: the remote adopts the TV's window", jn.get_attribute('#remote-modes [data-value="fireplace"]', "aria-checked") == "true" and jn.text_content("#remote-list-title") == "Videos")
    check("join: the remote shows the TV's music", jn.text_content("#remote-music-sub").startswith("Holiday"), jn.text_content("#remote-music-sub"))
    reply(jn, videoMode="live", musicMode="chill-rap", camId=None, mixId=None, playingMixId=None)
    check("another sender changes windows: the remote follows", jn.get_attribute('#remote-modes [data-value="live"]', "aria-checked") == "true" and jn.text_content("#remote-list-title") == "Cams" and jn.is_visible("#remote-pin"))
    check("another sender changes windows: nothing is sent back", not [d for d in sent(jn) if d["type"] in ("modes", "mix", "cam")])
    reply(jn, videoMode="drive", musicMode="anime-lofi")
    check("another sender changes music: the Music row follows", jn.text_content("#remote-music-sub").startswith("Anime lo-fi"), jn.text_content("#remote-music-sub"))

    slow = page(init=DEC)
    slow.evaluate("()=>__mockCast.start()")
    slow.wait_for_timeout(3300)  # no reply: the phone pushes, but holds its modes
    check("late TV: no modes pushed before the TV answered", not sent(slow, "modes"))
    tv.update(configured=True, videoMode="fireplace", musicMode="holiday")
    reply(slow)
    check("late set-up TV: modes are never pushed over it", not sent(slow, "modes"))

    # cold start: the window's saved music, once the Library is there
    cold = page(init=DEC + ";localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicByWindow',JSON.stringify({train:{mode:'anime-lofi',id:'LofiBbbbb02'}}))")
    check("cold start: the saved per-window mix is restored", wait_until(cold, "()=>__windowSeat.state.mixId==='LofiBbbbb02'"), cold.evaluate("()=>__windowSeat.state.mixId"))
    cold.click("#start-btn")
    check("cold start: the player plays it", wait_until(cold, "()=>__yt.music() && __yt.music().getVideoData().video_id==='LofiBbbbb02' && __yt.music().state===1", 15000))
    # The same with the order pinned (the race that made the check above flaky): the sheet fetch waits until the music
    # player exists, and the fake's onReady (30 ms) is held to 2.5 s, so the Library always lands in between.
    lateready = """;(()=>{const st=window.setTimeout;window.setTimeout=(f,ms,...a)=>st(f,ms===30?2500:ms,...a);
      const f0=window.fetch;window.fetch=(u,...a)=>!String(u).includes('gviz')?f0(u,...a):new Promise((ok)=>{
        const go=()=>window.__yt&&__yt.music()?ok(f0(u,...a)):st(go,20);go()})})()"""
    late = page(init=DEC + lateready + ";localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicByWindow',JSON.stringify({train:{mode:'anime-lofi',id:'LofiBbbbb02'}}))")
    check("cold start, Library before player ready: the saved mix is restored", wait_until(late, "()=>__windowSeat.state.mixId==='LofiBbbbb02'"), late.evaluate("()=>__windowSeat.state.mixId"))
    late.click("#start-btn")
    check("cold start, Library before player ready: the player plays it", wait_until(late, "()=>__yt.music() && __yt.music().getVideoData().video_id==='LofiBbbbb02' && __yt.music().state===1", 15000), late.evaluate("()=>__yt.music() && __yt.music().getVideoData().video_id"))
    fresh = page(init=DEC + ";localStorage.setItem('windowSeat.videoMode','\"fireplace\"')")
    check("cold start: no saved pick plays the window's default genre", wait_until(fresh, "()=>__windowSeat.state.mixId.startsWith('Holy')"), fresh.evaluate("()=>__windowSeat.state.mixId"))

    # a wrong-id PLAYING does not confirm; a timeout does not promote
    slowms = ";(()=>{const st=window.setTimeout;window.setTimeout=(f,ms,...a)=>st(f,ms===20000?1500:ms,...a)})()"
    lm = page(init=DEC + slowms)
    lm.click("#start-btn")
    lm.wait_for_function("()=>__yt.music() && __yt.music().state===1", timeout=8000)
    lm.click('#btn-next')
    lm.evaluate("()=>document.querySelector('[data-action=open-music]').click()")
    target = lm.evaluate("()=>{const p=__yt.music(); p.loadVideoById=()=>{}; const b=[...document.querySelectorAll('#mix-list .mix-btn')].find(b=>b.dataset.id!==__windowSeat.state.mixId); b.click(); p._set(1); return b.dataset.id}")
    lm.wait_for_timeout(300)
    check("local: PLAYING of the old video keeps Opening", mark(lm, target) == "Opening", mark(lm, target))
    lm.wait_for_timeout(1800)
    check("local: the timeout shows Not playing, never Playing", mark(lm, target) == "Not playing", mark(lm, target))

    cm = page(init=DEC + slowms)
    cast(cm)
    cm.click('#remote [data-action="open-music"]')
    cm.evaluate("()=>document.querySelectorAll('#mix-list .mix-btn')[1].click()")
    want = sent(cm, "mix")[-1]["id"]
    tv.update(configured=True, videoMode="live", musicMode="chill-rap", camId=None, mixId=want, playingMixId=None)
    reply(cm)
    check("cast: unconfirmed mix stays Opening", mark(cm, want) == "Opening", mark(cm, want))
    cm.wait_for_timeout(1800)
    check("cast: the timeout shows Not playing", mark(cm, want) == "Not playing", mark(cm, want))
    reply(cm, playingMixId=want)
    check("cast: a late confirmation shows Playing", mark(cm, want) == "Playing", mark(cm, want))

    # receiver: a delayed PLAYING of another video never confirms the newest pick
    rx = page("/receiver.html?debug=1", viewport=(1920, 1080), scale=1)
    rx.wait_for_function("()=>__yt.music() && __yt.music().state===1", timeout=15000)
    ids = rx.evaluate("async()=>(await import('/js/data.js')).MIXES.map(m=>m.id)")
    a, c = [i for i in ids if i != rx.evaluate("()=>__receiver.state.mixId")][:2]
    rx.evaluate("([a,c])=>{const p=__yt.music(); p.loadVideoById=()=>{}; p.vid=a; __receiver.send({type:'mix',id:c}); p._set(1)}", [a, c])
    rx.wait_for_timeout(300)
    st = rx.evaluate("()=>__receiver.state")
    check("receiver: wrong-id PLAYING is ignored", st["mixId"] == c and st["playingMixId"] is None, str((st["mixId"], st["playingMixId"])))
    rx.evaluate("(c)=>{const p=__yt.music(); p.vid=c; p._set(1)}", c)
    rx.wait_for_timeout(300)
    check("receiver: the matching id confirms", rx.evaluate("()=>__receiver.state.playingMixId") == c)

    rx.evaluate("([a,c])=>{const p=__yt.music(); p.loadVideoById=()=>{}; p.vid=''; __receiver.send({type:'mix',id:a}); p._set(1)}", [a, c])
    rx.wait_for_timeout(300)
    check("receiver: PLAYING with no video id is no confirmation", rx.evaluate("()=>__receiver.state.playingMixId") is None)
    check("no page errors", not errs, "; ".join(errs[:3]))
    b.close()

print(f"\n{len(fails)} failed")
sys.exit(1 if fails else 0)
