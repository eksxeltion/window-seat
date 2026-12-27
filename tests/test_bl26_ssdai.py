"""BL-26: SSDAI (web-only) cams on the production Cast receiver (build 2026-12-02.37).
  (a) cam player: host https://www.youtube.com, no origin playerVar, exactly one cam YT.Player after several rotations and a
      phone pick; the music player is kept (still youtube-nocookie, a mix loads and plays).
  (b) static: receiver.html carries the referrer meta tag; vercel.json, .github and the 112% crop in css/receiver.css are
      identical to origin/main; no em dashes.
  (c) the cast column: `web-only` is castable now, `no` still keeps a cam off the TV. The live sheet export read
      2026-12-02 (tests/sheet_cams_2026-12-02.csv) goes from 93 to 149 cams in the TV rotation. On a fixture list the TV
      rotates web-only cams, honors a phone pick of one, and the phone says Phone only only for a `no` cam.
  (d) per-cam reset and stale ids: while the player still reports a blank id or the previous cam's id (with PLAYING
      callbacks arriving), the new cam is not committed, not traced, not an ad and not media; telemetry carries no stale
      playhead or loaded fraction; a frozen new cam still fast-fails 8s after its own id appears.
  (e) app id rule: appIdConfirmed is false for an empty, missing or late id; playback works under 48BEB59E, CEB296EE,
      a missing id and a late READY (the production receiver has no app-gated behavior).
Runs against the stubbed YouTube API (tests/fake_youtube.js), the mock Cast sender and the mock CAF receiver.
telemetry_guard aborts the real hosts. Usage: test_bl26_ssdai.py BASE_URL"""
import csv
import json
import os
import re
import subprocess
import sys
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import telemetry_guard  # noqa: E402,F401  aborts PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].split("?")[0].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]

# Test behaviour on the cam player: window.__stale[id] = { blank, ms, final } makes a load of id look like the real
# player right after loadVideoById: for `ms` it still reports a blank id (or the previous video's id) and fires
# PLAYING callbacks, with the previous video's playhead and a loaded fraction of 1; then it reports id, with
# `final` = "play" (BUFFERING then PLAYING) or "frozen" (BUFFERING, loaded 0, time frozen).
PATCH = """
(function () {
  const P = window.YT.Player.prototype, load = P.loadVideoById;
  P.loadVideoById = function (arg) {
    const id = typeof arg === "object" && arg ? arg.videoId : arg;
    const st = this.kind === "cam" && (window.__stale || {})[id];
    if (!st) return load.apply(this, arguments);
    this._rec("loadVideoById", arguments);
    const old = this.vid;
    this.vid = st.blank ? "" : old;
    this.time = 77; // the previous video's playhead
    this._set(1); // PLAYING callback of the old video, delivered late
    setTimeout(() => this.vid === (st.blank ? "" : old) && this._set(1), 400); // and another one
    setTimeout(() => {
      this.vid = id;
      this.time = 0;
      if (st.final === "silent") {
        this.state = 1; // the id catches up while the player stays PLAYING: no further state callback
      } else if (st.final === "frozen") {
        window.__ytMedia = Object.assign(window.__ytMedia || {}, { [id]: { loaded: 0 } });
        this._set(3);
      } else {
        this._set(3);
        setTimeout(() => this.vid === id && this._set(1), 150);
      }
    }, st.ms);
  };
})();
"""
FAKE_YT = open(os.path.join(HERE, "fake_youtube.js")).read() + PATCH
MOCK_SENDER = open(os.path.join(HERE, "mock_cast_sender.js")).read()
_caf = open(os.path.join(HERE, "mock_caf_receiver.js")).read()
# Test-only variants of the shared mock: an empty app id stays empty, and READY can come late (window.__cafReadyMs ms
# after start(), or never with -1) instead of synchronously inside start().
assert "window.__cafAppId || \"48BEB59E\"" in _caf and "(sysListeners.ready || []).forEach((f) => f({}));" in _caf
MOCK_CAF = _caf.replace("window.__cafAppId || \"48BEB59E\"", "(window.__cafAppId === undefined ? \"48BEB59E\" : window.__cafAppId)").replace(
    "(sysListeners.ready || []).forEach((f) => f({}));",
    "if (window.__cafReadyMs === undefined) (sysListeners.ready || []).forEach((f) => f({})); else if (window.__cafReadyMs >= 0) setTimeout(() => (sysListeners.ready || []).forEach((f) => f({})), window.__cafReadyMs);")
