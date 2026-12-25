"""WS-16: the TV's own remote on the receiver (build 2026-12-24.59).
a) Bar closed: Right/Left change the cam, OK and the media keys play and pause, each one broadcast to the phone.
b) Up opens the playback bar on Play/Pause, Left/Right move, OK presses, Down and the Back keys close it (Back is
   prevented, so the app stays), it closes by itself; Back with nothing on screen is left to the TV.
c) Down brings the info card back with the cam and the mix; Down again (BL-39: also a bounced one) keeps it up and
   restarts its 7 seconds; Back hides it; it hides by itself; paused and muted music is said plainly.
d) The first-cast picker: remote keys are ignored and logged, a bar already open closes under it, keys work again after it.
e) One press seen by the document and the Cast touch layer acts once; a held key acts once.
f) A YouTube iframe that takes the focus gives it back, and nothing else has its focus taken; every key shows on the
   Debug strip.
g) The info card names the cam on screen, never one still opening, and leaves with a cam that failed.
h) The music line says Opening until the mix is confirmed, and Music unavailable when every mix failed.
Fake YouTube, receiver.html?debug=1 with a mocked Cast context. Screenshots go to $WS_SHOTS_DIR when set.
Usage: test_tv_remote_controls.py BASE_URL"""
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
FAKE_YT = read("fake_youtube.js")
CSV = {"Cams": read("fixture_cams.csv"), "Mixes": read("fixture_mixes.csv"), "Library": read("fixture_library.csv")}
SHOTS = os.environ.get("WS_SHOTS_DIR", "")
fails, errs = [], []
MOCK_CTX = """()=>{window.__ctx={sent:[],stops:0,sendCustomMessage(ns,id,data){this.sent.push(JSON.parse(data));},stop(){this.stops++;}};
  __receiver.useContext(window.__ctx);}"""
# A keydown the way a TV sends it (Playwright has no BrowserBack or media keys). Returns whether it was prevented.
FIRE = """([type,o])=>{const e=new KeyboardEvent(type,Object.assign({bubbles:true,composed:true,cancelable:true},o));
  document.body.dispatchEvent(e); return e.defaultPrevented;}"""
# Added after the fake player: window.__hold (video ids that only buffer), window.__failMusic (every mix errors).
HOLD_JS = """
;(()=>{ const P=YT.Player.prototype, load=P.loadVideoById; window.__hold=window.__hold||[];
  P.loadVideoById=function(arg){
    const id=typeof arg==='object'&&arg?arg.videoId:arg, bad=this.kind==='music'&&window.__failMusic;
    if(!bad&&!window.__hold.includes(id)&&!window.__hold.includes('*'+this.kind)) return load.apply(this,arguments);
    this._rec('loadVideoById',arguments); this.vid=id; this._set(3);
    if(bad) setTimeout(()=>!this.destroyed&&this.vid===id&&this.opts.events.onError({data:150,target:this}),20); }; })();"""
# The Cast framework's touch layer, in an open shadow root as on the device; there before the receiver script runs.
TOUCH = """document.addEventListener('readystatechange',()=>{ if(document.readyState!=='interactive') return;
  const t=document.createElement('touch-controls'); t.attachShadow({mode:'open'}).innerHTML='<div class="touch-layer" tabindex="0"></div>';
  document.body.append(t); });"""


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if (extra and not cond) else ""), flush=True)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=8000, arg=None):
    end = time.time() + ms / 1000
    while time.time() < end:
        if pg.evaluate(js, arg):
            return True
        pg.wait_for_timeout(50)
    return False


