# REL-02.6.4.1 — Paridade financeira entre representações

## Diagnóstico e decisão

Na base `0cb7c4a`, o PDF multiconta perdia a validação das linhas ao editar. O exportador também comparava os lançamentos já alterados com o fechamento de origem. Mesmo compensar valores ou voltar à sequência inicial não restabelecia o saldo. O OFX nativo já distinguia a observação bancária da revisão.

A [revisão por bloco](../backend/app/application/review_balances.py) compartilha entre PDF e OFX a primeira assinatura de identificadores, datas e valores ativos, o líquido original e a variação. A [orquestração](../backend/app/application/review_commands.py) preserva a referência entre salvamentos e reaberturas. A [exportação](../backend/app/application/statement_account_export.py) usa a elegibilidade de origem. O PDF requer controles validados, limites conhecidos, movimentos dentro do período e soma original conciliada. Uma edição não habilita um bloco rejeitado. Sem evidência confiável no estado legado, não se recupera automaticamente uma validação perdida.

O PDF usa a abertura impressa para calcular posições. Datas fora do período suspendem essa projeção e indicam o limite afetado. O OFX respeita seus próprios intervalos e datas, sem deduzir abertura de um saldo final. Não se somam contas. Free e PRO identificam a conta na revisão e avisam antes do download. Não houve alteração em leitores, FITID, chaves, conciliação entre contas, conversão inicial, política de conta única ou troca de conta.

## Matriz Santander

Valores em reais. A variação corresponde ao líquido revisado menos o inicial. A diferença corresponde ao fechamento impresso menos o calculado. A conta A é 0017 / 12345-6 e a B é 0039 / 98765-4. As aberturas impressas são 100 e 200. Os dois fechamentos são elegíveis e permanecem datados de **30/09/2026**. A comparação usa a mesma operação antes e depois do reparo.

| Representação e operação | Ativos | Original | Calculado | Variação | Diferença | LEDGERBAL antes → depois |
|---|---|---:|---:|---:|---:|---|
| A, PDF multiconta inicial ou edição de texto | +50 −20 | 130 | 130 | 0 | 0 | 130 → 130 |
| A, alterar crédito | +60 −20 | 130 | 140 | +10 | −10 | ausente → 130 |
| A, compensar | +60 −30 | 130 | 130 | 0 | 0 | ausente → 130, ainda editado |
| A, retornar manualmente | +50 −20 | 130 | 130 | 0 | 0 | ausente → 130, estado financeiro de origem |
| A, excluir crédito | −20 | 130 | 80 | −50 | +50 | ausente → 130 |
| A, restaurar crédito original | +50 −20 | 130 | 130 | 0 | 0 | ausente → 130, OFX original |
| A, PDF único | Mesma sequência | 130 | 130, 140, 130, 130, 80, 130 | 0, +10, 0, 0, −50, 0 | 0, −10, 0, 0, +50, 0 | 130 → 130 sempre |
| A, OFX reimportado com uma ou duas contas | Mesma sequência | 130 | desconhecido | 0, +10, 0, 0, −50, 0 | não aferível | 130 → 130 sempre |
| B, PDF multiconta | +50 −20 | 230 | 230 | 0 | 0 | 230 → 230 sempre |
| B, OFX reimportado | +50 −20 | 230 | desconhecido | 0 | não aferível | 230 → 230 sempre |

O retorno manual recupera a assinatura financeira inicial. Restaurar reativa uma linha excluída com seus valores salvos. Nos dois testes acima os bytes do OFX retornam ao original. Uma compensação sem a sequência original continua identificada como edição. Na reimportação, o OFX preserva os lançamentos e a observação datada, sem transportar a abertura do PDF ou o histórico de avisos.

## Testes que detectam a falha

