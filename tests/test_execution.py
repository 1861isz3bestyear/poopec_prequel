# Copyright 2026 avwap-workspace-tests contributors
"""Exercise causal tunnel signals, bounded demo orders and crash recovery."""

from __future__ import annotations

import signal
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest

from poopec_prequel import tunnel_executor
from poopec_prequel.client import BybitDemoClient, BybitDemoError
from poopec_prequel.paper_config import PAPER_BOT_CONFIG_FILE, PaperBotConfig
from poopec_prequel.tunnel_executor import TunnelDemoBot
from poopec_prequel.tunnel_journal import TunnelJournal, pending_entry
from poopec_prequel.tunnel_orders import (
    positive_decimal,
)
from poopec_prequel.tunnel_signals import TunnelDecision

mock_child = getattr

if TYPE_CHECKING:
    from pathlib import Path

NOW = datetime(2026, 11, 18, 12, tzinfo=UTC)


def tunnel_config():
    return PaperBotConfig.load(PAPER_BOT_CONFIG_FILE)


@pytest.fixture
def bot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TunnelDemoBot:
    """Use a temporary journal and deterministic exchange boundaries.

    Returns:
        A demo executor that cannot access an external exchange.

    """
    client = Mock(spec=BybitDemoClient)
    mock_child(client, "position").return_value = None
    mock_child(client, "has_open_orders").return_value = False
    mock_child(client, "last_price").return_value = Decimal(100)
    mock_child(client, "available_usdt").return_value = Decimal(2000)
    mock_child(client, "instruments").return_value = {
        "lotSizeFilter": {
            "qtyStep": "0.01",
            "minOrderQty": "0.01",
            "minNotionalValue": "5",
            "maxMktOrderQty": "100",
        },
        "priceFilter": {"tickSize": "0.01"},
    }
    monkeypatch.setattr(
        tunnel_executor,
        "archive_decision",
        Mock(return_value=TunnelDecision(direction=1, votes=2)),
    )
    return TunnelDemoBot(
        config=tunnel_config(),
        client=client,
        journal=TunnelJournal(path=tmp_path / "demo.sqlite", fingerprint="test"),
        archive=tmp_path / "archive.sqlite",
    )


def test_entry_intent_precedes_post_and_survives_restart(
    bot: TunnelDemoBot,
) -> None:
    """An ambiguous POST is recovered by order identity, never replayed."""
    client = bot.client
    assert isinstance(client, Mock)

    def lost_acknowledgement(_: object) -> None:
        assert bot.journal.get("pending") is not None
        message = "connection lost"
        raise BybitDemoError(message)

    mock_child(client, "tunnel_market_order").side_effect = lost_acknowledgement
    with pytest.raises(BybitDemoError, match="connection lost"):
        _ = bot.reconcile_once(NOW)
    pending = bot.journal.get("pending")
    assert pending is not None
    intent = pending_entry(pending)
    assert intent.quantity == Decimal(10)
    assert intent.stop == Decimal("98.7")
    assert intent.target == Decimal("101.8")
    mock_child(client, "order_by_link").return_value = None
    with pytest.raises(RuntimeError, match="outcome is unknown"):
        _ = bot.reconcile_once(NOW)
    mock_child(client, "tunnel_market_order").assert_called_once()
    mock_child(client, "position").return_value = {
        "side": "Buy",
        "size": "10",
        "avgPrice": "101",
    }
    mock_child(client, "order_by_link").return_value = {"orderStatus": "Filled"}
    resumed = TunnelDemoBot(
        config=bot.config,
        client=client,
        journal=bot.journal,
        archive=bot.archive,
    )
    assert resumed.reconcile_once(NOW) == "tunnel fill protected"
    mock_child(client, "set_protection").assert_called_with(
        "BTCUSDT", Decimal("99.69"), Decimal("102.81")
    )
    assert bot.journal.get("pending") is None
    assert bot.journal.get("owned") is not None
    assert resumed.reconcile_once(NOW) == "tunnel fill protected"
    mock_child(client, "position").return_value = None
    assert resumed.reconcile_once(NOW) == "candle already processed"


