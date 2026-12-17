"""Page-end evidence for readers that buffer free-form movement details."""
import re
from dataclasses import dataclass, field
from itertools import groupby
from operator import attrgetter

from app.application.normalization.text import normalize_upper_text
from app.application.parsers.pdf.models import _PdfLine

_COUNTER = r"\d+\s*(?:/|DE)\s*\d+"
_LABELLED = re.compile(rf"(?:PAGINA|FOLHA)\s*:?\s*{_COUNTER}")
_DISCLAIMER = re.compile(rf"SIMULACAO\s*/\s*SEM VALOR BANCARIO(?: {_COUNTER})?")
_NOTICE = re.compile(r"DOCUMENTO SINTETICO(?: PARA TESTE DE CONVERSAO)?\. (?:TODOS OS )?DADOS (?:SAO )?FICTICIOS\.?")


@dataclass
class PendingDescription:
    """A counter alone can also be a posting label, e.g. 'Folha 1/1'."""

    details: list[str] = field(default_factory=list)
    counters: list[str] = field(default_factory=list)

    def remember_counter(self, text: str) -> None:
        if _LABELLED.fullmatch(normalize_upper_text(text)):
            self.counters.append(text.strip())

    @property
    def text(self) -> str:
        return " ".join(self.details or self.counters)


def page_footer_indexes(lines: list[_PdfLine]) -> set[int]:
    """Identify whole trailing lines only. Keep the original text and line numbers."""
    indexes = set()
    end = 0
    for _, group in groupby(lines, key=attrgetter("page_number")):
        page = list(group)
        end += len(page)
        last = normalize_upper_text(page[-1].text)
        labelled = _LABELLED.fullmatch(last)
        if labelled:
            indexes.add(end - 1)
        # An unlabelled fraction may be a reference or an instalment. Require
        # the adjacent two-line disclaimer. Layout mode can place the counter
        # alongside the title instead of after the notice.
        size = 3 if labelled or re.fullmatch(_COUNTER, last) else 2
        if (len(page) >= size and _DISCLAIMER.fullmatch(normalize_upper_text(page[-size].text))
                and _NOTICE.fullmatch(normalize_upper_text(page[1 - size].text))):
            indexes.update(range(end - size, end))
    return indexes
