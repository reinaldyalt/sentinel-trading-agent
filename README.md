# Sentinel — Guardrailed Autonomous Trading Agent

An autonomous agent that trades onchain markets with hard guardrails it
cannot override: position caps, a daily loss limit, take-profit /
stop-loss on every position, and a kill switch. It watches live prices,
forms a view with an inspectable rule-based strategy, asks the Uniswap
API for a real quote before any swap, and writes every decision to an
append-only audit log.

Built for **ETHGlobal Agentic Markets** (Dec 3–10, 2026), targeting the
**Uniswap Foundation — Best Uniswap API integration** prize.

> Simulated execution only. No real funds move, no mainnet transactions.
> The agent is a research and demo system: past simulated performance
> says nothing about future results.

## Why guardrails first

Most trading agents fail the same way: one bad loop, one oversized
order, one day of losses that wipes the account. Sentinel inverts the
usual design — the strategy is deliberately simple and transparent, and
all the engineering goes into the limits around it:

- **Max position size** ($20 of $100 simulated capital by default)
- **Max open positions** (3) and one position per symbol
- **Daily loss limit** ($5): the run halts the moment it is breached
- **Take-profit 6% / stop-loss 3%** on every position, checked each tick
- **Kill switch** (`SENTINEL_KILL_SWITCH=1` or config): observe-only mode
- **Feed failure = pause**, never trade on stale data

Every rejection carries a machine-readable reason and lands in the audit
log, so a bad day is explainable tick by tick.

## Quick start

```bash
python3 demo.py --steps 500        # simulated feed, reproducible (seed 7)
python3 demo.py --steps 500 --live # live CoinGecko prices, execution still simulated
open runs/demo/dashboard.html      # run dashboard
```

Requirements: Python 3.10+, standard library only — no dependencies to
install.

```bash
python3 -m unittest discover -s tests   # 23 tests, incl. negative controls
```

## How it works

```
CoinGecko / simulated feed ──> SignalEngine (fast/slow MA, volatility-normalised)
        │                              │
        │                              ▼
        │                     Guardrails.check_order()
        │                      (size, count, symbol, daily loss,
        │                       capital, kill switch)
        │                              │
        │                              ▼
        │                     Uniswap quote ──> SimulatedExecutor
        │                      (live with UNISWAP_API_KEY,
        │                       transparent simulated fallback)
        │                              │
        └──────── audit.jsonl ◄────────┘   (every decision, one JSON line)
```

- `sentinel/market.py` — `SimulatedFeed` (deterministic random walk)
  and `CoinGeckoFeed` (public API, no key, fails loudly on errors).
- `sentinel/strategy.py` — momentum + mean-reversion, z-scored against
  realised volatility so thresholds hold in quiet and wild markets.
- `sentinel/guardrails.py` — the hard limits and position bookkeeping.
- `sentinel/executor.py` — paper execution with fee + slippage, and the
  Uniswap quote adapter.
- `sentinel/agent.py` — the loop: exits first (TP/SL), then signals,
  then guarded orders.
- `sentinel/dashboard.py` — renders `dashboard.html` from the audit log.

## Configuration

Copy `config.example.json` and pass `--config`. All values are
validated at startup; invalid configuration raises instead of being
silently clamped. Environment overrides: `UNISWAP_API_KEY` (live
Uniswap quotes), `SENTINEL_KILL_SWITCH=1` (halt trading).

## Uniswap integration

The agent requests a quote from `api.uniswap.org/v1/quote` before every
simulated swap. Verified Nov 28, 2026: the endpoint answers HTTP 409
`{"errorCode": "ACCESS_DENIED"}` without an API key. Sentinel treats
that as a clean, logged fallback to simulated quotes — the demo keeps
running and every quote is tagged `uniswap` or `simulated` so it is
always clear what was live. Set `UNISWAP_API_KEY` (free key from the
Uniswap Developer Platform) to use live quotes. Full builder-experience
notes: [`FEEDBACK.md`](FEEDBACK.md) (required for prize eligibility).

## Demo results (reproducible)

`python3 demo.py --steps 500` (seed 7, ETH):

| Metric | Value |
|---|---|
| Ticks | 500 |
| Signals acted on | 343 |
| Orders placed | 10 |
| Orders rejected by guardrails | 333 |
| Exits (TP/SL) | 9 |
| Realised PnL | −$0.34 |
| Daily PnL | −$0.29 |

The point is not the PnL — it is that 333 attempted orders were stopped
by the guardrails, mostly the one-position-per-symbol rule, and the run
never came close to its loss limit.

## Project layout

```
sentinel/          agent, strategy, guardrails, executor, feeds, audit
tests/             23 unit tests incl. negative controls for every guardrail
demo.py            demo runner (simulated or --live prices)
config.example.json
FEEDBACK.md        Uniswap API builder feedback
runs/demo/         sample audit log + dashboard from the demo run
```

## License

MIT — see [LICENSE](LICENSE).
