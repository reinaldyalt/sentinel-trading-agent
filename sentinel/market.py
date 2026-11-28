"""Price feeds. Two sources, one interface:

- SimulatedFeed: deterministic seeded random walk, for tests and demos.
- CoinGeckoFeed: live spot prices from the public CoinGecko API (no key).
  Any failure raises PriceFeedError so the agent can pause instead of
  trading on stale data.
"""

from __future__ import annotations

import json
import random
import urllib.error
import urllib.request

COINGECKO_IDS = {"ETH": "ethereum", "BTC": "bitcoin", "SOL": "solana",
                 "DOGE": "dogecoin", "XRP": "ripple"}


class PriceFeedError(RuntimeError):
    pass


class Tick:
    def __init__(self, symbol: str, price: float, seq: int):
        self.symbol = symbol
        self.price = price
        self.seq = seq

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"Tick({self.symbol} {self.price:.2f} #{self.seq})"


class SimulatedFeed:
    """Deterministic random-walk prices. Same seed -> same series."""

    def __init__(self, symbols, start_prices=None, seed: int = 42,
                 volatility: float = 0.004, drift: float = 0.0):
        self.symbols = list(symbols)
        self.prices = dict(start_prices or {})
        for s in self.symbols:
            self.prices.setdefault(s, 100.0)
        self._rng = random.Random(seed)
        self.volatility = volatility
        self.drift = drift
        self._seq = 0

    def next(self) -> list[Tick]:
        self._seq += 1
        ticks = []
        for s in self.symbols:
            shock = self._rng.gauss(self.drift, self.volatility)
            self.prices[s] *= (1.0 + shock)
            ticks.append(Tick(s, self.prices[s], self._seq))
        return ticks


class CoinGeckoFeed:
    """Live prices via CoinGecko's free public endpoint (no API key)."""

    URL = ("https://api.coingecko.com/api/v3/simple/price"
           "?ids={ids}&vs_currencies=usd")

    def __init__(self, symbols, timeout: int = 10):
        unknown = [s for s in symbols if s not in COINGECKO_IDS]
        if unknown:
            raise ValueError(f"no CoinGecko mapping for: {unknown}")
        self.symbols = list(symbols)
        self.timeout = timeout
        self._seq = 0

    def next(self) -> list[Tick]:
        ids = ",".join(COINGECKO_IDS[s] for s in self.symbols)
        req = urllib.request.Request(self.URL.format(ids=ids),
                                     headers={"User-Agent": "sentinel/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise PriceFeedError(f"CoinGecko request failed: {e}") from e
        self._seq += 1
        ticks = []
        for s in self.symbols:
            try:
                price = float(data[COINGECKO_IDS[s]]["usd"])
            except (KeyError, TypeError, ValueError) as e:
                raise PriceFeedError(f"missing price for {s}: {e}") from e
            if price <= 0:
                raise PriceFeedError(f"non-positive price for {s}: {price}")
            ticks.append(Tick(s, price, self._seq))
        return ticks
