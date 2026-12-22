"""The desk bridge: one JSON line per message both ways between the ESP32 panel and the core.

panel → core : POST /api/desk/input (buttons, encoder, taps, sleep, presence, slider); when the answer carries
               "volume" the slider is on Kairo's own volume and this process sets it on the Pi
core  → panel: every `desk` bus event, plus the clock every 10 s

Run on the Pi:  python -m app.desk          (systemd: deploy/kairo-desk.service)
Without a panel: python -m app.desk --sim   (type JSON lines as if you were the panel)"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import shutil
import subprocess
import sys
import threading

import httpx

from app.core import clock
from app.core.config import get_settings
from app.voice.core_client import listen_events

log = logging.getLogger("kairo.desk")
ESPRESSIF_VID = 0x303A
DAYS = ("luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică")
MONTHS = ("ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "nov", "dec")
REFRESH_ON = ("plan", "tool", "focus", "desk_timer")


def clock_msg() -> dict:
    n = clock.now()
    return {"t": "clock", "hm": n.strftime("%H:%M"), "date": f"{DAYS[n.weekday()]}, {n.day} {MONTHS[n.month - 1]}"}


def set_volume(v: float) -> None:
    """The slider: the Pi's output volume (PipeWire on Bookworm, ALSA otherwise)."""
    v = max(0.0, min(1.0, v))
    if shutil.which("wpctl"):
        cmd = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{v:.2f}"]
    elif shutil.which("amixer"):
        cmd = ["amixer", "-q", "sset", "Master", f"{round(v * 100)}%"]
    else:
        return
    subprocess.run(cmd, check=False, timeout=3)


def find_port() -> str | None:
    want = get_settings().desk_serial
    if want and want != "auto":
        return want
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    for p in ports:
        if p.vid == ESPRESSIF_VID:
            return p.device
    for p in ports:   # the board's UART port (CH343 / CP210x) also works
        if p.vid in (0x1A86, 0x10C4):
            return p.device
    return None


class Bridge:
    def __init__(self, core: httpx.AsyncClient, write) -> None:
        self.core = core
        self.write = write          # callable(dict) → sends one line to the panel
        self._refresh: asyncio.Task | None = None

    async def from_panel(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "hello":
            log.info("panel %s online", msg.get("fw"))
            self.write(clock_msg())
        try:
            r = await self.core.post("/api/desk/input", json=msg)
            r.raise_for_status()
            vol = (r.json() or {}).get("volume")
            if vol is not None:     # the slider is on Kairo's own volume on this screen
                await asyncio.to_thread(set_volume, float(vol))
        except Exception as e:  # noqa: BLE001
            log.warning("core: %s", e)
            if t == "slider":       # Kairo is down: the slider still sets the Pi's volume
                await asyncio.to_thread(set_volume, float(msg.get("v", 0)))
            else:
                self.write({"t": "toast", "text": "Kairo nu răspunde."})

    async def from_core(self, evt: dict) -> None:
        typ = evt.get("type")
        if typ == "desk" and isinstance(evt.get("data"), dict):
            self.write(evt["data"])
        elif typ in REFRESH_ON:
            self.refresh_soon()

    def refresh_soon(self) -> None:
        """Plans changed somewhere (phone, Telegram, voice): redraw the menu and 'next' in a moment."""
        if self._refresh and not self._refresh.done():
            return

        async def later() -> None:
            await asyncio.sleep(1.0)
            try:
                await self.core.post("/api/desk/input", json={"t": "refresh"})
            except Exception:  # noqa: BLE001
                pass
        self._refresh = asyncio.create_task(later())

    async def clock_loop(self) -> None:
        n = 0
        while True:
            self.write(clock_msg())
            if n % 6 == 5:          # once a minute: "next" carries minutes-until for the round screen
                self.refresh_soon()
            n += 1
            await asyncio.sleep(10)


class SerialLink:
    """pyserial in a thread; lines go to the asyncio loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, inbox: asyncio.Queue) -> None:
        self.loop, self.inbox = loop, inbox
        self.ser = None
        self.lock = threading.Lock()

    def write(self, msg: dict) -> None:
        line = (json.dumps(msg, ensure_ascii=False) + "\n").encode()
        with self.lock:
            if self.ser is None:
                return
            try:
                self.ser.write(line)
            except Exception as e:  # noqa: BLE001
                log.warning("serial write: %s", e)

    def run(self) -> None:
        import time

        import serial
        while True:
            port = find_port()
            if not port:
                time.sleep(3)
                continue
            try:
                with serial.Serial(port, 115200, timeout=1) as ser:
                    with self.lock:
                        self.ser = ser
                    log.info("panel on %s", port)
                    self.write({"t": "hi"})
                    buf = b""
                    while True:
                        chunk = ser.readline()
                        if not chunk:
                            continue
                        buf += chunk
                        if not buf.endswith(b"\n"):
                            continue
                        line, buf = buf.strip(), b""
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            log.debug("panel: %s", line[:200])
                            continue
                        self.loop.call_soon_threadsafe(self.inbox.put_nowait, msg)
            except Exception as e:  # noqa: BLE001 – unplugged, reflashed…
                log.warning("panel %s: %s", port, e)
            with self.lock:
                self.ser = None
            time.sleep(2)


async def amain(sim: bool) -> None:
    s = get_settings()
    core = httpx.AsyncClient(base_url=s.core_url, headers={"x-core-token": s.core_token}, timeout=30)
    inbox: asyncio.Queue = asyncio.Queue()
    if sim:
        def write(msg: dict) -> None:
            print("→ panel", json.dumps(msg, ensure_ascii=False), flush=True)

        def read_stdin() -> None:
            for line in sys.stdin:
                try:
                    asyncio.run_coroutine_threadsafe(inbox.put(json.loads(line)), loop)
                except ValueError:
                    print("JSON, de ex. {\"t\":\"btn\",\"id\":2,\"ev\":\"short\"}", flush=True)
        loop = asyncio.get_running_loop()
        threading.Thread(target=read_stdin, daemon=True).start()
    else:
        link = SerialLink(asyncio.get_running_loop(), inbox)
        threading.Thread(target=link.run, daemon=True).start()
        write = link.write
    bridge = Bridge(core, write)
    tasks = [asyncio.create_task(listen_events(bridge.from_core, "desk")), asyncio.create_task(bridge.clock_loop())]
    try:
        while True:
            await bridge.from_panel(await inbox.get())
    finally:
        for t in tasks:
            t.cancel()


def main() -> None:
    ap = argparse.ArgumentParser(description="Kairo desk bridge")
    ap.add_argument("--sim", action="store_true", help="fără panou: scrii liniile JSON de la tastatură")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(amain(a.sim))
