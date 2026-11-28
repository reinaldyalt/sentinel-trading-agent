"""Tests for Sentinel, including negative controls: every guardrail must
reject the trade it exists to stop, and bad configuration must fail
loudly at startup.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sentinel.agent import Agent  # noqa: E402
from sentinel.config import Config, load_config  # noqa: E402
from sentinel.executor import SimulatedExecutor, UniswapQuoteClient  # noqa: E402
from sentinel.guardrails import Guardrails, RiskState  # noqa: E402
from sentinel.market import SimulatedFeed  # noqa: E402
from sentinel.strategy import SignalEngine  # noqa: E402


def make_config(**overrides):
    cfg = Config(capital_usd=100.0, max_position_usd=20.0,
                 max_open_positions=3, max_daily_loss_usd=5.0)
    for k, v in overrides.items():
        setattr(cfg, k, v)
    cfg.validate()
    return cfg


class TestConfig(unittest.TestCase):
    def test_valid_config_passes(self):
        make_config()

    def test_position_larger_than_capital_rejected(self):
        with self.assertRaises(ValueError):
            make_config(max_position_usd=200.0)

    def test_bad_windows_rejected(self):
        with self.assertRaises(ValueError):
            make_config(fast_window=20, slow_window=5)

    def test_empty_symbols_rejected(self):
        with self.assertRaises(ValueError):
            make_config(symbols=[])

    def test_load_from_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump({"capital_usd": 50.0, "max_position_usd": 10.0}, f)
            path = f.name
        try:
            cfg = load_config(path)
            self.assertEqual(cfg.capital_usd, 50.0)
            self.assertEqual(cfg.max_position_usd, 10.0)
        finally:
            os.unlink(path)


class TestGuardrailsNegativeControls(unittest.TestCase):
    """Each guardrail must block exactly the abuse it guards against."""

    def test_oversized_order_blocked(self):
        g = Guardrails(make_config())
        ok, why = g.check_order("ETH", 1, 999.0, {"ETH": 100.0})
        self.assertFalse(ok)
        self.assertIn("exceeds max position", why)

    def test_too_many_open_positions_blocked(self):
        g = Guardrails(make_config(max_open_positions=1))
        g.open_position("ETH", 1, 20.0, 100.0)
        ok, why = g.check_order("BTC", 1, 20.0, {"ETH": 100.0})
        self.assertFalse(ok)
        self.assertIn("open positions", why)

    def test_duplicate_symbol_blocked(self):
        g = Guardrails(make_config())
        g.open_position("ETH", 1, 20.0, 100.0)
        ok, why = g.check_order("ETH", -1, 20.0, {"ETH": 100.0})
        self.assertFalse(ok)
        self.assertIn("already holding", why)

    def test_daily_loss_limit_blocks_new_orders(self):
        g = Guardrails(make_config())
        g.state.realised_pnl_usd = -10.0  # past the $5 daily limit
        ok, why = g.check_order("ETH", 1, 20.0, {"ETH": 100.0})
        self.assertFalse(ok)
        self.assertIn("daily loss limit", why)

    def test_kill_switch_blocks_everything(self):
        g = Guardrails(make_config(kill_switch=True))
        ok, why = g.check_order("ETH", 1, 20.0, {"ETH": 100.0})
        self.assertFalse(ok)
        self.assertIn("kill switch", why)

    def test_order_over_capital_blocked(self):
        g = Guardrails(make_config(capital_usd=30.0, max_position_usd=20.0))
        g.open_position("ETH", 1, 20.0, 100.0)
        ok, _ = g.check_order("BTC", 1, 20.0, {"ETH": 100.0})
        self.assertFalse(ok)


class TestExits(unittest.TestCase):
    def test_stop_loss_fires(self):
        g = Guardrails(make_config())
        pos = g.open_position("ETH", 1, 20.0, 100.0)
        exits = g.positions_to_exit({"ETH": 96.0})  # below 3% stop
        self.assertEqual([(pos, "stop-loss")], exits)

    def test_take_profit_fires(self):
        g = Guardrails(make_config())
        pos = g.open_position("ETH", 1, 20.0, 100.0)
        exits = g.positions_to_exit({"ETH": 107.0})  # above 6% target
        self.assertEqual([(pos, "take-profit")], exits)

    def test_no_exit_inside_band(self):
        g = Guardrails(make_config())
        g.open_position("ETH", 1, 20.0, 100.0)
        self.assertEqual([], g.positions_to_exit({"ETH": 101.0}))

    def test_close_books_pnl_net_of_fees(self):
        g = Guardrails(make_config())
        pos = g.open_position("ETH", 1, 20.0, 100.0)
        pnl = g.close_position(pos, 110.0, fee_usd=0.02)
        self.assertAlmostEqual(pnl, 2.0 - 0.02)
        self.assertEqual(g.state.positions, [])


class TestStrategy(unittest.TestCase):
    def test_warming_up_gives_no_signal(self):
        eng = SignalEngine(fast_window=5, slow_window=20)
        sig = eng.update("ETH", 100.0)
        self.assertEqual(sig.direction, 0)

    def test_sustained_rally_signals_long(self):
        eng = SignalEngine(fast_window=5, slow_window=20,
                           min_confidence=0.1)
        sig = None
        for i in range(30):
            sig = eng.update("ETH", 100.0 + i * 2.0)
        self.assertEqual(sig.direction, 1)
        self.assertGreater(sig.confidence, 0.1)

    def test_sustained_selloff_signals_short(self):
        eng = SignalEngine(fast_window=5, slow_window=20,
                           min_confidence=0.1)
        sig = None
        for i in range(30):
            sig = eng.update("ETH", 200.0 - i * 2.0)
        self.assertEqual(sig.direction, -1)


class TestExecutor(unittest.TestCase):
    def test_quote_without_api_key_is_flagged_simulated(self):
        client = UniswapQuoteClient(api_key="")
        q = client.quote("USDC", "ETH", 100.0, reference_price=0.0006)
        self.assertEqual(q.source, "simulated")

    def test_fill_applies_fee_and_slippage(self):
        ex = SimulatedExecutor(fee_pct=0.001, slippage_pct=0.001)
        fill = ex.execute("ETH", 1, 20.0, 100.0)
        self.assertAlmostEqual(fill.fee_usd, 0.02)
        self.assertAlmostEqual(fill.fill_price, 100.1)
        self.assertEqual(fill.quote_source, "simulated")


class TestAgentEndToEnd(unittest.TestCase):
    def test_demo_run_is_deterministic(self):
        feed = SimulatedFeed(["ETH"], start_prices={"ETH": 1650.0},
                             seed=7, volatility=0.006)
        agent = Agent(make_config(), feed)
        state = agent.run(500)
        self.assertEqual(state.ticks, 500)
        self.assertGreater(state.orders_placed + state.orders_rejected, 0)
        # PnL can never breach the daily loss limit by more than one
        # position's stop-loss: the halt logic stops the run in time.
        self.assertGreaterEqual(agent.risk.state.daily_pnl(
            state.last_prices), -15.0)

    def test_kill_switch_agent_places_no_orders(self):
        feed = SimulatedFeed(["ETH"], start_prices={"ETH": 1650.0},
                             seed=7, volatility=0.006)
        agent = Agent(make_config(kill_switch=True), feed)
        agent.run(500)
        self.assertEqual(agent.state.orders_placed, 0)

    def test_feed_failure_pauses_instead_of_trading(self):
        class BrokenFeed:
            def next(self):
                from sentinel.market import PriceFeedError
                raise PriceFeedError("boom")

        agent = Agent(make_config(), BrokenFeed())
        agent.run(5)
        self.assertEqual(agent.state.feed_errors, 5)
        self.assertEqual(agent.state.orders_placed, 0)


if __name__ == "__main__":
    unittest.main()
