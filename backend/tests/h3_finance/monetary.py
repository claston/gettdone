"""An unsigned magnitude can take direction. A signed amount must corroborate it."""

from .oracle import Document, Fact

KINDS = ("money", "damaged", "opposed", "opposed_suffix", "missing_direction")


def ledger(s):
    day = s.day.isoformat()
    debit = Fact(day, -s.cents, s.memo, "009")
    credit = Fact(day, s.cents, "Pagamento anterior", "010")
    # Repeated amount and opposing descriptions. A pair can change hands
    # without changing gross totals, count, date or closing balance.
    expected = (debit, debit, credit) if s.kind == "money" else None
    number = f"{s.cents // 100},{s.cents % 100:02}"
    if expected:
        header, value, direction = (
            ("D/C", "-" + number, "D"),
            ("D/C", "R$ (" + number + ")", ""),
            ("Natureza", number + " D", ""),
            ("D / C", number, "D"),
            ("Natureza", number, "Déb."),
            ("Crédito/Débito", "US$\u202f(" + number.replace(",", ".") + ")", "D"),
        )[s.variant]
    else:
        header = "D/C"
        value, direction = {
            "damaged": (number[:-1] + "?", "D"),
            "opposed": ("+" + number, "D"),
            "opposed_suffix": ("-" + number + " C", "C"),
            "missing_direction": (number, ""),
        }[s.kind]
    fields = ("Data", "Histórico", "Valor", "Documento", header, "Tipo de documento")
    rows = (
        fields,
        (day, debit.memo, value, debit.ref, direction, "Crédito"),
        (day, debit.memo, number, debit.ref, "D", "C"),
        (day, credit.memo, number, credit.ref, "C", "Débito"),
    )
    properties = {"PF28", "PF05"}
    if expected:
        properties.update(("PF10", "PF13", "PF17", "PF20"))
        if s.variant:
            properties.add("PF04")
    else:
        properties.add("PF12")
    return Document(expected, frozenset(properties), rows)
