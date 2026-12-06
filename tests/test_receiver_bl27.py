"""BL-27 TV variant experiment receiver (receiver-bl27.html, js/receiver-bl27.js; docs/cast-bl27-experiment.md).
For the test Cast app CEB296EE only. Checks:
  (a) each variant builds its player with the right host and origin: A, C, E youtube.com and no origin; D
      youtube-nocookie plus origin; B adds a youtube-nocookie music player with origin (production's music vars, 356x200)
      before the cam; only one cam player is alive at a time; E builds a new player per cam (with its videoId);
  (b) the run order is A..E x the 5 cams; ?variant=, ?vid= and ?slotMs= work; the summary grid has the right cells when
      cams play, stall and error (driven through the fake YouTube hooks) and a tally per variant;
  (c) the strip shows variant, cam x of y, id, state, loaded fraction, verdict, first PLAYING, last error and quality;
  (d) C loads with suggestedQuality hd720 and calls setPlaybackQuality once only if not playing at 4s; E nudges
      playVideo once at 3.5s only if not playing;
  (e) CAF mode: as CEB296EE (STRING namespace, listener after start, getState answered with configured:true, cam and
      mix commands ignored, stop stops); as any other app id: WRONG APP, no player, no replies, then stop;
  (f) production files, the SSDAI experiment and vercel.json are byte-identical to the origin/main fork point, the page
      has the referrer meta, telemetry events carry exp:bl27, and no new files contain an em dash.
Fake YouTube (tests/fake_youtube.js), mocked CAF (tests/mock_caf_receiver.js); telemetry_guard aborts the real
telemetry hosts. Usage: test_receiver_bl27.py BASE_URL"""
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
FAKE_YT = open(os.path.join(HERE, "fake_youtube.js")).read()
CAF = open(os.path.join(HERE, "mock_caf_receiver.js")).read()
PATCH = """
;(function () {
  const P = window.YT.Player.prototype, load = P.loadVideoById, set = P._set, cur = P.getCurrentTime;
  P.loadVideoById = function (arg) {
    const want = typeof arg === 'object' && arg ? arg.videoId : arg;
    const err = (window.__errVids || []).includes(want);
    if (err) setTimeout(() => this.vid === want && this.opts.events.onError({ data: 150, target: this }), 250);
    if (!err && !(window.__stallVids || []).includes(want)) return load.apply(this, arguments);
    this._rec('loadVideoById', arguments);
    this.vid = want;
    this.time = 0;
    this._set(3);
  };
  P._set = function (st) {
    if (st === 1 && this.state !== 1) this._playAt = Date.now();
    if (st !== 1 && this.state === 1 && this._playAt) this.time += (Date.now() - this._playAt) / 1000;
    return set.apply(this, arguments);
  };
  P.getCurrentTime = function () {
    if (this.state === 1 && this._playAt) return this.time + (Date.now() - this._playAt) / 1000;
    return cur.apply(this, arguments);
  };
  const rec = P._rec, setter = P._set;
  window.__ord = [];
  P._rec = function (name) { window.__ord.push([Date.now(), this.kind + ':' + name]); return rec.apply(this, arguments); };
  P._set = function (st) { window.__ord.push([Date.now(), this.kind + ':state' + st]); return setter.apply(this, arguments); };
  P.setPlaybackQuality = function () { this._rec('setPlaybackQuality', arguments); };
  P.getPlaybackQuality = function () { return 'hd720'; };
  P.getAvailableQualityLevels = function () { return ['hd1080', 'hd720', 'large']; };
})();
"""
NS = "urn:x-cast:com.windowseat"
MORI, SHARP, BAY, SKY, HOK = "iQ7XJDXYSMo", "lmec_rcEIL4", "CXYr04BWvmc", "G8RIAgPxaMc", "k4M_fmPptxQ"
IDS = [MORI, SHARP, BAY, SKY, HOK]
fails, logs = [], []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def wait_until(pg, js, ms=5000):
    try:
        pg.wait_for_function(js, timeout=ms)
        return True
    except Exception:
        return False


