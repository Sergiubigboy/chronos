"""Snapshot the demo server's API (invented data) into one JSON file for the static demo build."""
import datetime
import json
import sys

import httpx

c = httpx.Client(base_url=sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8420", timeout=30)
c.post("/api/auth/login", json={"pin": "0000"})
c.post("/api/journal/unlock", json={"pin": "0000"})
urls = ["/api/auth/status", "/api/today", "/api/home", "/api/health/overview", "/api/settings", "/api/chat/history",
        "/api/journal/days", "/api/timeline"]
urls += [f"/api/finance/overview?period={p}" for p in ("week", "month", "year", "all")]
urls += [f"/api/commitments?scope={s}" for s in ("today", "week", "open", "history")]
base = datetime.date(2026, 12, 17)
urls += [f"/api/timeline?day={(base + datetime.timedelta(days=d)).isoformat()}" for d in range(-3, 8)]
out = {}
for u in urls:
    out[u] = c.get(u).json()
for d in out["/api/journal/days"].get("days", []):
    u = f"/api/journal/day/{d['day']}"
    out[u] = c.get(u).json()
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False)
