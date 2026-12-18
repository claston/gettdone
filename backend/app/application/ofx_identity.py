"""Public, deterministic OFX identities. Never use credentials or runtime configuration here."""
import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import NamedTuple
from unicodedata import normalize

from app.application.models import NormalizedTransaction
from app.application.normalization.text import normalize_description_text

FITID_VERSION = "ofxsimples.fitid.v2"


class FitIdScope(NamedTuple):
    """Ordered OFX fields as published. Opaque identifiers retain case and zeroes."""

    ofx_kind: str | None = None
    bank_code: str | None = None
    bank_branch: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    account_key: str | None = None
    fid: str | None = None
    org: str | None = None
    currency: str | None = None

    @classmethod
    def from_native(cls, scope: dict) -> "FitIdScope":
        return cls(*(normalize("NFC", (scope.get(field) or "").strip()) or None for field in cls._fields))


class FitIdKey(NamedTuple):
    scope: FitIdScope
    day: str
    amount: str
    description: str

    def fit_id(self, occurrence: int) -> str:
        if occurrence < 1:
            raise ValueError("FITID occurrences start at one")
        payload = json.dumps([FITID_VERSION, *self, occurrence], ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def transaction_key(transaction: NormalizedTransaction, scope: FitIdScope, *, posted_amount: str | None = None) -> FitIdKey:
    amount = Decimal(posted_amount if posted_amount is not None else str(transaction.amount))
    if not amount.is_finite():
        raise ValueError("Non-finite OFX amount")
    # Do not round in the identity function or inherit a process's Decimal context.
    units, _, fraction = format(amount if amount else Decimal(0), "f").partition(".")
    return FitIdKey(
        scope, date.fromisoformat(transaction.date.strip()).isoformat(),
        units + "." + fraction.rstrip("0").ljust(2, "0"),
        normalize_description_text(transaction.description),
    )


def build_stable_fit_id(transaction: NormalizedTransaction, *, occurrence: int = 1, scope: FitIdScope = FitIdScope()) -> str:
    return transaction_key(transaction, scope).fit_id(occurrence)


def build_fit_id_sequence(keys: Iterable[FitIdKey]) -> list[str]:
    occurrences: Counter[FitIdKey] = Counter()
    fit_ids = []
    for key in keys:
        occurrences[key] += 1
        fit_ids.append(key.fit_id(occurrences[key]))
    return fit_ids
