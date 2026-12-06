"""BL-29 safety net (production receiver, build 2026-12-06.39): a REGULAR cam that stalls with a live music player (load
timeout, then no_media_fast_fail): the music is faded out and destroyed, the cam is retried exactly once, the music returns;
the retry stalling too goes to the normal skip and the music still returns; one music_fallback event each; a web-only cam
never uses it. Docs: docs/cast-music-handoff.md. Usage: test_bl29_safety_net.py BASE_URL"""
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

    # ------------------------------------------------------------ 5. safety net
    def sn_page(web=set(), signal="timeout"):
        params = "&camPatientMs=4000" if signal == "timeout" else "&camNoMediaMs=3000"
        pg, ids = open_page(web, params)
        goto_cam(pg, ids[0])
        wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 14000)
        pg.wait_for_timeout(3000)
        if signal == "nomedia":
            pg.evaluate("()=>{window.__stallLoaded=0}")
        return pg, ids

    for signal in ("timeout", "nomedia"):
        pg, ids = sn_page(signal=signal)
        target = ids[1]
        pg.evaluate("(t)=>{window.__stallTimes[t]=1}", target)  # stalls once, the retry plays
        mi = pg.evaluate("()=>window.__yt.players.indexOf(__yt.music())")
        m = mark(pg)
        n0 = len(news(seq(pg), "music"))
        send(pg, {"type": "next"})
        check(f"5/{signal}: the regular cam is retried and plays", wait_until(pg, "(c)=>__receiver.state.camId===c", 30000, target))
        s = seq(pg)[m:]
        loads = [e for e in calls(s, "cam", "loadVideoById") if e["a"] == [target]]
        check(f"5/{signal}: the cam was loaded exactly twice (one retry)", len(loads) == 2, len(loads))
        dest = calls(s, "music", "destroy", mi)
        vals = [e["a"][0] for e in calls(s, "music", "setVolume", mi)]
        check(f"5/{signal}: the music was faded out and destroyed before the retry", dest and len(loads) == 2 and dest[0]["t"] <= loads[1]["t"] and vals and vals[-1] == 0, vals)
        check(f"5/{signal}: the first (stalled) load ran next to the live music", loads and not [d for d in dest if d["t"] <= loads[0]["t"]])
        check(f"5/{signal}: the music comes back as exactly one player", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 16000, n0) and alive_music(seq(pg)) == 1)
        pg.wait_for_timeout(500)
        fb = events(pg, "music_fallback")
        check(f"5/{signal}: one music_fallback event, outcome recovered", len(fb) == 1 and fb[0]["outcome"] == "recovered" and fb[0]["cam_id"] == target, fb)
        check(f"5/{signal}: its why is an enum", fb and fb[0]["why"] in ("load_timeout", "no_media_fast_fail"), fb)
        check(f"5/{signal}: no cam_failed for the recovered cam", not [e for e in events(pg, "cam_failed") if e.get("cam_id") == target])
        pg.close()

    # the retry stalls too: normal skip, music still returns
    pg, ids = sn_page()
    target = ids[1]
    pg.evaluate("(t)=>{window.__stall=[t]}", target)
    mi = pg.evaluate("()=>window.__yt.players.indexOf(__yt.music())")
    m = mark(pg)
    n0 = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    check("5/both: the second stall skips to the next cam", wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c.a && __receiver.state.camId!==c.b", 40000, {"a": ids[0], "b": target}))
    s = seq(pg)[m:]
    loads = [e for e in calls(s, "cam", "loadVideoById") if e["a"] == [target]]
    check("5/both: the stalled cam was loaded exactly twice, never a third time", len(loads) == 2, len(loads))
    check("5/both: the cam was failed through the normal path", len([e for e in events(pg, "cam_failed") if e.get("cam_id") == target]) == 1)
    check("5/both: the music returns (one player)", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 16000, n0) and alive_music(seq(pg)) == 1)
    pg.wait_for_timeout(500)
    fb = events(pg, "music_fallback")
    check("5/both: one music_fallback event, outcome failed", len(fb) == 1 and fb[0]["outcome"] == "failed", fb)
    pg.close()

    # a web-only cam never uses the safety net
    pg, ids = open_page(lambda ids: {ids[1]}, "&camPatientMs=4000")
    goto_cam(pg, ids[0])
    wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 14000)
    pg.wait_for_timeout(3000)
    pg.evaluate("(t)=>{window.__stall=[t]}", ids[1])
    m = mark(pg)
    send(pg, {"type": "cam", "id": ids[1]})
    check("5/web: the stalled web-only cam is skipped normally", wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c.a && __receiver.state.camId!==c.b", 30000, {"a": ids[0], "b": ids[1]}))
    s = seq(pg)[m:]
    check("5/web: loaded once (no safety-net retry)", len([e for e in calls(s, "cam", "loadVideoById") if e["a"] == [ids[1]]]) == 1)
    check("5/web: no music_fallback event", not events(pg, "music_fallback"))
    check("5/web: the music still comes back", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 16000) and alive_music(seq(pg)) == 1)
    pg.close()


    # Codex review fixes: (1) an error 5 reload of a regular cam leaves the live music alone
    pg, ids = sn_page()
    mi = pg.evaluate("()=>window.__yt.players.indexOf(__yt.music())")
    m = mark(pg)
    pg.evaluate("(t)=>{window.__stall=[t]}", ids[1])  # the cam stays pending, so the error 5 belongs to its load
    send(pg, {"type": "next"})
    wait_until(pg, "(a)=>window.__seq.slice(a[1]).some(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===a[0])", 6000, [ids[1], m])
    pg.wait_for_timeout(1700)
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:5})")
    wait_until(pg, "(a)=>window.__seq.slice(a[1]).filter(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===a[0]).length>=2", 8000, [ids[1], m])
    s = seq(pg)[m:]
    check("5/err5: a regular cam's error 5 reload ran (second load)", len([e for e in calls(s, "cam", "loadVideoById") if e["a"] == [ids[1]]]) == 2)
    check("5/err5: the music was not touched (no destroy, no volume ramp)", not calls(s, "music", "destroy") and not calls(s, "music", "setVolume"))
    pg.close()
    # (2) a list update that marks the loading cam web-only during the blackout makes the load use the handoff
    pg, ids = sn_page()
    m = mark(pg)
    send(pg, {"type": "next"})
    cfg = pg.evaluate("async(t)=>{const d=await import('./js/data.js');return {cams:d.CAMS.map(c=>({...c,castNote:c.id===t?'web-only':'',webOnly:c.id===t})),mixes:d.MIXES}}", ids[1])
    send(pg, {"type": "config", **cfg})
    check("5/flip: the reclassified cam shows", wait_until(pg, "(c)=>__receiver.state.camId===c", 20000, ids[1]))
    s = seq(pg)[m:]
    ld = [e for e in calls(s, "cam", "loadVideoById") if e["a"] == [ids[1]]]
    dest = calls(s, "music", "destroy")
    check("5/flip: the music was destroyed before that cam's load (no live music beside a web-only cam)", ld and dest and dest[0]["t"] <= ld[0]["t"])
    check("5/flip: the music returns as one player", wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 16000) and alive_music(seq(pg)) == 1)
    pg.close()

    check("no page errors", not errs, errs[:3])
    b.close()

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
