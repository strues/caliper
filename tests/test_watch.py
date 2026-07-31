"""Streaming chain-check and backoff (§4.3)."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout, redirect_stderr

from caliper import chain
from caliper.cli import _stream_rows
from caliper.client import backoff_sleep


def test_stream_rows_accepts_valid_chain(good_chain):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        prev, next_seq, broke = _stream_rows(
            good_chain, chain.GENESIS_PREV_HASH, 0)
    assert not broke
    assert next_seq == 4
    assert prev == json.loads(good_chain[-1])["row_hash"]
    assert "CHAIN BREAK" not in err.getvalue()


def test_stream_rows_flags_break(good_chain):
    tampered = json.loads(good_chain[2])
    tampered["row"]["offset"] = 111
    good_chain[2] = json.dumps(tampered)
    err = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(err):
        _prev, _seq, broke = _stream_rows(good_chain, chain.GENESIS_PREV_HASH, 0)
    assert broke
    assert "CHAIN BREAK at seq 3" in err.getvalue()


def test_backoff_is_bounded_and_grows():
    recorded: list[float] = []
    d0 = backoff_sleep(0, sleep=recorded.append)
    d5 = backoff_sleep(5, sleep=recorded.append)
    assert d0 == 2.0
    assert d5 == 60.0  # capped
    assert recorded == [2.0, 60.0]
