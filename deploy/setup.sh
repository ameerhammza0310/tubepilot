#!/usr/bin/env bash
# TubePilot server installer for a fresh Ubuntu server (made for Oracle Cloud "Always Free" Ampere A1).
#
# Run it once from the copy of the repository you cloned:
#     sudo bash ~/tubepilot/deploy/setup.sh
#
# It is safe to run again: it updates what is already there.
# Optional answers can be given up front:  DOMAIN=me.duckdns.org DUCKDNS_TOKEN=xxxx sudo -E bash setup.sh
set -euo pipefail

APP_USER=tubepilot
BASE=/opt/tubepilot
APP=$BASE/app
VENV=$BASE/venv
DATA=/var/lib/tubepilot
PORT=8000

say()  { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!!  %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mxx  %s\033[0m\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "Run with sudo:  sudo bash $0"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[[ -f "$SRC/tubepilot/__init__.py" ]] || die "Run this script from inside the tubepilot folder you cloned."
INVOKER="${SUDO_USER:-root}"
INVOKER_HOME="$(getent passwd "$INVOKER" | cut -d: -f6)"
. /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || warn "This script is written for Ubuntu; you have ${PRETTY_NAME:-unknown}. Continuing anyway."

# ------------------------------------------------------------------ questions
if [[ -z "${DOMAIN:-}" ]]; then
  echo
  echo "Your free web address from duckdns.org, for example:  ameer-studio.duckdns.org"
  echo "(Leave empty to use the server's IP address without HTTPS for now.)"
  read -rp "Address: " DOMAIN
fi
DOMAIN="$(echo "${DOMAIN:-}" | tr '[:upper:]' '[:lower:]' | sed -E 's#^https?://##; s#/.*$##')"
if [[ "$DOMAIN" == *.duckdns.org && -z "${DUCKDNS_TOKEN:-}" ]]; then
  echo
  echo "Your DuckDNS token (shown at the top of duckdns.org after you log in). It keeps the address"
  echo "pointing at this server. The characters will not show while you paste."
  read -rsp "Token (or press Enter to skip): " DUCKDNS_TOKEN; echo
fi

# ------------------------------------------------------------------ system packages
# A fresh Ubuntu server installs its own updates in the background for a while after it starts.
# Wait for that instead of failing with "Could not get lock".
apt_wait() {
  local waited=0
  while fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/lib/apt/lists/lock >/dev/null 2>&1; do
    [[ $waited -eq 0 ]] && echo "Ubuntu is installing its own updates first; waiting for it to finish (can take a few minutes)..."
    sleep 5; waited=$((waited + 5))
    [[ $waited -lt 1800 ]] || die "Ubuntu's updater is still busy after 30 minutes. Restart the server (sudo reboot) and run this again."
  done
}
apt() { apt_wait; apt-get -o DPkg::Lock::Timeout=600 "$@"; }

say "Installing system packages (FFmpeg, voices, Python, web server)"
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=a  # restart services without asking
apt update -q
apt install -y -q ffmpeg espeak-ng python3-venv python3-pip git curl ca-certificates gnupg \
  debian-keyring debian-archive-keyring apt-transport-https iptables-persistent netfilter-persistent fonts-dejavu-core
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt update -q
  apt install -y -q caddy
fi

# A little swap helps small servers survive long renders.
MEM_GB=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
if [[ $MEM_GB -lt 6 && ! -f /swapfile ]]; then
  say "Adding 4 GB swap (this server has ${MEM_GB} GB RAM)"
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# ------------------------------------------------------------------ app user + code
say "Setting up the TubePilot app"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$BASE" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$BASE/.ssh" "$DATA"

# Deploy key (read-only GitHub access) so the server can fetch updates from your private repository.
KEY_SRC="$INVOKER_HOME/.ssh/tubepilot_deploy"
if [[ -f "$KEY_SRC" ]]; then
  install -m 600 "$KEY_SRC" "$BASE/.ssh/deploy_key"
fi
SSH_CMD="ssh -i $BASE/.ssh/deploy_key -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$BASE/.ssh/known_hosts"

# Copy (not clone) the folder: git refuses, as root, to read a repository another user owns.
if [[ ! -d "$APP/.git" ]]; then
  cp -a "$SRC" "$APP"
  rm -rf "$APP/data"
fi
chown -R "$APP_USER:$APP_USER" "$BASE" "$DATA"
sudo -u "$APP_USER" git -C "$APP" config core.sshCommand "$SSH_CMD"
[[ -f "$BASE/.ssh/deploy_key" ]] || warn "No deploy key found at $KEY_SRC: daily updates from GitHub will not work until you add one (see the guide)."
chmod 700 "$BASE/.ssh" "$DATA"

say "Installing Python packages (a few minutes)"
[[ -d "$VENV" ]] || sudo -u "$APP_USER" python3 -m venv "$VENV"
sudo -u "$APP_USER" "$VENV/bin/pip" install -q --upgrade pip
sudo -u "$APP_USER" "$VENV/bin/pip" install -q -r "$APP/requirements.txt"
# Exact caption timing for your own voice-overs (optional; skipped if it cannot install).
sudo -u "$APP_USER" "$VENV/bin/pip" install -q faster-whisper || warn "faster-whisper did not install; your-voice captions will use estimated timing."

# Move data from a test run in the cloned folder, if there is any and the server has none yet.
if [[ -d "$SRC/data/accounts" && ! -d "$DATA/accounts" ]]; then
  cp -a "$SRC/data/." "$DATA/" && chown -R "$APP_USER:$APP_USER" "$DATA"
fi

# Short command for maintenance, e.g.  sudo tubepilot password   /   sudo tubepilot accounts
cat > /usr/local/bin/tubepilot <<EOF
#!/bin/sh
[ "\$(id -u)" -eq 0 ] || { echo "Use: sudo tubepilot \$*"; exit 1; }
cd $APP && exec sudo -u $APP_USER env TUBEPILOT_DATA_DIR=$DATA $VENV/bin/python -m tubepilot "\$@"
EOF
chmod 755 /usr/local/bin/tubepilot

say "Installing motion graphics (HyperFrames)"
bash "$APP/deploy/motion.sh" || warn "Motion graphics did not install; videos will use the simpler built-in graphics. Try again later: sudo bash $APP/deploy/motion.sh"

# ------------------------------------------------------------------ service
say "Starting TubePilot as a background service"
cat > /etc/systemd/system/tubepilot.service <<EOF
[Unit]
Description=TubePilot dashboard and video renderer
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
Group=$APP_USER
WorkingDirectory=$APP
Environment=TUBEPILOT_DATA_DIR=$DATA
Environment=PYTHONUNBUFFERED=1
ExecStart=$VENV/bin/python -m tubepilot serve --host 127.0.0.1 --port $PORT
Restart=always
RestartSec=5
Nice=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=$BASE $DATA

[Install]
WantedBy=multi-user.target
EOF

# Daily update from GitHub (04:00 server time). Restarting mid-render is safe: the video resumes.
cat > /etc/systemd/system/tubepilot-update.service <<EOF
[Unit]
Description=Update TubePilot from GitHub

[Service]
Type=oneshot
ExecStart=/bin/bash $APP/deploy/update.sh
EOF
cat > /etc/systemd/system/tubepilot-update.timer <<EOF
[Unit]
Description=Daily TubePilot update

[Timer]
OnCalendar=*-*-* 04:00:00
RandomizedDelaySec=20m
Persistent=true

[Install]
WantedBy=timers.target
EOF

# ------------------------------------------------------------------ web address + HTTPS
say "Configuring the web address"
if [[ -n "$DOMAIN" ]]; then
  SITE="$DOMAIN"
else
  SITE=":80"
  warn "No address given: the dashboard will be on http://<server-ip> without HTTPS. Run this script again later with an address."
fi
cat > /etc/caddy/Caddyfile <<EOF
# Managed by TubePilot setup.sh
$SITE {
	encode gzip
	request_body {
		max_size 100MB
	}
	reverse_proxy 127.0.0.1:$PORT
}
EOF

if [[ "$DOMAIN" == *.duckdns.org && -n "${DUCKDNS_TOKEN:-}" ]]; then
  SUB="${DOMAIN%.duckdns.org}"
  install -m 700 -d /etc/tubepilot
  printf 'SUB=%q\nTOKEN=%q\n' "$SUB" "$DUCKDNS_TOKEN" > /etc/tubepilot/duckdns.env
  chmod 600 /etc/tubepilot/duckdns.env
  cat > /etc/systemd/system/duckdns.service <<'EOF'
[Unit]
Description=Keep the DuckDNS address pointing at this server

[Service]
Type=oneshot
EnvironmentFile=/etc/tubepilot/duckdns.env
ExecStart=/bin/sh -c 'curl -fsS "https://www.duckdns.org/update?domains=$SUB&token=$TOKEN&ip=" -o /var/log/duckdns.log'
EOF
  cat > /etc/systemd/system/duckdns.timer <<'EOF'
[Unit]
Description=Update DuckDNS every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl start duckdns.service || true
  systemctl enable --now duckdns.timer
  [[ "$(cat /var/log/duckdns.log 2>/dev/null)" == "OK" ]] && echo "DuckDNS updated." || warn "DuckDNS did not answer OK. Check the token and the address."
fi

# Oracle's Ubuntu images block incoming web traffic in the server's own firewall; open 80 and 443.
say "Opening ports 80 and 443 in the server firewall"
for p in 80 443; do
  iptables -C INPUT -p tcp --dport "$p" -m conntrack --ctstate NEW -j ACCEPT 2>/dev/null \
    || iptables -I INPUT 1 -p tcp --dport "$p" -m conntrack --ctstate NEW -j ACCEPT
done
netfilter-persistent save >/dev/null 2>&1 || true

systemctl daemon-reload
systemctl enable --now tubepilot.service
systemctl enable --now tubepilot-update.timer
systemctl enable caddy >/dev/null 2>&1 || true
systemctl restart caddy

# ------------------------------------------------------------------ checks
say "Checking"
sleep 4
systemctl is-active --quiet tubepilot && echo "TubePilot service: running" || { warn "TubePilot did not start:"; journalctl -u tubepilot -n 30 --no-pager; }
curl -fsS "http://127.0.0.1:$PORT/api/auth" >/dev/null && echo "Dashboard answers locally: yes" || warn "Dashboard does not answer on port $PORT"
PUBLIC_IP="$(curl -fsS https://api.ipify.org 2>/dev/null || echo unknown)"
if [[ -n "$DOMAIN" ]]; then
  RESOLVED="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1{print $1}')"
  [[ "$RESOLVED" == "$PUBLIC_IP" ]] && echo "Address $DOMAIN points at this server ($PUBLIC_IP): yes" \
    || warn "$DOMAIN points at '${RESOLVED:-nothing}', but this server is $PUBLIC_IP. Fix it on duckdns.org; HTTPS starts working a few minutes after."
fi

echo
echo "----------------------------------------------------------------------"
if [[ -n "$DOMAIN" ]]; then
  echo " Open:  https://$DOMAIN"
else
  echo " Open:  http://$PUBLIC_IP"
fi
echo " First visit: create your password straight away."
echo " If the page does not open, check the Oracle 'Security List' allows ports 80 and 443 (see the guide)."
echo " Logs:  sudo journalctl -u tubepilot -f      Update now:  sudo bash $APP/deploy/update.sh"
echo " Forgot password:  sudo tubepilot password"
echo "----------------------------------------------------------------------"
