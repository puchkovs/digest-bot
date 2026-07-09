#!/usr/bin/env bash
# ---------------------------------------------------------------
# bootstrap.sh — turn a fresh Ubuntu 24.04 VM into a 24/7
# digest-bot host.  Idempotent: safe to re-run.
#
# Usage:
#   scp bootstrap.sh ubuntu@<your-oracle-ip>:~
#   ssh ubuntu@<your-oracle-ip>
#   ./bootstrap.sh
# ---------------------------------------------------------------
set -euo pipefail

APP_DIR="$HOME/digest-bot"
APP_USER="${SUDO_USER:-$USER}"

echo "==> Installing system packages"
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    ca-certificates curl git jq ufw fail2ban unattended-upgrades \
    python3 python3-venv python3-pip

echo "==> Installing Ollama"
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
  sudo systemctl enable --now ollama
fi

echo "==> Pulling LLM + embedding models"
ollama pull qwen2.5:7b
ollama pull nomic-embed-text

echo "==> Cloning repo"
if [ ! -d "$APP_DIR" ]; then
  git clone https://github.com/oxso1teee/digest-bot.git "$APP_DIR"
fi
cd "$APP_DIR"
[ -f .env ] || cp .env.example .env

echo "==> Creating venv and installing deps"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> Configuring systemd service"
sudo tee /etc/systemd/system/digest-bot.service >/dev/null <<'UNIT'
[Unit]
Description=digest-bot (personal AI digest aggregator)
After=network-online.target ollama.service
Wants=network-online.target

[Service]
Type=simple
User=%i
WorkingDirectory=/home/%i/digest-bot
EnvironmentFile=/home/%i/digest-bot/.env
ExecStart=/home/%i/digest-bot/.venv/bin/python -m digest_bot.main
Restart=always
RestartSec=10
StandardOutput=append:/home/%i/digest-bot/logs/app.log
StandardError=append:/home/%i/digest-bot/logs/app.log

[Install]
WantedBy=multi-user.target
UNIT

sudo mkdir -p "$APP_DIR/logs"
sudo chown -R "$APP_USER":"$APP_USER" "$APP_DIR/logs"

sudo systemctl daemon-reload
sudo systemctl enable --now "digest-bot.service"

echo "==> Healthcheck"
sleep 6
curl -fsS http://localhost:8000/health || echo "(healthcheck not ready yet — check: sudo journalctl -u digest-bot -n 50)"

echo "==> Done. Next:"
echo "    1) edit $APP_DIR/.env   (set TELEGRAM_BOT_TOKEN + OWNER_ID)"
echo "    2) sudo systemctl restart digest-bot"
echo "    3) open Telegram, send /start to your bot"