- Na base, a seleção inicial teve 9 falhas e 7 sucessos. Oito falhas reproduziram a supressão em PDF nativo, OCR simulado e percursos Free e PRO. Outra revelou uma posição impressa de 231 substituída por 230 ao reverter uma edição.
- [Paridade e ida e volta](../backend/tests/test_statement_review_parity.py) exigem resultados numéricos independentes nas quatro combinações de formato e número de contas. Incluem texto, valor, compensação, recarga, retorno manual, exclusão, restauração, datas, bloco vazio, zero, variações opostas, controle rejeitado e estado legado. Os testes de datas usam PDF nativo e dois modos de OCR simulado.
- Em [test_statement_account_exports.py](../backend/tests/test_statement_account_exports.py), `test_http_account_scopes_are_visible_and_preserved_in_every_export` exigia a ausência de saldo em A após editar o crédito. A edição mudou o cálculo para 140 e preservou a observação de 130. Agora exige um único fechamento por bloco com a respectiva data, mantém as verificações de banco, contas, movimentos e ajustes recusados e verifica a diferença de −10 e o CSV. O teste do worker PRO reabre o lote e confere o OFX restaurado.
- [Free](../backend/tests/test_ofx_accounts_frontend.py) e [PRO](../pro/src/components/workspace/document-download.test.tsx) verificam os avisos por conta. O resumo das duas planilhas ganha três colunas quando há revisão de PDF multiconta. Os campos ficam vazios onde não há comparação ou variação aplicável.

## Conta única e limites da política

A tentativa de aplicar o filtro de troca de conta ao download comum retirava também observações publicadas com aviso. Os sete testes parametrizados de conta única falharam na candidata `63ebeaf` pela ausência de `BALAMT`. A retirada dessa regra repõe o resultado da base sem promover controles. Cada teste exige movimentos, valor, data, `financial_controls_validated=0`, aviso nas linhas e recomendação de revisão. [A troca de conta com OCR reprovado](../backend/tests/test_image_statement_print_wrapper.py) continua sem herança automática e um ajuste manual explícito de zero continua possível.

| Documento sintético | Abertura impressa | Créditos | Débitos em módulo | Observação mantida e data OFX em 2026 | Motivo para continuar revisando |
|---|---:|---:|---:|---|---|
| BB `bb_header_period` | 100 | 0 | 30 | 70 em 07/10 | Abertura e débito em setembro fora do cabeçalho de outubro. Há saldo explícito em 07/10. |
| BB `bb_pending_marker_mismatch` | 100 | 250 | 0 | 350 em 31/08 | Posição 151 em vez de 150 no bloqueio. A liberação entra uma vez e o fechamento confirma 350. |
| Bradesco `bradesco_printed_totals_diverge` | 100 | 50 | 20 | 130 em 17/12 | Totais impressos de 100 e 50 conflitam com os lançamentos. Posição e resumo final mostram 130. |
| Mercado Pago `mercado_inconsistent_totals` | 10 | 70 | 20 | 60 em 04/07 | Resumo de entradas 71. Posições e saldo final sustentam 60. |
| Sicoob `sicoob_detached_pending_idle_day_True` | 100 | 250 | 20 | 330 em 03/07 | Dia bloqueado com 151 em vez de 150. Fechamento diário e resumo mostram 330. |
| Sicoob `sicoob_split_balance_True` | 100 | 60 | 20 | 140 em 03/07 | Posição intermediária de 131 em vez de 130. Posição final e resumo mostram 140. |
| Sicredi `sicredi_combined_True` | 100 | 50 | 40 | 110 em 04/08 | Duas posições conflitantes e abertura derivada inconsistente. Investigação separada. |

Nos primeiros seis casos havia evidência da posição final além da soma aritmética. O teste de [Bradesco com seis páginas](../backend/tests/test_bradesco_merged_ocr_columns.py) também falhou em Free e PRO antes da retirada da regra. Mantém os 12 lançamentos e a posição observada de 87, embora −100 + 300 − 120 resulte em 80. A diferença de +7 exige revisão.

### Sicredi para investigação independente

No OCR sintético `sicredi_combined_True`, a primeira linha e o leitor indicam abertura 100. Em 03/08 há dois débitos legítimos de 20. A primeira posição é 79 contra 80. A segunda é 60 contra 59 a partir de 79. O crédito de 50 em 04/08 leva a 110. Com a validação global recusada, [a conversão](../backend/app/application/conversion_pipeline.py) usa a abertura inferida por `opening_from_posting`, 79 − (−20) = 99. Isso projeta 109 em vez dos 110 obtidos com a abertura impressa. O defeito já existe em `0cb7c4a`. A observação de 04/08 não comprova encerramento em 31/08. Mantidos o alerta, os dois débitos e a saída histórica. A precedência das evidências e a natureza do fechamento permanecem em aberto.

## Aceite multiconta

Em 17/12/2026 o responsável pelo produto autorizou exclusivamente as diferenças multiconta auditadas sob condição de equivalência semântica e correspondência exata. A autorização excluiu as 14 diferenças de PDF, sete perante a base e sete perante a referência congelada.

