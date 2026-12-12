"""BL-29 (production receiver, build 2026-12-12.41). Docs: docs/cast-music-handoff.md.
  1. webOnly parsing: the sheet's cast column ("web-only", " Web-Only ", "no", "yes", blank), the saved copy (also an older
     one without the field), the phone's config message to the receiver, the built-in cams (false). parseCastable is
     unchanged (web-only stays castable).
  2. regular cams: the music player is never destroyed, its volume never ramped, same player object, no new music player
     across 6 rotations; a regular first cam starts the music at once.
  3. web-only cam load: fade out, destroy BEFORE the cam loadVideoById, rebuild after the cam PLAYING at the saved position.
  4. web-only -> regular and regular -> web-only: exactly one music player at the end, none alive while a web-only cam
     load is issued, the music is not dead; a load superseded by a cam of the other kind leaves one player.
Sibling files: test_bl29_safety_net.py (stall safety net), test_web_only_spacing.py (BL-30 spacing).
Fake YouTube (tests/fake_youtube.js plus a recording layer), real time. Usage: test_bl29_music_scope.py BASE_URL"""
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
fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if (extra and not cond) else ""), flush=True)
    if not cond:
        fails.append(name)


RECORD = r"""
;(function () {
  window.__seq = [];
  window.__stallTimes = {};
  const P = window.YT.Player.prototype, Orig = window.YT.Player;
  const idx = (p) => window.__yt.players.indexOf(p);
  const base = P.loadVideoById, setState = P._set;
  P.loadVideoById = function (arg) {
    const id = typeof arg === "object" && arg ? arg.videoId : arg;
    let stall = false;
    if (this.kind === "cam") {
      if (window.__stallAll || (window.__stall || []).includes(id)) stall = true;
      else if ((window.__stallTimes[id] || 0) > 0) { window.__stallTimes[id]--; stall = true; }
    }
    if (stall) {
      this._rec("loadVideoById", arguments);
      this.vid = id;
      this.time = 0;
      window.__ytMedia = window.__ytMedia || {};
      window.__ytMedia[id] = { loaded: window.__stallLoaded === undefined ? 0.5 : window.__stallLoaded, advance: 0 };
      this._set(3);
      return;
    }
    if (this.kind === "cam" && window.__ytMedia) delete window.__ytMedia[id];
    return base.apply(this, arguments);
  };
  P._set = function (st) {
    window.__seq.push({ t: performance.now(), k: "state", kind: this.kind, st, i: idx(this) });
    return setState.apply(this, arguments);
  };
  ["loadVideoById", "setVolume", "destroy", "mute", "unMute", "playVideo", "pauseVideo", "cueVideoById"].forEach((n) => {
    const f = P[n];
    P[n] = function () {
      window.__seq.push({ t: performance.now(), k: "call", kind: this.kind, n, a: Array.from(arguments).map((x) => (typeof x === "object" ? JSON.parse(JSON.stringify(x)) : x)), i: idx(this) });
      return f.apply(this, arguments);
    };
  });
  function W(target, opts) {
    const p = new Orig(target, opts);
    window.__seq.push({ t: performance.now(), k: "new", kind: p.kind, i: idx(p) });
    return p;
  }
  W.prototype = Orig.prototype;
  window.YT.Player = W;
})();
"""


def route(pg):
    with open(os.path.join(HERE, "fake_youtube.js")) as f:
        body = f.read() + RECORD
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=body))
    pg.route("**/gviz/tq*", lambda r: r.abort())  # no live sheet: the seeded saved list is the list


def wait_until(pg, js, ms=8000, arg=None):
    end = time.time() + ms / 1000
    while time.time() < end:
        if pg.evaluate(js, arg):
            return True
        pg.wait_for_timeout(100)
    return False


def send(pg, obj):
    pg.evaluate("(o)=>__receiver.send(JSON.stringify(o))", obj)


def seq(pg):
    return pg.evaluate("()=>window.__seq")


def mark(pg):
    return pg.evaluate("()=>window.__seq.length")


def calls(s, kind, name, i=None):
    return [e for e in s if e["k"] == "call" and e["kind"] == kind and e["n"] == name and (i is None or e["i"] == i)]


def news(s, kind):
    return [e for e in s if e["k"] == "new" and e["kind"] == kind]


def alive_music(s):
    return len(news(s, "music")) - len(calls(s, "music", "destroy"))


def cam_id(pg):
    return pg.evaluate("()=>__receiver.state.camId")


def events(pg, name):
    return [e["props"] for e in pg.evaluate("()=>__telemetry.queue()") if e["name"] == name]


def music_playing(pg):
    return pg.evaluate("()=>!!__yt.music() && __yt.music().state===1")


