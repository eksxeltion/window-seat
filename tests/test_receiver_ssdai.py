"""SSDAI embed experiment receiver (receiver-ssdai.html, js/receiver-ssdai.js; docs/cast-ssdai-experiment.md).
For the test Cast app CEB296EE only. Checks:
  (a) one YT.Player only (no music player), host https://www.youtube.com (not youtube-nocookie), no `origin` in
      playerVars, the other params as on the production cam player, Referrer-Policy as a meta tag and as a vercel.json
      header for /receiver-ssdai.html only (the production receiver's headers are unchanged);
  (b) it auto-loads uvNVpMKG8rw (the web-only SSDAI test cam), ?vid= overrides it, a bad ?vid= falls back;
  (c) the debug strip shows the video id, the state name and number, the loaded fraction, and a fired onError code;
  (d) a stall (BUFFERING with loaded fraction 0 past ?stallMs=) shows as STALL, a later PLAYING with loaded > 0 as
      PLAYING; telemetry `ssdai_experiment` events carry experiment, host, video id, state, loaded_frac and error;
  (e) CAF mode (?strip=1&pauseWarnMs=60000&pauseEndMs=120000, no debug=1) starts the mocked CAF with the STRING
      namespace, listener after start, shows the test app id, answers getState with configured:true, ignores mix and
      the connect-time silent cam sync, accepts an explicit cam pick, and stops on {type:"stop"};
  (f) the production receiver files are byte-identical to origin/main (when that ref exists) and receiver.html still
      creates its cam player on youtube-nocookie with origin.
Fake YouTube (tests/fake_youtube.js), mocked CAF (tests/mock_caf_receiver.js); telemetry_guard aborts the real
telemetry hosts. Usage: test_receiver_ssdai.py BASE_URL"""
import json
import os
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
# Appended to the fake: with window.__stall set, a load stays in BUFFERING (an SSDAI cam on Cast never leaves it).
STALL_PATCH = """
;(function () {
  const P = window.YT.Player.prototype, orig = P.loadVideoById;
  P.loadVideoById = function (arg) {
    if (!window.__stall) return orig.apply(this, arguments);
    this._rec('loadVideoById', arguments);
    this.vid = typeof arg === 'object' && arg ? arg.videoId : arg;
    this.time = 0;
    this._set(3);
  };
})();
"""
NS = "urn:x-cast:com.windowseat"
VID = "uvNVpMKG8rw"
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
    pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT + STALL_PATCH))
    if caf:
        pg.route("**/cast_receiver_framework.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=CAF))
    else:
        pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


LOADS = "()=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1])"

with sync_playwright() as p:
    b = p.chromium.launch()

    # ------------------------------------------------------------ (a) one player, host, no origin, referrer
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    route(pg)
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    check("(a) page up, the cam player ready and playing", wait_until(pg, "()=>window.__ssdaiDebug && __yt.cam() && __yt.cam().state===1", 8000))
    pg.wait_for_timeout(600)
    info = pg.evaluate("""()=>({n: __yt.players.length, kinds: __yt.players.map(p=>p.kind), host: __yt.cam().opts.host,
        pv: __yt.cam().opts.playerVars, target: document.querySelector('#cam-player') ? 'div' : 'iframe',
        music: !!document.querySelector('#music-player'),
        meta: (document.querySelector('meta[name=referrer]')||{}).content || null})""")
    print("player:", json.dumps(info))
    check("(a) exactly one YT.Player was created", info["n"] == 1 and info["kinds"] == ["cam"])
    check("(a) no music player element on the page", not info["music"])
    check("(a) host is https://www.youtube.com", info["host"] == "https://www.youtube.com")
    check("(a) host is not youtube-nocookie", "nocookie" not in str(info["host"]))
    check("(a) playerVars have no origin", "origin" not in info["pv"])
    check("(a) playerVars keep the production cam params (autoplay, mute, controls 0, playsinline...)",
          {k: info["pv"].get(k) for k in ("autoplay", "mute", "controls", "disablekb", "fs", "iv_load_policy", "modestbranding", "rel", "playsinline")}
          == {"autoplay": 1, "mute": 1, "controls": 0, "disablekb": 1, "fs": 0, "iv_load_policy": 3, "modestbranding": 1, "rel": 0, "playsinline": 1})
    check("(a) Referrer-Policy meta tag: strict-origin-when-cross-origin", info["meta"] == "strict-origin-when-cross-origin")
    # A mix command is ignored calmly: still one player, no new load, no page error.
    before = len(pg.evaluate(LOADS))
    pg.evaluate("()=>{__ssdai.send({type:'mix', id:'nCtOCLv6eFY'}); __ssdai.send({type:'nextMix'}); __ssdai.send({type:'playMusic'}); __ssdai.send({type:'volume', value:50})}")
    pg.wait_for_timeout(400)
    check("(a) mix / music / volume commands ignored: one player, no new load",
          pg.evaluate("()=>__yt.players.length") == 1 and len(pg.evaluate(LOADS)) == before)
    check("(a) ignored commands are noted on the event log", pg.evaluate("()=>__ssdaiDebug.events.some(e=>e.text==='ignored mix')"))

    vj = json.load(open(os.path.join(ROOT, "vercel.json")))
    hdr = {h["source"]: {x["key"]: x["value"] for x in h["headers"]} for h in vj["headers"]}
    check("(a) vercel.json: /receiver-ssdai.html sends Referrer-Policy and no-cache",
          hdr.get("/receiver-ssdai.html", {}).get("Referrer-Policy") == "strict-origin-when-cross-origin"
          and "no-store" in hdr.get("/receiver-ssdai.html", {}).get("Cache-Control", ""))
    check("(a) vercel.json: /js/receiver-ssdai.js is no-cache", "no-store" in hdr.get("/js/receiver-ssdai.js", {}).get("Cache-Control", ""))
    check("(a) vercel.json: production receiver headers unchanged (Cache-Control only)",
          all(hdr.get(s) == {"Cache-Control": "no-cache, no-store, must-revalidate"} for s in ("/receiver.html", "/js/receiver.js", "/css/receiver.css")))

    # ------------------------------------------------------------ (b) auto-load
    loads = pg.evaluate(LOADS)
    check(f"(b) auto-loads the SSDAI test cam {VID} ({loads})", loads[:1] == [VID])
    check("(b) strip names the test cam", VID in pg.evaluate("()=>__ssdaiDebug.strip") and "New Chitose" in pg.evaluate("()=>__ssdaiDebug.strip"))
    check("(b) state message reports the cam and configured:true", pg.evaluate("()=>__ssdai.state.camId") == VID and pg.evaluate("()=>__ssdai.state.configured") is True)

    # ------------------------------------------------------------ (c) strip: state, loaded, error
    check("(c) verdict PLAYING after the fake reaches PLAYING", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing'", 4000))
    strip = pg.evaluate("()=>__ssdaiDebug.strip")
    print("strip:", strip.replace("\n", " / "))
    check("(c) strip shows state name and number (PLAYING 1)", "state PLAYING 1" in strip)
    check("(c) strip shows the loaded fraction (1.000)", "loaded 1.000" in strip)
    check("(c) strip shows no error yet", "error none" in strip)
    check("(c) strip shows host www.youtube.com", "host www.youtube.com" in strip)
    pg.evaluate("()=>{const c=__yt.cam(); c._set(3);}")
    check("(c) strip follows a state change (BUFFERING 3)", wait_until(pg, "()=>__ssdaiDebug.strip.includes('state BUFFERING 3')", 2000))
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:150, target:__yt.cam()})")
    check("(c) a fired onError shows its code on the strip", wait_until(pg, "()=>/error 150 at/.test(__ssdaiDebug.strip)", 2000))
    check("(c) verdict ERROR 150 while not playing", wait_until(pg, "()=>__ssdaiDebug.verdict==='ERROR 150'", 2000))
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='error')")
    check("(c) error telemetry: experiment, host, video id, error code",
          bool(tel) and tel[-1]["experiment"] == "ssdai_embed" and tel[-1]["host"] == "https://www.youtube.com"
          and tel[-1]["video_id"] == VID and tel[-1]["error_code"] == 150)
    pg.close()

    # ?vid= override, and a bad one falls back
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver-ssdai.html?debug=1&vid=5B4LmH4JbnY")
    check("(b) ?vid= override is loaded", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='5B4LmH4JbnY')", 6000))
    check("(b) ?vid= override is on the strip", wait_until(pg, "()=>__ssdaiDebug.strip.includes('video 5B4LmH4JbnY')", 2000))
    pg.goto(base + "/receiver-ssdai.html?debug=1&vid=bad%22id")
    check("(b) a bad ?vid= falls back to the test cam", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='%s')" % VID, 6000))
    pg.close()

    # ------------------------------------------------------------ (d) stall, then success
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    route(pg)
    pg.add_init_script("window.__stall = true; window.__ytMedia = {}; window.__ytMedia['%s'] = {loaded: 0, advance: 0};" % VID)
    pg.goto(base + "/receiver-ssdai.html?debug=1&stallMs=1500")
    check("(d) the cam sits in BUFFERING", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().state===3", 6000))
    check("(d) LOADING before stallMs", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='loading'", 1000))
    check("(d) STALL after stallMs with BUFFERING and loaded 0", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='stall'", 4000))
    strip = pg.evaluate("()=>__ssdaiDebug.strip")
    print("stall strip:", strip.replace("\n", " / "))
    check("(d) strip: STALL verdict, BUFFERING 3, loaded 0.000", strip.startswith("STALL (BUFFERING, loaded 0") and "state BUFFERING 3" in strip and "loaded 0.000" in strip)
    check("(d) strip: first PLAYING never", "first PLAYING never" in strip)
    check("(d) the verdict element is styled as a stall", pg.evaluate("()=>document.querySelector('#ssdai-verdict').className") == "v-stall")
    check("(d) strip font is couch-readable (>= 18px, verdict larger)",
          pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#ssdai-lines')).fontSize)") >= 18
          and pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#ssdai-verdict')).fontSize)") >= 30)
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='verdict' && e.verdict.startsWith('STALL'))")
    check("(d) stall verdict telemetry: state 3, loaded_frac 0, video id, host",
          bool(tel) and tel[-1]["player_state"] == 3 and tel[-1]["state_name"] == "BUFFERING" and tel[-1]["loaded_frac"] == 0
          and tel[-1]["video_id"] == VID and tel[-1]["host"] == "https://www.youtube.com" and tel[-1]["experiment"] == "ssdai_embed")
    # The stream finally plays: the fake reports loaded 1 while PLAYING.
    pg.evaluate("()=>__yt.cam()._set(1)")
    check("(d) later PLAYING with loaded > 0 shows as PLAYING", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing'", 3000))
    strip = pg.evaluate("()=>__ssdaiDebug.strip")
    check("(d) strip: PLAYING 1, loaded 1.000, first PLAYING time", strip.startswith("PLAYING") and "state PLAYING 1" in strip and "loaded 1.000" in strip and "first PLAYING never" not in strip)
    check("(d) the verdict element is styled as success", pg.evaluate("()=>document.querySelector('#ssdai-verdict').className") == "v-playing")
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='verdict' && e.verdict==='PLAYING')")
    check("(d) PLAYING verdict telemetry: state 1, loaded_frac 1, ever_playing", bool(tel) and tel[-1]["player_state"] == 1 and tel[-1]["loaded_frac"] == 1 and tel[-1]["ever_playing"] is True)
    check("(d) state trace records 3 then 1", pg.evaluate("()=>{const t=__ssdaiDebug.readout.trace.map(s=>s.split('@')[0]); return t.indexOf('3')>=0 && t.lastIndexOf('1')>t.indexOf('3')}"))
    # PLAYING with loaded 0 is not called a success.
    pg.evaluate("()=>{__ssdaiDebug.readout; window.__ytMedia['%s'].loaded=0; const c=__yt.cam(); c.getVideoLoadedFraction=()=>0;}" % VID)
    check("(d) PLAYING with loaded 0 is flagged, not a success", wait_until(pg, "()=>__ssdaiDebug.verdict==='PLAYING (loaded 0)'", 2000))
    pg.close()

    # ------------------------------------------------------------ (e) CAF mode, as the test app would open it
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    route(pg, caf=True)
    pg.add_init_script("window.__cafAppId = 'CEB296EE';")
    pg.goto(base + "/receiver-ssdai.html?strip=1&pauseWarnMs=60000&pauseEndMs=120000")
    check("(e) CAF started (no debug=1)", wait_until(pg, "()=>window.__caf && __caf.calls.includes('start')", 6000))
    calls = pg.evaluate("()=>__caf.calls")
    check("(e) listener added after start()", calls.index("start") < calls.index("addCustomMessageListener:" + NS))
    check("(e) namespace declared as STRING", pg.evaluate("(ns)=>__caf.options.customNamespaces[ns]", NS) == "STRING")
    check("(e) idle timeout disabled", pg.evaluate("()=>__caf.options.disableIdleTimeout") is True)
    check("(e) no __ssdai test hook outside debug mode", pg.evaluate("()=>typeof window.__ssdai") == "undefined")
    check("(e) the test cam auto-loads in CAF mode", wait_until(pg, "()=>__yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='%s')" % VID, 6000))
    check("(e) strip shows the test app id and CAF ready", wait_until(pg, "()=>__ssdaiDebug.strip.includes('app CEB296EE') && __ssdaiDebug.strip.includes('CAF ready')", 3000))
    check("(e) pause override read from the URL", pg.evaluate("()=>__ssdaiDebug.pause") == {"warnMs": 60000, "endMs": 120000})
    pg.evaluate("()=>__caf.connect()")
    pg.evaluate("(ns)=>__caf.message(ns, JSON.stringify({type:'telemetry', on:false}), 'sender-1')", NS)
    pg.evaluate("(ns)=>__caf.message(ns, JSON.stringify({type:'getState'}), 'sender-1')", NS)
    st = pg.evaluate("(ns)=>__caf.sent.filter(m=>m.ns===ns).map(m=>JSON.parse(m.data)).filter(m=>m.type==='state').pop()", NS)
    check("(e) getState answered with the state (camId, configured:true, ssdai readout)",
          bool(st) and st["camId"] == VID and st["configured"] is True and st["ssdai"]["host"] == "https://www.youtube.com" and st["ssdai"]["vid"] == VID)
    # Connect-time sync from a phone: silent cam and mix are ignored, the test cam stays.
    n0 = len(pg.evaluate(LOADS))
    for c in ({"type": "cam", "id": "5B4LmH4JbnY", "silent": True}, {"type": "mix", "id": "nCtOCLv6eFY", "silent": True}, {"type": "cams", "ids": ["5B4LmH4JbnY"], "silent": True}):
        pg.evaluate("([ns, d])=>__caf.message(ns, d, 'sender-1')", [NS, json.dumps(c)])
    pg.wait_for_timeout(300)
    check("(e) silent connect-time cam / mix / cams sync ignored (no load, one player)",
          len(pg.evaluate(LOADS)) == n0 and pg.evaluate("()=>__yt.players.length") == 1 and pg.evaluate("()=>__ssdaiDebug.readout.vid") == VID)
    # An explicit pick from the phone overrides the cam.
    pg.evaluate("([ns, d])=>__caf.message(ns, d, 'sender-1')", [NS, json.dumps({"type": "cam", "id": "5B4LmH4JbnY"})])
    check("(e) explicit cam pick loads that id", wait_until(pg, "()=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById').pop()[1]==='5B4LmH4JbnY'", 2000))
    check("(e) strip follows the picked id", wait_until(pg, "()=>__ssdaiDebug.strip.includes('video 5B4LmH4JbnY')", 2000))
    # Telemetry: before the phone's message events are buffered (allow-listed name); the phone said off here, so off.
    tlog = pg.evaluate("()=>__telemetry.log().filter(e=>e.name==='ssdai_experiment')")
    check("(e) ssdai_experiment is an allow-listed telemetry event (buffered before the phone's message)", any(e["outcome"] == "buffered" for e in tlog))
    check("(e) telemetry off after the phone said off", pg.evaluate("()=>__telemetry.state().on") is False)
    pg.evaluate("(ns)=>__caf.message(ns, JSON.stringify({type:'stop'}), 'sender-1')", NS)
    check("(e) {type:'stop'} stops the receiver", wait_until(pg, "()=>__caf.calls.includes('stop')", 3000))
    check("(e) no page errors", not [l for l in logs if "PAGEERROR" in l])
    pg.close()

    # ------------------------------------------------------------ (f) production receiver untouched
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    check("(f) receiver.html still loads", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.music()", 8000))
    prod = pg.evaluate("()=>({host: __yt.cam().opts.host, origin: __yt.cam().opts.playerVars.origin, n: __yt.players.length})")
    check("(f) receiver.html cam player: youtube-nocookie with origin, two players", prod["host"] == "https://www.youtube-nocookie.com" and prod["origin"] == base and prod["n"] == 2)
    check("(f) receiver.html does not reference the experiment", "ssdai" not in open(os.path.join(ROOT, "receiver.html")).read().lower())
    pg.close()
    b.close()

try:
    have = subprocess.run(["git", "rev-parse", "--verify", "-q", "origin/main"], cwd=ROOT, capture_output=True).returncode == 0
except Exception:
    have = False
if have:
    r = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", "receiver.html", "js/receiver.js", "css/receiver.css"], cwd=ROOT)
    check("(f) receiver.html, js/receiver.js, css/receiver.css byte-identical to origin/main", r.returncode == 0)
else:
    print("SKIP (f) git diff against origin/main (ref not available)")

telemetry_guard.assert_no_leaks()
for line in logs:
    print(line)
print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
