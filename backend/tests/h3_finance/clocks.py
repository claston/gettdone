"""Fixed witnesses. Only reader bindings in this test process see the simulated clocks."""
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from .oracle import Document, Fact

# Local offset is independent of UTC. The first pair straddles New Year in Brasília.
CLOCKS = (("2026-12-31T23:55:00+00:00", -3), ("2027-01-01T01:00:00+00:00", -3),
          ("2027-01-01T01:00:00+00:00", 9), ("2000-02-29T00:05:00+00:00", -8),
          ("2038-12-31T12:05:00+00:00", 14))
BOOK = (Fact("2026-09-01", 5000, "PIX RECEBIDO"), Fact("2026-09-02", -2000, "PIX ENVIADO"))


def ledger():
    from tests.test_statement_review_policy import SANTANDER

    return Document(BOOK, frozenset({"PF13", "PF20", "PF35"}), (tuple(SANTANDER.splitlines()),))


@contextmanager
def clock(index):
    import sys

    iso, offset = CLOCKS[index]
    instant = datetime.fromisoformat(iso)
    zone = timezone(timedelta(hours=offset))

    class CivilDate(date):
        @classmethod
        def today(cls):
            return instant.astimezone(zone).date()

    class CivilTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return instant.astimezone(zone).replace(tzinfo=None)
            return instant.astimezone(tz)

        @classmethod
        def utcnow(cls):
            return instant.replace(tzinfo=None)

        @classmethod
        def today(cls):
            return cls.now()

    with ExitStack() as stack:
        for name, module in tuple(sys.modules.items()):
            if module is None or not name.startswith(("app.application.normalization.", "app.application.parsers.",
                                                      "app.application.pdf_parser", "app.application.textract_transaction_adapter")):
                continue
            for attr, value in tuple(vars(module).items()):
                if value is datetime or value is date:
                    stack.enter_context(patch.object(module, attr, CivilTime if value is datetime else CivilDate))
        yield CivilTime
