"""Joining a running TV: a NEW Cast session (SESSION_STARTED, not resumed) on a receiver another sender already set up
adopts the TV's state instead of pushing this phone's choices. The phone runs tests/mock_cast_sender.js; the TV is the
real receiver.html?debug=1 with a mocked CAF context, and this script relays messages between the two pages.
Usage: test_join_running.py BASE_URL
Optional: WS_CAST_JS=/path/to/cast.js serves that file as js/cast.js (to show a case failing against an older sender)."""
import sys, os, json, time
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
here = os.path.dirname(os.path.abspath(__file__))
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()
CAST_JS = open(os.environ["WS_CAST_JS"]).read() if os.environ.get("WS_CAST_JS") else None
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
NOT_A_BOT = "Object.defineProperty(Navigator.prototype,'webdriver',{get:()=>false});Object.defineProperty(Navigator.prototype,'userAgentData',{get:()=>undefined});"
SETUP = ("cams", "cam", "pin", "interval", "volume", "mute", "mix")
MOCK_CTX = """()=>{
  window.__ctx = { sent: [], stops: 0,
    sendCustomMessage(ns, senderId, data) { this.sent.push({ ns, senderId, msg: JSON.parse(data) }); },
    stop() { this.stops++; } };
  __receiver.useContext(window.__ctx);
}"""
END_REASONS = ("()=>[...__telemetry.queue().filter(e=>e.name==='cast_session_end').map(e=>e.props.end_reason),"
               " ...__telemetry.sent().filter(e=>e.event==='cast_session_end').map(e=>e.properties.end_reason)]")
CHECKED = "()=>[...document.querySelectorAll('#cams-list [data-action=toggle-cam][aria-checked=true]')].map(b=>b.dataset.id).sort()"
SESSION = "()=>{const s=cast.framework.CastContext.getInstance().getCurrentSession(); return [!!s.__wsJoined, s.__wsInitTag || null]}"
FIRST_STATE = ("()=>[...__telemetry.queue().filter(e=>e.name==='cast_first_state').map(e=>e.props),"
               " ...__telemetry.sent().filter(e=>e.event==='cast_first_state').map(e=>e.properties)]")
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=4000):
    try:
        pg.wait_for_function(js, timeout=ms)
        return True
    except Exception:
        return False


