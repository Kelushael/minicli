#!/usr/bin/env bash
set -e
echo "  minicli installer"
if [ -n "$TERMUX_VERSION" ] || [ -d "/data/data/com.termux" ]; then
  pkg install -y python curl
else
  command -v python3 >/dev/null || (command -v apt && sudo apt-get install -y python3 curl)
fi
pip install requests 2>/dev/null || pip3 install requests 2>/dev/null || true
curl -sSL https://raw.githubusercontent.com/hitlergoyim/minicli/main/orun.py -o ~/orun.py
chmod +x ~/orun.py
RC=~/.bashrc
if ! grep -q "minicli" "$RC" 2>/dev/null; then
cat >> "$RC" << 'HOOK'
# minicli
ollama() {
  local s="list pull push rm cp show ps serve create version help"
  if [[ -z "$1" || "$1" == "run" || ! " $s " =~ " $1 " ]]; then
    [[ "$1" == "run" ]] && shift
    python3 ~/orun.py "$@"
  else
    command ollama "$@"
  fi
}
export -f ollama
HOOK
fi
echo "done. source ~/.bashrc then: ollama pull cogito && ollama cogito"
