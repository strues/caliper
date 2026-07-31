"""Terminal renderer: colour gating, stale, labels, suppression, no math (§4.2)."""

from __future__ import annotations

import ast
import io
from datetime import datetime, timezone
from pathlib import Path

from caliper import card as card_mod
from caliper.card import render_card

# 2026-07-31T18:00:30Z — 30s after the card's published_at (fresh at 90s stale).
_NOW = datetime(2026, 7, 31, 18, 0, 30, tzinfo=timezone.utc).timestamp()
_LATER = _NOW + 600  # 10 min later -> stale


def _noncolour_stream():
    s = io.StringIO()
    s.isatty = lambda: False  # type: ignore[attr-defined]
    return s


def test_no_ansi_when_piped(card_edge):
    out = render_card(card_edge, _NOW, stream=_noncolour_stream())
    assert "\033[" not in out


def test_no_ansi_with_no_color_env(card_edge, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    tty = io.StringIO()
    tty.isatty = lambda: True  # type: ignore[attr-defined]
    out = render_card(card_edge, _NOW, stream=tty)
    assert "\033[" not in out


def test_stale_card_renders_stale(card_edge):
    out = render_card(card_edge, _LATER, stream=_noncolour_stream())
    assert "STALE" in out
    assert "Do not act on it" in out


def test_labels_on_every_card(card_edge):
    out = render_card(card_edge, _NOW, stream=_noncolour_stream())
    assert "EXPERIMENTAL" in out
    assert "Not financial advice." in out
    assert "No position sizing" in out


def test_labels_even_on_no_card():
    out = render_card(None, _NOW, stream=_noncolour_stream())
    assert "NO CARD" in out
    assert "EXPERIMENTAL" in out


def test_edge_shows_lean(card_edge):
    out = render_card(card_edge, _NOW, stream=_noncolour_stream())
    assert "LEAN: UP 58%" in out


def test_no_edge_suppresses_side():
    c = {
        "schema": "caliper.card.v1", "published_at": "2026-07-31T18:00:00Z",
        "stale_after_seconds": 90, "ticker": "KXBTC15M",
        "interpretation": {"headline": "NO_EDGE", "headline_text": "priced fair"},
        "maker_entry": {"state": "WAIT", "state_note": "no offer",
                        "lean": "UP 58%", "blockers": []},
        "market": {}, "labels": {},
    }
    out = render_card(c, _NOW, stream=_noncolour_stream())
    assert "fairly priced" in out
    assert "LEAN: UP 58%" not in out  # side suppressed outside EDGE


def test_abstain_shows_blockers():
    c = {
        "schema": "caliper.card.v1", "published_at": "2026-07-31T18:00:00Z",
        "stale_after_seconds": 90, "ticker": "KXBTC15M",
        "interpretation": {"headline": "ABSTAIN", "headline_text": "stale spot"},
        "maker_entry": {"state": "ABSTAIN", "state_note": "inputs unusable",
                        "blockers": ["3.0m left is inside the study floor"]},
        "market": {}, "labels": {},
    }
    out = render_card(c, _NOW, stream=_noncolour_stream())
    assert "WHY NOT" in out
    assert "study floor" in out


def test_size_withheld_from_card_surface(card_edge):
    # offer.contracts is a study parameter, not shown on the terminal surface.
    out = render_card(card_edge, _NOW, stream=_noncolour_stream())
    assert "contracts" not in out.lower()
    assert "Size withheld" in out


# ---- the load-bearing assertion for §4.2 / §6.4.3 -----------------------
_FORMATTING_FUNCS = {"_cents", "_pct", "_ev", "_age_seconds", "_paint",
                     "_use_colour"}
# `+` is excluded: it is string/list concatenation here, and any real probability
# blend is a weighted sum (Mult) or an average (Div) — both still caught.
_ARITH = (ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)


def test_renderer_has_no_probability_arithmetic():
    """§4.2: 'the only math permitted is formatting.' Statically assert that no
    arithmetic BinOp exists in card.py outside the whitelisted formatting
    helpers — the renderer may format a probability, never compute one."""
    src = Path(card_mod.__file__).read_text()
    tree = ast.parse(src)

    offenders: list[str] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.stack: list[str] = []

        def visit_FunctionDef(self, node):
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        def visit_BinOp(self, node):
            if isinstance(node.op, _ARITH):
                fn = self.stack[-1] if self.stack else "<module>"
                if fn not in _FORMATTING_FUNCS:
                    offenders.append(f"{fn}:{node.lineno}")
            self.generic_visit(node)

    Visitor().visit(tree)
    assert not offenders, f"arithmetic outside formatting helpers: {offenders}"
