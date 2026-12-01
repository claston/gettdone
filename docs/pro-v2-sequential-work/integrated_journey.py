"""Inspect E.2 correction/save/confirmation/return and the pinned E1-A views.

These are prototype interactions with browser state, not real financial writes.
"""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

OUT = Path(__file__).parent / "evidence"
KEY = "ofx-ux-lab-e2-v1"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    events = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_navigation_timeout(120000)
        page.set_default_timeout(60000)
        expect.set_options(timeout=60000)
        page.goto("http://127.0.0.1:5192/e2", wait_until="domcontentloaded")

        def click(label, *, last=False):
            button = page.get_by_role("button", name=label, exact=True)
            (button.last if last else button).click()
            events.append({"kind": "click", "label": label})

        def state():
            return page.evaluate("key => JSON.parse(localStorage.getItem(key))", KEY)

        def shot(name):
            page.screenshot(path=str(OUT / name))

        page.get_by_role("navigation", name="Navegação E.2").get_by_role("button", name="Conversor", exact=True).click()
        events.append({"kind": "click", "label": "Navegação: Conversor"})
        click("Enviar arquivos")
        click("Adicionar 8 arquivos")
        page.get_by_role("button", name="Revisar resultado", exact=True).nth(1).click()
        events.append({"kind": "click", "label": "Revisar resultado (Flora)"})
        expect(page.locator('[data-ready="true"]').first).to_be_visible()
        original_id = state()["reviewId"]
        shot("e2-review-before.png")
        page.get_by_label("Valor da linha 1", exact=True).fill("2.415,28")
        page.get_by_label("Valor da linha 1", exact=True).press("Tab")
        events.append({"kind": "field_change", "field": "amount", "value": "2.415,28"})
        expect(page.get_by_text("Saldo inicial e movimentações correspondem ao saldo final do extrato.")).to_be_visible()
        preparation = state()["preparations"][original_id]
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_label("Valor da linha 1", exact=True)).to_have_value("2.415,28")
        assert state()["reviewId"] == original_id
        assert state()["preparations"][original_id] == preparation
        events.append({"kind": "reload", "correction_preserved": True, "scope": "localStorage"})
        expect(page.locator('[data-ready="true"]').first).to_be_visible()
        shot("e2-correction-restored.png")
        page.get_by_text("Baixar conversão", exact=True).click()
        events.append({"kind": "click", "label": "Baixar conversão"})
        with page.expect_download() as download:
            click("CSV")
        assert Path(download.value.path()).stat().st_size > 0
        events.append({"kind": "download", "format": "CSV", "bytes": Path(download.value.path()).stat().st_size})
        page.get_by_text("Baixar conversão", exact=True).click()
        events.append({"kind": "click", "label": "Fechar formatos"})
        click("Importar no Financeiro", last=True)
        shot("e2-preview-before-confirmation.png")
        click("Abrir revisão")
        click("Confirmar revisão e próximo")
        next_id = state()["reviewId"]
        assert next_id and next_id != original_id
        events.append({"kind": "advance", "without_list_return": True})
        shot("e2-next-result.png")
        page.keyboard.press("Escape")
        events.append({"kind": "keyboard", "key": "Escape", "purpose": "Close review"})
        events.append({"kind": "list_return", "reason": "Close review to reopen Flora from results"})
        page.get_by_role("button", name="Revisar resultado", exact=True).nth(1).click()
        events.append({"kind": "click", "label": "Reabrir Flora"})
        click("Importar no Financeiro", last=True)
        expect(page.get_by_role("button", name="Importar 1 extrato", exact=True)).to_be_enabled()
        shot("e2-preview-ready.png")
        click("Importar 1 extrato")
        shot("e2-simulated-receipt.png")
        page.keyboard.press("Escape")
        events.append({"kind": "keyboard", "key": "Escape", "purpose": "Close receipt"})
        page.get_by_role("navigation", name="Navegação E.2").get_by_role("button", name="Documentos", exact=True).click()
        events.append({"kind": "click", "label": "Navegação: Documentos"})
        click("flora_vertice_novembro.pdf")
        expect(page.locator('[data-ready="true"]').first).to_be_visible()
        shot("e2-document-return.png")

        page.goto("http://127.0.0.1:5191/e1/a", wait_until="domcontentloaded")
        financial = []
        for label, slug in [("Movimentações", "movements"), ("Contas bancárias", "accounts"),
                            ("Extratos importados", "coverage"), ("Resumo mensal", "summary")]:
            page.get_by_role("navigation", name="Navegação financeira").get_by_role("button", name=label, exact=True).click()
            financial.append(label)
            shot(f"e1a-{slug}.png")
        browser.close()
    (OUT / "e2-events.json").write_text(json.dumps({
        "scope": "Prototypes only; browser state and generated example downloads",
        "events": events, "e1a_views_opened": financial,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"events": len(events), "e1a_views": len(financial)}))


if __name__ == "__main__":
    main()
