"""BL-31 "Include web-only cams" and BL-32 "Cam view" (build 2026-12-17.45). Docs: docs/design.md (Cast settings).
Phone (390x844, mock Cast sender): defaults, persistence, the Rotation settings rows, radio arrows, no overflow, the
"settings" command on change / new session / join, the phone's local player size under each view.
Receiver (production, fake YouTube): Whole picture is the default with no overscale, Fill screen is exactly the old 112%
crop (numbers compared with the old CSS), live from the phone, "settings" validation, and the rotation with web-only cams
off (ordered and next, manual pick honored, flip while playing, all-web-only pool, spacing rule with the toggle on).
Usage: test_cast_settings.py BASE_URL"""
import os
import sys
import time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts
from web_only_seed import seed  # noqa: E402

base = sys.argv[1].split("?")[0].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
FAKE_YT = open(os.path.join(HERE, "fake_youtube.js")).read()
MOCK = open(os.path.join(HERE, "mock_cast_sender.js")).read()
SHOTS = os.environ.get("SHOTS_DIR", "")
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


def route(pg):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    pg.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    pg.on("pageerror", lambda e: errs.append(str(e)))


def settings_sent(pg):
    import json
    out = []
    for m in pg.evaluate("()=>__mockCast.sent"):
        d = json.loads(m["data"]) if isinstance(m["data"], str) else m["data"]
        if d.get("type") == "settings":
            out.append(d)
    return out


def open_settings(pg):
    pg.click("#remote [data-action=open-cams]" if pg.is_visible("#remote") else "#bar [data-action=open-cams]")
    pg.wait_for_selector("#panel-cams:not([hidden])")
    pg.click('#panel-cams [data-action="open-settings"]')
    pg.wait_for_selector("#rotation-settings:not([hidden])")


