"""Exercise the actual oscillator archive through the demo decision entry point."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from market_storage.archive import Archive
from market_storage.models import Observation, Source
from poopec_prequel.paper_config import PAPER_BOT_CONFIG_FILE, PaperBotConfig
from poopec_prequel.retest import RetestHistory, SpotBar, retest_votes
from poopec_prequel.tunnel_archive import sources
from poopec_prequel.tunnel_signals import archive_decision

NOW = datetime(2026, 11, 18, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.mark.parametrize(
    "bid_size,growth,count,age,expected",
    [
        (3, 1, 14, 0, (1, 2)),
        (3, -1, 14, 0, (0, 0)),
        (1, -1, 14, 600, (-1, 1)),
        (1, -1, 13, 0, (0, 0)),
        (3, 1, 14, 601, (0, 0)),
        (3, 1, 14, -1, (0, 0)),
    ],
)
def test_recorded_decision(tmp_path, bid_size, growth, count, age, expected):
    config = PaperBotConfig.load(PAPER_BOT_CONFIG_FILE)
    config = replace(config, tunnel=replace(config.tunnel, retest=None))
    stamp = NOW - timedelta(seconds=age)
    archive = Archive(path=tmp_path / "signals.sqlite")
    book = {
        "retCode": 0,
        "result": {
            "s": "BTCUSDT",
            "ts": stamp.timestamp() * 1000,
            "b": [["100", str(bid_size)]],
            "a": [["101", "1"]],
        },
    }
    margin = {
        "code": "00000",
        "data": [
            {"ts": (stamp - i * HOUR).timestamp() * 1000, "growthRate": growth}
            for i in range(count)
        ],
    }
    for source, body in [(Source.DEPTH, book), (Source.GROWTH_HOURLY, margin)]:
        archive.store(
            Observation(
                asset="BTC",
                source=source,
                requested=stamp,
                available=stamp,
                collection="test",
                payload=json.dumps(body),
            )
        )
    decision = archive_decision(archive.path, NOW, price=100, config=config)
    assert (decision.direction, decision.votes) == expected


def test_retest_and_collector_scope():
    assert [s.name for s in sources("BTC")] == ["depth", "bitget_growth_24h"]
    config = PaperBotConfig.load(PAPER_BOT_CONFIG_FILE)
    settings = config.tunnel.retest
    hourly = tuple(
        SpotBar(time=NOW - i * HOUR, open=99, high=100, low=98, close=99)
        for i in range(5, 0, -1)
    )
    sample = SpotBar(time=NOW, open=100, high=101, low=99, close=99)
    (vote,) = retest_votes(
        RetestHistory(hourly=hourly, samples=(sample,)), settings=settings
    )
    assert vote.direction == 2 and vote.valid_for == timedelta(minutes=5)
    assert not retest_votes(
        RetestHistory(hourly=hourly[1:], samples=(sample,)), settings=settings
    )[0].calculatable