STORE = "windowSeat.sheetConfig.v2"
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=6000, arg=None):
    try:
        pg.wait_for_function(js, arg=arg, timeout=ms)
        return True
    except Exception:
        return False


def route(pg, caf=False):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    pg.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK_SENDER))
    if caf:
        pg.route("**/cast_receiver_framework.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK_CAF))
    else:
        pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())  # no sheet: the saved copy is the list
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def read(f):
    return open(os.path.join(ROOT, f), encoding="utf-8").read()


MIXES = "youtube_id,title\nnCtOCLv6eFY,M1\n"

with sync_playwright() as p:
    b = p.chromium.launch()

    # ---------------------------------------------------------------- (b) static
    html = read("receiver.html")
    check("(b) receiver.html has the referrer meta tag", '<meta name="referrer" content="strict-origin-when-cross-origin">' in html)
    check("(b) receiver.html has no youtube-nocookie", "youtube-nocookie" not in html)
    rjs = read("js/receiver.js")
    cam_fn = rjs[rjs.index("function createCamPlayer()"):rjs.index("/* ---------------------------------------------------------------- music */")]
    check("(b) createCamPlayer: host www.youtube.com, no nocookie, no origin", 'host: "https://www.youtube.com"' in cam_fn and "nocookie" not in cam_fn and "origin:" not in cam_fn)
    mus_fn = rjs[rjs.index("function createMusicPlayer("):]  # BL-27: takes the rebuild plan
    mus_fn = mus_fn[:mus_fn.index("\n}\n")]
    check("(b) music player left as it was (youtube-nocookie, origin)", 'host: "https://www.youtube-nocookie.com"' in mus_fn and "origin: location.origin" in mus_fn)
    have = git("rev-parse", "--verify", "-q", "origin/main").returncode == 0
    if have:
        check("(b) vercel.json byte-identical to origin/main", git("diff", "--quiet", "origin/main", "--", "vercel.json").returncode == 0)
        check("(b) .github (except risk-labeler.yml and risk_match.js) identical to origin/main", git("diff", "--quiet", "origin/main", "--", ".github", ":(exclude).github/workflows/risk-labeler.yml", ":(exclude).github/scripts/risk_match.js").returncode == 0)
        css = open(os.path.join(ROOT, "css", "receiver.css")).read()  # BL-32: Whole picture is the default; the 112% crop is the Fill screen rule
        check("(b) css/receiver.css keeps the 112% crop as the Fill screen rule", 'html[data-cam-view="fill"] #cam iframe' in css and "width: 112%; height: 112%" in css)
    else:
        print("SKIP (b) git diff against origin/main (ref not available)")
    css = read("css/receiver.css")
    check("(b) receiver.css still crops the cam at 112%", len(re.findall(r"112%", css)) >= 1)

    # ---------------------------------------------------------------- (c) parsing, live sheet count
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    live_csv = read("tests/sheet_cams_2026-12-02.csv")
    n = pg.evaluate("""async (text) => {
      const c = await import('./js/config.js');
      const cfg = c.buildConfig(text, 'youtube_id,title\\nnCtOCLv6eFY,M1\\n');
      return { rotation: cfg.cams.filter(x => x.default).length, tv: cfg.cams.filter(x => x.default && x.castable).length,
               total: cfg.cams.length, no: cfg.cams.filter(x => !x.castable).length };
    }""", live_csv)
    rows = list(csv.DictReader(live_csv.splitlines()))
    old_rule = sum(1 for r in rows if r["in_rotation"].upper() == "TRUE" and r["cast"].strip().lower() not in ("web-only", "no"))
    print("live sheet:", n, "old rule", old_rule)
    check(f"(c) live sheet export: the old rule gave {old_rule} cams on the TV (93)", old_rule == 93)
    check(f"(c) live sheet export: TV rotation is now 149 of {n['rotation']} in rotation, none excluded ({n})", n["tv"] == 149 and n["rotation"] == 149 and n["no"] == 0)
    p_ = pg.evaluate("async()=>{const c=await import('./js/config.js');return ['web-only','Web Only','no','NO','yes','',undefined,null,false,true].map(c.parseCastable)}")
    check("(c) parseCastable: web-only and a bare false are castable; only no is not", p_ == [True, True, False, False, True, True, True, True, True, True])
    legacy = pg.evaluate("""async () => {
      const c = await import('./js/config.js');
      const san = c.sanitize({cams:[{id:'5B4LmH4JbnY',default:true,castable:false,castNote:'web-only'},{id:'u7kCTaCX_J4',default:true,castable:false},{id:'VM18f-IIUTw',default:true,castable:false,castNote:'no'}], mixes:[{id:'nCtOCLv6eFY'}]});
      return { key: c.STORE_KEY, san: san.cams.map(x => x.castable) };
    }""")
    check("(c) STORE_KEY was bumped so a pre-fix last-good list is not reused", legacy["key"] == "windowSeat.sheetConfig.v2")
    check("(c) sanitize: pre-fix false+web-only or a bare false is castable; false+no stays off", legacy["san"] == [True, True, False])
    ids = pg.evaluate("async()=>(await import('./js/data.js')).CAMS.map(c=>c.id)")
    pg.close()
    # A pre-fix last-good list under the old key must not be applied (STORE_KEY was bumped).
    stale = {"at": 1, "cams": [
        {"id": ids[0], "title": "A", "default": True, "castable": True},
        {"id": ids[1], "title": "B", "default": True, "castable": True},
        {"id": "STALECAM000", "title": "Stale", "default": True, "castable": False},
    ], "mixes": [{"id": "nCtOCLv6eFY", "title": "M1", "en": "M1", "minutes": 60}]}
    pg = b.new_page()
    route(pg)
    pg.add_init_script("localStorage.setItem('windowSeat.sheetConfig', " + json.dumps(json.dumps(stale)) + ")")
    pg.goto(base + "/receiver.html?debug=1")
    wait_until(pg, "()=>window.__receiver", 8000)
    has_stale = pg.evaluate("async()=>(await import('./js/data.js')).CAMS.some(c=>c.id==='STALECAM000')")
    check("(c) a pre-fix list under the old STORE_KEY is not applied", has_stale is False)
    pg.close()

    # Fixture list: 6 cams (built-in ids, no timezone so none sleeps): 2 yes, 3 web-only, 1 no.
    YES, WEB, NO = ids[0:2], ids[2:5], ids[5]
    fx = "youtube_id,name,in_rotation,cast\n" + "".join(f'"{i}","Cam {k}","TRUE","{v}"\n' for k, (i, v) in enumerate(
        [(YES[0], "yes"), (YES[1], ""), (WEB[0], "web-only"), (WEB[1], "Web Only"), (WEB[2], "web-only"), (NO, "no")]))
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    saved = pg.evaluate("""async (a) => { const c = await import('./js/config.js'); const cfg = c.buildConfig(a[0], a[1]);
      return { at: 1, cams: cfg.cams, mixes: cfg.mixes }; }""", [fx, MIXES])
    pg.close()
    init = f"localStorage.setItem({json.dumps(STORE)}, {json.dumps(json.dumps(saved))})"
    check("(c) fixture: 5 castable, 1 not", sum(1 for c in saved["cams"] if c["castable"]) == 5 and not [c for c in saved["cams"] if c["id"] == NO][0]["castable"])

    # ---------------------------------------------------------------- (a) + (c) receiver rotation
    rx = b.new_page(viewport={"width": 1280, "height": 720})
    route(rx)
    rx.add_init_script(init)
    rx.goto(base + "/receiver.html?debug=1")
    check("(c) receiver up on the fixture list", wait_until(rx, "()=>window.__receiver && __receiver.state.camId && __yt.cam().state===1", 15000))
    # BL-27: the music player is created about 2s after the first cam is PLAYING.
    wait_until(rx, "()=>!!__yt.music()", 8000)
    opts = rx.evaluate("()=>({host:__yt.cam().opts.host, pv:__yt.cam().opts.playerVars, mhost:__yt.music().opts.host})")
    check(f"(a) cam player host is https://www.youtube.com ({opts['host']})", opts["host"] == "https://www.youtube.com")
    check(f"(a) cam playerVars carry no origin ({opts['pv']})", "origin" not in opts["pv"] and opts["pv"].get("autoplay") == 1)
    check("(a) music player host unchanged (youtube-nocookie)", opts["mhost"] == "https://www.youtube-nocookie.com")
    check("(a) the music player loads and plays a mix", wait_until(rx, "()=>__yt.music().calls.some(c=>c[0]==='loadVideoById' && c[1].videoId==='nCtOCLv6eFY') && __yt.music().state===1", 8000))
    visited = set()
    for _ in range(9):
        visited.add(rx.evaluate("()=>__receiver.state.camId"))
        rx.evaluate("()=>__receiver.expireRotation()")
        rx.wait_for_timeout(1300)
    loaded = rx.evaluate("()=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1])")
    # BL-30: spacing keeps two web-only cams from being back to back, so the order Y Y W W W visits only the first web-only cam.
    check(f"(c) the TV rotation visits web-only cams ({sorted(set(loaded) & set(WEB))})", len(set(loaded) & set(WEB)) >= 1)
    check("(c) BL-30: no two web-only cams back to back in the automatic rotation", not [1 for a, c in zip(loaded, loaded[1:]) if a in WEB and c in WEB])
    check("(c) the cast: no cam is never loaded", NO not in loaded)
    pick = WEB[2] if rx.evaluate("()=>__receiver.state.camId") != WEB[2] else WEB[1]
    rx.evaluate("(id)=>__receiver.send({type:'cam', id})", pick)
    check("(c) a phone pick of a web-only cam is honored (loaded, on screen)", wait_until(rx, "(id)=>__receiver.state.camId===id && __yt.cam().state===1", 6000, pick))
    ignored = rx.evaluate("()=>__receiver.log.filter(e=>e.type==='castSkip').length")
    rx.evaluate("(id)=>__receiver.send({type:'cam', id})", NO)
    rx.wait_for_timeout(800)
    check("(c) a phone pick of the cast: no cam is still ignored", rx.evaluate("()=>__receiver.log.filter(e=>e.type==='castSkip').length") == ignored + 1 and rx.evaluate("()=>__receiver.state.camId") == pick)
    created = rx.evaluate("()=>[__yt.players.filter(p=>p.kind==='cam').length, __yt.players.filter(p=>p.kind==='cam' && !p.destroyed).length, __yt.players.filter(p=>p.kind==='music').length]")
    check(f"(a) exactly one cam player was ever created, after rotations and a phone pick ({created})", created[:2] == [1, 1])  # the music player count is not this check's business (BL-29 rebuilds)
    rx.close()

    # ---------------------------------------------------------------- (c) phone UI while casting
    pg = b.new_page(viewport={"width": 390, "height": 844})
    route(pg)
    pg.add_init_script(init)
    pg.goto(base + "/")
    pg.wait_for_timeout(1500)
    pg.click("#start-btn")
    wait_until(pg, "()=>__windowSeat.currentCamId() && __yt.cam().state===1", 8000)
    pg.evaluate("()=>__mockCast.start()")
    pg.wait_for_timeout(400)
    pg.evaluate("()=>__mockCast.reply({type:'state',configured:false})")
    pg.wait_for_timeout(300)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    cfgm = [m for m in msgs if m.get("type") == "config"]
    check("(c) the list sent to the TV marks web-only cams castable and the no cam not",
          bool(cfgm) and all(c.get("castable") is True for c in cfgm[0]["cams"] if c["id"] in WEB) and [c for c in cfgm[0]["cams"] if c["id"] == NO][0].get("castable") is False)
    pg.evaluate("()=>__mockCast.sent.length=0")
    pg.evaluate(f"()=>__mockCast.reply({{type:'state',camId:'{YES[0]}',camTitle:'X',mixId:'nCtOCLv6eFY',mixTitle:'X',pinned:false,interval:60,volume:60,muted:false,paused:false}})")
    if not pg.is_visible("#panel-cams"):
        pg.click("#remote [data-action=open-cams]")
        pg.wait_for_selector("#panel-cams:not([hidden])")
    count = pg.text_content("#cams-count") or ""
    hidden = pg.text_content("#cams-hidden-text") or ""
    print("casting:", count, "|", hidden)
    check(f"(c) casting: the cast-ready count follows the TV pool, 5 in rotation ({count!r})", count.startswith("5 in rotation"))
    check(f"(c) casting: only the cast: no cam is hidden as unavailable ({hidden!r})", hidden == "1 unavailable, hidden")
    for w in WEB:
        row = f'#panel-cams .cam-row[data-id="{w}"]'
        check(f"(c) casting: web-only row {w} shows no Phone only and its row is enabled",
              pg.is_hidden(f"{row} .phone-mark") and pg.get_attribute(f"{row} [data-action=watch]", "aria-disabled") is None and pg.evaluate("(s)=>!!document.querySelector(s).closest('#cams-list')", row))
    pg.click("#cams-hidden-btn")
    nrow = f'#panel-cams .cam-row[data-id="{NO}"]'
    check("(c) casting: the cast: no cam still says Phone only", pg.text_content(f"{nrow} .phone-mark") == "Phone only" and pg.is_visible(f"{nrow} .phone-mark"))
    pg.click(f'#panel-cams .cam-row[data-id="{WEB[0]}"] [data-action=watch]')
    pg.wait_for_timeout(300)
    msgs = [json.loads(m["data"]) for m in pg.evaluate("()=>__mockCast.sent")]
    check("(c) casting: a tap on a web-only cam goes to the TV", any(m.get("type") == "cam" and m.get("id") == WEB[0] for m in msgs))
    pg.close()

    # ---------------------------------------------------------------- (d) per-cam reset and stale ids
    def stale_run(mode, final):
        pg = b.new_page(viewport={"width": 1280, "height": 720})
        route(pg)
        pg.add_init_script(init)
        pg.goto(base + "/receiver.html?debug=1&telemetry=1")
        wait_until(pg, "()=>window.__receiver && __receiver.state.camId && __yt.cam().state===1 && document.querySelector('#unavailable').hidden", 15000)
        a = pg.evaluate("()=>__receiver.state.camId")
        tgt = [i for i in WEB if i != a][0]
        pg.evaluate("([t,mode,final])=>{window.__stale={[t]:{blank:mode==='blank',ms:2500,final}}}", [tgt, mode, final])
        pg.evaluate("(ids)=>__receiver.send({type:'cams', ids, skipSleeping:false, onlyDaytime:false})", [i for i in YES + WEB if i != tgt])
        pg.evaluate("(id)=>__receiver.send({type:'cam', id})", tgt)
        return pg, a, tgt

    for mode in ("blank", "old"):
        pg, a, tgt = stale_run(mode, "play")
        pg.wait_for_timeout(2100)  # inside the stale window: PLAYING callbacks have arrived, the id is still blank or old
        mid = pg.evaluate("()=>({cam:__receiver.state.camId, field:document.querySelector('#blackout').classList.contains('on'), pend:!!__receiver.state.pending})")
        check(f"(d) {mode} id with PLAYING callbacks: the new cam is not committed ({mid})", mid["cam"] == a and mid["field"] is True)
        check(f"(d) {mode} id: it is not an ad or media either (no adSeen, no failure, no skip)",
              pg.evaluate("()=>__telemetry.queue().filter(e=>e.name==='cam_failed').length") == 0 and pg.evaluate("(id)=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById' && c[1]!==id).length", tgt) <= 1)
        check(f"(d) {mode} id: after the new id plays, it commits", wait_until(pg, "(id)=>__receiver.state.camId===id && __yt.cam().state===1", 6000, tgt))
        shown = pg.evaluate("(id)=>__telemetry.queue().filter(e=>e.name==='cam_shown' && e.props.cam_id===id).map(e=>e.props)", tgt)
        sp = shown[-1] if shown else {}
        print(mode, "cam_shown:", sp)
        check(f"(d) {mode} id: cam_shown has no ad flag, no ignored PLAYING, and states start with the new cam's BUFFERING ({sp.get('states')})",
              bool(shown) and sp.get("ad_suspected") == 0 and sp.get("ignored_playing") == 0 and str(sp.get("states", "")).startswith("3@"))
        pg.close()

    # PLAYING arrived before the id; the id then catches up with no new callback: the watchdog commits it, no skip.
    pg, a, tgt = stale_run("blank", "silent")
    ok = wait_until(pg, "(id)=>__receiver.state.camId===id", 9000, tgt)
    check("(d) PLAYING before the id, then the id catches up silently: the cam commits (not failed after 12s)",
          ok and pg.evaluate("()=>__telemetry.queue().filter(e=>e.name==='cam_failed').length") == 0)
    pg.close()

    # A late error with a blank id from the replaced cam, during the fade, does not fail the new cam.
    pg = b.new_page(viewport={"width": 1280, "height": 720})
    route(pg)
    pg.add_init_script(init)
    pg.goto(base + "/receiver.html?debug=1&telemetry=1")
    wait_until(pg, "()=>window.__receiver && __receiver.state.camId && __yt.cam().state===1", 15000)
    a = pg.evaluate("()=>__receiver.state.camId")
    tgt = [i for i in WEB if i != a][0]
    pg.evaluate("(id)=>{__receiver.send({type:'cam', id}); const c=__yt.cam(); c.vid=''; c.opts.events.onError({data:150, target:c}); c.opts.events.onError({data:5, target:c});}", tgt)
    pg.wait_for_timeout(300)
    check("(d) a blank-id error during the fade fails nothing and does not use the error 5 retry",
          pg.evaluate("()=>__telemetry.queue().filter(e=>e.name==='cam_failed' || e.name==='player_error').length") == 0
          and pg.evaluate("()=>__receiver.log.filter(e=>e.type==='err5Retry' || e.type==='camError').length") == 0)
    check("(d) ... and the new cam loads and commits", wait_until(pg, "(id)=>__receiver.state.camId===id && __yt.cam().state===1", 8000, tgt))
    pg.close()

    # A frozen new cam behind a stale id still fast-fails 8s after its own id appears (the stale loaded=1 is no evidence).
    pg, a, tgt = stale_run("old", "frozen")
    got = wait_until(pg, "(id)=>__telemetry.queue().some(e=>e.name==='cam_failed' && e.props.cam_id===id)", 20000, tgt)
    fail = pg.evaluate("(id)=>__telemetry.queue().filter(e=>e.name==='cam_failed' && e.props.cam_id===id).map(e=>e.props)", tgt)
    print("frozen cam_failed:", fail)
    f0 = fail[0] if fail else {}
    check(f"(d) stale id then frozen cam: no_media_fast_fail, not the 60s ceiling ({f0.get('why')})", got and f0.get("why") == "no_media_fast_fail")
    check(f"(d) the 8s no-media clock starts when the cam's own id appears (load_ms {f0.get('load_ms')} >= 2500 + 8000)", (f0.get("load_ms") or 0) >= 10400)
    check("(d) the failure reports no playhead or loaded fraction of the previous video", f0.get("loaded_frac") in (0, None) and f0.get("cur_time") in (0, None))
    pg.close()

    # ---------------------------------------------------------------- (e) app id rule
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    rules = pg.evaluate("""async () => { const c = await import('./js/cast-config.js'); const T = c.CAST_APP_ID_TEST, P = c.CAST_APP_ID_PROD;
      return [c.appIdConfirmed(T, T), c.appIdConfirmed(T.toLowerCase(), T), c.appIdConfirmed(P, T), c.appIdConfirmed('', T), c.appIdConfirmed(undefined, T),
              c.appIdConfirmed(null, T), c.appIdConfirmed('?', T), c.appIdConfirmed(T, ''), c.appIdConfirmed('', ''), c.appIdConfirmed(undefined, undefined)]; }""")
    check(f"(e) appIdConfirmed: true only for a non-empty id equal to the wanted one ({rules})", rules == [True, True, False, False, False, False, False, False, False, False])
    pg.close()
    for label, app_id, ready_ms in (("48BEB59E", "48BEB59E", None), ("CEB296EE", "CEB296EE", None), ("missing id", "", None), ("late READY", "CEB296EE", 4000), ("no READY", "CEB296EE", -1)):
        pg = b.new_page(viewport={"width": 1280, "height": 720})
        route(pg, caf=True)
        pg.add_init_script(f"window.__cafAppId={json.dumps(app_id)};" + ("" if ready_ms is None else f"window.__cafReadyMs={ready_ms};"))
        pg.add_init_script(init)
        pg.goto(base + "/receiver.html?strip=1")
        playing = wait_until(pg, "()=>__yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById') && __yt.cam().state===1 && document.querySelector('#blackout').classList.contains('on')===false", 15000)
        check(f"(e) {label}: a cam plays on the TV without waiting for an app id", playing)
        check(f"(e) {label}: a mix plays", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 8000))
        if ready_ms == 4000:
            check("(e) late READY: the id is still unconfirmed while the cam plays", "app ?" in (pg.text_content("#debug-strip") or ""))
            pg.wait_for_timeout(4200)
        strip = pg.text_content("#debug-strip") or ""
        want = f"app {app_id}" if app_id and ready_ms != -1 else "app ?"
        check(f"(e) {label}: the strip shows {want!r}", want in strip)
        pg.close()

    src = {f: read(f) for f in ("js/config.js", "js/receiver.js", "js/cast-config.js", "receiver.html", "tests/test_bl26_ssdai.py", "docs/cast-ssdai.md", "docs/cast-setup.md")}
    check("no em dashes in the changed sources", all(chr(0x2014) not in t for t in src.values()))
    check("nothing left the page", not telemetry_guard.hits)
    telemetry_guard.assert_no_leaks()
    b.close()

print("page errors:", logs)
print("FAILED:" if fails else "ALL PASS", fails)
sys.exit(1 if fails or logs else 0)
