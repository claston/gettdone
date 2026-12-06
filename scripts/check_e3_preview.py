"""Browser acceptance of E3 against the disposable local API; never production."""
import json
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
manifest=json.loads((ROOT/'tmp/e3-preview/runtime/manifest.json').read_text(encoding='utf-8'))
assert manifest['frontend']=='http://127.0.0.1:3203' and manifest['schema'].startswith('ofx69_test_')
evidence=ROOT/'tmp/e3-preview/evidence'
evidence.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={'width':1440,'height':1000})
    page.set_default_timeout(60000)
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    try:
        page.goto(manifest['frontend']+'/central')
        page.get_by_label('E-mail',exact=True).fill(manifest['email'])
        page.get_by_label('Senha',exact=True).fill(manifest['password'])
        page.get_by_role('button',name='Entrar',exact=True).click()
        page.get_by_role('heading',name='Menos pendências. Mais feito.').wait_for()
        reject=page.get_by_role('button',name='Recusar opcionais',exact=True)
        if reject.is_visible(): reject.click()
        headers={'Origin':manifest['frontend'],'X-OFX-Pro-Client':'web'}
        client=page.request.post(manifest['frontend']+'/api/pro/organization/clients',headers=headers,data={'name':'E3 '+uuid4().hex[:6],'trade_name':'','tax_id':None}).json()['id']
        account=page.request.post(manifest['frontend']+'/api/pro/organization/accounts',headers=headers,data={'client_id':client,'name':'Conta E3','bank_code':'001','branch':'1234','account_number':'9876'}).json()['id']
        page.get_by_role('button',name='Atualizar',exact=True).click()
        queue_heading=page.get_by_role('heading',name='Menos pendências. Mais feito.')
        heading_before=queue_heading.bounding_box()
        page.get_by_role('button',name='Importar documentos',exact=True).click()
        import_dialog=page.get_by_role('dialog',name='Importar documentos',exact=True)
        expect(import_dialog).to_be_visible()
        assert queue_heading.bounding_box()==heading_before, 'Opening import moved the queue'
        assert import_dialog.evaluate('(d) => d.contains(document.activeElement)'), 'Dialog must own keyboard focus'
        page.screenshot(path=str(evidence/'import-dialog.png'),full_page=True)
        page.keyboard.press('Escape')
        expect(import_dialog).not_to_be_visible()
        expect(page.get_by_role('button',name='Importar documentos',exact=True)).to_be_focused()
        page.set_viewport_size({'width':390,'height':844})
        page.get_by_role('button',name='Importar documentos',exact=True).click()
        expect(import_dialog).to_be_visible()
        assert import_dialog.evaluate('(d) => d.scrollWidth <= d.clientWidth'), 'Mobile import dialog overflows'
        page.keyboard.press('Tab')
        assert import_dialog.evaluate('(d) => d.contains(document.activeElement)'), 'Dialog must retain keyboard focus'
        page.screenshot(path=str(evidence/'import-dialog-mobile.png'),full_page=True)
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':1440,'height':1000})
        page.get_by_role('button',name='Importar documentos',exact=True).click()
        name='extrato-e3-'+uuid4().hex[:6]+'.csv'
        original=b'date,description,amount\n2026-10-02,Recebimento E3,125.50\n2026-10-03,Pagamento E3,-25.25\n'
        page.get_by_label('Arquivos para importar').set_input_files({'name':name,'mimeType':'text/csv','buffer':original})
        page.get_by_role('button',name='Importar',exact=True).click()
        page.get_by_role('button',name=name,exact=True).wait_for(timeout=180000)
        print('Uploaded and processed',flush=True)
        page.screenshot(path=str(evidence/'documents.png'),full_page=True)
        page.get_by_role('button',name=name,exact=True).click()
        page.get_by_role('heading',name=name,exact=True).wait_for()
        page.get_by_label('Cliente',exact=True).select_option(client)
        page.get_by_label('Conta não identificada no arquivo',exact=True).select_option(account)
        page.get_by_role('button',name='Salvar identificação',exact=True).click()
        expect(page.get_by_role('button',name='Salvar identificação',exact=True)).to_be_enabled()
        page.get_by_label('Descrição 1',exact=True).fill('Recebimento conferido E3')
        page.get_by_role('button',name='Salvar alterações',exact=True).click()
        expect(page.get_by_role('button',name='Salvar alterações',exact=True)).to_be_disabled()
        page.get_by_role('button',name='Concluir conferência',exact=True).click()
        expect(page.get_by_role('button',name='Enviar para…',exact=True)).to_be_enabled()
        before=page.request.get(manifest['frontend']+f'/api/pro/financial-center/clients/{client}?month=2026-10')
        assert before.status==200 and before.json()['total']==0,before.text()
        page.screenshot(path=str(evidence/'review.png'),full_page=True)
        page.get_by_role('button',name='Enviar para…',exact=True).click()
        expect(page.get_by_role('dialog',name='Enviar para a Central Financeira')).to_be_visible()
        page.screenshot(path=str(evidence/'send-dialog.png'),full_page=True)
        with page.expect_response(lambda r:r.url.endswith('/confirm') and r.request.method=='POST') as confirmed:
            page.get_by_role('button',name='Confirmar envio',exact=True).click()
        assert confirmed.value.status==200,confirmed.value.text()
        receipt=confirmed.value.json()
        assert receipt['accepted_count']==2
        print('Reviewed and incorporated',flush=True)
        page.get_by_role('cell',name='Recebimento conferido E3',exact=True).wait_for()
        page.screenshot(path=str(evidence/'movements.png'),full_page=True)
        for view in ['Resumo mensal','Contas bancárias','Extratos']:
            page.get_by_role('button',name=view,exact=True).click()
            expect(page.get_by_role('heading',name=view,exact=True)).to_be_visible()
        page.get_by_role('button',name=name,exact=True).click()
        page.get_by_label('Descrição 1',exact=True).fill('Correção financeira E3')
        page.get_by_role('button',name='Confirmar correção no Financeiro',exact=True).click()
        before=page.request.get(manifest['frontend']+f'/api/pro/financial-center/clients/{client}?month=2026-10').json()
        assert before['movements'][0]['description']=='Recebimento conferido E3'
        page.get_by_label('Motivo da correção').fill('Conferência do histórico no original')
        with page.expect_response(lambda r:'/api/pro/document-work/' in r.url and r.request.method=='POST') as corrected:
            page.get_by_role('button',name='Confirmar atualização',exact=True).click()
        assert corrected.value.status==200,corrected.value.text()
        expect(page.get_by_label('Descrição 1',exact=True)).to_be_enabled()
        after=page.request.get(manifest['frontend']+f'/api/pro/financial-center/clients/{client}?month=2026-10').json()
        assert after['movements'][0]['description']=='Correção financeira E3'
        expect(page.locator('pre')).to_contain_text('Recebimento E3,125.50')
        page.reload()
        expect(page.get_by_label('Descrição 1',exact=True)).to_have_value('Correção financeira E3')
        with page.expect_download() as exported:
            page.get_by_label('Exportar como',exact=True).select_option('csv')
        exported.value.save_as(evidence/'reviewed.csv')
        assert 'Correção financeira E3' in (evidence/'reviewed.csv').read_text(encoding='utf-8-sig')
        assert page.request.get(manifest['frontend']+'/api/pro/document-work/not-found').status==404
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile review overflows'
        page.screenshot(path=str(evidence/'review-mobile.png'),full_page=True)
        page.get_by_role('button',name='Menu',exact=True).click()
        page.get_by_role('button',name='Central de Documentos',exact=True).click()
        expect(page.get_by_role('heading',name='Menos pendências. Mais feito.')).to_be_visible()
        expect(page.locator('.w-sidebar')).not_to_have_class('w-sidebar open')
        expect(page.get_by_text('Carregando documentos…',exact=True)).not_to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile queue overflows'
        page.screenshot(path=str(evidence/'mobile.png'),full_page=True)
        assert not errors,errors
        (evidence/'result.json').write_text(json.dumps({'before':0,'accepted':2,'after':after['total'],'correction_confirmed':True,'original_preserved':True,'browser_errors':errors},indent=2),encoding='utf-8')
        print('E3: import, identify, review, confirm, reports, correction, reload and mobile passed.')
    except Exception:
        page.screenshot(path=str(evidence/'failure.png'),full_page=True)
        (evidence/'failure.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
        raise
    finally:
        browser.close()
