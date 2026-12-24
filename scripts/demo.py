"""Fill a separate data dir with invented demo data, to look at the UI without real data.

    DATA_DIR=/tmp/kairo-demo python -m scripts.demo && DATA_DIR=/tmp/kairo-demo python -m app.main
"""
from __future__ import annotations

import asyncio
import random
from datetime import timedelta

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.tools import call, load_all


async def everyday(now) -> None:
    """Lists, bills, orders, filament, prints, hours, rules, days and a calendar, all invented."""
    from app.modules import studio, work
    db = get_db()
    day = lambda n: (now + timedelta(days=n)).date().isoformat()  # noqa: E731
    await call("list_add", {"items": "lapte, ouă, cafea boabe, hârtie de copt"})
    await call("list_check", {"text": "cafea"})
    await call("list_add", {"items": "Dune, Oppenheimer", "list": "filme"})
    await call("dates_add", {"title": "Ziua lui Andrei", "date": "2005-12-21", "note": "Voia un suport de chei."})
    await call("dates_add", {"title": "Expiră buletinul", "date": day(64), "yearly": False, "ahead_days": 30})
    await call("dates_add", {"title": "Ziua mamei", "date": "1976-03-08"})
    await call("bills_add", {"name": "Chirie", "amount": 900, "next": day(1)})
    await call("bills_add", {"name": "Netflix", "amount": 40, "next": day(6), "auto": True})
    await call("bills_add", {"name": "Telefon", "amount": 35, "next": day(11)})
    await call("bills_add", {"name": "Bursă", "amount": 700, "next": day(8), "direction": "in"})
    await call("order_add", {"what": "suport de căști", "customer": "Radu", "qty": 2, "price": 120, "due": day(1)})
    await call("order_add", {"what": "cadou foto luminat", "customer": "Ioana", "price": 160, "due": day(5)})
    await call("order_add", {"what": "organizator birou", "customer": "Vlad", "price": 85})
    await call("order_update", {"name": "Vlad", "status": "gata"})
    await call("filament_add", {"name": "PETG negru", "cost": 92})
    await call("filament_use", {"name": "PETG negru", "grams": 885})
    await call("filament_add", {"name": "PLA mat alb", "cost": 79})
    await call("filament_use", {"name": "PLA mat alb", "grams": 260})
    for d, job, mins, g, how in ((9, "Organizator_birou_v3", 412, 186, "gata"), (6, "Suport chei perete", 95, 38, "gata"), (4, "Lampă straturi", 640, 270, "oprit"), (2, "Cadou foto Ioana test", 178, 64, "gata")):
        studio.print_ended(job, how, clock.iso(now - timedelta(days=d)), mins, g)
    for d, p, h in ((12, "moviris", 3), (9, "moviris", 4.5), (8, "print3d", 2), (5, "moviris", 2.5), (3, "print3d", 3.5)):
        await call("work_log", {"hours": h, "project": p, "when": day(-d)})
    db.insert("work_sessions", {"project_id": work._project("moviris")["id"], "what": "rame noi", "start": clock.iso(now - timedelta(minutes=48))})
    await call("finance_add_transaction", {"amount": 900, "direction": "in", "note": "fotografii eveniment", "project": "moviris", "account": "Card BT", "date": day(-5)})
    await call("rules_add", {"title": "Lumină caldă seara", "event": "arrive", "after": "18:00", "steps": [{"type": "scene", "name": "seara"}]})
    await call("rules_add", {"title": "Print gata", "event": "print_done", "steps": [{"type": "pulse", "color": "verde", "times": 4}]})
    for title, a, b, place in (("Curs Rezistența materialelor", "12:00", "14:00", "Sala 214"), ("Laborator CAD", "16:00", "18:00", "")):
        db.insert("calendar_events", {"feed": "Google", "day": day(0), "start": f"{day(0)}T{a}:00", "end": f"{day(0)}T{b}:00", "title": title, "place": place})


