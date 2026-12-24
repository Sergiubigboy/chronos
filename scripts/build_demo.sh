#!/usr/bin/env bash
# Static, server-less demo of the web UI with invented data (for sharing a link).
# Output: web/dist-demo/ (index.html + assets + demo-data.json). Never point this at real data.
set -euo pipefail
cd "$(dirname "$0")/.."
export KAIRO_ENV_FILE=/dev/null DATA_DIR=/tmp/kairo-demo KAIRO_FAKE_NOW=2026-12-17T10:05 BRAIN_ENABLED=false PORT=8431 CORE_URL=http://127.0.0.1:8431
rm -rf "$DATA_DIR"
python scripts/demo.py
python -m app.main >/tmp/kairo-demo-build.log 2>&1 &
PID=$!
trap 'kill $PID' EXIT
sleep 4
(cd web && VITE_DEMO=1 npx vite build --base ./ --outDir dist-demo --emptyOutDir >/dev/null)
python scripts/demo_snapshot.py web/dist-demo/demo-data.json http://127.0.0.1:8431
python - <<'PY'
p = "web/dist-demo/index.html"
s = open(p, encoding="utf-8").read()
meta = ('<meta name="claude:search" content="Demo interactiv al asistentului personal Kairo, cu date inventate. '
        'Ecrane de telefon: ziua cu planuri, bani pe proiecte, jurnal și ce a învățat Kairo despre tine. Ziua apare ca o curbă de lumină, cu planurile pe ea.">')
fonts = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400'
         '&family=Instrument+Sans:wght@400..700&display=swap">')
s = s.replace("</title>", "</title>\n    " + meta + "\n    " + fonts, 1).replace("<title>Kairo</title>", "<title>Kairo – demo</title>")
data = open("web/dist-demo/demo-data.json", encoding="utf-8").read().replace("</", "<\\/")
s = s.replace("</head>", '<script id="demo-data" type="application/json">' + data + "</script>\n  </head>", 1)
open(p, "w", encoding="utf-8").write(s)
PY
rm -f web/dist-demo/sw.js
echo "demo → web/dist-demo"
