"""BL-35 Phase 2: the optional `decision` column (Library and Mixes tabs). A row whose decision is "prioritize" (any case,
trimmed) gets weight 2 in random picks (normal rows weight 1), for Library video modes (train, drive, fireplace), Library
music modes (anime-lofi, holiday) and chill-rap mixes (Mixes tab), on the phone (js/app.js) and the TV (js/receiver.js),
through the shared weightedOther helper in js/modes.js. A pick never repeats the previous item while 2 or more exist.
Live cams are not weighted.
Usage: test_prioritize_weight.py BASE_URL"""
import json
import os
import re
import sys
import time
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import telemetry_guard  # noqa: E402,F401  stubs PostHog and Sentry: tests never reach the real hosts

base = sys.argv[1].split("?")[0].rstrip("/")
if base.endswith(".html"):
    base = base.rsplit("/", 1)[0]
read = lambda n: open(os.path.join(HERE, n), encoding="utf-8").read()
FAKE_YT, MOCK = read("fake_youtube.js"), read("mock_cast_sender.js")
CAMS_CSV = read("fixture_cams.csv")

# Mixes tab with a decision column: the first mix is prioritized (odd case and spacing), the others are not.
MIX_A, MIX_B, MIX_C = "nCtOCLv6eFY", "EYAWYK4Eqxc", "Ic8GpZyT2HM"
MIXES_CSV = (
    '"youtube_id","title","enabled","title_en","minutes","decision"\n'
    f'"{MIX_A}","A","TRUE","Mix A","141","  PrioRitize "\n'
    f'"{MIX_B}","B","TRUE","Mix B","123",""\n'
    f'"{MIX_C}","C","TRUE","Mix C","88","keep"\n'
)
# Library tab with a decision column: in each mode one row is prioritized.
LIB_HEAD = '"kind","mode","youtube_id","name","country","city","duration_min","in_rotation","embeddable","channel","channel_url","notes","decision"\n'
def lib_row(kind, mode, vid, dec, dur=120):
    return f'"{kind}","{mode}","{vid}","{vid} name","Japan","Kyoto","{dur}","TRUE","TRUE","Ch","https://www.youtube.com/channel/UCx","","{dec}"\n'
TRAIN = ["TrainPrio01", "TrainNorm02", "TrainNorm03"]
DRIVE = ["DrivePrio01", "DriveNorm02", "DriveNorm03"]
FIRE = ["FirePrio001", "FireNorm002", "FireNorm003"]
LOFI = ["LofiPrio001", "LofiNorm002", "LofiNorm003"]
HOLY = ["HolyPrio001", "HolyNorm002", "HolyNorm003"]
LIB_CSV = LIB_HEAD
for kind, mode, ids in [("video", "train", TRAIN), ("video", "drive", DRIVE), ("video", "fireplace", FIRE), ("music", "anime-lofi", LOFI), ("music", "holiday", HOLY)]:
    LIB_CSV += lib_row(kind, mode, ids[0], "prioritize" if mode != "holiday" else "PRIORITIZE")
    LIB_CSV += lib_row(kind, mode, ids[1], "")
    LIB_CSV += lib_row(kind, mode, ids[2], "skip")
PRIO = {TRAIN[0], DRIVE[0], FIRE[0], LOFI[0], HOLY[0], MIX_A}

# Math.random pinned by tests: window.__fixR (a number) replaces it while set, else the real one.
FIXR = "(()=>{const r=Math.random.bind(Math); window.__fixR=null; Math.random=()=>window.__fixR==null?r():window.__fixR;})();"
R = 0.6  # with [prio, normal] left: weighted -> prio (0.6*3=1.8 < 2); uniform -> the second item. Differs on purpose.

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


def weighted(ids, avoid, r=R):
    """Python mirror of weightedOther over ids (prioritized per PRIO)."""
    rest = [i for i in ids if i != avoid] if len(ids) > 1 else list(ids)
    x = r * sum(2 if i in PRIO else 1 for i in rest)
    for i in rest:
        x -= 2 if i in PRIO else 1
        if x < 0:
            return i
    return rest[-1]


def uniform(ids, avoid, r=R):
    rest = [i for i in ids if i != avoid] if len(ids) > 1 else list(ids)
    return rest[int(r * len(rest))]


