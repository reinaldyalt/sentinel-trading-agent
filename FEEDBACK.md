# Uniswap API — Builder Feedback

*Required for eligibility for the Uniswap Foundation prize at ETHGlobal
Agentic Markets. Written by Reinaldy Alaratte, Nov 28, 2026, from
building Sentinel (a guardrailed autonomous trading agent) against the
Uniswap API.*

## What I built with it

Sentinel asks the Uniswap API for a quote (`POST /v1/quote`,
`EXACT_INPUT`, WETH → USDC) before every simulated swap, so the price
the agent acts on comes from Uniswap rather than its own feed. The
quote adapter is in `sentinel/executor.py` (`UniswapQuoteClient`).

## What worked

- The quote request shape is simple and well documented: token
  addresses, amount in base units, `EXACT_INPUT`, and the response
  carries the quoted output amount directly.
- The endpoint is fast (sub-second from my location) and the error
  payload is a clean machine-readable `{"errorCode": "ACCESS_DENIED"}`.

## What didn't work

- **No key, no quotes.** Without an `x-api-key` the endpoint answers
  HTTP 409 `ACCESS_DENIED` — including for the `v1/quote` path that
  older docs and examples show as open. I verified this twice on
  Nov 28, 2026 (also on the `v2/ETH/token/...` read path). There is no
  degraded public tier: a builder cannot try a single quote before
  signing up.
- **The signup wall is the whole onboarding.** Getting a key means
  creating a Developer Platform account and an application first. For a
  hackathon, where the first hour decides whether an integration gets
  built at all, a self-serve key issued in minutes — or a low-rate
  unauthenticated tier for quotes only — would convert far more
  builders.

## Bugs hit

- None in the API itself once the key requirement was understood; the
  409 is consistent and deterministic, not flaky.

## Docs gaps

- The docs I found do not state prominently enough that **every**
  endpoint now requires a key; the older public quote examples still
  circulate and cost builders a debugging round-trip.
- A minimal `curl` example that includes the `x-api-key` header on the
  quote page itself would have saved that round-trip.

## What I wish existed

- A rate-limited anonymous quote tier (even 1 req/min) so agents can
  demo and tests can run in CI without a secret.
- A sandbox quote mode that returns realistic quotes for well-known
  pairs without touching key management.

## How Sentinel copes

Without a key, the adapter logs the denial and falls back to simulated
quotes, tagging each quote `uniswap` or `simulated` in the audit log so
a reviewer can always tell what was live. With `UNISWAP_API_KEY` set,
quotes come from the live endpoint. Nothing in the demo pretends a
simulated quote was live.
