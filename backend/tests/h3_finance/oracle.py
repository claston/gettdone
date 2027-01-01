"""References precede rendering. Never infer a posting from the reader's output."""

import unicodedata
from collections import Counter
from dataclasses import dataclass

# The codes are stable. Origins, scope and preconditions are in docs/h3-finance.md.
CATALOG = {
    "PF01": "Efetivação financeira",
    "PF02": "Venda e liquidação",
    "PF03": "Estorno efetivado",
    "PF04": "Neutralidade da apresentação",
    "PF05": "Autoridade das colunas",
    "PF06": "Fronteira de seção",
    "PF07": "Isolamento de contas",
    "PF08": "Titular e contraparte",
    "PF09": "Associação de atributos",
    "PF10": "Multiplicidade",
    "PF11": "Autoridade da recomendação",
    "PF12": "Ambiguidade material",
    "PF13": "Conservação da interpretação até a prévia",
    "PF14": "Disponibilidade de operações independentes",
    "PF15": "Abertura não é recebimento",
    "PF16": "Valor movimentado e saldo de linha",
    "PF17": "Direção explícita prevalece sobre histórico",
    "PF18": "Posição patrimonial não é fluxo",
    "PF19": "Vínculo entre histórico, referência e valor",
    "PF20": "Cobertura da origem até a prévia",
    "PF21": "Conservação do escopo financeiro dos saldos",
    "PF22": "Saldos publicados na entrega e na regeneração",
    "PF23": "Fidelidade dos movimentos e conferência independente dos intervalos",
    "PF24": "Invariância financeira e documental à paginação",
    "PF25": "Separação de períodos na mesma seção complementar",
    "PF26": "Preservação das restrições financeiras entre rotas de leitura",
    "PF27": "Pertencimento da célula monetária por ocorrência",
    "PF28": "Integridade do valor e concordância da direção na origem",
    "PF29": "Autoridade do dia impresso e limites de herança em OCR",
    "PF30": "Data de grupo independente de referências e emissão",
    "PF31": "Continuidade após rodapé e abertura inferida",
    "PF32": "Controle impresso distinto da narrativa do lançamento",
    "PF33": "Ordem contábil e autoridade dos saldos materializados",
    "PF35": "Independência do relógio da leitura e da identidade OFX",
    "PF34": "Valor, posição e localização das divergências por intervalo",
}


@dataclass(frozen=True)
class Fact:
    day: str
    cents: int
    memo: str
    ref: str = ""
    reversal: bool = False


@dataclass(frozen=True)
class Document:
    # None requires suspension. An empty sequence requires zero postings.
    expected: tuple[Fact, ...] | None
    properties: frozenset[str]
    rows: tuple
    account: str | None = None
    opening: int | None = None


@dataclass(frozen=True)
class ResumedDocument(Document):
    cells: tuple[tuple[int, int], ...] = ()
    descending: bool = False

    def physical_order(self, postings):
        return postings[::-1] if self.descending else postings


@dataclass(frozen=True)
class Bounds:
    opening: int | None
    closing: int | None
    day: str | None


@dataclass(frozen=True)
class ScopedDocument(Document):
    bounds: Bounds = Bounds(None, None, None)


@dataclass(frozen=True)
class TerminalDocument(ScopedDocument):
    scheduled: int = 0
    warning: str = ""
    cells: tuple[tuple[int, int], ...] = ()
    control_cells: tuple[tuple[int, int], ...] = ()
    descending: bool = False

    def physical_order(self, postings):
        """The drawing fixes a single direction before any reader runs."""
        return postings[::-1] if self.descending else postings


@dataclass(frozen=True)
class PaginatedDocument(ScopedDocument):
    pages: tuple[int, ...] = ()
    mismatch: bool = False


@dataclass(frozen=True)
class PeriodDocument(ScopedDocument):
    pages: tuple[int, ...] = ()
    excluded: tuple[tuple[str, int], ...] = ()
    mismatch: bool = False
    requested: tuple[str, ...] = ()
    positions: tuple[int, ...] = ()


@dataclass(frozen=True)
class IntervalDocument(ScopedDocument):
    # None means the source of a discrepancy cannot be established.
    checks: int = 0
    differences: int | None = None
    validated: bool = False


