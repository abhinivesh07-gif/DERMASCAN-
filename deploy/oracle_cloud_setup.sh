#!/usr/bin/env bash
# ==============================================================================
# DermaScan AI — 1-Command Oracle Cloud Always Free (24 GB RAM) Ubuntu Setup
# Works on Ubuntu 22.04 / 24.04 (ARM64 Ampere A1 & AMD64).
#
# Usage on your Oracle Cloud VM:
#   curl -fsSL https://raw.githubusercontent.com/abhinivesh07-gif/DERMASCAN-/main/deploy/oracle_cloud_setup.sh | bash
# ==============================================================================
set -euo pipefail

REPO_URL="https://github.com/abhinivesh07-gif/DERMASCAN-.git"
APP_DIR="$HOME/DERMASCAN-"

echo "=== [1/5] Installing Docker & Docker Compose ==="
if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y ca-certificates curl gnupg git
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER" || true
fi

echo "=== [2/5] Opening Oracle Ubuntu Firewall Ports (80, 443, 8000) ==="
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT || true
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT || true
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8000 -j ACCEPT || true
if command -v netfilter-persistent >/dev/null 2>&1; then
  sudo netfilter-persistent save || true
fi

echo "=== [3/5] Cloning / Updating DermaScan AI Repository ==="
if [ -d "$APP_DIR/.git" ]; then
  cd "$APP_DIR"
  git pull origin main
else
  git clone "$REPO_URL" "$APP_DIR"
  cd "$APP_DIR"
fi

echo "=== [4/5] Preparing .env Configuration ==="
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo ""
  echo "IMPORTANT: Edit $APP_DIR/.env to add your Neon DATABASE_URL and Gmail SMTP credentials:"
  echo "  nano $APP_DIR/.env"
  echo ""
fi

echo "=== [5/5] Building & Starting DermaScan AI (24 GB RAM Mode) ==="
sudo docker compose up -d --build

PUBLIC_IP="$(curl -fsS https://ifconfig.me || echo '<YOUR_ORACLE_PUBLIC_IP>')"
echo ""
echo "=================================================================="
echo "DermaScan AI is LIVE on Oracle Cloud!"
echo "  Public URL : http://${PUBLIC_IP}"
echo "  API Health : http://${PUBLIC_IP}/api/health"
echo "  Edit .env  : nano ${APP_DIR}/.env && sudo docker compose restart"
echo "=================================================================="
