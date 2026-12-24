"""WS-15: the music volume defaults to 25 on a TV cast and stays 60 on the phone; the two are saved separately.
The phone runs tests/mock_cast_sender.js; the TV is the real receiver.html?debug=1 with a mocked CAF context, and this
script relays messages between the two pages (as tests/test_join_running.py does).
Usage: test_tv_default_volume.py BASE_URL"""
import sys, os, json, time
from playwright.sync_api import sync_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
here = os.path.dirname(os.path.abspath(__file__))
FAKE_YT = open(os.path.join(here, "fake_youtube.js")).read()
MOCK = open(os.path.join(here, "mock_cast_sender.js")).read()
MOCK_CTX = """()=>{
  window.__ctx = { sent: [], sendCustomMessage(ns, senderId, data) { this.sent.push(JSON.parse(data)); }, stop() {} };
  __receiver.useContext(window.__ctx);
}"""
# The mock hands out one session object: clear the sender's per-session marks so the next start is a new session.
NEW_SESSION = """()=>{
  __mockCast.silent();
  const s = cast.framework.CastContext.getInstance().getCurrentSession();
  for (const k of Object.keys(s)) if (k.startsWith('__ws') && k !== '__wsListener') s[k] = undefined;
  __mockCast.start();
}"""
SLIDE = """([sel, v])=>{const r=document.querySelector(sel); r.value=String(v);
  r.dispatchEvent(new Event('input',{bubbles:true})); r.dispatchEvent(new Event('change',{bubbles:true}))}"""
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=6000):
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
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


class Cast:
    """One Cast session: relays phone -> TV and TV -> phone from the moment it is created."""

    def __init__(self, pg, rx):
        self.pg, self.rx, self.t = pg, rx, rx.evaluate("()=>__ctx.sent.length")
        self.first = self.p = pg.evaluate("()=>__mockCast.sent.length")
        pg.evaluate(NEW_SESSION)

    def pump(self, ms=1200):
        end = time.time() + ms / 1000
        while time.time() < end:
            out = self.pg.evaluate("(i)=>__mockCast.sent.slice(i).map(m=>m.data)", self.p)
            self.p += len(out)
            for data in out:
                self.rx.evaluate("(d)=>__receiver.send(d, 'phone')", data)
            back = self.rx.evaluate("(i)=>__ctx.sent.slice(i)", self.t)
            self.t += len(back)
            for m in back:
                self.pg.evaluate("(m)=>__mockCast.reply(m)", m)
            self.pg.wait_for_timeout(50)

    def volumes(self):
        msgs = [json.loads(d) for d in self.pg.evaluate("(i)=>__mockCast.sent.slice(i).map(m=>m.data)", self.first)]
        return [m["value"] for m in msgs if m["type"] == "volume"]

    def end(self):
        self.pg.evaluate("()=>cast.framework.CastContext.getInstance().endCurrentSession(true)")
        self.pg.wait_for_timeout(300)
        self.rx.context.close()


