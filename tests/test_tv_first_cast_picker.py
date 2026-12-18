"""BL-35 phase 2: the TV picker on a first cast (build 2026-12-17.47).
a) A cast with nothing picked on the phone: the phone's first modes push carries pickOnTv, the TV shows its picker with
   the remembered window highlighted and a 5, 4, 3, 2, 1 countdown, then lifts it and plays the remembered modes.
b) A window picked on the phone before casting: no pickOnTv, no picker.
c) A pick on the phone during the countdown: the picker goes at once and the chosen window plays (setup messages sent
   on connect never close it).
d) Joining a TV that is already set up: nothing is pushed, and a set-up TV never shows the picker.
e) A fresh TV that answers after the probe timeout: the silent setup goes first and the held-back modes (pickOnTv)
   follow; the TV still shows its picker. A TV another phone set up (its modes seen) still skips it.
f) The already-highlighted window tapped on the phone during the countdown: a normal modes command, the picker goes.
Phone and TV are separate pages (mock Cast sender, receiver.html?debug=1): what the phone sent is replayed into the TV.
Fake YouTube, tests/fixture_library.csv. Screenshots go to $WS_SHOTS_DIR when set.
Usage: test_tv_first_cast_picker.py BASE_URL"""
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
TRAIN = ["TrainAaaa01", "TrainBbbb02", "TrainShrt03"]
FIRE = ["FireAaaaa01", "FireBbbbb02"]
REMEMBER = "localStorage.setItem('windowSeat.videoMode','\"train\"');localStorage.setItem('windowSeat.musicByWindow',JSON.stringify({train:{mode:'anime-lofi'}}))"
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


def sheet(route):
    tab = parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0]
    route.fulfill(status=200, content_type="text/csv", body=CSV.get(tab, ""))