def sheet(route):
    tab = parse_qs(urlparse(route.request.url).query).get("sheet", [""])[0]
    body = {"Cams": CAMS_CSV, "Mixes": MIXES_CSV, "Library": LIB_CSV}.get(tab, "")
    route.fulfill(status=200, content_type="text/csv", body=body)


def prep(ctx):
    ctx.route("**/iframe_api", lambda r: r.fulfill(status=200, content_type="text/javascript", body=FAKE_YT))
    ctx.route("**/cast_sender.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=MOCK))
    ctx.route("**/cast_receiver_framework.js", lambda r: r.abort())
    ctx.route("https://i.ytimg.com/**", lambda r: r.abort())
    ctx.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    ctx.route("**/gviz/tq*", sheet)


# ---------------------------------------------------------------- c (static): both sides import and use the helper
app_src = open(os.path.join(ROOT, "js", "app.js"), encoding="utf-8").read()
rx_src = open(os.path.join(ROOT, "js", "receiver.js"), encoding="utf-8").read()
modes_src = open(os.path.join(ROOT, "js", "modes.js"), encoding="utf-8").read()
imp = lambda src: re.search(r'import \{([^}]*)\} from "\./modes\.js";', src).group(1)
check("c: modes.js exports weightedOther and PRIORITY_WEIGHT = 2", "export function weightedOther(" in modes_src and "export const PRIORITY_WEIGHT = 2;" in modes_src)
check("c: sender imports weightedOther from ./modes.js", "weightedOther" in imp(app_src))
check("c: receiver imports weightedOther from ./modes.js", "weightedOther" in imp(rx_src))
check("c: sender has no unweighted randomOther pick left", "randomOther(" not in app_src)
check("c: sender wires recorded videos, start, chill-rap / Library music (nextMix, reshuffle, window, first mix)",
      "if (recording()) return weightedOther(pool, fromId)" in app_src and "recording() ? weightedOther(list)" in app_src
      and "playMix(weightedOther(list, state.mixId))" in app_src and "weightedOther(list, state.mixId) :" in app_src
      and "weightedOther(list) || state.mixId" in app_src and "weightedOther(MIXES, avoidId)" in app_src)
check("c: receiver wires recorded videos (pick, start, mode switch) and music (nextMix, missing mix)",
      "if (recActive()) return weightedOther(list, fromId || s.camId)" in rx_src and "recActive() ? weightedOther(list)" in rx_src
      and "recActive() ? weightedOther(list, s.camId) : randomOther(" in rx_src
      and "playMix(weightedOther(mixes, s.mixId))" in rx_src and "weightedOther(mixList(), s.mixId)" in rx_src)
check("c: recorded rows keep the prioritized flag as cams (sender and receiver asCam)",
      app_src.count("prioritized: r.prioritized === true") == 1 and rx_src.count("prioritized: r.prioritized === true") == 1)
check("c: no em dashes in changed sources", all("\u2014" not in s for s in (app_src, rx_src, modes_src, open(os.path.join(ROOT, "js", "config.js"), encoding="utf-8").read())))

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    # ---------------------------------------------------------------- a, b: units in a page
    ctx = b.new_context()
    prep(ctx)
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(base + "/index.html")
    pg.wait_for_timeout(1200)
    u = pg.evaluate(r"""async (a) => {
      const c = await import('/js/config.js');
      const m = await import('/js/modes.js');
      const d = await import('/js/data.js?fresh=builtin'); // a fresh copy: the page's MIXES already hold the sheet's list
      const out = {};
      out.parse = ['prioritize', ' PRIORITIZE ', 'Prioritize\t', '', null, undefined, 'priority', 'prioritized', 'no'].map(c.parseDecision);
      const cfg = c.buildConfig(a.cams, a.mixes, a.lib);
      out.cfgSkipped = cfg.skipped;
      out.mixes = cfg.mixes.map(x => [x.id, x.prioritized]);
      out.lib = cfg.library.map(x => [x.mode, x.id, x.prioritized]);
      // No decision column at all: everything normal, nothing skipped.
      const plainMix = 'youtube_id,title,enabled\n' + a.mixA + ',A,TRUE\n' + a.mixB + ',B,TRUE\n';
      const plainLib = 'kind,mode,youtube_id,name,duration_min,in_rotation\nvideo,train,TrainNorm02,T,120,TRUE\nmusic,anime-lofi,LofiNorm002,L,60,TRUE\n';
      const plain = c.buildConfig(a.cams, plainMix, plainLib);
      out.plain = [plain.skipped, plain.mixes.map(x => x.prioritized), plain.library.map(x => x.prioritized), plain.library.length];
      // sanitize (storage and the phone -> TV config) keeps the flag, and only a real true.
      const san = c.sanitize({ cams: cfg.cams, mixes: [...cfg.mixes, { id: 'u3NMq91UPkg', title: 'x', prioritized: 'yes' }], library: [...cfg.library, { kind: 'video', mode: 'drive', id: 'DriveJunk01', prioritized: 1 }] });
      out.san = [san.mixes.map(x => x.prioritized), san.library.filter(x => x.prioritized).map(x => x.id).sort()];
      // Built-in mixes (no sheet): every one normal.
      out.builtin = [d.MIXES.length > 0, d.MIXES.every(x => x.prioritized === false)];
      // musicMixes / videoRows carry the flag once applied.
      c.applyConfig(cfg, 'test');
      out.modes = {};
      for (const k of ['train', 'drive', 'fireplace']) out.modes[k] = m.videoRows(k).map(r => [r.id, r.prioritized]);
      for (const k of ['anime-lofi', 'holiday', 'chill-rap']) out.modes[k] = m.musicMixes(k).map(r => [r.id, r.prioritized]);
      // weightedOther: deterministic sweep over RNG values.
      const items = [{ id: 'P', prioritized: true }, { id: 'N1' }, { id: 'N2', prioritized: false }];
      const N = 6000;
      const sweep = (avoid) => { const n = {}; for (let k = 0; k < N; k++) { const id = m.weightedOther(items, avoid, () => (k + 0.5) / N); n[id] = (n[id] || 0) + 1; } return n; };
      out.sweepNone = sweep(null);
      out.sweepAvoidN1 = sweep('N1');
      out.sweepAvoidP = sweep('P');
      // Edge RNG values stay in range.
      out.edges = [m.weightedOther(items, null, () => 0), m.weightedOther(items, null, () => 0.9999999999), m.weightedOther(items, 'N2', () => 0.9999999999)];
      out.weights = [m.pickWeight({ prioritized: true }), m.pickWeight({}), m.pickWeight({ prioritized: 'true' }), m.PRIORITY_WEIGHT];
      // Large random sample with a seeded LCG, chained (avoid = previous): never repeats, prio wins about half.
      let seed = 12345; const lcg = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
      let prev = null, repeats = 0; const cnt = { P: 0, N1: 0, N2: 0 };
      for (let k = 0; k < 60000; k++) { const id = m.weightedOther(items, prev, lcg); if (id === prev) repeats++; cnt[id]++; prev = id; }
      out.chain = { repeats, cnt };
      // Independent sample (no avoid): P about 2x each normal.
      const ind = { P: 0, N1: 0, N2: 0 };
      for (let k = 0; k < 60000; k++) ind[m.weightedOther(items, null, lcg)]++;
      out.ind = ind;
      // Two items: strict alternation; one item: itself even when avoided; none: null; unknown avoid: any.
      const two = [{ id: 'X', prioritized: true }, { id: 'Y' }]; let t = 'X', alt = true;
      for (let k = 0; k < 500; k++) { const n = m.weightedOther(two, t); if (n === t) alt = false; t = n; }
      out.small = [alt, m.weightedOther([{ id: 'S', prioritized: true }], 'S'), m.weightedOther([], 'S'), m.weightedOther(null, null), m.weightedOther(two, 'nope', () => 0.5)];
      return out;
    }""", {"cams": CAMS_CSV, "mixes": MIXES_CSV, "lib": LIB_CSV, "mixA": MIX_A, "mixB": MIX_B})

    check("a: parseDecision: 'prioritize' any case and trimmed; blank, missing and other values are normal",
          u["parse"] == [True, True, True, False, False, False, False, False, False], u["parse"])
    check("a: Mixes tab: decision=prioritize parsed (case-insensitive, trimmed), others normal", u["mixes"] == [[MIX_A, True], [MIX_B, False], [MIX_C, False]], u["mixes"])
    exp_lib = []
    for mode, ids in [("train", TRAIN), ("drive", DRIVE), ("fireplace", FIRE), ("anime-lofi", LOFI), ("holiday", HOLY)]:
        exp_lib += [[mode, ids[0], True], [mode, ids[1], False], [mode, ids[2], False]]
    check("a: Library tab: decision=prioritize parsed in every mode, others normal", u["lib"] == exp_lib, u["lib"])
    check("a: with decision columns: 0 skipped rows", u["cfgSkipped"] == 0, u["cfgSkipped"])
    check("a: without a decision column: parses cleanly, 0 skipped, all normal", u["plain"] == [0, [False, False], [False, False], 2], u["plain"])
    check("a: sanitize keeps prioritized, coerces non-true to false", u["san"] == [[True, False, False, False], sorted([TRAIN[0], DRIVE[0], FIRE[0], LOFI[0], HOLY[0]])], u["san"])
    check("a: built-in mixes (no sheet loaded) are all normal", u["builtin"] == [True, True])
    mm = u["modes"]
    check("a: videoRows carry the flag (train, drive, fireplace)", all(mm[k] == [[ids[0], True], [ids[1], False], [ids[2], False]] for k, ids in [("train", TRAIN), ("drive", DRIVE), ("fireplace", FIRE)]), mm)
    check("a: musicMixes carry the flag (anime-lofi, holiday, chill-rap)", mm["anime-lofi"] == [[LOFI[0], True], [LOFI[1], False], [LOFI[2], False]]
          and mm["holiday"] == [[HOLY[0], True], [HOLY[1], False], [HOLY[2], False]] and mm["chill-rap"] == [[MIX_A, True], [MIX_B, False], [MIX_C, False]], mm)

    check("b: pickWeight: prioritized 2, normal 1, only a real true counts", u["weights"] == [2, 1, 1, 2], u["weights"])
    check("b: RNG sweep, no avoid: P gets exactly 2x each normal (3000/1500/1500)", u["sweepNone"] == {"P": 3000, "N1": 1500, "N2": 1500}, u["sweepNone"])
    check("b: RNG sweep, avoiding N1: P 2/3, N2 1/3, never N1", u["sweepAvoidN1"] == {"P": 4000, "N2": 2000}, u["sweepAvoidN1"])
    check("b: RNG sweep, avoiding P: normals split evenly, never P", u["sweepAvoidP"] == {"N1": 3000, "N2": 3000}, u["sweepAvoidP"])
    check("b: RNG edge values (0, ~1) stay in range", u["edges"] == ["P", "N2", "N1"], u["edges"])
    ind = u["ind"]
    ratio = ind["P"] / ((ind["N1"] + ind["N2"]) / 2)
    check(f"b: large independent sample: P about 2x a normal item (ratio {ratio:.3f})", 1.9 < ratio < 2.1, ind)
    ch = u["chain"]
    check("b: chained picks (avoid previous) never repeat across 60000 picks", ch["repeats"] == 0, ch)
    # With no repeats, the chain is a Markov chain with stationary share P = 0.4 (from N: P with 2/3; from P: never P).
    share = ch["cnt"]["P"] / 60000
    check(f"b: chained sample: P share about 0.4 as weighting predicts (got {share:.3f})", 0.38 < share < 0.42, ch)
    check("b: two items alternate; one item returns itself; empty and null give null; unknown avoid is fine",
          u["small"][0] is True and u["small"][1] == "S" and u["small"][2] is None and u["small"][3] is None and u["small"][4] in ("X", "Y"), u["small"])
    ctx.close()

    # ---------------------------------------------------------------- c (live): the phone
    def phone(video):
        cx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        cx.add_init_script(FIXR + f";localStorage.setItem('windowSeat.videoMode', JSON.stringify('{video}'));")
        prep(cx)
        pp = cx.new_page()
        pp.on("pageerror", lambda e: errs.append(str(e)))
        pp.goto(base + "/index.html")
        pp.wait_for_timeout(1500)
        return cx, pp

    cx, ph = phone("train")
    ph.click("#start-btn")
    ok = wait_until(ph, "(ids)=>ids.includes(__windowSeat.currentCamId())", 10000, TRAIN)
    check("c: phone in Train starts on a train video", ok, ph.evaluate("()=>__windowSeat.currentCamId()"))
    differs, all_ok = False, True
    for step in range(4):
        cur = ph.evaluate("()=>__windowSeat.currentCamId()")
        exp = weighted(TRAIN, cur)
        differs = differs or exp != uniform(TRAIN, cur)
        ph.evaluate(f"()=>{{window.__fixR={R}; __windowSeat.next(); window.__fixR=null;}}")
        got = wait_until(ph, "(e)=>__windowSeat.currentCamId()===e", 8000, exp)
        if not got:
            all_ok = False
            print("   phone step", step, "from", cur, "expected", exp, "got", ph.evaluate("()=>__windowSeat.currentCamId()"))
            break
    check("c: phone Next in Train follows the weighted pick (never the same video twice)", all_ok and differs)

    # Library music on the phone: Train's window music is anime-lofi.
    ok = wait_until(ph, "(ids)=>ids.includes(__windowSeat.currentMixId())", 8000, LOFI)
    check("c: phone Train plays anime-lofi", ok, ph.evaluate("()=>__windowSeat.currentMixId()"))
    differs, all_ok = False, True
    for step in range(4):
        cur = ph.evaluate("()=>__windowSeat.currentMixId()")
        exp = weighted(LOFI, cur)
        differs = differs or exp != uniform(LOFI, cur)
        ph.evaluate(f"()=>{{window.__fixR={R}; document.getElementById('music-next').click(); window.__fixR=null;}}")
        if not wait_until(ph, "(e)=>__windowSeat.currentMixId()===e", 6000, exp):
            all_ok = False
            print("   phone lofi step", step, "from", cur, "expected", exp, "got", ph.evaluate("()=>__windowSeat.currentMixId()"))
            break
    check("c: phone Next mix in anime-lofi follows the weighted pick", all_ok and differs)
    cx.close()

    cx, ph = phone("live")
    ph.click("#start-btn")
    ok = wait_until(ph, "(ids)=>ids.includes(__windowSeat.currentMixId()) && __windowSeat.state.started", 10000, [MIX_A, MIX_B, MIX_C])
    check("c: phone in Live plays a Mixes tab mix (chill-rap)", ok, ph.evaluate("()=>__windowSeat.currentMixId()"))
    mixes = [MIX_A, MIX_B, MIX_C]
    differs, all_ok = False, True
    for step in range(4):
        cur = ph.evaluate("()=>__windowSeat.currentMixId()")
        exp = weighted(mixes, cur)
        differs = differs or exp != uniform(mixes, cur)
        ph.evaluate(f"()=>{{window.__fixR={R}; document.getElementById('music-next').click(); window.__fixR=null;}}")
        if not wait_until(ph, "(e)=>__windowSeat.currentMixId()===e", 6000, exp):
            all_ok = False
            print("   phone mix step", step, "from", cur, "expected", exp, "got", ph.evaluate("()=>__windowSeat.currentMixId()"))
            break
    check("c: phone Next mix in chill-rap follows the weighted pick", all_ok and differs)
    # Live cams are not weighted: Next still steps through the cam list in order.
    live_ids = ph.evaluate("()=>__windowSeat.rotationIds()")
    before = ph.evaluate("()=>__windowSeat.currentCamId()")
    ph.evaluate(f"()=>{{window.__fixR={R}; __windowSeat.next(); window.__fixR=null;}}")
    moved = wait_until(ph, "(c)=>__windowSeat.currentCamId()!==c", 6000, before)
    check("c: live cams keep their non-weighted rotation (Next moves to another live cam)", moved and ph.evaluate("()=>__windowSeat.currentCamId()") in live_ids)
    cx.close()

    # ---------------------------------------------------------------- c (live): the receiver
    rx = b.new_page(viewport={"width": 1920, "height": 1080})
    rx.add_init_script(FIXR)
    prep(rx)
    rx.on("pageerror", lambda e: errs.append(str(e)))
    rx.goto(base + "/receiver.html?debug=1")
    wait_until(rx, "()=>__receiver.state.camId && __yt.cam()", 10000)
    wait_until(rx, "()=>__receiver.state.list.source==='sheet'", 6000)
    send = lambda o: rx.evaluate("(o)=>__receiver.send(JSON.stringify(o))", o)
    flag = rx.evaluate("async()=>{const m=await import('/js/modes.js'); return [m.musicMixes('chill-rap').map(x=>x.prioritized), m.videoRows('drive').map(x=>x.prioritized)]}")
    check("c: receiver parses the decision column from its own sheet fetch", flag == [[True, False, False], [True, False, False]], flag)

    for mode, ids in [("train", TRAIN), ("drive", DRIVE), ("fireplace", FIRE)]:
        send({"type": "modes", "video": mode, "music": "chill-rap", "silent": True})
        ok = wait_until(rx, "(ids)=>ids.includes(__receiver.state.camId) && __yt.cam().state===1", 8000, ids)
        differs, all_ok = False, True
        for step in range(4):
            cur = rx.evaluate("()=>__receiver.state.camId")
            exp = weighted(ids, cur)
            differs = differs or exp != uniform(ids, cur)
            rx.evaluate(f"()=>{{window.__fixR={R}; __receiver.send(JSON.stringify({{type:'next'}})); window.__fixR=null;}}")
            if not wait_until(rx, "(e)=>__receiver.state.camId===e", 8000, exp):
                all_ok = False
                print("   rx", mode, "step", step, "from", cur, "expected", exp, "got", rx.evaluate("()=>__receiver.state.camId"))
                break
        check(f"c: receiver {mode}: next follows the weighted pick (never the same video twice)", ok and all_ok and differs)

    for music, ids in [("chill-rap", [MIX_A, MIX_B, MIX_C]), ("anime-lofi", LOFI)]:
        send({"type": "modes", "video": "train", "music": music, "silent": True})
        send({"type": "shuffle", "value": True, "silent": True})
        ok = wait_until(rx, "(ids)=>ids.includes(__receiver.state.mixId)", 8000, ids)
        differs, all_ok = False, True
        for step in range(4):
            cur = rx.evaluate("()=>__receiver.state.mixId")
            exp = weighted(ids, cur)
            differs = differs or exp != uniform(ids, cur)
            rx.evaluate(f"()=>{{window.__fixR={R}; __receiver.send(JSON.stringify({{type:'nextMix'}})); window.__fixR=null;}}")
            if not wait_until(rx, "(e)=>__receiver.state.mixId===e", 6000, exp):
                all_ok = False
                print("   rx", music, "step", step, "from", cur, "expected", exp, "got", rx.evaluate("()=>__receiver.state.mixId"))
                break
        check(f"c: receiver {music}: next mix (shuffle on) follows the weighted pick", ok and all_ok and differs)

    # Shuffle off: plain sheet order, no weighting.
    send({"type": "modes", "video": "train", "music": "chill-rap", "silent": True})
    wait_until(rx, "(ids)=>ids.includes(__receiver.state.mixId)", 6000, [MIX_A, MIX_B, MIX_C])
    send({"type": "shuffle", "value": False, "silent": True})
    send({"type": "mix", "id": MIX_B, "silent": True})
    wait_until(rx, "(e)=>__receiver.state.mixId===e", 4000, MIX_B)
    send({"type": "nextMix", "silent": True})
    check("c: receiver shuffle off keeps sheet order (B -> C)", wait_until(rx, "(e)=>__receiver.state.mixId===e", 4000, MIX_C))

    # A config from the phone keeps the flag on the TV (sanitize).
    cfg = {"type": "config", "cams": [{"id": "5B4LmH4JbnY", "title": "S", "place": "Tokyo", "default": True}],
           "mixes": [{"id": MIX_B, "title": "b"}, {"id": MIX_C, "title": "c", "prioritized": True}],
           "library": [{"kind": "video", "mode": "train", "id": TRAIN[1], "inRotation": True, "prioritized": True}, {"kind": "video", "mode": "train", "id": TRAIN[2], "inRotation": True}]}
    send(cfg)
    flag = rx.evaluate("async()=>{const m=await import('/js/modes.js'); return [m.musicMixes('chill-rap').map(x=>[x.id,x.prioritized]), m.videoRows('train').map(x=>[x.id,x.prioritized])]}")
    check("c: a config from the phone keeps prioritized on the TV", flag == [[[MIX_B, False], [MIX_C, True]], [[TRAIN[1], True], [TRAIN[2], False]]], flag)
    b.close()

print("page errors:", errs)
sys.exit(1 if fails or errs else 0)