with sync_playwright() as p:
    b = p.chromium.launch()

    def tv():
        rx = b.new_context(viewport={"width": 1920, "height": 1080}).new_page()
        route(rx)
        rx.goto(base + "/receiver.html?debug=1")
        check("tv: a cam is playing", wait_until(rx, "()=>__receiver.state.camId && __yt.cam() && __yt.cam().state===1"))
        rx.evaluate(MOCK_CTX)
        return rx

    def play(pg):
        pg.click("#start-btn")
        wait_until(pg, "()=>__yt.music() && __yt.music().getVolume()===__windowSeat.state.volume")

    def phone(saved=None):
        pg = b.new_context(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True).new_page()
        route(pg)
        pg.goto(base + "/index.html")
        if saved:
            pg.evaluate("(o)=>{for (const [k, v] of Object.entries(o)) localStorage.setItem('windowSeat.' + k, v)}", saved)
            pg.reload()
        pg.wait_for_timeout(800)
        play(pg)
        return pg

    tv_vol = lambda rx: rx.evaluate("()=>__receiver.state.volume")
    remote_ui = lambda pg: pg.input_value("#remote-volume")
    local_vol = lambda pg: pg.evaluate("()=>[__windowSeat.state.volume, localStorage.getItem('windowSeat.volume')]")
    saved_tv = lambda pg: pg.evaluate("()=>localStorage.getItem('windowSeat.tvVolume')")
    music_vol = lambda pg: pg.evaluate("()=>__yt.music().getVolume()")

    # ------------------------------------------------------------ defaults, then a fresh cast
    pg, rx = phone(), tv()
    check(f"phone: local music plays at 60 ({music_vol(pg)})", music_vol(pg) == 60 and local_vol(pg) == [60, None])
    check(f"phone: the local slider shows 60 ({pg.input_value('#music-volume')})", pg.input_value("#music-volume") == "60")
    check(f"tv: the receiver's own default is 25 ({tv_vol(rx)})", tv_vol(rx) == 25)
    c = Cast(pg, rx)
    check(f"fresh cast: the remote shows 25 before the TV replies ({remote_ui(pg)})", remote_ui(pg) == "25")
    c.pump()
    check(f"fresh cast: the handshake pushes volume 25 once ({c.volumes()})", c.volumes() == [25])
    check(f"fresh cast: the TV stays at 25 ({tv_vol(rx)})", tv_vol(rx) == 25)
    check("fresh cast: the TV's music player reaches 25", wait_until(rx, "()=>__yt.music() && __yt.music().getVolume()===25", 15000))
    check(f"fresh cast: the remote shows 25 ({remote_ui(pg)})", remote_ui(pg) == "25")
    pg.click("#remote [data-action=open-music]")
    pg.wait_for_timeout(300)
    check("fresh cast: the Mix sheet shows 25", pg.input_value("#mix-volume") == "25" and pg.text_content("#mix-volume-out") == "25")
    check(f"fresh cast: nothing saved for either volume ({local_vol(pg)}, {saved_tv(pg)})", local_vol(pg) == [60, None] and saved_tv(pg) is None)

    # ------------------------------------------------------------ every way to change the TV volume while casting
    def changed(name, want):
        c.pump(400)
        check(f"casting, {name}: TV, remote and saved TV volume {want} ({tv_vol(rx)}, {remote_ui(pg)}, {saved_tv(pg)})",
              tv_vol(rx) == want and remote_ui(pg) == str(want) and saved_tv(pg) == str(want))
        check(f"casting, {name}: the phone's local volume is untouched ({local_vol(pg)})", local_vol(pg) == [60, None])

    pg.evaluate(SLIDE, ["#mix-volume", 55])
    changed("Mix sheet slider", 55)
    pg.click("#panel-music [data-action=close-panel]")
    pg.wait_for_timeout(300)
    for name, want in (("vol-up", 65), ("vol-down", 55)):
        pg.evaluate("(n)=>import('./js/cast.js').then(m=>m.remoteCmd(n))", name)
        changed(name, want)
    pg.focus("#remote-volume")
    pg.keyboard.press("ArrowRight")
    changed("arrow key on the remote slider", 60)
    pg.evaluate(SLIDE, ["#remote-volume", 40])
    changed("remote slider", 40)

    # ------------------------------------------------------------ the next fresh casts: same page, then after a reload
    c.end()
    check("cast ended: local music is back at 60", wait_until(pg, "()=>__yt.music() && __yt.music().getVolume()===60"))
    rx = tv()
    c = Cast(pg, rx)
    c.pump()
    check(f"next cast: the TV starts at 40, the remote shows 40 ({c.volumes()}, {tv_vol(rx)}, {remote_ui(pg)})",
          c.volumes() == [40] and tv_vol(rx) == 40 and remote_ui(pg) == "40")
    c.end()
    pg.reload()
    pg.wait_for_timeout(800)
    play(pg)
    check(f"after a reload: local music still plays at 60 ({music_vol(pg)})", music_vol(pg) == 60)
    rx = tv()
    c = Cast(pg, rx)
    c.pump()
    check(f"cast after a reload: the TV starts at 40 ({c.volumes()}, {tv_vol(rx)}, {remote_ui(pg)})",
          c.volumes() == [40] and tv_vol(rx) == 40 and remote_ui(pg) == "40")
    c.end()
    pg.context.close()

    # ------------------------------------------------------------ local changes never reach the TV volume
    pg = phone({"volume": "70"})
    check(f"a saved local volume keeps working ({music_vol(pg)}, {local_vol(pg)})", music_vol(pg) == 70 and local_vol(pg) == [70, "70"])
    pg.evaluate(SLIDE, ["#music-volume", 80])
    pg.wait_for_timeout(200)
    check(f"local slider to 80: played and saved locally, no TV volume saved ({local_vol(pg)}, {saved_tv(pg)})",
          music_vol(pg) == 80 and local_vol(pg) == [80, "80"] and saved_tv(pg) is None)
    rx = tv()
    c = Cast(pg, rx)
    c.pump()
    check(f"local 80: the TV still starts at 25 ({c.volumes()}, {tv_vol(rx)}, {remote_ui(pg)})",
          c.volumes() == [25] and tv_vol(rx) == 25 and remote_ui(pg) == "25")
    c.end()

    # ------------------------------------------------------------ joining a running TV: its volume is shown, not saved
    rx = tv()
    rx.evaluate("()=>__receiver.send({type:'volume', value:15}, 'other')")
    c = Cast(pg, rx)
    c.pump()
    check(f"join: no volume pushed, the remote shows the TV's 15 ({c.volumes()}, {tv_vol(rx)}, {remote_ui(pg)})",
          c.volumes() == [] and tv_vol(rx) == 15 and remote_ui(pg) == "15")
    check(f"join: neither saved volume changes ({local_vol(pg)}, {saved_tv(pg)})", local_vol(pg) == [80, "80"] and saved_tv(pg) is None)
    c.end()
    b.close()

print(logs)
print("FAILED:" if fails else "ALL PASS", fails)
sys.exit(1 if fails or logs else 0)
