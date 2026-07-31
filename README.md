# caliper-client

A thin, read-only client for the **Caliper Markets** public feed. It fetches the
current forecast card and the append-only ledger over HTTPS, **verifies the hash
chain from the public feed alone**, and renders the result in your terminal.

It contains **zero signal logic** — no model, no calibration, no strategy. It
fetches, verifies, and formats. The secret is the signal, not the client, which
is exactly why this client is open-source: everything it can show, a tester has
already been shown.

> **Experimental — no proven edge. Not financial advice. No position sizing is
> published or implied.** These labels ride on every card the server emits, and
> the client refuses to hide them.

## Install

```
pipx install caliper-client
# or from source:
pipx install git+https://github.com/strues/caliper-client
```

Standard library only — no third-party runtime dependency, so it installs on a
clean machine with nothing but CPython ≥ 3.11.

## Configure

The client never takes a token on the command line (it would land in your shell
history and `ps`). Provide it by environment or config file:

```
export CALIPER_URL=https://<your-caliper-host>
export CALIPER_TOKEN=<your invite token>
```

or `~/.config/caliper/config.toml`:

```toml
[caliper]
url = "https://<your-caliper-host>"
token = "<your invite token>"
cadence_seconds = 20
stale_after_seconds = 90
```

## Use

```
caliper card              # render the current live card
caliper card --json       # the raw API response, unmodified
caliper ledger            # print published ledger rows
caliper verify            # reproduce the whole chain from the public feed
caliper verify --file ledger.ndjson   # verify an offline fixture
caliper watch             # poll the card and stream new rows, verifying each
caliper watch --strict    # exit non-zero on any chain break
```

## The append-only chain rule (restated so you can verify it independently)

The public ledger is a hash chain. Each row commits to the one before it, so no
published row can be edited or deleted without the head hash changing. The rule,
verbatim — you do not need this repository or the server to check it:

```
canonical(obj) = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=False, allow_nan=False).encode("utf-8")
entry          = {schema, seq, prev_hash, row}
row_hash       = sha256(prev_hash_ascii_hex + canonical(entry)).hexdigest()
genesis prev_hash = "0" * 64
```

`caliper verify` recomputes every row's `row_hash` using the canonical JSON rule above,
checks that each row's `prev_hash` equals the previous row's `row_hash`, then
compares the final hash to `GET /api/chain/head`. A single changed digit anywhere
fails at that exact row.

Corrections are appends (`supersedes_seq`), never edits. A chain that can be
rewritten is theatre.

## License

MIT. See `LICENSE`.
