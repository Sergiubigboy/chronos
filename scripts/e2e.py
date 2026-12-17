"""End-to-end test of a real conversation with Kairo, the way Sergiu talks to it.

    python scripts/e2e.py            # uses the keys and devices from .env, data in a temporary folder

Each step sends one sentence through the same brain the site, Telegram and voice use, then checks what really
changed: plans, moments, money, stock, the LED strip. Your real data is never touched (temporary DATA_DIR); the
LEDs and the speaker are the real ones, so you will see/hear them change.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="kairo-e2e-")


def main() -> int:
    from app.agent.brain import brain
    from app.core import clock
    from app.core import tools as toolreg
    from app.core.db import get_db
    from app.integrations import wled

    toolreg.load_all()
    db = get_db()
    has_brain = brain.backend is not None
    tomorrow = (clock.today() + timedelta(days=1)).isoformat()
    today = clock.today().isoformat()

    def plan_tomorrow(word: str):
        rows = db.all("SELECT title, at FROM plans WHERE day = ?", (tomorrow,))
        hit = [r for r in rows if word in r["title"].lower()]
        return bool(hit), f"planuri mâine: {[(r['title'], (r['at'] or '')[11:16]) for r in rows]}"

    def moment(word: str):
        rows = db.all("SELECT title FROM moments WHERE day = ?", (today,))
        return any(word in r["title"].lower() for r in rows), f"făcute azi: {[r['title'] for r in rows]}"

    def spent(amount: int, project: str):
        r = db.one("SELECT t.amount_minor, p.slug FROM transactions t LEFT JOIN projects p ON p.id = t.project_id "
                   "WHERE t.direction = 'out' AND t.deleted_at IS NULL ORDER BY t.id DESC LIMIT 1")
        return bool(r) and r["amount_minor"] == amount * 100 and r["slug"] == project, f"ultima cheltuială: {r}"

    def stock(project: str):
        r = db.one("SELECT i.name, i.quantity, p.slug FROM items i LEFT JOIN projects p ON p.id = i.project_id ORDER BY i.id DESC LIMIT 1")
        return bool(r) and r["slug"] == project, f"ultimul stoc: {r}"

    async def lights(pred, what):
        st = await wled.get_wled().state()
        return pred(st), f"{what}: efect {st.get('effect')}, paletă {st.get('palette')}, culoare {st.get('rgb')}, {st.get('bri')}/255"

    def says(*words):
        return lambda reply: (any(w in reply.lower() for w in words), "")

    steps = [
        ("Am un cont BT cu 7000 de lei.", True, lambda r: (db.scalar("SELECT COUNT(*) FROM accounts") > 0, "conturi create")),
        ("Mâine vreau să merg la sală la 18.", False, lambda r: plan_tomorrow("sal")),
        ("Mâine trebuie să termin și site-ul pentru Moviris, nu contează ora.", False, lambda r: plan_tomorrow("site")),
        ("Azi am ținut cursul de cycling.", False, lambda r: moment("cycling") if moment("cycling")[0] else moment("curs")),
        ("Am dat 45 de lei pe filament.", False, lambda r: spent(45, "print3d")),
        ("Am cumpărat 3 boostere Pokémon cu 150 de lei.", True, lambda r: stock("pokemon")),
        ("Pune niște lumini liniștite, ceva frumos.", True,
         lambda r: lights(lambda st: st.get("on") and st.get("effect") not in wled.HARSH, "lumini")),
        ("Pune lumină roșie.", True,
         lambda r: lights(lambda st: st.get("effect") in ("Solid", None) and (st.get("rgb") or [0, 0, 0])[0] > 200
                          and (st.get("rgb") or [0, 255, 0])[1] < 60, "roșu")),
        ("Ce am de făcut mâine?", True, says("sal")),
        ("Cât am cheltuit azi?", True, says("45")),
        ("Ce efecte frumoase are banda mea? Zi-mi trei.", True, says("pacifica", "aurora", "colorwaves", "lake", "flow", "plasma")),
    ]

    async def run() -> int:
        fails = 0
        print(f"Creier (Claude): {'DA' if has_brain else 'NU – sar pașii care au nevoie de el'}\n")
        for text, needs_brain, check in steps:
            if needs_brain and not has_brain:
                print(f"--  {text}\n    sărit: are nevoie de Claude\n")
                continue
            reply = await brain.handle(text, channel="e2e")
            res = check(reply.text)
            ok, detail = (await res) if asyncio.iscoroutine(res) else res
            fails += not ok
            print(f"{'OK' if ok else 'NU'}  {text}\n    Kairo: {reply.text[:300]}\n    {detail}\n")
        await brain.close()
        print(f"{len(steps) - fails if has_brain else '?'} / {len(steps)} pași trecuți" if has_brain else
              f"{fails} pași picați din cei care merg fără Claude")
        return 1 if fails else 0

    return asyncio.run(run())


if __name__ == "__main__":
    sys.exit(main())