async def main() -> None:
    s = get_settings()
    assert "demo" in str(s.data_dir) or "tmp" in str(s.data_dir), "run demo only with DATA_DIR pointing to a scratch folder"
    load_all()
    db = get_db()
    random.seed(4)
    now = clock.now()
    for name, kind, bal in (("Cash", "cash", 640), ("Card BT", "card", 3120.5), ("Revolut", "revolut", 1480)):
        await call("finance_add_account", {"name": name, "kind": kind, "opening_balance": bal})
    db.run("UPDATE transactions SET date = ? WHERE kind = 'adjust'", ((now - timedelta(days=61)).date().isoformat(),))
    notes = [("filament PLA mat", 89), ("kebab", 32), ("benzină", 180), ("Lidl", 146.3), ("abonament sală", 150), ("Spotify", 25),
             ("cafea", 14), ("cutii livrare", 38), ("Bolt", 22.5), ("pizza", 54)]
    for d in range(60, 0, -1):
        day = (now - timedelta(days=d)).date().isoformat()
        for _ in range(random.randint(0, 3)):
            n, a = random.choice(notes)
            await call("finance_add_transaction", {"amount": round(a * random.uniform(0.8, 1.2), 2), "direction": "out", "note": n,
                                                   "account": random.choice(["Cash", "Card BT"]), "date": day})
        if d % 7 == 3:
            await call("finance_add_transaction", {"amount": 600, "direction": "in", "note": "ore cycling", "project": "cycling", "account": "Card BT", "date": day})
    await call("finance_buy_stock", {"name": "Booster box Surging Sparks", "total_cost": 690, "quantity": 3, "account": "Revolut", "date": (now - timedelta(days=20)).date().isoformat()})
    await call("finance_buy_stock", {"name": "Hanorac Carhartt", "total_cost": 120, "account": "Cash", "date": (now - timedelta(days=9)).date().isoformat()})
    await call("finance_sell", {"name": "booster box", "price": 340, "fees": 12, "platform": "Vinted", "account": "Revolut", "date": (now - timedelta(days=4)).date().isoformat()})
    await call("finance_add_transaction", {"amount": 108, "direction": "in", "note": "cadou foto printat", "project": "print3d", "account": "Cash"})
    await call("finance_add_transaction", {"amount": 45, "direction": "out", "note": "filament PETG", "account": "Cash"})
    await call("finance_add_debt", {"person": "Andrei", "amount": 150, "direction": "owed_to_me", "reason": "bilete concert"})

    texts = ["Am fost la sală, spate și biceps. Am mâncat bine la prânz, seara am lucrat la Moviris până târziu.",
             "Zi lentă. Am printat trei suporturi pentru căști și am pozat produsele pentru Instagram.",
             "Curs de cycling la 18, sala plină. M-am simțit foarte bine după.",
             "Am vândut un booster pe Vinted. Am uitat să mănânc la prânz, iar.",
             "Ședință cu cei de la Moviris despre ramele noi. Seara am citit despre brevet."]
    for d in range(14, 0, -1):
        if d in (6, 10):
            continue
        day = (now - timedelta(days=d)).date().isoformat()
        await call("journal_add", {"text": random.choice(texts), "day": day})
    await call("journal_add", {"text": "Acum un an: prima seară cu Chronos pe birou.", "day": now.date().replace(year=now.year - 1).isoformat()})

    for kg, d in ((72.1, 56), (72.4, 42), (72.9, 28), (73.0, 14), (73.4, 2)):
        await call("health_log_weight", {"kg": kg, "date": (now - timedelta(days=d)).date().isoformat()})
    db.insert("meals", {"ts": clock.iso(now.replace(hour=9, minute=40)), "day": now.date().isoformat(), "description": "ovăz cu banane și unt de arahide",
                        "kcal_low": 600, "kcal_high": 750, "source": "telegram"})

    # what he did in the last three weeks (said, written, gym) → Kairo learns the habits by itself
    from app.modules import plans as pl
    for d in range(21, 0, -1):
        day = now - timedelta(days=d)
        if day.weekday() in (0, 2, 4):
            clock.freeze(day.replace(hour=18, minute=random.choice((5, 10, 20)), second=0, microsecond=0))
            await call("health_log_gym", {"kind": "sală"})
        if day.weekday() in (1, 3):
            clock.freeze(day.replace(hour=19, minute=0, second=0, microsecond=0))
            await call("life_log", {"what": "am ținut cursul de cycling"})
    clock.freeze(now.replace(hour=3, minute=30))
    pl.learn(notify=False)
    clock.freeze(None)

    base = now.replace(second=0, microsecond=0)
    await call("plans_add", {"title": "Sună contabilul pentru Moviris", "when": (base + timedelta(hours=1)).strftime("%H:%M")})
    await call("plans_add", {"title": "Postează reel cu suporturile printate", "when": "azi"})
    await call("plans_add", {"title": "Termină designul pentru suportul de căști", "when": "mâine"})
    await call("plans_add", {"title": "Trimite factura la Moviris", "when": "vineri"})
    await call("plans_add", {"title": "Mănâncă: cină", "when": "19:00", "until": "21:00", "repeat": "zilnic"})
    await call("plans_wake", {"at": "07:30", "when": "zilnic"})
    h = db.one("SELECT id FROM habits WHERE title = 'Seara' OR title LIKE 'Seara%'")
    if not h:
        hid = pl._create_habit("Seara liniștită", "daily", "22:00", mine=0, actions=__import__("app.modules.actions", fromlist=["x"]).TEMPLATES["seara"]["steps"])
        _ = hid
    await everyday(base)
    from app.core.notify import log_message
    log_message("user", "telegram", "am dat 45 de lei pe filament PETG")
    log_message("assistant", "telegram", "−45 lei · filament PETG · Print 3D · Cash. Scrie „anulează” dacă am greșit.", {"via": "quick"})
    log_message("user", "voice", "mâine vreau să termin designul pentru suportul de căști")
    log_message("assistant", "voice", "Notat pe mâine. Îți amintesc pe la prânz dacă nu te-ai apucat.", {"via": "claude"})
    cfg = s.data_dir / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    print("demo data ready in", s.data_dir)


if __name__ == "__main__":
    asyncio.run(main())
