"""SSDAI embed experiment receiver (receiver-ssdai.html, js/receiver-ssdai.js; docs/cast-ssdai-experiment.md).
For the test Cast app CEB296EE only. Checks:
  (a) one YT.Player only (no music player), host https://www.youtube.com (not youtube-nocookie), no `origin` in
      playerVars, the other params as on the production cam player, Referrer-Policy as a meta tag and as a vercel.json
      header for /receiver-ssdai.html only (the production receiver's headers are unchanged), the debug strip never
      overlaps the player, mix and music commands are ignored;
  (b) it auto-loads uvNVpMKG8rw (the web-only SSDAI test cam), ?vid= overrides it, a bad ?vid= falls back;
  (c) the debug strip shows the video id, the state name and number, the loaded fraction, and a fired onError code
      (with its meaning, 153 included); an error wins over PLAYING until the playhead moves again;
  (d) verdicts: BUFFERING with loaded 0 past ?stallMs= is STALL, a later PLAYING with loaded > 0 and a moving playhead
      is PLAYING; PLAYING with a frozen playhead or with loaded 0 is not a success; a short rebuffer after playback is
      not a stall at once; missing and partial loaded fractions; the previous video still reported after a phone pick
      is not a success for the new one; telemetry `ssdai_experiment` carries experiment, host, video id, state,
      loaded_frac and error;
  (s) startup: iframe_api failing, a player that never fires onReady, and onAutoplayBlocked each show their own verdict;
  (e) CAF mode (?strip=1&pauseWarnMs=60000&pauseEndMs=120000, no debug=1) as CEB296EE: STRING namespace, listener after
      start, getState answered to the asking sender with configured:true, the connect-time silent cam sync and mix
      ignored, an explicit cam pick loads, {type:"stop"} stops; as any other app id (48BEB59E): no player, no replies,
      WRONG APP on the strip, then stop;
  (p) pause: warning, timeout message and stop with short timers; Play and Keep paused cancel or restart; an explicit
      disconnect cancels; a pause before the player is ready cues instead of autoplaying;
  (f) the production receiver files are byte-identical to origin/main (when that ref exists), receiver.html still
      creates its cam player on youtube-nocookie with origin, and production code never emits ssdai_experiment.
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
# Appended to the fake:
#  - window.__stall: a load stays in BUFFERING (an SSDAI cam on Cast never leaves it);
#  - the playhead moves while PLAYING (a live stream does), unless window.__frozenClock is set.
PATCH = """
;(function () {
  const P = window.YT.Player.prototype, load = P.loadVideoById, set = P._set, cur = P.getCurrentTime;
  P.loadVideoById = function (arg) {
    if (!window.__stall) return load.apply(this, arguments);
    this._rec('loadVideoById', arguments);
    this.vid = typeof arg === 'object' && arg ? arg.videoId : arg;
    this.time = 0;
    this._set(3);
  };
  P._set = function (st) {
    if (st === 1 && this.state !== 1) this._playAt = Date.now();
    if (st !== 1 && this.state === 1 && this._playAt) this.time += (Date.now() - this._playAt) / 1000;
    return set.apply(this, arguments);
  };
  P.getCurrentTime = function () {
    if (this.state === 1 && !window.__frozenClock && this._playAt) return this.time + (Date.now() - this._playAt) / 1000;
    return cur.apply(this, arguments);
  };
})();
"""
READY_CALL = 'setTimeout(() => typeof window.onYouTubeIframeAPIReady === "function" && window.onYouTubeIframeAPIReady(), 0);'
assert READY_CALL in FAKE_YT, "fake_youtube.js changed: update the delayed-ready variant below"
FAKE_SLOW = FAKE_YT.replace(READY_CALL, READY_CALL.replace("), 0);", "), 1500);"))  # the API is ready 1.5s late
FAKE_NEVER_READY = "window.YT={PlayerState:{},Player:function(){window.__players=(window.__players||0)+1;}};setTimeout(()=>window.onYouTubeIframeAPIReady&&window.onYouTubeIframeAPIReady(),0);"
NS = "urn:x-cast:com.windowseat"
VID = "uvNVpMKG8rw"
OTHER = "5B4LmH4JbnY"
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


def route(pg, caf=False, yt="fake"):
    if yt == "abort":
        pg.route("**/iframe_api", lambda r: r.abort())
    else:
        body = {"fake": FAKE_YT + PATCH, "slow": FAKE_SLOW + PATCH, "never": FAKE_NEVER_READY}[yt]
        pg.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=body))
    if caf:
        pg.route("**/cast_receiver_framework.js", lambda r: r.fulfill(status=200, content_type="text/javascript", body=CAF))
    else:
        pg.route("**/cast_receiver_framework.js", lambda r: r.abort())
    pg.route("https://i.ytimg.com/**", lambda r: r.abort())
    pg.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    pg.route("**/gviz/tq*", lambda r: r.abort())
    pg.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))


LOADS = "()=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById').map(c=>c[1])"
VERDICT = "()=>__ssdaiDebug.verdict"
STRIP = "()=>__ssdaiDebug.strip"


def msg(pg, cmd, sender="sender-1"):
    pg.evaluate("([ns, d, s])=>__caf.message(ns, d, s)", [NS, json.dumps(cmd), sender])


def sent(pg, type_=None):
    out = pg.evaluate("(ns)=>__caf.sent.filter(m=>m.ns===ns).map(m=>({to: m.senderId || null, m: JSON.parse(m.data)}))", NS)
    return [s for s in out if type_ is None or s["m"].get("type") == type_]


def no_overlap(pg):
    return pg.evaluate("""()=>{const a=document.querySelector('#cam').getBoundingClientRect(), b=document.querySelector('#ssdai-strip').getBoundingClientRect();
        return a.width>0 && b.width>0 && (a.right<=b.left || b.right<=a.left || a.bottom<=b.top || b.bottom<=a.top)}""")


with sync_playwright() as p:
    b = p.chromium.launch()

    # ------------------------------------------------------------ (a) one player, host, no origin, referrer, layout
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    route(pg)
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    check("(a) page up, the cam player ready and playing", wait_until(pg, "()=>window.__ssdaiDebug && window.__yt && __yt.cam() && __yt.cam().state===1", 8000))
    pg.wait_for_timeout(600)
    info = pg.evaluate("""()=>({n: __yt.players.length, kinds: __yt.players.map(p=>p.kind), host: __yt.cam().opts.host,
        pv: __yt.cam().opts.playerVars, music: !!document.querySelector('#music-player'),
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
    check("(a) 1920x1080: the debug strip does not overlap the player", no_overlap(pg))
    check("(a) strip text is couch-readable (>= 18px, verdict larger)",
          pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#ssdai-lines')).fontSize)") >= 18
          and pg.evaluate("()=>parseFloat(getComputedStyle(document.querySelector('#ssdai-verdict')).fontSize)") >= 30)
    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.wait_for_timeout(200)
    check("(a) 1280x720: the debug strip does not overlap the player", no_overlap(pg))
    before = len(pg.evaluate(LOADS))
    pg.evaluate("()=>{__ssdai.send({type:'mix', id:'nCtOCLv6eFY'}); __ssdai.send({type:'nextMix'}); __ssdai.send({type:'playMusic'}); __ssdai.send({type:'volume', value:50}); __ssdai.send({type:'next'})}")
    pg.wait_for_timeout(400)
    check("(a) mix / music / volume / next commands ignored: one player, no new load",
          pg.evaluate("()=>__yt.players.length") == 1 and len(pg.evaluate(LOADS)) == before)
    check("(a) ignored commands are noted on the event log", pg.evaluate("()=>__ssdaiDebug.events.some(e=>e.text==='ignored mix')"))

    vj = json.load(open(os.path.join(ROOT, "vercel.json")))
    hdr = {h["source"]: {x["key"]: x["value"] for x in h["headers"]} for h in vj["headers"]}
    check("(a) vercel.json: /receiver-ssdai.html sends Referrer-Policy and no-cache",
          hdr.get("/receiver-ssdai.html", {}).get("Referrer-Policy") == "strict-origin-when-cross-origin"
          and "no-store" in hdr.get("/receiver-ssdai.html", {}).get("Cache-Control", ""))
    check("(a) vercel.json: /js/receiver-ssdai.js and /css/receiver-ssdai.css are no-cache",
          all("no-store" in hdr.get(s, {}).get("Cache-Control", "") for s in ("/js/receiver-ssdai.js", "/css/receiver-ssdai.css")))
    check("(a) vercel.json: production receiver headers unchanged (Cache-Control only)",
          all(hdr.get(s) == {"Cache-Control": "no-cache, no-store, must-revalidate"} for s in ("/receiver.html", "/js/receiver.js", "/css/receiver.css")))

    # ------------------------------------------------------------ (b) auto-load
    loads = pg.evaluate(LOADS)
    check(f"(b) auto-loads the SSDAI test cam {VID} ({loads})", loads[:1] == [VID])
    check("(b) strip names the test cam", VID in pg.evaluate(STRIP) and "New Chitose" in pg.evaluate(STRIP))
    check("(b) state message reports the cam and configured:true", pg.evaluate("()=>__ssdai.state.camId") == VID and pg.evaluate("()=>__ssdai.state.configured") is True)

    # ------------------------------------------------------------ (c) strip: state, loaded, error
    check("(c) verdict PLAYING after the fake reaches PLAYING with a moving playhead", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing'", 4000))
    strip = pg.evaluate(STRIP)
    print("strip:", strip.replace("\n", " / "))
    check("(c) strip shows state name and number (PLAYING 1)", "state PLAYING 1" in strip)
    check("(c) strip shows the loaded fraction (1.000)", "loaded 1.000" in strip)
    check("(c) strip shows the player's reported video id", f"player reports {VID}" in strip)
    check("(c) strip shows no error yet", "error none" in strip)
    check("(c) strip shows host www.youtube.com and the experiment build", "host www.youtube.com" in strip and "SSDAI EXPERIMENT 2026-11-28.ssdai2" in strip)
    pg.evaluate("()=>__yt.cam()._set(3)")
    check("(c) strip follows a state change (BUFFERING 3)", wait_until(pg, "()=>__ssdaiDebug.strip.includes('state BUFFERING 3')", 2000))
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:150, target:__yt.cam()})")
    check("(c) a fired onError shows its code and meaning on the strip", wait_until(pg, "()=>/error 150 embedding not allowed at \\d+s/.test(__ssdaiDebug.strip)", 2000))
    check("(c) verdict ERROR 150", wait_until(pg, "()=>__ssdaiDebug.verdict.startsWith('ERROR 150')", 2000))
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='error')")
    check("(c) error telemetry: experiment, host, video id, error code",
          bool(tel) and tel[-1]["experiment"] == "ssdai_embed" and tel[-1]["host"] == "https://www.youtube.com"
          and tel[-1]["video_id"] == VID and tel[-1]["error_code"] == 150)
    # An error while PLAYING (playhead frozen) wins over PLAYING; the playhead moving again afterwards recovers it.
    pg.evaluate("()=>{window.__frozenClock=true; __yt.cam()._set(1);}")
    pg.wait_for_timeout(300)
    pg.evaluate("()=>__yt.cam().opts.events.onError({data:153, target:__yt.cam()})")
    check("(c) error 153 during PLAYING: verdict ERROR 153 with its meaning", wait_until(pg, "()=>__ssdaiDebug.verdict==='ERROR 153 client identity / Referer missing'", 2000))
    pg.wait_for_timeout(800)
    check("(c) the error stays while the playhead is frozen", pg.evaluate(VERDICT).startswith("ERROR 153"))
    pg.evaluate("()=>{const c=__yt.cam(); c._playAt=Date.now(); window.__frozenClock=false;}")
    check("(c) playback confirmed after the error: PLAYING again, error still listed", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing' && __ssdaiDebug.strip.includes('error 153')", 3000))
    pg.close()

    # ?vid= override, and a bad one falls back
    pg = b.new_page()
    route(pg)
    pg.goto(base + f"/receiver-ssdai.html?debug=1&vid={OTHER}")
    check("(b) ?vid= override is loaded", wait_until(pg, f"()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='{OTHER}')", 6000))
    check("(b) ?vid= override is on the strip", wait_until(pg, f"()=>__ssdaiDebug.strip.includes('video {OTHER}')", 2000))
    pg.goto(base + "/receiver-ssdai.html?debug=1&vid=bad%22id")
    check("(b) a bad ?vid= falls back to the test cam", wait_until(pg, f"()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='{VID}')", 6000))
    pg.close()

    # ------------------------------------------------------------ (d) stall, then success
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    route(pg)
    pg.add_init_script("window.__stall = true; window.__ytMedia = {'%s': {loaded: 0, advance: 0}};" % VID)
    pg.goto(base + "/receiver-ssdai.html?debug=1&stallMs=1500")
    check("(d) the cam sits in BUFFERING", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().state===3", 6000))
    check("(d) LOADING before stallMs", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='loading'", 1000))
    check("(d) STALL after stallMs with BUFFERING and loaded 0", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='stall'", 4000))
    strip = pg.evaluate(STRIP)
    print("stall strip:", strip.replace("\n", " / "))
    check("(d) strip: STALL verdict, BUFFERING 3, loaded 0.000", strip.startswith("STALL (BUFFERING, loaded 0,") and "state BUFFERING 3" in strip and "loaded 0.000" in strip)
    check("(d) strip: first PLAYING never", "first PLAYING never" in strip)
    check("(d) the verdict element is styled as a stall", pg.evaluate("()=>document.querySelector('#ssdai-verdict').className") == "v-stall")
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='verdict' && e.verdict.startsWith('STALL'))")
    check("(d) stall verdict telemetry: state 3, loaded_frac 0, zero_signature, video id, host",
          bool(tel) and tel[-1]["player_state"] == 3 and tel[-1]["state_name"] == "BUFFERING" and tel[-1]["loaded_frac"] == 0
          and tel[-1]["zero_signature"] is True and tel[-1]["video_id"] == VID and tel[-1]["host"] == "https://www.youtube.com" and tel[-1]["experiment"] == "ssdai_embed")
    pg.evaluate("()=>__yt.cam()._set(1)")
    check("(d) later PLAYING with loaded > 0 and a moving playhead shows as PLAYING", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing'", 3000))
    strip = pg.evaluate(STRIP)
    check("(d) strip: PLAYING 1, loaded 1.000, a first PLAYING time", strip.startswith("PLAYING") and "state PLAYING 1" in strip and "loaded 1.000" in strip and "first PLAYING never" not in strip)
    check("(d) the verdict element is styled as success", pg.evaluate("()=>document.querySelector('#ssdai-verdict').className") == "v-playing")
    tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='verdict' && e.verdict==='PLAYING')")
    check("(d) PLAYING verdict telemetry: state 1, loaded_frac 1, ever_playing", bool(tel) and tel[-1]["player_state"] == 1 and tel[-1]["loaded_frac"] == 1 and tel[-1]["ever_playing"] is True)
    check("(d) state trace records 3 then 1", pg.evaluate("()=>{const t=__ssdaiDebug.readout.trace.map(s=>s.split('@')[0]); return t.indexOf('3')>=0 && t.lastIndexOf('1')>t.indexOf('3')}"))
    # A short rebuffer after playing longer than stallMs: LOADING at once, STALL only after stallMs without progress.
    pg.wait_for_timeout(1800)
    pg.evaluate("()=>__yt.cam()._set(3)")
    pg.wait_for_timeout(700)
    check("(d) a short rebuffer after playback is LOADING, not STALL", pg.evaluate("()=>__ssdaiDebug.verdictKey") == "loading")
    check("(d) ...and becomes STALL after stallMs with no progress", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='stall'", 3000))
    # PLAYING with a frozen playhead is not a success.
    pg.evaluate("()=>{window.__frozenClock=true; __yt.cam()._set(1);}")
    check("(d) PLAYING with a frozen playhead: checking first", wait_until(pg, "()=>__ssdaiDebug.verdict==='PLAYING (checking playhead)'", 2000))
    check("(d) ...then STALL (PLAYING, playhead frozen)", wait_until(pg, "()=>__ssdaiDebug.verdict.startsWith('STALL (PLAYING, playhead frozen')", 3000))
    pg.evaluate("()=>{window.__frozenClock=false; const c=__yt.cam(); c._playAt=Date.now();}")
    check("(d) the playhead moving again: PLAYING", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing'", 3000))
    pg.evaluate("()=>{__yt.cam().getVideoLoadedFraction=()=>0;}")
    check("(d) PLAYING with loaded 0 is flagged, not a success", wait_until(pg, "()=>__ssdaiDebug.verdict==='PLAYING (loaded 0)'", 2000))
    pg.close()

    # Missing and partial loaded fractions while BUFFERING.
    for loaded, want in (("null", "STALL (BUFFERING, loaded n/a, no progress"), ("0.2", "STALL (BUFFERING, loaded 0.20, no progress")):
        pg = b.new_page()
        route(pg)
        pg.add_init_script("window.__stall = true; window.__ytMedia = {'%s': {loaded: %s, advance: 0}};" % (VID, loaded))
        pg.goto(base + "/receiver-ssdai.html?debug=1&stallMs=1200")
        ok = wait_until(pg, "(w)=>window.__ssdaiDebug && __ssdaiDebug.verdict.startsWith('%s')" % want, 5000)
        check(f"(d) loaded {loaded} while BUFFERING: {want}...)", ok)
        tel = pg.evaluate("()=>__ssdaiDebug.telemetry.filter(e=>e.phase==='verdict' && e.verdict.startsWith('STALL')).pop() || {}")
        check(f"(d) loaded {loaded}: zero_signature is false", tel.get("zero_signature") is False)
        pg.close()

    # A phone pick while the player still reports the previous video as PLAYING: not a success for the new one.
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    wait_until(pg, "()=>window.__ssdaiDebug && __ssdaiDebug.verdictKey==='playing'", 8000)
    pg.evaluate("""(a)=>{const c=__yt.cam(); c.getVideoData=()=>({video_id:a}); c.getPlayerState=()=>1; c.loadVideoById=function(v){this._rec('loadVideoById',[v]);};
        __ssdai.send({type:'cam', id:'%s'});}""" % OTHER, VID)
    pg.wait_for_timeout(1200)
    check("(d) previous video still reported after a pick: OTHER VIDEO, not PLAYING", pg.evaluate(VERDICT).startswith(f"OTHER VIDEO {VID}"))
    check("(d) strip marks the reported id as OTHER", f"player reports {VID} (OTHER)" in pg.evaluate(STRIP))
    check("(d) first PLAYING stays never for the new video", "first PLAYING never" in pg.evaluate(STRIP))
    pg.evaluate("""(b)=>{const c=__yt.cam(); delete c.getVideoData; delete c.getPlayerState; c.vid=b; c._playAt=Date.now(); c._set(1);}""", OTHER)
    check("(d) once the player reports the new video and plays: PLAYING", wait_until(pg, "()=>__ssdaiDebug.verdictKey==='playing' && __ssdaiDebug.strip.includes('player reports %s')" % OTHER, 3000))
    pg.close()

    # ------------------------------------------------------------ (s) startup failures
    pg = b.new_page()
    route(pg, yt="abort")
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    check("(s) iframe_api blocked: NO PLAYER (iframe_api failed to load)", wait_until(pg, "()=>window.__ssdaiDebug && __ssdaiDebug.verdict==='NO PLAYER (iframe_api failed to load)'", 5000))
    check("(s) ...styled as an error", pg.evaluate("()=>document.querySelector('#ssdai-verdict').className") == "v-error")
    pg.close()
    pg = b.new_page()
    route(pg, yt="never")
    pg.goto(base + "/receiver-ssdai.html?debug=1&ytReadyMs=1500")
    check("(s) before the deadline: STARTING", wait_until(pg, "()=>window.__ssdaiDebug && __ssdaiDebug.verdict.startsWith('STARTING')", 1000))
    check("(s) no onReady: NO PLAYER (YouTube player not ready ...)", wait_until(pg, "()=>__ssdaiDebug.verdict.startsWith('NO PLAYER (YouTube player not ready')", 4000))
    check("(s) ...and a startup telemetry event", pg.evaluate("()=>__ssdaiDebug.telemetry.some(e=>e.phase==='startup' && e.kind==='yt_not_ready')"))
    pg.close()
    pg = b.new_page()
    route(pg)
    pg.add_init_script("window.__stall = true;")
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().state===3", 6000)
    pg.evaluate("()=>__yt.cam().opts.events.onAutoplayBlocked({target:__yt.cam()})")
    check("(s) onAutoplayBlocked: AUTOPLAY BLOCKED", wait_until(pg, "()=>__ssdaiDebug.verdict==='AUTOPLAY BLOCKED'", 2000))
    check("(s) ...and its telemetry event", pg.evaluate("()=>__ssdaiDebug.telemetry.some(e=>e.phase==='autoplay_blocked')"))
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
    check("(e) the test cam auto-loads after READY as CEB296EE", wait_until(pg, f"()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='loadVideoById' && c[1]==='{VID}')", 6000))
    check("(e) strip shows the test app id and CAF ready", wait_until(pg, "()=>__ssdaiDebug.strip.includes('app CEB296EE') && __ssdaiDebug.strip.includes('CAF ready')", 3000))
    check("(e) strip shows the keepalive status", "keepalive " in pg.evaluate(STRIP) and "keepalive -" not in pg.evaluate(STRIP))
    check("(e) pause override read from the URL", pg.evaluate("()=>__ssdaiDebug.pause") == {"warnMs": 60000, "endMs": 120000})
    pg.evaluate("()=>__caf.connect()")
    msg(pg, {"type": "telemetry", "on": False})
    pg.evaluate("()=>{__caf.sent.length = 0}")
    msg(pg, {"type": "getState"})
    st = [s for s in sent(pg, "state") if s["to"] == "sender-1"]
    check("(e) getState answered directly to the asking sender", len(st) == 1)
    st = st[0]["m"] if st else {}
    check("(e) state: camId, configured:true, ssdai readout with host and vid",
          st.get("camId") == VID and st.get("configured") is True and st.get("ssdai", {}).get("host") == "https://www.youtube.com" and st.get("ssdai", {}).get("vid") == VID)
    check("(e) strip shows the last received command", wait_until(pg, "()=>/last in getState \\d\\d:\\d\\d:\\d\\d/.test(__ssdaiDebug.strip)", 2000))
    n0 = len(pg.evaluate(LOADS))
    for c in ({"type": "cam", "id": OTHER, "silent": True}, {"type": "mix", "id": "nCtOCLv6eFY", "silent": True}, {"type": "cams", "ids": [OTHER], "silent": True}):
        msg(pg, c)
    pg.wait_for_timeout(300)
    check("(e) silent connect-time cam / mix / cams sync ignored (no load, one player)",
          len(pg.evaluate(LOADS)) == n0 and pg.evaluate("()=>__yt.players.length") == 1 and pg.evaluate("()=>__ssdaiDebug.readout.vid") == VID)
    msg(pg, {"type": "cam", "id": OTHER})
    check("(e) explicit cam pick loads that id", wait_until(pg, f"()=>__yt.cam().calls.filter(c=>c[0]==='loadVideoById').pop()[1]==='{OTHER}'", 2000))
    check("(e) strip follows the picked id", wait_until(pg, f"()=>__ssdaiDebug.strip.includes('video {OTHER}')", 2000))
    tlog = pg.evaluate("()=>__telemetry.log().filter(e=>e.name==='ssdai_experiment')")
    check("(e) ssdai_experiment is an allow-listed telemetry event (buffered before the phone's message)", any(e["outcome"] == "buffered" for e in tlog))
    check("(e) telemetry off after the phone said off", pg.evaluate("()=>__telemetry.state().on") is False)
    msg(pg, {"type": "stop"})
    check("(e) {type:'stop'} stops the receiver", wait_until(pg, "()=>__caf.calls.includes('stop')", 3000))
    check("(e) no page errors", not [l for l in logs if "PAGEERROR" in l])
    pg.close()

    # Wrong app: the experiment URL registered under production by mistake.
    pg = b.new_page()
    route(pg, caf=True)
    pg.add_init_script("window.__cafAppId = '48BEB59E';")
    pg.goto(base + "/receiver-ssdai.html?strip=1")
    check("(e) as 48BEB59E: WRONG APP on the strip", wait_until(pg, "()=>window.__ssdaiDebug && __ssdaiDebug.verdict.startsWith('WRONG APP 48BEB59E')", 5000))
    pg.wait_for_timeout(500)
    check("(e) as 48BEB59E: no YouTube player created", pg.evaluate("()=>!window.__yt || __yt.players.length===0"))
    pg.evaluate("()=>{__caf.connect(); __caf.sent.length = 0}")
    msg(pg, {"type": "getState"})
    msg(pg, {"type": "cam", "id": VID})
    check("(e) as 48BEB59E: no replies on the namespace", sent(pg) == [])
    check("(e) as 48BEB59E: the receiver stops", wait_until(pg, "()=>__caf.calls.includes('stop')", 7000))
    pg.close()

    # ------------------------------------------------------------ (p) pause timer
    def caf_page(q):
        pg = b.new_page()
        route(pg, caf=True)
        pg.add_init_script("window.__cafAppId = 'CEB296EE';")
        pg.goto(base + "/receiver-ssdai.html?strip=1" + q)
        wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().state===1", 6000)
        pg.evaluate("()=>__caf.connect()")
        return pg

    pg = caf_page("&pauseWarnMs=600&pauseEndMs=1500")
    msg(pg, {"type": "pause", "value": True})
    last = sent(pg, "state")[-1]["m"]
    check("(p) pause: the cam pauses and the state carries pauseEndsInMs", pg.evaluate("()=>__yt.cam().state") == 2 and last["paused"] is True and isinstance(last["pauseEndsInMs"], int))
    check("(p) strip shows the pause countdown", wait_until(pg, "()=>/paused \\| ends in 0:0\\d/.test(__ssdaiDebug.strip)", 1000))
    check("(p) warning broadcast with pauseWarning:true", wait_until(pg, "(ns)=>__caf.sent.some(m=>{const d=JSON.parse(m.data); return d.type==='state' && d.pauseWarning===true})", 2000))
    check("(p) strip shows WARNING", "WARNING" in pg.evaluate(STRIP))
    check("(p) pauseTimeout sent, then the receiver stops", wait_until(pg, "()=>__caf.sent.some(m=>JSON.parse(m.data).type==='pauseTimeout') && __caf.calls.includes('stop')", 3000))
    pg.close()

    pg = caf_page("&pauseWarnMs=600&pauseEndMs=1500")
    msg(pg, {"type": "pause", "value": True})
    pg.wait_for_timeout(700)
    msg(pg, {"type": "keepPaused"})
    rem = pg.evaluate("()=>__ssdaiDebug.pauseTimer.remainingMs")
    check(f"(p) Keep paused restarts the timer ({rem} ms left)", rem > 1200)
    msg(pg, {"type": "pause", "value": False})
    pg.wait_for_timeout(2200)
    check("(p) Play cancels: no pauseTimeout, no stop, the cam plays", not pg.evaluate("()=>__caf.calls.includes('stop') || __caf.sent.some(m=>JSON.parse(m.data).type==='pauseTimeout')") and pg.evaluate("()=>__yt.cam().state") == 1)
    # An explicit disconnect cancels the timer (production rule).
    pg.evaluate("()=>{window.cast.framework.system.DisconnectReason={REQUESTED_BY_SENDER:'requested_by_sender'};}")
    msg(pg, {"type": "pause", "value": True})
    pg.evaluate("()=>__caf.disconnect()")
    check("(p) explicit disconnect: timer cancelled", pg.evaluate("()=>__ssdaiDebug.pauseTimer.phase") == "cancelled")
    check("(p) strip shows the disconnect reason", "sender left: requested_by_sender" in pg.evaluate(STRIP))
    pg.wait_for_timeout(2000)
    check("(p) ...and no stop afterwards", not pg.evaluate("()=>__caf.calls.includes('stop')"))
    pg.close()

    # A pause before the player is ready: the load is cued, nothing autoplays.
    pg = b.new_page()
    route(pg, yt="slow")
    pg.goto(base + "/receiver-ssdai.html?debug=1")
    wait_until(pg, "()=>window.__ssdai", 3000)
    pg.evaluate("()=>__ssdai.send({type:'pause', value:true})")
    check("(p) pause before ready: the video is cued, not loaded", wait_until(pg, f"()=>window.__yt && __yt.cam() && __yt.cam().calls.some(c=>c[0]==='cueVideoById' && c[1]==='{VID}')", 5000)
          and not pg.evaluate("()=>__yt.cam().calls.some(c=>c[0]==='loadVideoById')"))
    pg.close()

    # ------------------------------------------------------------ (f) production receiver untouched
    pg = b.new_page()
    route(pg)
    pg.goto(base + "/receiver.html?debug=1")
    check("(f) receiver.html still loads", wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.music()", 8000))
    prod = pg.evaluate("()=>({host: __yt.cam().opts.host, origin: __yt.cam().opts.playerVars.origin, n: __yt.players.length})")
    check("(f) receiver.html cam player: youtube-nocookie with origin, two players", prod["host"] == "https://www.youtube-nocookie.com" and prod["origin"] == base and prod["n"] == 2)
    pg.close()
    pg = b.new_page()
    route(pg, caf=True)
    pg.goto(base + "/receiver.html?strip=1")
    wait_until(pg, "()=>window.__yt && __yt.cam() && __yt.cam().state===1", 8000)
    pg.wait_for_timeout(1000)
    check("(f) production receiver (CAF mode) never captures ssdai_experiment",
          not pg.evaluate("()=>__telemetry.log().some(e=>e.name==='ssdai_experiment')") and pg.evaluate("()=>__telemetry.log().length") > 0)
    pg.close()
    b.close()

for f in ("receiver.html", "js/receiver.js", "js/app.js", "js/cast.js", "index.html", "sw.js"):
    text = open(os.path.join(ROOT, f)).read()
    check(f"(f) {f} does not reference the experiment (receiver-ssdai, ssdai_experiment)", "receiver-ssdai" not in text and "ssdai_experiment" not in text)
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
