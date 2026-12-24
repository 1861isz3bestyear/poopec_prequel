#!/usr/bin/env bash
# Runs over SSH as the user owning the VPS checkout and systemd service.
set -euo pipefail
revision=${1:?expected tested commit SHA}
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
cd "$HOME/poopec_prequel"
[[ "$(git rev-parse --show-toplevel)" == "$(pwd -P)" ]]
[[ "$(git branch --show-current)" == main ]]
exec 9>.deployment.lock
flock 9
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
test -s bybitdemoapi.env || { echo 'Create ~/poopec_prequel/bybitdemoapi.env first.' >&2; exit 1; }
systemctl --user show-environment >/dev/null
git fetch origin main
# A queued run must never roll a newer main checkout backwards.
if [[ "$(git rev-parse FETCH_HEAD)" != "$revision" ]]; then
    echo "A newer main revision exists. Skipping this deployment."
    exit 0
fi
git merge-base --is-ancestor HEAD "$revision"
# Only the VPS strategy config may be customized in the tracked tree.
git diff --quiet HEAD -- . ':(exclude)config.json' || { echo 'Commit or stash local code changes first.' >&2; exit 1; }
git pull --ff-only origin "$revision"
[[ "$(git rev-parse HEAD)" == "$revision" ]]
./install.sh --no-start
systemctl --user restart poopec_prequel.service
systemctl --user is-active poopec_prequel.service
