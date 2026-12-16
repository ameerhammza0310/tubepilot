#!/usr/bin/env bash
# Update TubePilot from GitHub. Runs daily by itself; run it by hand with:
#     sudo bash /opt/tubepilot/app/deploy/update.sh
set -euo pipefail
APP=/opt/tubepilot/app
VENV=/opt/tubepilot/venv
U=tubepilot

[[ $EUID -eq 0 ]] || { echo "Run with sudo"; exit 1; }
cd "$APP"
before="$(sudo -u $U git rev-parse HEAD)"
if ! sudo -u $U git fetch -q origin main; then
  echo "Could not reach GitHub (is the deploy key added to the repository?)."
  exit 1
fi
sudo -u $U git merge -q --ff-only origin/main || { echo "Local changes block the update; nothing changed."; exit 1; }
after="$(sudo -u $U git rev-parse HEAD)"
if [[ "$before" == "$after" ]]; then
  echo "Already up to date ($after)."
  exit 0
fi
sudo -u $U "$VENV/bin/pip" install -q -r requirements.txt
sudo -u $U "$VENV/bin/pip" install -q -U edge-tts  # Microsoft changes the voice service often; newest version keeps working
bash "$APP/deploy/motion.sh" || echo "Motion graphics setup failed; videos use the built-in graphics until it works."
systemctl restart tubepilot
echo "Updated ${before:0:7} -> ${after:0:7} and restarted."