def goto_cam(pg, cid, ms=14000):
    send(pg, {"type": "cam", "id": cid})
    return wait_until(pg, "(c)=>__receiver.state.camId===c", ms, cid)


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    errs = []

    def open_page(web, params="", start_pool=8):
        """A receiver page with a seeded list (web: set of built-in cam ids that are web-only) and a pool of the first
        `start_pool` default cams. Returns (page, ids)."""
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        route(pg)
        pg.goto(base + "/css/receiver.css")
        ids = pg.evaluate("async(o)=>(await import(o+'/js/data.js')).CAMS.filter(c=>c.default).slice(0,%d).map(c=>c.id)" % start_pool, base)
        chosen = web(ids) if callable(web) else web
        seed(pg, base, chosen if isinstance(chosen, str) else list(chosen))
        pg.goto(base + "/receiver.html?debug=1&telemetry=1" + params)
        wait_until(pg, "()=>__receiver.state.camId && __yt.cam()", 10000)
        send(pg, {"type": "cams", "ids": ids})
        return pg, ids

    # ------------------------------------------------------------ 1. parsing
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    u = pg.evaluate(r'''async () => {
      const c = await import('./js/config.js');
      const head = 'youtube_id,name,in_rotation,timezone,cast\n';
      const rows = [['5B4LmH4JbnY','web-only'],['u7kCTaCX_J4',' Web-Only '],['VM18f-IIUTw','no'],['hlbh4P0Mz8M','yes'],['6OgYfTMOmhY',''],['il6iGt3CuiE','WEB ONLY'],['dOKOq-jU1b8','web-only-x']];
      const csv = head + rows.map(([id, v]) => `"${id}","N","TRUE","Asia/Tokyo","${v}"`).join('\n') + '\n';
      const cfg = c.buildConfig(csv, 'youtube_id,title\nnCtOCLv6eFY,M1\n');
      const web = Object.fromEntries(cfg.cams.map((x) => [x.id, [x.webOnly, x.castable]]));
      const saved = c.sanitize(JSON.parse(JSON.stringify(cfg)));
      const old = JSON.parse(JSON.stringify(cfg));
      old.cams.forEach((x) => delete x.webOnly);
      const oldClean = c.sanitize(old);
      const bare = c.sanitize({ cams: [{ id: '5B4LmH4JbnY', webOnly: true }, { id: 'u7kCTaCX_J4', webOnly: false }], mixes: cfg.mixes });
      const builtin = (await import('./js/data.js')).CAMS;
      return { web, savedWeb: Object.fromEntries(saved.cams.map((x) => [x.id, x.webOnly])), oldWeb: Object.fromEntries(oldClean.cams.map((x) => [x.id, x.webOnly])),
               bare: bare.cams.map((x) => x.webOnly), parse: [c.parseCastable('web-only'), c.parseCastable('no'), c.parseCastable('')],
               builtinAny: builtin.some((x) => x.webOnly !== false) };
    }''')
    w = u["web"]
    check("1: cast 'web-only' and ' Web-Only ' and 'WEB ONLY' set webOnly", w["5B4LmH4JbnY"][0] is True and w["u7kCTaCX_J4"][0] is True and w["il6iGt3CuiE"][0] is True, w)
    check("1: 'no', 'yes', blank and 'web-only-x' are not webOnly", not any(w[i][0] for i in ("VM18f-IIUTw", "hlbh4P0Mz8M", "6OgYfTMOmhY", "dOKOq-jU1b8")), w)
    check("1: web-only stays castable, no stays off the TV (parseCastable unchanged)", w["5B4LmH4JbnY"][1] is True and w["VM18f-IIUTw"][1] is False and u["parse"] == [True, False, True], u["parse"])
    check("1: the saved copy keeps webOnly", u["savedWeb"]["5B4LmH4JbnY"] is True and u["savedWeb"]["hlbh4P0Mz8M"] is False)
    check("1: an older saved list without the field derives it from castNote", u["oldWeb"]["5B4LmH4JbnY"] is True and u["oldWeb"]["u7kCTaCX_J4"] is True and u["oldWeb"]["VM18f-IIUTw"] is False, u["oldWeb"])
    check("1: a bare boolean is used when there is no note", u["bare"] == [True, False], u["bare"])
    check("1: built-in cams are not webOnly", u["builtinAny"] is False)
    # phone -> TV: the cams the phone sends (currentConfig) carry webOnly and castNote, and the receiver applies them
    sent = pg.evaluate(r'''async () => {
      const c = await import('./js/config.js');
      const d = await import('./js/data.js');
      const cams = d.CAMS.slice(0, 3).map((x, i) => ({ ...x, castNote: i === 0 ? 'web-only' : '', webOnly: i === 0 }));
      c.applyConfig({ cams, mixes: d.MIXES }, 'saved');
      return c.currentConfig().cams.slice(0, 2).map((x) => [x.webOnly, x.castNote]);
    }''')
    check("1: currentConfig (what cast.js sends to the TV) carries webOnly and castNote", sent == [[True, "web-only"], [False, ""]], sent)
    pg.close()
    pg, ids = open_page(set(), start_pool=4)
    cfg = pg.evaluate(r'''async () => { const d = await import('./js/data.js'); return { cams: d.CAMS.map((x, i) => i === 1 ? { ...x, castNote: 'web-only' } : { ...x, castNote: '' }).map(({ webOnly, ...x }) => x), mixes: d.MIXES }; }''')
    send(pg, {"type": "config", **cfg})  # castNote only, no webOnly field: the receiver derives it
    pg.wait_for_timeout(300)
    check("1: the phone's config message (castNote only) reaches the receiver as webOnly", pg.evaluate("async()=>{const d=await import('./js/data.js');return d.CAMS[1].webOnly===true && d.CAMS[0].webOnly===false}"))
    pg.close()

    # ------------------------------------------------------------ 2. regular cams leave the music alone
    pg, ids = open_page(set())
    check("2: first regular cam: the music player is created at once (before the cam is even PLAYING + 1s)", wait_until(pg, "()=>!!__yt.music()", 3000))
    check("2: music plays", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 8000))
    pg.wait_for_timeout(3000)  # the fade-in is over
    mi = pg.evaluate("()=>window.__yt.players.indexOf(__yt.music())")
    m = mark(pg)
    shown = [cam_id(pg)]
    for k in range(6):
        pg.evaluate("()=>__receiver.expireRotation()")
        if not wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 8000, shown[-1]):
            break
        shown.append(cam_id(pg))
        pg.wait_for_timeout(300)
    s = seq(pg)[m:]
    check("2: six regular rotations happened", len(shown) >= 7, shown)
    check("2: the music player is never destroyed", not calls(s, "music", "destroy"))
    check("2: no music setVolume ramp at all (volume never touched)", not calls(s, "music", "setVolume"))
    check("2: no new music player, the same object plays", not news(s, "music") and pg.evaluate("(i)=>window.__yt.players.indexOf(__yt.music())===i && __yt.music().state===1", mi))
    check("2: no mute, unMute or load call on the music", not calls(s, "music", "mute") and not calls(s, "music", "unMute") and not calls(s, "music", "loadVideoById"))
    check("2: no music_rebuild after the first one", len(events(pg, "music_rebuild")) == 1, events(pg, "music_rebuild"))
    pg.close()

    # ------------------------------------------------------------ 3 + 4. web-only cams and the transitions
    pg, ids = open_page(lambda ids: {ids[1], ids[2], ids[4]})  # R0 W1 W2 R3 W4 R5 R6 R7
    R0, W1, W2, R3, W4, R5 = ids[0], ids[1], ids[2], ids[3], ids[4], ids[5]
    goto_cam(pg, R0)
    wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 12000)
    pg.wait_for_timeout(3200)
    send(pg, {"type": "volume", "value": 40})
    pg.wait_for_timeout(500)
    pg.evaluate("()=>{__yt.music().time=77.7}")
    mix0 = pg.evaluate("()=>__receiver.state.mixId")
    m = mark(pg)
    n0 = len(news(seq(pg), "music"))
    goto_cam(pg, W1)  # regular -> web-only (c)
    s = seq(pg)[m:]
    old_i = news(seq(pg), "music")[-1]["i"]
    dest = calls(s, "music", "destroy", old_i)
    load = [e for e in calls(s, "cam", "loadVideoById") if e["a"] == [W1]]
    vals = [e["a"][0] for e in calls(s, "music", "setVolume", old_i)]
    check("3: regular -> web-only: the music faded out (ramp to 0)", len(vals) >= 6 and vals[-1] == 0 and all(a >= b for a, b in zip(vals, vals[1:])), vals)
    check("3: ... and was destroyed BEFORE the web-only cam loadVideoById", dest and load and dest[0]["t"] <= load[0]["t"])
    created = [e for e in s if e["k"] == "new" and e["kind"] == "music"]
    alive_at_load = 1 - len([d for d in calls(s, "music", "destroy") if d["t"] <= load[0]["t"]]) + len([c for c in created if c["t"] <= load[0]["t"]])
    check("4: no live music player while the web-only cam load is issued", alive_at_load == 0, alive_at_load)
    check("3: rebuilt after the cam PLAYING", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 12000, n0))
    s = seq(pg)[m:]
    ni = news(s, "music")[0]["i"]
    nload = calls(s, "music", "loadVideoById", ni)
    cam_play = [e for e in s if e["k"] == "state" and e["kind"] == "cam" and e["st"] == 1 and e["t"] >= load[0]["t"]]
    check("3: rebuilt at the saved position (floor 77) and mix", nload and nload[0]["a"] == [{"videoId": mix0, "startSeconds": 77}], nload and nload[0]["a"])
    check("3: the rebuild came at least 1.8s after the web-only cam PLAYING", cam_play and news(s, "music")[0]["t"] - cam_play[0]["t"] >= 1800)
    pg.wait_for_timeout(3000)
    check("4: one music player after regular -> web-only", alive_music(seq(pg)) == 1)
    # web-only -> web-only again still uses the handoff (W1 -> W2)
    # web-only -> regular (b): the music is gone while W2 loads, the regular cam must not delay the rebuild
    goto_cam(pg, W2)
    wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 14000)
    pg.wait_for_timeout(3000)
    # now tear down for a web-only cam (W4) and go regular right away, in the gap
    send(pg, {"type": "cam", "id": W4})
    wait_until(pg, "()=>!__yt.music()", 6000)
    n1 = len(news(seq(pg), "music"))
    m = mark(pg)
    t_send = pg.evaluate("()=>performance.now()")
    send(pg, {"type": "cam", "id": R5})
    check("4: web-only -> regular: the regular cam arrives", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, R5))
    check("4: the music is rebuilt promptly after the regular cam PLAYING", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 8000, n1))
    s = seq(pg)[m:]
    play = [e for e in s if e["k"] == "state" and e["kind"] == "cam" and e["st"] == 1]
    mnew = news(s, "music")
    check("4: ... within about 1.5s of the regular cam PLAYING (not the 2s web-only settle)", play and mnew and 0 <= mnew[0]["t"] - play[-1]["t"] <= 1500 or (play and mnew and mnew[0]["t"] - play[0]["t"] <= 1500), [e["t"] for e in play][:3] + [mnew and mnew[0]["t"]])
    pg.wait_for_timeout(3000)
    check("4: web-only -> regular: exactly one music player, none torn down again", alive_music(seq(pg)) == 1 and len(news(seq(pg), "music")) == n1 + 1)
    # superseded mid-load: web-only load in its fade-out, then a regular cam command; then regular, then web-only
    n2 = len(news(seq(pg), "music"))
    send(pg, {"type": "cam", "id": W1})
    pg.wait_for_timeout(700)  # inside the 1.7s fade-out
    send(pg, {"type": "cam", "id": R0})
    check("4: superseded web-only -> regular: the regular cam shows", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, R0))
    check("4: ... and the music returns", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 12000))
    pg.wait_for_timeout(3000)
    check("4: ... as exactly one player", alive_music(seq(pg)) == 1, alive_music(seq(pg)))
    send(pg, {"type": "cam", "id": R3})
    wait_until(pg, "(c)=>__receiver.state.camId===c", 8000, R3)
    pg.wait_for_timeout(800)
    n3 = len(news(seq(pg), "music"))
    send(pg, {"type": "cam", "id": W4})
    pg.wait_for_timeout(500)
    send(pg, {"type": "cam", "id": R5})  # superseded again, now mid fade-out of W4
    check("4: web-only superseded by regular again: the regular cam shows", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, R5))
    check("4: ... the music returns", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 12000))
    pg.wait_for_timeout(3000)
    check("4: ... exactly one player", alive_music(seq(pg)) == 1, alive_music(seq(pg)))
    # regular load superseded by a web-only one: teardown path, no overlap with the web-only load
    m = mark(pg)
    send(pg, {"type": "cam", "id": R0})
    pg.wait_for_timeout(250)
    send(pg, {"type": "cam", "id": W2})
    check("4: regular superseded by web-only: the web-only cam shows", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, W2))
    s = seq(pg)[m:]
    wl = [e for e in calls(s, "cam", "loadVideoById") if e["a"] == [W2]]
    al = alive_music(seq(pg)[:m]) + len([e for e in s if e["k"] == "new" and e["kind"] == "music" and wl and e["t"] <= wl[0]["t"]]) - len([e for e in calls(s, "music", "destroy") if wl and e["t"] <= wl[0]["t"]])
    check("4: no live music player when the web-only cam load was issued", wl and al == 0, al)
    check("4: the music returns after it", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 14000))
    pg.wait_for_timeout(3000)
    check("4: exactly one player at the end", alive_music(seq(pg)) == 1, alive_music(seq(pg)))
    pg.close()

    check("no page errors", not errs, errs[:3])
    b.close()

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
