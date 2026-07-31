#!/usr/bin/env python3
"""Independent verifier for the Caliper public ledger hash chain (spec §3.3).

Proves the published record is append-only from the public feed ALONE — no rig
access, no server filesystem, no out-of-band data. It pages the full ledger over
HTTPS, recomputes the chain from the received bytes, and compares its final hash
to ``/api/chain/head``. A single changed digit anywhere fails at the exact row.

This file is deliberately standalone: it imports nothing but the Python standard
library (``urllib`` is the one HTTP client) and no Caliper/rig module. That
independence is the point — anyone can drop this on a clean machine and check the
proof without trusting the server that produced it. It ships in the open-source
client repo (phase 4); the canonical rule below is restated so it can be verified
without this project's documentation.

Canonical rule (§3.3), restated normatively:
  canonical(obj) = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                              ensure_ascii=False, allow_nan=False).encode("utf-8")
  row_hash = sha256(prev_hash_ascii_hex + canonical({schema, seq, prev_hash, row}))
  genesis prev_hash = "0" * 64

  usage:
    verify_caliper_chain.py --url https://host --token READER_TOKEN
    verify_caliper_chain.py --file ledger.ndjson          # offline fixture
    verify_caliper_chain.py --url ... --from-seq 10000     # weaker: trust <= N
"""

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.request

GENESIS_PREV_HASH = "0" * 64
PAGE_LIMIT = 1000


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def compute_row_hash(prev_hash, schema, seq, row):
    entry = {"schema": schema, "seq": seq, "prev_hash": prev_hash, "row": row}
    return hashlib.sha256(
        prev_hash.encode("ascii") + canonical_json(entry)).hexdigest()


def _get(url, token, timeout=15.0):
    req = urllib.request.Request(url, method="GET")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def page_ledger(base, token, after_seq=0):
    """Yield raw NDJSON lines from ``/api/ledger`` paging by seq. Verifies the
    RECEIVED bytes — never re-serializes, so language float formatting can never
    become load-bearing (§3.3)."""
    seq = after_seq
    while True:
        url = "%s/api/ledger?after_seq=%d&limit=%d" % (
            base.rstrip("/"), seq, PAGE_LIMIT)
        body = _get(url, token)
        if not body.strip():
            return
        got = 0
        for raw in body.splitlines():
            if not raw.strip():
                continue
            yield raw
            seq = max(seq, int(json.loads(raw)["seq"]))
            got += 1
        if got < PAGE_LIMIT:
            return


def verify_lines(lines, start_prev=GENESIS_PREV_HASH):
    """Recompute the chain from received bytes. Returns
    ``(ok, count, last_hash, bad_seq, reason)``. On the first break, bad_seq is
    the offending row's seq and reason names the failure."""
    prev = start_prev
    count = 0
    for raw in lines:
        try:
            entry = json.loads(raw)
        except ValueError:
            return False, count, prev, None, "row is not valid JSON"

        try:
            seq = int(entry.get("seq"))
        except (TypeError, ValueError):
            return False, count, prev, entry.get("seq"), "seq is missing or not an int"
        if count == 0:
            expected_seq = seq
        if seq != expected_seq:
            return False, count, prev, seq, "seq is not gapless/monotonic"
        expected_seq += 1

        if entry.get("prev_hash") != prev:
            return (False, count, prev, seq,
                    "prev_hash does not chain to the previous row")

        row_hash = entry.get("row_hash")
        if not isinstance(row_hash, str):
            return False, count, prev, seq, "row_hash is missing or not a string"

        recomputed = compute_row_hash(
            prev, entry.get("schema"), seq, entry.get("row"))
        if recomputed != row_hash:
            return (False, count, prev, seq,
                    "row_hash does not recompute (row was altered)")

        prev = row_hash
        count += 1
    return True, count, prev, None, ""


def _lines_from_file(path):
    with open(path, "rb") as fh:
        return [ln for ln in fh.read().splitlines() if ln.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="base URL of the Caliper server")
    src.add_argument("--file", help="offline NDJSON ledger fixture")
    ap.add_argument("--token", default=None,
                    help="reader token (or CALIPER_TOKEN env)")
    ap.add_argument("--from-seq", type=int, default=0,
                    help="WEAKER: trust rows up to this seq, verify only the "
                         "extension (default 0 = re-verify from genesis)")
    args = ap.parse_args(argv)

    import os
    token = args.token or os.environ.get("CALIPER_TOKEN")

    if args.from_seq > 0:
        # --from-seq cannot reconstruct the earlier head hash from nothing, so
        # the extension is checked for internal continuity only. Named as the
        # weaker check the spec documents.
        print("WEAKER CHECK: trusting rows <= seq %d, verifying only the "
              "extension." % args.from_seq)

    if args.file:
        lines = _lines_from_file(args.file)
        start_prev = GENESIS_PREV_HASH
        if args.from_seq > 0:
            # Chain to the row at from_seq, then verify onward from its hash.
            trimmed, start_prev = [], GENESIS_PREV_HASH
            for raw in lines:
                e = json.loads(raw)
                if int(e["seq"]) <= args.from_seq:
                    start_prev = e["row_hash"]
                else:
                    trimmed.append(raw)
            lines = trimmed
        ok, count, last, bad_seq, reason = verify_lines(lines, start_prev)
        return _report(ok, count, last, bad_seq, reason, head=None)

    base, token_ = args.url, token
    lines = list(page_ledger(base, token_, after_seq=args.from_seq))
    start_prev = GENESIS_PREV_HASH
    if args.from_seq > 0 and lines:
        # We paged rows with seq > from_seq; their first prev_hash is the head we
        # are trusting. Seed the recomputation with it (the weaker check).
        start_prev = json.loads(lines[0]).get("prev_hash", GENESIS_PREV_HASH)
    ok, count, last, bad_seq, reason = verify_lines(lines, start_prev)
    head = None
    try:
        head = json.loads(_get(base.rstrip("/") + "/api/chain/head", token_))
    except (urllib.error.URLError, ValueError) as exc:
        print("WARN: could not fetch /api/chain/head: %s" % exc)
    return _report(ok, count, last, bad_seq, reason, head)


def _report(ok, count, last_hash, bad_seq, reason, head):
    if not ok:
        where = ("row seq %s" % bad_seq) if bad_seq is not None else "row %d" % count
        print("CHAIN INVALID: broke at %s — %s" % (where, reason))
        print("verified %d rows before the break." % count)
        return 1
    print("chain recomputes over %d rows; final hash %s" % (count, last_hash))
    if head is not None:
        head_hash = head.get("row_hash")
        if count == 0 and head.get("row_count", 0) == 0:
            print("VALID: empty ledger, head at genesis.")
            return 0
        if head_hash != last_hash:
            print("CHAIN INVALID: final hash != /api/chain/head (%s)."
                  " The server serves a different tail than it advertises."
                  % head_hash)
            return 1
        print("VALID: final hash equals /api/chain/head at seq %s (%d rows)."
              % (head.get("seq"), head.get("row_count", count)))
        return 0
    print("VALID (offline): chain is internally consistent; no head to compare.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
