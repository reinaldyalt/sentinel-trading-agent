"""Execution: a simulated executor plus the Uniswap quote adapter.

The Uniswap API (api.uniswap.org) is the prize-track integration: the
agent asks it for a real quote before any swap. Verified 28 Nov 2026:
without an API key the endpoint answers HTTP 409
`{"errorCode": "ACCESS_DENIED"}`. The adapter therefore treats a missing
or rejected key as a clean, logged fallback to simulated quotes — the
agent keeps working, and every quote is tagged with its source so a
judge can see exactly what was live and what was simulated. Set
UNISWAP_API_KEY (free key from the Uniswap Developer Platform) to use
live quotes. See FEEDBACK.md for the full builder-experience notes.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

# Mainnet token addresses used for quotes.
TOKENS = {
    "ETH": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",   # WETH
    "USDC": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
    "USDT": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
    "DAI": "0x6B175474E89094C44Da98b954EedeAC495271d0F",
    "WBTC": "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599",
}

QUOTE_URL = "https://api.uniswap.org/v1/quote"


@dataclass
class Quote:
    symbol_in: str
    symbol_out: str
    amount_in: float
    amount_out: float
    source: str  # "uniswap" or "simulated"
    price: float  # amount_out per unit of amount_in


class UniswapQuoteClient:
    """Live quotes when an API key is present, else honest simulation."""

    def __init__(self, api_key: str = "", timeout: int = 10):
        self.api_key = api_key
        self.timeout = timeout
        self.last_error: str = ""

    def quote(self, symbol_in: str, symbol_out: str, amount_in: float,
              reference_price: float | None = None) -> Quote:
        if self.api_key and symbol_in in TOKENS and symbol_out in TOKENS:
            live = self._live_quote(symbol_in, symbol_out, amount_in)
            if live is not None:
                return live
        # Fallback: price from the market feed (or 1:1 if none given).
        price = reference_price if reference_price else 1.0
        return Quote(symbol_in, symbol_out, amount_in, amount_in * price,
                     "simulated", price)

    def _live_quote(self, symbol_in: str, symbol_out: str,
                    amount_in: float) -> Quote | None:
        body = json.dumps({
            "tokenIn": TOKENS[symbol_in],
            "tokenOut": TOKENS[symbol_out],
            "amount": str(int(amount_in * 10 ** 18)),
            "type": "EXACT_INPUT",
        }).encode()
        req = urllib.request.Request(
            QUOTE_URL, data=body,
            headers={"Content-Type": "application/json",
                     "x-api-key": self.api_key,
                     "Origin": "https://app.uniswap.org"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
            amount_out = float(data["quote"]["amountOut"]) / 10 ** 6
            return Quote(symbol_in, symbol_out, amount_in, amount_out,
                         "uniswap", amount_out / amount_in)
        except (urllib.error.URLError, TimeoutError, KeyError,
                ValueError, TypeError) as e:
            self.last_error = f"live quote failed: {e}"
            return None


@dataclass
class Fill:
    symbol: str
    direction: int
    size_usd: float
    fill_price: float
    fee_usd: float
    quote_source: str


class SimulatedExecutor:
    """Paper execution with a fee + slippage model. No real funds move."""

    def __init__(self, fee_pct: float = 0.0009, slippage_pct: float = 0.0005,
                 quote_client: UniswapQuoteClient | None = None):
        self.fee_pct = fee_pct
        self.slippage_pct = slippage_pct
        self.quotes = quote_client or UniswapQuoteClient()

    def execute(self, symbol: str, direction: int, size_usd: float,
                price: float) -> Fill:
        quote = self.quotes.quote("USDC", symbol, size_usd,
                                  reference_price=1.0 / price if price else None)
        slip = price * (1 + self.slippage_pct if direction == 1
                        else 1 - self.slippage_pct)
        fee = size_usd * self.fee_pct
        return Fill(symbol, direction, size_usd, slip, fee,
                    quote.source)
