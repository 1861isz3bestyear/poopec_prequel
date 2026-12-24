from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .paper_config import TunnelSettings
RETEST_LOOKBACK_MAXIMUM = 500


class RetestMode(StrEnum):
    """Map a spot level touch to an entry confirmation."""

    EITHER = "either"
    REVERSAL = "reversal"
    BREAKOUT = "breakout"


@dataclass(frozen=True, kw_only=True)
class RetestSettings:
    """Configure completed hourly levels and spot opening quote cadence."""

    lookback: int = 48
    interval: Literal["1m", "5m"] = "5m"
    mode: RetestMode = RetestMode.REVERSAL

    def __post_init__(self) -> None:
        """Require a supported hourly lookback.

        Raises:
            ValueError: If the lookback is outside the supported range.

        """
        if not 1 <= self.lookback <= RETEST_LOOKBACK_MAXIMUM:
            msg = "Retest lookback must be between 1 and 500 hours."
            raise ValueError(msg)


def oscillator_vote(rate: float, settings: TunnelSettings) -> int:
    """Translate an available 0-100 oscillator to a directional vote.

    Returns:
        Long at the upper threshold, short at the lower, otherwise neutral.

    """
    if not math.isfinite(rate):
        return 0
    if rate >= settings.long_threshold:
        return 1
    if rate <= settings.short_threshold:
        return -1
    return 0