def route(pg):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    pg.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    if CAST_JS:
        pg.route("**/js/cast.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=CAST_JS))
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


class Link:
    """Relays phone -> TV (mock sender's sent list into __receiver.send) and TV -> phone (__ctx.sent into reply)."""

    def __init__(self, pg, rx, strip=()):
        self.pg, self.rx, self.strip, self.p, self.t = pg, rx, strip, 0, rx.evaluate("()=>__ctx.sent.length")

    def pump(self, ms):
        end = time.time() + ms / 1000
        while True:
            out = self.pg.evaluate("(i)=>__mockCast.sent.slice(i).map(m=>m.data)", self.p)
            self.p += len(out)
            for data in out:
                self.rx.evaluate("(d)=>__receiver.send(d, 'phone')", data)
            back = self.rx.evaluate("(i)=>__ctx.sent.slice(i).map(s=>s.msg)", self.t)
            self.t += len(back)
            for m in back:
                for k in self.strip:
                    m.pop(k, None)
                self.pg.evaluate("(m)=>__mockCast.reply(m)", m)
            if time.time() >= end:
                return
            self.pg.wait_for_timeout(50)


class SlowLink(Link):
    """Like Link, but the TV's replies reach the phone only after hold_ms (a TV that answers the join probe late)."""

    def __init__(self, pg, rx, hold_ms):
        super().__init__(pg, rx)
        self.release_at, self.held = time.time() + hold_ms / 1000, []

    def pump(self, ms):
        end = time.time() + ms / 1000
        while True:
            out = self.pg.evaluate("(i)=>__mockCast.sent.slice(i).map(m=>m.data)", self.p)
            self.p += len(out)
            for data in out:
                self.rx.evaluate("(d)=>__receiver.send(d, 'phone')", data)
            back = self.rx.evaluate("(i)=>__ctx.sent.slice(i).map(s=>s.msg)", self.t)
            self.t += len(back)
            self.held += back
            if time.time() >= self.release_at:
                for m in self.held:
                    self.pg.evaluate("(m)=>__mockCast.reply(m)", m)
                self.held = []
            if time.time() >= end:
                return
            self.pg.wait_for_timeout(50)


with sync_playwright() as p:
    b = p.chromium.launch()

    def tv(query=""):
        rx = b.new_context(viewport={"width": 1920, "height": 1080}).new_page()
        route(rx)
        rx.goto(base + "/receiver.html?debug=1" + query)
        check("tv: a cam is playing", wait_until(rx, "()=>__receiver.state.camId && __yt.cam() && __yt.cam().state===1", 6000))
        rx.evaluate(MOCK_CTX)
        return rx

    def phone(block_sw=False):
        # block_sw: a page that reloads would otherwise get js/cast.js from sw.js, past the WS_CAST_JS route.
        ctx = b.new_context(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True, user_agent=UA,
                            service_workers="block" if block_sw else "allow")
        pg = ctx.new_page()
        pg.add_init_script(NOT_A_BOT)  # PostHog drops headless events, so __telemetry.sent would stay empty
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(800)
        pg.click("#start-btn")
        wait_until(pg, "()=>__windowSeat.currentCamId() && __windowSeat.currentMixId()", 6000)
        return pg

    tvst = lambda rx: rx.evaluate("()=>__receiver.state")
    sent = lambda pg: [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    setup_of = lambda msgs: [m["type"] for m in msgs if m["type"] in SETUP]
    ids = None

    def other_sender(rx, ph_cam, ph_mix):
        """Another sender sets the TV up: a cam and mix the phone does not have, pinned, paused, volume 25."""
        global ids
        ids = ids or rx.evaluate("async()=>{const d=await import('./js/data.js'); return {cams:d.CAMS.map(c=>c.id), mixes:d.MIXES.map(m=>m.id)}}")
        cam = next(c for c in ids["cams"] if c != ph_cam and c != tvst(rx)["camId"])
        mix = next(m for m in ids["mixes"] if m != ph_mix and m != tvst(rx)["mixId"])
        for cmd in ({"type": "cam", "id": cam}, {"type": "mix", "id": mix}, {"type": "pin", "value": True}, {"type": "volume", "value": 25}, {"type": "pause", "value": True}):
            rx.evaluate("(c)=>__receiver.send(c, 'other')", cmd)
        return cam, mix

    # ------------------------------------------------------------ receiver: configured
    rx = tv()
    send = lambda c: rx.evaluate("(c)=>__receiver.send(c)", c)
    check("tv: a fresh launch reports configured false", tvst(rx)["configured"] is False)
    for c in ({"type": "getState"}, {"type": "config", "source": "sheet", "cams": [], "mixes": []}, {"type": "debug", "on": False},
              {"type": "keepPaused"}, {"type": "shuffle", "value": True, "silent": True}, {"type": "mix", "id": "not-a-mix"}):
        send(c)
        check(f"tv: {c['type']} alone leaves configured false", tvst(rx)["configured"] is False)
    send({"type": "mix", "id": tvst(rx)["mixId"], "silent": True})
    check("tv: the first mix command sets configured", tvst(rx)["configured"] is True)
    send({"type": "getState"})
    send({"type": "config", "source": "sheet", "cams": [], "mixes": []})
    check("tv: configured never goes back to false", tvst(rx)["configured"] is True)
    check("tv: the state broadcast carries configured", rx.evaluate("()=>__ctx.sent.some(s=>s.msg.type==='state' && s.msg.configured===true)"))
    rx.close()
    rx = tv()
    rx.evaluate("(id)=>__receiver.send({type:'cam', id, silent:true})", tvst(rx)["camId"])
    check("tv: the first cam command sets configured", tvst(rx)["configured"] is True)
    rx.close()

    # ------------------------------------------------------------ (a) fresh TV: the phone pushes its choices
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    msgs = sent(pg)
    st = tvst(rx)
    print("(a) sent:", [m["type"] for m in msgs])
    check("(a) asks the TV first: getState is the first message", msgs and msgs[0]["type"] == "getState")
    check(f"(a) pushes the phone's choices once ({setup_of(msgs)})", all(setup_of(msgs).count(t) == 1 for t in SETUP))
    check(f"(a) TV plays the phone's cam and mix ({st['camId']}, {st['mixId']})", st["camId"] == ph_cam and st["mixId"] == ph_mix)
    check("(a) TV now configured, not pinned, not paused", st["configured"] is True and st["pinned"] is False and st["paused"] is False)
    check(f"(a) status: the quiet footer says Connected, no 'confirms each tap' ({pg.text_content('#remote-status')!r})", pg.text_content("#remote-status") == "Connected")
    got = wait_until(pg, f"()=>({FIRST_STATE})().length>0", 10000)
    fs = pg.evaluate(FIRST_STATE)
    check(f"(a) cast_first_state joined_running false ({[{k: e.get(k) for k in ('resumed', 'joined_running')} for e in fs]})", got and len(fs) == 1 and fs[0].get("joined_running") is False and fs[0].get("resumed") is False)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (b) TV set up by another sender: join, do not push
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    tv_cam, tv_mix = other_sender(rx, ph_cam, ph_mix)
    check("(b) TV configured by the other sender", tvst(rx)["configured"] is True)
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    pg.evaluate("()=>__mockCast.start()")  # SESSION_STARTED again for the same session: never replays setup
    link.pump(3000)  # past the probe timeout
    msgs = sent(pg)
    st = tvst(rx)
    print("(b) sent:", [m["type"] for m in msgs])
    check(f"(b) no cam, mix, pin, volume, cams, interval or mute sent ({setup_of(msgs)})", setup_of(msgs) == [])
    check("(b) a join never pushes the phone's window or music", "modes" not in [m["type"] for m in msgs])
    check("(b) sends the resume set: shuffle and a second getState", [m["type"] for m in msgs].count("shuffle") == 1 and [m["type"] for m in msgs].count("getState") == 2)
    check(f"(b) TV keeps its cam ({st['camId']} vs {tv_cam})", st["camId"] == tv_cam)
    check(f"(b) TV keeps its mix ({st['mixId']})", st["mixId"] == tv_mix)
    check("(b) TV still pinned and paused, volume 25", st["pinned"] is True and st["paused"] is True and st["volume"] == 25)
    titles = rx.evaluate("([c,m])=>import('./js/data.js').then(d=>[d.CAMS.find(x=>x.id===c).title, d.MIXES.find(x=>x.id===m).en])", [tv_cam, tv_mix])
    check(f"(b) phone remote shows the TV's cam ({pg.text_content('#remote-cam')!r})", pg.text_content("#remote-cam") == titles[0])
    check(f"(b) phone remote shows the TV's mix ({pg.text_content('#remote-mix')!r})", pg.text_content("#remote-mix") == titles[1])
    check("(b) phone remote shows paused and pinned", pg.text_content("#remote-play") == "Play" and pg.get_attribute("#remote-pin", "aria-pressed") == "true")
    check(f"(b) status: the quiet footer says Connected; the remote shows what the TV kept ({pg.text_content('#remote-status')!r})", pg.text_content("#remote-status") == "Connected")
    got = wait_until(pg, f"()=>({FIRST_STATE})().length>0", 10000)
    fs = pg.evaluate(FIRST_STATE)
    check(f"(b) cast_first_state joined_running true ({[{k: e.get(k) for k in ('resumed', 'joined_running')} for e in fs]})", got and len(fs) == 1 and fs[0].get("joined_running") is True)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (c) older receiver (no configured field): push as before
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    other_sender(rx, ph_cam, ph_mix)
    link = Link(pg, rx, strip=("configured",))
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    msgs = sent(pg)
    st = tvst(rx)
    check(f"(c) pushes the phone's choices once ({setup_of(msgs)})", all(setup_of(msgs).count(t) == 1 for t in SETUP))
    check(f"(c) TV takes the phone's mix, unpinned ({st['mixId']})", st["mixId"] == ph_mix and st["pinned"] is False)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (d) no state before the timeout: push once
    pg = phone()
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(1500)
    check(f"(d) nothing pushed while waiting for the TV ({setup_of(sent(pg))})", setup_of(sent(pg)) == [] and [m["type"] for m in sent(pg)].count("getState") == 1)
    pg.wait_for_timeout(1500)
    check(f"(d) pushed after the timeout ({setup_of(sent(pg))})", all(setup_of(sent(pg)).count(t) == 1 for t in SETUP))
    pg.evaluate("()=>__mockCast.reply({type:'state', configured:true})")  # a late reply does not turn it into a join
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(3000)
    check(f"(d) exactly once, never replayed ({setup_of(sent(pg))})", all(setup_of(sent(pg)).count(t) == 1 for t in SETUP))
    pg.context.close()

    # ------------------------------------------------------------ (e) join with an older saved sheet: the TV keeps its lists
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    tv_cam, tv_mix = other_sender(rx, ph_cam, ph_mix)
    pool = [tv_cam] + [c for c in ids["cams"] if c not in (tv_cam, ph_cam)][:2]
    rx.evaluate("(ids)=>__receiver.send({type:'cams', ids}, 'other')", pool)
    tv_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    # The phone's saved copy lacks the TV's cam and mix (an older sheet).
    pg.evaluate("([c,m])=>Promise.all([import('./js/config.js'), import('./js/data.js')]).then(([cfg,d])=>cfg.applyConfig({"
                "cams:d.CAMS.filter(x=>x.id!==c).map(x=>({...x})), mixes:d.MIXES.filter(x=>x.id!==m).map(x=>({...x}))}, 'saved'))", [tv_cam, tv_mix])
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    msgs = sent(pg)
    st = tvst(rx)
    print("(e) sent:", [m["type"] for m in msgs])
    check("(e) no config sent on join", "config" not in [m["type"] for m in msgs])
    now_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    check(f"(e) TV keeps its lists ({now_lists} vs {tv_lists})", now_lists == tv_lists)
    check(f"(e) TV keeps its cam, mix and pool ({st['camId']}, {st['mixId']}, {st['poolIds']})", st["camId"] == tv_cam and st["mixId"] == tv_mix and st["poolIds"] == pool)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (f) after a join the Cams sheet edits the TV's pool and rules
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    other_sender(rx, ph_cam, ph_mix)
    pool = ids["cams"][-3:]
    rx.evaluate("(ids)=>__receiver.send({type:'cams', ids, skipSleeping:false, onlyDaytime:true}, 'other')", pool)
    before = pg.evaluate(CHECKED)
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    check(f"(f) phone checks are the TV's pool ({pg.evaluate(CHECKED)} vs {sorted(pool)}, before {len(before)})", pg.evaluate(CHECKED) == sorted(pool))
    rules = pg.evaluate("()=>[__windowSeat.state.skipSleeping, __windowSeat.state.onlyDaytime]")
    check(f"(f) phone rules are the TV's ({rules})", rules == [False, False])  # one Skip sleeping cams toggle: no Only daytime
    check("(f) adopting sends no cams command", [m["type"] for m in sent(pg)].count("cams") == 0)
    extra = ids["cams"][0]
    pg.evaluate("(id)=>document.querySelector(`#cams-list [data-action=toggle-cam][data-id=\"${id}\"]`).click()", extra)
    link.pump(600)
    cams = [m for m in sent(pg) if m["type"] == "cams"]
    want = sorted(pool + [extra])
    check(f"(f) one toggle sends the TV's pool plus that cam ({cams and sorted(cams[-1]['ids'])})", len(cams) == 1 and sorted(cams[0]["ids"]) == want
          and cams[0]["skipSleeping"] is False and cams[0]["onlyDaytime"] is False)
    st = tvst(rx)
    check(f"(f) TV pool and rules after the toggle ({st['poolIds']}, {st['skipSleeping']}, {st['onlyDaytime']})", sorted(st["poolIds"]) == want and st["skipSleeping"] is False and st["onlyDaytime"] is False)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (i) join adopts the TV's window and music
    csv = {n: open(os.path.join(here, f"fixture_{f}.csv")).read() for n, f in (("Cams", "cams"), ("Mixes", "mixes"), ("Library", "library"))}

    def lists(pg):
        pg.unroute("**/gviz/tq*")
        pg.route("**/gviz/tq*", lambda r: r.fulfill(status=200, content_type="text/csv", body=csv.get(parse_qs(urlparse(r.request.url).query).get("sheet", [""])[0], "")))

    rx, pg = tv(), phone()
    for page in (rx, pg):
        lists(page)
    rx.reload(); rx.wait_for_timeout(2500); rx.evaluate(MOCK_CTX)
    pg.evaluate("()=>{localStorage.setItem('windowSeat.videoMode','\"train\"')}")
    pg.reload(); pg.wait_for_timeout(2500)
    rx.evaluate("()=>__receiver.send({type:'modes', video:'fireplace', music:'anime-lofi'}, 'other')")
    rx.evaluate("()=>__receiver.send({type:'pin', value:false}, 'other')")
    tv_modes = [tvst(rx)["videoMode"], tvst(rx)["musicMode"]]
    check(f"(i) the other sender set fireplace with lo-fi ({tv_modes})", tv_modes == ["fireplace", "anime-lofi"])
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(3500)
    check("(i) no modes pushed", "modes" not in [m["type"] for m in sent(pg)])
    check("(i) TV keeps its window and music", [tvst(rx)["videoMode"], tvst(rx)["musicMode"]] == tv_modes)
    check("(i) the remote shows the TV's window", pg.get_attribute('#remote-modes [data-value="fireplace"]', "aria-checked") == "true")
    check(f"(i) the remote shows the TV's music ({pg.text_content('#remote-music-sub')!r})", pg.text_content("#remote-music-sub").startswith("Anime lo-fi"))
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (g) a tap while the phone asks a fresh TV is not undone by the push
    rx, pg = tv(), phone()
    pg.evaluate("()=>{__windowSeat.state.tvVolume = 35}")
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    # Before the TV's reply: the Mix sheet slider, released at 70.
    pg.evaluate("""()=>{document.querySelector('#remote [data-action=open-music]').click();
      const r=document.querySelector('#mix-volume'); r.value='70'; r.dispatchEvent(new Event('input',{bubbles:true})); r.dispatchEvent(new Event('change',{bubbles:true}))}""")
    link.pump(1200)
    vols = [(m["value"], m.get("silent") is True) for m in sent(pg) if m["type"] == "volume"]
    print("(g) sent:", [m["type"] for m in sent(pg)], vols)
    check(f"(g) the push still ran, then the tap went out after it ({vols})", vols == [(70, True), (70, False)])
    check(f"(g) TV volume is the tap ({tvst(rx)['volume']})", tvst(rx)["volume"] == 70)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (h) configured broadcast before the namespace: telemetry follows the decision
    pg = phone()
    pg.evaluate("()=>{window.__mockNs=[{name:'urn:x-cast:com.google.cast.media'}]}")
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state', configured:true})")  # unsolicited, before the channel is listed
    pg.evaluate("()=>{window.__mockNs=[{name:'urn:x-cast:com.windowseat'}]; __mockCast.fireSession('applicationmetadatachanged')}")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state', configured:true})")  # the probe reply: join
    pg.wait_for_timeout(300)
    check(f"(h) joined, nothing pushed ({setup_of(sent(pg))})", setup_of(sent(pg)) == [])
    got = wait_until(pg, f"()=>({FIRST_STATE})().length>0", 10000)
    fs = pg.evaluate(FIRST_STATE)
    check(f"(h) one cast_first_state, joined_running true ({[e.get('joined_running') for e in fs]})", got and len(fs) == 1 and fs[0].get("joined_running") is True)
    pg.context.close()

    # ------------------------------------------------------------ (i) join during the TV's pause warning: same deadline, ends as a timeout
    WARN_MS, END_MS = 1500, 5000
    rx, pg = tv(f"&pauseWarnMs={WARN_MS}&pauseEndMs={END_MS}"), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    other_sender(rx, ph_cam, ph_mix)
    check("(i) TV shows the pause warning", wait_until(rx, "()=>__receiver.state.pauseWarning===true", WARN_MS + 1500))
    deadline = rx.evaluate("()=>Date.now() + __receiver.state.pauseEndsInMs")
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(800)
    check(f"(i) joined, nothing pushed ({setup_of(sent(pg))})", setup_of(sent(pg)) == [])
    after = rx.evaluate("()=>Date.now() + __receiver.state.pauseEndsInMs")
    check(f"(i) TV deadline unchanged by the join ({after - deadline} ms)", abs(after - deadline) < 300)
    check("(i) phone shows the warning", pg.is_visible("#remote-pause-warn"))
    while rx.evaluate("()=>__ctx.stops") == 0 and time.time() * 1000 < deadline + 4000:
        link.pump(200)
    link.pump(200)
    check("(i) TV stopped at its deadline", rx.evaluate("()=>__ctx.stops") == 1)
    pg.evaluate("()=>cast.framework.CastContext.getInstance().endCurrentSession()")  # the TV ending the session
    got = wait_until(pg, f"()=>({END_REASONS})().length>0", 10000)
    reasons = pg.evaluate(END_REASONS)
    check(f"(i) cast_session_end end_reason pause_timeout ({reasons})", got and reasons == ["pause_timeout"])
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (j) a late sheet fetch after a join does not replace the TV's lists
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    tv_cam, tv_mix = other_sender(rx, ph_cam, ph_mix)
    pool = [tv_cam] + [c for c in ids["cams"] if c not in (tv_cam, ph_cam)][:2]
    rx.evaluate("(ids)=>__receiver.send({type:'cams', ids}, 'other')", pool)
    tv_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    link = Link(pg, rx)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(1200)
    check("(j) joined, nothing pushed", setup_of(sent(pg)) == [])
    n_cfg = [m["type"] for m in sent(pg)].count("config")
    # The phone later "fetches" a sheet that lacks the TV's cam and mix, then tries to push it.
    pg.evaluate("([c,m])=>Promise.all([import('./js/config.js'), import('./js/data.js'), import('./js/cast.js')]).then(([cfg,d,cast])=>{cfg.applyConfig({cams:d.CAMS.filter(x=>x.id!==c).map(x=>({...x})), mixes:d.MIXES.filter(x=>x.id!==m).map(x=>({...x}))}, 'sheet'); cast.sendConfigToTv()})", [tv_cam, tv_mix])
    link.pump(600)
    st = tvst(rx)
    now_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    print("(j) sent:", [m["type"] for m in sent(pg)])
    check("(j) late sendConfigToTv sends no config", [m["type"] for m in sent(pg)].count("config") == n_cfg)
    check(f"(j) TV keeps its lists after the late fetch ({now_lists} vs {tv_lists})", now_lists == tv_lists)
    check(f"(j) TV keeps its cam, mix and pool ({st['camId']}, {st['mixId']}, {st['poolIds']})", st["camId"] == tv_cam and st["mixId"] == tv_mix and st["poolIds"] == pool)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (k) BL-35: a set-up TV whose reply comes after the probe timeout
    HOLD = 4000  # longer than the 2.5 s probe timeout
    rx, pg = tv(), phone()
    for page in (rx, pg):
        lists(page)
    rx.reload(); rx.wait_for_timeout(2500); rx.evaluate(MOCK_CTX)
    pg.reload(); pg.wait_for_timeout(2500)
    ids = None  # the fixture lists, not the built-in ones
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    rx.evaluate("()=>__receiver.send({type:'modes', video:'fireplace', music:'anime-lofi'}, 'other')")
    other_sender(rx, ph_cam, ph_mix)
    rx.wait_for_timeout(1500)  # Fireplace swaps the live cam for one of its videos: snapshot after that
    before = tvst(rx)
    keep = lambda st: {k: st.get(k) for k in ("camId", "mixId", "pinned", "paused", "volume", "videoMode", "musicMode", "poolIds", "interval")}
    print("(k) TV before:", keep(before))
    check("(k) TV configured by the other sender, fireplace with lo-fi", before["configured"] is True and [before["videoMode"], before["musicMode"]] == ["fireplace", "anime-lofi"])
    link = SlowLink(pg, rx, HOLD)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(3200)  # past the probe timeout, replies still held
    msgs = sent(pg)
    print("(k) sent:", [(m["type"], m.get("init")) for m in msgs])
    check("(k) the probe getState carries no init", msgs and msgs[0]["type"] == "getState" and "init" not in msgs[0])
    batch = [m for m in msgs[1:] if m["type"] not in ("debug", "telemetry")]  # debug and telemetry go out on connect, not in the push
    tags = {m.get("init") for m in batch}
    check(f"(k) the timed-out push went out ({setup_of(batch)})", all(setup_of(batch).count(t) == 1 for t in SETUP if t != "cam"))
    check(f"(k) every command of the timed-out push carries the same init ({tags})", len(tags) == 1 and None not in tags)
    check("(k) the push holds the modes back", "modes" not in [m["type"] for m in msgs])
    check(f"(k) the TV skipped the whole batch before any reply arrived ({keep(tvst(rx))})", keep(tvst(rx)) == keep(before))
    link.pump(2000)  # the held replies arrive
    st = tvst(rx)
    check(f"(k) TV keeps its cam, mix, pin, pause, volume, modes ({keep(st)})", keep(st) == keep(before))
    check("(k) no modes sent after the late reply from a set-up TV", "modes" not in [m["type"] for m in sent(pg)])
    check(f"(k) phone adopts the TV's cam ({pg.text_content('#remote-cam')!r} vs {st['camTitle']!r})", st["camTitle"] and pg.text_content("#remote-cam") == st["camTitle"])
    check(f"(k) phone adopts the TV's mix ({pg.text_content('#remote-mix')!r} vs {st['mixTitle']!r})", st["mixTitle"] and pg.text_content("#remote-mix") == st["mixTitle"])
    check("(k) phone adopts paused and pinned", pg.text_content("#remote-play") == "Play" and pg.get_attribute("#remote-pin", "aria-pressed") == "true")
    check("(k) phone adopts the TV's window", pg.get_attribute('#remote-modes [data-value="fireplace"]', "aria-checked") == "true")
    # A tap after the join is a normal command: no init, and the TV applies it (Pin is hidden in Fireplace: use Play).
    n = len(sent(pg))
    pg.click("#remote-play")
    link.pump(800)
    taps = sent(pg)[n:]
    print("(k) after the tap:", [(m["type"], m.get("init")) for m in taps])
    check(f"(k) the tap goes out without init ({taps})", any(m["type"] == "pause" for m in taps) and all("init" not in m for m in taps))
    check("(k) the TV applies the tap: playing", tvst(rx)["paused"] is False)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (l) BL-35: a fresh TV whose reply comes after the probe timeout
    rx, pg = tv(), phone()
    pg.evaluate("()=>{__windowSeat.state.tvVolume = 35}")
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    check("(l) TV not configured yet", tvst(rx)["configured"] is False)
    link = SlowLink(pg, rx, HOLD)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(3200)
    msgs = sent(pg)
    batch = [m for m in msgs[1:] if m["type"] not in ("debug", "telemetry")]
    tags = {m.get("init") for m in batch}
    print("(l) sent:", [(m["type"], m.get("init")) for m in msgs])
    check(f"(l) every command of the timed-out push carries the same init ({tags})", setup_of(batch) and len(tags) == 1 and None not in tags)
    st = tvst(rx)
    check(f"(l) the whole batch applied, also after the first command set configured ({st['camId']}, {st['mixId']}, {st['volume']})",
          st["configured"] is True and st["camId"] == ph_cam and st["mixId"] == ph_mix and st["volume"] == 35 and st["pinned"] is False)
    link.pump(2000)
    msgs = sent(pg)
    owed = [m for m in msgs if m["type"] == "modes"]
    check(f"(l) the late reply from a fresh TV sends the owed modes, stamped with the batch's init ({owed}, {tags})", len(owed) == 1 and owed[0].get("init") in tags)
    check("(l) the phone that set the TV up is not a join", pg.evaluate(SESSION) == [False, None])
    st = tvst(rx)
    check(f"(l) TV still plays the phone's cam and mix ({st['camId']}, {st['mixId']})", st["camId"] == ph_cam and st["mixId"] == ph_mix)
    n = len(msgs)
    pg.click("#remote-pin")
    link.pump(800)
    taps = sent(pg)[n:]
    check(f"(l) a later tap carries no init and applies ({taps}, pinned {tvst(rx)['pinned']})",
          any(m["type"] == "pin" for m in taps) and all("init" not in m for m in taps) and tvst(rx)["pinned"] is True)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (n) BL-35: a timed-out join to a set-up TV is a real join
    rx, pg = tv(), phone()
    ph_cam, ph_mix = pg.evaluate("()=>[__windowSeat.currentCamId(), __windowSeat.currentMixId()]")
    tv_cam, tv_mix = other_sender(rx, ph_cam, ph_mix)
    pool = ids["cams"][-3:]
    rx.evaluate("(ids)=>__receiver.send({type:'cams', ids, skipSleeping:false}, 'other')", pool)
    tv_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    link = SlowLink(pg, rx, HOLD)
    pg.evaluate("()=>__mockCast.start()")
    link.pump(3200)
    check(f"(n) timed out and pushed a stamped batch, not settled yet ({pg.evaluate(SESSION)})", pg.evaluate(SESSION)[0] is False and pg.evaluate(SESSION)[1])
    link.pump(2000)  # the held replies arrive: the TV says configured, with no init batch of ours accepted
    check(f"(n) the late configured state turns it into a join ({pg.evaluate(SESSION)})", pg.evaluate(SESSION) == [True, None])
    check(f"(n) onJoin ran: the phone checks are the TV's pool ({pg.evaluate(CHECKED)} vs {sorted(pool)})", pg.evaluate(CHECKED) == sorted(pool))
    n_cfg = [m["type"] for m in sent(pg)].count("config")
    pg.evaluate("([c,m])=>Promise.all([import('./js/config.js'), import('./js/data.js'), import('./js/cast.js')]).then(([cfg,d,cast])=>{cfg.applyConfig({cams:d.CAMS.filter(x=>x.id!==c).map(x=>({...x})), mixes:d.MIXES.filter(x=>x.id!==m).map(x=>({...x}))}, 'sheet'); cast.sendConfigToTv()})", [tv_cam, tv_mix])
    link.pump(600)
    check(f"(n) a late sheet fetch sends no config ({[m['type'] for m in sent(pg)].count('config')} vs {n_cfg})", [m["type"] for m in sent(pg)].count("config") == n_cfg)
    now_lists = rx.evaluate("()=>import('./js/data.js').then(d=>[d.CAMS.length, d.MIXES.length])")
    check(f"(n) TV keeps its lists ({now_lists} vs {tv_lists})", now_lists == tv_lists)
    extra = next(c for c in ids["cams"] if c not in pool and c != tv_cam)  # the late sheet above dropped the TV's cam
    n = len(sent(pg))
    pg.evaluate("(id)=>document.querySelector(`#cams-list [data-action=toggle-cam][data-id=\"${id}\"]`).click()", extra)
    link.pump(600)
    cams = [m for m in sent(pg)[n:] if m["type"] == "cams"]
    check(f"(n) a Cams sheet toggle sends the TV's pool plus that cam, without init ({cams})", len(cams) == 1 and sorted(cams[0]["ids"]) == sorted(pool + [extra]) and "init" not in cams[0])
    st = tvst(rx)
    check(f"(n) TV keeps its mix, pin and volume ({st['mixId']}, {st['pinned']}, {st['volume']})", st["mixId"] == tv_mix and st["pinned"] is True and st["volume"] == 25)
    rx.close(); pg.context.close()

    # ------------------------------------------------------------ (o) BL-35: two phones time out on a fresh slow TV
    rx = tv()
    lists(rx)
    rx.reload(); rx.wait_for_timeout(2500); rx.evaluate(MOCK_CTX)
    pa, pb = phone(block_sw=True), phone(block_sw=True)
    for page, video in ((pa, "train"), (pb, "fireplace")):
        lists(page)
        page.evaluate("(v)=>localStorage.setItem('windowSeat.videoMode', JSON.stringify(v))", video)
        page.reload(); page.wait_for_timeout(2500)
    castable = pa.evaluate("()=>import('./js/data.js').then(d=>d.CAMS.filter(c=>c.castable!==false).map(c=>c.id))")
    pa.evaluate("(c)=>{__windowSeat.state.tvVolume = 35; __windowSeat.state.intervalSec = 30; __windowSeat.state.currentCamId = c}", castable[0])
    pb.evaluate("(c)=>{__windowSeat.state.tvVolume = 75; __windowSeat.state.intervalSec = 60; __windowSeat.state.currentCamId = c}", castable[1])
    check("(o) TV fresh, live window", tvst(rx)["configured"] is False and tvst(rx)["videoMode"] == "live")
    raw = lambda pg, i=0: pg.evaluate("(i)=>__mockCast.sent.slice(i).map(m=>m.data)", i)
    to_tv = lambda datas, who: [rx.evaluate("([d,w])=>__receiver.send(d, w)", [d, who]) for d in datas]
    pa.evaluate("()=>__mockCast.start()"); pb.evaluate("()=>__mockCast.start()")
    pa.wait_for_timeout(3200)  # both probes time out with no reply: both push a stamped batch
    ma, mb = raw(pa), raw(pb)
    tag = lambda datas: {json.loads(d).get("init") for d in datas if json.loads(d)["type"] in SETUP}
    ta, tb = tag(ma), tag(mb)
    check(f"(o) each phone stamped its own batch ({ta}, {tb})", len(ta) == 1 and len(tb) == 1 and None not in ta | tb and ta != tb)
    ta, tb = ta.pop(), tb.pop()
    to_tv(ma[:1], "a"); to_tv(mb[:1], "b")  # the two probes reach the TV first
    probe_reply = rx.evaluate("()=>__receiver.state")
    check("(o) the probe replies say configured false", probe_reply["configured"] is False)
    to_tv(ma[1:], "a"); to_tv(mb[1:], "b")  # then A's batch, then B's
    keep = lambda st: {k: st.get(k) for k in ("camId", "mixId", "volume", "interval", "videoMode", "musicMode", "initAccepted")}
    after_a = tvst(rx)
    check(f"(o) the TV took A's batch, skipped B's ({keep(after_a)})", after_a["initAccepted"] == ta and after_a["volume"] == 35 and after_a["interval"] == 30)
    nb = len(mb)
    pb.evaluate("(m)=>__mockCast.reply(m)", probe_reply)  # B's delayed probe reply: still configured false
    owed_b = [json.loads(d) for d in raw(pb, nb)]
    print("(o) B owed:", [(m["type"], m.get("init")) for m in owed_b])
    check(f"(o) B sends its owed modes, cam and mix with B's init ({[(m['type'], m.get('init')) for m in owed_b]})",
          {m["type"] for m in owed_b} == {"modes", "cam", "mix"} and all(m.get("init") == tb for m in owed_b))
    to_tv(raw(pb, nb), "b")
    check(f"(o) the TV skipped B's owed commands: A's choices intact ({keep(tvst(rx))})", keep(tvst(rx)) == keep(after_a))
    na = len(raw(pa))
    pa.evaluate("(m)=>__mockCast.reply(m)", probe_reply)
    owed_a = [json.loads(d) for d in raw(pa, na)]
    print("(o) A owed:", [(m["type"], m.get("init")) for m in owed_a])
    check(f"(o) A sends its owed modes, cam and mix with A's init ({[(m['type'], m.get('init')) for m in owed_a]})",
          {m["type"] for m in owed_a} == {"modes", "cam", "mix"} and all(m.get("init") == ta for m in owed_a))
    to_tv(raw(pa, na), "a")
    st = tvst(rx)
    mix_a = next(m["id"] for m in owed_a if m["type"] == "mix")
    check(f"(o) the TV applied A's owed modes and mix ({keep(st)})", st["videoMode"] == "train" and st["mixId"] == mix_a and st["volume"] == 35)
    now = tvst(rx)  # the next state both phones get: configured, A's batch accepted
    for page in (pa, pb):
        page.evaluate("(m)=>__mockCast.reply(m)", now)
    pa.wait_for_timeout(300)
    check(f"(o) A set the TV up: not a join ({pa.evaluate(SESSION)})", pa.evaluate(SESSION) == [False, None])
    check(f"(o) B joined: the TV took another batch ({pb.evaluate(SESSION)})", pb.evaluate(SESSION) == [True, None])
    for name, page, who in (("A", pa, "a"), ("B", pb, "b")):
        n = len(raw(page))
        page.click("#remote-play")
        taps = [json.loads(d) for d in raw(page, n)]
        check(f"(o) {name}'s later tap carries no init ({taps})", any(m["type"] == "pause" for m in taps) and all("init" not in m for m in taps))
        to_tv(raw(page, n), who)
        check(f"(o) the TV applied {name}'s tap", tvst(rx)["paused"] == next(m["value"] for m in taps if m["type"] == "pause"))
    check("(o) the taps left A's volume", tvst(rx)["volume"] == 35)
    rx.close(); pa.context.close(); pb.context.close()

    # ------------------------------------------------------------ (m) BL-35: two timed-out pushes interleaved on a fresh TV
    rx = tv()
    send = lambda cmd, who: rx.evaluate("([c,w])=>__receiver.send(c, w)", [cmd, who])
    send({"type": "volume", "value": 30, "init": "A", "silent": True}, "a")
    send({"type": "volume", "value": 70, "init": "B", "silent": True}, "b")
    send({"type": "interval", "value": 30, "init": "A", "silent": True}, "a")
    send({"type": "mute", "value": True, "init": "B", "silent": True}, "b")
    send({"type": "mute", "value": False, "init": "A", "silent": True}, "a")
    st = tvst(rx)
    check(f"(m) A's whole batch applies, B's interleaved batch is skipped ({st['volume']}, {st['interval']}, {st['muted']})",
          st["volume"] == 30 and st["interval"] == 30 and st["muted"] is False)
    rx.close()
    # A fresh TV set up by a normal command first skips any later init batch.
    rx = tv()
    send({"type": "volume", "value": 40}, "a")
    send({"type": "volume", "value": 80, "init": "C", "silent": True}, "b")
    check(f"(m) after a normal command, an init batch is skipped (volume {tvst(rx)['volume']})", tvst(rx)["volume"] == 40)
    rx.close()
    b.close()

print(logs)
print("FAILED:" if fails else "ALL PASS", fails)
sys.exit(1 if fails or logs else 0)
