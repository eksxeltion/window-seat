"""Test helper (BL-29): seed the receiver's last-good saved list so chosen cams are web-only (cast column "web-only").
Usage: seed(page, base, web) where web is "all", "none", a set of cam ids, or a callable(index, cam_id) -> bool."""
STORE = "windowSeat.sheetConfig.v2"
MIXES = [
    {"id": "nCtOCLv6eFY", "title": "M1", "en": "Mix one", "minutes": 60},
    {"id": "5qap5aO4i9A", "title": "M2", "en": "Mix two", "minutes": 60},
    {"id": "jfKfPfyJRdk", "title": "M3", "en": "Mix three", "minutes": 60},
]


def seed(pg, base, web, with_field=True, mixes=None):
    pg.goto(base + "/css/receiver.css")  # a same-origin document: localStorage without starting the receiver
    pg.evaluate(
        """async ([store, web, withField, mixes, origin]) => {
          const { CAMS, MIXES } = await import(origin + '/js/data.js');
          const cams = CAMS.map((c, i) => {
            const on = web === 'all' ? true : web === 'none' ? false : Array.isArray(web) ? web.includes(c.id) : false;
            const o = { ...c, castable: true, castNote: on ? 'web-only' : '' };
            if (withField) o.webOnly = on; else delete o.webOnly;
            return o;
          });
          localStorage.setItem(store, JSON.stringify({ at: Date.now(), cams, mixes: mixes || MIXES }));
        }""",
        [STORE, web, with_field, mixes, base],
    )
