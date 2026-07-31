"""``caliper`` command-line entrypoint (spec §4.1, §4.3).

Subcommands: ``card`` (render the live card), ``ledger`` (tail rows), ``verify``
(reproduce the hash chain), ``watch`` (poll the card and stream new rows,
verifying each). ``--json`` passes the raw API response through unmodified; there
is no ``--token`` flag — the token comes from the environment or config file only,
so it never lands in shell history.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from . import __version__, chain
from .card import render_card
from .client import ApiError, Client, TransientError, backoff_sleep
from .config import ConfigError, resolve


def _client(args) -> tuple[Client, object]:
    cfg = resolve(getattr(args, "url", None))
    return Client(cfg.url, cfg.token), cfg


def _emit_json(obj) -> None:
    json.dump(obj, sys.stdout)
    sys.stdout.write("\n")


# ---- subcommands --------------------------------------------------------
def cmd_card(args) -> int:
    client, cfg = _client(args)
    card = client.card()
    if args.json:
        _emit_json(card)
        return 0
    print(render_card(card, time.time(), cfg.stale_after_s))
    return 0


def cmd_ledger(args) -> int:
    client, _ = _client(args)
    lines = list(client.ledger_all(after_seq=args.after_seq))
    if args.json:
        for raw in lines:
            print(raw)
        return 0
    for raw in lines:
        row = json.loads(raw)
        r = row.get("row", {})
        print(f"seq {row.get('seq'):>6}  {r.get('ticker', '?'):>18}  "
              f"offset {r.get('offset')}")
    return 0


def cmd_verify(args) -> int:
    if args.file:
        with open(args.file, "rb") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        result = chain.verify_lines(lines)
        return _report_verify(result, head=None)

    client, _ = _client(args)
    lines = list(client.ledger_all())
    result = chain.verify_lines(lines)
    head = None
    try:
        head = client.head()
    except (ApiError, TransientError) as exc:
        print(f"WARN: could not fetch /api/chain/head: {exc}", file=sys.stderr)
    return _report_verify(result, head)


def _report_verify(result: chain.ChainResult, head) -> int:
    if not result.ok:
        where = (f"row seq {result.bad_seq}" if result.bad_seq is not None
                 else f"row {result.count}")
        print(f"CHAIN INVALID: broke at {where} — {result.reason}")
        print(f"verified {result.count} rows before the break.")
        return 1
    print(f"chain recomputes over {result.count} rows; "
          f"final hash {result.last_hash}")
    if head is None:
        print("VALID (offline): internally consistent; no head to compare.")
        return 0
    if result.count == 0 and head.get("row_count", 0) == 0:
        print("VALID: empty ledger, head at genesis.")
        return 0
    if head.get("row_hash") != result.last_hash:
        print("CHAIN INVALID: final hash != /api/chain/head "
              f"({head.get('row_hash')}). Server serves a different tail than "
              "it advertises.")
        return 1
    print(f"VALID: final hash equals /api/chain/head at seq {head.get('seq')} "
          f"({head.get('row_count', result.count)} rows).")
    return 0


def cmd_watch(args) -> int:
    """Poll the card and stream new ledger rows, verifying each row chains onto
    the previous one seen. A break prints a loud warning; under --strict it also
    exits non-zero. Honours the server cadence and backs off on transient errors.
    Ctrl-C exits cleanly (0)."""
    client, cfg = _client(args)
    cadence = args.interval or cfg.cadence_s
    prev_hash = chain.GENESIS_PREV_HASH
    next_seq = 0
    attempt = 0
    try:
        while True:
            try:
                card = client.card()
                if not args.no_clear and getattr(sys.stdout, "isatty", lambda: False)():
                    sys.stdout.write("\033[2J\033[H")
                print(render_card(card, time.time(), cfg.stale_after_s))
                new_rows = list(client.ledger_all(after_seq=next_seq))
                prev_hash, next_seq, broke = _stream_rows(
                    new_rows, prev_hash, next_seq)
                if broke and args.strict:
                    return 1
                attempt = 0
            except TransientError as exc:
                delay = backoff_sleep(attempt)
                print(f"transient: {exc} — backing off {delay:.0f}s",
                      file=sys.stderr)
                attempt += 1
                continue
            time.sleep(cadence)
    except KeyboardInterrupt:
        print("\nstopped.", file=sys.stderr)
        return 0


def _stream_rows(rows, prev_hash: str, next_seq: int):
    """Print + chain-check each new row. Returns (prev_hash, next_seq, broke)."""
    broke = False
    for raw in rows:
        row = json.loads(raw)
        seq = int(row.get("seq"))
        recomputed = chain.compute_row_hash(
            prev_hash, row.get("schema"), seq, row.get("row"))
        if row.get("prev_hash") != prev_hash:
            print(f"!! CHAIN BREAK at seq {seq}: prev_hash does not chain",
                  file=sys.stderr)
            broke = True
        elif recomputed != row.get("row_hash"):
            print(f"!! CHAIN BREAK at seq {seq}: row_hash does not recompute",
                  file=sys.stderr)
            broke = True
        else:
            r = row.get("row", {})
            print(f"+ seq {seq}  {r.get('ticker', '?')}  offset {r.get('offset')}")
        prev_hash = row.get("row_hash", prev_hash)
        next_seq = max(next_seq, seq)
    return prev_hash, next_seq, broke


# ---- parser -------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="caliper",
        description="Thin read-only client for the Caliper Markets public feed. "
                    "Experimental — no proven edge, not financial advice.")
    ap.add_argument("--version", action="version",
                    version=f"caliper {__version__}")
    ap.add_argument("--url", default=None,
                    help="base URL (else $CALIPER_URL or config.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_card = sub.add_parser("card", help="render the current live card")
    p_card.add_argument("--json", action="store_true",
                        help="print the raw API response unmodified")
    p_card.set_defaults(func=cmd_card)

    p_led = sub.add_parser("ledger", help="print published ledger rows")
    p_led.add_argument("--after-seq", type=int, default=0)
    p_led.add_argument("--json", action="store_true",
                       help="print raw NDJSON rows unmodified")
    p_led.set_defaults(func=cmd_ledger)

    p_ver = sub.add_parser("verify", help="reproduce and verify the hash chain")
    p_ver.add_argument("--file", default=None,
                       help="verify an offline NDJSON fixture instead of the API")
    p_ver.set_defaults(func=cmd_verify)

    p_watch = sub.add_parser("watch", help="poll the card and stream new rows")
    p_watch.add_argument("--interval", type=float, default=None,
                         help="poll seconds (else the server cadence)")
    p_watch.add_argument("--strict", action="store_true",
                         help="exit non-zero on a chain break")
    p_watch.add_argument("--no-clear", action="store_true",
                         help="do not clear the screen between polls")
    p_watch.set_defaults(func=cmd_watch)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    except ApiError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"file not found: {exc.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