def lsget(pg, key):
    return pg.evaluate("(k)=>localStorage.getItem('windowSeat.'+k)", key)


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    # ------------------------------------------------------------ phone
    def phone(init=None, w=390, h=844):
        ctx = b.new_context(viewport={"width": w, "height": h}, has_touch=True, is_mobile=True)
        if init:
            ctx.add_init_script(init)
        pg = ctx.new_page()
        route(pg)
        pg.goto(base + "/index.html")
        pg.wait_for_timeout(1500)
        return pg

    pg = phone()
    check("1: defaults on a fresh phone: web-only on, Whole picture", pg.evaluate("()=>[__windowSeat.state.includeWebOnly, __windowSeat.state.camView]") == [True, "whole"])
    check("1: nothing stored until the user chooses", lsget(pg, "includeWebOnly") is None and lsget(pg, "camView") is None)
    pg.click("#start-btn")
    wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1")
    open_settings(pg)
    pg.wait_for_timeout(500)  # the sheet slides up in 280ms
    check("1: the web-only switch shows on (aria-pressed true), title and caption in plain words",
          pg.get_attribute("#cams-web-only", "aria-pressed") == "true" and pg.text_content("#web-only-title") == "Include web-only cams"
          and "keep them out of the TV" in pg.text_content("#web-only-caption") and "\u2014" not in pg.text_content("#web-only-caption"))
    check("1: Cam view radiogroup: Whole picture checked", pg.get_attribute('#cams-view [aria-checked="true"]', "data-value") == "whole")
    check("1: Cam view is a labelled radiogroup with two radios",
          pg.get_attribute("#cams-view", "role") == "radiogroup" and pg.get_attribute("#cams-view", "aria-labelledby") == "view-label" and pg.locator('#cams-view [role="radio"]').count() == 2)
    check("4: the checked radio is the only tab stop", pg.evaluate("()=>[...document.querySelectorAll('#cams-view [role=radio]')].map(b=>b.tabIndex)") == [0, -1])
    # layout at 390x844: nothing overflows, labels fit
    lay = pg.evaluate("""()=>{const s=document.querySelector('#rotation-settings'); const r=s.getBoundingClientRect();
      const kids=[...s.querySelectorAll('.seg,.settings-row,.settings-row-title,.settings-row-caption,.settings-help,.settings-label,.switch')].map(e=>{const q=e.getBoundingClientRect();return [e.className, q.left, q.right, e.scrollWidth>e.clientWidth+1, e.id||e.className, e.scrollWidth, e.clientWidth]});
      return {sw:s.scrollWidth, cw:s.clientWidth, left:r.left, right:r.right, over:kids.filter(k=>k[1]<r.left-0.5||k[2]>r.right+0.5||k[3]).map(k=>k.slice(0,1).concat(k.slice(4)).join(' '))}}""")
    check("4: no horizontal overflow at 390x844", lay["sw"] <= lay["cw"] + 1 and not lay["over"], str(lay))
    seg = pg.evaluate("()=>[...document.querySelectorAll('#cams-view .seg')].map(e=>[e.scrollWidth<=e.clientWidth+1, e.getBoundingClientRect().height])")
    check("4: Whole picture / Fill screen labels fit their segments and are 48px tall", all(s[0] and s[1] >= 47 for s in seg), str(seg))
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "phone-settings-390x844-defaults.png"))
    # toggle off, persists
    pg.click("#cams-web-only")
    check("1: switch off: state, aria and storage", pg.evaluate("()=>__windowSeat.state.includeWebOnly") is False and pg.get_attribute("#cams-web-only", "aria-pressed") == "false" and lsget(pg, "includeWebOnly") == "false")
    # radio arrows
    pg.focus('#cams-view [data-value="whole"]')
    pg.keyboard.press("ArrowRight")
    check("4: ArrowRight moves to Fill screen and selects it",
          pg.get_attribute('#cams-view [aria-checked="true"]', "data-value") == "fill" and pg.evaluate("()=>document.activeElement.dataset.value") == "fill" and lsget(pg, "camView") == '"fill"')
    pg.keyboard.press("ArrowRight")
    check("4: arrows wrap (Fill -> Whole)", pg.get_attribute('#cams-view [aria-checked="true"]', "data-value") == "whole")
    pg.keyboard.press("ArrowLeft")
    check("4: ArrowLeft wraps back to Fill", pg.get_attribute('#cams-view [aria-checked="true"]', "data-value") == "fill")
    check("3: the html carries the view for the phone CSS", pg.evaluate("()=>document.documentElement.dataset.camView") == "fill")
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "phone-settings-390x844-off-fill.png"))
    pg.click('#cams-view [data-value="whole"]')
    check("1: not casting: nothing was sent to a TV", settings_sent(pg) == [])
    pg.context.close()

    # persistence across reload (OFF and Fill)
    pg = phone(init="localStorage.setItem('windowSeat.includeWebOnly','false');localStorage.setItem('windowSeat.camView','\"fill\"')")
    check("1/3: a reload keeps web-only OFF and Fill screen", pg.evaluate("()=>[__windowSeat.state.includeWebOnly, __windowSeat.state.camView, document.documentElement.dataset.camView]") == [False, "fill", "fill"])
    pg.context.close()
    pg = phone(init="localStorage.setItem('windowSeat.includeWebOnly','garbage');localStorage.setItem('windowSeat.camView','\"weird\"')")
    check("1/3: a damaged stored value falls back to the defaults (web-only on, Whole picture)", pg.evaluate("()=>[__windowSeat.state.includeWebOnly, __windowSeat.state.camView]") == [True, "whole"])
    pg.context.close()

    # local player size: Whole = fit (no overscale), Fill = cover (old)
    def cam_box(pg):
        return pg.evaluate("""()=>{const e=document.querySelector('#cam iframe, #cam .cam-player'); const q=e.getBoundingClientRect(); const cs=getComputedStyle(e);
          return {w:q.width,h:q.height,l:q.left,t:q.top,vars:[getComputedStyle(document.documentElement).getPropertyValue('--cw'),getComputedStyle(document.documentElement).getPropertyValue('--cs')]}}""")

    for view, init in (("whole", None), ("fill", "localStorage.setItem('windowSeat.camView','\"fill\"')")):
        pg = phone(init=init)
        pg.click("#start-btn")
        wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1")
        pg.wait_for_timeout(300)
        bx = cam_box(pg)
        if view == "whole":
            ok = abs(bx["w"] - 390) < 1.5 and abs(bx["h"] - 390 * 9 / 16) < 1.5 and bx["l"] >= -0.5 and abs(bx["t"] - (844 - 390 * 9 / 16) / 2) < 1.5
            check(f"3: phone Whole picture: 16:9 picture fits 390 wide, centered, black bars above and below ({bx['w']:.0f}x{bx['h']:.0f} at {bx['l']:.0f},{bx['t']:.0f})", ok)
        else:
            old_w = 844 * 16 / 9
            ok = abs(bx["w"] - old_w) < 2 and abs(bx["h"] - 844) < 2 and abs(bx["l"] - (390 - old_w) / 2) < 2
            check(f"3: phone Fill screen: the old cover ({bx['w']:.0f}x{bx['h']:.0f})", ok)
        if SHOTS:
            pg.screenshot(path=os.path.join(SHOTS, f"phone-local-player-390x844-{view}.png"))
        # switching live without a reload
        other = "fill" if view == "whole" else "whole"
        open_settings(pg)
        pg.click(f'#cams-view [data-value="{other}"]')
        pg.wait_for_timeout(200)
        bx2 = cam_box(pg)
        check(f"3: switching to {other} resizes the local player at once ({bx['w']:.0f} -> {bx2['w']:.0f})", abs(bx2["w"] - bx["w"]) > 50)
        pg.context.close()
    # Lite follows the same rule (cap 1280)
    pg = phone(init="localStorage.setItem('windowSeat.lite','true')")
    pg.click("#start-btn")
    wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1")
    bx = cam_box(pg)
    check(f"3: Lite mode + Whole picture still fits ({bx['w']:.0f}x{bx['h']:.0f})", abs(bx["w"] - 390) < 1.5)
    pg.context.close()
    # landscape phone: whole picture = full height fit
    pg = phone(w=844, h=390)
    pg.click("#start-btn")
    wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1")
    bx = cam_box(pg)
    check(f"3: landscape 844x390 Whole picture: height fits ({bx['w']:.0f}x{bx['h']:.0f})", abs(bx["h"] - 390) < 1.5 and abs(bx["w"] - 390 * 16 / 9) < 2)
    pg.context.close()

    # casting: the settings command
    init = "localStorage.setItem('windowSeat.includeWebOnly','false');localStorage.setItem('windowSeat.camView','\"fill\"')"
    pg = phone(init=init)
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(500)
    s = settings_sent(pg)
    check("2: a new session pushes the saved settings (OFF, fill)", len(s) >= 1 and s[-1]["includeWebOnly"] is False and s[-1]["camView"] == "fill" and s[-1].get("silent") is True, str(s))
    n0 = len(s)
    open_settings(pg)
    check("2: while casting the sheet still shows both rows", pg.is_visible("#cams-web-only") and pg.is_visible("#cams-view"))
    pg.click("#cams-web-only")
    pg.wait_for_timeout(200)
    s = settings_sent(pg)
    check("2: toggling web-only while casting sends settings (ON, fill)", len(s) == n0 + 1 and s[-1]["includeWebOnly"] is True and s[-1]["camView"] == "fill", str(s[n0:]))
    pg.click('#cams-view [data-value="whole"]')
    pg.wait_for_timeout(200)
    s = settings_sent(pg)
    check("3: changing Cam view while casting sends settings (ON, whole)", len(s) == n0 + 2 and s[-1]["camView"] == "whole" and s[-1]["includeWebOnly"] is True)
    pg.context.close()

    # join a running TV: the phone's saved value goes to the TV again, the TV's lists are not replaced
    pg = phone(init=init)
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:true,camId:'5B4LmH4JbnY',camTitle:'x',includeWebOnly:true,camView:'whole'})")
    pg.wait_for_timeout(500)
    s = settings_sent(pg)
    check("2: joining a running TV re-sends the phone's saved settings (the phone wins)", len(s) == 1 and s[0]["includeWebOnly"] is False and s[0]["camView"] == "fill", str(s))
    check("2: ... and the phone keeps its own values (the TV's state does not overwrite them)", pg.evaluate("()=>[__windowSeat.state.includeWebOnly, __windowSeat.state.camView]") == [False, "fill"])
    check("2: ... and sends no cams/config replacement on a join", not [m for m in pg.evaluate("()=>__mockCast.sent") if '"type":"cams"' in str(m["data"]) or '"type":"config"' in str(m["data"])])
    pg.context.close()

    # ------------------------------------------------------------ receiver
    def rx_page(web=None, w=1920, h=1080, start_pool=8, params=""):
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
        pg.route("**/gviz/tq*", lambda r: r.abort())
        pg.goto(base + "/css/receiver.css")
        ids = pg.evaluate("async(o)=>(await import(o+'/js/data.js')).CAMS.filter(c=>c.default).slice(0,%d).map(c=>c.id)" % start_pool, base)
        if isinstance(web, dict):  # {"regular": [indexes into ids]}: every cam is web-only except those
            keep = [ids[k] for k in web["regular"]]
            all_ids = pg.evaluate("async(o)=>(await import(o+'/js/data.js')).CAMS.map(c=>c.id)", base)
            web_ids = [i for i in all_ids if i not in keep]
        else:
            web_ids = [i for i, f in zip(ids, web) if f] if isinstance(web, list) else web or "none"
        seed(pg, base, web_ids)
        pg.goto(base + "/receiver.html?debug=1" + params)
        wait_until(pg, "()=>__receiver.state.camId && __yt.cam()", 10000)
        return pg, ids, set(web_ids) if isinstance(web_ids, list) else set()

    def send(pg, obj):
        pg.evaluate("(o)=>__receiver.send(JSON.stringify(o))", obj)

    def cam_id(pg):
        return pg.evaluate("()=>__receiver.state.camId")

    def goto_cam(pg, cid, ms=14000):
        send(pg, {"type": "cam", "id": cid})
        return wait_until(pg, "(c)=>__receiver.state.camId===c", ms, cid)

    def player_box(pg):
        return pg.evaluate("""()=>{const e=document.querySelector('#cam iframe, #cam-player'); const q=e.getBoundingClientRect(); const cs=getComputedStyle(e);
          return {w:q.width,h:q.height,l:q.left,t:q.top,transform:cs.transform,pe:cs.pointerEvents,cover:getComputedStyle(document.querySelector('#cam')).backgroundColor}}""")

    def scale1(tf):  # translate-only: a=d=1 (the centering translate(-50%, -50%) is not a scale)
        if tf == "none":
            return True
        v = [float(x) for x in tf[tf.index("(") + 1:-1].split(",")]
        return abs(v[0] - 1) < 1e-6 and abs(v[3] - 1) < 1e-6 and abs(v[1]) < 1e-6 and abs(v[2]) < 1e-6

    near = lambda a, b_, tol=1.5: abs(a - b_) <= tol

    # --- 3. receiver Cam view
    for (w, h) in ((1920, 1080), (1280, 720)):
        pg, ids, _ = rx_page(w=w, h=h)
        check(f"3 {w}x{h}: a receiver with no phone message is Whole picture (state, attribute)", pg.evaluate("()=>[__receiver.state.camView, document.documentElement.dataset.camView]") == ["whole", "whole"])
        bx = player_box(pg)
        check(f"3 {w}x{h}: Whole picture: the cam frame is exactly the screen, no overscale, no transform ({bx['w']:.1f}x{bx['h']:.1f} at {bx['l']:.1f},{bx['t']:.1f})",
              near(bx["w"], w) and near(bx["h"], h) and near(bx["l"], 0) and near(bx["t"], 0) and scale1(bx["transform"]) and bx["pe"] == "none")
        check(f"3 {w}x{h}: the field behind the cam is the night field (#0a1a26)", bx["cover"] == "rgb(10, 26, 38)")
        if SHOTS:
            pg.screenshot(path=os.path.join(SHOTS, f"receiver-{w}x{h}-whole-picture.png"))
        send(pg, {"type": "settings", "camView": "fill"})
        pg.wait_for_timeout(200)
        bx = player_box(pg)
        check(f"3 {w}x{h}: Fill screen is exactly the old crop: 112% ({w*1.12:.1f}x{h*1.12:.1f}) at -6% (-{w*.06:.1f},-{h*.06:.1f}), no transform",
              near(bx["w"], w * 1.12) and near(bx["h"], h * 1.12) and near(bx["l"], -w * 0.06) and near(bx["t"], -h * 0.06) and bx["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), str(bx))
        check(f"3 {w}x{h}: applied live (no reload), and the state reply carries it", pg.evaluate("()=>__receiver.state.camView") == "fill")
        if SHOTS:
            pg.screenshot(path=os.path.join(SHOTS, f"receiver-{w}x{h}-fill-screen.png"))
        send(pg, {"type": "settings", "camView": "bogus", "includeWebOnly": "no"})
        pg.wait_for_timeout(100)
        check("3: an unknown camView or a non-boolean includeWebOnly is ignored", pg.evaluate("()=>[__receiver.state.camView, __receiver.state.includeWebOnly]") == ["fill", True])
        send(pg, {"type": "settings", "camView": "whole"})
        pg.wait_for_timeout(100)
        bx = player_box(pg)
        check("3: back to Whole picture live", near(bx["w"], w) and near(bx["h"], h) and near(bx["l"], 0))
        pg.close()
    # a 4:3 screen: the 16:9 frame is letterboxed in the middle, never cropped
    pg, ids, _ = rx_page(w=1024, h=768)
    bx = player_box(pg)
    check(f"3: 1024x768 Whole picture: 1024x576 centered with night-field bars ({bx['w']:.0f}x{bx['h']:.0f} at {bx['t']:.0f})", near(bx["w"], 1024) and near(bx["h"], 576) and near(bx["t"], 96))
    pg.close()
    # the layers that must stay correct over a Whole picture cam
    pg, ids, _ = rx_page()
    layers = pg.evaluate("""()=>['#pause-cover','#blackout','#splash'].map(s=>{const e=document.querySelector(s); const q=e.getBoundingClientRect(); return [s,q.width,q.height,getComputedStyle(e).backgroundColor]})""")
    check("3: pause cover, blackout and splash still cover the full screen on the night field", all(near(l[1], 1920) and near(l[2], 1080) and l[3] == "rgb(10, 26, 38)" for l in layers), str(layers))
    pg.close()

    # --- 2. receiver rotation with web-only cams off
    pattern = [1, 1, 0, 1, 1, 0, 1, 0]
    pg, ids, web = rx_page(web=pattern)
    reg = [i for i in ids if i not in web]
    send(pg, {"type": "cams", "ids": ids})
    check("2: receiver default: web-only cams included", pg.evaluate("()=>__receiver.state.includeWebOnly") is True)

    def rotate(pg, n):
        out = [cam_id(pg)]
        for _ in range(n):
            pg.evaluate("()=>__receiver.expireRotation()")
            if not wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 12000, out[-1]):
                break
            out.append(cam_id(pg))
        return out

    goto_cam(pg, ids[2])
    on = rotate(pg, 12)
    check("2: ON (default): web-only cams are in the rotation", any(i in web for i in on) and any(i in reg for i in on), str(on))
    check("2: ON: the spacing rule still holds (never two web-only back to back)", not [(a, c) for a, c in zip(on, on[1:]) if a in web and c in web], str(on))
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[2])
    off = rotate(pg, 14)
    check(f"2: OFF: 14 automatic rotations never show a web-only cam after the first ({len(off)} cams)", len(off) >= 12 and not [i for i in off[1:] if i in web], str(off))
    check("2: OFF: the regular cams all still rotate", set(off) >= set(reg), str(off))
    # next / prev buttons also stay out of web-only cams while OFF
    seen = []
    for _ in range(5):
        send(pg, {"type": "next"})
        wait_until(pg, "()=>__receiver.state.camId && !document.querySelector('#blackout').classList.contains('on')", 8000)
        pg.wait_for_timeout(300)
        seen.append(cam_id(pg))
    check("2: OFF: the next button skips web-only cams", not [i for i in seen if i in web], str(seen))
    # manual pick honored
    check("2: OFF: a manual remote pick of a web-only cam is honored", goto_cam(pg, ids[0]))
    pg.wait_for_timeout(1000)
    check("2: OFF: ... and it stays on screen for its slot (not cut)", cam_id(pg) == ids[0])
    pg.evaluate("()=>__receiver.expireRotation()")
    check("2: OFF: when its slot ends the rotation moves to a regular cam", wait_until(pg, "(c)=>__receiver.state.camId!==c", 12000, ids[0]) and cam_id(pg) in reg, cam_id(pg))
    # flip while a web-only cam plays
    goto_cam(pg, ids[3])
    send(pg, {"type": "settings", "includeWebOnly": True})
    send(pg, {"type": "settings", "includeWebOnly": False})
    pg.wait_for_timeout(800)
    check("2: flipping the toggle while a web-only cam plays does not cut it", cam_id(pg) == ids[3])
    # back ON restores them
    send(pg, {"type": "settings", "includeWebOnly": True})
    goto_cam(pg, ids[2])
    back = rotate(pg, 12)
    check("2: ON again: web-only cams return to the rotation", any(i in web for i in back), str(back))
    # snapshot reply carries the values
    check("2: the TV's state reply includes includeWebOnly and camView", pg.evaluate("()=>{const s=__receiver.state; return s.includeWebOnly===true && s.camView==='whole'}"))
    pg.close()

    # all-web-only pool: never stuck
    pg, ids, web = rx_page(web="all")
    send(pg, {"type": "cams", "ids": ids})
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[0])
    out = rotate(pg, 5)
    check(f"2: OFF with every cam web-only: the rotation keeps going, no hang ({len(out)} cams)", len(out) >= 5, str(out))
    pg.close()

    # default cams all regular + chosen pool only web-only while OFF: falls back to the regular defaults
    pg, ids, web = rx_page(web=[1, 1, 0, 0, 0, 0, 0, 0])
    send(pg, {"type": "cams", "ids": ids[:2]})
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[0])
    out = rotate(pg, 3)
    check("2: OFF with a chosen pool of only web-only cams: regular default cams stand in", len(out) >= 3 and all(i not in web for i in out[1:]), str(out))
    pg.close()

    # a failed regular cam in a mixed chosen pool: healthy regular fallbacks stand in, never stuck on one cam
    pg, ids, web = rx_page(web=pattern)
    reg = [i for i in ids if i not in web]
    send(pg, {"type": "cams", "ids": [ids[2], ids[0], ids[1]]})
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[2])
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:100})")
    moved = wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 15000, ids[2])
    check(f"2: OFF, the only chosen regular cam fails: a healthy regular default stands in ({cam_id(pg)})", moved and cam_id(pg) not in web and cam_id(pg) != ids[2], cam_id(pg))
    pg.close()

    # off, every regular cam failed: a healthy web-only cam is chosen (never allFailed), and rotation keeps moving
    def fail_current(pg):
        cur = cam_id(pg)
        pg.evaluate("()=>__yt.cam().opts.events.onError({data:100})")
        return wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 15000, cur)

    pg, ids, web = rx_page(web={"regular": [2, 5, 7]})
    reg = [ids[2], ids[5], ids[7]]
    send(pg, {"type": "cams", "ids": ids})
    send(pg, {"type": "settings", "includeWebOnly": False})
    ok = True
    for r in reg:
        ok = goto_cam(pg, r) and ok
        ok = fail_current(pg) and ok
    check(f"2: OFF, all regular cams fail: a healthy web-only cam is chosen, not stuck or allFailed ({cam_id(pg)})", ok and cam_id(pg) in web, f"{ok} {cam_id(pg)} web={sorted(web)} reg={reg}")
    check("2: ... and no all-failed retry was entered", not pg.evaluate("()=>(__receiver.events||[]).some(e=>JSON.stringify(e).includes('allFailed'))"))
    seen = rotate(pg, 3)
    check("2: OFF, current web-only cam playing, regular cams all failed: rotation moves to other healthy cams", len(seen) == 4 and all(i in web for i in seen) and all(a != b2 for a, b2 in zip(seen, seen[1:])), str(seen))
    pg.close()

    # only one healthy cam left (a checked web-only cam): it stays, no all-failed retry
    pg, ids, web = rx_page(web={"regular": [2, 5, 7]})
    reg = [ids[2], ids[5], ids[7]]
    send(pg, {"type": "cams", "ids": [ids[0]]})
    send(pg, {"type": "settings", "includeWebOnly": False})
    for r in reg:
        goto_cam(pg, r)
        fail_current(pg)
    only = cam_id(pg)
    goto_cam(pg, ids[0])
    pg.evaluate("()=>__receiver.expireRotation()")
    pg.wait_for_timeout(2500)
    check("2: OFF, a lone healthy web-only cam keeps playing when the regular cams failed (no retry loop)", cam_id(pg) == ids[0] and pg.evaluate("()=>__yt.cam().state") == 1, f"{only} {cam_id(pg)}")
    pg.close()

    # P1 (degraded): two checked regular cams, one fails, other healthy regular cams exist: rotation must not strand on the survivor
    pg, ids, web = rx_page(web="none")
    send(pg, {"type": "cams", "ids": ids[:2]})
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[0])
    fail_current(pg)
    goto_cam(pg, ids[1])
    out = rotate(pg, 5)
    check("2: OFF, two checked regular cams and one fails: rotation moves on to other healthy regular cams", len(out) >= 4 and any(i not in ids[:2] for i in out[1:]) and ids[0] not in out[1:], str(out))
    pg.close()

    # P1 (deliberate): one checked regular cam stays put while healthy, other regular cams exist
    pg, ids, web = rx_page(web="none")
    send(pg, {"type": "cams", "ids": [ids[0]]})
    send(pg, {"type": "settings", "includeWebOnly": False})
    goto_cam(pg, ids[0])
    pg.evaluate("()=>__receiver.expireRotation()")
    pg.wait_for_timeout(2500)
    check("2: OFF, a deliberate single checked regular cam stays on screen", cam_id(pg) == ids[0] and pg.evaluate("()=>__yt.cam().state") == 1, cam_id(pg))
    pg.close()

    # phone mirror of the same pool
    pg = phone()
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(300)
    pool_ids = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    webp = [i for k, i in enumerate(pool_ids) if k % 3 != 2]
    regp = [i for k, i in enumerate(pool_ids) if k % 3 == 2]
    pg.evaluate("(w)=>{__windowSeat.cams().forEach(c=>{c.webOnly=w.includes(c.id)})}", webp)
    pg.evaluate("()=>{__windowSeat.state.includeWebOnly=false}")
    pg.evaluate("(f)=>__mockCast.reply({type:'state',configured:true,failedCams:f})", regp)
    pg.wait_for_timeout(300)
    out = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    check("2: phone mirror, OFF with every regular cam failed: only healthy web-only cams (as the TV)", len(out) > 0 and not (set(out) & set(regp)) and all(i not in regp for i in out), str(out))
    pg.evaluate("(f)=>__mockCast.reply({type:'state',configured:true,failedCams:f})", [regp[0]])
    pg.wait_for_timeout(300)
    out = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    check("2: phone mirror, OFF with one regular cam failed: healthy regular cams, no web-only", regp[0] not in out and len(out) >= 1 and not (set(out) & set(webp)), str(out))
    # P1 mirror: degraded vs deliberate (all cams regular here)
    pg.evaluate("()=>{__windowSeat.cams().forEach(c=>{c.webOnly=false}); __windowSeat.state.includeWebOnly=false}")
    dflt = pg.evaluate("()=>__windowSeat.cams().filter(c=>c.default&&c.castable!==false).map(c=>c.id)")
    def check_only(keep):
        pg.evaluate("(k)=>{const s=__windowSeat.state; __windowSeat.cams().forEach(c=>{s.enabledOverrides[c.id]=k.includes(c.id)})}", keep)
    check_only(dflt[:2])
    pg.evaluate("(f)=>__mockCast.reply({type:'state',configured:true,failedCams:f})", [dflt[0]])
    pg.wait_for_timeout(300)
    out = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    check("2: phone mirror, OFF, two checked regular cams and one failed: pool grows past the survivor", dflt[0] not in out and len(out) > 1 and any(k not in dflt[:2] for k in out), str(out))
    check_only(dflt[:1])
    pg.evaluate("(f)=>__mockCast.reply({type:'state',configured:true,failedCams:f})", [])
    pg.wait_for_timeout(300)
    out = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    check("2: phone mirror, OFF, a deliberate single checked regular cam: pool is just that cam", out == dflt[:1], str(out))
    pg.evaluate("()=>{const s=__windowSeat.state; for (const k of Object.keys(s.enabledOverrides)) delete s.enabledOverrides[k]}")
    pg.evaluate("(f)=>__mockCast.reply({type:'state',configured:true,failedCams:f})", [])
    pg.wait_for_timeout(300)
    pg.evaluate("()=>{__windowSeat.state.includeWebOnly=true}")
    out = pg.evaluate("()=>__windowSeat.tvRotationIds()")
    check("2: phone mirror, ON: web-only cams are in the pool again", bool(set(out) & set(webp)), str(out))
    pg.context.close()

    # CAF resume: the phone's saved settings go to the TV again
    pg = phone(init="window.__mockResume=true;" + init)
    pg.wait_for_timeout(800)
    s = settings_sent(pg)
    check("2: a CAF session resume sends the saved settings (OFF, fill)", len(s) >= 1 and s[-1]["includeWebOnly"] is False and s[-1]["camView"] == "fill", str(s))
    pg.context.close()

    # Whole picture: any settled non-playing state is covered, lifts on PLAYING, Fill is unchanged
    pg, ids, _ = rx_page()
    goto_cam(pg, ids[2])
    cov = lambda: pg.evaluate("()=>document.querySelector('#pause-cover').classList.contains('on')")
    for name, st in (("ENDED", 0), ("PAUSED", 2), ("CUED", 5), ("UNSTARTED", -1)):
        pg.evaluate("(s)=>__yt.cam()._set(s)", st)
        pg.wait_for_timeout(100)
        check(f"3: Whole picture: {name} is covered by the night field", cov())
        pg.evaluate("()=>__yt.cam()._set(1)")
        pg.wait_for_timeout(100)
        check(f"3: ... and uncovered once it plays again (after {name})", not cov())
    pg.evaluate("()=>__yt.cam()._set(3)")
    pg.wait_for_timeout(100)
    check("3: BUFFERING alone is not covered", not cov())
    pg.evaluate("()=>__yt.cam()._set(1)")
    # geometry: the cover hides the iframe letterbox and sits above the cam, in both views
    for view in ("whole", "fill"):
        send(pg, {"type": "settings", "camView": view})
        pg.wait_for_timeout(150)
        g = pg.evaluate("""()=>{const c=document.querySelector('#pause-cover'), m=document.querySelector('#cam'); const q=c.getBoundingClientRect();
          return {l:q.left,t:q.top,w:q.width,h:q.height,iw:innerWidth,ih:innerHeight,zc:+getComputedStyle(c).zIndex,zm:+getComputedStyle(m).zIndex,pos:getComputedStyle(c).position}}""")
        check(f"3: {view}: #pause-cover is the whole viewport and above #cam", near(g["w"], g["iw"]) and near(g["h"], g["ih"]) and near(g["l"], 0) and near(g["t"], 0) and g["zc"] > g["zm"], str(g))
    send(pg, {"type": "settings", "camView": "fill"})
    for st in (0, 2, 5, -1):
        pg.evaluate("(s)=>__yt.cam()._set(s)", st)
        pg.wait_for_timeout(80)
        if cov():
            check(f"3: Fill screen: state {st} leaves the cover off (unchanged)", False)
            break
    else:
        check("3: Fill screen: ENDED, PAUSED, CUED, UNSTARTED leave the cover off (unchanged)", True)
    pg.close()

    # the stall watchdog moves on from a covered cam to a healthy new cam: the cover must not stay on
    pg, ids, _ = rx_page()
    goto_cam(pg, ids[2])
    pg.evaluate("()=>{__yt.cam().playVideo=function(){}; __yt.cam()._set(2)}")
    pg.wait_for_timeout(200)
    check("3: a stalled (PAUSED) cam is covered", pg.evaluate("()=>document.querySelector('#pause-cover').classList.contains('on')"))
    pg.evaluate("()=>{const r=Date.now.bind(Date); window.__off=0; Date.now=()=>r()+window.__off}")
    start = cam_id(pg)
    for jump in (25000, 25000):
        pg.wait_for_timeout(1300)
        pg.evaluate("(j)=>{window.__off+=j}", jump)
    moved = wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 20000, start)
    pg.evaluate("()=>{window.__off=0}")
    pg.wait_for_timeout(1500)
    check("3: the watchdog skipped the stalled cam to a new one", moved, cam_id(pg))
    check("3: ... and the cover is gone over the healthy new cam", pg.evaluate("()=>__yt.cam().state===1 && !document.querySelector('#pause-cover').classList.contains('on')"))
    pg.close()

    # a fresh receiver start: the settings arrive silently and the first rotation uses them
    pg, ids, web = rx_page(web=pattern)
    send(pg, {"type": "settings", "includeWebOnly": False, "camView": "fill", "silent": True})
    pg.wait_for_timeout(200)
    check("2/3: a silent settings message (sent on connect) applies and shows no toast", pg.evaluate("()=>[__receiver.state.includeWebOnly, __receiver.state.camView]") == [False, "fill"] and not pg.evaluate("()=>document.querySelector('#cmd-toast').classList.contains('show')"))
    pg.close()

    b.close()

print("pageerrors:", errs)
check("no page errors", not errs)
print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
