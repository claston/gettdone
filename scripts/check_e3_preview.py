"""Browser acceptance of E3 against an isolated local API; never production."""
import json
import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
runtime = (ROOT / os.environ.get('CENTRAL_PREVIEW_PATH', 'tmp/e3-fidelity-preview/runtime')).resolve()
assert runtime.is_relative_to((ROOT / 'tmp').resolve())
manifest = json.loads((runtime / 'manifest.json').read_text(encoding='utf-8'))
assert manifest['frontend'] in {'http://127.0.0.1:3204', 'http://127.0.0.1:3206'} and manifest['schema'].startswith('ofx69_test_')
evidence = runtime.parent / 'evidence'
evidence.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
    page.set_default_timeout(30000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def shot(name):
        page.screenshot(path=str(evidence / (name + '.png')), full_page=True)

    def button(name, scope=None):
        return (scope or page).get_by_role('button', name=name, exact=True)

    try:
        page.goto(manifest['frontend'] + '/central')
        page.get_by_label('E-mail', exact=True).fill(manifest['email'])
        page.get_by_label('Senha', exact=True).fill(manifest['password'])
        button('Entrar').click()
        heading = page.get_by_role('heading', name='Menos pendências. Mais feito.')
        heading.wait_for()
        if button('Recusar opcionais').is_visible():
            button('Recusar opcionais').click()
        button('Atualizar').click()
        position = heading.bounding_box()
        import_button = button('Importar documentos')
        assert import_button.evaluate('(b) => parseFloat(getComputedStyle(b).columnGap)') >= 8
        assert not button('Menu').is_visible()
        import_button.click()
        dialog = page.get_by_role('dialog', name='Importar documentos', exact=True)
        expect(dialog).to_be_visible()
        assert position == heading.bounding_box(), 'Opening import moved the queue'
        assert dialog.evaluate('(d) => d.contains(document.activeElement)')
        chooser = button('Escolher arquivos', dialog)
        expect(chooser).to_be_visible()
        expect(page.get_by_label('Arquivos para importar')).not_to_be_visible()
        with page.expect_file_chooser():
            chooser.click()
        shot('import-dialog')
        page.keyboard.press('Escape')
        expect(import_button).to_be_focused()
        page.set_viewport_size({'width': 390, 'height': 844})
        import_button.click()
        assert dialog.evaluate('(d) => d.scrollWidth <= d.clientWidth')
        shot('import-dialog-mobile')
        page.keyboard.press('Escape')
        page.set_viewport_size({'width': 1440, 'height': 1000})
        import_button.click()
        name = 'extrato-e3-' + uuid4().hex[:6] + '.csv'
        original = ('date,description,amount\n2026-10-02,Recebimento E3,125.50\n2026-10-03,Pagamento E3,-25.25\n'
                    + ''.join(f'2026-10-{i+4:02d},Movimento E3 {i+1},1.00\n' for i in range(10))).encode()
        page.get_by_label('Arquivos para importar').set_input_files({'name': name, 'mimeType': 'text/csv', 'buffer': original})
        button('Importar').click()
        button(name).wait_for(timeout=180000)
        button('Fechar aviso').click()
        shot('documents')
        button(name).click()
        page.get_by_label('Cliente', exact=True).wait_for()
        review_url = page.url
        assert not page.locator('.w-sidebar').is_visible()
        assert page.locator('.w-review-data').bounding_box()['x'] < page.locator('.w-review-original').bounding_box()['x']
        expect(page.get_by_role('table', name='Lançamentos extraídos').locator('tbody tr')).to_have_count(12)
        button('Cadastrar cliente').click()
        registration = page.get_by_role('dialog', name='Cadastrar cliente')
        registration.get_by_label('Nome', exact=True).fill('Empresa E3 ' + uuid4().hex[:6])
        shot('client-dialog')
        button('Salvar cadastro', registration).click()
        expect(registration).not_to_be_visible()
        client = page.get_by_label('Cliente', exact=True).input_value()
        assert client
        button('Cadastrar conta').click()
        registration = page.get_by_role('dialog', name='Cadastrar conta bancária')
        registration.get_by_label('Nome', exact=True).fill('Conta E3')
        registration.get_by_label('Número da conta').fill('9876')
        registration.get_by_label('Código do banco').fill('001')
        registration.get_by_label('Agência').fill('1234')
        shot('account-dialog')
        button('Salvar cadastro', registration).click()
        expect(registration).not_to_be_visible()
        assert page.get_by_label('Conta não identificada no arquivo', exact=True).input_value()
        button('Salvar identificação').click()
        expect(button('Salvar identificação')).to_be_enabled()
        review_url += '&client=' + client
        page.goto(review_url)
        page.get_by_label('Descrição de RECEBIMENTO E3', exact=True).fill('Recebimento conferido E3')
        button('Voltar à fila').click()
        expect(page.get_by_role('dialog', name='Sair da conferência')).to_be_visible()
        button('Continuar conferência').click()
        expect(page.get_by_label('Descrição de Recebimento conferido E3', exact=True)).to_have_value('Recebimento conferido E3')
        button('Salvar alterações').click()
        expect(button('Salvar alterações')).not_to_be_visible()
        expect(page.locator('.w-review-original pre')).to_contain_text('Recebimento E3,125.50')
        shot('review')
        page.set_viewport_size({'width': 390, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        expect(page.locator('.w-review-data')).to_be_visible()
        expect(page.locator('.w-review-original')).not_to_be_visible()
        shot('review-mobile')
        button('Original').click()
        expect(page.locator('.w-review-original')).to_be_visible()
        expect(page.locator('.w-review-data')).not_to_be_visible()
        shot('original-mobile')
        button('Dados').click()
        page.set_viewport_size({'width': 1440, 'height': 1000})
        button('Histórico').click()
        expect(page.get_by_role('dialog')).to_be_visible()
        shot('history-dialog')
        page.keyboard.press('Escape')
        button('Confirmar e próximo').click()
        expect(page.get_by_label('Descrição de Recebimento conferido E3', exact=True)).not_to_be_visible()
        endpoint = manifest['frontend'] + f'/api/pro/financial-center/clients/{client}'
        before = page.request.get(endpoint + '?month=2026-10')
        assert before.status == 200 and before.json()['total'] == 0, before.text()
        page.goto(review_url)
        button('Enviar para…').click()
        expect(page.get_by_role('dialog', name='Enviar para a Central Financeira')).to_be_visible()
        shot('send-dialog')
        with page.expect_response(lambda r: r.url.endswith('/confirm') and r.request.method == 'POST') as confirmed:
            button('Confirmar envio').click()
        assert confirmed.value.status == 200, confirmed.value.text()
        assert confirmed.value.json()['accepted_count'] == 12
        button('Recebimento conferido E3').wait_for()
        button('Fechar aviso').click()
        expect(page.get_by_text('Movimentos enviados ao Financeiro no período selecionado.', exact=True)).to_be_visible()
        expect(page.get_by_text('A cobertura dos extratos ainda não foi confirmada.', exact=False)).not_to_be_visible()
        button('Extratos', page.get_by_role('navigation', name='Consulta financeira')).click()
        page.locator('.w-coverage').wait_for()
        button('Movimentações', page.get_by_role('navigation', name='Consulta financeira')).click()
        button('Recebimento conferido E3').wait_for()
        shot('movements')
        old_url = page.url
        page.locator('.ef-summary').get_by_role('button', name='R$ 135,50', exact=True).click()
        composition = page.get_by_role('dialog', name='Entradas dos extratos recebidos')
        expect(composition).to_be_visible()
        expect(composition.get_by_text('11 movimentos encontrados', exact=True)).to_be_visible()
        assert page.url == old_url
        shot('composition-dialog')
        page.keyboard.press('Escape')
        button('Recebimento conferido E3').click()
        expect(page.get_by_role('dialog', name='Movimentação e origem')).to_be_visible()
        button('Ver original').click()
        expect(page.locator('pre')).to_contain_text('Recebimento E3,125.50')
        shot('movement-dialog')
        page.keyboard.press('Escape')
        nav = page.get_by_role('navigation', name='Consulta financeira')
        for view, filename in [('Resumo mensal', 'monthly'), ('Contas bancárias', 'accounts'), ('Extratos', 'statements')]:
            button(view, nav).click()
            expect(page.get_by_role('heading', name='Extratos recebidos' if view == 'Extratos' else view, exact=True)).to_be_visible()
            page.locator('.w-coverage' if view == 'Extratos' else '.ef-report-table').wait_for()
            shot(filename)
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), view + ' mobile overflows'
            shot(filename + '-mobile')
            page.set_viewport_size({'width': 1440, 'height': 1000})
        button(name).click()
        expect(page.get_by_role('dialog', name='Extrato de origem')).to_be_visible()
        button('Revisar documento de origem', page.get_by_role('dialog', name='Extrato de origem')).click()
        page.get_by_label('Descrição de Recebimento conferido E3', exact=True).fill('Correção financeira E3')
        button('Confirmar correção no Financeiro').click()
        expect(page.get_by_role('dialog', name='Confirmar correção no Financeiro')).to_be_visible()
        before = page.request.get(endpoint + '?month=2026-10').json()
        assert before['movements'][0]['description'] == 'Recebimento conferido E3'
        page.get_by_label('Motivo da correção').fill('Conferência do histórico no original')
        shot('correction-dialog')
        with page.expect_response(lambda r: '/api/pro/document-work/' in r.url and r.request.method == 'POST') as corrected:
            button('Confirmar atualização').click()
        assert corrected.value.status == 200, corrected.value.text()
        expect(page.get_by_label('Descrição de Correção financeira E3', exact=True)).to_be_enabled()
        after = page.request.get(endpoint + '?month=2026-10').json()
        assert after['movements'][0]['description'] == 'Correção financeira E3'
        page.reload()
        expect(page.get_by_label('Descrição de Correção financeira E3', exact=True)).to_have_value('Correção financeira E3')
        button('Exportar como').click()
        shot('export-dialog')
        with page.expect_download() as exported:
            button('CSV', page.get_by_role('dialog')).click()
        exported.value.save_as(evidence / 'reviewed.csv')
        assert 'Correção financeira E3' in (evidence / 'reviewed.csv').read_text(encoding='utf-8-sig')
        source = after['movements'][0]['source']['analysis_id']
        filtered = page.request.get(endpoint + f'?start_date=2026-10-02&end_date=2026-10-02&source={source}&currency=BRL')
        assert filtered.status == 200 and filtered.json()['total'] == 1
        assert page.request.get(endpoint + '?start_date=2026-10-03&end_date=2026-10-02').status == 400
        assert page.request.get(manifest['frontend'] + '/api/pro/document-work/not-found').status == 404
        fixture = manifest['sources'][0]
        document = page.request.get(manifest['frontend'] + '/api/pro/document-work/' + fixture['analysis_id']).json()
        movement = next(m for m in document['movements'] if m['source'].get('source_page') == 2)
        page.goto(manifest['frontend'] + '/central?area=finance&review=' + fixture['analysis_id'] + '&movement=' + movement['id'])
        expect(page.get_by_text('Página 2 de 3', exact=True)).to_be_visible()
        page.locator('canvas.react-pdf__Page__canvas').first.wait_for()
        shot('review-pdf')
        button('Aumentar zoom').click()
        expect(page.get_by_text('110%', exact=True)).to_be_visible()
        button('Próxima página').click()
        expect(page.get_by_text('Página 3 de 3', exact=True)).to_be_visible()
        page.set_viewport_size({'width': 390, 'height': 844})
        button('Original').click()
        page.locator('canvas.react-pdf__Page__canvas').first.wait_for()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        shot('original-pdf-mobile')
        button('Privacidade', page.locator('.w-review-footer')).click()
        expect(page.get_by_role('heading', name='Preferências de privacidade', exact=True)).to_be_visible()
        page.goto(manifest['frontend'] + '/central')
        page.set_viewport_size({'width': 390, 'height': 844})
        expect(heading).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        shot('queue-mobile')
        assert not errors, errors
        (evidence / 'result.json').write_text(json.dumps({'before': 0, 'accepted': 12, 'after': after['total'],
            'correction_confirmed': True, 'original_preserved': True, 'modal_and_mobile_checks': True,
            'browser_errors': errors}, indent=2), encoding='utf-8')
        print('E3: import, styled chooser, fullscreen review, continuous grid, modals, reports, correction, filters and mobile passed.')
    except Exception:
        shot('failure')
        (evidence / 'failure.txt').write_text(page.locator('body').inner_text(), encoding='utf-8')
        raise
    finally:
        browser.close()
