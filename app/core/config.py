"""All settings come from the environment / .env. Empty hardware URLs => simulators."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


def code_version() -> str:
    """The git commit in the folder right now (empty outside a checkout). Read from files: no git process needed."""
    try:
        git = ROOT / ".git"
        head = (git / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head[:12]
        ref = head[5:]
        if (git / ref).exists():
            return (git / ref).read_text().strip()[:12]
        for line in (git / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line[:12]
    except OSError:
        pass
    return ""


VERSION = code_version()  # what this process runs, even if the folder moves on


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=os.environ.get("KAIRO_ENV_FILE", ROOT / ".env"), env_file_encoding="utf-8", extra="ignore",
                                      env_ignore_empty=True)

    # identity
    assistant_name: str = "Kairo"
    owner_name: str = "Sergiu"
    timezone: str = "Europe/Bucharest"
    city: str = "Târgu Mureș"
    latitude: float = 46.5425
    longitude: float = 24.5575

    # storage
    data_dir: Path = ROOT / "data"
    vault_path: Path | None = None  # Obsidian vault root; default data/vault
    backup_dir: str = ""  # extra place for the nightly backup (USB stick, synced folder); default data/backups

    # web / security
    host: str = "0.0.0.0"
    port: int = 8420
    web_pin: str = "0000"
    journal_pin: str = "0000"
    secret_key: str = "change-me"
    core_token: str = "dev-core-token"  # shared by telegram / voice processes
    core_url: str = "http://127.0.0.1:8420"
    kiosk_token: str = ""          # the desk's HDMI screen logs in with it (deploy/kiosk.sh)
    desk_serial: str = "auto"      # ESP32 panel port, or auto

    # brain
    claude_code_oauth_token: str = ""
    anthropic_api_key: str = ""
    brain_model: str = ""  # empty = Claude Code default for the plan
    brain_enabled: bool = True
    proactive_max_per_day: int = 12
    claude_plan: str = "pro"

    # telegram
    telegram_bot_token: str = ""
    telegram_owner_id: int = 0
    referee_chat_id: int = 0  # optional human referee (friend) who gets the weekly report

    # hardware / integrations (empty => simulator)
    wled_url: str = ""  # one or more, comma separated: http://192.168.1.50,http://192.168.1.51
    ha_url: str = ""
    ha_token: str = ""
    ha_speaker_entity: str = "media_player.sergiu_speaker"
    ha_ac_entity: str = "climate.ac"
    ha_presence_entity: str = "binary_sensor.desk_presence"
    music_backend: str = "auto"  # auto | music_assistant | google_assistant | sim
    gtfs_path: str = ""  # path or URL of Târgu Mureș GTFS zip

    # voice
    voice_enabled: bool = False
    voice_realtime: str = "gemini"  # gemini | openai | none (fallback pipeline)
    gemini_api_key: str = ""
    gemini_live_model: str = "gemini-live-1"  # stable; also: gemini-4-live, gemini-3.8-live
    openai_api_key: str = ""
    tts_provider: str = "azure"  # azure | openai | sim
    tts_api_key: str = ""
    tts_region: str = "westeurope"
    wake_word_model: str = ""  # path to openWakeWord .onnx trained on the name
    voice_daily_cost_limit_usd: float = 0.50
    tts_daily_cost_limit_usd: float = 0.20

    # money
    eur_ron_fallback: float = 4.97
    savings_goal_eur: int = 30000
    savings_goal_date: str = "2027-12-31"

    # commitments
    postpone_tokens_per_day: int = 2
    emergency_switches_per_month: int = 2
    escalation_minutes: str = "0,10,20,30,45"  # telegram, voice, led, repeat, missed

    # meals
    kcal_target: int = 3200

    # dev mode
    dev_mode_enabled: bool = True
    dev_service_name: str = "kairo-core"
    dev_repo: str = ""  # default: this checkout
    health_url: str = "http://127.0.0.1:8420/api/health"

    # project hub (new projects built by Claude Code on the Pi)
    projects_enabled: bool = False
    projects_dir: str = ""  # default: ../kairo-projects next to this repo
    project_timeout_min: int = 60

    @property
    def db_path(self) -> Path:
        return self.data_dir / "kairo.db"

    # names from the old Chronos .env, accepted so it can be pasted as is
    telegram_chat_id: int = 0
    wled_ip_main: str = ""
    wled_ip_floor: str = ""

    @model_validator(mode="after")
    def _legacy_names(self):
        if not self.telegram_owner_id and self.telegram_chat_id:
            self.telegram_owner_id = self.telegram_chat_id
        if not self.wled_url:
            ips = [ip for ip in (self.wled_ip_main, self.wled_ip_floor) if ip]
            self.wled_url = ",".join(ip if ip.startswith("http") else f"http://{ip}" for ip in ips)
        if self.ha_url:  # old app stored the full service URL
            self.ha_url = re.sub(r"/api(/.*)?$", "", self.ha_url.rstrip("/"))
        return self

    @property
    def vault(self) -> Path:
        return self.vault_path or (self.data_dir / "vault")

    @property
    def photos_dir(self) -> Path:
        return self.data_dir / "photos"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings(**overrides) -> Settings:
    """Used by tests: rebuild settings with overrides."""
    get_settings.cache_clear()
    s = get_settings()
    for k, v in overrides.items():
        setattr(s, k, v)
    return s
