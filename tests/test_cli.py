"""CLI behaviour: 401 actionable, --json passthrough, verify exits, no --token."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout, redirect_stderr

import pytest

from caliper import cli
from caliper.client import ApiError


def test_no_token_flag_exists():
    """§4.1: a token must never appear in argv. The parser has no --token."""
    parser = cli.build_parser()
    actions = {a.option_strings[0] for a in parser._actions if a.option_strings}
    for card_sub in ("--token",):
        assert card_sub not in actions
    # and each subparser likewise
    with pytest.raises(SystemExit):
        parser.parse_args(["card", "--token", "abc"])


def test_401_prints_actionable_message_not_traceback(monkeypatch):
    def boom(self):
        raise ApiError("401 Unauthorized — the server rejected the access token.\n"
                       "Set a valid CALIPER_TOKEN ...")
    monkeypatch.setattr("caliper.client.Client.card", boom)
    monkeypatch.setenv("CALIPER_URL", "https://example.test")
    err = io.StringIO()
    with redirect_stderr(err):
        rc = cli.main(["card"])
    assert rc == 2
    assert "401 Unauthorized" in err.getvalue()
    assert "Traceback" not in err.getvalue()


def test_json_passthrough_unmodified(monkeypatch, card_edge):
    monkeypatch.setattr("caliper.client.Client.card", lambda self: card_edge)
    monkeypatch.setenv("CALIPER_URL", "https://example.test")
    out = io.StringIO()
    with redirect_stdout(out):
        rc = cli.main(["card", "--json"])
    assert rc == 0
    assert json.loads(out.getvalue()) == card_edge  # byte-for-byte object identity


def test_verify_file_good(tmp_path, good_chain):
    fixture = tmp_path / "ledger.ndjson"
    fixture.write_text("\n".join(good_chain) + "\n")
    out = io.StringIO()
    with redirect_stdout(out):
        rc = cli.main(["verify", "--file", str(fixture)])
    assert rc == 0
    assert "VALID" in out.getvalue()


def test_verify_file_tampered(tmp_path, good_chain):
    row2 = json.loads(good_chain[1])
    row2["row"]["offset"] = 777
    good_chain[1] = json.dumps(row2)
    fixture = tmp_path / "tampered.ndjson"
    fixture.write_text("\n".join(good_chain) + "\n")
    out = io.StringIO()
    with redirect_stdout(out):
        rc = cli.main(["verify", "--file", str(fixture)])
    assert rc == 1
    assert "CHAIN INVALID" in out.getvalue()
    assert "seq 2" in out.getvalue()


def test_missing_url_is_actionable(monkeypatch):
    monkeypatch.delenv("CALIPER_URL", raising=False)
    monkeypatch.delenv("CALIPER_TOKEN", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", "/nonexistent-caliper-test")
    err = io.StringIO()
    with redirect_stderr(err):
        rc = cli.main(["card"])
    assert rc == 2
    assert "no server URL" in err.getvalue()
