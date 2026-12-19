"""BL-27 + BL-29: cam first, music after (production receiver, build 2026-12-19.52). Docs: docs/cast-music-handoff.md.
On the TV a live music YT.Player at the moment a cam loads stalls a web-only (SSDAI) cam; a fresh music player created
after the cam reached PLAYING coexists. Since BL-29 only web-only cams use the handoff, so this test seeds a saved list
in which EVERY cam is web-only (cast column "web-only"); tests/test_bl29_music_scope.py covers regular cams.
  1. order: the first cam is PLAYING before the music player is created, which follows 2s (>= 1.8s) after it.
  2. a later cam load: the music fades out (monotonic setVolume ramp to 0 over about 1.5 to 2s), is destroyed BEFORE
     camPlayer.loadVideoById, no music player exists during the cam load, a new one appears after cam PLAYING + 2s.
  3. position resume: loadVideoById with the same mix and startSeconds = floor(saved position); first volume 0, then a
     monotonic fade-in over about 2 to 3s ending exactly at the saved volume, then the mute state as before.
  4. fade-in interrupted: a phone volume change cancels the ramp and wins, mute stays muted, a pause cancels it.
  5. paused / muted music is destroyed without a fade-out; a paused feed rebuilds cued at the position, no playVideo.
  6. gap commands (mix, volume, mute, pause, ENDED) take effect on the rebuilt player; state keeps the mix and volume.
  7. fallback: a cam that never plays still gets its music at 10s after the cam load; also after a failCam/skip chain.
  8. retry once when the fresh player never reaches PLAYING, then give up without blocking cams.
  9. telemetry: music_rebuild once per cam load with the right reason, cam_lost_after_music, mix_started not duplicated,
     only enum/number properties.
Runs against tests/fake_youtube.js (WS_FAKE_YOUTUBE=1 style, with a recording layer added here). Real time, about 3 min.
Usage: test_cam_first_music.py BASE_URL"""
import json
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


