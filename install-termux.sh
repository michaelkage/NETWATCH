#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

if [[ -z "${PREFIX:-}" || "$PREFIX" != *"/com.termux/"* ]]; then
  echo "This installer must be run inside Termux." >&2
  exit 1
fi

echo "== NETWATCH Termux installer =="
pkg update -y
pkg install -y python git

echo "Installing NETWATCH Terminal (Android-compatible dependencies)…"
python -m pip install --user --upgrade \
  "git+https://github.com/michaelkage/NETWATCH.git@main#egg=netwatch-monitor[terminal]"

mkdir -p "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PREFIX/bin:$PATH"
PROFILE="$HOME/.bashrc"
if ! grep -Fq '$HOME/.local/bin' "$PROFILE" 2>/dev/null; then
  printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$PROFILE"
fi

if ! command -v netwatch-tui >/dev/null 2>&1; then
  echo "Installation finished, but netwatch-tui is not on PATH yet." >&2
  echo "Run: export PATH=\"\$HOME/.local/bin:\$PATH\"" >&2
  exit 1
fi

echo
echo "NETWATCH Terminal is installed."
echo "Start it with: netwatch-tui"
echo "Example:       netwatch-tui --target 1.1.1.1 --target google.com"
echo
echo "Note: ICMP availability depends on Android kernel and Termux permissions."
echo "TCP is the default probe and does not require raw-socket privileges."
