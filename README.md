# poopec_prequel

A standalone BTCUSDT oscillator trader for Bybit Demo. The default `config.json` reproduces both screenshots. The project includes its own receipt archive, execution journal, and user service.

## Install on a Linux VPS

Clone the public repository on the VPS:

```sh
git clone https://github.com/1861isz3bestyear/poopec_prequel.git ~/poopec_prequel
cd ~/poopec_prequel
```

From the checkout, create the private environment file and enter the key and secret for your dedicated Bybit Demo account.

```sh
install -m 600 bybitdemoapi.env.example bybitdemoapi.env
${EDITOR:-vi} bybitdemoapi.env
./install.sh
```

The installer bootstraps uv if needed, installs the locked dependencies, verifies the user systemd unit, enables it, and starts the trader with journal recovery. Use `./install.sh --no-start` to install and enable the unit without starting it immediately. The user systemd manager must be available. For unattended operation across logout and reboot, enable lingering for the service user.

```sh
systemctl --user status poopec_prequel
journalctl --user -u poopec_prequel -f
systemctl --user stop poopec_prequel
```

For a foreground run, stop the service first and run `uv run --locked python -m poopec_prequel.cli run --resume`. Overrides include `--config`, `--env`, `--archive`, and `--state`. The process runs its own collector against the selected archive. Run the tests with `uv run --locked python -m pytest -q`.

## Signals

Every eligible 5-minute candle, the bot evaluates the most recent available evidence. The order-book score is the bid share of Bybit linear BTCUSDT top-50 resting notional. The Bitget score is positive hourly BTC loan growth divided by total absolute growth across 14 contiguous observations. A flat window scores 50. Scores at or above 60 vote long and scores at or below 40 vote short.

Bybit spot 5-minute **opening prices** are compared with the highest high and lowest low across the last five completed consecutive hourly bars. In `either` mode, touching either extreme supports either direction. A touch alone or competing long/short votes produce no entry. With one required vote, either directional source can independently authorize a trade.

The collector polls depth every five minutes and growth hourly, stores receipts independently in SQLite, and retains 24 hours. Depth must pass validation including the 10-second receipt latency check. Votes use actual availability times with an inclusive 600-second age limit. A retest expires at the next expected sample. The screenshot's disabled GEX and OI fields are accepted for config compatibility. Options data, walls, GEX regimes and OI are outside the strategy.

## Execution and recovery

Execution uses the Bybit Demo linear market, one-way mode and 1× leverage. Entry notional is the smaller of 1,000 USDT and 90% of available USDT. The bot rounds quantity down and checks the configured 5 USDT minimum plus exchange size and price grids. Market entries carry a 1.3% stop and 1.8% target, adjusted to the actual fill. Slippage depends on exchange fills. Immediate re-entry is enabled on eligible candles.

Keep `bybit_demo_tunnel.sqlite` across restarts. It stores intent before submission and associates deterministic order IDs with processed candles. An ambiguous submission is reconciled by ID. Unknown positions or open orders block entry. Stopping the process leaves exchange protection in place. Use a dedicated demo BTC position and avoid running another trader against it. Start with a new journal for this project, with previous exposure and orders cleared. Strategy changes require a separate journal, except for the adjustable trailing-stop percentage.

## Update directly on the VPS

```sh
cd ~/poopec_prequel
git pull --ff-only
./install.sh --no-start
systemctl --user restart poopec_prequel
```

Git leaves ignored credentials, the virtual environment and SQLite state in place. If you have an older copied directory without a .git folder, stop the old service, move the directory aside, clone into the original path, and copy your credentials, strategy config and SQLite files (including any WAL/SHM companions) from the stopped installation before restarting.

## GitHub Actions installation and updates

The **Test and deploy** workflow runs tests for pull requests and pushes to main. Once the VPS is configured, a passing main build installs or updates the service. **Actions → Test and deploy → Run workflow → main** deploys the current main revision on demand.

1. Clone the repository as shown above. On the VPS, use the regular Linux user who will run the service. Enable its systemd user manager across logouts with `sudo loginctl enable-linger "$(id -un)"`. Install curl and CA certificates if needed. Create `~/poopec_prequel/bybitdemoapi.env` with mode 600 containing `BYBIT_API_KEY` and `BYBIT_API_SECRET` from Bybit Demo. An existing installation can keep its credentials, config, and journal.
2. Authorize a dedicated deployment SSH public key in that user's `~/.ssh/authorized_keys`. In GitHub **Settings → Secrets and variables → Actions**, add repository secret **VPS_SSH_KEY** containing its private key, and **VPS_KNOWN_HOSTS** containing the verified SSH host key line for the VPS (use `[host]:port` for a nonstandard port). Verify the host fingerprint through the VPS console.
3. In the same settings, add repository variables **VPS_USER**, optionally **VPS_PORT** (default 22), and **VPS_HOST**. Setting VPS_HOST enables deployment. The GitHub-hosted runner needs SSH access to the VPS.
4. Trigger the workflow. Deployment installs from the tested commit, fast-forwards the VPS checkout with git pull and preserves SQLite files, and starts the demo service. After an update, use `journalctl --user -u poopec_prequel -f` on the VPS for exchange and signal logs.

Deployment refuses conflicting local changes. Keep the checkout on main. The public repository can be cloned and pulled over HTTPS without a GitHub access token. Trading credentials remain on the VPS.