- Base `0cb7c4ac77649ee29e89b1788e3031cbf00f4821`. Árvore de aplicação auditada `86d2bfb85040681c2155ee2c51dd096f1bac15c4`. Árvore final `d6872202b4713fc6bccd91e2f19d61063dd52cd5`.
- O [registro de aprovações](transaction-document-approvals.json) vincula somente a árvore final às 2.332 entradas de revisão. Os 170 casos completos coincidiram entre candidatas. A lista ordenada coincidiu em cenário, caminho, operação, tipo e valores. SHA-256 do JSONL auditado e regenerado em UTF-8 compacto, sem escape ASCII e com LF final, `a7b42ecfbb301d0792629c2c7ed2c766c2f184edc61063435dca6ed8324aa35c`.
- Das 170 capturas, 140 permanecem iguais à base. As outras 30 representam 15 ações em armazenamento local e S3 simulado. Cada ação tem o mesmo resultado nos dois. Repetições, recibos e rejeições voltam a capturar o estado. As diferenças se distribuem por **1.368** campos de metadados, **274** de respostas, **362** células de converted.xlsx, **298** de report.xlsx e **30** arquivos OFX.
- Nas 460 cópias de linhas conferidas, mudaram apenas posições derivadas, avisos e estado da revisão. Os 126 movimentos OFX são idênticos, inclusive valores, sinais, datas, descrições e FITIDs. Em cada OFX, retirar exclusivamente o agregado de 130 em 30/09 reproduz a base. Identidade bancária, CSV e linhas e bloco de B permanecem iguais. No resumo, B recebe células vazias nas novas colunas.

| Estados do comparador | Ativos de A | Variação | Resultado |
|---|---|---:|---|
| 20 | −2,75 em abril e −20 em setembro | −52,75 | Aviso de data anterior, sem cálculo |
| 8 | −2,75 e +12,34 em abril e −20 em setembro | −40,41 | Aviso de data anterior, sem cálculo |
| 2 | −20 em setembro | −50 | Calculado 80, diferença +50 |

O `restore` do comparador reativa um lançamento já editado em abril. A volta à série original está coberta separadamente. Em cópias sintéticas, o comparador rejeitou alterações isoladas de um centavo no OFX, JSON e XLSX e a remoção do segundo débito Sicredi, inclusive quando se retirou somente o movimento OFX de FITID distinto. As aprovações de revisão exigem base e árvore exatas. Após integração, resultados idênticos à nova base não produzem diferença. A referência congelada de PDF aceita herança apenas quando a diferença já consta da base confiável.

## Alcance da validação

Somente documentos sintéticos, com OCR e S3 simulados. Sem mudança de baselines, tolerâncias, verificadores, TIA ou esquema persistente. A revisão acrescenta metadados temporários e colunas de resumo. Não houve certificação com importadores externos ou consumidores posicionais de planilhas. A data do último movimento ainda serve de referência de compatibilidade quando o documento não comprova a data do fechamento. A identificação incompleta nos casos BB pendente e Mercado Pago e a leitura de agência e conta no Bradesco de totais divergentes são limitações anteriores, sem mudanças nesta entrega.

No Free, o Chromium em 390 e 1.440 px mostrou a diferença de 10 ao salvar e recarregar. Cancelar OFX, Excel e CSV nas duas larguras impediu as seis requisições. Confirmar o OFX preservou os saldos datados e retornar ao original retirou o aviso. A API local respondeu 200 em `POST /convert` e `GET /report/{id}`, 404 para relatório inexistente e 405 em `POST /analyze`, retirado anteriormente conforme [o teste HTTP](../scripts/smoke_api_http.py).

Para reproduzir os comparadores a partir da raiz, com o ambiente virtual do projeto e a aplicação commitada, execute os comandos abaixo. A comparação de revisão deve encontrar somente as 2.332 diferenças autorizadas em 170 casos. A comparação direta de 90 PDFs deve permanecer sem diferenças financeiras. A comparação congelada deve herdar as 59 diferenças da base.

```powershell
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref 0cb7c4a --approvals docs/transaction-document-approvals.json --output-dir tmp/rel-02641-review-final
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref 0cb7c4a --approvals docs/transaction-document-approvals.json --output-dir tmp/rel-02641-pdf-validado
```
