"""Runtime preferences: everything Sergiu wants to tweak and test lives here, editable from the
Settings screen (toggles, steppers) and by talking to the assistant. Defaults come from .env."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.config import get_settings
from app.core.db import get_db

# key: (type, label, group, help, extra)
SCHEMA: dict[str, dict] = {
    # negotiation
    "postpone_tokens_per_day": {"type": "int", "min": 0, "max": 10, "group": "Cât insistă", "label": "Amânări pe zi"},
    "emergency_switches_per_month": {"type": "int", "min": 0, "max": 10, "group": "Cât insistă", "label": "Ieșiri de urgență pe lună"},
    "escalation_minutes": {"type": "ladder", "group": "Cât insistă", "label": "Pașii de insistență (minute)",
                           "help": "Telegram, voce, LED-uri, insistență, ratat"},
    "ladder_voice": {"type": "bool", "group": "Cât insistă", "label": "Pasul cu vocea de pe birou"},
    "ladder_led": {"type": "bool", "group": "Cât insistă", "label": "Pasul cu LED-uri pulsate"},
    "tone": {"type": "choice", "choices": ["auto", "gentle", "normal", "firm"], "group": "Cât insistă", "label": "Tonul",
             "help": "auto = blând la început, mai ferm când merge bine"},
    "referee_enabled": {"type": "bool", "group": "Cât insistă", "label": "Arbitru: un prieten primește raportul săptămânal"},
    # plans
    "flex_checkpoints": {"type": "times", "group": "Planuri", "label": "Când îți amintesc de planurile fără oră",
                         "help": "orele, separate prin virgulă; ultima e ultimul apel"},
    "day_end": {"type": "time", "group": "Planuri", "label": "Când se încheie ziua", "help": "ce nu e făcut până atunci rămâne ratat"},
    "learn_habits": {"type": "bool", "group": "Planuri", "label": "Kairo învață singur obiceiurile",
                     "help": "din ce faci și ce scrii în jurnal; obiceiurile învățate sunt blânde"},
    "learn_min_days": {"type": "int", "min": 2, "max": 10, "group": "Planuri", "label": "Din câte zile devine obicei",
                       "help": "zile diferite în ultimele 3 săptămâni"},
    # voice
    "voice_idle_end_s": {"type": "int", "min": 3, "max": 60, "group": "Voce", "label": "Închide singur după (secunde de liniște)"},
    # dev mode
    "dev_enabled": {"type": "bool", "group": "Schimbări în cod", "label": "Kairo își poate schimba singur codul",
                    "help": "îi ceri ceva nou și îl construiește; dacă testele pică, nu aplică nimic"},
    "dev_auto_apply": {"type": "bool", "group": "Schimbări în cod", "label": "Aplică singur schimbările dacă testele trec",
                       "help": "altfel îți cere „da” pentru fiecare; oricum se pot anula"},
    "auto_update": {"type": "bool", "group": "Schimbări în cod", "label": "Se actualizează singur de pe GitHub",
                    "help": "verifică din când în când, reconstruiește site-ul și repornește; revine dacă nu pornește"},
    "update_check_min": {"type": "int", "min": 5, "max": 720, "group": "Schimbări în cod", "label": "Verifică actualizări la (minute)"},
    "dev_auto_push": {"type": "bool", "group": "Schimbări în cod", "label": "Salvează pe GitHub după fiecare schimbare"},
    # rituals
    "ritual_morning": {"type": "bool", "group": "Ritualuri", "label": "Briefing de dimineață"},
    "ritual_evening": {"type": "bool", "group": "Ritualuri", "label": "Planificarea de seară"},
    "ritual_weekly": {"type": "bool", "group": "Ritualuri", "label": "Raportul săptămânal"},
    "ritual_money": {"type": "bool", "group": "Ritualuri", "label": "Rapoartele de bani (săptămânal, lunar)"},
    # printer
    "printer_notify": {"type": "bool", "group": "Imprimantă", "label": "Îmi scrie când e gata sau se oprește",
                       "help": "între 23 și 8 mesajul vine fără sunet"},
    "filament_lei_kg": {"type": "int", "min": 20, "max": 600, "step": 5, "group": "Imprimantă", "label": "Cât costă un kg de filament (lei)",
                        "help": "folosit la prețul printurilor; dacă îi spui cât ai dat pe role, ia prețul de acolo"},
    "printer_watts": {"type": "int", "min": 20, "max": 1000, "step": 10, "group": "Imprimantă", "label": "Consumul imprimantei (W)"},
    "kwh_lei": {"type": "float", "min": 0, "max": 5, "step": 0.1, "unit": "lei", "group": "Imprimantă", "label": "Curentul (lei pe kWh)"},
    "price_markup": {"type": "float", "min": 1, "max": 10, "step": 0.5, "unit": "×", "group": "Imprimantă", "label": "De câte ori costul e prețul de vânzare"},
    # money
    "month_budget": {"type": "int", "min": 0, "max": 50000, "step": 100, "group": "Bani", "label": "Buget pe lună (lei)",
                     "help": "0 = fără buget; altfel îți arată cât poți cheltui pe zi"},
    # food
    "food_tracking": {"type": "bool", "group": "Mâncare", "label": "Ține socoteala mâncării și a caloriilor",
                      "help": "oprit = nu aduce vorba de mâncare și nu apare pe site"},
    "meals_enabled": {"type": "bool", "group": "Mâncare", "label": "Mesele ca obiceiuri zilnice"},
    "meals_importance": {"type": "choice", "choices": ["1", "2", "3"], "group": "Mâncare", "label": "Cât insistă la mese",
                         "help": "1 = doar mesaj, 2 = normal, 3 = important"},
    "kcal_target": {"type": "int", "min": 1200, "max": 5000, "step": 100, "group": "Mâncare", "label": "Ținta de calorii"},
    # costs
    "proactive_max_per_day": {"type": "int", "min": 0, "max": 50, "group": "Costuri", "label": "Mesaje proactive cu AI pe zi"},
    "voice_daily_cost_limit_usd": {"type": "float", "min": 0, "max": 10, "step": 0.1, "group": "Costuri", "label": "Limită voce live ($/zi)"},
    "tts_daily_cost_limit_usd": {"type": "float", "min": 0, "max": 10, "step": 0.1, "group": "Costuri", "label": "Limită TTS ($/zi)"},
    # identity
    "assistant_name": {"type": "str", "group": "General", "label": "Numele asistentului"},
    "style": {"type": "text", "group": "General", "label": "Cum vrei să-ți vorbească",
              "help": "de ex. „scurt, cu glume, fără să mă iei tare dimineața”; gol = cum a fost"},
}


def _defaults() -> dict[str, Any]:
    s = get_settings()
    return {
        "postpone_tokens_per_day": s.postpone_tokens_per_day, "emergency_switches_per_month": s.emergency_switches_per_month,
        "escalation_minutes": s.escalation_minutes, "ladder_voice": True, "ladder_led": True, "tone": "auto",
        "referee_enabled": False, "flex_checkpoints": "12:00,17:00,20:30", "day_end": "23:30",
        "learn_habits": True, "learn_min_days": 3, "voice_idle_end_s": 8, "dev_enabled": s.dev_mode_enabled, "dev_auto_apply": True, "dev_auto_push": True, "auto_update": True, "update_check_min": 15, "ritual_morning": True, "ritual_evening": True, "ritual_weekly": True,
        "ritual_money": True, "printer_notify": True, "filament_lei_kg": 90, "printer_watts": 150, "kwh_lei": 1.3, "price_markup": 2.5, "month_budget": 0, "food_tracking": False, "style": "", "meals_enabled": False, "meals_importance": "2", "kcal_target": s.kcal_target,
        "proactive_max_per_day": s.proactive_max_per_day, "voice_daily_cost_limit_usd": s.voice_daily_cost_limit_usd,
        "tts_daily_cost_limit_usd": s.tts_daily_cost_limit_usd, "assistant_name": s.assistant_name,
    }


def all_prefs() -> dict[str, Any]:
    vals = {**_defaults(), **(get_db().kv_get("prefs", {}) or {})}
    for k in ("flex_checkpoints", "day_end"):  # values saved before hours were padded
        vals[k] = ",".join(sorted(hhmm(x) for x in str(vals[k]).split(",") if x.strip()))
    return vals


def get(key: str) -> Any:
    return all_prefs()[key]


def hhmm(value: Any) -> str:
    """'9:00', '9.00', '9' → '09:00'. Hours are compared as text, so they must be padded."""
    v = str(value).strip().replace(".", ":")
    try:
        return datetime.strptime(v if ":" in v else f"{v}:00", "%H:%M").strftime("%H:%M")
    except ValueError as e:
        raise ValueError(f"„{value}” nu e o oră. Scrie de ex. 18:30.") from e


def coerce(key: str, value: Any) -> Any:
    spec = SCHEMA.get(key)
    if not spec:
        raise KeyError(key)
    t = spec["type"]
    if t == "bool":
        return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "da", "on", "yes")
    if t in ("int", "float"):
        v = int(float(value)) if t == "int" else float(value)
        if v < spec.get("min", v) or v > spec.get("max", v):
            raise ValueError(f"{spec['label']}: între {spec['min']} și {spec['max']}")
        return v
    if t == "choice":
        v = str(value)
        if v not in spec["choices"]:
            raise ValueError(f"{spec['label']}: una din {', '.join(spec['choices'])}")
        return v
    if t == "ladder":
        parts = [int(x) for x in str(value).replace(" ", "").split(",")]
        if len(parts) != 5 or parts != sorted(parts) or parts[0] != 0:
            raise ValueError("Pașii: 5 numere crescătoare, primul 0 (ex. 0,10,20,30,45)")
        return ",".join(map(str, parts))
    if t == "time":
        return hhmm(value)
    if t == "times":
        parts = sorted({hhmm(x) for x in str(value).split(",") if x.strip()})
        if not 1 <= len(parts) <= 6:
            raise ValueError("Între 1 și 6 ore, ex. 12:00,17:00,20:30")
        return ",".join(parts)
    return " ".join(str(value).split())[:300 if t == "text" else 40]


def set_pref(key: str, value: Any) -> Any:
    v = coerce(key, value)
    db = get_db()
    p = db.kv_get("prefs", {}) or {}
    p[key] = v
    db.kv_set("prefs", p)
    return v


def schema_with_values() -> list[dict]:
    vals = all_prefs()
    return [{"key": k, **spec, "value": vals[k]} for k, spec in SCHEMA.items()]
