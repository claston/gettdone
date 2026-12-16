import pytest

from app.application.access_control import AccessControlService
from app.application.document_classification_history import prepare_document_classification_record
from app.application.document_type_classifier import classify_document_type


@pytest.mark.parametrize("text, expected", [
    ("Comprovante de pagamento Stone Modalidade Bandeira Identificação", "acquirer_sales_report"),
    ("Relatório de vendas Estabelecimento(s) Valor parcela bruto Bandeira Indicador Status", "acquirer_sales_report"),
    ("Extrato Conta Corrente Saldo", "bank_statement"),
    ("Contas a receber", "accounts_receivable_report"),
    ("Informativo mensal CDB Caixa", "investment_statement"),
    ("Texto sintético", "unknown"),
])
def test_classifier_output_round_trips_through_both_histories(tmp_path, text, expected):
    classification = classify_document_type("synthetic.pdf", b"", extracted_text=text)
    assert classification.document_type == expected
    service = AccessControlService(state_file=tmp_path / "state.json", token_secret="test-secret")
    user = service.register_user(name="Teste", email="test@example.com", password="strong-pass")
    fields = dict(filename="synthetic.pdf", model="Nao identificado", conversion_type="pdf-conversion",
                  status="Falha", transactions_count=0, pages_count=1, scanned_likely=False,
                  ocr_used=False, ocr_pages_processed=0, duration_ms=1)
    service.record_user_conversion(user_id=user.user_id, processing_id="an_old", **fields)
    fields.update(document_type=classification.document_type, document_type_confidence=classification.confidence,
                  document_classification_version=classification.classifier_version, document_processing_decision="failed")
    service.record_user_conversion(user_id=user.user_id, processing_id="an_new", **fields)
    service.record_anonymous_conversion_event(event_id="anon_new", anonymous_fingerprint="browser", **fields)
    with service._connect() as conn:
        old = service._fetchone(conn, "SELECT document_type FROM user_conversions WHERE analysis_id = ?", ("an_old",))
        assert old["document_type"] is None
        for query in ("SELECT * FROM user_conversions WHERE analysis_id = 'an_new'",
                      "SELECT * FROM anonymous_conversion_events WHERE id = 'anon_new'"):
            row = service._fetchone(conn, query, ())
            assert row["document_type"] == expected
            assert row["document_type_confidence"] == classification.confidence
            assert row["document_classification_version"] == classification.classifier_version
            assert row["document_processing_decision"] == "failed"


@pytest.mark.parametrize("invalid", [None, "", "unlisted_identifier", "nome de cliente", 123])
def test_unlisted_document_type_is_not_persisted(invalid):
    assert prepare_document_classification_record(
        document_type=invalid, document_type_confidence=None, document_classification_version=None,
        document_processing_decision=None, document_classification_evidence=None,
    ) == (None, None, None, None, None)


def test_preserves_payment_report_classification_for_observability() -> None:
    record = prepare_document_classification_record(
        document_type="payment_report",
        document_type_confidence=0.99,
        document_classification_version="2026-10-14.1",
        document_processing_decision="rejected",
        document_classification_evidence=["payment_report_structure"],
    )

    assert record == (
        "payment_report",
        0.99,
        "2026-10-14.1",
        "rejected",
        '["payment_report_structure"]',
    )