def route(pg, caf=False):
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT + PATCH))
    if caf:
        pg.route("**/cast_receiver_framework.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=CAF))
    else:
        pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


STRIP = "()=>__bl27Debug.strip"
DONE = "()=>__bl27Debug.run.done"
PLAYERS = """()=>__yt.players.map(p=>({kind:p.kind, host:p.opts.host, origin:p.opts.playerVars.origin||null, vars:p.opts.playerVars,
    videoId:p.opts.videoId||null, destroyed:p.destroyed, w:p.opts.width, h:p.opts.height,
    loads:p.calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1]), plays:p.calls.filter(c=>c[0]==='playVideo').length,
    quality:p.calls.filter(c=>c[0]==='setPlaybackQuality').map(c=>c[1]), calls:p.calls.map(c=>c.slice(0,2)), muted:p.muted}))"""
ORD = "(label)=>__ord.filter(o=>o[1]===label).map(o=>o[0])"
SET2 = ["N", "P", "H", "F", "Z", "U", "T"]
CAMS2 = [MORI, BAY, SKY, HOK]


def msg(pg, cmd, sender="sender-1"):
    pg.evaluate("([ns, d, s])=>__caf.message(ns, d, s)", [NS, json.dumps(cmd), sender])


def sent(pg, type_=None):
    out = pg.evaluate("(ns)=>__caf.sent.filter(m=>m.ns===ns).map(m=>({to: m.senderId || null, m: JSON.parse(m.data)}))", NS)
    return [s for s in out if type_ is None or s["m"].get("type") == type_]


def no_overlap(pg):
    return pg.evaluate("""()=>{const a=document.querySelector('#cam').getBoundingClientRect(), b=document.querySelector('#bl-strip').getBoundingClientRect(),
        m=document.querySelector('#music').getBoundingClientRect();
        const apart=(p,q)=>p.right<=q.left||q.right<=p.left||p.bottom<=q.top||q.bottom<=p.top;
        return a.width>=400 && a.height>=225 && b.width>0 && apart(a,b) && apart(m,b) && apart(a,m)}""")


def page2(q, init=None, viewport=None):
    return page("set=2&" + q, init, viewport)


def page(q, init=None, viewport=None):
    if "set=" not in q:
        q = "set=1&" + q  # the round-1 checks below run the round-1 set
    pg = TEST.new_page(viewport=viewport or {"width": 1920, "height": 1080})
    route(pg)
    if init:
        pg.add_init_script(init)
    pg.goto(base + "/receiver-bl27.html?debug=1&" + q)
    return pg


with sync_playwright() as p:
    TEST = p.chromium.launch()

    # ------------------------------------------------------------ (a) per variant: host, origin, players
    CAM_VARS = {"autoplay": 1, "mute": 1, "controls": 0, "disablekb": 1, "fs": 0, "iv_load_policy": 3, "modestbranding": 1, "rel": 0, "playsinline": 1}
    for key, host, origin in (("A", "https://www.youtube.com", False), ("C", "https://www.youtube.com", False), ("E", "https://www.youtube.com", False), ("D", "https://www.youtube-nocookie.com", True)):
        pg = page(f"variant={key}&vid={MORI}&slotMs=1500")
        wait_until(pg, "()=>window.__yt && __yt.players.some(p=>p.kind==='cam')", 6000)
        pl = pg.evaluate(PLAYERS)
        cams = [q for q in pl if q["kind"] == "cam"]
        check(f"(a) {key}: one cam player, no music player", len(cams) == 1 and len(pl) == 1)
        c = cams[0]
        check(f"(a) {key}: host {host}", c["host"] == host)
        check(f"(a) {key}: origin {'= page origin' if origin else 'not set'}", (c["origin"] == base.split("/receiver")[0].rstrip("/")) if origin else c["origin"] is None)
        check(f"(a) {key}: production cam playerVars", {k: v for k, v in c["vars"].items() if k != "origin"} == CAM_VARS)
        check(f"(a) {key}: cam is {'constructed with its videoId' if key == 'E' else 'loaded with loadVideoById'}",
              (c["videoId"] == MORI and c["loads"] == []) if key == "E" else (c["videoId"] is None and wait_until(pg, f"()=>__yt.cam().calls.some(c=>c[0]==='loadVideoById')", 3000)))
        if key == "A":
            check("(a) layout 1920x1080: player >= 400x225, strip and player do not overlap", no_overlap(pg))
            pg.set_viewport_size({"width": 1280, "height": 720})
            pg.wait_for_timeout(200)
            check("(a) layout 1280x720: player >= 400x225, strip and player do not overlap", no_overlap(pg))
        pg.close()
    # B: music first, then the cam
    pg = page(f"variant=B&vid={MORI}&slotMs=2500")
    wait_until(pg, "()=>window.__yt && __yt.players.some(p=>p.kind==='cam')", 6000)
    pl = pg.evaluate(PLAYERS)
    check("(a) B: the music player is created first, then the cam", [q["kind"] for q in pl] == ["music", "cam"])
    m = pl[0]
    check("(a) B: music host youtube-nocookie, origin set, 356x200, production music vars, a MIXES[0] mix",
          m["host"] == "https://www.youtube-nocookie.com" and m["origin"] and m["w"] == 356 and m["h"] == 200
          and {k: v for k, v in m["vars"].items() if k != "origin"} == {"autoplay": 1, "controls": 0, "disablekb": 1, "fs": 0, "iv_load_policy": 3, "modestbranding": 1, "rel": 0, "playsinline": 1}
          and m["loads"] and m["loads"][0].get("videoId") == "nCtOCLv6eFY")
    cam = pl[1]
    check("(a) B: the cam is baseline config (youtube.com, no origin)", cam["host"] == "https://www.youtube.com" and cam["origin"] is None)
    check("(a) B: the cam waited for the music to be PLAYING", pg.evaluate("()=>__yt.music().state===1"))
    check("(a) B: music box is visible and clear of the player and strip", no_overlap(pg) and pg.evaluate("()=>document.querySelector('#music').getBoundingClientRect().height")>=200)
    pg.close()

    # ------------------------------------------------------------ (b) full run: order, cells, tally, players
    pg = page("slotMs=1500", init=f"window.__stallVids=['{BAY}']; window.__errVids=['{SHARP}'];")
    check("(b) the full run (A..E x 5 cams, slotMs=1500) finishes", wait_until(pg, DONE, 90000))
    run = pg.evaluate("()=>__bl27Debug.run")
    want_slots = [f"{v}:{i}" for v in "ABCDE" for i in IDS]
    check("(b) slot order is A..E, each with the 5 cams in the listed order", run["slots"] == want_slots and len(run["results"]) == 25)
    rows = pg.evaluate("()=>Array.from(document.querySelectorAll('#bl-summary tbody tr')).map(r=>Array.from(r.cells).map(c=>c.textContent))")
    print("grid:", json.dumps(rows))
    check("(b) summary grid: 5 rows A-E, label + 5 cams + tally", len(rows) == 5 and all(len(r) == 7 for r in rows) and [r[0][0] for r in rows] == list("ABCDE"))
    for r in rows[:4]:
        ok = (re.fullmatch(r"P \d+\.\ds", r[1]) and r[2] == "E150" and r[3] == "S" and re.fullmatch(r"P \d+\.\ds", r[4]) and re.fullmatch(r"P \d+\.\ds", r[5]) and r[6] == "P3 S1 E1")
        check(f"(b) row {r[0][0]}: Mori P, Sharp E150, Bay S, Skyline P, Hokkaido P, tally P3 S1 E1", bool(ok))
    check("(b) row E: 1.5s slots end before the 3.5s nudge, so every cell is S (honest, not faked)", rows[4][1:6] == ["S"] * 5 and rows[4][6] == "S5")
    head = pg.evaluate("()=>Array.from(document.querySelectorAll('#bl-summary thead th')).map(c=>c.textContent)")
    check("(b) grid header names the cams and ids", all(i in " ".join(head) for i in IDS) and "Mori Point" in head[1])
    check("(b) summary shows build stamp and app id", "2026-12-05.bl27" in pg.evaluate("()=>__bl27Debug.summary") and "app " in pg.evaluate("()=>__bl27Debug.summary"))
    pl = pg.evaluate(PLAYERS)
    cams = [q for q in pl if q["kind"] == "cam"]
    music = [q for q in pl if q["kind"] == "music"]
    check("(b) cam players: 1 each for A-D, 5 for E (a new player per cam) = 9", len(cams) == 9)
    check("(b) only the last cam player is alive (one at a time)", [q["destroyed"] for q in cams] == [True] * 8 + [False])
    check("(b) one music player, only for B, destroyed afterwards", len(music) == 1 and music[0]["destroyed"])
    check("(b) cam hosts per player: A,B,C youtube.com; D nocookie; E youtube.com", [q["host"].split(".")[1] for q in cams] == ["youtube"] * 3 + ["youtube-nocookie"] + ["youtube"] * 5)
    check("(b) variant A player loaded the 5 cams in order", [l for l in cams[0]["loads"]] == IDS)
    check("(b) E players each built with one cam, in order", [q["videoId"] for q in cams[4:]] == IDS)
    check("(b) the strip is replaced by the summary (verdict hidden)", pg.evaluate("()=>document.querySelector('#bl-verdict').hidden"))
    tel = pg.evaluate("()=>__bl27Debug.telemetry")
    slots = [e for e in tel if e["phase"] == "slot"]
    summ = [e for e in tel if e["phase"] == "summary"]
    check("(b) telemetry: one slot event per slot (25) and one summary", len(slots) == 25 and len(summ) == 1)
    s1 = slots[0]
    check("(b) slot event carries exp:bl27, variant, vid, verdict, first_playing_ms, loaded_frac_max, states, quality_end, levels_n, music_active, fresh_player",
          all(k in s1 for k in ("exp", "variant", "vid", "verdict", "first_playing_ms", "loaded_frac_max", "states", "quality_end", "levels_n", "music_active", "fresh_player"))
          and s1["exp"] == "bl27" and s1["quality_end"] == "hd720" and s1["levels_n"] == 3 and s1["fresh_player"] is True)
    check("(b) slot telemetry: music_active only in B; err 150 on the error cam; no free text (no title field)",
          {e["variant"] for e in slots if e["music_active"]} == {"B"} and [e for e in slots if e["vid"] == SHARP][0]["err"] == 150
          and not any("title" in e for e in tel))
    check("(b) no page errors", not [l for l in logs if "PAGEERROR" in l])
    pg.close()

    # ?variant= / ?vid= / ?slotMs= / combined
    pg = page(f"variant=D&slotMs=900")
    check("(b) ?variant=D runs D only (5 slots)", wait_until(pg, DONE, 20000) and pg.evaluate("()=>__bl27Debug.run.slots") == [f"D:{i}" for i in IDS])
    pg.close()
    pg = page(f"vid={SKY}&slotMs=900")
    check("(b) ?vid= runs that cam only, in all 5 variants", wait_until(pg, DONE, 30000) and pg.evaluate("()=>__bl27Debug.run.slots") == [f"{v}:{SKY}" for v in "ABCDE"])
    pg.close()
    pg = page(f"variant=C&vid={HOK}&slotMs=1200")
    t0 = pg.evaluate("()=>Date.now()")
    ok = wait_until(pg, DONE, 10000)
    dt = pg.evaluate("(t)=>Date.now()-t", t0)
    check("(b) ?variant=C&vid= combine: one slot; ?slotMs=1200 honoured", ok and pg.evaluate("()=>__bl27Debug.run.slots") == [f"C:{HOK}"] and 900 <= dt + 100 <= 4500 and pg.evaluate("()=>__bl27Debug.slotMs") == 1200)
    pg.close()
    pg = page("variant=A&vid=zzzzzzzzzzz&slotMs=900")
    wait_until(pg, DONE, 8000)
    tl = pg.evaluate("()=>__bl27Debug.telemetry")
    check("(b) an arbitrary ?vid= runs but its id is never sent to telemetry", "zzzzzzzzzzz" not in json.dumps(tl) and any(e.get("vid") == "custom" for e in tl))
    pg.close()
    pg = page("vid=" + MORI)
    check("(b) default slotMs is 30000", pg.evaluate("()=>__bl27Debug.slotMs") == 30000)
    pg.close()

    # ------------------------------------------------------------ (c) strip
    pg = page(f"variant=B&vid={BAY}&slotMs=20000")
    check("(c) verdict PLAYING", wait_until(pg, "()=>__bl27Debug.verdictKey==='playing'", 8000))
    pg.wait_for_timeout(700)
    s = pg.evaluate(STRIP)
    print("strip:", s.replace("\n", " / "))
    check("(c) line 1: VARIANT B music | cam 1 of 1 | slot Ns left", bool(re.search(r"VARIANT B music \| cam 1 of 1 \| slot \d+s left", s)))
    check("(c) line 2: id and short title", f"{BAY} Bay Bridge" in s)
    check("(c) line 3: state name+number, loaded fraction, current time", bool(re.search(r"state PLAYING 1 \| loaded 1\.000 .*\| t \d", s)))
    check("(c) line 4: verdict and first PLAYING ms", bool(re.search(r"PLAYING \| first PLAYING \d+ ms", s)))
    check("(c) line 5: last onError none", "last onError none" in s)
    check("(c) line 6: quality and available levels", "quality hd720 | available hd1080 hd720 large" in s)
    check("(c) strip font is couch readable (>= 18px, verdict >= 30px)", pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#bl-lines')).fontSize)") >= 18 and pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#bl-verdict')).fontSize)") >= 30)
    check("(c) build stamp 2026-12-05.bl27 and app id on the strip", "2026-12-05.bl27" in s and "app " in s)
    pg.evaluate("()=>__yt.cam()._set(3)")
    check("(c) strip follows a state change (BUFFERING 3)", wait_until(pg, "()=>__bl27Debug.strip.includes('state BUFFERING 3')", 2000))
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:150, target:__yt.cam()})")
    check("(c) a fired onError shows its code and meaning", wait_until(pg, "()=>/last onError 150 embedding not allowed at \\d+s/.test(__bl27Debug.strip)", 2000))
    check("(c) verdict ERROR 150", wait_until(pg, "()=>__bl27Debug.verdict.startsWith('ERROR 150')", 2000))
    pg.close()
    pg = page(f"variant=A&vid={BAY}&slotMs=20000&stallMs=1500", init=f"window.__stallVids=['{BAY}'];")
    check("(c) a cam that never plays: STALL (BUFFERING, loaded 0) and first PLAYING never", wait_until(pg, "()=>__bl27Debug.verdict.startsWith('STALL (BUFFERING, loaded 0')", 6000) and "first PLAYING never" in pg.evaluate(STRIP))
    pg.close()
    pg = page(f"variant=A&vid={BAY}&slotMs=20000")
    wait_until(pg, "()=>__bl27Debug.verdictKey==='playing'", 5000)
    pg.evaluate("()=>{__yt.cam().getVideoData=()=>({video_id:'ADxxxxxxxxx'}); __yt.cam()._set(3)}")
    check("(c) another video id while BUFFERING: OTHER VIDEO", wait_until(pg, "()=>__bl27Debug.verdict.startsWith('OTHER VIDEO ADxxxxxxxxx')", 3000))
    pg.close()

    # ------------------------------------------------------------ (d) C quality, E nudge
    pg = page(f"variant=C&vid={MORI}&slotMs=5200", init=f"window.__stallVids=['{MORI}'];")
    wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById')", 4000)
    pl = pg.evaluate(PLAYERS)[0]
    check("(d) C: loadVideoById({videoId, suggestedQuality:'hd720'})", pl["loads"] == [{"videoId": MORI, "suggestedQuality": "hd720"}])
    pg.wait_for_timeout(3000)
    check("(d) C: nothing before 4s", pg.evaluate(PLAYERS)[0]["quality"] == [])
    pg.wait_for_timeout(1700)
    check("(d) C: not PLAYING at 4s: setPlaybackQuality('hd720') once", pg.evaluate(PLAYERS)[0]["quality"] == [["hd720"]] or pg.evaluate(PLAYERS)[0]["quality"] == ["hd720"])
    pg.wait_for_timeout(500)
    check("(d) C: still only once", len(pg.evaluate(PLAYERS)[0]["quality"]) == 1)
    pg.close()
    pg = page(f"variant=C&vid={MORI}&slotMs=5200")
    pg.wait_for_timeout(4800)
    pl = pg.evaluate(PLAYERS)[0]
    check("(d) C: PLAYING at 4s: no setPlaybackQuality call", pl["quality"] == [] and pl["loads"][0]["suggestedQuality"] == "hd720")
    pg.close()
    pg = page("variant=C&slotMs=4600", init=f"window.__stallVids=['{SHARP}'];")
    check("(d) C: the hd720 check also runs on reused-player slots (cam 2 stalls: one setPlaybackQuality)", wait_until(pg, "()=>__bl27Debug.run.results.length>=2", 12000) and pg.evaluate(PLAYERS)[0]["quality"] in ([["hd720"]], ["hd720"]) and len(pg.evaluate(PLAYERS)[0]["quality"]) == 1)
    pg.close()
    pg = page(f"variant=E&vid={MORI}&slotMs=5200")
    pg.wait_for_timeout(2500)
    pl = pg.evaluate(PLAYERS)[0]
    check("(d) E: built with videoId, no loadVideoById, no nudge before 3.5s", pl["videoId"] == MORI and pl["loads"] == [] and pl["plays"] == 0)
    pg.wait_for_timeout(1700)
    pl = pg.evaluate(PLAYERS)[0]
    check("(d) E: not playing at 3.5s: exactly one playVideo nudge, then PLAYING", pl["plays"] == 1 and pg.evaluate("()=>__yt.cam().state") == 1)
    check("(d) E: the nudge is the only start (one player, no reload)", len(pg.evaluate(PLAYERS)) == 1 and pl["loads"] == [])
    pg.close()

    # ------------------------------------------------------------ (g) ROUND 2 (default set 2): N P H F Z U T x 4 cams
    ORD = "(label)=>__ord.filter(o=>o[1]===label).map(o=>o[0])"
    ORIGIN = base.split("/receiver")[0].rstrip("/")
    MUSIC_VARS = {"autoplay": 1, "controls": 0, "disablekb": 1, "fs": 0, "iv_load_policy": 3, "modestbranding": 1, "rel": 0, "playsinline": 1}
    NCT, SHORT = "nCtOCLv6eFY", "wJ0qLG0tEuc"
    pg = TEST.new_page()
    route(pg)
    pg.goto(base + "/receiver-bl27.html?debug=1&variant=N")
    check("(g) default is set 2 (4 cams, default slotMs 18000)", pg.evaluate("()=>__bl27Debug.run.set") == 2 and pg.evaluate("()=>__bl27Debug.slotMs") == 18000
          and pg.evaluate("()=>__bl27Debug.run.slots") == [f"N:{i}" for i in CAMS2])
    pg.close()
    pg = TEST.new_page()
    route(pg)
    pg.goto(base + "/receiver-bl27.html?debug=1&set=1&variant=B")
    check("(g) ?set=1 gives round 1 (B x 5 cams, slotMs 30000)", pg.evaluate("()=>__bl27Debug.run.set") == 1 and pg.evaluate("()=>__bl27Debug.slotMs") == 30000
          and pg.evaluate("()=>__bl27Debug.run.slots") == [f"B:{i}" for i in IDS])
    pg.close()
    pg = page2("variant=N&vid=lmec_rcEIL4&slotMs=900")
    check("(g) ?vid=lmec_rcEIL4 (round-1 cam) still allowed in set 2", wait_until(pg, DONE, 8000) and pg.evaluate("()=>__bl27Debug.run.slots") == ["N:lmec_rcEIL4"])
    pg.close()

    # per variant: music config (host, origin, size, vars, mix, audio, style css) and music-first settling
    EXPECT = {"P": (SHORT, "prodhidden", 356), "H": (NCT, "prodhidden", 356), "Z": (NCT, "prodhidden", 356), "U": (NCT, "prodhidden", 356), "T": (NCT, "offscreen", 200)}
    for key, (mix, style, w) in EXPECT.items():
        pg = page2(f"variant={key}&vid={MORI}&slotMs=6000")
        check(f"(g) {key}: music player first, cam after", wait_until(pg, "()=>window.__yt && __yt.players.some(p=>p.kind==='music')", 6000) and pg.evaluate("()=>__yt.players.map(p=>p.kind)") == ["music"])
        wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 4000)
        pg.wait_for_timeout(1500)
        check(f"(g) {key}: 1.5s after the music is PLAYING the cam is not created yet (3s settle)", pg.evaluate("()=>__yt.players.map(p=>p.kind)") == ["music"])
        check(f"(g) {key}: cam created about 3s after music PLAYING", wait_until(pg, "()=>__yt.players.some(p=>p.kind==='cam')", 3500))
        wait_until(pg, "()=>__yt.cam().calls.some(c=>c[0]==='loadVideoById')", 2000)
        d = pg.evaluate(ORD, "cam:loadVideoById")[0] - pg.evaluate(ORD, "music:state1")[0]
        check(f"(g) {key}: cam loadVideoById {d} ms after music PLAYING (>= 2800)", d >= 2800)
        pl = pg.evaluate(PLAYERS)
        m, c = pl[0], pl[1]
        check(f"(g) {key}: music host youtube-nocookie, origin = page origin, production music vars, {w}x200",
              m["host"] == "https://www.youtube-nocookie.com" and m["origin"] == ORIGIN and {k: v for k, v in m["vars"].items() if k != "origin"} == MUSIC_VARS and m["w"] == w and m["h"] == 200)
        check(f"(g) {key}: music mix {mix} via loadVideoById after onReady", [l.get("videoId") for l in m["loads"]] == [mix] and m["videoId"] is None)
        audio = [x for x in m["calls"] if x[0] in ("setVolume", "mute", "unMute")]
        if key == "U":
            check("(g) U: setVolume(0) then mute(), never unMute; the music is muted", audio == [["setVolume", 0], ["mute"]] and m["muted"] is True)
        else:
            check(f"(g) {key}: audio like production: setVolume(60) then unMute()", audio == [["setVolume", 60], ["unMute"]] and m["muted"] is False)
        check(f"(g) {key}: cam is round-1 A (youtube.com, no origin, production vars, loadVideoById)", c["host"] == "https://www.youtube.com" and c["origin"] is None and c["vars"] == CAM_VARS and c["loads"] == [MORI])
        css = pg.evaluate("()=>{const e=document.querySelector('#music'), s=getComputedStyle(e), r=e.getBoundingClientRect(); return {cls:e.className, pos:s.position, left:r.left, top:r.top, z:s.zIndex, op:s.opacity, pe:s.pointerEvents, w:r.width, h:r.height}}")
        if style == "prodhidden":
            check(f"(g) {key}: prodhidden = production #music css (fixed, 0,0, z 0, 356x200, opacity 0, no pointer events)",
                  css["cls"] == "m-prodhidden" and css["pos"] == "fixed" and css["left"] == 0 and css["top"] == 0 and css["z"] == "0" and css["op"] == "0" and css["pe"] == "none" and css["w"] == 356 and css["h"] == 200)
        else:
            check("(g) T: offscreen style: fixed, 200x200 at left -400px", css["cls"] == "m-offscreen" and css["pos"] == "fixed" and css["left"] == -400 and css["w"] == 200 and css["h"] == 200)
            check("(g) T: setPlaybackQuality('tiny') once after the music PLAYING", m["quality"] == ["tiny"] and pg.evaluate(ORD, "music:setPlaybackQuality")[0] >= pg.evaluate(ORD, "music:state1")[0])
        pg.wait_for_timeout(300)
        s = pg.evaluate(STRIP)
        check(f"(g) {key}: strip music line", bool(re.search(rf"music: state [0-9] \| PLAYING at \d\.\d s \| mix {mix[:6]} \| style {style}", s)))
        lay = pg.evaluate("""()=>{const a=document.querySelector('#cam').getBoundingClientRect(), b=document.querySelector('#bl-strip').getBoundingClientRect();
            return a.width>=400 && a.height>=225 && (a.right<=b.left||b.right<=a.left)}""")
        check(f"(g) {key}: cam >= 400x225 and clear of the strip; strip font >= 18px", lay and pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#bl-lines')).fontSize)") >= 18)
        if key == "P":
            check("(g) P: cam sits above the hidden music box (cam z-index higher, covers it)", pg.evaluate("()=>{const a=getComputedStyle(document.querySelector('#cam')).zIndex; const r=document.querySelector('#cam').getBoundingClientRect(); return +a>0 && r.left<=0 && r.top<=0 && r.right>=356 && r.bottom>=200}"))
        pg.close()
    pg = page2(f"variant=N&vid={MORI}&slotMs=3000")
    wait_until(pg, "()=>window.__yt && __yt.cam()", 4000)
    pg.wait_for_timeout(800)
    check("(g) N: no music player, strip says 'music: off'", pg.evaluate("()=>__yt.players.every(p=>p.kind==='cam')") and "music: off" in pg.evaluate(STRIP))
    pg.close()

    # F: cam first, music 2s after the cam first PLAYING; a new music player per slot
    pg = page2(f"variant=F&vid={MORI}&slotMs=7000")
    wait_until(pg, "()=>__yt.cam() && __yt.cam().state===1", 3000)
    pg.wait_for_timeout(1000)
    check("(g) F: no music player until the cam has been PLAYING for 2s", pg.evaluate("()=>__yt.players.map(p=>p.kind)") == ["cam"])
    check("(g) F: music created after the cam", wait_until(pg, "()=>__yt.players.some(p=>p.kind==='music')", 3000) and pg.evaluate("()=>__yt.players.map(p=>p.kind)") == ["cam", "music"])
    wait_until(pg, "()=>__yt.music().calls.some(c=>c[0]==='loadVideoById')", 2000)
    d = pg.evaluate(ORD, "music:loadVideoById")[0] - pg.evaluate(ORD, "cam:state1")[0]
    check(f"(g) F: music starts {d} ms after the cam's first PLAYING (2000 +- 600)", 1500 <= d <= 2700)
    m = pg.evaluate(PLAYERS)[1]
    check("(g) F: music is prodhidden, nocookie+origin, mix nCtOCLv6eFY, setVolume(60) then unMute", m["host"] == "https://www.youtube-nocookie.com" and m["origin"] == ORIGIN and [l.get("videoId") for l in m["loads"]] == [NCT]
          and [x for x in m["calls"] if x[0] in ("setVolume", "unMute")] == [["setVolume", 60], ["unMute"]] and pg.evaluate("()=>document.querySelector('#music').className") == "m-prodhidden")
    check("(g) F: slot done", wait_until(pg, DONE, 8000))
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) F telemetry: music basis slot_start, music_first_playing_ms ~2s+, cam still alive at slot end, not lost",
          t["music_ms_basis"] == "slot_start" and 1900 <= t["music_first_playing_ms"] <= 3500 and t["cam_alive_end"] is True and t["lost_after_music"] is False and t["verdict"] == "PLAYING" and t["music_state_end"] == 1)
    pg.close()
    pg = page2("variant=F&slotMs=4000")
    wait_until(pg, "()=>__yt.players.filter(p=>p.kind==='music').length>=1", 4000)
    wait_until(pg, "()=>__bl27Debug.run.i===1", 5000)
    pg.wait_for_timeout(400)
    kinds = pg.evaluate("()=>__yt.players.map(p=>p.kind+(p.destroyed?'x':''))")
    check("(g) F: the music is torn down at the next slot start and not recreated until the cam plays again", kinds.count("musicx") == 1 and kinds.count("music") == 0)
    check("(g) F: a new music player per slot (slot 2 gets its own)", wait_until(pg, "()=>__yt.players.filter(p=>p.kind==='music').length>=2", 4000))
    pg.close()
    pg = page2(f"variant=F&vid={MORI}&slotMs=12500", init=f"window.__stallVids=['{MORI}'];")
    pg.wait_for_timeout(8500)
    check("(g) F: a cam that never plays: still no music at 8.5s", all(p == "cam" for p in pg.evaluate("()=>__yt.players.map(p=>p.kind)")))
    check("(g) F: ...music starts at the 10s fallback", wait_until(pg, "()=>__yt.players.some(p=>p.kind==='music')", 3500))
    wait_until(pg, "()=>__yt.music().calls.some(c=>c[0]==='loadVideoById')", 2000)
    d = pg.evaluate(ORD, "music:loadVideoById")[0] - pg.evaluate(ORD, "cam:loadVideoById")[0]
    check(f"(g) F: fallback start {d} ms after the cam load (10000 +- 700)", 9300 <= d <= 10700)
    pg.close()

    # Z: music paused at slot start, cam loads, music resumed 1.5s after the cam first PLAYING
    pg = page2(f"variant=Z&vid={MORI}&slotMs=7000")
    check("(g) Z: slot done", wait_until(pg, DONE, 16000))
    o = pg.evaluate("()=>__ord.map(o=>o[1])")
    i_pause, i_cam, i_play = o.index("music:pauseVideo"), o.index("cam:loadVideoById"), o.index("music:playVideo")
    check("(g) Z: order music playing -> music pauseVideo -> cam loadVideoById -> cam PLAYING -> music playVideo", o.index("music:state1") < i_pause < i_cam < o.index("cam:state1") < i_play)
    d = pg.evaluate(ORD, "music:playVideo")[0] - pg.evaluate(ORD, "cam:state1")[0]
    check(f"(g) Z: resume {d} ms after the cam's first PLAYING (1500 +- 500)", 1000 <= d <= 2100)
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) Z telemetry: music_paused_during_load true, music_resumed true, music_state_end 1, music_mix, style", t["music_paused_during_load"] is True and t["music_resumed"] is True and t["music_state_end"] == 1 and t["music_mix"] == NCT and t["music_style"] == "prodhidden" and t["music_ms_basis"] == "music_start")
    pg.close()
    pg = page2(f"variant=Z&vid={MORI}&slotMs=12500", init=f"window.__stallVids=['{MORI}'];")
    pg.wait_for_timeout(9000)
    check("(g) Z: a cam that never plays: music still paused at 9s", pg.evaluate("()=>__yt.music().state") == 2 and not pg.evaluate("()=>__yt.music().calls.some(c=>c[0]==='playVideo')"))
    check("(g) Z: ...resumed at the 10s fallback (10s after the slot starts, which is 3s after the music)", wait_until(pg, "()=>__yt.music().calls.some(c=>c[0]==='playVideo')", 6000))
    pg.close()

    # LOST: played, then not alive for the last part of the slot; PLAYING control; telemetry fields on P and U
    pg = page2(f"variant=N&vid={MORI}&slotMs=6000")
    wait_until(pg, "()=>__bl27Debug.verdictKey==='playing'", 4000)
    pg.wait_for_timeout(600)
    pg.evaluate("()=>__yt.cam()._set(2)")
    check("(g) LOST: the run finishes", wait_until(pg, DONE, 10000))
    rows = pg.evaluate("()=>Array.from(document.querySelectorAll('#bl-summary tbody tr')).map(r=>Array.from(r.cells).map(c=>c.textContent))")
    check("(g) LOST: grid cell L<first-PLAYING s>, tally L1", len(rows) == 1 and re.fullmatch(r"L\d\.\ds", rows[0][1]) is not None and rows[0][2] == "L1")
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) LOST telemetry: verdict LOST, cam_state_end 2, cam_alive_end false, no music so lost_after_music false", t["verdict"] == "LOST" and t["cam_state_end"] == 2 and t["cam_alive_end"] is False and t["lost_after_music"] is False)
    check("(g) summary legend line names L", "L <s> = played, then lost" in pg.evaluate("()=>document.querySelector('#bl-legend').textContent") and pg.evaluate("()=>document.querySelector('#bl-summary td.c-l')") is not None)
    pg.close()
    pg = page2(f"variant=F&vid={MORI}&slotMs=8000")
    wait_until(pg, "()=>__yt.music() && __yt.music().state===1", 6000)
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__yt.cam()._set(2)")  # the cam dies after the music joined
    wait_until(pg, DONE, 10000)
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) F: cam dies after the music joins -> LOST and lost_after_music true", t["verdict"] == "LOST" and t["lost_after_music"] is True and t["cam_alive_end"] is False and t["music_state_end"] == 1)
    pg.close()
    # A different video still PLAYING at slot end must not count as this cam being alive.
    pg = page2(f"variant=N&vid={MORI}&slotMs=6000")
    wait_until(pg, "()=>__bl27Debug.verdictKey==='playing'", 4000)
    pg.wait_for_timeout(400)
    pg.evaluate("()=>{const c=__yt.cam(); c.vid='dQw4w9wgXcQ'; c._set(1)}")
    check("(g) LOST: other video still PLAYING", wait_until(pg, DONE, 10000))
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) LOST: other video at end -> LOST and cam_alive_end false (same identity rule)", t["verdict"] == "LOST" and t["cam_alive_end"] is False)
    pg.close()
    # Z: cam dies while music is paused, before the 1.5s resume: lost, but not lost_after_music
    pg = page2(f"variant=Z&vid={MORI}&slotMs=8000")
    wait_until(pg, "()=>__yt.cam() && __yt.cam().state===1", 12000)
    pg.wait_for_timeout(600)  # long enough for confirmed PLAYING, still inside the 1.5s pause window
    pg.evaluate("()=>__yt.cam()._set(2)")
    # resume would be 1.5s after PLAYING; dying here is still during the pause window
    check("(g) Z: slot done after cam dies during pause", wait_until(pg, DONE, 12000))
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) Z: cam dies during the music pause -> LOST, lost_after_music false", t["verdict"] == "LOST" and t["lost_after_music"] is False and t["cam_alive_end"] is False and t["music_paused_during_load"] is True)
    pg.close()
    pg = page2(f"variant=P&vid={MORI}&slotMs=2500")
    wait_until(pg, DONE, 12000)
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) P telemetry: PLAYING, cam alive, music state 1, short mix, prodhidden, unmuted, not paused, no text fields",
          t["verdict"] == "PLAYING" and t["cam_alive_end"] is True and t["cam_state_end"] == 1 and t["music_state_end"] == 1 and t["music_mix"] == SHORT and t["music_style"] == "prodhidden"
          and t["music_muted"] is False and t["music_paused_during_load"] is False and t["lost_after_music"] is False and t["exp"] == "bl27" and t["set"] == 2 and t["music_active"] is True
          and isinstance(t["music_first_playing_ms"], int) and not any("title" in k for k in t))
    pg.close()
    pg = page2(f"variant=U&vid={MORI}&slotMs=2500")
    wait_until(pg, DONE, 12000)
    t = [e for e in pg.evaluate("()=>__bl27Debug.telemetry") if e["phase"] == "slot"][0]
    check("(g) U telemetry: music_muted true, mix nCtOCLv6eFY", t["music_muted"] is True and t["music_mix"] == NCT)
    pg.close()

    # full set-2 run: order, counts, grid
    pg = page2("slotMs=1500", init=f"window.__stallVids=['{BAY}'];")
    check("(g) the full set-2 run (7 variants x 4 cams, slotMs=1500) finishes", wait_until(pg, DONE, 150000))
    run = pg.evaluate("()=>__bl27Debug.run")
    check("(g) slot order N P H F Z U T, each with Mori, Bay Bridge, SF Skyline, Hokkaido; 28 results", run["slots"] == [f"{v}:{i}" for v in "NPHFZUT" for i in CAMS2] and len(run["results"]) == 28 and run["set"] == 2)
    rows = pg.evaluate("()=>Array.from(document.querySelectorAll('#bl-summary tbody tr')).map(r=>Array.from(r.cells).map(c=>c.textContent))")
    print("grid2:", json.dumps(rows))
    check("(g) grid: 7 rows N P H F Z U T, label + 4 cams + tally", len(rows) == 7 and all(len(r) == 6 for r in rows) and [r[0][0] for r in rows] == list("NPHFZUT"))
    check("(g) grid cells: Mori P, Bay S (stalled), Skyline P, Hokkaido P, tally P3 S1 in every row",
          all(re.fullmatch(r"P \d\.\ds", r[1]) and r[2] == "S" and re.fullmatch(r"P \d\.\ds", r[3]) and re.fullmatch(r"P \d\.\ds", r[4]) and r[5] == "P3 S1" for r in rows))
    check("(g) grid header names the 4 cams; build stamp r2 and set 2 shown", all(i in " ".join(pg.evaluate("()=>Array.from(document.querySelectorAll('#bl-summary thead th')).map(c=>c.textContent)")) for i in CAMS2)
          and "2026-12-05.bl27r2" in pg.evaluate("()=>__bl27Debug.summary") and "set 2" in pg.evaluate("()=>__bl27Debug.summary"))
    pl = pg.evaluate(PLAYERS)
    cams = [q for q in pl if q["kind"] == "cam"]
    check("(g) a fresh cam player per variant (7), one alive at the end", len(cams) == 7 and [q["destroyed"] for q in cams] == [True] * 6 + [False])
    check("(g) each variant's cam player loaded the 4 cams in order (reuse inside a variant)", all(q["loads"] == CAMS2 for q in cams))
    tel = pg.evaluate("()=>__bl27Debug.telemetry")
    sm = [e for e in tel if e["phase"] == "summary"]
    check("(g) telemetry: 28 slot events, one summary with set 2 and cells", len([e for e in tel if e["phase"] == "slot"]) == 28 and len(sm) == 1 and sm[0]["set"] == 2 and sm[0]["variants"] == "NPHFZUT")
    check("(g) no page errors", not [l for l in logs if "PAGEERROR" in l])
    pg.close()

    # ------------------------------------------------------------ (e) CAF
    pg = TEST.new_page(viewport={"width": 1920, "height": 1080})
    route(pg, caf=True)
    pg.add_init_script("window.__cafAppId = 'CEB296EE';")
    pg.goto(base + f"/receiver-bl27.html?strip=1&set=1&pauseWarnMs=600000&pauseEndMs=1200000&variant=A&vid={MORI}&slotMs=20000")
    check("(e) CAF started", wait_until(pg, "()=>window.__caf && __caf.calls.includes('start')", 6000))
    calls = pg.evaluate("()=>__caf.calls")
    check("(e) listener added after start()", calls.index("start") < calls.index("addCustomMessageListener:" + NS))
    check("(e) namespace STRING; idle timeout disabled", pg.evaluate("(ns)=>__caf.options.customNamespaces[ns]", NS) == "STRING" and pg.evaluate("()=>__caf.options.disableIdleTimeout") is True)
    check("(e) no __bl27 test hook outside debug mode", pg.evaluate("()=>typeof window.__bl27") == "undefined")
    check("(e) the run starts after READY as CEB296EE", wait_until(pg, f"()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='{MORI}')", 6000))
    check("(e) strip shows app CEB296EE and CAF ready", wait_until(pg, "()=>__bl27Debug.strip.includes('app CEB296EE') && __bl27Debug.strip.includes('CAF ready')", 3000))
    pg.evaluate("()=>__caf.connect()")
    pg.wait_for_timeout(300)
    tlog = pg.evaluate("()=>__telemetry.log().filter(e=>e.name==='ssdai_experiment')")
    check("(e) ssdai_experiment (existing allow-listed name, exp:bl27) is captured", bool(tlog) and any(e["outcome"] == "buffered" for e in tlog))
    msg(pg, {"type": "telemetry", "on": False})
    pg.evaluate("()=>{__caf.sent.length = 0}")
    msg(pg, {"type": "getState"})
    st = [s for s in sent(pg, "state") if s["to"] == "sender-1"]
    check("(e) getState answered to the asking sender with configured:true", len(st) == 1 and st[0]["m"].get("configured") is True and st[0]["m"]["bl27"]["variant"] == "A")
    n0 = pg.evaluate("()=>__yt.players.length")
    l0 = len(pg.evaluate(PLAYERS)[0]["loads"])
    for c in ({"type": "cam", "id": SKY, "silent": True}, {"type": "cam", "id": SKY}, {"type": "mix", "id": "nCtOCLv6eFY"}, {"type": "playMusic"}, {"type": "volume", "value": 50}):
        msg(pg, c)
    pg.wait_for_timeout(400)
    check("(e) phone cam and mix commands ignored: no new player, no new load", pg.evaluate("()=>__yt.players.length") == n0 and len(pg.evaluate(PLAYERS)[0]["loads"]) == l0)
    msg(pg, {"type": "pause", "value": True})
    check("(e) pause from the phone pauses the cam", wait_until(pg, "()=>__yt.cam().state===2", 2000))
    msg(pg, {"type": "pause", "value": False})
    msg(pg, {"type": "stop"})
    check("(e) {type:'stop'} stops the receiver", wait_until(pg, "()=>__caf.calls.includes('stop')", 3000))
    check("(e) no page errors", not [l for l in logs if "PAGEERROR" in l])
    pg.close()
    for app in ("48BEB59E", "ABCD1234"):
        pg = TEST.new_page()
        route(pg, caf=True)
        pg.add_init_script(f"window.__cafAppId = '{app}';")
        pg.goto(base + "/receiver-bl27.html?strip=1&slotMs=500")
        check(f"(e) as {app}: WRONG APP on the strip", wait_until(pg, f"()=>window.__bl27Debug && __bl27Debug.verdict.startsWith('WRONG APP {app}')", 5000))
        pg.wait_for_timeout(1200)
        check(f"(e) as {app}: no YouTube player created (also after slotMs)", pg.evaluate("()=>!window.__yt || __yt.players.length===0") and pg.evaluate("()=>__bl27Debug.run.i") == -1)
        pg.evaluate("()=>{__caf.connect(); __caf.sent.length = 0}")
        msg(pg, {"type": "getState"})
        msg(pg, {"type": "cam", "id": MORI})
        check(f"(e) as {app}: no replies on the namespace", sent(pg) == [])
        check(f"(e) as {app}: the receiver stops after 5s", wait_until(pg, "()=>__caf.calls.includes('stop')", 7000))
        pg.close()
    TEST.close()

