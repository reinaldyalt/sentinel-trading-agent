"""Hard guardrails. Every order passes through `check_order` before it can
execute. A rejection returns a machine-readable reason and is written to
the audit log — the agent can never silently exceed a limit.

Negative controls (see tests/): oversized orders, too many open
positions, daily-loss breach, and the kill switch are all rejected here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config


@dataclass
class Position:
    symbol: str
    direction: int  # +1 long, -1 short
    size_usd: float
    entry_price: float
    stop_loss: float
    take_profit: float

    def pnl_usd(self, price: float) -> float:
        move = (price - self.entry_price) / self.entry_price
        return self.direction * move * self.size_usd


@dataclass
class RiskState:
    realised_pnl_usd: float = 0.0
    rejected_orders: int = 0
    positions: list = field(default_factory=list)

    def open_notional(self) -> float:
        return sum(p.size_usd for p in self.positions)

    def unrealised_pnl(self, prices: dict) -> float:
        return sum(p.pnl_usd(prices.get(p.symbol, p.entry_price))
                   for p in self.positions)

    def daily_pnl(self, prices: dict) -> float:
        return self.realised_pnl_usd + self.unrealised_pnl(prices)


class Guardrails:
    """Enforces the limits in Config. Stateless except for RiskState."""

    def __init__(self, config: Config, state: RiskState | None = None):
        self.config = config
        self.state = state or RiskState()

    def check_order(self, symbol: str, direction: int, size_usd: float,
                    prices: dict) -> tuple[bool, str]:
        cfg = self.config
        if cfg.kill_switch:
            return False, "kill switch engaged"
        if direction not in (1, -1):
            return False, f"invalid direction {direction}"
        if size_usd <= 0:
            return False, "size must be positive"
        if size_usd > cfg.max_position_usd:
            return False, (f"size ${size_usd:.2f} exceeds max position "
                           f"${cfg.max_position_usd:.2f}")
        if len(self.state.positions) >= cfg.max_open_positions:
            return False, (f"already {len(self.state.positions)} open "
                           f"positions (max {cfg.max_open_positions})")
        if any(p.symbol == symbol for p in self.state.positions):
            return False, f"already holding {symbol}"
        if self.state.daily_pnl(prices) <= -cfg.max_daily_loss_usd:
            return False, (f"daily loss limit reached "
                           f"(${self.state.daily_pnl(prices):.2f})")
        if self.state.open_notional() + size_usd > cfg.capital_usd:
            return False, "order would exceed available capital"
        return True, "ok"

    def open_position(self, symbol: str, direction: int, size_usd: float,
                      entry_price: float) -> Position:
        cfg = self.config
        if direction == 1:
            stop = entry_price * (1 - cfg.stop_loss_pct)
            target = entry_price * (1 + cfg.take_profit_pct)
        else:
            stop = entry_price * (1 + cfg.stop_loss_pct)
            target = entry_price * (1 - cfg.take_profit_pct)
        pos = Position(symbol, direction, size_usd, entry_price, stop, target)
        self.state.positions.append(pos)
        return pos

    def close_position(self, pos: Position, exit_price: float,
                       fee_usd: float) -> float:
        """Close a position, book realised PnL net of fees, return PnL."""
        pnl = pos.pnl_usd(exit_price) - fee_usd
        self.state.realised_pnl_usd += pnl
        self.state.positions.remove(pos)
        return pnl

    def positions_to_exit(self, prices: dict) -> list[tuple[Position, str]]:
        """Positions whose stop-loss or take-profit has been hit."""
        exits = []
        for pos in list(self.state.positions):
            price = prices.get(pos.symbol)
            if price is None:
                continue
            if pos.direction == 1:
                if price <= pos.stop_loss:
                    exits.append((pos, "stop-loss"))
                elif price >= pos.take_profit:
                    exits.append((pos, "take-profit"))
            else:
                if price >= pos.stop_loss:
                    exits.append((pos, "stop-loss"))
                elif price <= pos.take_profit:
                    exits.append((pos, "take-profit"))
        return exits
