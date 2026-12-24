"""Install the oscillator demo service in the user's systemd manager."""

import argparse
import os
import subprocess
from pathlib import Path

from poopec_prequel.env import load_env, setting
from poopec_prequel.paper_config import PAPER_BOT_CONFIG_FILE, PaperBotConfig

ROOT = Path(__file__).resolve().parent
UNIT = "poopec_prequel.service"


def install(uv: Path, *, start: bool) -> None:
    PaperBotConfig.load(PAPER_BOT_CONFIG_FILE)
    values = load_env(ROOT / "bybitdemoapi.env")
    setting(values, "BYBIT_API_KEY", values.get("API_KEY"))
    setting(values, "BYBIT_API_SECRET", values.get("SECRET_API_KEY"))
    directory = (
        Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "systemd/user"
    )
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / UNIT
    quoted_uv = str(uv.resolve()).replace("%", "%%").replace('"', '\\"')
    project = str(ROOT).replace("%", "%%")
    path.write_text(f"""[Unit]
Description=poopec_prequel BTC oscillator demo trader
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={project}
Environment=PYTHONUNBUFFERED=1
ExecStart="{quoted_uv}" run --locked python -m poopec_prequel.cli run --resume
Restart=on-failure
RestartSec=15
KillSignal=SIGINT
TimeoutStopSec=30

[Install]
WantedBy=default.target
""")
    subprocess.run(["systemd-analyze", "--user", "verify", str(path)], check=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", UNIT], check=True)
    if start:
        subprocess.run(["systemctl", "--user", "start", UNIT], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uv", required=True, type=Path)
    parser.add_argument("--no-start", action="store_true")
    args = parser.parse_args()
    install(args.uv, start=not args.no_start)
