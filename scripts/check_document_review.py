"""Real HTTP/browser review checks against the isolated, synthetic E3 fixture."""
import json
import sys
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from synthetic_pdf_corpus.native_text_pdf import generate_native_text_pdf  # noqa: E402
from tests.test_document_evidence import INVOICE, RECEIPT  # noqa: E402

runtime = ROOT / 'tmp/e3-complete-review/runtime'
manifest = json.loads((runtime / 'manifest.json').read_text(encoding='utf-8'))
origin = manifest['frontend']
assert origin == 'http://127.0.0.1:3206' and manifest['schema'].startswith('ofx69_test_')
evidence = runtime.parent / 'evidence'
headers = {'Origin': origin, 'X-OFX-Pro-Client': 'web'}

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
    page.set_default_timeout(30000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def button(name):
        return page.get_by_role('button', name=name, exact=True)

    def read(analysis):
        response = page.request.get(f'{origin}/api/pro/document-work/{analysis}/review')
        assert response.status == 200, response.text()
        return response.json()

    def post(analysis, body, status=200):
        response = page.request.post(f'{origin}/api/pro/document-work/{analysis}', data=body, headers=headers)
        assert response.status == status, response.text()
        return response.json()

    try:
        page.goto(origin + '/central')
        page.get_by_label('E-mail', exact=True).fill(manifest['email'])
        page.get_by_label('Senha', exact=True).fill(manifest['password'])
        button('Entrar').click()
        page.get_by_role('heading', name='Menos pendências. Mais feito.').wait_for()
        if button('Recusar opcionais').is_visible():
            button('Recusar opcionais').click()
        analysis = manifest['sources'][0]['analysis_id']
        current = read(analysis)
        anchor = current['analysis']['preview_transactions'][0]['transaction_id']
        first = current['analysis']['movement_ids'][anchor]
        body = {'expected_version': current['version'], 'operation_id': uuid4().hex, 'editing_context': 'financial',
                'reason': 'Conferência sintética com referência ao original', 'edits': [
                    {'action': 'annotate', 'movement_id': first,
                     'review_regions': [{'page': 1, 'left': .05, 'top': .1, 'width': .75, 'height': .04}]}]}
        receipt = post(analysis, body)
        assert post(analysis, body) == receipt
        confirmed = page.request.get(f'{origin}/api/pro/document-work/{analysis}/operations/{body["operation_id"]}')
        assert confirmed.status == 200 and confirmed.json() == receipt
        post(analysis, {**body, 'operation_id': uuid4().hex}, status=409)
        assert page.request.get(f'{origin}/api/pro/document-work/{analysis}/operations/unknown').status == 404
        current = read(analysis)
        manual = 'manual-' + uuid4().hex
        body = {'expected_version': current['version'], 'operation_id': uuid4().hex, 'editing_context': 'financial',
                'reason': 'Inclusão sintética conferida', 'edits': [{'action': 'insert', 'transaction_id': manual,
                 'anchor_transaction_id': anchor, 'date': '2026-11-03', 'description': 'Inclusão da revisão',
                 'credit': 12.34, 'document_number': '000042'}]}
        saved = post(analysis, body)
        current = read(analysis)
        inserted = next(row for row in current['movements'] if row['id'] == saved['movement_ids'][manual])
        assert inserted['account_id'] == next(row for row in current['movements'] if row['id'] == first)['account_id']
        assert not inserted['source'].get('source_page') and not inserted['source'].get('source_regions')
        for action in ('delete', 'restore'):
            current = read(analysis)
            post(analysis, {'expected_version': current['version'], 'operation_id': uuid4().hex,
                 'editing_context': 'financial', 'reason': 'Teste auditável de ' + action,
                 'edits': [{'action': action, 'movement_id': inserted['id'], 'date': '2026-11-03',
                            'description': 'Inclusão da revisão', 'credit': 12.34, 'document_number': '000042'}]})
            assert any(row['id'] == inserted['id'] for row in read(analysis)['movements']) == (action == 'restore')
        page.goto(f'{origin}/central?area=finance&review={analysis}&movement={first}')
        page.get_by_label('Buscar no PDF', exact=True).fill('EXTRATO')
        page.locator('canvas.react-pdf__Page__canvas').first.wait_for()
        source_target = page.locator('.pdf-region-target[data-region-kind="extracted"]').first
        expect(source_target).to_be_visible()
        assert source_target.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgba(0, 0, 0, 0)'
        assert source_target.evaluate('el => getComputedStyle(el).borderWidth') == '0px'
        divider = page.get_by_role('separator')
        divider.focus()
        page.keyboard.press('End')
        expect(divider).to_have_attribute('aria-valuenow', '75')
        button('Recolher original').click()
        expect(page.locator('.w-review-original')).not_to_be_visible()
        button('Mostrar original').click()
        page.screenshot(path=str(evidence / 'advanced-pdf-review.png'), full_page=True)
        button('Histórico').click()
        expect(page.get_by_text('Movimento incluído', exact=True).first).to_be_visible()
        expect(page.get_by_text('Movimento restaurado', exact=True).first).to_be_visible()
        page.keyboard.press('Escape')
        for kind, text in [('receipt', RECEIPT), ('invoice', INVOICE)]:
            page.goto(origin + '/central')
            button('Importar documentos').click()
            filename = kind + '-' + uuid4().hex[:8] + '.pdf'
            raw = generate_native_text_pdf((tuple(text.splitlines()),))
            page.get_by_label('Arquivos para importar').set_input_files({'name': filename, 'mimeType': 'application/pdf', 'buffer': raw})
            button('Importar').click()
            button(filename).wait_for(timeout=180000)
            if button('Fechar aviso').is_visible():
                button('Fechar aviso').click()
            button(filename).click()
            page.get_by_label('Cliente', exact=True).select_option(manifest['clients'][0]['id'])
            button('Salvar identificação').click()
            expect(button('Confirmar e próximo')).to_be_enabled()
            expect(button('Enviar para…')).to_have_count(0)
            if kind == 'receipt':
                expect(page.get_by_role('heading', name='Conferir comprovante')).to_be_visible()
                button('Alterar tipo').click()
                page.get_by_label('Classificar como', exact=False).select_option('fiscal_invoice')
                button('Confirmar alteração').click()
                expect(page.get_by_role('heading', name='Conferir nota fiscal')).to_be_visible()
            else:
                expect(page.get_by_role('heading', name='Conferir nota fiscal')).to_be_visible()
            page.screenshot(path=str(evidence / (kind + '-review.png')), full_page=True)
            review_url = page.url
            with page.expect_response(lambda r: r.url.endswith('/review') and r.request.method == 'POST') as confirmed:
                button('Confirmar e próximo').click()
            assert confirmed.value.status == 200, confirmed.value.text()
            print(kind + ': confirmed', flush=True)
            page.goto(review_url)
            expect(page.get_by_text('Documento conferido', exact=True)).to_be_visible()
            print(kind + ': reviewed state loaded', flush=True)
            expect(button('Enviar para…')).to_have_count(0)
            page.goto(origin + '/central?tab=reviewed')
            row = page.locator('.w-task').filter(has=button(filename))
            expect(row.get_by_role('checkbox')).to_have_count(0)
        assert not errors, errors
        (evidence / 'document-review-result.json').write_text(json.dumps({
            'http_operations': ['annotate', 'insert', 'delete', 'restore', 'receipt', 'idempotent_retry', 'conflict_409', 'missing_404'],
            'receipt_and_invoice_review': True, 'document_type_correction': True, 'pdf_search_and_panels': True,
            'browser_errors': errors}, indent=2), encoding='utf-8')
        print('Document review: real HTTP edits/receipts/conflicts, PDF, history, receipts and invoices passed.')
    except Exception as exc:
        print(repr(exc), flush=True)
        (evidence / 'advanced-review-error.txt').write_text(repr(exc), encoding='utf-8')
        try:
            page.screenshot(path=str(evidence / 'advanced-review-failure.png'), full_page=True, timeout=5000)
            (evidence / 'advanced-review-failure.txt').write_text(page.locator('body').inner_text(timeout=5000), encoding='utf-8')
        except Exception:
            pass
        raise
    finally:
        browser.close()
