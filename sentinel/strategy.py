"""Signal engine: a small, inspectable rule-based strategy.

It compares a fast and a slow moving average of recent prices and adds a
mean-reversion term. Both terms are normalised by realised volatility
(z-scores), so the same thresholds work on a quiet market and a wild
one. The output is a direction (-1 short / 0 flat / +1 long) plus a
confidence in [0, 1]. No black box: every input to a signal is recorded
in the audit log, so any decision can be replayed.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass


@dataclass
class Signal:
    symbol: str
    direction: int  # -1, 0, +1
    confidence: float  # 0..1
    fast_ma: float
    slow_ma: float
    price: float
    reason: str


class SignalEngine:
    def __init__(self, fast_window: int = 5, slow_window: int = 20,
                 min_confidence: float = 0.55):
        self.fast_window = fast_window
        self.slow_window = slow_window
        self.min_confidence = min_confidence
        self._history: dict[str, deque] = {}

    @staticmethod
    def _std(values: list[float]) -> float:
        if len(values) < 2:
            return 0.0
        mean = sum(values) / len(values)
        return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))

    def update(self, symbol: str, price: float) -> Signal:
        hist = self._history.setdefault(symbol, deque(maxlen=self.slow_window))
        hist.append(price)
        if len(hist) < self.slow_window:
            return Signal(symbol, 0, 0.0, price, price, price,
                          "warming up: not enough history")
        prices = list(hist)
        fast = sum(prices[-self.fast_window:]) / self.fast_window
        slow = sum(prices) / len(prices)
        returns = [(prices[i] / prices[i - 1] - 1.0)
                   for i in range(1, len(prices))]
        vol = self._std(returns)
        if vol < 1e-9:
            return Signal(symbol, 0, 0.0, fast, slow, price,
                          "no volatility: flat market")
        # z-scores. For iid returns, std(fast MA - slow MA) ~= 0.45 * vol
        # and std(price - slow MA) ~= vol * sqrt(slow_window / 3).
        spread = (fast - slow) / slow
        deviation = (price - slow) / slow
        z_spread = spread / (0.45 * vol)
        z_dev = deviation / (vol * math.sqrt(self.slow_window / 3.0))
        score = 0.7 * z_spread - 0.3 * z_dev
        confidence = min(1.0, abs(score) / 2.0)
        if confidence < self.min_confidence:
            direction = 0
            reason = (f"confidence {confidence:.2f} below "
                      f"{self.min_confidence} (z={score:.2f})")
        elif score > 0:
            direction = 1
            reason = (f"momentum up: fast MA {fast:.2f} > slow MA "
                      f"{slow:.2f} (z={score:.2f})")
        else:
            direction = -1
            reason = (f"momentum down: fast MA {fast:.2f} < slow MA "
                      f"{slow:.2f} (z={score:.2f})")
        return Signal(symbol, direction, confidence, fast, slow, price, reason)
