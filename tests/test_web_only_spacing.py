"""BL-30 rotation spacing (production receiver, build 2026-12-12.41): automatic rotation and skip-on-failure never put two
web-only cams back to back; an all web-only pool still rotates; manual cam picks and next/prev presses are honored
literally; with the only regular cam failed the web-only rotation goes on. Docs: docs/cast-music-handoff.md.
Usage: test_web_only_spacing.py BASE_URL"""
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

    # ------------------------------------------------------------ 6. spacing
    def run_rotations(pg, n):
        out = [cam_id(pg)]
        for _ in range(n):
            pg.evaluate("()=>__receiver.expireRotation()")
            if not wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 12000, out[-1]):
                break
            out.append(cam_id(pg))
        return out

    # list order: W W R W W R W R  (adjacent web-only cams in the pool order)
    pattern = [1, 1, 0, 1, 1, 0, 1, 0]
    pg, ids = open_page(lambda ids: {i for i, f in zip(ids, pattern) if f})
    web = {i for i, f in zip(ids, pattern) if f}
    goto_cam(pg, ids[0])
    out = run_rotations(pg, 16)
    adj = [(a, b) for a, b in zip(out, out[1:]) if a in web and b in web]
    check("6: 16 ordered automatic rotations ran", len(out) >= 17, len(out))
    check("6: never two web-only cams back to back (ordered)", not adj, adj)
    check("6: regular cams and web-only cams both appear", any(i in web for i in out) and any(i not in web for i in out))
    # random starts (shuffle of where the rotation begins)
    bad = []
    for start in (ids[3], ids[1]):
        goto_cam(pg, start)
        o = run_rotations(pg, 6)
        bad += [(a, b) for a, b in zip(o, o[1:]) if a in web and b in web]
    check("6: ... from other start cams too", not bad, bad)
    # manual picks honored
    goto_cam(pg, ids[0])
    check("6: a manual remote pick of a web-only cam right after a web-only cam is honored", goto_cam(pg, ids[1]))
    check("6: ... again (web-only after web-only)", goto_cam(pg, ids[3]) and goto_cam(pg, ids[4]))
    goto_cam(pg, ids[0])
    send(pg, {"type": "next"})  # W0 -> W1 literally
    check("6: the next button is literal (web-only to web-only)", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[1]))
    send(pg, {"type": "prev"})
    check("6: the prev button is literal", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[0]))
    # skip on failure after a web-only cam: W3 shown, next automatic pick W4 would be web-only -> R5
    goto_cam(pg, ids[2])  # R
    send(pg, {"type": "cam", "id": ids[3]})
    wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[3])
    pg.evaluate("()=>__receiver.expireRotation()")  # automatic: from W3, the next regular cam, which is R5 (W4 skipped)
    check("6: the automatic pick after a web-only cam skips the web-only neighbour", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[5]), cam_id(pg))
    # failure: a web-only cam loading is failed by the player; the skip lands on a regular cam
    goto_cam(pg, ids[2])
    pg.evaluate("(t)=>{window.__stall=[t]}", ids[3])
    m = mark(pg)
    pg.evaluate("()=>__receiver.expireRotation()")  # automatic from R2: next is W3 (web-only after regular is fine)
    wait_until(pg, "(a)=>window.__seq.slice(a[1]).some(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===a[0])", 8000, [ids[3], m])
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:100})")  # W3 fails: skip, its neighbour W4 is web-only
    check("6: skip on failure after a web-only cam lands on a regular cam", wait_until(pg, "(c)=>__receiver.state.camId===c", 20000, ids[5]), cam_id(pg))
    pg.evaluate("()=>{window.__stall=[]}")
    pg.close()

    # a pool of ONLY web-only cams still rotates
    pg, ids = open_page("all", start_pool=5)
    goto_cam(pg, ids[0])
    out = run_rotations(pg, 6)
    check("6: an all web-only pool still rotates (never stuck)", len(out) >= 7 and len(set(out)) >= 4, out)
    check("6: ... in list order", out[:4] == ids[:4], out[:4])
    pg.close()
    # one regular cam in a web-only pool, then it fails: back to web-only rotation
    pg, ids = open_page(lambda ids: {i for i in ids if i != ids[2]}, start_pool=5)
    goto_cam(pg, ids[1])
    pg.evaluate("()=>__receiver.expireRotation()")
    check("6: a single regular cam is found past web-only cams (W1 -> R2)", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[2]), cam_id(pg))
    pg.evaluate("()=>__receiver.expireRotation()")
    check("6: and rotation goes on (R2 -> W3)", wait_until(pg, "(c)=>__receiver.state.camId===c", 12000, ids[3]), cam_id(pg))
    pg.evaluate("(t)=>{window.__stall=[t]}", ids[2])
    goto_cam(pg, ids[1])
    m = mark(pg)
    pg.evaluate("()=>__receiver.expireRotation()")  # auto pick R2: it stalls ... fails
    wait_until(pg, "(a)=>window.__seq.slice(a[1]).some(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===a[0])", 8000, [ids[2], m])
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:100})")
    check("6: the only regular cam failed: web-only cams still rotate (W1 -> W3)", wait_until(pg, "(c)=>__receiver.state.camId===c", 20000, ids[3]), cam_id(pg))
    pg.close()

    check("no page errors", not errs, errs[:3])
    b.close()

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