def sheet(route):
    tab = parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0]
    route.fulfill(status=200, content_type="text/csv", body=CSV.get(tab, ""))


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    def receiver(init=None, playing=True):
        ctx = b.new_context(viewport={"width": 1920, "height": 1080})
        if init:
            ctx.add_init_script(init)
        ctx.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT + HOLD_JS))
        if not SHOTS:
            ctx.route("https://fonts.googleapis.com/**", lambda r: r.abort())
        ctx.route("**/gviz/tq*", sheet)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "/receiver.html?debug=1")
        ready = "()=>__receiver.state.list.source==='sheet'" + (" && __receiver.state.camId && __receiver.state.playingMixId" if playing else " && __yt.cam()?.state===3")
        check("setup: the receiver is up", wait_until(pg, ready, 12000))
        pg.evaluate(MOCK_CTX)
        return pg

    state = lambda pg: pg.evaluate("()=>__receiver.state")
    remote = lambda pg: pg.evaluate("()=>__receiverDebug.remote")
    last_sent = lambda pg: pg.evaluate("()=>__ctx.sent.filter(m=>m.type==='state').pop() || {}")
    fire = lambda pg, key, **kw: pg.evaluate(FIRE, [kw.pop("type", "keydown"), {"key": key, "code": key, **kw}])
    count = lambda pg, kind: pg.evaluate("(k)=>__receiver.log.filter(l=>l.type==='command' && l.detail.type===k).length", kind)
    last_key = lambda pg: pg.evaluate("()=>__receiverDebug.dbg.lastKey")
    music = lambda pg: pg.text_content("#cap-music")

    def settle(pg, old, what):
        """The cam on screen really changed from old (read before the key was pressed)."""
        check(f"{what}: the cam changed", bool(old) and wait_until(pg, "(o)=>!!__receiver.state.camId && __receiver.state.camId!==o", 6000, old), f"still {old}")

    def shot(pg, name):
        """A stand-in picture for the cam (the fake player draws nothing), without the Debug strip."""
        if not SHOTS:
            return
        os.makedirs(SHOTS, exist_ok=True)
        pg.evaluate("()=>{document.getElementById('cam').style.background='center/cover url(icons/windows/live.jpg)'; document.getElementById('debug-strip').style.visibility='hidden';}")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=os.path.join(SHOTS, name + ".png"))
        pg.evaluate("()=>{document.getElementById('cam').style.background=''; document.getElementById('debug-strip').style.visibility='';}")

    # ---------------------------------------------------------------- a) direct shortcuts
    pg = receiver()
    order = pg.evaluate("async()=>(await import('./js/data.js')).CAMS.filter(c=>c.default&&c.castable!==false).map(c=>c.id)")
    pg.evaluate("()=>__receiver.send({type:'cams',ids:null,skipSleeping:false,onlyDaytime:false,silent:true})")  # list order, any hour
    c0 = state(pg)["camId"]
    pg.keyboard.press("ArrowRight")
    check("a: Right shows the brief feedback", pg.text_content("#cmd-toast") == "Next cam")
    settle(pg, c0, "a: Right")
    c1 = state(pg)["camId"]
    check("a: Right goes to the next cam", c1 == order[(order.index(c0) + 1) % len(order)], f"{c0} -> {c1}")
    check("a: the phone hears the new cam", last_sent(pg).get("camId") == c1)
    pg.keyboard.press("ArrowLeft")
    settle(pg, c1, "a: Left")
    check("a: Left goes back to the previous cam", state(pg)["camId"] == c0 and last_sent(pg).get("camId") == c0)
    pg.keyboard.press("Enter")
    check("a: OK pauses", state(pg)["paused"] is True and pg.is_visible("#paused-pill"))
    check("a: the phone hears the pause", last_sent(pg).get("paused") is True)
    pg.keyboard.press("Enter")
    check("a: OK resumes", state(pg)["paused"] is False and last_sent(pg).get("paused") is False)
    check("a: the shortcuts never open the bar", remote(pg)["bar"] is False)
    n = count(pg, "pause")
    fire(pg, "MediaPlay")
    check("a: MediaPlay while playing does nothing", state(pg)["paused"] is False and count(pg, "pause") == n and "already playing" in last_key(pg), last_key(pg))
    fire(pg, "MediaPause")
    check("a: MediaPause pauses", state(pg)["paused"] is True and last_sent(pg).get("paused") is True)
    n = count(pg, "pause")
    fire(pg, "MediaPause")
    check("a: MediaPause while paused does nothing", state(pg)["paused"] is True and count(pg, "pause") == n)
    fire(pg, "MediaPlayPause")
    check("a: MediaPlayPause toggles", state(pg)["paused"] is False)
    fire(pg, "MediaTrackNext")
    settle(pg, c0, "a: MediaTrackNext")
    check("a: MediaTrackNext is the next cam", state(pg)["camId"] == c1)
    fire(pg, "MediaTrackPrevious")
    settle(pg, c1, "a: MediaTrackPrevious")
    check("a: MediaTrackPrevious is the previous cam", state(pg)["camId"] == c0)
    pg.evaluate("()=>{const e=new KeyboardEvent('keydown',{key:'Unidentified',keyCode:179,bubbles:true,cancelable:true}); document.body.dispatchEvent(e);}")
    check("a: a key known only by its keyCode works", state(pg)["paused"] is True)
    pg.keyboard.press("Enter")

    # ---------------------------------------------------------------- b) the playback bar
    pg.keyboard.press("ArrowUp")
    r = remote(pg)
    check("b: Up opens the bar on Play/Pause", r["bar"] and r["focus"] == "toggle", str(r))
    pg.wait_for_timeout(500)
    check("b: the bar is on screen", pg.is_visible("#tv-bar") and pg.inner_text("#tv-bar .tvb-btn.on").strip() == "Pause")
    box = pg.evaluate("()=>{const q=(s)=>document.querySelector(s).getBoundingClientRect(), a=q('#tv-bar'), c=q('#caption'), d=q('#debug-strip'); return {l:a.left,t:a.top,r:a.right,b:a.bottom,cap:c.bottom,strip:d.left}}")
    check("b: inside the safe area, under the lower third, clear of the Debug strip", box["l"] >= 95 and box["b"] <= 1027 and box["cap"] < box["t"] and box["r"] < box["strip"], str(box))
    shot(pg, "tv-remote-bar")
    pg.keyboard.press("ArrowRight")
    check("b: Right moves to Next without changing the cam", remote(pg)["focus"] == "next" and state(pg)["camId"] == c0)
    pg.keyboard.press("ArrowRight")
    check("b: the focus stops at the end", remote(pg)["focus"] == "next")
    pg.keyboard.press("Enter")
    settle(pg, c0, "b: OK on Next")
    check("b: OK on Next changes the cam and keeps the bar", state(pg)["camId"] == c1 and last_sent(pg).get("camId") == c1 and remote(pg)["bar"])
    pg.keyboard.press("ArrowLeft")
    pg.keyboard.press("ArrowLeft")
    check("b: Left moves to Previous", remote(pg)["focus"] == "prev")
    pg.keyboard.press("Enter")
    settle(pg, c1, "b: OK on Previous")
    check("b: OK on Previous goes back", state(pg)["camId"] == c0 and last_sent(pg).get("camId") == c0)
    pg.keyboard.press("ArrowRight")
    pg.keyboard.press("Enter")
    check("b: OK on Pause pauses and the control reads Play", state(pg)["paused"] and last_sent(pg).get("paused") is True and pg.text_content("#tvb-toggle") == "Play")
    pg.evaluate("()=>__receiver.send({type:'pause',value:false})")
    check("b: a resume from the phone turns it back to Pause", pg.text_content("#tvb-toggle") == "Pause")
    check("b: Down closes the bar", fire(pg, "ArrowDown") and not remote(pg)["bar"])
    check("b: hidden after the fade", wait_until(pg, "()=>getComputedStyle(document.getElementById('tv-bar')).visibility==='hidden'", 1500))
    for key in ("Escape", "BrowserBack", "GoBack", "Backspace"):
        fire(pg, "ArrowUp")
        opened = remote(pg)["bar"]
        prevented = fire(pg, key)
        check(f"b: {key} closes the bar and is prevented", opened and prevented and not remote(pg)["bar"])
        check(f"b: a held {key} does not leave the app", fire(pg, key, repeat=True))
        for other in ("MediaPlay", "ColorF0Red"):
            fire(pg, other)
            check(f"b: a held {key} does not leave the app after {other} in between", fire(pg, key, repeat=True) and fire(pg, key, repeat=True))
        fire(pg, "MediaPlay", type="keyup")
        check(f"b: another key's release does not end the held {key}", fire(pg, key, repeat=True))
        fire(pg, key, type="keyup")
        check(f"b: {key} is the TV's again once released", fire(pg, key, repeat=True) is False)
    fire(pg, "ArrowUp")
    fire(pg, "BrowserBack")
    pg.evaluate("()=>window.dispatchEvent(new Event('blur'))")
    check("b: losing the window's focus forgets the held keys", fire(pg, "BrowserBack", repeat=True) is False)
    check("b: the receiver was never stopped", pg.evaluate("()=>__ctx.stops") == 0)
    pg.keyboard.press("ArrowUp")
    pg.wait_for_timeout(5000)
    pg.keyboard.press("ArrowLeft")
    pg.wait_for_timeout(4000)
    check("b: a key restarts the auto-hide", remote(pg)["bar"])
    check("b: the bar closes by itself about 7s after the last key", wait_until(pg, "()=>!__receiverDebug.remote.bar", 4500))
    pg.keyboard.press("ArrowUp")
    check("b: reopened on Play/Pause again", remote(pg)["focus"] == "toggle")
    pg.keyboard.press("ArrowDown")

    # The lower third stays above the bar until the bar has faded out, then comes down.
    GAP = """(reduced)=>new Promise(done=>{ const q=(s)=>document.querySelector(s), out=[], t0=performance.now();
      document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}));
      const step=()=>{ const bar=q('#tv-bar'), c=getComputedStyle(bar), seen=c.visibility!=='hidden' && Number(c.opacity)>0;
        out.push({seen, clear:q('#caption').getBoundingClientRect().bottom<=bar.getBoundingClientRect().top+1});
        if (performance.now()-t0<900) requestAnimationFrame(step);
        else done({frames:out.filter(o=>o.seen).length, under:out.filter(o=>o.seen&&!o.clear).length, down:!document.documentElement.classList.contains('tvb-open')}); };
      step(); })"""
    for motion in ("no-preference", "reduce"):
        pg.emulate_media(reduced_motion=motion)
        pg.keyboard.press("ArrowUp")
        pg.wait_for_timeout(500)
        gap = pg.evaluate(GAP)
        check(f"b: the lower third is never under the fading bar ({motion})", gap["frames"] > 2 and gap["under"] == 0 and gap["down"], str(gap))
    pg.emulate_media(reduced_motion="no-preference")

    # ---------------------------------------------------------------- c) the info card
    pg.evaluate("()=>__receiver.send({type:'pin',value:true,silent:true})")  # no rotation while the card is timed
    check("c: the first lower third fades", wait_until(pg, "()=>!__receiverDebug.remote.card", 12000))
    check("c: Back with nothing on screen is left to the TV", fire(pg, "BrowserBack") is False and "left to the TV" in last_key(pg), last_key(pg))
    st = state(pg)
    t0 = time.time()
    pg.keyboard.press("ArrowDown")
    cap = pg.inner_text("#caption")
    check("c: Down shows the card", remote(pg)["card"] and not remote(pg)["bar"])
    check("c: with the cam", st["camTitle"] and st["camTitle"] in cap and pg.text_content("#cap-meta").strip() != "", cap)
    check("c: with the mix", st["mixTitle"] and pg.text_content("#cap-music") == f"Now playing: {st['mixTitle']}", cap)
    shot(pg, "tv-remote-card")
    pg.wait_for_timeout(max(0, int((t0 + 6 - time.time()) * 1000)))
    check("c: still up after 6s", remote(pg)["card"])
    check("c: it hides by itself about 7s after it opened", wait_until(pg, "()=>!__receiverDebug.remote.card", 2500))
    # BL-39: Down opens the card or keeps it up, never closes it.
    t0 = time.time()
    pg.keyboard.press("ArrowDown")
    check("c: Down opens it again", remote(pg)["card"])
    pg.keyboard.press("ArrowDown")
    check("c: a second Down right away keeps it up", remote(pg)["card"] and "card shown" in last_key(pg), last_key(pg))
    pg.wait_for_timeout(max(0, int((t0 + 3 - time.time()) * 1000)))
    t1 = time.time()
    pg.keyboard.press("ArrowDown")
    check("c: a Down 3s later keeps it up", remote(pg)["card"])
    pg.wait_for_timeout(max(0, int((t1 + 6 - time.time()) * 1000)))
    check("c: that Down restarted the auto-hide: still up 9s after the first", remote(pg)["card"] and time.time() - t0 > 8)
    gone = wait_until(pg, "()=>!__receiverDebug.remote.card", 2500)
    check("c: it hides by itself about 7s after the last Down", gone and 6.5 < time.time() - t1 < 8.5, f"{time.time() - t1:.1f}s")
    # One press that bounces: two separate events on the same listener, too far apart for the duplicate filter (60 ms).
    shown = "()=>__receiver.log.filter(l=>l.detail?.did==='card shown').length"
    had, at = pg.evaluate(shown), time.time()
    fire(pg, "ArrowDown")
    pg.wait_for_timeout(80)
    fire(pg, "ArrowDown")
    gap = (time.time() - at) * 1000
    pg.wait_for_timeout(500)
    check("c: a bounced Down leaves the card up", gap > 60 and pg.evaluate(shown) == had + 2 and remote(pg)["card"], f"gap {gap:.0f} ms, {last_key(pg)}")
    for back in ("BrowserBack", "Escape"):
        pg.keyboard.press("ArrowDown")
        check(f"c: {back} hides it at once and is prevented", remote(pg)["card"] and fire(pg, back) and not remote(pg)["card"])
        fire(pg, back, type="keyup")
    pg.keyboard.press("ArrowDown")
    pg.keyboard.press("ArrowUp")
    opened = remote(pg)["bar"]
    pg.keyboard.press("ArrowDown")
    check("c: Down with the playback bar open closes the bar, and the card stays", opened and not remote(pg)["bar"] and remote(pg)["card"], last_key(pg))
    pg.keyboard.press("ArrowDown")
    pg.keyboard.press("Enter")
    check("c: OK still pauses with the card up, and the card says so", state(pg)["paused"] and remote(pg)["card"] and pg.text_content("#cap-music") == f"Music paused: {st['mixTitle']}", pg.text_content("#cap-music"))
    pg.keyboard.press("Enter")
    check("c: playing again", pg.text_content("#cap-music") == f"Now playing: {st['mixTitle']}")
    pg.evaluate("()=>__receiver.send({type:'mute',value:true})")
    check("c: muted music is said plainly", pg.text_content("#cap-music") == f"Music muted: {st['mixTitle']}")
    pg.evaluate("()=>__receiver.send({type:'mute',value:false})")
    pg.keyboard.press("ArrowRight")
    settle(pg, st["camId"], "c: Right with the card up")
    pg.context.close()

    # ---------------------------------------------------------------- d) the first-cast picker
    pk = receiver()
    pk.keyboard.press("ArrowUp")
    pk.evaluate("()=>__receiver.send({type:'modes',video:'train',music:'anime-lofi',silent:true,pickOnTv:true})")
    check("d: the picker closes a bar that was open", pk.evaluate("()=>__receiverDebug.picker.open") and not remote(pk)["bar"])
    before, n = state(pk), pk.evaluate("()=>__receiver.log.filter(l=>l.type==='command').length")
    for key in ("ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Enter", "MediaPlayPause", "MediaTrackNext"):
        fire(pk, key)
        check(f"d: {key} is ignored and logged", "picker open" in last_key(pk) and key in last_key(pk), last_key(pk))
    after = state(pk)
    check("d: the picker stays, with no bar and no command", after["tvPicker"] and not remote(pk)["bar"] and not after["paused"]
          and pk.evaluate("()=>__receiver.log.filter(l=>l.type==='command').length") == n and before["videoMode"] == after["videoMode"])
    check("d: its countdown still ends it", wait_until(pk, "()=>__receiverDebug.picker.closedBy==='timeout'", 6500))
    pk.keyboard.press("ArrowUp")
    check("d: the remote works after the picker", remote(pk)["bar"])
    pk.context.close()

    # ---------------------------------------------------------------- e) one press, two listeners
    tl = receiver(TOUCH)
    check("e: the touch layer is being listened to", tl.evaluate("()=>__receiverDebug.events.some(e=>e.text==='touch layer: keys on')"))
    LAYER = "document.querySelector('touch-controls').shadowRoot.querySelector('.touch-layer')"
    EV = "new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true,cancelable:true,composed:%s})"
    for label, js in (
        ("one event through both listeners", f"{LAYER}.dispatchEvent({EV % 'true'})"),
        ("an event only the layer sees", f"{LAYER}.dispatchEvent({EV % 'false'})"),
        ("a separate event to each", f"document.dispatchEvent({EV % 'true'}); {LAYER}.dispatchEvent({EV % 'false'})"),
        ("a separate event to each, the layer's also bubbling", f"document.dispatchEvent({EV % 'true'}); {LAYER}.dispatchEvent({EV % 'true'})"),
        ("the layer first", f"{LAYER}.dispatchEvent({EV % 'true'}); document.dispatchEvent({EV % 'true'})"),
    ):
        n, was = count(tl, "pause"), state(tl)["paused"]
        tl.evaluate("()=>{" + js + "}")
        check(f"e: {label}: acts once", count(tl, "pause") == n + 1 and state(tl)["paused"] is not was, str(count(tl, "pause") - n))
        tl.wait_for_timeout(120)
    n = count(tl, "pause")
    fire(tl, "Enter")
    fire(tl, "Enter")
    check("e: two quick presses are two presses", count(tl, "pause") == n + 2)
    n, old = count(tl, "next"), state(tl)["camId"]
    fire(tl, "ArrowRight")
    for _ in range(4):
        fire(tl, "ArrowRight", repeat=True)
    check("e: a held key acts once", count(tl, "next") == n + 1 and "held" in last_key(tl), last_key(tl))

    # ---------------------------------------------------------------- f) focus and the Debug strip
    settle(tl, old, "e: the held Right")
    # The framework replaces its layer: the new one is found by the slow check, or at once by the next key.
    SWAP = "()=>{document.querySelector('touch-controls').shadowRoot.innerHTML='<div class=\"touch-layer\" tabindex=\"0\"></div>';}"
    ONLY_LAYER = "()=>{" + f"{LAYER}.dispatchEvent({EV % 'false'})" + "}"
    layers = "()=>__receiverDebug.events.filter(e=>e.text==='touch layer: keys on').reduce((n,e)=>n+(e.n||1),0)"
    had = tl.evaluate(layers)
    tl.evaluate(SWAP)
    check("e: a replaced touch layer is found by itself", wait_until(tl, f"(n)=>({layers})()>n", 4000, had))
    n = count(tl, "pause")
    tl.evaluate(ONLY_LAYER)
    check("e: and its keys work, once per press", count(tl, "pause") == n + 1, str(count(tl, "pause") - n))
    tl.evaluate(SWAP)
    fire(tl, "ColorF0Red")
    n = count(tl, "pause")
    tl.evaluate(ONLY_LAYER)
    check("e: a key finds a replaced layer at once", count(tl, "pause") == n + 1, str(count(tl, "pause") - n))
    had = tl.evaluate(layers)
    tl.wait_for_timeout(4500)
    check("e: the same layer is not bound again", tl.evaluate(layers) == had)

    tl.evaluate("""()=>{for (const id of ['cam','music-frame']) { const f=document.createElement('iframe'); f.srcdoc='<button>x</button>'; document.getElementById(id).append(f); }}""")
    tl.wait_for_timeout(300)
    tl.evaluate("()=>document.querySelector('#cam iframe').focus()")
    check("f: a focused iframe gives the focus back", wait_until(tl, "()=>document.activeElement.tagName!=='IFRAME'", 1500))
    old = state(tl)["camId"]
    tl.evaluate("()=>{window.__focus=0; const f=window.focus.bind(window); window.focus=()=>{window.__focus++; f();};}")
    tl.evaluate("()=>__receiver.send({type:'next'})")
    settle(tl, old, "f: next")
    check("f: the iframes are out of the tab order after a cam change", tl.evaluate("()=>[...document.querySelectorAll('#cam iframe,#music iframe')].every(f=>f.tabIndex===-1)"))
    check("f: a cam change takes no focus when no player has it", tl.evaluate("()=>window.__focus") == 0)
    tl.evaluate("()=>document.querySelector('#cam iframe').focus()")
    check("f: a player that has it gives it back", wait_until(tl, "()=>window.__focus>0 && document.activeElement.tagName!=='IFRAME'", 1500))
    check("f: no pointer events on the player wrappers", tl.evaluate("()=>['cam','music'].every(i=>getComputedStyle(document.getElementById(i)).pointerEvents==='none')"))
    tl.keyboard.press("ArrowUp")
    check("f: a real key press reaches the page", remote(tl)["bar"])
    check("f: the strip shows the key and what it did", "key ArrowUp/ArrowUp/38: bar opened" in tl.text_content("#debug-strip"), tl.text_content("#debug-strip"))
    check("f: an unknown key is logged, not prevented", fire(tl, "ColorF0Red") is False and "ColorF0Red" in last_key(tl) and "not mapped" in last_key(tl))

    tl.context.close()

    # ---------------------------------------------------------------- g) the card names the cam on screen
    ld = receiver("window.__hold=['*cam'];", playing=False)
    ld.keyboard.press("ArrowDown")
    check("g: no card before the first cam", not remote(ld)["card"] and "no cam on screen" in last_key(ld), last_key(ld))
    ld.evaluate("()=>{window.__hold=[]; __receiver.send({type:'cams',ids:null,skipSleeping:false,onlyDaytime:false,silent:true}); __receiver.send({type:'next'});}")
    check("g: the first cam is on", wait_until(ld, "()=>!!__receiver.state.camId", 6000))
    fire(ld, "BrowserBack")
    check("g: Back hides the automatic lower third", not remote(ld)["card"], last_key(ld))
    a = state(ld)
    slow, other = [c for c in order if c != a["camId"]][:2]
    title = lambda cid: ld.evaluate("async(i)=>(await import('./js/data.js')).CAMS.find(c=>c.id===i).title", cid)
    slow_title, other_title = title(slow), title(other)
    ld.evaluate("(i)=>{window.__hold=[i]; __receiver.send({type:'cam',id:i});}", slow)
    ld.keyboard.press("ArrowDown")
    check("g: while a cam opens the card names the one on screen", remote(ld)["card"] and ld.text_content("#cap-title") == a["camTitle"] != slow_title, ld.text_content("#cap-title"))
    check("g: the Loading card comes up", wait_until(ld, "()=>!document.getElementById('loading').hidden", 6000))
    ld.keyboard.press("ArrowDown")
    check("g: no info card over the Loading card", not remote(ld)["card"])
    ld.evaluate("(i)=>__receiver.send({type:'cam',id:i})", other)  # superseded
    settle(ld, a["camId"], "g: another cam instead")
    check("g: the card names the cam that came on", state(ld)["camId"] == other and ld.text_content("#cap-title") == other_title)
    fire(ld, "BrowserBack")
    check("g: Back hides it", not remote(ld)["card"], last_key(ld))
    # It fails while the card is up: the next cam is held back so the unavailable message stays on screen.
    ld.evaluate("(i)=>{window.__hold=['*cam']; __receiver.send({type:'cam',id:i});}", slow)
    ld.keyboard.press("ArrowDown")
    check("g: the card is up again, on the committed cam", remote(ld)["card"] and ld.text_content("#cap-title") == other_title)
    check("g: the slow cam is loading", wait_until(ld, "(i)=>__yt.cam().vid===i", 2000, slow))
    ld.evaluate("()=>__yt.cam().opts.events.onError({data:150})")
    check("g: a failed cam takes the card away", ld.evaluate("()=>__receiverDebug.unavailable") and not remote(ld)["card"])
    ld.keyboard.press("ArrowDown")
    check("g: no card over the unavailable message", ld.evaluate("()=>__receiverDebug.unavailable") and not remote(ld)["card"])
    ld.evaluate("(i)=>{window.__hold=[]; __receiver.send({type:'cam',id:i});}", a["camId"])
    settle(ld, other, "g: after the failure")
    check("g: the lower third is right again", remote(ld)["card"] and ld.text_content("#cap-title") == a["camTitle"])

    # ---------------------------------------------------------------- h) the music line follows real playback
    said = lambda want: wait_until(ld, "(w)=>document.getElementById('cap-music').textContent===w", 3000, want)
    check("h: a confirmed mix is now playing", said(f"Now playing: {state(ld)['mixTitle']}"), music(ld))
    ld.evaluate("()=>{window.__hold=['*music']; __receiver.send({type:'nextMix'});}")
    mix = state(ld)["mixTitle"]
    check("h: a mix still loading is opening", music(ld) == f"Opening: {mix}", music(ld))
    ld.wait_for_timeout(500)
    check("h: and stays so until it plays", music(ld) == f"Opening: {mix}", music(ld))
    ld.evaluate("()=>__yt.music()._set(1)")
    check("h: the line follows when it plays", said(f"Now playing: {mix}"), music(ld))
    ld.evaluate("()=>{window.__hold=[]; window.__failMusic=true; __receiver.send({type:'nextMix'});}")
    check("h: every mix failed: Music unavailable", said("Music unavailable"), music(ld))
    ld.keyboard.press("Enter")
    check("h: paused still says paused", music(ld).startswith("Music paused: "), music(ld))
    ld.keyboard.press("Enter")
    ld.evaluate("()=>{window.__failMusic=false; __receiver.send({type:'nextMix'});}")
    check("h: a mix that plays again is now playing", said(f"Now playing: {state(ld)['mixTitle']}"), music(ld))
    # A web-only cam takes the music player away and brings a fresh one back: the same mix, silent in between.
    ld.evaluate("async(i)=>{const d=await import('./js/data.js'); d.CAMS.find(c=>c.id===i).webOnly=true; __receiver.send({type:'cam',id:i});}", other)
    mix = state(ld)["mixTitle"]
    check("h: the music is rebuilt for a web-only cam", wait_until(ld, "()=>!__yt.music()", 5000))
    check("h: silent during the rebuild is not now playing", music(ld) == f"Opening: {mix}", music(ld))
    check("h: now playing once the fresh player plays", wait_until(ld, "()=>__yt.music()?.state===1", 9000) and said(f"Now playing: {mix}"), music(ld))
    ld.context.close()

    check("no page errors", not errs, "; ".join(errs[:3]))
    b.close()

print(f"\n{len(fails)} failed")
sys.exit(1 if fails else 0)
