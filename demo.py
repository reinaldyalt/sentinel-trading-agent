"""Demo entry point: run Sentinel on a simulated feed and print a summary.

Usage:
    python demo.py [--steps 500] [--config config.example.json]
                  [--live] [--out-dir runs/demo]

--live switches the price feed to CoinGecko (still simulated execution).
Without --live the feed is deterministic, so the demo is reproducible.
Outputs: audit.jsonl + dashboard.html in the output directory.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sentinel.agent import Agent  # noqa: E402
from sentinel.audit import AuditLog  # noqa: E402
from sentinel.config import load_config  # noqa: E402
from sentinel.dashboard import build as build_dashboard  # noqa: E402
from sentinel.market import CoinGeckoFeed, SimulatedFeed  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Run the Sentinel demo.")
    p.add_argument("--steps", type=int, default=500)
    p.add_argument("--config", default=None)
    p.add_argument("--live", action="store_true",
                   help="use live CoinGecko prices (execution stays simulated)")
    p.add_argument("--out-dir", default="runs/demo")
    args = p.parse_args()

    cfg = load_config(args.config)
    os.makedirs(args.out_dir, exist_ok=True)
    audit_path = os.path.join(args.out_dir, "audit.jsonl")

    if args.live:
        feed = CoinGeckoFeed(cfg.symbols)
        print("feed: live CoinGecko prices (execution simulated)")
    else:
        feed = SimulatedFeed(cfg.symbols, start_prices={"ETH": 1650.0,
                                                        "BTC": 90000.0},
                             seed=7, volatility=0.006)
        print("feed: simulated (seed 7, reproducible)")

    with AuditLog(audit_path) as audit:
        agent = Agent(cfg, feed, audit)
        agent.run(args.steps)
        summary = agent.summary()
        summary["quote_mode"] = ("uniswap-live" if cfg.uniswap_api_key
                                 else "simulated (no UNISWAP_API_KEY)")
    dashboard_path = os.path.join(args.out_dir, "dashboard.html")
    build_dashboard(summary, audit_path, dashboard_path)

    print(json.dumps(summary, indent=2))
    print(f"audit:     {audit_path}")
    print(f"dashboard: {dashboard_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
