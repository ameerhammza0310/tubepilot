#!/usr/bin/env bash
# Install the motion-graphics renderer (HyperFrames: Node.js + headless Chrome).
# Called by setup.sh and update.sh; safe to run again. If it fails, videos still render
# with the simpler built-in graphics.
#     sudo bash /opt/tubepilot/app/deploy/motion.sh
set -euo pipefail
trap 'echo "motion.sh stopped at line $LINENO: $BASH_COMMAND" >&2' ERR
APP=/opt/tubepilot/app
VENV=/opt/tubepilot/venv
U=tubepilot
[[ $EUID -eq 0 ]] || { echo "Run with sudo"; exit 1; }
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
apt() { apt-get -o DPkg::Lock::Timeout=600 "$@"; }

# 1. Node.js 22 (HyperFrames needs 22.19 or newer)
node_ok() {
  command -v node >/dev/null || return 1
  local v; v="$(node --version | tr -d v)"
  local major="${v%%.*}" rest="${v#*.}"; local minor="${rest%%.*}"
  (( major > 22 || (major == 22 && minor >= 19) ))
}
if ! node_ok; then
  echo "== Installing Node.js 22"
  install -d -m 755 /etc/apt/keyrings
  curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/nodesource.gpg
  echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_22.x nodistro main" > /etc/apt/sources.list.d/nodesource.list
  apt update -q
  apt install -y -q nodejs
fi
node_ok || { echo "Node.js 22.19+ could not be installed"; exit 1; }

# 2. Libraries headless Chrome needs (names differ slightly between Ubuntu versions)
for pkg in libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 libxkbcommon0 libxcomposite1 \
           libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2t64 libpango-1.0-0 libcairo2 libxshmfence1 fonts-liberation; do
  dpkg -s "$pkg" >/dev/null 2>&1 || dpkg -s "${pkg%t64}" >/dev/null 2>&1 \
    || apt install -y -q "$pkg" >/dev/null 2>&1 || apt install -y -q "${pkg%t64}" >/dev/null 2>&1 || echo "   (could not install $pkg)"
done

# 3. HyperFrames itself (exact versions from motion/package-lock.json) and its Chrome
export HYPERFRAMES_NO_TELEMETRY=1 HYPERFRAMES_NO_UPDATE_CHECK=1 DO_NOT_TRACK=1
STAMP="$APP/motion/node_modules/.tubepilot-installed"
WANT="$(sha256sum "$APP/motion/package-lock.json" | cut -c1-16)-$(node --version)"
if [[ "$(cat "$STAMP" 2>/dev/null)" != "$WANT" ]]; then
  echo "== Installing HyperFrames"
  sudo -u $U -H bash -c "cd '$APP/motion' && npm ci --omit=dev --no-audit --no-fund --loglevel=error"
  echo "$WANT" | sudo -u $U tee "$STAMP" >/dev/null
fi
sudo -u $U -H env HYPERFRAMES_NO_TELEMETRY=1 HYPERFRAMES_NO_UPDATE_CHECK=1 DO_NOT_TRACK=1 \
  "$APP/motion/node_modules/.bin/hyperframes" telemetry disable >/dev/null 2>&1 || true
BROWSERS=/opt/tubepilot/browsers
BROWSER_FILE="$APP/motion/.browser-path"
find_shell() { find "$BROWSERS" -type f \( -name chrome-headless-shell -o -name headless_shell \) -perm -u+x 2>/dev/null | head -1 || true; }
case "$(uname -m)" in
  aarch64|arm64)
    # Google does not publish its headless Chrome for ARM Linux, but Playwright does.
    echo "== Getting the rendering browser (ARM64 build)"
    bin="$(find_shell)"
    if [[ -z "$bin" ]]; then
      install -d -m 755 "$BROWSERS"
      PLAYWRIGHT_BROWSERS_PATH="$BROWSERS" PLAYWRIGHT_SKIP_BROWSER_GC=1 \
        npx -y playwright@1.63.0 install --with-deps chromium-headless-shell
      bin="$(find_shell)"
    fi
    [[ -n "$bin" ]] || { echo "Could not install the ARM64 browser"; exit 1; }
    chmod -R a+rX "$BROWSERS"
    echo "$bin" > "$BROWSER_FILE"
    chmod 644 "$BROWSER_FILE"
    echo "   Browser: $bin"
    ;;
  *)
    rm -f "$BROWSER_FILE"
    echo "== Getting the rendering browser"
    sudo -u $U -H env HYPERFRAMES_NO_TELEMETRY=1 HYPERFRAMES_NO_UPDATE_CHECK=1 DO_NOT_TRACK=1 \
      bash -c "cd '$APP/motion' && ./node_modules/.bin/hyperframes browser ensure" | tail -2
    ;;
esac

# 4. Prove it works: render a 2-second test graphic
echo "== Test render"
sudo -u $U -H bash -c "cd '$APP' && TUBEPILOT_DATA_DIR=/var/lib/tubepilot '$VENV/bin/python' -m tubepilot motion-test"
