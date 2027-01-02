"""Opt-in, in-memory observations. No serialization or effect on conversion."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.application.monetary_inventory import Evidence, Key, Match
    from app.application.movement_conservation import Candidate


@dataclass(frozen=True, slots=True, repr=False)
class Fact:
    """The caller supplies independent, stable occurrence keys, never an amount or a FITID."""
    key: object
    signed_cents: int | None
    date: str
    account: object
    description: str
    reference: str | None
    position: int | None = None
    page: int | None = None
    currency: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class Difference:
    key: object
    reason: str


def compare(expected, observed) -> tuple[Difference, ...]:
    """Check each posting, including compensating losses and switches within a day."""
    baseline = {}
    for row in expected:
        if row.key in baseline or row.signed_cents is None:
            raise ValueError("The reference must identify each signed occurrence")
        baseline[row.key] = row
    actual = defaultdict(list)
    for row in observed:
        actual[row.key].append(row)
    differences = []
    for key, before in baseline.items():
        rows = actual.pop(key, ())
        if not rows:
            differences.append(Difference(key, "lost"))
        if len(rows) > 1:
            differences.append(Difference(key, "duplicated"))
        for after in rows:
            if after.signed_cents is None:
                differences.append(Difference(key, "unsigned"))
            elif abs(before.signed_cents) != abs(after.signed_cents):
                differences.append(Difference(key, "amount"))
            elif before.signed_cents != after.signed_cents:
                differences.append(Difference(key, "sign"))
            if replace(before, signed_cents=after.signed_cents) != after:
                differences.append(Difference(key, "association"))
    differences.extend(Difference(key, "unexpected") for key in actual)
    return tuple(differences)


@dataclass(frozen=True, slots=True, repr=False)
class Event:
    code: str
    veto: bool
    page: int | None
    keys: tuple[Key, ...] = ()
    rows: tuple[Candidate, ...] = ()
    matches: tuple[Match, ...] = ()


@dataclass(slots=True, repr=False)
class Trace:
    items: tuple[Evidence, ...] = ()
    pages: frozenset[int] = frozenset()
    empty_pages: frozenset[int] = frozenset()
    events: list[Event] = field(default_factory=list)
    errors: int = 0
    outlines: list[Evidence] = field(default_factory=list)
    representations: list[tuple[str, str]] = field(default_factory=list)
    pinned: bool = False

    @property
    def evidence(self):
        # A second representation is a separate observation, never another
        # witness in the same graph. An explicit source pins the comparison.
        if len(self.representations) > 1 and not self.pinned:
            return ()
        return self.items or tuple(self.outlines)

    @property
    def first_veto(self):
        return next((event for event in self.events if event.veto), None)

    def gaps(self, page_count: int):
        """Empty is not proof of inactivity. Compare to an independent physical page count."""
        vector = {item.page for item in self.outlines} if not self.items else set()
        return frozenset(range(1, page_count + 1)).symmetric_difference(self.pages | vector) | (self.empty_pages - vector)

    def history(self, key):
        """Local decisions only. A page or document veto is not an individual cell veto."""
        return tuple(event for event in self.events if key in event.keys)


_active: ContextVar[Trace | None] = ContextVar("monetary_trace", default=None)


@contextmanager
def shadow(source=None):
    """Scope to one local, synchronous conversion. Dispose of the returned trace afterwards."""
    trace = Trace(pinned=source is not None)
    token = _active.set(trace)
    try:
        if source is not None:
            observe("source", source=source)
        yield trace
    finally:
        _active.reset(token)


def _candidate(i, row):
    from app.application.movement_conservation import Candidate

    tx = row.transaction
    return Candidate(i, "", tx.date, tx.description, tx.amount, False, row.external_reference_id, None,
                     row.running_balance, row.source_page, row.source_line, tuple(row.source_regions), None)


def observe(code, *, veto=False, page=None, cell=None, other=None, block=None, rows=(), source=None):
    """Only explicit decision sites call this. A missing observation never vetoes a result."""
    trace = _active.get()
    if trace is None:
        return
    try:
        from app.application.monetary_inventory import inventory, match_regions

        if source is not None:
            identity = (source.provider, source.document_hash)
            if identity not in trace.representations:
                trace.representations.append(identity)
            if not trace.pages:
                trace.items = inventory(source)
                trace.pages = frozenset(p.page_number for p in source.pages)
                trace.empty_pages = frozenset(p.page_number for p in source.pages if not p.words and not p.lines)
            return
        if block is not None:
            rows = tuple(_candidate(i, row) for i, row in enumerate(block, 1))
        else:
            rows = tuple(r for r in rows if r is not None)
        matches = match_regions(trace.evidence, rows) if rows else ()
        keys = tuple(m.key for m in matches if m.links)
        if cell is not None:
            ids = {cell.id, *getattr(cell, "word_ids", ())}
            if other is not None:
                ids.update((other.id, *getattr(other, "word_ids", ())))
            keys = tuple(a.key for a in trace.evidence if a.page == page and ids.intersection(a.source_ids))
        trace.events.append(Event(code, veto, page, keys, rows, matches))
    except Exception:
        # Diagnosis is incomplete. Never log source text or replace the parser's exception.
        trace.errors += 1


def observe_outline(region, line, text, control):
    """The vector decoder supplies a line rectangle, never a glyph-level box."""
    trace = _active.get()
    if trace is None:
        return
    try:
        from app.application.document_extraction_models import ExtractedLine, ExtractedPage, RawDocumentExtraction
        from app.application.monetary_inventory import inventory

        box = dict(left=region.left, top=region.top, width=region.width, height=region.height)
        # The decoder has validated the date and the single final money cell.
        # Its numeric neighbour is a separate identifier, never a thousands group.
        amount = text.rsplit(" ", 1)[-1]
        item = ExtractedLine(f"outline-{region.page}-{line}", region.page, line, amount, bbox=box)
        page = ExtractedPage(region.page, [item])
        evidence, = inventory(RawDocumentExtraction("outline", "", [page], {}))
        trace.outlines.append(replace(
            evidence, line=line, text=text, span=(len(text) - len(amount), len(text)),
            dates=(text.split(" ", 1)[0],), role="position" if control else "posting",
        ))
    except Exception:
        trace.errors += 1
