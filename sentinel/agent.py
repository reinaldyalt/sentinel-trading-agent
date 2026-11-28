"""The agent loop: feed -> signal -> guardrails -> execute -> audit.

On every tick the agent:
1. pulls fresh prices (pauses the run if the feed fails — never trades
   on stale data),
2. exits positions whose stop-loss / take-profit was hit,
3. asks the strategy for a signal per symbol,
4. sends passing orders through the guardrails, and
5. records everything in the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .audit import AuditLog
from .config import Config
from .executor import SimulatedExecutor, UniswapQuoteClient
from .guardrails import Guardrails, RiskState
from .market import PriceFeedError
from .strategy import SignalEngine


@dataclass
class AgentState:
    ticks: int = 0
    signals: int = 0
    orders_placed: int = 0
    orders_rejected: int = 0
    exits: int = 0
    feed_errors: int = 0
    last_prices: dict = field(default_factory=dict)


class Agent:
    def __init__(self, config: Config, feed, audit: AuditLog | None = None):
        config.validate()
        self.config = config
        self.feed = feed
        self.audit = audit
        self.engine = SignalEngine(config.fast_window, config.slow_window,
                                   config.min_confidence)
        self.risk = Guardrails(config, RiskState())
        self.executor = SimulatedExecutor(
            config.fee_pct, config.slippage_pct,
            UniswapQuoteClient(config.uniswap_api_key))
        self.state = AgentState()

    def _log(self, event: str, **fields) -> None:
        if self.audit:
            self.audit.record(event, **fields)

    def step(self) -> AgentState:
        try:
            ticks = self.feed.next()
        except PriceFeedError as e:
            self.state.feed_errors += 1
            self._log("feed_error", error=str(e))
            return self.state
        self.state.ticks += 1
        prices = {t.symbol: t.price for t in ticks}
        self.state.last_prices.update(prices)

        # 1. Manage exits first: stop-loss / take-profit.
        for pos, reason in self.risk.positions_to_exit(prices):
            fill_price = prices[pos.symbol]
            fee = pos.size_usd * self.config.fee_pct
            pnl = self.risk.close_position(pos, fill_price, fee)
            self.state.exits += 1
            self._log("exit", symbol=pos.symbol, reason=reason,
                      exit_price=fill_price, pnl_usd=round(pnl, 4),
                      realised_pnl_usd=round(
                          self.risk.state.realised_pnl_usd, 4))

        # 2. New signals.
        for tick in ticks:
            sig = self.engine.update(tick.symbol, tick.price)
            if sig.direction == 0:
                self._log("signal", symbol=tick.symbol, direction=0,
                          confidence=round(sig.confidence, 3),
                          reason=sig.reason)
                continue
            self.state.signals += 1
            self._log("signal", symbol=tick.symbol, direction=sig.direction,
                      confidence=round(sig.confidence, 3),
                      fast_ma=round(sig.fast_ma, 2),
                      slow_ma=round(sig.slow_ma, 2), reason=sig.reason)
            ok, why = self.risk.check_order(tick.symbol, sig.direction,
                                            self.config.max_position_usd,
                                            prices)
            if not ok:
                self.state.orders_rejected += 1
                self.risk.state.rejected_orders += 1
                self._log("order_rejected", symbol=tick.symbol,
                          direction=sig.direction, reason=why)
                continue
            fill = self.executor.execute(tick.symbol, sig.direction,
                                         self.config.max_position_usd,
                                         tick.price)
            pos = self.risk.open_position(tick.symbol, sig.direction,
                                          self.config.max_position_usd,
                                          fill.fill_price)
            self.state.orders_placed += 1
            self._log("order_filled", symbol=tick.symbol,
                      direction=sig.direction, size_usd=fill.size_usd,
                      entry_price=round(fill.fill_price, 2),
                      fee_usd=round(fill.fee_usd, 4),
                      quote_source=fill.quote_source,
                      stop_loss=round(pos.stop_loss, 2),
                      take_profit=round(pos.take_profit, 2))
        return self.state

    def run(self, steps: int) -> AgentState:
        for _ in range(steps):
            self.step()
            if self.risk.state.daily_pnl(self.state.last_prices) \
                    <= -self.config.max_daily_loss_usd:
                self._log("halt", reason="daily loss limit reached")
                break
        return self.state

    def summary(self) -> dict:
        prices = self.state.last_prices
        return {
            "ticks": self.state.ticks,
            "signals": self.state.signals,
            "orders_placed": self.state.orders_placed,
            "orders_rejected": self.state.orders_rejected,
            "exits": self.state.exits,
            "feed_errors": self.state.feed_errors,
            "open_positions": len(self.risk.state.positions),
            "realised_pnl_usd": round(self.risk.state.realised_pnl_usd, 4),
            "daily_pnl_usd": round(self.risk.state.daily_pnl(prices), 4),
            "last_prices": {k: round(v, 2) for k, v in prices.items()},
        }