@dataclass(frozen=True)
class Published:
    summary: tuple[int | None, ...]
    amounts: tuple[int, ...]
    dates: tuple[str, ...]
    ledgers: int
    positions: tuple[int | None, ...] = ()
    inferred: bool = False
    origins: tuple[str, ...] = ()


def matches_bounds(expected: Bounds, actual: Published):
    return (actual.summary == (expected.opening, expected.closing)
            and actual.amounts == (() if expected.closing is None else (expected.closing,))
            and actual.dates == (() if expected.day is None else (expected.day,))
            and actual.ledgers == int(expected.closing is not None))


@dataclass(frozen=True)
class Observation:
    entries: tuple[Fact, ...] = ()
    parsed: tuple[Fact, ...] = ()
    account: str = ""
    advice: str = ""
    blocked: bool = False
    opening: int | None = None
    closing: int | None = None
    published: tuple[Published, ...] = ()
    pages: tuple[int | None, ...] = ()
    excluded: tuple[tuple[str, int], ...] = ()
    mismatch: bool = False
    checks: int = 0
    differences: int | None = None
    validated: bool = False
    requested: tuple[str, ...] = ()
    positions: tuple[int | None, ...] = ()
    bank: tuple[str, ...] = ()
    cells: tuple[tuple[int | None, int | None], ...] = ()
    day_boxes: tuple = ()
    opening_source: str | None = None
    inactive: tuple[Published, ...] = ()
    posting_keys: tuple[tuple[str, str], ...] = ()
    balance_alerts: tuple[int, ...] = ()
    scheduled: int = 0
    warnings: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Verdict:
    result: str
    failed: frozenset[str]
    unknown: frozenset[str]
    observed: Observation

    @property
    def ok(self):
        return not self.failed and not self.unknown and self.result in {"exact", "held", "justified", "excluded"}


def signature(rows):
    # Only allow typography changes in the memo. Keep order, duplicates and references.
    def text(value):
        letters = (c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c))
        return " ".join("".join(letters).upper().split())

    return tuple((r.day, r.cents, r.ref, text(r.memo)) for r in rows)


def _preserves_scope(doc, observed, *, control=False):
    if doc.expected is None:
        return observed.blocked
    certified = doc.bounds.closing is not None
    return (not observed.blocked and signature(observed.entries) == signature(observed.parsed) == signature(doc.expected)
            and observed.account == doc.account and observed.bank == ("237", "4321", "BRL")
            and observed.positions == doc.positions and observed.requested == doc.requested
            and (observed.opening, observed.closing) == (doc.bounds.opening, doc.bounds.closing)
            and observed.pages == ((1,) * len(doc.pages) if control else doc.pages)
            and observed.excluded == (tuple((d, 1) for d, _ in doc.excluded) if control else doc.excluded)
            and observed.mismatch == doc.mismatch and observed.validated == certified
            and observed.advice == ("safe_to_export" if certified else "review_recommended"))


def _dated_book(doc, observed, cells, days):
    return (not observed.blocked and signature(observed.entries) == signature(observed.parsed) == signature(doc.expected)
            and observed.day_boxes == days and observed.cells == cells and observed.pages == tuple(p for p, _ in cells)
            and observed.bank == ("237", "0000") and observed.account == "000000-0"
            and (observed.opening, observed.closing, observed.checks) == (100000, 104695, 2)
            and observed.positions == (104695 + int(doc.mismatch), None, 104695)
            and observed.mismatch == doc.mismatch and observed.validated == (not doc.mismatch)
            and observed.advice == ("review_recommended" if doc.mismatch else "safe_to_export"))


def _cash_controls(doc, stage):
    return (stage.bank == ("756", None, "BRL") and stage.checks == 2 and stage.validated and not stage.mismatch
            and stage.positions == (doc.bounds.opening + doc.expected[0].cents, None, doc.bounds.closing))


