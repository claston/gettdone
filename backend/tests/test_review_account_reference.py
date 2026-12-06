from copy import deepcopy

from app.application.review_commands import ReviewCommandService
from tests.test_document_type_correction import statement


def test_manual_review_preserves_old_account_references_without_inventing_a_block():
    content = statement()
    content['preview_transactions'][0]['statement_account'] = {
        'bank_code': '001', 'bank_branch': '0001', 'account_number': '1234'}
    content['report_transactions'] = deepcopy(content['preview_transactions'])
    service = ReviewCommandService()
    service.apply(content, [{'action': 'insert', 'transaction_id': 'manual', 'anchor_transaction_id': 'txn_test',
                             'date': '2026-07-20', 'description': 'Manual', 'credit': 10}])
    manual = next(row for row in content['report_transactions'] if row['transaction_id'] == 'manual')
    assert manual['statement_account']['account_number'] == '1234'
    assert 'block_id' not in manual['statement_account']
    assert not manual['source_page'] and not manual['source_regions']
    assert content['pdf_processing_metrics']['financial_controls_validated'] == 0
    service.apply(content, [{'action': 'delete', 'row_id': 'manual'}])
    service.apply(content, [{'action': 'restore', 'row_id': 'manual', 'date': '2026-07-20',
                            'description': 'Restaurado', 'credit': 10}])
    assert next(row for row in content['report_transactions'] if row['transaction_id'] == 'manual')['amount'] == 10