@pytest.mark.parametrize("direction", [-1, 0, 1])
def test_direction_and_once_per_candle(
    bot: TunnelDemoBot, monkeypatch: pytest.MonkeyPatch, direction: int
) -> None:
    """Only eligible signed decisions submit one protected market order."""
    monkeypatch.setattr(
        tunnel_executor,
        "archive_decision",
        Mock(return_value=TunnelDecision(direction=direction, votes=2)),
    )
    _ = bot.reconcile_once(NOW)
    client = bot.client
    assert isinstance(client, Mock)
    if direction:
        pending = bot.journal.get("pending")
        assert pending is not None
        intent = pending_entry(pending)
        assert intent.side == ("Buy" if direction == 1 else "Sell")
        assert intent.target == (
            Decimal("101.8") if direction == 1 else Decimal("98.2")
        )
        mock_child(client, "order_by_link").return_value = {"orderStatus": "Cancelled"}
        assert "terminal" in bot.reconcile_once(NOW)
    else:
        mock_child(client, "tunnel_market_order").assert_not_called()
    assert bot.reconcile_once(NOW) == "candle already processed"


@pytest.mark.parametrize(
    "status",
    [
        "New",
        "Filled",
        "Cancelled",
        "Rejected",
        "PartiallyFilledCanceled",
        "Deactivated",
    ],
)
def test_terminal_order_reconciliation(bot: TunnelDemoBot, status: str) -> None:
    """Terminal orders release pending state; live orders remain pending."""
    _ = bot.reconcile_once(NOW)
    client = bot.client
    assert isinstance(client, Mock)
    mock_child(client, "order_by_link").return_value = {"orderStatus": status}
    _ = bot.reconcile_once(NOW)
    assert (bot.journal.get("pending") is not None) is (status in {"New", "Filled"})


def test_foreign_positions_orders_and_config_are_rejected(
    bot: TunnelDemoBot,
) -> None:
    """The executor never adopts unknown exposure or a different strategy."""
    client = bot.client
    assert isinstance(client, Mock)
    mock_child(client, "position").return_value = {"side": "Buy", "size": "1"}
    with pytest.raises(RuntimeError, match="ownership"):
        _ = bot.reconcile_once(NOW)
    mock_child(client, "position").return_value = None
    mock_child(client, "has_open_orders").return_value = True
    with pytest.raises(RuntimeError, match="Existing BTC orders"):
        _ = bot.reconcile_once(NOW)
    with pytest.raises(ValueError, match="only Snapshot tunnel"):
        _ = TunnelDemoBot(
            config=replace(
                bot.config,
                strategy_mode="AVWAP crossover",
            ),
            client=client,
            journal=bot.journal,
            archive=bot.archive,
        )
    with pytest.raises(ValueError, match="configuration differs"):
        TunnelJournal(path=bot.journal.path, fingerprint="other").prepare()


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "Infinity", "bad", None])
def test_invalid_exchange_quantities_fail_closed(value: object) -> None:
    """Reject nonpositive, nonfinite and malformed external numbers."""
    with pytest.raises((ValueError, TypeError)):
        _ = positive_decimal(value)


@pytest.mark.parametrize("limit", ["capital", "maximum", "grid"])
def test_entry_limits_fail_before_order_submission(
    bot: TunnelDemoBot, limit: str
) -> None:
    """Reject unfunded, oversized and unprotectable entries before any POST."""
    client = bot.client
    assert isinstance(client, Mock)
    if limit == "capital":
        bot.config = replace(bot.config, initial_capital=0.1)
    elif limit == "maximum":
        mock_child(client, "instruments").return_value = {
            "lotSizeFilter": {
                "qtyStep": "0.01",
                "minOrderQty": "0.01",
                "maxMktOrderQty": "1",
            },
            "priceFilter": {"tickSize": "0.01"},
        }
    else:
        mock_child(client, "instruments").return_value = {
            "lotSizeFilter": {"qtyStep": "0.01", "minOrderQty": "0.01"},
            "priceFilter": {"tickSize": "1000"},
        }
    with pytest.raises(ValueError, match=r"minimum|size limit|grid"):
        _ = bot.reconcile_once(NOW)
    mock_child(client, "tunnel_market_order").assert_not_called()
    assert bot.journal.get("pending") is None


