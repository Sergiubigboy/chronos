"""Snapshot the demo server's API (invented data) into one JSON file for the static demo build."""
import json
import sys

import httpx

c = httpx.Client(base_url=sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8420", timeout=30)
c.post("/api/auth/login", json={"pin": "0000"})
c.post("/api/journal/unlock", json={"pin": "0000"})
urls = ["/api/auth/status", "/api/today", "/api/home", "/api/you", "/api/settings", "/api/chat/history",
        "/api/journal/days", "/api/voice/models", "/api/weather", "/api/finance/transactions?offset=0",
        "/api/lists", "/api/shortcut", "/api/search?q=suport", "/api/recap?period=2026", "/api/recap?period=2026-12", "/api/recap?period=2026-11"]
urls += [f"/api/finance/overview?period={p}" for p in ("week", "month", "year", "all")]
urls += [f"/api/plans?scope={s}" for s in ("today", "week", "open", "history")]
out = {}
for p in c.get("/api/finance/overview").json()["projects"]:
    urls.append(f"/api/finance/project/{p['slug']}")
for u in urls:
    out[u] = c.get(u).json()
for d in out["/api/journal/days"].get("days", []):
    u = f"/api/journal/day/{d['day']}"
    out[u] = c.get(u).json()
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False)
