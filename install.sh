#!/usr/bin/env sh
set -eu
if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi
echo "Installing NETWATCH…"
uv tool install --upgrade --force --from "git+https://github.com/michaelkage/NETWATCH.git@feat/cross-platform-foundation" netwatch-monitor
echo "Installed. Launch with: netwatch"
