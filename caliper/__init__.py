"""Caliper Markets thin client (spec §4).

Zero signal logic. It fetches the published card and ledger over HTTPS, verifies
the append-only hash chain from the public feed alone, and formats the result for
a terminal. The secret is the signal, not the client — which is exactly why this
package can be open-source: a compromised client leaks only numbers already
published to testers.

The public record is EXPERIMENTAL, carries no proven edge, is not financial
advice, and publishes no position sizing. Those labels ride on every card and are
printed on every render (§5.3).
"""

__version__ = "0.1.0"
