#!/usr/bin/env bash
# The desk's big HDMI screen: Chromium in kiosk mode on /birou, started with the desktop.
#   bash deploy/kiosk.sh          set it up (once): token in .env, autostart, no screen blanking
#   bash deploy/kiosk.sh run      what the autostart runs: waits for Kairo, then opens the page
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"

token() { grep -E '^KIOSK_TOKEN=[^#[:space:]]' .env | cut -d= -f2- | sed 's/[[:space:]]*#.*//; s/[[:space:]]*$//'; }

if [ "${1:-}" = "run" ]; then
  for _ in $(seq 1 90); do curl -fs http://127.0.0.1:8420/api/health >/dev/null && break; sleep 2; done
  BROWSER=$(command -v chromium || command -v chromium-browser)
  exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --no-first-run --password-store=basic \
    --disable-features=Translate --check-for-update-interval=31536000 \
    "http://127.0.0.1:8420/api/auth/kiosk?t=$(token)"
fi

if [ -z "$(token)" ]; then
  T=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
  if grep -q '^KIOSK_TOKEN=' .env; then sed -i "s|^KIOSK_TOKEN=.*|KIOSK_TOKEN=$T|" .env; else echo "KIOSK_TOKEN=$T" >> .env; fi
  echo "→ KIOSK_TOKEN pus în .env (repornesc kairo-core)"
  sudo systemctl restart kairo-core || true
fi

mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/kairo-kiosk.desktop" <<D
[Desktop Entry]
Type=Application
Name=Kairo birou
Exec=bash $DIR/deploy/kiosk.sh run
X-GNOME-Autostart-enabled=true
D
command -v raspi-config >/dev/null && sudo raspi-config nonint do_blanking 1 || true   # 1 = blanking off
echo "→ Gata. La următoarea pornire, ecranul HDMI deschide singur pagina Birou. Acum: bash deploy/kiosk.sh run &"
