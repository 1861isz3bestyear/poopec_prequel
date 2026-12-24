"""Compute receipt-time votes directly from the oscillator archive."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import requests

from market_storage.archive import Archive
from market_storage.models import Source, Window

from .bitget import growth_momentum, parse_growth
from .bybit_retest import load_retest_votes
from .options_depth import parse_depth
from .paper_config import PaperBotConfig
from .tunnel import oscillator_vote
from .tunnel_flow import BOTH_DIRECTIONS, OscillatorObservation, TunnelFlow
from .tunnel_oscillators import limit_order_oscillator_rate


@dataclass(frozen=True, kw_only=True)
class TunnelDecision:
    direction: int
    votes: int


def archive_decision(
    path: Path, now: datetime, *, price: float, config: PaperBotConfig
) -> TunnelDecision:
    settings = config.tunnel
    streams = set()
    if settings.use_book:
        streams.add(Source.DEPTH)
    if settings.use_margin:
        streams.add(Source.GROWTH_HOURLY)
    book = []
    growth = {}
    if streams:
        rows = Archive(path=path).load(
            Window(asset="BTC", start=now - timedelta(hours=24), end=now),
            sources=frozenset(streams),
        )
        for row in rows:
            if row.source == Source.DEPTH:
                depth = parse_depth(
                    row.payload, asset=row.asset, received=row.available
                )
                book.append(
                    OscillatorObservation(
                        available=row.available,
                        direction=oscillator_vote(
                            limit_order_oscillator_rate(depth), settings
                        ),
                    )
                )
            else:
                for point in parse_growth(row.payload):
                    if point.timestamp > row.available:
                        raise ValueError(
                            "Margin source timestamp exceeds its receipt time"
                        )
                    growth[point.timestamp] = (point, row.available)
    history = [growth[stamp] for stamp in sorted(growth)]
    rates = growth_momentum(tuple(point for point, _ in history), period="24h")
    margin = []
    available = None
    for (_, receipt), rate in zip(history, rates, strict=True):
        available = max(available, receipt) if available else receipt
        if rate is not None:
            margin.append(
                OscillatorObservation(
                    available=available, direction=oscillator_vote(rate, settings)
                )
            )
    retest = ()
    if settings.retest:
        with requests.Session() as session:
            retest = load_retest_votes(session, now, now, settings=settings.retest)
    flow = TunnelFlow(book=tuple(book), margin=tuple(margin), retest=retest)
    direction = flow.direction(now, settings=settings)
    votes = (
        sum(
            point.direction in (direction, BOTH_DIRECTIONS)
            for point in flow.available(now, settings=settings)
        )
        if direction
        else 0
    )
    return TunnelDecision(direction=direction, votes=votes)
