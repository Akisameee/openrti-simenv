#!/usr/bin/env bash
set -euo pipefail

BASHRC_PATH="${OPENRTI_BASHRC_PATH:-$HOME/.bashrc}"
ENV_FILE_PATH="${OPENRTI_ENV_FILE:-$HOME/.openrti_env}"
SOURCE_LINE='[ -f "$HOME/.openrti_env" ] && source "$HOME/.openrti_env"'
PYTHON_VERSION_DIR="$(python3 -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')"

sed -i '/^# >>> openrti-simenv managed block >>>$/,/^# <<< openrti-simenv managed block <<<$/d' "$BASHRC_PATH"
grep -qxF "$SOURCE_LINE" "$BASHRC_PATH" || printf '\n%s\n' "$SOURCE_LINE" >> "$BASHRC_PATH"

cat > "$ENV_FILE_PATH" <<EOF
export OPENRTI_PROFILE="local"
export OPENRTI_ROOT="/usr/local"
PATH="\${PATH#"/home/liusi/liusiming201407-openrti/build/bin:"}"
PATH="\${PATH#"/usr/local/bin:"}"
PATH="\${PATH#"/home/liusi/liusiming201407-openrti/build/bin"}"
PATH="\${PATH#"/usr/local/bin"}"
export PATH="/usr/local/bin\${PATH:+:\$PATH}"
unset PYTHONPATH LD_LIBRARY_PATH LD_PRELOAD
export PYTHONPATH="/usr/local/lib/$PYTHON_VERSION_DIR/site-packages"
export LD_LIBRARY_PATH="/usr/local/lib"
export LD_PRELOAD="/usr/local/lib/libfedtime1516e.so"
EOF

# shellcheck disable=SC1090
source "$ENV_FILE_PATH"
echo "已切到 local，当前终端已生效。"
