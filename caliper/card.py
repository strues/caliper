"""Terminal renderer for a caliper.card.v1 (spec §3.1, §4.2).

This module contains NO probability arithmetic. It reads fields the server already
decided (state, lean, EVs, blockers) and formats them; the only math permitted is
formatting — cents = round(p * 100), a percentage, a signed EV. It never blends,
never compares probabilities, never derives a side. That is what makes the client
publishable open-source: the decision lives on the rig, the client only shows it.

Presentation rules mirror the server's index render (§147-176):
- Lead with the interpretation headline, never a probability.
- Show the LEAN (side + probability) only when the headline is EDGE.
- NO_EDGE / PRICED_AGAINST print "fairly priced — nothing to do"; ABSTAIN falls
  through to the blockers ("WHY NOT").
- The standing EXPERIMENTAL labels print on every card.
- A stale card renders a loud STALE banner.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

# ANSI colours, gated by _use_colour(). Formatting only — never semantics.
_C = {"red": "31", "green": "32", "yellow": "33", "cyan": "36",
      "grey": "90", "bold": "1"}
_STATE_COLOUR = {"GO": "green", "WARN": "yellow", "WAIT": "cyan",
                 "ABSTAIN": "grey"}


def _use_colour(stream=None) -> bool:
    """Colour only on a real tty with NO_COLOR unset (no-color.org convention)."""
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR") is not None:
        return False
    return bool(getattr(stream, "isatty", lambda: False)())


def _paint(text: str, colour: str, on: bool) -> str:
    if not on or colour not in _C:
        return text
    return f"\033[{_C[colour]}m{text}\033[0m"


# ---- formatting helpers (the only math permitted) -----------------------
def _cents(p: object) -> str:
    try:
        return f"{round(float(p) * 100)}¢"
    except (TypeError, ValueError):
        return "—"


def _pct(p: object) -> str:
    try:
        return f"{round(float(p) * 100)}%"
    except (TypeError, ValueError):
        return "—"


def _ev(v: object) -> str:
    try:
        return f"{float(v):+.1f}¢"
    except (TypeError, ValueError):
        return "—"


def _age_seconds(published_at: object, now_epoch: float) -> float | None:
    if not isinstance(published_at, str):
        return None
    try:
        ts = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return now_epoch - ts.timestamp()


def _labels_line(labels: dict, on: bool) -> str:
    lab = labels or {}
    parts = [
        lab.get("no_proven_edge", "Experimental — no proven edge."),
        lab.get("not_financial_advice", "Not financial advice."),
        lab.get("no_sizing", "No position sizing is published or implied."),
    ]
    head = _paint("EXPERIMENTAL", "yellow", on)
    return head + " · " + " · ".join(parts)


def _headline_lines(interp: dict, maker: dict, on: bool) -> list[str]:
    headline = str(interp.get("headline", "ABSTAIN")).upper()
    tag = _paint(headline, "bold", on)
    out = [f"{tag}  {interp.get('headline_text', '')}".rstrip()]
    if headline == "EDGE":
        lean = maker.get("lean")
        if lean:
            out.append("LEAN: " + str(lean))
    elif headline in {"NO_EDGE", "PRICED_AGAINST"}:
        out.append("Market fairly priced — our number agrees. Nothing to do.")
    return out


def _state_line(maker: dict, on: bool) -> str:
    state = str(maker.get("state", "ABSTAIN")).upper()
    colour = _STATE_COLOUR.get(state, "cyan")
    note = maker.get("state_note", "")
    return f"STATE {_paint(state, colour, on)}  {note}".rstrip()


def _prices_lines(maker: dict) -> list[str]:
    rows = maker.get("prices") or []
    if not rows:
        return []
    out = ["PRICES  side  join  makerEV  cross  takerEV"]
    for r in rows:
        out.append("        {side:>4}  {join:>4}  {mev:>6}  {cross:>4}  {tev:>6}".format(
            side=str(r.get("side", "?")),
            join=_cents(r.get("join")), mev=_ev(r.get("maker_ev_c")),
            cross=_cents(r.get("cross")), tev=_ev(r.get("taker_ev_study_c"))))
    return out


def _market_line(market: dict) -> str:
    m = market or {}
    return ("MARKET  bid {bid} / ask {ask} / mid {mid}").format(
        bid=_cents(m.get("yes_bid")), ask=_cents(m.get("yes_ask")),
        mid=_cents(m.get("market_mid")))


def _offer_lines(maker: dict) -> list[str]:
    offer = maker.get("offer")
    if not offer:
        return []
    # Position size (offer.contracts) is a study parameter and is NOT shown on the
    # human surface (§6.2.4); it stays in --json for the record.
    return [
        "OFFER   side {side} · rest {price} · p(win) {pw} · EV {ev} · ceil {ceil}".format(
            side=offer.get("side"), price=_cents(offer.get("price")),
            pw=_pct(offer.get("p_win")), ev=_ev(offer.get("promised_ev_c")),
            ceil=_cents(offer.get("entry_ceiling"))),
        "        Study parameter, not a recommendation. Size withheld.",
    ]


def _blockers_lines(maker: dict) -> list[str]:
    blk = maker.get("blockers") or []
    if not blk:
        return []
    return ["WHY NOT"] + [f"  - {b}" for b in blk]


def render_card(card: dict | None, now_epoch: float,
                default_stale: int = 90, stream=None) -> str:
    """Render a card to a plain string. ``stream`` decides colour (tty + NO_COLOR);
    pass a non-tty stream or set NO_COLOR for clean piped output."""
    on = _use_colour(stream)
    if card is None:
        return "\n".join([
            _paint("NO CARD", "grey", on),
            "Waiting for the first published block.",
            _labels_line({}, on),
        ])

    interp = card.get("interpretation") or {}
    maker = card.get("maker_entry") or {}
    lines: list[str] = []

    stale_after = card.get("stale_after_seconds", default_stale)
    age = _age_seconds(card.get("published_at"), now_epoch)
    if age is not None and age > float(stale_after):
        lines.append(_paint(
            f"STALE — this card is {int(age)}s old "
            f"(refreshes every {int(stale_after)}s). Do not act on it.",
            "red", on))

    tkr = card.get("ticker") or "?"
    mins = card.get("minutes_left")
    mins_s = f"{mins}m left" if mins is not None else ""
    lines.append(f"{tkr}  {mins_s}".rstrip())
    lines.extend(_headline_lines(interp, maker, on))
    lines.append(_state_line(maker, on))
    lines.append(_market_line(card.get("market") or {}))
    lines.extend(_prices_lines(maker))
    lines.extend(_offer_lines(maker))
    lines.extend(_blockers_lines(maker))
    lines.append(_labels_line(card.get("labels") or {}, on))
    return "\n".join(lines)