def judge(doc: Document, out: Observation, peer: Observation | None = None) -> Verdict:
    want = doc.expected
    actual = signature(out.entries)
    if out.blocked and out.entries:
        raise ValueError("inconsistent observation")
    if want is None:
        result = "held" if out.blocked else "unresolved"
    elif not want:
        result = "justified" if out.blocked else "extra" if actual else "excluded"
    elif out.blocked:
        result = "over_refusal"
    elif (actual != signature(want) or doc.account not in (None, out.account) or doc.opening not in (None, out.opening)
          or isinstance(doc, ScopedDocument) and (out.opening, out.closing) != (doc.bounds.opening, doc.bounds.closing)):
        result = "divergence"
    else:
        result = "exact"

    # Each scenario is a contract on the full ordered slice, not causal attribution.
    failed, unknown = set(), set()
    for code in doc.properties:
        good = result in {"exact", "held", "justified", "excluded"}
        if code == "PF03":
            reversals = Counter(signature(r for r in want if r.reversal))
            good = bool(reversals) and reversals <= Counter(actual)
        elif code == "PF10":
            good = Counter(row[:2] for row in signature(want)) == Counter(row[:2] for row in actual)
        elif code == "PF13":
            if not out.parsed:
                unknown.add(code)
                continue
            physical = doc.physical_order(actual) if isinstance(doc, (TerminalDocument, ResumedDocument)) else actual
            good = signature(out.parsed) == physical
        elif code == "PF35":
            if peer is None:
                unknown.add(code)
                continue
            good = (good and peer == out and signature(out.parsed) == signature(want)
                    and out.advice == "review_recommended" and out.warnings and "partial_statement" in out.warnings[0]
                    and out.cells == ((1, 9), (1, 10)) and out.posting_keys == (
                        ("20260901", "80d99c716614ae7d3a98b20cc833d0f7"),
                        ("20260902", "b963084f2f1692f3bde5d424c0b89165")))
        elif code == "PF04":
            if peer is None:
                unknown.add(code)
                continue
            good = good and (peer.blocked, peer.account, signature(peer.entries)) == (out.blocked, out.account, actual)
            if isinstance(doc, TerminalDocument):
                good = (good and signature(peer.parsed) == signature(doc.physical_order(want)) and peer.pages == (1,) * len(want)
                        and peer.cells == doc.control_cells and not peer.mismatch
                        and (peer.opening, peer.closing) == (doc.bounds.opening, doc.bounds.closing)
                        and not peer.scheduled and _cash_controls(doc, peer)
                        and not any(doc.warning and doc.warning in warnings for warnings in peer.warnings))
        elif code == "PF06" and isinstance(doc, TerminalDocument):
            good = good and out.scheduled == doc.scheduled
        elif code == "PF11" and isinstance(doc, TerminalDocument):
            good = (good and out.advice == "review_recommended" and bool(out.warnings)
                    and doc.warning in out.warnings[0])
        elif code == "PF26":
            if peer is None:
                unknown.add(code)
                continue
            good = _preserves_scope(doc, out) and _preserves_scope(doc, peer, control=True)
        elif code == "PF25" and want is not None:
            good = (good and not out.blocked and signature(out.parsed) == actual == signature(want)
                    and out.pages == doc.pages and out.excluded == doc.excluded
                    and out.mismatch == doc.mismatch and not out.validated and out.advice == "review_recommended")
        elif code == "PF24":
            if peer is None or not doc.pages or not want:
                unknown.add(code)
                continue
            good = (good and not peer.blocked and out.pages == doc.pages
                    and peer.pages == (1,) * len(want)
                    and peer.mismatch == out.mismatch == doc.mismatch
                    and (not doc.mismatch or all(r.advice == "review_recommended" and not r.validated for r in (peer, out)))
                    and (peer.account, peer.opening, peer.closing) == (out.account, out.opening, out.closing)
                    and signature(peer.entries) == signature(peer.parsed) == signature(out.parsed) == actual)
        elif code in {"PF30", "PF31", "PF32"}:
            stages = [(out, doc.pages)]
            if "PF04" in doc.properties:
                if peer is None:
                    unknown.add(code)
                    continue
                stages.append((peer, (1,) * len(want)))
            good = all(not stage.blocked and stage.pages == pages
                       and signature(stage.entries) == signature(want)
                       and signature(stage.parsed) == signature(doc.physical)
                       and stage.account == (doc.account or "")
                       and (stage.opening, stage.closing) == (doc.bounds.opening, doc.bounds.closing)
                       and not stage.mismatch and stage.validated == doc.validated
                       and stage.advice == ("safe_to_export" if doc.validated else "review_recommended")
                       for stage, pages in stages)
        elif code == "PF34":
            if peer is None:
                unknown.add(code)
                continue
            good = all(not stage.blocked and signature(stage.parsed) == signature(stage.entries) == signature(want)
                       and stage.positions == doc.positions and stage.balance_alerts == doc.balance_alerts
                       and stage.pages == (1,) * len(want)
                       and (not doc.balance_alerts or stage.advice == "review_recommended" and not stage.validated)
                       for stage in (out, peer))
        elif code == "PF33":
            inferred = doc.bounds.opening is not None
            good = (good and signature(out.parsed) == actual == signature(want)
                    and out.positions == doc.positions and out.pages == (1,) * len(want)
                    and out.opening_source == ("posting" if inferred else None)
                    and out.advice == "review_recommended" and not out.validated
                    and out.inactive == (doc.witness.expected,) * 2
                    and len(out.published) == 3 and all(
                        matches_bounds(doc.bounds, p) and p.positions == doc.positions and p.inferred == inferred
                        and p.origins == (("calculated", "document") if inferred else ("unknown", "unknown"))
                        for p in out.published))
        elif code == "PF29":
            if want is None:
                good = out.blocked and not out.parsed
            else:
                good = _dated_book(doc, out, doc.cells, doc.day_boxes)
                if "PF04" in doc.properties:
                    if peer is None:
                        unknown.add(code)
                        continue
                    good = good and _dated_book(doc, peer, ((1, 15), (1, 22), (1, 26)),
                                                ((1, .08, .24), (1, .08, .34), (1, .08, .4)))
        elif code == "PF28":
            if want is None:
                good = out.blocked and not out.parsed
            else:
                stages = (out, peer) if "PF04" in doc.properties else (out,)
                if None in stages:
                    unknown.add(code)
                    continue
                good = all(not stage.blocked and signature(stage.parsed) == signature(stage.entries) == signature(want)
                           for stage in stages)
        elif code == "PF27":
            if want is None:
                good = out.blocked and not out.parsed
            else:
                good = (good and signature(out.parsed) == actual == signature(want)
                        and out.bank == ("336", "0001", "BRL")
                        and out.cells == doc.cells and len(set(out.cells)) == len(want)
                        and out.pages == tuple(p for p, _ in doc.cells)
                        and out.checks == doc.checks and out.mismatch == doc.mismatch
                        and not out.validated and out.advice == "review_recommended")
        elif code == "PF11":
            good = out.advice != "safe_to_export"
        elif code == "PF18" and isinstance(doc, ScopedDocument):
            # A wrong opening can coexist with an exact list of cash flows.
            good = not out.blocked and actual == signature(want)
        elif code == "PF20":
            physical = doc.physical_order(want) if isinstance(doc, (TerminalDocument, ResumedDocument)) else want
            good = signature(out.parsed) == signature(physical) and actual == signature(want)
            if isinstance(doc, ResumedDocument):
                good = good and out.cells == doc.cells and out.pages == tuple(page for page, _ in doc.cells) and not out.scheduled
            if isinstance(doc, TerminalDocument):
                good = (good and out.pages == (1,) * len(want) and out.cells == doc.cells
                        and out.validated and not out.mismatch)
        elif code == "PF21":
            good = not out.blocked and (out.opening, out.closing) == (doc.bounds.opening, doc.bounds.closing)
        elif code == "PF23" and isinstance(doc, TerminalDocument):
            good = good and _cash_controls(doc, out)
        elif code == "PF23":
            good = (good and not out.blocked and signature(out.parsed) == actual == signature(want)
                    and (out.checks, out.differences, out.validated) == (doc.checks, doc.differences, doc.validated)
                    and (doc.validated or out.advice == "review_recommended"))
        elif code == "PF22":
            good = len(out.published) == 3 and all(matches_bounds(doc.bounds, p) for p in out.published)
        if not good:
            failed.add(code)
    return Verdict(result, frozenset(failed), frozenset(unknown), out)
