"""Bambu Lab printer on the local network: find it (SSDP on UDP 2021) and listen to its reports (MQTT over TLS).

Read only: the one thing ever sent is "pushall", which asks for the full state. Status works while the printer stays
connected to the Bambu cloud; only controlling it would need Developer Mode, which Kairo does not use.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import socket
import ssl
import time
import uuid
from typing import Callable

log = logging.getLogger("kairo.printer")

MQTT_PORT = 8883
SSDP_PORT = 2021
SERIAL = re.compile(r"[0-9A-Z]{10,20}")


def private_ip(host: str) -> bool:
    """The access code is only ever sent to an address inside the house."""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def parse_announcement(data: bytes) -> dict | None:
    """{host, serial, name} from the announcement a printer broadcasts every few seconds."""
    f = {}
    for line in data.decode("utf-8", "replace").splitlines():
        k, sep, v = line.partition(":")
        if sep:
            f[k.strip().lower()] = v.strip()
    host, serial = f.get("location", ""), f.get("usn", "")
    if "bambulab" not in f.get("nt", "") + f.get("st", "") or not private_ip(host) or not SERIAL.fullmatch(serial):
        return None
    return {"host": host, "serial": serial, "name": f.get("devname.bambu.com", "")[:60]}


def _listen(seconds: float, serial: str | None) -> list[dict]:
    found: dict[str, dict] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", SSDP_PORT))
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            s.settimeout(left)
            try:
                p = parse_announcement(s.recv(2048))
            except TimeoutError:
                break
            if p:
                found[p["serial"]] = p
                if p["serial"] == serial:
                    break
    return list(found.values())


async def discover(seconds: float = 12, serial: str | None = None) -> list[dict]:
    """Printers heard on the network. With a serial, returns as soon as that one speaks."""
    try:
        return await asyncio.to_thread(_listen, seconds, serial)
    except OSError as e:
        log.warning("cannot listen for printers: %s", e)
        return []


class BambuPrinter:
    """Keeps the connection open and calls back on the event loop. paho reconnects by itself."""

    def __init__(self, host: str, serial: str, code: str, on_report: Callable[[dict], None],
                 on_link: Callable[[bool, str], None], port: int = MQTT_PORT) -> None:
        self.host, self.serial, self.code, self.port = host, serial, code, port
        self.on_report, self.on_link = on_report, on_link
        self._client = None
        self._refused = False
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self) -> None:
        import paho.mqtt.client as mqtt
        self._loop = asyncio.get_running_loop()
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"kairo-{uuid.uuid4().hex[:12]}", protocol=mqtt.MQTTv311)
        # The printer signs its own certificate with a Bambu root, so there is no public chain to check.
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        c.tls_set_context(ctx)
        c.username_pw_set("bblp", self.code)
        c.reconnect_delay_set(2, 60)
        c.on_connect, c.on_disconnect, c.on_message = self._connected, self._disconnected, self._message
        c.connect_async(self.host, self.port, keepalive=30)
        c.loop_start()
        self._client = c

    async def stop(self) -> None:
        c, self._client = self._client, None
        if c:
            c.disconnect()
            try:
                await asyncio.wait_for(asyncio.to_thread(c.loop_stop), 4)
            except asyncio.TimeoutError:
                log.warning("the printer connection is slow to close")

    # paho calls these from its own thread

    def _post(self, fn: Callable, *args) -> None:
        def run() -> None:
            if self._client is not None:  # nothing arrives after stop()
                fn(*args)
        try:
            self._loop.call_soon_threadsafe(run)
        except RuntimeError:  # the loop is already closed
            pass

    def _connected(self, client, _userdata, _flags, reason, _props) -> None:
        self._refused = reason.is_failure
        if reason.is_failure:
            self._post(self.on_link, False, "code" if reason.value in (134, 135) else "refused")
            return
        client.subscribe(f"device/{self.serial}/report")
        client.publish(f"device/{self.serial}/request", json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}))
        self._post(self.on_link, True, "")

    def _disconnected(self, _client, _userdata, _flags, reason, _props) -> None:
        if not self._refused:  # after a refusal the reason is already known; "lost" would hide it
            self._post(self.on_link, False, "lost")

    def _message(self, _client, _userdata, msg) -> None:
        try:
            data = json.loads(msg.payload)
        except ValueError:
            return
        if isinstance(data, dict) and isinstance(data.get("print"), dict):
            self._post(self.on_report, data["print"])
