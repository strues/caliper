"""Chain verification: reproduces a valid chain, names a tampered row (§6.4.2)."""

from __future__ import annotations

import json

from caliper import chain


def test_valid_chain_recomputes(good_chain):
    result = chain.verify_lines(good_chain)
    assert result.ok
    assert result.count == 4
    # final hash equals the last row's row_hash
    assert result.last_hash == json.loads(good_chain[-1])["row_hash"]


def test_tampered_row_detected_at_exact_seq(good_chain):
    # Flip one digit in row 3's payload without recomputing its hash.
    row3 = json.loads(good_chain[2])
    row3["row"]["offset"] = 999
    good_chain[2] = json.dumps(row3)
    result = chain.verify_lines(good_chain)
    assert not result.ok
    assert result.bad_seq == 3
    assert "recompute" in result.reason


def test_broken_prev_hash_detected(good_chain):
    row2 = json.loads(good_chain[1])
    row2["prev_hash"] = "f" * 64
    good_chain[1] = json.dumps(row2)
    result = chain.verify_lines(good_chain)
    assert not result.ok
    assert result.bad_seq == 2
    assert "chain to the previous row" in result.reason


def test_genesis_is_sixtyfour_zeros():
    assert chain.GENESIS_PREV_HASH == "0" * 64
    assert len(chain.GENESIS_PREV_HASH) == 64
