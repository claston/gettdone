import pytest

from app.application.models import NormalizedTransaction
from app.application.normalizer import normalize_transactions


def test_normalizer_formats_description_and_keeps_iso_date() -> None:
    rows = [
        NormalizedTransaction(
            date="2026-04-01",
            description="  iFood   sao   paulo ",
            amount=-58.9,
            type="outflow",
        )
    ]

    normalized = normalize_transactions(rows)

    assert normalized[0].date == "2026-04-01"
    assert normalized[0].description == "IFOOD SAO PAULO"
    assert normalized[0].amount == -58.9
    assert normalized[0].type == "outflow"


def test_normalizer_enforces_sign_using_type_hint() -> None:
    rows = [
        NormalizedTransaction(
            date="2026-04-01",
            description="SALARIO",
            amount=-2500.0,
            type="credito",
        ),
        NormalizedTransaction(
            date="2026-04-02",
            description="TRANSFERENCIA",
            amount=850.0,
            type="debito",
        ),
    ]

    normalized = normalize_transactions(rows)

    assert normalized[0].amount == 2500.0
    assert normalized[0].type == "inflow"
    assert normalized[1].amount == -850.0
    assert normalized[1].type == "outflow"


@pytest.mark.parametrize(("description", "expected"), [
    ("Pix Nome: HUBER Serviços", "PIX NOME HUBER SERVICOS"),
    ("uber trip sao paulo 9988", "UBER TRIP SAO PAULO 9988"),
    ("UBR viagem centro", "UBR VIAGEM CENTRO"),
    ("Assinatura Netflix maio", "ASSINATURA NETFLIX MAIO"),
    ("Spotify mensal", "SPOTIFY MENSAL"),
    ("Mercado Pago fornecedor", "MERCADO PAGO FORNECEDOR"),
    ("MercadoPago pedido 123", "MERCADOPAGO PEDIDO 123"),
])
def test_normalizer_preserves_complete_merchant_history(description, expected) -> None:
    rows = [
        NormalizedTransaction(
            date="2026-04-05",
            description=description,
            amount=-27.4,
            type="",
        )
    ]

    normalized = normalize_transactions(rows)

    assert normalized[0].description == expected
    assert normalized[0].amount == -27.4
    assert normalized[0].type == "outflow"


def test_normalizer_enforces_sign_using_description_when_type_missing() -> None:
    rows = [
        NormalizedTransaction(
            date="2026-04-01",
            description="pix recebido cliente",
            amount=-300.0,
            type="",
        ),
        NormalizedTransaction(
            date="2026-04-02",
            description="pagamento boleto energia",
            amount=420.0,
            type="",
        ),
    ]

    normalized = normalize_transactions(rows)

    assert normalized[0].amount == 300.0
    assert normalized[0].type == "inflow"
    assert normalized[1].amount == -420.0
    assert normalized[1].type == "outflow"


def test_normalizer_makes_bank_and_sheet_semantically_comparable() -> None:
    rows = [
        NormalizedTransaction(
            date="01/04/2026",
            description="  pagamento fornecedor alfa ",
            amount=980.0,
            type="debito",
        ),
        NormalizedTransaction(
            date="2026-04-01",
            description="PAGAMENTO   FORNECEDOR  ALFA",
            amount=-980.0,
            type="",
        ),
    ]

    normalized = normalize_transactions(rows)

    assert normalized[0].date == "2026-04-01"
    assert normalized[1].date == "2026-04-01"
    assert normalized[0].description == normalized[1].description
    assert normalized[0].amount == normalized[1].amount
    assert normalized[0].type == normalized[1].type

