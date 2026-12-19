#!/usr/bin/env bash
# Kairo – instalare pe Raspberry Pi (Raspberry Pi OS Bookworm, 64-bit).
# Rulează din folderul repo-ului:  bash deploy/install_pi.sh
# Opțiuni: --voice (instalează și vocea), --desk (terminalul de pe birou: panoul ESP32 + ecranul HDMI), --no-web-build
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="${SUDO_USER:-$USER}"
VOICE=0; WEB=1; DESK=0
for a in "$@"; do case "$a" in --voice) VOICE=1;; --desk) DESK=1;; --no-web-build) WEB=0;; esac; done
cd "$DIR"

echo "→ pachete de sistem"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-dev git sqlite3 curl
if [ "$VOICE" = 1 ]; then sudo apt-get install -y -qq libportaudio2 portaudio19-dev; fi

echo "→ Python venv"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
EXTRAS="dev"; [ "$VOICE" = 1 ] && EXTRAS="$EXTRAS,voice"; [ "$DESK" = 1 ] && EXTRAS="$EXTRAS,desk"
.venv/bin/pip install -q -e ".[$EXTRAS]"

if ! command -v claude >/dev/null; then
  echo "→ Claude Code (creierul folosește abonamentul prin el)"
  if ! command -v npm >/dev/null; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y -qq nodejs
  fi
  sudo npm install -g @anthropic-ai/claude-code
fi

if [ "$WEB" = 1 ]; then
  echo "→ site (build)"
  (cd web && npm ci --silent && npm run build --silent)
fi

echo "→ .env"
if [ ! -f .env ]; then
  cp .env.example .env
  rnd() { python3 -c "import secrets;print(secrets.token_urlsafe($1))"; }
  pin() { python3 -c "import secrets;print(''.join(secrets.choice('0123456789') for _ in range(6)))"; }
  WEB_PIN=$(pin); JOURNAL_PIN=$(pin)
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(rnd 32)|; s|^CORE_TOKEN=.*|CORE_TOKEN=$(rnd 24)|; s|^WEB_PIN=.*|WEB_PIN=$WEB_PIN|; s|^JOURNAL_PIN=.*|JOURNAL_PIN=$JOURNAL_PIN|" .env
  echo "   PIN site: $WEB_PIN   PIN jurnal: $JOURNAL_PIN   (le poți schimba în .env)"
fi
chmod 600 .env
mkdir -p data && chmod 700 data

echo "→ servicii systemd"
for s in kairo-core kairo-telegram kairo-voice kairo-desk; do
  sed "s|__DIR__|$DIR|g; s|__USER__|$USER_NAME|g; s|__UID__|$(id -u "$USER_NAME")|g" "deploy/$s.service" | sudo tee "/etc/systemd/system/$s.service" >/dev/null
done
# Kairo may restart itself; the desk's Sistem menu may also reboot or power off the Pi (with a second-press confirm)
printf '%s\n' "$USER_NAME ALL=(root) NOPASSWD: /usr/bin/systemctl restart kairo-core, /usr/bin/systemctl restart kairo-desk, /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff" \
  | sudo tee /etc/sudoers.d/kairo >/dev/null
sudo chmod 440 /etc/sudoers.d/kairo
sudo systemctl daemon-reload
sudo systemctl enable --now kairo-core
grep -qE '^TELEGRAM_BOT_TOKEN=[^#[:space:]]' .env && sudo systemctl enable --now kairo-telegram || echo "   (Telegram pornește după ce pui TELEGRAM_BOT_TOKEN în .env: sudo systemctl enable --now kairo-telegram)"
[ "$VOICE" = 1 ] && grep -q '^VOICE_ENABLED=true' .env && sudo systemctl enable --now kairo-voice || true

echo
echo "Gata. Site: http://$(hostname -I | awk '{print $1}'):8420"
echo "Pașii următori sunt în docs/HANDOFF.md (tokenul Claude, Telegram, migrarea datelor)."
if [ "$DESK" = 1 ]; then
  sudo usermod -aG dialout "$USER_NAME"
  sudo systemctl enable --now kairo-desk
  bash deploy/kiosk.sh
fi
