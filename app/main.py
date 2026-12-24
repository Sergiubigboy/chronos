"""Core process: API + web + scheduler + brain.  Run: python -m app.main"""
from __future__ import annotations

import asyncio
import hmac
import logging
import mimetypes
import secrets
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core import clock, prefs
from app.core import tools as toolreg
from app.core.tools import ToolError
from app.core.config import ROOT, VERSION, get_settings
from app.core.db import get_db
from app.core.events import bus
from app.core.tasks import spawn

log = logging.getLogger("kairo")
WEB_DIST = ROOT / "web" / "dist"
SESSION_DAYS = 90
JOURNAL_MIN = 15
SAY_WAIT_S = 40   # a phone shortcut gives up after a minute; a longer answer comes as a message
JOURNAL_TOOLS = {"journal_add", "journal_edit", "journal_delete", "journal_day", "journal_days", "journal_search",
                 "journal_on_this_day", "journal_week_material", "journal_save_summary"}
PUBLIC = ("/api/health", "/api/auth/", "/api/say", "/api/phone", "/confirm/", "/manifest", "/assets/", "/icons/", "/sw.js", "/favicon")


def signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="kairo")


def _ok_cookie(req: Request, name: str, max_age: int) -> bool:
    v = req.cookies.get(name)
    if not v:
        return False
    try:
        signer().loads(v, max_age=max_age)
        return True
    except (BadSignature, SignatureExpired):
        return False


def authed(req: Request) -> bool:
    if req.headers.get("x-core-token") == get_settings().core_token:
        return True
    return _ok_cookie(req, "kairo_session", SESSION_DAYS * 86400)


