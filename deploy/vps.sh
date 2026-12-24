#!/usr/bin/env bash
# Run as the user owning the demo bot and its systemd user manager.
set -euo pipefail
stage=${1:?expected extracted release directory}
dest="$HOME/poopec_prequel"
mkdir -p "$dest"
exec 9>"$dest/.deployment.lock"
flock 9
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
unit=poopec_prequel.service
test -s "$dest/bybitdemoapi.env" || { echo "Create $dest/bybitdemoapi.env with demo credentials first." >&2; exit 1; }
systemctl --user show-environment >/dev/null
# Prepare the new version and verify dependencies before interrupting a running bot.
# The shared venv path is stable because uv console scripts use absolute paths.
if command -v uv >/dev/null; then
    uv_bin=$(command -v uv)
else
    uv_bin="$HOME/.local/bin/uv"
fi
if [[ -x "$uv_bin" ]]; then
    "$uv_bin" run --project "$stage" --locked --directory "$stage" python -m pytest -q
fi
if systemctl --user is-active --quiet "$unit"; then
    systemctl --user stop "$unit"
fi
# Copy tracked application files only. Preserve the journal, input archive,
# credentials, local strategy settings, and existing virtual environment.
(cd "$stage" && tar --exclude='./.venv' --exclude='./.pytest_cache' --exclude='__pycache__' --exclude='./config.json' -cf - .) | tar -xf - -C "$dest"
if [[ ! -e "$dest/config.json" ]]; then
    cp "$stage/config.json" "$dest/config.json"
fi
"$dest/install.sh"
systemctl --user is-active "$unit"