# The recording layer: every player call (with a timestamp and the player index), every state change, every created
# player. window.__stall (cam ids, or __stallAll) keeps a cam BUFFERING with some media loaded (patient wait, never
# PLAYING); window.__musicStall does the same to the music player.
RECORD = r"""
;(function () {
  window.__seq = [];
  const P = window.YT.Player.prototype, Orig = window.YT.Player;
  const idx = (p) => window.__yt.players.indexOf(p);
  const stallLoad = P.loadVideoById, setState = P._set;
  P.loadVideoById = function (arg) {
    const id = typeof arg === "object" && arg ? arg.videoId : arg;
    const cam = this.kind === "cam" && (window.__stallAll || (window.__stall || []).includes(id));
    if (cam || (this.kind === "music" && window.__musicStall)) {
      this._rec("loadVideoById", arguments);
      this.vid = id;
      this.time = 0;
      if (cam) { window.__ytMedia = window.__ytMedia || {}; window.__ytMedia[id] = { loaded: 0.5, advance: 0 }; }
      this._set(3);
      return;
    }
    return stallLoad.apply(this, arguments);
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


events = []  # drained telemetry: the receiver keeps its pre-message buffer for 2 minutes only, so each part of this
consumed = {}  # test uses its own page (under 2 minutes) and drains it before closing
page_at = [0]  # start index of each receiver page in events (next_page appends after drain)


def drain(pg):
    q = pg.evaluate("()=>__telemetry.queue()")
    n = consumed.get(id(pg), 0)
    events.extend(q[n:])
    consumed[id(pg)] = len(q)


def evs(name):
    return [e["props"] for e in events if e["name"] == name]


def seq(pg):
    return pg.evaluate("()=>window.__seq")


def mark(pg):
    return pg.evaluate("()=>window.__seq.length")


def calls(s, kind, name, i=None):
    return [e for e in s if e["k"] == "call" and e["kind"] == kind and e["n"] == name and (i is None or e["i"] == i)]


def news(s, kind):
    return [e for e in s if e["k"] == "new" and e["kind"] == kind]


def send(pg, obj):
    pg.evaluate("(o)=>__receiver.send(JSON.stringify(o))", obj)


def state(pg):
    return pg.evaluate("()=>__receiver.state")


def music_alive(pg):
    return pg.evaluate("()=>!!__yt.music()")


def wait_music_playing(pg, ms=14000):
    return wait_until(pg, "()=>__yt.music() && __yt.music().state===1", ms)


def ramp_ok(vals, direction, last):
    """vals monotonic in `direction` (-1 down, +1 up), ends exactly at `last`, several steps."""
    if len(vals) < 6 or vals[-1] != last:
        return False
    return all((b - a) * direction >= 0 for a, b in zip(vals, vals[1:]))


with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    route(pg)
    seed(pg, base, "all")
    pg.goto(base + "/receiver.html?debug=1&telemetry=1")

    def next_page():
        """A fresh receiver page (own 2 minute telemetry buffer), music playing and settled."""
        global pg
        drain(pg)
        page_at.append(len(events))
        pg.close()
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        route(pg)
        seed(pg, base, "all")
        pg.goto(base + "/receiver.html?debug=1&telemetry=1")
        wait_until(pg, "()=>__receiver.state.camId && __yt.music() && __yt.music().state===1", 14000)
        pg.wait_for_timeout(3300)

    # ---- 1. order at start
    check("1: the cam player exists and the music player does not yet", wait_until(pg, "()=>!!__yt.cam()", 4000) and not music_alive(pg))
    check("1: first cam reaches PLAYING", wait_until(pg, "()=>__receiver.state.camId && __yt.cam().state===1", 8000))
    check("1: no music player right after the first cam is PLAYING", not music_alive(pg))
    check("1: the music player comes up and plays", wait_music_playing(pg, 8000))
    s = seq(pg)
    cam_play = [e for e in s if e["k"] == "state" and e["kind"] == "cam" and e["st"] == 1]
    m_new = news(s, "music")
    c_new = news(s, "cam")
    check("1: exactly one music player created, after the cam player", len(m_new) == 1 and c_new and c_new[0]["t"] < m_new[0]["t"])
    if cam_play and m_new:
        gap = m_new[0]["t"] - cam_play[0]["t"]
        check(f"1: music created about 2s after the cam PLAYING ({gap:.0f} ms)", 1800 <= gap <= 3200, gap)
    else:
        check("1: music created after cam PLAYING", False)
    loads = calls(s, "cam", "loadVideoById")
    check("1: the cam loaded before the music player existed", loads and m_new and loads[0]["t"] < m_new[0]["t"])
    first_vol = calls(s, "music", "setVolume")
    check("1: the first call on the fresh music player is setVolume(0)", [e for e in s if e["kind"] == "music" and e["k"] == "call"][0]["n"] == "setVolume" and first_vol[0]["a"] == [0])
    check("1: strip shows the rebuild count", "music: rebuilt 1 x" in pg.evaluate("()=>__receiverDebug.strip"))
    drain(pg)

    # ---- 2 + 3: a later cam load. Music at 123.4 s, volume 40.
    send(pg, {"type": "volume", "value": 40})
    wait_until(pg, "()=>__yt.music().getVolume()===40 && !__receiver.state.muted", 6000)  # fade-in finished or overridden
    pg.wait_for_timeout(3200)
    mix0 = state(pg)["mixId"]
    pg.evaluate("()=>{__yt.music().time=123.4}")
    cam0 = state(pg)["camId"]
    m = mark(pg)
    send(pg, {"type": "next"})
    check("2: next cam arrives", wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 12000, cam0))
    check("2: a fresh music player plays", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 14000, len(m_new)))
    pg.wait_for_timeout(3200)  # the fade-in
    s = seq(pg)[m:]
    old = news(seq(pg), "music")[0]["i"]
    vol_old = [e for e in calls(s, "music", "setVolume", old)]
    vals = [e["a"][0] for e in vol_old]
    dest = calls(s, "music", "destroy", old)
    cam_load = calls(s, "cam", "loadVideoById")
    check("2: the old music fades out: monotonic setVolume ramp ending at 0", ramp_ok(vals, -1, 0), vals)
    if vol_old:
        span = vol_old[-1]["t"] - vol_old[0]["t"]
        check(f"2: fade-out lasts about 1.5 to 2s ({span:.0f} ms)", 1300 <= span <= 2200, span)
    check("2: the old music is destroyed after its last setVolume", dest and vol_old and dest[0]["t"] >= vol_old[-1]["t"])
    check("2: the old music is destroyed BEFORE camPlayer.loadVideoById", dest and cam_load and dest[0]["t"] <= cam_load[0]["t"])
    # alive count at the cam load
    created = [e for e in s if e["k"] == "new" and e["kind"] == "music"]
    alive_at_load = 1 - len([d for d in calls(s, "music", "destroy") if d["t"] <= cam_load[0]["t"]]) + len([c for c in created if c["t"] <= cam_load[0]["t"]])
    check("2: no music player exists while the cam load is issued", alive_at_load == 0, alive_at_load)
    cam_play = [e for e in s if e["k"] == "state" and e["kind"] == "cam" and e["st"] == 1]
    check("2: the cam load starts within about 2s of the transition start", cam_load and cam_load[0]["t"] - s[0]["t"] <= 2300 if s else False)
    if cam_play and created:
        gap = created[0]["t"] - cam_play[0]["t"]
        check(f"2: the new music is created only after the new cam PLAYING + 2s ({gap:.0f} ms)", gap >= 1800, gap)
    else:
        check("2: new music created after cam PLAYING", False)
    # 3: position, volume, fade-in
    ni = created[0]["i"]
    nload = calls(s, "music", "loadVideoById", ni)
    check("3: first call on the rebuilt player is setVolume(0)", [e for e in s if e["kind"] == "music" and e["k"] == "call" and e["i"] == ni][0]["a"] == [0])
    check("3: same mix reloaded at the saved position (floor 123)", nload and nload[0]["a"] == [{"videoId": mix0, "startSeconds": 123}], nload and nload[0]["a"])
    check("3: setVolume(0) is before loadVideoById", calls(s, "music", "setVolume", ni)[0]["t"] <= nload[0]["t"])
    vin = calls(s, "music", "setVolume", ni)
    vals_in = [e["a"][0] for e in vin]
    check("3: fade-in is a monotonic ramp ending exactly at the saved volume 40", ramp_ok(vals_in, 1, 40), vals_in)
    if len(vin) > 2:
        span = vin[-1]["t"] - vin[1]["t"]
        check(f"3: fade-in lasts about 2 to 3s ({span:.0f} ms)", 1900 <= span <= 3300, span)
    un = calls(s, "music", "unMute", ni)
    check("3: unMute applied after the final setVolume", un and un[-1]["t"] >= vin[-1]["t"])
    st = state(pg)
    check("3: phone state kept the mix and volume", st["mixId"] == mix0 and st["volume"] == 40)
    drain(pg)

    # ---- 6. commands in the gap
    others = pg.evaluate("async()=>(await import('./js/data.js')).MIXES.map(m=>m.id)")
    cur = state(pg)["mixId"]
    other = [x for x in others if x != cur][0]
    other2 = [x for x in others if x not in (cur, other)][0]
    n_music = len(news(seq(pg), "music"))
    m = mark(pg)
    send(pg, {"type": "next"})
    check("6: the gap opens (no music player)", wait_until(pg, "()=>!__yt.music()", 6000))
    send(pg, {"type": "mix", "id": other})
    send(pg, {"type": "volume", "value": 25})
    st = state(pg)
    check("6: state keeps reporting the new mix and volume in the gap", st["mixId"] == other and st["volume"] == 25)
    check("6: musicReady is false in the gap (no player calls possible)", not music_alive(pg))
    check("6: rebuilt player plays the chosen mix", wait_until(pg, "(a)=>__yt.players.filter(p=>p.kind==='music').length>a[0] && __yt.music() && __yt.music().state===1 && __yt.music().vid===a[1]", 16000, [n_music, other]))
    s = seq(pg)[m:]
    ni = news(s, "music")[0]["i"]
    nload = calls(s, "music", "loadVideoById", ni)
    check("6: a changed mix starts at 0, not at the saved position", nload and nload[0]["a"] == [{"videoId": other, "startSeconds": 0}], nload and nload[0]["a"])
    pg.wait_for_timeout(3300)
    check("6: volume set in the gap is applied (ramp ends at 25)", pg.evaluate("()=>__yt.music().getVolume()") == 25)
    drain(pg)
    # mute and pause in a gap
    m = mark(pg)
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    wait_until(pg, "()=>!__yt.music()", 6000)
    send(pg, {"type": "mute", "value": True})
    send(pg, {"type": "pause", "value": True})
    check("6: gap mute and pause: rebuilt player is muted and paused", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && !!__yt.music()", 16000, n_music) and wait_until(pg, "()=>__yt.music().isMuted() && __yt.music().state===5", 4000))
    s = seq(pg)[m:]
    ni = news(s, "music")[0]["i"]
    check("6: gap pause: cued (no loadVideoById), no playVideo", calls(s, "music", "cueVideoById", ni) and not calls(s, "music", "loadVideoById", ni) and not calls(s, "music", "playVideo", ni))
    send(pg, {"type": "mute", "value": False})
    send(pg, {"type": "pause", "value": False})
    check("6: resume after the gap pause plays", wait_until(pg, "()=>__yt.music().state===1 && !__yt.music().isMuted()", 5000))
    pg.wait_for_timeout(500)
    drain(pg)
    # ENDED while the old player fades out is not lost
    cur = state(pg)["mixId"]
    m = mark(pg)
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    wait_until(pg, "()=>window.__seq.filter(e=>e.k==='call'&&e.kind==='music'&&e.n==='setVolume').length>0 && !!__yt.music()", 3000)
    pg.evaluate("()=>__yt.music()._set(0)")  # ENDED on the fading player
    check("6: ENDED during the handoff picks the next mix", wait_until(pg, "(c)=>__receiver.state.mixId!==c", 3000, cur))
    nxt = state(pg)["mixId"]
    check("6: the rebuilt player plays that next mix from 0", wait_until(pg, "(a)=>__yt.players.filter(p=>p.kind==='music').length>a[0] && __yt.music() && __yt.music().vid===a[1] && __yt.music().state===1", 16000, [n_music, nxt]))
    s = seq(pg)[m:]
    nl = calls(s, "music", "loadVideoById", news(s, "music")[0]["i"])
    check("6: ... with startSeconds 0", nl and nl[0]["a"] == [{"videoId": nxt, "startSeconds": 0}], nl and nl[0]["a"])
    pg.wait_for_timeout(3000)
    # a phone pick during the fade-out wins over a late ENDED of the fading player
    cur = state(pg)["mixId"]
    pick = [x for x in others if x != cur][-1]
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    wait_until(pg, "()=>window.__seq.filter(e=>e.k==='call'&&e.kind==='music'&&e.n==='setVolume').length>0 && !!__yt.music()", 3000)
    send(pg, {"type": "mix", "id": pick})
    pg.evaluate("()=>{const m=__yt.music(); if (m) m._set(0)}")  # a late ENDED from the old selection
    pg.wait_for_timeout(300)
    check("6: a late ENDED of the fading player does not override the phone's mix pick", state(pg)["mixId"] == pick, state(pg)["mixId"])
    check("6: the pick plays after the handoff", wait_until(pg, "(a)=>__yt.players.filter(p=>p.kind==='music').length>a[0] && __yt.music() && __yt.music().vid===a[1] && __yt.music().state===1", 16000, [n_music, pick]))
    pg.wait_for_timeout(3000)
    drain(pg)

    next_page()
    # ---- 4. fade-in interruptions: volume wins, mute stays, pause cancels
    def cycle_to_ramp(label):
        c = state(pg)["camId"]
        n = len(news(seq(pg), "music"))
        send(pg, {"type": "next"})
        ok = wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && __yt.music() && __yt.music().state===1", 16000, n)
        check(f"4/{label}: rebuilt music reached PLAYING", ok)
        return ok

    if cycle_to_ramp("volume"):
        pg.wait_for_timeout(700)
        mi = pg.evaluate("()=>__yt.players.indexOf(__yt.music())")
        send(pg, {"type": "volume", "value": 20})
        pg.wait_for_timeout(3500)
        v = [e["a"][0] for e in calls(seq(pg), "music", "setVolume", mi)]
        check("4: phone volume during the ramp ends at 20 and the ramp stopped", v[-1] == 20 and pg.evaluate("()=>__yt.music().getVolume()") == 20 and v.count(20) >= 1, v)
        check("4: no ramp step after the volume change", v[v.index(20):].count(20) == len(v[v.index(20):]), v)
    drain(pg)
    if cycle_to_ramp("mute"):
        pg.wait_for_timeout(700)
        mi = pg.evaluate("()=>__yt.players.indexOf(__yt.music())")
        send(pg, {"type": "mute", "value": True})
        pg.wait_for_timeout(3500)
        s = seq(pg)
        check("4: mute during the ramp stays muted (no later unMute)", pg.evaluate("()=>__yt.music().isMuted()") and not [e for e in calls(s, "music", "unMute", mi) if e["t"] > calls(s, "music", "mute", mi)[-1]["t"]])
        send(pg, {"type": "mute", "value": False})
    drain(pg)
    pg.wait_for_timeout(500)
    if cycle_to_ramp("pause"):
        pg.wait_for_timeout(700)
        mi = pg.evaluate("()=>__yt.players.indexOf(__yt.music())")
        send(pg, {"type": "pause", "value": True})
        n1 = len(calls(seq(pg), "music", "setVolume", mi))
        pg.wait_for_timeout(3500)
        n2 = len(calls(seq(pg), "music", "setVolume", mi))
        check("4: a pause cancels the fade-in (no more setVolume steps)", n2 == n1, [n1, n2])
        check("4: the music is paused", pg.evaluate("()=>__yt.music().state")==2)
        # ---- 5. paused feed: destroyed without a fade, rebuilt cued at the position, no playVideo
        pg.evaluate("()=>{__yt.music().time=250.9}")
        mix_p = state(pg)["mixId"]
        m = mark(pg)
        t_send = pg.evaluate("()=>performance.now()")
        send(pg, {"type": "next"})
        check("5: cam changes while paused", wait_until(pg, "()=>!__receiver.state.paused===false && !!__receiver.state.camId", 5000))
        check("5: a rebuilt music player appears", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && !!__yt.music()", 14000, len(news(seq(pg), "music"))))
        pg.wait_for_timeout(600)
        s = seq(pg)[m:]
        old_i = mi
        dest = calls(s, "music", "destroy", old_i)
        check("5: paused music is destroyed at once with no fade-out", dest and dest[0]["t"] - t_send < 600 and not [e for e in calls(s, "music", "setVolume", old_i)], dest and dest[0]["t"] - t_send)
        ni = news(s, "music")[0]["i"]
        cue = calls(s, "music", "cueVideoById", ni)
        check("5: rebuilt player is cued at the saved position (floor 250)", cue and cue[0]["a"] == [{"videoId": mix_p, "startSeconds": 250}], cue and cue[0]["a"])
        check("5: no loadVideoById and no playVideo on the rebuilt player", not calls(s, "music", "loadVideoById", ni) and not calls(s, "music", "playVideo", ni))
        check("5: the first call on it is setVolume(0), the saved volume is set for the later resume", [e for e in s if e["kind"] == "music" and e["k"] == "call" and e["i"] == ni][0]["a"] == [0] and pg.evaluate("()=>__yt.music().getVolume()") == 20)
        check("5: it stays paused", pg.evaluate("()=>__yt.music().state") in (2, 5) and state(pg)["paused"] is True)
        send(pg, {"type": "pause", "value": False})
        check("5: resume plays the rebuilt player", wait_until(pg, "()=>__yt.music().state===1", 4000))
    drain(pg)

    # ---- 5b. muted music: destroyed without a fade
    send(pg, {"type": "mute", "value": True})
    pg.wait_for_timeout(500)
    mi = pg.evaluate("()=>__yt.players.indexOf(__yt.music())")
    m = mark(pg)
    t_send = pg.evaluate("()=>performance.now()")
    send(pg, {"type": "next"})
    check("5b: muted music is rebuilt", wait_until(pg, "(i)=>__yt.music() && __yt.players.indexOf(__yt.music())>i", 16000, mi))
    s = seq(pg)[m:]
    dest = calls(s, "music", "destroy", mi)
    check("5b: muted music is destroyed at once with no fade-out", dest and dest[0]["t"] - t_send < 600 and not calls(s, "music", "setVolume", mi), dest and dest[0]["t"] - t_send)
    check("5b: the rebuilt player stays muted", pg.evaluate("()=>__yt.music().isMuted()") and state(pg)["muted"] is True)
    send(pg, {"type": "mute", "value": False})
    wait_music_playing(pg, 10000)
    pg.wait_for_timeout(3000)
    drain(pg)

    # ---- 9a. cam_lost_after_music: the cam dies right after a rebuild
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n", 16000, n_music)
    pg.evaluate("()=>__yt.cam()._set(2)")  # the cam stops (PAUSED) while its music joined
    pg.wait_for_timeout(8000)
    drain(pg)
    lost = evs("cam_lost_after_music")
    check("9: cam_lost_after_music fired exactly once for the dead cam", len(lost) == 1, lost)
    if lost:
        check("9: cam_lost_after_music carries cam_id, mix_id, ms_after_rebuild (>= 6s), mode", set(lost[0]) >= {"cam_id", "mix_id", "ms_after_rebuild", "mode"} and lost[0]["ms_after_rebuild"] >= 6000 and lost[0]["mode"] == "cast", lost[0])
    pg.evaluate("()=>__yt.cam().playVideo()")
    pg.wait_for_timeout(500)

    # ---- 7. fallback: the cam never plays
    next_page()
    target = pg.evaluate("async()=>{const c=(await import('./js/data.js')).CAMS.filter(c=>c.castable!==false).map(c=>c.id); return c.filter(i=>i!==__receiver.state.camId)[7]}")
    pg.evaluate("(t)=>{window.__stall=[t]}", target)
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "cam", "id": target})
    check("7: stalled cam load issued", wait_until(pg, "(t)=>window.__seq.some(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===t)", 6000, target))
    ok = wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n", 16000, n_music)
    s = seq(pg)
    cl = [e for e in s if e["k"] == "call" and e["kind"] == "cam" and e["n"] == "loadVideoById" and e["a"][0] == target][-1]
    mn = news(s, "music")[-1]
    check("7: the music is rebuilt by the fallback", ok)
    d = mn["t"] - cl["t"]
    check(f"7: ... 10s after the cam load ({d:.0f} ms)", 9500 <= d <= 11500, d)
    check("7: the stalled cam was still pending (never PLAYING)", state(pg)["camId"] != target)
    drain(pg)
    check("7: music_rebuild reason fallback", evs("music_rebuild")[-1]["reason"] == "fallback" and evs("music_rebuild")[-1]["cam_ms"] is None, evs("music_rebuild")[-1])
    # a late error 5 on the still pending cam: the reload waits for the music (fade out, destroy) and never runs beside it
    wait_music_playing(pg, 8000)
    m = mark(pg)
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:5})")
    ok = wait_until(pg, "(t)=>window.__seq.filter(e=>e.k==='call'&&e.kind==='cam'&&e.n==='loadVideoById'&&e.a[0]===t).length>=2", 9000, target)
    check("7: the error 5 reload of the pending cam is issued", ok)
    s = seq(pg)[m:]
    reload_ = calls(s, "cam", "loadVideoById")
    mdest = calls(s, "music", "destroy")
    check("7: the music was destroyed BEFORE the error 5 reload (no live music player at the reload)", reload_ and mdest and mdest[0]["t"] <= reload_[0]["t"], [len(reload_), len(mdest)])
    # a skip chain: the stalled cam is failed (error), the next one stalls too, one shared 10s deadline
    pg.evaluate("()=>{window.__stall=[]; window.__stallAll=true}")
    send(pg, {"type": "next"})
    wait_until(pg, "()=>!__yt.music()", 6000)
    n_music = len(news(seq(pg), "music"))
    pg.wait_for_timeout(2500)
    s0 = seq(pg)
    cl1 = [e for e in s0 if e["k"] == "call" and e["kind"] == "cam" and e["n"] == "loadVideoById"][-1]
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:100})")  # failCam: skip to the next cam
    ok = wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n", 16000, n_music)
    mn = news(seq(pg), "music")[-1]
    d = mn["t"] - cl1["t"]
    check(f"7: after a failCam/skip the music still returns by the shared 10s fallback ({d:.0f} ms)", ok and 9000 <= d <= 11800, d)
    pg.evaluate("()=>{window.__stallAll=false}")
    send(pg, {"type": "next"})
    check("7: a good cam after the stall brings the music back as usual", wait_until(pg, "()=>__receiver.state.camId && __yt.cam().state===1", 10000) and wait_music_playing(pg, 12000))
    pg.wait_for_timeout(3000)
    drain(pg)

    # ---- 8. a newer cam load before the fresh player ever played keeps the saved position
    next_page()
    pg.evaluate("()=>{__yt.music().time=77.7}")
    pg.evaluate("()=>{window.__musicStall=true}")
    n_music = len(news(seq(pg), "music"))
    send(pg, {"type": "next"})
    check("8: a first attempt is created (it never plays)", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n && !!__yt.music()", 16000, n_music))
    pg.wait_for_timeout(300)
    send(pg, {"type": "next"})  # a newer cam load while that player never played
    pg.evaluate("()=>{window.__musicStall=false}")
    check("8: the next player is created", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>n+1 && !!__yt.music()", 16000, n_music))
    check("8: the rebuilt player loads its mix", wait_until(pg, "()=>__yt.music().calls.some(c=>c[0]==='loadVideoById')", 3000))
    ld = pg.evaluate("()=>__yt.music().calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1].startSeconds)")
    check("8: ... at 77 (the saved position survives the unplayed attempt), not 0", ld and ld[0] == 77, ld)
    wait_music_playing(pg, 8000)
    pg.wait_for_timeout(3000)
    # ---- 8b. retry once, then give up without blocking the cam
    pg.evaluate("()=>{window.__musicStall=true}")
    m = mark(pg)
    n_music = len(news(seq(pg), "music"))
    c0 = state(pg)["camId"]
    send(pg, {"type": "next"})
    check("8: the cam still commits while the music cannot play", wait_until(pg, "(c)=>__receiver.state.camId && __receiver.state.camId!==c", 12000, c0))
    check("8: the music is retried once (two fresh players, the first destroyed)", wait_until(pg, "(n)=>__yt.players.filter(p=>p.kind==='music').length>=n+2", 22000, n_music))
    check("8: the second failure gives up (music_rebuild_failed)", wait_until(pg, "()=>__telemetry.queue().some(e=>e.name==='music_rebuild_failed')", 14000))
    s = seq(pg)[m:]
    created = news(s, "music")
    d = calls(s, "music", "destroy")
    check("8: exactly two attempts, both destroyed, none left alive", len(created) == 2 and len(d) >= 2 and not music_alive(pg), [len(created), len(d)])
    if len(created) == 2:
        gap = created[1]["t"] - created[0]["t"]
        check(f"8: the retry comes about 8s after the first attempt ({gap:.0f} ms)", 7500 <= gap <= 9500, gap)
    drain(pg)
    fail = evs("music_rebuild_failed")
    check("8: music_rebuild_failed carries cam_id, mix_id, attempts 2", fail and fail[-1]["attempts"] == 2 and fail[-1]["cam_id"] and fail[-1]["mix_id"], fail)
    check("8: music_rebuild reason retry was reported", any(e["reason"] == "retry" for e in evs("music_rebuild")))
    # the next cam cycle works as usual
    pg.evaluate("()=>{window.__musicStall=false}")
    send(pg, {"type": "next"})
    check("8: the next cam load starts a new cycle and the music returns", wait_music_playing(pg, 16000))
    pg.wait_for_timeout(2000)
    drain(pg)

    # ---- 9. telemetry accounting
    rebuilds = evs("music_rebuild")
    reasons = [e["reason"] for e in rebuilds]
    check("9: reasons seen: start, cam_playing, fallback and retry", "start" in reasons and "cam_playing" in reasons and "fallback" in reasons and "retry" in reasons, reasons)
    SUPER = {"app", "build", "surface", "device_class", "cast_state", "environment", "test", "$geoip_disable", "locale_region"}  # added to every event
    allowed = {"reason", "gap_ms", "resumed_s", "mix_id", "cam_id", "cam_ms", "mode"}
    check("9: music_rebuild carries only the allowed fields", all(allowed <= set(e) and not (set(e) - allowed - SUPER) for e in rebuilds), rebuilds[:1])
    import re
    ENUMS = {"cast", "start", "cam_playing", "fallback", "retry"}
    def clean(e):
        own = {k: v for k, v in e.items() if k in allowed | {"attempts", "ms_after_rebuild"}}
        return all(v is None or isinstance(v, (int, float, bool)) or (isinstance(v, str) and (v in ENUMS or re.fullmatch(r"[A-Za-z0-9_-]{11}", v))) for v in own.values())
    check("9: no free text (every own value is an enum, an 11 character video id or a number)", all(clean(e) for e in rebuilds + evs("cam_lost_after_music") + evs("music_rebuild_failed")))
    check("9: reasons are only the documented enum", set(reasons) <= {"cam_playing", "fallback", "start", "retry"}, reasons)
    r2 = [e for e in rebuilds if e["reason"] == "cam_playing" and e["resumed_s"] == 123]
    check("9: a rebuild reported the resumed position (123 s)", bool(r2))
    check("9: cam_ms and gap_ms are numbers for a cam_playing rebuild", all(isinstance(e["gap_ms"], int) and (e["cam_ms"] is None or isinstance(e["cam_ms"], int)) for e in rebuilds), rebuilds[:2])
    # Scope to one receiver page. evs() concatenates telemetry across next_page() refreshes, and a new
    # page's first start rebuild can reuse the previous page's last cam id; that is not two rebuilds on one load.
    cuts = page_at + [len(events)]
    per_page_ok = True
    for lo, hi in zip(cuts, cuts[1:]):
        # Keep fallback rebuilds (a different cam load) in the sequence, but drop retry (same cam load) so A:start -> A:retry -> A:cam_playing still fails.
        rb = [(e["props"]["cam_id"], e["props"]["reason"]) for e in events[lo:hi] if e["name"] == "music_rebuild" and e["props"]["reason"] != "retry"]
        if any(a[0] == b[0] and a[1] in ("cam_playing", "start") and b[1] in ("cam_playing", "start") for a, b in zip(rb, rb[1:])):
            per_page_ok = False
    check("9: never two cam_playing/start rebuilds in a row for one cam load", per_page_ok, [(e["cam_id"][:4], e["reason"], e["cam_ms"], e["gap_ms"]) for e in rebuilds])
    started = evs("mix_started")
    check("9: mix_started fires per mix selection, not per rebuild (fewer than the rebuilds)", len(started) < len(rebuilds), [len(started), len(rebuilds)])
    check("9: mix_started: one per page start (4), one per phone mix pick (2) and ENDED next (1): 7, never one per rebuild", len(started) == 7, [e["mix_id"] for e in started])
    check("9: no page errors, nothing left the page", not errs and not telemetry_guard.hits, errs[:2])
    telemetry_guard.assert_no_leaks()
    b.close()

print("FAILS:", fails, flush=True)
sys.exit(1 if fails else 0)
