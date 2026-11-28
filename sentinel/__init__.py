"""Sentinel — a guardrailed autonomous trading agent.

The agent watches a price feed, forms a view with a small rule-based
strategy, and only acts when every hard guardrail passes. It never trades
with real money: execution is simulated by default, and the Uniswap quote
adapter degrades transparently to simulated quotes when no API key is set.
"""

from .config import Config, load_config
from .agent import Agent, AgentState

__all__ = ["Config", "load_config", "Agent", "AgentState"]
__version__ = "0.1.0"