# ------------------------------------------------------------ (f) production untouched, hygiene
try:
    have = subprocess.run(["git", "rev-parse", "--verify", "-q", "origin/main"], cwd=ROOT, capture_output=True).returncode == 0
except Exception:
    have = False
PROD = ["receiver.html", "js/receiver.js", "css/receiver.css", "index.html", "js/app.js", "js/config.js", "js/data.js", "sw.js", "vercel.json", "receiver-ssdai.html", "js/receiver-ssdai.js", "css/receiver-ssdai.css"]
if have:
    r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--"] + PROD, cwd=ROOT)
    check("(f) production files, vercel.json and the SSDAI experiment are byte-identical to origin/main", r.returncode == 0)
    r = subprocess.run(["git", "diff", "--name-only", "origin/main", "--", "js/telemetry.js"], cwd=ROOT, capture_output=True, text=True)
    check("(f) js/telemetry.js unchanged (the existing ssdai_experiment name is reused)", r.stdout.strip() == "")
else:
    print("SKIP (f) git diff against origin/main (ref not available)")
html = open(os.path.join(ROOT, "receiver-bl27.html")).read()
check("(f) receiver-bl27.html has the strict-origin-when-cross-origin referrer meta", '<meta name="referrer" content="strict-origin-when-cross-origin">' in html)
check("(f) vercel.json has no receiver-bl27 rule", "bl27" not in open(os.path.join(ROOT, "vercel.json")).read())
for f in ("receiver-bl27.html", "js/receiver-bl27.js", "css/receiver-bl27.css", "docs/cast-bl27-experiment.md", "tests/test_receiver_bl27.py"):
    check(f"(f) {f} has no em dash", "\u2014" not in open(os.path.join(ROOT, f), encoding="utf-8").read())
for f in ("receiver.html", "js/receiver.js", "js/app.js", "index.html", "sw.js"):
    check(f"(f) {f} does not reference the BL-27 page", "receiver-bl27" not in open(os.path.join(ROOT, f)).read())

telemetry_guard.assert_no_leaks()
for line in logs:
    print(line)
print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