def test_side_filter_and_reentry_settings(
    bot: TunnelDemoBot,
) -> None:
    """Use the exported side and reentry settings without a reference signal."""
    bot.config = replace(bot.config, open_position_side="Short")
    assert "waiting" in bot.reconcile_once(NOW)
    bot.config = replace(
        bot.config, open_position_side="Both", allow_immediate_reentry=False
    )
    _ = bot.reconcile_once(NOW + timedelta(minutes=5))
    client = bot.client
    assert isinstance(client, Mock)
    mock_child(client, "order_by_link").return_value = {"orderStatus": "Rejected"}
    _ = bot.reconcile_once(NOW)
    assert bot.reconcile_once(NOW) == "reentry disabled"


@pytest.mark.parametrize(
    "change",
    [{"side": "Sell"}, {"size": "1000"}, {"positionIdx": 1}, {"leverage": "2"}],
)
def test_mismatched_fills_are_not_adopted(
    bot: TunnelDemoBot, change: dict[str, object]
) -> None:
    """Never modify a foreign side, hedge-mode position or larger exposure."""
    _ = bot.reconcile_once(NOW)
    client = bot.client
    assert isinstance(client, Mock)
    mock_child(client, "order_by_link").return_value = {"orderStatus": "Filled"}
    mock_child(client, "position").return_value = {
        "side": "Buy",
        "size": "10",
        "avgPrice": "100",
        **change,
    }
    with pytest.raises(RuntimeError, match="does not match"):
        _ = bot.reconcile_once(NOW)
    mock_child(client, "set_protection").assert_not_called()


def test_market_order_contains_protection_and_deterministic_identity(
    bot: TunnelDemoBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Send one demo POST with attached protection and the persisted link."""
    _ = bot.reconcile_once(NOW)
    content = bot.journal.get("pending")
    assert content is not None
    intent = pending_entry(content)
    request = Mock(return_value={"orderId": "accepted"})
    monkeypatch.setattr(BybitDemoClient, "_request", request)
    client = BybitDemoClient("key", "secret")
    assert client.tunnel_market_order(intent) == "accepted"
    request.assert_called_once_with(
        "POST",
        "/v5/order/create",
        {
            "category": "linear",
            "symbol": "BTCUSDT",
            "side": "Buy",
            "orderType": "Market",
            "qty": "10.0",
            "positionIdx": 0,
            "orderLinkId": intent.link,
            "stopLoss": "98.70",
            "takeProfit": "101.80",
            "tpslMode": "Full",
            "slOrderType": "Market",
            "tpOrderType": "Market",
        },
    )
    request.return_value = {}
    with pytest.raises(BybitDemoError, match="no order ID"):
        _ = client.tunnel_market_order(intent)
    client.tunnel_leverage()
    message = "API error [110043]"
    request.side_effect = BybitDemoError(message)
    client.tunnel_leverage()
    message = "API error [10001]"
    request.side_effect = BybitDemoError(message)
    with pytest.raises(BybitDemoError, match="10001"):
        client.tunnel_leverage()


@pytest.mark.parametrize("failed", [False, True])
def test_poll_loop_stops_without_resubmitting_or_removing_protection(
    bot: TunnelDemoBot, monkeypatch: pytest.MonkeyPatch, *, failed: bool
) -> None:
    """Pause on failures and leave protection active on shutdown."""
    message = "unavailable"
    reconcile = (
        Mock(side_effect=BybitDemoError(message))
        if failed
        else Mock(return_value="waiting")
    )
    monkeypatch.setattr(bot, "reconcile_once", reconcile)
    monkeypatch.setattr(signal, "signal", Mock())

    def stop_after_poll(_: int) -> None:
        bot.stop()

    monkeypatch.setattr(tunnel_executor, "sleep", stop_after_poll)
    bot.run(1)
    reconcile.assert_called_once()
    assert not bot.running
    client = bot.client
    assert isinstance(client, Mock)
    mock_child(client, "tunnel_market_order").assert_not_called()
