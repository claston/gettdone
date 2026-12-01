"""Measure existing UX Lab interactions, not application persistence or acceptance.

Run with the project venv against the unchanged pinned E.2 checkout on port 5192.
The A fixture selects 20 existing examples from three companies and resets review.
Only fixture initialization uses JavaScript; corrections and navigation use the UI.
"""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

OUT = Path(__file__).parent / "evidence"
KEY = "ofx-ux-lab-01-v1"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    events = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        expect.set_options(timeout=60000)
        page.set_default_navigation_timeout(120000)
        page.goto("http://127.0.0.1:5192/a", wait_until="domcontentloaded")
        fixture = page.evaluate("""async () => {
          const m = await import('/src/data.ts');
          const state = m.freshState();
          state.docs = state.docs.filter(d => ['c1','c2','c3'].includes(d.originalClientId)).slice(0,20)
            .map(d => ({...d, reviewed: false, exported: false}));
          localStorage.setItem(m.STORAGE_KEY, JSON.stringify(state));
          return state.docs;
        }""")
        assert len(fixture) == 20
        assert len({d["originalClientId"] for d in fixture}) == 3
        page.reload()
        (OUT / "a-fixture.json").write_text(json.dumps(fixture, ensure_ascii=False, indent=2), encoding="utf-8")

        def click(label, **kwargs):
            page.get_by_role("button", name=label, exact=True).click(**kwargs)
            events.append({"kind": "click", "label": label})

        def state():
            return page.evaluate("key => JSON.parse(localStorage.getItem(key))", KEY)

        def shot(name):
            page.screenshot(path=str(OUT / name), full_page=False)

        shot("a-20-queue.png")
        click("Começar conferência")
        expect(page.get_by_role("dialog")).to_be_visible()
        expect(page.locator('[data-ready="true"]').first).to_be_visible()
        shot("a-sequential-review.png")
        # Defer is observed: this reference closes the review, it does not advance.
        deferred = state()["views"]["a"]["reviewId"]
        click("Continuar depois")
        expect(page.get_by_role("dialog")).to_have_count(0)
        events.append({"kind": "list_return", "reason": "Continuar depois closes review", "id": deferred})
        click("Começar conferência")
        assert state()["views"]["a"]["reviewId"] == deferred

        reviewed = []
        for _ in range(20):
            current = state()
            active = current["views"]["a"]["reviewId"]
            doc = next(d for d in current["docs"] if d["id"] == active)
            if not doc["clientId"]:
                page.get_by_label("Cliente do documento", exact=True).select_option(doc["originalClientId"])
                events.append({"kind": "field_change", "id": active, "field": "client"})
            if not doc["month"]:
                page.get_by_label("Mês do documento", exact=True).select_option(doc["originalMonth"])
                events.append({"kind": "field_change", "id": active, "field": "month"})
            for i, (row, original) in enumerate(zip(doc["transactions"], doc["originalTransactions"], strict=True), 1):
                if row["amount"] != original["amount"]:
                    page.get_by_label(f"Valor do lançamento {i}", exact=True).fill(f"{original['amount'] / 100:.2f}")
                    events.append({"kind": "field_change", "id": active, "field": "amount", "row": i})
            expect(page.get_by_role("button", name="Confirmar e próximo", exact=True)).to_be_enabled()
            if not reviewed:
                shot("a-corrected.png")
                page.reload()
                expect(page.get_by_role("dialog")).to_be_visible()
                assert state()["views"]["a"]["reviewId"] == active
                events.append({"kind": "reload", "active_preserved": True, "scope": "browser localStorage"})
            if doc["kind"] != "statement" and not any(e.get("kind") == "support_seen" for e in events):
                shot("a-support-review.png")
                events.append({"kind": "support_seen", "id": active, "editable_amount": False})
            click("Confirmar e próximo")
            reviewed.append(active)
            assert next(d for d in state()["docs"] if d["id"] == active)["reviewed"]
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert len(set(reviewed)) == 20
        events.append({"kind": "list_return", "reason": "sequence completed"})
        shot("a-sequence-completed.png")
        page.get_by_role("navigation", name="Fila de trabalho").get_by_role("button", name="Conferidos").click()
        events.append({"kind": "click", "label": "Conferidos"})
        for name in [d["name"] for d in fixture[:2]]:
            page.get_by_role("checkbox", name=f"Selecionar {name}", exact=True).check()
            events.append({"kind": "click", "label": f"Selecionar {name}"})
        click("Preparar exportação")
        shot("a-export-selection.png")
        with page.expect_download() as download:
            click("Baixar arquivos")
        events.append({"kind": "download", "filename": download.value.suggested_filename,
                       "bytes": Path(download.value.path()).stat().st_size})
        (OUT / "a-events.json").write_text(json.dumps({
            "reference_commit": "79a7dbbfa22e5422421881fecec06e72e6d63abf",
            "scope": "Prototype A only: synthetic localStorage state, no backend persistence",
            "documents": 20, "companies": 3, "reviewed_ids": reviewed, "events": events,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"documents_reviewed": len(reviewed), "events": len(events)}))
        browser.close()


if __name__ == "__main__":
    main()
