"""Runtime preferences: everything Sergiu wants to tweak and test lives here, editable from the
Settings screen (toggles, steppers) and by talking to the assistant. Defaults come from .env."""
from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.core.db import get_db

# key: (type, label, group, help, extra)
SCHEMA: dict[str, dict] = {
    # negotiation
    "postpone_tokens_per_day": {"type": "int", "min": 0, "max": 10, "group": "Negociere", "label": "Jetoane de amânare pe zi"},
    "emergency_switches_per_month": {"type": "int", "min": 0, "max": 10, "group": "Negociere", "label": "Ieșiri de urgență pe lună"},
    "escalation_minutes": {"type": "ladder", "group": "Negociere", "label": "Pașii de insistență (minute)",
                           "help": "Telegram, voce, LED-uri, insistență, ratat"},
    "ladder_voice": {"type": "bool", "group": "Negociere", "label": "Pasul cu vocea de pe birou"},
    "ladder_led": {"type": "bool", "group": "Negociere", "label": "Pasul cu LED-uri pulsate"},
    "tone": {"type": "choice", "choices": ["auto", "gentle", "normal", "firm"], "group": "Negociere", "label": "Tonul",
             "help": "auto = blând la început, mai ferm când merge bine"},
    "referee_enabled": {"type": "bool", "group": "Negociere", "label": "Arbitru: un prieten primește raportul săptămânal"},
    # rituals
    "ritual_morning": {"type": "bool", "group": "Ritualuri", "label": "Briefing de dimineață"},
    "ritual_evening": {"type": "bool", "group": "Ritualuri", "label": "Planificarea de seară"},
    "ritual_weekly": {"type": "bool", "group": "Ritualuri", "label": "Raportul săptămânal"},
    "ritual_money": {"type": "bool", "group": "Ritualuri", "label": "Rapoartele de bani (săptămânal, lunar)"},
    # food
    "meals_enabled": {"type": "bool", "group": "Mâncare", "label": "Mesele ca angajamente zilnice"},
    "meals_importance": {"type": "choice", "choices": ["1", "2", "3"], "group": "Mâncare", "label": "Cât insistă la mese",
                         "help": "1 = doar mesaj, 2 = normal, 3 = important"},
    "kcal_target": {"type": "int", "min": 1200, "max": 5000, "step": 100, "group": "Mâncare", "label": "Ținta de calorii"},
    # costs
    "proactive_max_per_day": {"type": "int", "min": 0, "max": 50, "group": "Costuri", "label": "Mesaje proactive cu AI pe zi"},
    "voice_daily_cost_limit_usd": {"type": "float", "min": 0, "max": 10, "step": 0.1, "group": "Costuri", "label": "Limită voce live ($/zi)"},
    "tts_daily_cost_limit_usd": {"type": "float", "min": 0, "max": 10, "step": 0.1, "group": "Costuri", "label": "Limită TTS ($/zi)"},
    # identity
    "assistant_name": {"type": "str", "group": "General", "label": "Numele asistentului"},
}


def _defaults() -> dict[str, Any]:
    s = get_settings()
    return {
        "postpone_tokens_per_day": s.postpone_tokens_per_day, "emergency_switches_per_month": s.emergency_switches_per_month,
        "escalation_minutes": s.escalation_minutes, "ladder_voice": True, "ladder_led": True, "tone": "auto",
        "referee_enabled": False, "ritual_morning": True, "ritual_evening": True, "ritual_weekly": True,
        "ritual_money": True, "meals_enabled": False, "meals_importance": "2", "kcal_target": s.kcal_target,
        "proactive_max_per_day": s.proactive_max_per_day, "voice_daily_cost_limit_usd": s.voice_daily_cost_limit_usd,
        "tts_daily_cost_limit_usd": s.tts_daily_cost_limit_usd, "assistant_name": s.assistant_name,
    }


def all_prefs() -> dict[str, Any]:
    return {**_defaults(), **(get_db().kv_get("prefs", {}) or {})}


def get(key: str) -> Any:
    return all_prefs()[key]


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
    return str(value).strip()[:40]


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
