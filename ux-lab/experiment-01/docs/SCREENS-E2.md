# E.2 — Capturas das jornadas integradas

17 capturas geradas pelo [roteiro Playwright](../tests/integrated.spec.ts), com dados reiniciados e ações reproduzíveis. Desktop: viewport 1440 × 1000. Celular: viewport 390 × 664, emulação Chromium. Capturas da página completa podem ser mais altas; as janelas de revisão e importação mostram a área visível.

| Jornada / tela                                       | Desktop                                           | Celular                                            |
| ---------------------------------------------------- | ------------------------------------------------- | -------------------------------------------------- |
| Carteira de clientes                                 | [Abrir](screenshots/desktop-e2-clientes.png)      | [Abrir](screenshots/mobile-e2-clientes.png)        |
| Empresa — Financeiro / resumo mensal                 | [Abrir](screenshots/desktop-e2-financeiro.png)    | [Abrir](screenshots/mobile-e2-financeiro.png)      |
| Empresa — Movimentações                              | [Abrir](screenshots/desktop-e2-movimentacoes.png) | [Abrir](screenshots/mobile-e2-movimentacoes.png)   |
| Conversor — oito arquivos recebidos                  | [Abrir](screenshots/desktop-e2-conversor.png)     | [Abrir](screenshots/mobile-e2-conversor.png)       |
| Revisor compartilhado — diferença na extração        | [Abrir](screenshots/desktop-e2-revisao.png)       | [Abrir](screenshots/mobile-e2-revisao.png)         |
| Original durante a revisão                           | [Lado a lado](screenshots/desktop-e2-revisao.png) | [Aba Original](screenshots/mobile-e2-original.png) |
| Prévia — destino, valores e restrições               | [Abrir](screenshots/desktop-e2-previa.png)        | [Abrir](screenshots/mobile-e2-previa.png)          |
| Resultado — dois extratos / 26 movimentos importados | [Abrir](screenshots/desktop-e2-resultado.png)     | [Abrir](screenshots/mobile-e2-resultado.png)       |
| Documentos — consulta de notas fiscais               | [Abrir](screenshots/desktop-e2-documentos.png)    | [Abrir](screenshots/mobile-e2-documentos.png)      |

## Financeiro

![Resumo mensal sem gráfico](screenshots/desktop-e2-financeiro.png)

## Conversão e revisão

![Revisão com original ao lado dos dados extraídos](screenshots/desktop-e2-revisao.png)

## Prévia no celular

![Destino e confirmação da importação no celular](screenshots/mobile-e2-previa.png)

Para atualizar somente essas capturas, execute na pasta do laboratório:

```powershell
npx playwright test tests/integrated.spec.ts --grep capturas
```

Os testes também exercitam os fluxos que não aparecem integralmente nas imagens: correção e confirmação, conta nova, retorno ao Financeiro, reimportação, download, upload real sem extração, consulta do original, identificação de documentos e retomada após recarregar.
