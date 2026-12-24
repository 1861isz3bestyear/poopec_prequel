from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

from .paper_config import TunnelSettings

BOTH_DIRECTIONS = 2


@dataclass(frozen=True, kw_only=True)
class OscillatorObservation:
    """One directional vote at its actual availability time."""

    available: datetime
    direction: int
    calculatable: bool = True
    momentum: float | None = None
    valid_for: timedelta | None = None


def fresh_observation(
    stream: tuple[OscillatorObservation, ...],
    now: datetime,
    *,
    maximum_age: timedelta,
) -> OscillatorObservation | None:
    """Find the most recent calculatable observation available at the quote.

    Returns:
        Fresh evidence, without falling back past a newer invalid observation.

    """
    index = bisect_right(stream, now, key=lambda item: item.available) - 1
    if index < 0:
        return None
    point = stream[index]
    age = now - point.available
    if (
        not point.calculatable
        or age > maximum_age
        or (point.valid_for is not None and age >= point.valid_for)
    ):
        return None
    return point


@dataclass(frozen=True, kw_only=True)
class TunnelFlow:
    book: tuple[OscillatorObservation, ...] = ()
    margin: tuple[OscillatorObservation, ...] = ()
    retest: tuple[OscillatorObservation, ...] = ()

    def available(
        self, now: datetime, *, settings: TunnelSettings
    ) -> tuple[OscillatorObservation, ...]:
        """Find usable enabled observations.

        Returns:
            Calculatable observations available within the age limit.

        """
        observations: list[OscillatorObservation] = []
        for enabled, stream in (
            (settings.use_book, self.book),
            (settings.use_margin, self.margin),
            (settings.retest is not None, self.retest),
        ):
            if not enabled:
                continue
            point = fresh_observation(stream, now, maximum_age=settings.maximum_age)
            if point is not None:
                observations.append(point)
        return tuple(observations)

    def direction(self, now: datetime, *, settings: TunnelSettings) -> int:
        """Choose an unambiguous oscillator quorum without a GEX prerequisite.

        Returns:
            A signed direction, or zero when neither or both sides qualify.

        """
        observations = self.available(now, settings=settings)
        long = sum(point.direction == 1 for point in observations)
        short = sum(point.direction == -1 for point in observations)
        either = sum(point.direction == BOTH_DIRECTIONS for point in observations)
        required = max(1, settings.votes) - either
        if either and (long == 0) != (short == 0) and max(long, short) >= required:
            return 1 if long else -1
        if (long >= required) == (short >= required):
            return 0
        return 1 if long >= required else -1
