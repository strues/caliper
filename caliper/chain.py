"""The append-only hash-chain rule (spec §3.3), restated for independent check.

This module is deliberately self-contained: standard library only, no Caliper or
rig import. Anyone can read it and confirm the published record cannot be rewritten
without the head hash changing. It is byte-for-byte the same rule the server
enforces and the rig-side ``verify_caliper_chain.py`` applies.

Canonical rule (§3.3), normative:
  canonical(obj) = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                              ensure_ascii=False, allow_nan=False).encode("utf-8")
  entry          = {schema, seq, prev_hash, row}
  row_hash       = sha256(prev_hash_ascii_hex + canonical(entry)).hexdigest()
  genesis prev_hash = "0" * 64

The verifier parses each NDJSON row and recomputes the hash using the canonical JSON
rule above; it does not trust the row_hash field.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

GENESIS_PREV_HASH = "0" * 64


def canonical_json(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def compute_row_hash(prev_hash: str, schema: object, seq: object,
                     row: object) -> str:
    entry = {"schema": schema, "seq": seq, "prev_hash": prev_hash, "row": row}
    return hashlib.sha256(
        prev_hash.encode("ascii") + canonical_json(entry)).hexdigest()


@dataclass(frozen=True)
class ChainResult:
    ok: bool
    count: int
    last_hash: str
    bad_seq: object  # int | None
    reason: str


def verify_lines(lines, start_prev: str = GENESIS_PREV_HASH) -> ChainResult:
    """Recompute the chain from received NDJSON bytes/str lines. On the first
    break, ``bad_seq`` is the offending row's seq and ``reason`` names it."""
    prev = start_prev
    count = 0
    for raw in lines:
        try:
            entry = json.loads(raw)
        except ValueError:
            return ChainResult(False, count, prev, None, "row is not valid JSON")
        seq = entry.get("seq")
        if entry.get("prev_hash") != prev:
            return ChainResult(False, count, prev, seq,
                               "prev_hash does not chain to the previous row")
        recomputed = compute_row_hash(prev, entry.get("schema"), seq,
                                      entry.get("row"))
        row_hash = entry.get("row_hash")
        if not isinstance(row_hash, str):
            return ChainResult(False, count, prev, seq, "row_hash missing or not a string")
        if recomputed != row_hash:
            return ChainResult(False, count, prev, seq,
                               "row_hash does not recompute (row was altered)")
        prev = row_hash
        count += 1
    return ChainResult(True, count, prev, None, "")
