# E.1 — Capturas das alternativas financeiras

Geradas pelos [roteiros Playwright](../tests/finance.spec.ts), com dados reiniciados e cenários reproduzíveis. Desktop: viewport 1440 × 1000. Celular: viewport 390 × 664, emulação Chromium; páginas completas podem ser mais altas. As imagens de detalhe mostram somente a janela visível.

| Tela | Desktop | Celular |
| --- | --- | --- |
| E1-A — Movimentações | [Abrir](screenshots/desktop-e1-a-movimentacoes.png) | [Abrir](screenshots/mobile-e1-a-movimentacoes.png) |
| E1-A — Agrupamento por categoria | [Abrir](screenshots/desktop-e1-a-agrupamentos.png) | [Abrir](screenshots/mobile-e1-a-agrupamentos.png) |
| Detalhe de uma movimentação | [Abrir](screenshots/desktop-e1-detalhe.png) | [Abrir](screenshots/mobile-e1-detalhe.png) |
| Extrato original | [Abrir](screenshots/desktop-e1-origem.png) | [Abrir](screenshots/mobile-e1-origem.png) |
| Cobertura e arquivos importados | [Abrir](screenshots/desktop-e1-cobertura.png) | [Abrir](screenshots/mobile-e1-cobertura.png) |
| E1-B — Financeiro | [Abrir](screenshots/desktop-e1-b-financeiro.png) | [Abrir](screenshots/mobile-e1-b-financeiro.png) |
| E1-B — Detalhamento das saídas de novembro | [Abrir](screenshots/desktop-e1-b-detalhamento.png) | [Abrir](screenshots/mobile-e1-b-detalhamento.png) |
| E1-B — Conta sem extrato em novembro | [Abrir](screenshots/desktop-e1-b-parcial.png) | [Abrir](screenshots/mobile-e1-b-parcial.png) |

## E1-A — Movimentações

![Consulta tabular em desktop](screenshots/desktop-e1-a-movimentacoes.png)

## E1-B — Financeiro

![Visão financeira em desktop](screenshots/desktop-e1-b-financeiro.png)

## Detalhe no celular

![Detalhe de uma movimentação no celular](screenshots/mobile-e1-detalhe.png)

Para atualizar somente estas capturas:

```powershell
npx playwright test tests/finance.spec.ts --grep capturas
```

As imagens complementam o protótipo navegável. O menu móvel, a rolagem horizontal das tabelas, o detalhamento e os downloads também são exercitados pelos testes; Safari e dispositivos físicos não foram validados.
