"""Launcher: runs Kairo and keeps it alive across its own code changes.

    python -m app.run

* exit code 75  → Kairo restarts itself after a code change: start it again.
* a crash while a code change is pending (data/dev_pending.json) → roll the repo back to the commit before the
  change, rebuild the site, start again, and leave a note so Kairo tells Sergiu.
* any other exit → stop (Ctrl+C, a real error without a pending change).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

from app.core.config import ROOT, get_settings

RESTART = 75


def main() -> int:
    env = {**os.environ, "KAIRO_LAUNCHER": "1"}
    data = get_settings().data_dir
    data.mkdir(parents=True, exist_ok=True)
    marker = data / "dev_pending.json"
    crashes = 0
    while True:
        started = time.monotonic()
        try:
            code = subprocess.call([sys.executable, "-m", "app.main"], cwd=ROOT, env=env)
        except KeyboardInterrupt:
            return 0
        if code == RESTART:
            print("-> Kairo repornește după o schimbare în cod", flush=True)
            crashes = 0
            continue
        if code != 0 and marker.exists():
            info = json.loads(marker.read_text() or "{}")
            marker.unlink()
            prev = info.get("previous")
            print(f"-> Kairo a căzut după o schimbare; revin la {prev[:8] if prev else '?'}", flush=True)
            if prev:
                subprocess.call(["git", "reset", "--hard", prev], cwd=ROOT)
                npm = shutil.which("npm")
                if npm and (ROOT / "web" / "node_modules").exists():
                    subprocess.call([npm, "run", "build", "--silent"], cwd=ROOT / "web")
            (data / "dev_rolled_back.json").write_text(json.dumps(info))
            continue
        if code != 0 and time.monotonic() - started > 300 and crashes < 3:
            crashes += 1  # it ran fine for a while and then died: try again a few times
            print(f"-> Kairo s-a oprit (cod {code}); îl pornesc din nou", flush=True)
            time.sleep(3)
            continue
        return code


if __name__ == "__main__":
    sys.exit(main())
