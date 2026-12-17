#!/usr/bin/env sh
set -eu
if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi
echo "Installing NETWATCH Desktop…"
uv tool install --upgrade --force --with "PySide6>=6.7" --from "git+https://github.com/michaelkage/NETWATCH.git@main" netwatch-monitor
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
echo "Installed. Launch with: netwatch"