def journal_unlocked(req: Request) -> bool:
    return req.headers.get("x-core-token") == get_settings().core_token or _ok_cookie(req, "kairo_journal", JOURNAL_MIN * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    s = get_settings()
    for bad, what in ((s.secret_key == "change-me", "SECRET_KEY"), (s.core_token == "dev-core-token", "CORE_TOKEN"),
                      (s.web_pin == "0000", "WEB_PIN"), (s.journal_pin == "0000", "JOURNAL_PIN")):
        if bad:
            logging.getLogger("kairo").warning("%s are valoarea implicită – schimb-o în .env înainte să-l expui în rețea", what)
    get_db()
    toolreg.load_all()
    from app.modules.finance import _load_custom_categories
    _load_custom_categories()
    from app.scheduler.loop import Scheduler
    sched = Scheduler()
    if not getattr(app.state, "no_scheduler", False):
        sched.start()
    app.state.scheduler = sched
    from app.modules import desk, dev, printer
    desk.resume_timer()
    if not getattr(app.state, "no_scheduler", False):
        await printer.start()
    after = spawn(dev.after_start())
    yield
    after.cancel()
    await printer.stop()
    await sched.stop()
    from app.agent.brain import brain
    await brain.close()


app = FastAPI(title="Kairo", lifespan=lifespan)


@app.middleware("http")
async def guard(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api/") and not p.startswith(PUBLIC) and not authed(request):
        return JSONResponse({"ok": False, "message": "Neautentificat."}, status_code=401)
    return await call_next(request)


# ── auth ─────────────────────────────────────────────────────────────

PIN_TRIES, PIN_LOCK_S = 8, 300
_wrong_pins: dict[str, list[float]] = {}


async def check_pin(kind: str, given: object, right: str) -> None:
    """Wrong PINs wait a little; after PIN_TRIES in five minutes that lock closes for everyone, right PIN included."""
    now = time.monotonic()
    recent = [t for t in _wrong_pins.get(kind, []) if now - t < PIN_LOCK_S]
    if len(recent) >= PIN_TRIES:
        wait = int((PIN_LOCK_S - (now - recent[0])) // 60) + 1
        raise HTTPException(429, f"Prea multe încercări. Mai încearcă peste {wait} {'minut' if wait == 1 else 'minute'}.")
    if hmac.compare_digest(str(given or "").encode(), str(right).encode()):
        _wrong_pins.pop(kind, None)
        return
    _wrong_pins[kind] = [*recent, now]
    await asyncio.sleep(0.8)
    raise HTTPException(401, "Cheia scurtăturii nu mai e bună." if kind == "say" else "PIN greșit.")


@app.post("/api/auth/login")
async def login(body: dict):
    await check_pin("web", body.get("pin"), get_settings().web_pin)
    r = JSONResponse({"ok": True, "name": prefs.get("assistant_name")})
    r.set_cookie("kairo_session", signer().dumps("ok"), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax")
    return r


@app.get("/api/auth/status")
async def auth_status(request: Request):
    s = get_settings()
    return {"authed": authed(request), "journal": journal_unlocked(request), "name": prefs.get("assistant_name"),
            "pin_len": len(s.web_pin), "journal_pin_len": len(s.journal_pin)}


@app.post("/api/auth/logout")
async def logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie("kairo_session")
    r.delete_cookie("kairo_journal")
    return r


@app.post("/api/journal/unlock")
async def journal_unlock(body: dict):
    await check_pin("journal", body.get("pin"), get_settings().journal_pin)
    r = JSONResponse({"ok": True})
    r.set_cookie("kairo_journal", signer().dumps("j"), max_age=JOURNAL_MIN * 60, httponly=True, samesite="lax")
    return r


@app.post("/api/journal/lock")
async def journal_lock():
    r = JSONResponse({"ok": True})
    r.delete_cookie("kairo_journal")
    return r


@app.get("/api/health")
async def health():
    get_db().scalar("SELECT 1")
    return {"ok": True, "name": prefs.get("assistant_name"), "time": clock.iso(clock.now()), "version": VERSION}


@app.exception_handler(ToolError)
async def tool_error(_: Request, e: ToolError):
    """What a tool refuses is something to tell him, not a crash."""
    return JSONResponse({"detail": str(e)}, 400)


# ── tools (every UI action goes through here) ───────────────────────

@app.get("/api/tools")
async def tools_catalog(fast: int = 0):
    return toolreg.catalog(fast_only=bool(fast))


@app.post("/api/tools/{name}")
async def tool_call(name: str, request: Request):
    if name in JOURNAL_TOOLS and not journal_unlocked(request):
        raise HTTPException(423, "Jurnalul e blocat.")
    if name.startswith("dev_") and name != "dev_status":
        raise HTTPException(403, "Modul dev se aprobă din chat.")
    body = await request.json() if (await request.body()) else {}
    return await toolreg.call(name, body, toolreg.ToolContext(channel="web"))


# ── screens ─────────────────────────────────────────────────────────

@app.get("/api/today")
async def today():
    """The Today screen: the day as one list (your plans + what Kairo does), what you did, tomorrow, money, bus."""
    from app.core.notify import recent
    from app.modules import finance, lists, meals, noticed, printer
    from app.modules import plans as pl
    db = get_db()
    now = clock.now()
    day = pl.day_view()
    mine = [p for p in day["items"] if p["mine"]]
    nxt = next((p for p in mine if p["state"] == "active"), None) or \
        next((p for p in mine if p["state"] in ("postponed", "planned") and p["time"]), None) or \
        next((p for p in mine if p["state"] in ("postponed", "planned")), None)
    s_today = finance.summary("today")
    s_month = finance.summary("month")
    bus_info = None
    try:
        from app.modules import transit
        dests = transit.load_config().get("destinations", {})
        if dests:
            first = db.kv_get("today.bus_dest") or next(iter(dests))
            o = transit.next_bus(first)
            bus_info = {"dest": o["label"], "message": o["message"], "options": o["options"][:2], "walk_min": o["walk_min"]}
    except Exception as e:  # noqa: BLE001
        bus_info = {"error": str(e)}
    tomorrow = pl.day_view(now.date() + timedelta(days=1))
    learned = db.all("SELECT id, title, why FROM habits WHERE origin = 'învățat' AND status = 'activ' AND strict = 0 "
                     "AND created_at >= ? ORDER BY id DESC LIMIT 2", (clock.iso(now - timedelta(days=3)),))
    return {
        "now": clock.iso(now), "name": prefs.get("assistant_name"),
        "next": nxt, "day": day, "tomorrow": [p for p in tomorrow["items"] if p["mine"] or p["actions"]],
        "tokens_left": pl.tokens_left(), "emergency_left": pl.emergency_left(), "tone": pl.tone(), "learned": learned,
        "money": {"today_out": s_today["out_minor"], "today_in": s_today["in_minor"], "month_out": s_month["out_minor"],
                  "month_in": s_month["in_minor"], "total": s_month["total_minor"], "goal": s_month["goal"]},
        "food": meals.today_kcal() if prefs.get("food_tracking") else None, "bus": bus_info,
        "printer": printer.glance(), "noticed": noticed.cards(noticed.SHOW),
        "lists": [{"name": x["name"], "left": x["left"]} for x in lists.overview() if x["left"]], "away": pl.is_away(now.date()), "recent": recent(3),
    }


@app.get("/api/plans")
async def plans_view(scope: str = "today"):
    from app.modules import plans as pl
    return {**pl.list_(scope), "stats": pl.stats(7), "patterns": pl.patterns(), "tone": pl.tone(),
            "away": pl.is_away(clock.today())}


@app.get("/api/finance/overview")
async def finance_overview(period: str = "month"):
    from app.modules import bills, finance
    s = finance.summary(period)
    return {**s, "bills": bills.active(), "forecast": bills.forecast(), "projects": finance.projects_overview(), "debts": finance.debts(), "series": finance.daily_series(90),
            "categories": finance.categories(), "transactions": finance.list_transactions(limit=30)["transactions"]}


@app.get("/api/finance/project/{slug}")
async def finance_project(slug: str):
    from app.modules import finance
    from app.modules import studio
    try:
        d = finance.project_detail(slug)
        return {**d, **studio.overview(d["project"]["slug"])}
    except ToolError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/finance/transactions")
async def finance_tx(days: int | None = None, project: str | None = None, account: str | None = None,
                     q: str | None = None, offset: int = 0):
    from app.modules import finance
    return finance.list_transactions(days=days, project=project, account=account, query=q, limit=80, offset=offset)


def _require_journal(request: Request):
    if not journal_unlocked(request):
        raise HTTPException(423, "Jurnalul e blocat.")


@app.get("/api/journal/days")
async def journal_days(request: Request, before: str | None = None):
    _require_journal(request)
    from app.modules import journal
    return {**journal.list_days(40, before), "today": clock.logical_day().isoformat(), "stats": journal.stats(), "on_this_day": journal.on_this_day()}


@app.get("/api/journal/day/{day}")
async def journal_day(day: str, request: Request):
    _require_journal(request)
    from app.modules import journal
    return journal.get_day(day)


@app.get("/api/journal/search")
async def journal_search(q: str, request: Request):
    _require_journal(request)
    from app.modules import journal
    return journal.search(q)


@app.post("/api/journal/photo")
async def journal_photo(request: Request, file: UploadFile = File(...), day: str | None = Form(None), caption: str = Form("")):
    _require_journal(request)
    from app.modules import journal
    data = await file.read()
    ext = Path(file.filename or "x.jpg").suffix or ".jpg"
    return journal.add_photo(data, ext, day, caption)


@app.get("/api/photos/{kind}/{name}")
async def photo(kind: str, name: str, request: Request):
    if kind == "journal":
        _require_journal(request)
    base = (get_settings().photos_dir / kind).resolve()
    f = (base / name).resolve()
    if base not in f.parents or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/you")
async def you():
    """What Kairo learned about you: habits, body, the month in numbers, what it remembers."""
    from app.modules import dates, health, meals
    from app.modules import plans as pl
    db = get_db()
    t = clock.today()
    m_start = t.replace(day=1).isoformat()
    month = {
        "done": db.scalar("SELECT COUNT(*) FROM plans WHERE state = 'done' AND mine = 1 AND day >= ?", (m_start,)) or 0,
        "missed": db.scalar("SELECT COUNT(*) FROM plans WHERE state = 'missed' AND day >= ?", (m_start,)) or 0,
        "gym": len(health.gym_days(m_start)),
        "journal_days": db.scalar("SELECT COUNT(DISTINCT day) FROM journal_entries WHERE day >= ? AND kind='entry'", (m_start,)) or 0,
        "moments": db.scalar("SELECT COUNT(*) FROM moments WHERE day >= ?", (m_start,)) or 0,
    }
    weeks = []
    for k in range(7, -1, -1):
        a = t - timedelta(days=t.weekday() + 7 * k)
        b = a + timedelta(days=6)
        weeks.append({"start": a.isoformat(),  # things done = every moment (said, written, gym, plans done)
                      "done": db.scalar("SELECT COUNT(*) FROM moments WHERE day BETWEEN ? AND ?",
                                        (a.isoformat(), b.isoformat())) or 0,
                      "missed": db.scalar("SELECT COUNT(*) FROM plans WHERE state='missed' AND day BETWEEN ? AND ?",
                                          (a.isoformat(), b.isoformat())) or 0})
    facts = db.all("SELECT id, topic, text FROM facts ORDER BY id DESC LIMIT 12")
    habits = [{**h, "days": pl.habit_days(h)} for h in pl.habits_list()["habits"]]
    return {"habits": habits, "stats": pl.stats(7), "patterns": pl.patterns(), "tone": pl.tone(),
            "month": month, "weeks": weeks, "body": {**health.overview(), "food": meals.today() if prefs.get("food_tracking") else None}, "facts": facts, "dates": dates.upcoming()[:8],
            "away": pl.is_away(t), "tokens_left": pl.tokens_left(), "emergency_left": pl.emergency_left()}


@app.get("/api/weather")
async def weather_now():
    from app.integrations import weather
    return await weather.current()


@app.get("/api/home")
async def home_status():
    from app.modules import home, rules
    return {**await home.status(), "rules": rules.all_()}


# ── chat ─────────────────────────────────────────────────────────────

@app.get("/api/chat/history")
async def chat_history(before: int | None = None):
    from app.core.notify import recent
    return {"messages": recent(50, before)}


@app.post("/api/chat")
async def chat(body: dict):
    from app.agent.brain import brain
    r = await brain.handle(str(body.get("text", "")), channel=body.get("channel", "web"))
    return r.as_dict()


@app.post("/api/chat/photo")
async def chat_photo(file: UploadFile = File(...), text: str = Form(""), channel: str = Form("web")):
    from app.agent.brain import brain
    data = await file.read()
    mime = file.content_type or mimetypes.guess_type(file.filename or "")[0] or "image/jpeg"
    meals_dir = get_settings().photos_dir / "meals"
    meals_dir.mkdir(parents=True, exist_ok=True)
    name = f"{clock.now():%Y%m%d-%H%M%S}{Path(file.filename or 'x.jpg').suffix or '.jpg'}"
    (meals_dir / name).write_bytes(data)
    r = await brain.handle((text + f"\n[poza salvată ca meals/{name}]").strip(), channel=channel, images=[(data, mime)])
    return r.as_dict()


@app.post("/api/chat/button")
async def chat_button(body: dict):
    from app.core.buttons import handle
    from app.core.notify import log_message
    text = await handle(str(body.get("data", "")), channel=body.get("channel", "web"))
    log_message("assistant", body.get("channel", "web"), text)
    return {"text": text}


# ── settings ─────────────────────────────────────────────────────────

@app.get("/api/settings")
async def settings_get():
    from app.integrations.home_assistant import get_ha
    from app.integrations.wled import get_wled
    from app.core import backup
    from app.scheduler.rituals import ritual_times
    from app.modules import agenda, printer
    from app.modules.system import usage
    s = get_settings()
    return {
        "prefs": prefs.schema_with_values(),
        "usage": usage(),
        "integrations": [
            {"name": "Claude (creier)", "ok": bool(s.claude_code_oauth_token or s.anthropic_api_key), "hint": "CLAUDE_CODE_OAUTH_TOKEN"},
            {"name": "Telegram", "ok": bool(s.telegram_bot_token and s.telegram_owner_id), "hint": "TELEGRAM_BOT_TOKEN"},
            {"name": "LED-uri (WLED)", "ok": not getattr(get_wled(), "simulated", False), "hint": "WLED_URL"},
            {"name": "Home Assistant", "ok": not getattr(get_ha(), "simulated", False), "hint": "HA_URL + HA_TOKEN"},
            {"name": "Imprimanta 3D", "ok": printer.config() is not None, "hint": "legătura: Setări, Imprimantă"},
            {"name": "Voce", "ok": s.voice_enabled, "hint": "VOICE_ENABLED"},
            {"name": "Modul dev", "ok": bool(prefs.get("dev_enabled")), "hint": "Setări, Schimbări în cod"},
        ],
        "rituals": ritual_times(), "calendars": agenda.status(),
        "backups": [p.name for p in backup.existing()[-5:]],
    }


@app.post("/api/settings")
async def settings_set(body: dict):
    r = await toolreg.call("system_set_pref", {"key": body.get("key"), "value": str(body.get("value"))})
    return r


@app.post("/api/calendar")
async def calendar_connect(body: dict):
    from app.modules import agenda
    return await agenda.connect(str(body.get("name") or ""), str(body.get("url") or ""))


@app.post("/api/calendar/forget")
async def calendar_forget(body: dict):
    from app.modules import agenda
    return agenda.disconnect(str(body.get("name") or ""))


@app.get("/api/lists")
async def lists_view():
    from app.modules import lists
    return {"lists": lists.overview()}


@app.get("/api/search")
async def search_view(q: str, request: Request):
    from app.modules import recall
    return {"groups": recall.find(q, journal=journal_unlocked(request))}


@app.get("/api/recap")
async def recap_view(period: str | None = None):
    from app.modules import recall
    return recall.recap(period)


# ── iPhone shortcut: "Hey Siri, Kairo" ───────────────────────────────

@app.get("/api/shortcut")
async def shortcut_get():
    from app.modules import phone
    return {"key": get_db().kv_get("say.key"), "last_payment": phone.last()}


@app.post("/api/shortcut")
async def shortcut_new(body: dict):
    """A key that can only talk to Kairo. A new one replaces the old one; off removes it."""
    key = None if body.get("off") else secrets.token_urlsafe(18)
    get_db().kv_set("say.key", key)
    return {"key": key}


@app.post("/api/say")
async def say(body: dict, request: Request):
    """One sentence in, the answer as plain text out, so a phone shortcut can read it aloud."""
    from app.agent.brain import brain
    from app.core.notify import send
    from app.core.tasks import spawn
    key = get_db().kv_get("say.key")
    given = request.headers.get("x-kairo-key") or ""
    if not key:
        raise HTTPException(403, "Scurtătura nu e pornită.")
    await check_pin("say", given, key)
    text = str(body.get("text") or "").strip()[:2000]
    if not text:
        raise HTTPException(400, "N-am auzit nimic.")
    task = spawn(brain.handle(text, channel="siri"))
    done, _ = await asyncio.wait({task}, timeout=SAY_WAIT_S)
    if done:
        return PlainTextResponse(task.result().text)
    task.add_done_callback(lambda t: t.cancelled() or t.exception() or send(t.result().text))
    return PlainTextResponse("Mai am puțin de lucru la asta. Îți scriu când e gata.")


@app.post("/api/phone")
async def phone_note(body: dict, request: Request):
    """A notification or a Wallet payment forwarded by an iPhone automation. Same key as the shortcut."""
    from app.modules import phone
    key = get_db().kv_get("say.key")
    if not key:
        raise HTTPException(403, "Scurtătura nu e pornită.")
    await check_pin("say", request.headers.get("x-kairo-key") or "", key)
    part = lambda k: str(body.get(k) or "")[:1000]  # noqa: E731
    return phone.receive(part("title"), part("text") or part("amount"), part("merchant"), part("card"))


@app.get("/api/printer")
async def printer_get():
    from app.modules import printer
    cfg = printer.config() or {}
    return {**printer.status(), "name": cfg.get("name"), "host": cfg.get("host"), "serial": cfg.get("serial")}


@app.post("/api/printer/find")
async def printer_find():
    from app.integrations import bambu
    return {"found": await bambu.discover()}


@app.post("/api/printer")
async def printer_connect(body: dict):
    from app.modules import printer
    return await printer.connect(*(str(body.get(k) or "") for k in ("host", "serial", "code", "name")))


@app.post("/api/printer/forget")
async def printer_forget():
    from app.modules import printer
    return await printer.forget()


@app.post("/api/backup")
async def backup_now():
    from app.core.backup import run_backup
    return {"ok": True, "file": run_backup().name}


# ── physical proof (NFC / iOS Shortcuts) ─────────────────────────────

@app.api_route("/confirm/{token}", methods=["GET", "POST"])
async def confirm(token: str):
    from app.core.notify import send
    from app.modules.plans import confirm_token
    try:
        r = confirm_token(token)
    except ToolError as e:
        return HTMLResponse(f"<meta name=viewport content='width=device-width'><h2 style='font-family:sans-serif'>{e}</h2>", 404)
    send(r["message"], kind="confirm")
    return HTMLResponse(f"<meta name=viewport content='width=device-width'><h2 style='font-family:sans-serif'>{r['message']}</h2>")


# ── live events ──────────────────────────────────────────────────────

@app.websocket("/api/ws")
async def ws(socket: WebSocket):
    if socket.headers.get("x-core-token") != get_settings().core_token and not _ok_cookie_ws(socket):
        await socket.close(code=4401)
        return
    await socket.accept()
    from app.core.notify import acknowledge, missed_notifications
    client = socket.query_params.get("client", "web")
    q = bus.subscribe()
    bus.clients[client] += 1

    async def send() -> None:
        await socket.send_json({"type": "hello", "data": {"version": VERSION, "time": clock.iso(clock.now())}})
        for m in missed_notifications(client):
            await socket.send_json({"type": "notify", "data": m})
        while True:
            await socket.send_json(await q.get())

    async def receive() -> None:  # notices a closed page or a dead client, not only when there is something to say
        while True:
            msg = await socket.receive_json()
            if isinstance(msg, dict) and msg.get("ack"):
                acknowledge(client, int(msg["ack"]))

    tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        bus.unsubscribe(q)
        bus.clients[client] -= 1


def _ok_cookie_ws(socket: WebSocket) -> bool:
    v = socket.cookies.get("kairo_session")
    try:
        signer().loads(v or "", max_age=SESSION_DAYS * 86400)
        return True
    except (BadSignature, SignatureExpired):
        return False


# ── desk terminal (ESP32 panel via app.desk, kiosk page) ──────────────

@app.post("/api/desk/input")
async def desk_input(body: dict):
    from app.modules import desk
    return await desk.handle(body)


@app.post("/api/desk/voice")
async def desk_voice(body: dict):
    from app.modules import desk
    desk.voice_state(str(body.get("state", "idle")), float(body.get("level", 0) or 0))
    return {"ok": True}


@app.get("/api/desk/state")
async def desk_state():
    from app.modules import desk
    st = desk.status()
    desk.show()
    return st


@app.get("/api/auth/kiosk")
async def kiosk_login(t: str = ""):
    """The desk's big screen logs in once with KIOSK_TOKEN (set by deploy/kiosk.sh), then stays on /birou."""
    s = get_settings()
    if not s.kiosk_token or t != s.kiosk_token:
        await asyncio.sleep(0.8)
        raise HTTPException(401, "Token greșit.")
    r = RedirectResponse("/birou")
    r.set_cookie("kairo_session", signer().dumps("ok"), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax")
    return r


# ── voice in the browser ─────────────────────────────────────────────

@app.get("/api/voice/models")
async def voice_models():
    from app.voice.realtime import LIVE_MODELS
    s = get_settings()
    return {"models": LIVE_MODELS, "default": s.gemini_live_model, "ready": bool(s.gemini_api_key),
            "idle_s": prefs.get("voice_idle_end_s"),
            "brain": "Claude" if (s.brain_enabled and (s.claude_code_oauth_token or s.anthropic_api_key)) else "offline"}


@app.get("/api/voice/context")
async def voice_context():
    from app.voice.realtime import voice_context as ctx
    return {"context": ctx()}


@app.websocket("/api/voice/live")
async def voice_live(socket: WebSocket):
    if not _ok_cookie_ws(socket):
        await socket.close(code=4401)
        return
    await socket.accept()
    from app.voice.web_relay import relay
    try:
        await relay(socket, socket.query_params.get("model"))
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logging.getLogger("kairo").exception("voice relay")
        try:
            await socket.send_json({"type": "error", "message": f"Eroare: {e}"})
        except Exception:
            pass
    finally:
        try:
            await socket.close()
        except Exception:
            pass


@app.get("/voce")
async def voice_page():
    """Old bookmark: the voice now lives in the app (the big button), this opens it straight away."""
    return RedirectResponse("/?voce=1")


# ── web app (PWA) ────────────────────────────────────────────────────

@app.get("/{path:path}")
async def spa(path: str):
    f = (WEB_DIST / path).resolve()
    if path and WEB_DIST.resolve() in f.parents and f.is_file():
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
        return FileResponse(f, headers=headers)
    if path.startswith(("assets/", "icons/", "api/")):  # an old page asking for a file of an old build
        raise HTTPException(404)
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return HTMLResponse("<p>Web-ul nu e construit încă: <code>cd web && npm install && npm run build</code></p>")


def main() -> None:
    import uvicorn
    s = get_settings()
    uvicorn.run("app.main:app", host=s.host, port=s.port, proxy_headers=True, log_level="info",
                timeout_graceful_shutdown=5)   # open pages keep a websocket; without a limit a stop waits for them


if __name__ == "__main__":
    main()
