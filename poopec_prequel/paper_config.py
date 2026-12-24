"""Read the screenshot export and validate the supported BTC demo strategy."""

import json
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path

from .settings import INTERVAL_SECONDS
from .tunnel import RetestMode, RetestSettings
from .validation import boolean, integer, json_object, number, object_mapping

PAPER_BOT_CONFIG_FILE = Path(__file__).resolve().parents[1] / "config.json"


@dataclass(frozen=True, kw_only=True)
class TunnelSettings:
    use_book: bool
    use_margin: bool
    votes: int
    long_threshold: float
    short_threshold: float
    maximum_age: timedelta
    retest: RetestSettings | None


@dataclass(frozen=True, kw_only=True)
class PaperBotConfig:
    strategy_mode: str
    timeframe: str
    initial_capital: float
    stop_loss_pct: float
    take_profit_pct: float
    minimum_order_size: float
    open_position_side: str
    allow_immediate_reentry: bool
    tunnel: TunnelSettings
    trailing_stop_pct: float = 0

    @classmethod
    def load(cls, path: Path):
        raw = json_object(path.read_text())
        for key, expected in {
            "strategy_mode": "Snapshot tunnel",
            "ticker": "BTC_USDT",
            "data_source": "Bybit REST",
            "reverse_ticker": False,
            "leverage": 1,
            "stop_loss_basis": "Position",
        }.items():
            if raw[key] != expected or type(raw[key]) is not type(expected):
                raise ValueError(f"{key} must be {expected!r}")
        tunnel = object_mapping(raw["tunnel"])
        if boolean(tunnel["use_gex"]) or boolean(tunnel["use_oi"]):
            raise ValueError(
                "This strategy supports book, margin growth and retest only."
            )
        if tunnel["margin_source"] != "bitget_growth":
            raise ValueError("Unsupported margin source")
        retest = None
        if tunnel.get("retest") is not None:
            settings = object_mapping(tunnel["retest"])
            if settings["interval"] not in ("1m", "5m"):
                raise ValueError("Invalid retest interval")
            retest = RetestSettings(
                lookback=integer(settings["lookback"]),
                interval=settings["interval"],
                mode=RetestMode(settings["mode"]),
            )
        config = cls(
            strategy_mode=raw["strategy_mode"],
            timeframe=raw["timeframe"],
            open_position_side=raw["open_position_side"],
            allow_immediate_reentry=boolean(raw["allow_immediate_reentry"]),
            trailing_stop_pct=number(raw.get("trailing_stop_pct", 0)),
            **{
                key: number(raw[key])
                for key in (
                    "initial_capital",
                    "stop_loss_pct",
                    "take_profit_pct",
                    "minimum_order_size",
                )
            },
            tunnel=TunnelSettings(
                use_book=boolean(tunnel["use_book"]),
                use_margin=boolean(tunnel["use_margin"]),
                votes=integer(tunnel["votes"]),
                long_threshold=number(tunnel["long_threshold"]),
                short_threshold=number(tunnel["short_threshold"]),
                maximum_age=timedelta(seconds=number(tunnel["maximum_age"])),
                retest=retest,
            ),
        )
        config.validate()
        return config

    def validate(self):
        t = self.tunnel
        if self.timeframe not in INTERVAL_SECONDS or self.open_position_side not in (
            "Both",
            "Long",
            "Short",
        ):
            raise ValueError("Invalid timeframe or position side")
        if (
            min(
                self.initial_capital,
                self.minimum_order_size,
                self.take_profit_pct,
                self.stop_loss_pct,
            )
            <= 0
            or not 0 <= self.trailing_stop_pct < 100
        ):
            raise ValueError("Invalid capital, minimum size or protection percentage")
        if not 1 <= t.votes <= sum((t.use_book, t.use_margin, t.retest is not None)):
            raise ValueError("Votes must fit enabled sources")
        if (
            not 0 <= t.short_threshold < t.long_threshold <= 100
            or t.maximum_age <= timedelta(0)
        ):
            raise ValueError("Invalid thresholds or freshness")

    def to_json(self):
        values = asdict(self)
        values["tunnel"]["maximum_age"] = self.tunnel.maximum_age.total_seconds()
        return json.dumps(values, sort_keys=True)
