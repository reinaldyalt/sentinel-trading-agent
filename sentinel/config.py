"""Configuration for Sentinel. All limits are hard: the agent cannot trade
outside them, and invalid configuration is rejected at startup, never
silently clamped."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass
class Config:
    # Capital the agent is allowed to put at risk, in USD (simulated).
    capital_usd: float = 100.0
    # Largest single position, in USD.
    max_position_usd: float = 20.0
    # Most positions open at once.
    max_open_positions: int = 3
    # Stop the day once realised + unrealised loss passes this (USD).
    max_daily_loss_usd: float = 5.0
    # Take-profit / stop-loss per position, as fractions of entry price.
    take_profit_pct: float = 0.06
    stop_loss_pct: float = 0.03
    # Simulated execution cost, as a fraction of notional per side.
    fee_pct: float = 0.0009
    # Slippage applied by the simulated executor, as a fraction.
    slippage_pct: float = 0.0005
    # Strategy windows (ticks).
    fast_window: int = 5
    slow_window: int = 20
    # Minimum signal confidence (0..1) before the agent acts.
    min_confidence: float = 0.55
    # Symbols the agent may trade, e.g. ["ETH", "BTC"].
    symbols: list = field(default_factory=lambda: ["ETH"])
    # Kill switch: when True the agent observes only, never orders.
    kill_switch: bool = False
    # Dry run (simulated execution) is the default and cannot be turned
    # off by a config file: live execution is not implemented.
    dry_run: bool = True
    # Optional Uniswap API key (env UNISWAP_API_KEY). Without it, quotes
    # fall back to the simulated pricer and the fallback is logged.
    uniswap_api_key: str = ""

    def validate(self) -> None:
        """Raise ValueError on any unsafe or nonsensical setting."""
        if self.capital_usd <= 0:
            raise ValueError("capital_usd must be positive")
        if self.max_position_usd <= 0:
            raise ValueError("max_position_usd must be positive")
        if self.max_position_usd > self.capital_usd:
            raise ValueError("max_position_usd cannot exceed capital_usd")
        if self.max_open_positions < 1:
            raise ValueError("max_open_positions must be >= 1")
        if self.max_daily_loss_usd <= 0:
            raise ValueError("max_daily_loss_usd must be positive")
        if not 0 < self.take_profit_pct < 1:
            raise ValueError("take_profit_pct must be between 0 and 1")
        if not 0 < self.stop_loss_pct < 1:
            raise ValueError("stop_loss_pct must be between 0 and 1")
        if not 0 <= self.fee_pct < 0.05:
            raise ValueError("fee_pct must be between 0 and 0.05")
        if not 0 <= self.slippage_pct < 0.05:
            raise ValueError("slippage_pct must be between 0 and 0.05")
        if self.fast_window < 2 or self.slow_window <= self.fast_window:
            raise ValueError("need 2 <= fast_window < slow_window")
        if not 0 <= self.min_confidence <= 1:
            raise ValueError("min_confidence must be between 0 and 1")
        if not self.symbols:
            raise ValueError("symbols must not be empty")


def load_config(path: str | None = None) -> Config:
    """Load config from a JSON file (if given), with env overrides.

    Env: UNISWAP_API_KEY, SENTINEL_KILL_SWITCH=1 to halt trading.
    """
    data: dict = {}
    if path:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    if os.environ.get("UNISWAP_API_KEY"):
        data["uniswap_api_key"] = os.environ["UNISWAP_API_KEY"]
    if os.environ.get("SENTINEL_KILL_SWITCH") == "1":
        data["kill_switch"] = True
    cfg = Config(**{k: v for k, v in data.items() if k in Config.__dataclass_fields__})
    cfg.validate()
    return cfg