def shot(pg, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        pg.screenshot(path=os.path.join(SHOTS, name + ".png"))


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    def prep(ctx):
        ctx.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
        ctx.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
        ctx.route("**/cast_receiver_framework.js", lambda r: r.abort())
        ctx.route("https://i.ytimg.com/**", lambda r: r.abort())
        ctx.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        ctx.route("**/gviz/tq*", sheet)

    def phone(init=REMEMBER):
        ctx = b.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2, has_touch=True, is_mobile=True)
        ctx.add_init_script(init)
        prep(ctx)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(1500)
        return pg

    def receiver(size=(1920, 1080)):
        ctx = b.new_context(viewport={"width": size[0], "height": size[1]})
        prep(ctx)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "/receiver.html?debug=1")
        wait_until(pg, "()=>__receiver.state.camId && __yt.cam()", 10000)
        wait_until(pg, "()=>__receiver.state.list.source==='sheet'", 6000)
        return pg

    def raw_sent(pg):
        return [m["data"] for m in pg.evaluate("()=>__mockCast.sent")]

    def sent(pg, kind=None):
        out = [json.loads(d) if isinstance(d, str) else d for d in raw_sent(pg)]
        return [d for d in out if kind is None or d.get("type") == kind]

    def cast(pg, configured=False):
        pg.evaluate("()=>__mockCast.start()")
        pg.wait_for_timeout(300)
        if configured:
            pg.evaluate("()=>__mockCast.reply({type:'state',configured:true,build:'2026-12-17.47',videoMode:'fireplace',musicMode:'holiday',camId:'FireAaaaa01',mixId:null,playingMixId:null,volume:60,interval:60})")
        else:
            pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
        pg.wait_for_selector("#remote:not([hidden])")
        pg.wait_for_timeout(400)

    def replay(rx, msgs):
        rx.evaluate("(a)=>a.forEach(m=>__receiver.send(m))", msgs)

    picker = lambda rx: rx.evaluate("()=>__receiverDebug.picker")

    # ---------------------------------------------------------------- a) nothing picked: the TV picker, then the remembered modes
    ph = phone()
    cast(ph)
    m = sent(ph, "modes")
    check("a: the first modes push carries pickOnTv", len(m) >= 1 and m[0].get("pickOnTv") is True and m[0]["silent"] is True, str(m))
    check("a: it carries the remembered window and music", m and m[0]["video"] == "train" and m[0]["music"] == "anime-lofi", str(m))
    check("a: later modes pushes (Library resend) never repeat pickOnTv", all("pickOnTv" not in d for d in m[1:]), str(m))
    first = raw_sent(ph)

    rx = receiver()
    check("a: a fresh TV has no picker", picker(rx)["visible"] is False and rx.evaluate("()=>__receiver.state.tvPicker") is False)
    t0 = time.time()
    replay(rx, first)
    pk = picker(rx)
    check("a: the picker is on screen", pk["open"] and pk["visible"] and rx.is_visible("#tv-picker"), str(pk))
    check("a: the remembered window is highlighted", pk["highlighted"] == "train", str(pk))
    check("a: every window with content is shown", pk["windows"] == ["live", "train", "drive", "fireplace"], str(pk))
    check("a: the countdown starts at 5", pk["shown"] == "5", str(pk))
    check("a: the highlighted tile names the remembered music", rx.text_content("#tv-picker .tvp-tile.on .tvp-sub") == "Anime lo-fi")
    check("a: the TV state says the picker is up", rx.evaluate("()=>__receiver.state.tvPicker") is True)
    text = rx.inner_text("#tv-picker")
    check("a: no reassurance text", "confirm" not in text.lower() and "phone" not in text.lower() and "\u2014" not in text, text)
    rx.wait_for_timeout(700)
    shot(rx, "tv-picker-1080")
    seen = [pk["shown"]]  # read right after the replay
    while time.time() - t0 < 4.8:
        v = picker(rx)["shown"]
        if not seen or seen[-1] != v:
            seen.append(v)
        rx.wait_for_timeout(100)
    check("a: the countdown reads 5, 4, 3, 2, 1", seen == ["5", "4", "3", "2", "1"], str(seen))
    check("a: still up just before 5 s", picker(rx)["open"])
    check("a: lifted after the countdown", wait_until(rx, "()=>!__receiverDebug.picker.open", 1500))
    pk = picker(rx)
    check("a: closed by the countdown", pk["closedBy"] == "timeout", str(pk))
    check("a: hidden once faded", wait_until(rx, "()=>!__receiverDebug.picker.visible && document.getElementById('tv-picker').hidden", 1500))
    st = rx.evaluate("()=>__receiver.state")
    check("a: the remembered modes are in effect", st["videoMode"] == "train" and st["musicMode"] == "anime-lofi" and st["tvPicker"] is False, str((st["videoMode"], st["musicMode"])))
    check("a: a train video plays", wait_until(rx, "(t)=>t.includes(__receiver.state.camId) && __yt.cam().state===1", 8000, TRAIN), rx.evaluate("()=>__receiver.state.camId"))
    check("a: remembered music plays", wait_until(rx, "()=>__yt.music() && __yt.music().state===1 && __yt.music().vid.startsWith('Lofi')", 8000))
    replay(rx, [json.dumps({"type": "modes", "video": "train", "music": "anime-lofi", "silent": True, "pickOnTv": True})])
    check("a: the picker shows once per TV page", picker(rx)["open"] is False)

    # the same picker at 720p (legible from the couch: the tiles and the numeral scale with the screen)
    r7 = receiver((1280, 720))
    replay(r7, first)
    r7.wait_for_timeout(700)
    box = r7.evaluate("()=>{const r=document.getElementById('tv-picker-tiles').getBoundingClientRect(); const t=getComputedStyle(document.querySelector('.tvp-title')).fontSize; return {l:r.left, r:r.right, w:innerWidth, font:parseFloat(t)}}")
    check("720p: the tiles fit the screen with margins", box["l"] > 40 and box["r"] < box["w"] - 40, str(box))
    check("720p: tile titles stay at least 22 px", box["font"] >= 22, str(box))
    shot(r7, "tv-picker-720")

    # ---------------------------------------------------------------- b) a window picked on the phone first: no picker
    pb = phone()
    pb.click('#modes-home [data-value="drive"]')
    cast(pb)
    m = sent(pb, "modes")
    check("b: modes go out without pickOnTv", len(m) >= 1 and all("pickOnTv" not in d for d in m) and m[0]["video"] == "drive", str(m))
    rb = receiver()
    replay(rb, raw_sent(pb))
    rb.wait_for_timeout(500)
    check("b: the TV never shows the picker", picker(rb)["used"] is False and not rb.is_visible("#tv-picker"))
    check("b: the picked window plays at once", rb.evaluate("()=>__receiver.state.videoMode") == "drive")

    # a mix picked on the phone counts too
    pm = phone()
    pm.click('#modes-home [data-action="open-music"]')
    pm.evaluate("()=>document.querySelectorAll('#mix-list .mix-btn')[1].click()")
    pm.keyboard.press("Escape")
    cast(pm)
    check("b: a mix picked first also skips the picker", all("pickOnTv" not in d for d in sent(pm, "modes")), str(sent(pm, "modes")))

    # ---------------------------------------------------------------- c) a pick on the phone during the countdown
    pc = phone()
    cast(pc)
    rc = receiver()
    replay(rc, raw_sent(pc))
    check("c: the picker is up", picker(rc)["open"])
    rc.wait_for_timeout(1200)
    # setup and resend messages (silent) never close it
    replay(rc, [json.dumps({"type": "modes", "video": "train", "music": "anime-lofi", "silent": True}), json.dumps({"type": "volume", "value": 60, "silent": True}), json.dumps({"type": "getState"})])
    check("c: silent setup messages keep the countdown", picker(rc)["open"])
    n = len(raw_sent(pc))
    pc.click('#remote-modes [data-value="fireplace"]')
    tap = raw_sent(pc)[n:]
    tm = [json.loads(d) for d in tap if json.loads(d)["type"] == "modes"]
    check("c: the phone tap is a normal modes command", len(tm) == 1 and tm[0]["video"] == "fireplace" and "pickOnTv" not in tm[0] and not tm[0].get("silent"), str(tm))
    t1 = time.time()
    replay(rc, tap)
    pk = picker(rc)
    check("c: the picker closes at once", pk["open"] is False and pk["closedBy"] == "phone" and time.time() - t1 < 1.0, str(pk))
    check("c: the countdown is cancelled (well before 5 s)", time.time() - t1 < 1.0)
    check("c: hidden after the fade", wait_until(rc, "()=>!__receiverDebug.picker.visible", 1500))
    check("c: the chosen window is in effect", rc.evaluate("()=>__receiver.state.videoMode") == "fireplace")
    check("c: a fireplace video plays", wait_until(rc, "(f)=>f.includes(__receiver.state.camId) && __yt.cam().state===1", 8000, FIRE), rc.evaluate("()=>__receiver.state.camId"))
    rc.wait_for_timeout(4500)
    check("c: the old countdown never fires later", picker(rc)["closedBy"] == "phone" and rc.evaluate("()=>__receiver.state.videoMode") == "fireplace")

    # a cam or mix command from the phone also wins
    rm = receiver()
    replay(rm, first)
    rm.wait_for_timeout(600)
    mid = rm.evaluate("()=>__receiver.state.mixId")
    lofi = "LofiBbbbb02" if mid != "LofiBbbbb02" else "LofiAaaaa01"
    replay(rm, [json.dumps({"type": "mix", "id": lofi})])
    check("c: a mix tap closes the picker", picker(rm)["closedBy"] == "phone" and rm.evaluate("()=>__receiver.state.mixId") == lofi)

    # ---------------------------------------------------------------- d) joining a set-up TV: no picker
    pd = phone()
    cast(pd, configured=True)
    pd.wait_for_timeout(500)
    check("d: a join pushes no modes", not sent(pd, "modes"), str([d["type"] for d in sent(pd)]))
    rd = receiver()
    replay(rd, [json.dumps({"type": "mix", "id": rd.evaluate("()=>__receiver.state.mixId")})])  # another sender set it up
    check("d: the TV is set up", rd.evaluate("()=>__receiver.state.configured") is True)
    replay(rd, raw_sent(pd) + [json.dumps({"type": "modes", "video": "train", "music": "anime-lofi", "silent": True, "pickOnTv": True})])
    rd.wait_for_timeout(500)
    check("d: a set-up TV never shows the picker", picker(rd)["used"] is False and not rd.is_visible("#tv-picker"))

    # ---------------------------------------------------------------- e) a fresh TV that replies late
    pe = phone()
    pe.evaluate("()=>__mockCast.start()")
    pe.wait_for_timeout(3200)  # past the 2.5 s probe: the phone pushes, the modes are owed
    before = [d["type"] for d in sent(pe)]
    check("e: no modes before the TV replies", "modes" not in before and "cams" in before, str(before))
    pe.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pe.wait_for_selector("#remote:not([hidden])")
    pe.wait_for_timeout(400)
    all_e = sent(pe)
    types = [d["type"] for d in all_e]
    em = [d for d in all_e if d["type"] == "modes"]
    check("e: the owed modes carry pickOnTv after the setup", em and em[0].get("pickOnTv") is True and types.index("modes") > types.index("cams"), str(types))
    re_ = receiver()
    replay(re_, raw_sent(pe))
    pk = picker(re_)
    check("e: the TV is configured by the setup before the modes", re_.evaluate("()=>__receiver.state.configured") is True)
    check("e: a late reply still shows the picker", pk["open"] and pk["visible"] and pk["highlighted"] == "train", str(pk))
    # a TV another phone already pushed to (silent setup with its own modes) is set up: the late phone's picker is skipped
    rs = receiver()
    replay(rs, [json.dumps({"type": "modes", "video": "fireplace", "music": "holiday", "silent": True}), json.dumps({"type": "volume", "value": 40, "silent": True})])
    replay(rs, raw_sent(pe))
    rs.wait_for_timeout(300)
    check("e: a TV set up by another phone skips the picker", picker(rs)["used"] is False and not rs.is_visible("#tv-picker"))

    # ---------------------------------------------------------------- f) the highlighted window tapped during the countdown
    pf = phone()
    cast(pf)
    rf = receiver()
    replay(rf, raw_sent(pf))
    check("f: the picker is up", picker(rf)["open"] and picker(rf)["highlighted"] == "train")
    pf.evaluate("(st)=>__mockCast.reply(Object.assign({}, st, {type:'state'}))", rf.evaluate("()=>__receiver.state"))
    pf.wait_for_timeout(300)
    n = len(raw_sent(pf))
    pf.click('#remote-modes [data-value="train"]')
    tap = raw_sent(pf)[n:]
    tm = [json.loads(d) for d in tap if json.loads(d)["type"] == "modes"]
    check("f: tapping the active window still sends a modes command", len(tm) == 1 and tm[0]["video"] == "train" and not tm[0].get("silent") and "pickOnTv" not in tm[0], str(tm))
    replay(rf, tap)
    pk = picker(rf)
    check("f: the picker closes at once", pk["open"] is False and pk["closedBy"] == "phone", str(pk))
    check("f: the window stays", rf.evaluate("()=>__receiver.state.videoMode") == "train")
    pf.evaluate("(st)=>__mockCast.reply(Object.assign({}, st, {type:'state'}))", rf.evaluate("()=>__receiver.state"))
    pf.wait_for_timeout(300)
    n = len(raw_sent(pf))
    pf.click('#remote-modes [data-value="train"]')
    pf.wait_for_timeout(200)
    check("f: with no picker up the same tap sends nothing", not [d for d in raw_sent(pf)[n:] if json.loads(d)["type"] == "modes"])

    check("no page errors", not errs, "; ".join(errs[:3]))
    b.close()

print(f"\n{len(fails)} failed")
sys.exit(1 if fails else 0)
