"""Shared fixtures: a small valid chain and a labeled card."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caliper import chain  # noqa: E402

STANDING_LABELS = {
    "experimental": True,
    "no_proven_edge": "Experimental — no proven edge.",
    "not_financial_advice": "Not financial advice.",
    "no_sizing": "No position sizing is published or implied.",
}


def build_chain(n: int = 4) -> list[str]:
    """Build ``n`` valid caliper.ledger.v1 rows as canonical NDJSON strings,
    chained per §3.3. Returns the served-line form (schema, seq, prev_hash, row,
    row_hash) exactly as ``/api/ledger`` would emit them."""
    import json

    lines: list[str] = []
    prev = chain.GENESIS_PREV_HASH
    for seq in range(1, n + 1):
        row = {"ticker": f"KXBTC15M-{seq:02d}", "offset": 120,
               "labels": STANDING_LABELS}
        row_hash = chain.compute_row_hash(prev, "caliper.ledger.v1", seq, row)
        served = {"schema": "caliper.ledger.v1", "seq": seq, "prev_hash": prev,
                  "row": row, "row_hash": row_hash}
        lines.append(json.dumps(served))
        prev = row_hash
    return lines


@pytest.fixture
def good_chain() -> list[str]:
    return build_chain(4)


@pytest.fixture
def card_edge() -> dict:
    return {
        "schema": "caliper.card.v1",
        "published_at": "2026-07-31T18:00:00Z",
        "stale_after_seconds": 90,
        "ticker": "KXBTC15M-25JUL31",
        "minutes_left": 3.2,
        "interpretation": {"headline": "EDGE", "headline_text": "book lags spot"},
        "maker_entry": {
            "state": "GO", "state_note": "offer clears the trigger, on-protocol",
            "lean": "UP 58%",
            "prices": [{"side": "UP", "join": 0.55, "maker_ev_c": 2.1,
                        "cross": 0.57, "taker_ev_study_c": -0.5}],
            "offer": {"side": "UP", "price": 0.55, "contracts": 7,
                      "p_win": 0.58, "promised_ev_c": 2.1, "entry_ceiling": 0.62},
            "blockers": [],
        },
        "market": {"yes_bid": 0.54, "yes_ask": 0.57, "market_mid": 0.555},
        "labels": STANDING_LABELS,
    }
