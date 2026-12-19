# REL-03.5.4 • Integridade da identificação bancária

Especificação incremental da EXP-032 sobre `251d1d8` (PR #732), em 19/12/2026.
Aplicam-se a [v1.0](rel-03-5-evidencia-ofx.md), P5 e AR2 da EXP-030 e os
[contratos financeiros](financial-contracts.md). O recorte é a associação bancária.

| Requisito | Invariante e aceite sintético | Contratos |
| --- | --- | --- |
| RF-01 | Ler o par agência e conta do titular, incluindo zeros e DV. C25/C26 devem resultar em 1234 e 123456-7, mesmo com divergência. Nenhuma TED, data ou referência fornece a conta. | P1, P6, CF-01/06 |
| RF-02 | Usar prova inequívoca da parte antes de padrão, inclusive Wise sem linhas. Distinguir emissor, inferência, complemento e conflito. | P1, AR1, CF-03/05 |
| RF-03 | Preservar linhas, repetições, moeda, janela, controles e datas no bloco de origem. Recusar associação ambígua sem unir blocos. | P2–P5, CF-01 a 06 |
| RF-04 | Aceitar complemento coerente, sem promover controle rejeitado. Em 01, 05 e 20 suspender a projeção para destino divergente antes de gravar. Correção e troca não se distinguem pelo valor enviado. Conservar versão e arquivos anteriores. | P5, CF-07 a 10 |
| RF-05 | Edição, exclusão e restauração respeitam a conta mesmo com lançamentos iguais e blocos permutados. Restaurar controles e divergências originais. | P7, CF-02/05/08 |
| RF-06 | Conferir bytes OFX e paridade CSV/XLSX conforme colunas existentes. Preservar opacos e todos os dígitos. Manter a convenção numérica de DV e o algoritmo V2. Auditar mudanças por ocorrência e reimportação. | P6, AR2, CF-10/11 |
| RF-07 | Free e PRO compartilham a proteção sem novas etapas. Preservar consulta, edição, reabertura, downloads e isolamento da incorporação. | P8, AR1, CF-09/11/12 |

Não ativar D + C, H1 ou F6. Sem migration, regravação histórica, nova política
monetária ou alteração de comparadores. H6 exige aprovação específica dos
deltas antes da integração. Evidência de validação somente sintética.

## Causas comprovadas e correções

A primeira rodada de regressão apresentou 15 falhas na base da #732. Entre elas, os dois Bradesco devolviam agência ausente e conta `1234`, a conta Wise não chegava ao arquivo e a solicitação de `0099` gerava uma nova versão nos percursos de edição e de download. O [dossiê por documento](rel-03-5-4-auditoria.md) registra os valores publicados e a evidência de cada mudança de identidade.

| Etapa | Causa observada | Decisão aplicada |
| --- | --- | --- |
| Extração | A sequência `Ag: \| CC:` desloca os dois números para depois dos rótulos. A busca isolada tomava a agência por conta. A grade girada de C29 tinha a coluna composta sob outro cabeçalho. | Ler o par completo no cabeçalho. Conferir a tabela quando também existir. Rejeitar o par incompleto ou contraditório. Não usar uma TED como identificação. |
| Associação | Em C09 a grade sugeria Santander apesar do título Banco Teste. O diagnóstico já preservava dados locais de Wise que faltavam no resumo. | Priorizar o emissor explícito. Um rodapé só vale com nome legal completo, catálogo unívoco, paginação e layout compatível. Aproveitar o leitor Wise inclusive com zero linhas. Preservar a separação de agência, operação e conta do leitor da Caixa. |
| Normalização | A filtragem de caracteres no Free e no escritor transformava uma conta como `A-001x` em outro identificador. | Conservar caixa, zeros e pontuação de opacos. Unir apenas DV numérico simples na saída comum. Preservar no documento o literal que deu origem ao valor. |
| Persistência | O resumo gravava a associação incorreta produzida antes de salvar. Não foi constatada corrupção de uma identificação correta pelo armazenamento. | Aplicar os fatos por bloco da #732 antes de salvar. Uma continuação sem novo cabeçalho pode compartilhar o par documentado. Não completar o par com campos soltos de blocos distintos. Sem migração ou reparo em massa. |
| Revisão e download | Alterar campos de destino reutilizava controles e datas pelo caminho de ajustes, até quando não havia movimentos. | Conferir origem, complemento já salvo e solicitação antes de publicar a nova versão. Aceitar complemento coerente. Divergência sem intenção comprovada retorna HTTP 400 e mantém os arquivos. Não há fluxo novo para transferir lançamentos. |
| Projeção | Uma linha podia substituir controles do bloco. Duas contas distintas podiam resultar na mesma identidade publicada. | Conferir identificador de bloco, conta, moeda, período e controles. Suspender OFX em colisão de contas ou conflito documental de associação. Preservar os formatos fiéis. Manter as regras próprias do OFX nativo. |

## Matriz de associação

| Controle sintético | Base #732 | Resultado esperado e verificado |
| --- | --- | --- |
| C25 e C26 | 237 / 0001 / 1234 no OFX | 237 / 1234 / 1234567. Entradas e saídas de +50 e −20. A divergência de C26 continua sinalizada. |
| C40 e C43–48, Mercado Pago | Código 323 já publicado, apontado como inferido | O nome legal isolado e corroborado permite identificar a origem no rodapé. O código no OFX e os FITIDs permanecem iguais. |
| P01, P05, P20 com destino 0099 | Ajuste aceito apesar da conta de origem. Fechamentos na origem de 1.335,00 em 30/11/2026, 1,50 em 30/04/2026 e 1.030,00 em 29/01/2025, respectivamente | GET com ajustes e edição com saldo explícito recusados. Mesmos bytes de metadados e arquivos antes e depois, inclusive para o caso sem linhas. |
| P06 com complemento e DV unido | Fechamento observado de 0,00 | Mesmo saldo no OFX. Código de banco manual distinguível da conta original. A representação numérica equivalente não troca o destino. |
| P04m, P09 e P10 → P10d → P11 | Zero manual, diferença de um centavo e revisão de seis movimentos | Zero manual permanece distinto de ausência. P09 mantém 1.335,01. Excluir preserva cinco linhas e restaurar recupera integralmente os arquivos de P01 sob relógio fixo. |
| Duas contas, três blocos, mesmas linhas e controles | Duas ocorrências legítimas do mesmo bloco lógico e uma de outra conta | Seis FITIDs distintos. Permutar os blocos preserva os conjuntos por conta. Excluir reduz a cinco sem alterar a outra conta e restaurar recupera a sequência inicial. |
| Emissor ambíguo em texto e OCR | Nenhum dos dois emissores comprovado | Preservar o download padrão com 000. Recusar a atribuição dos saldos a um candidato por ajuste. Ambiguidade no par agência e conta impede a geração de um OFX enganoso. |

## Rastreabilidade

Os testes abreviados abaixo estão em [test_bank_association.py](../backend/tests/test_bank_association.py). A [auditoria H6](rel-03-5-4-auditoria.md) e o [CSV de ocorrências](rel-03-5-4-fitids.csv) permitem conferir as mudanças de identidade.

| RF | Implementação | Teste e evidência |
| --- | --- | --- |
| 01 e 02 | [Segmentação](../backend/app/application/pdf_document_segmentation.py), [emissor](../backend/app/application/bank_identity.py), [fatos por bloco](../backend/app/application/parsers/pdf/ofx_evidence.py) | `test_reordered_bradesco`, `test_recovered_header_reaches_bytes`, `test_inactive_caixa_keeps_operation_out_of_account`, `test_legal_footer_requires_matching_layout_exact_name_and_pagination`. C09, C25–26, C29, C50–52 e P05. |
| 03 e 05 | [Associação](../backend/app/application/bank_association.py), [exportação por conta](../backend/app/application/statement_account_export.py) | `test_identical_movements_and_balances_keep_their_account_after_permutation`, `test_first_row_cannot_rebind_block_controls`, `test_two_distinct_owners_cannot_share_one_ofx_scope`. Comparação dos blocos e dos arquivos. |
| 04 | [Comandos compartilhados](../backend/app/application/review_commands.py), [proveniência](../backend/app/application/ofx_evidence.py) | `test_destination_change_is_atomic`, `test_complement_keeps_zero_and_document_origin`, [Wise via worker](../backend/tests/test_wise_statements_http_real_api.py) e [reabertura de inativos](../backend/tests/test_conversion_workspace_http_real_api.py). P01, P05, P06 e P20. |
| 06 | [Escritor](../backend/app/application/ofx_writer.py), [montagem dos arquivos](../backend/app/application/export_artifact_service.py) | `test_savings_opaque_dv_and_limits`, três ciclos em `test_recovered_header_reaches_bytes` nos casos com movimentos, [vetores V2](../backend/tests/test_ofx_identity.py) e comparação de OFX, CSV e planilhas. |
| 07 | [Revisão Free](../frontend/ofx-convert.js) e motor compartilhado, sem novos campos | `test_free_and_pro_reopen_same_bradesco`, [revisão em navegador](../scripts/smoke_free_review_frontend.py) e [download passivo](../scripts/smoke_passive_download.py). Mesmas ações de envio, conversão e download. |

## Proteção P5 na revisão

A suíte com PostgreSQL na árvore `ad4b84ff` identificou uma regressão em [test_stored_unknown_issuer_never_regains_the_layout_bank_on_export](../backend/tests/test_statement_issuer_evidence.py). O marcador de conflito do emissor impedia todo ajuste de identificação. O teste permanece inalterado. Na árvore `a05177e7`, a verificação considera qual campo foi informado e quais dados financeiros já vinculam o destino. [Testes positivos e negativos](../backend/tests/test_bank_association.py) exercitam o mesmo comando no download e na edição.

| Situação | Decisão e prova |
| --- | --- |
| Complemento independente | Informar a agência não seleciona o emissor. A análise sem banco comprovado mantém o código de compatibilidade 000. Em análise antiga sem identificação de origem, período nem controles, um código manual pode completar a identificação sem herdar o banco sugerido pelo layout. |
| Correção documentada | O par inequívoco da fonte prevalece sobre um resumo ou ajuste antigo incorreto. A equivalência do DV numérico conserva a conta, inclusive seus zeros. A correção exige coincidência com a fonte. |
| Troca de destino | Se um dado conhecido for substituído por outro, recusar a projeção. Na falta de prova documental, também não se substitui um complemento já registrado por outro. Uma tentativa rejeitada não muda os bytes, a versão ou os controles. |
| Emissor conflitante | Não selecionar um banco para receber a conta ou os controles existentes. Verificar também saldo zero, limite manual, referência de fechamento, controles da revisão e período por bloco. Uma parte explicitamente excluída não cria vínculo com o extrato. |
| Conflito estrutural | Pares incompatíveis, contas de blocos distintos e colisões de identidade continuam protegidos. A permissão de complementar uma agência não autoriza unificar contas. |

## Limites operacionais

- O diagnóstico da #732 continua separado da decisão de publicar. Apenas fatos pertinentes à associação entram nessa correção. Layout isolado e padrões históricos não adquirem proveniência documental. CC e CCOR isolados não provam o tipo. A poupança explícita pode ser publicada como SAVINGS.
- A rejeição de destino divergente vale para a nova projeção do extrato PDF. Uma consulta sem ajuste pode retornar um arquivo histórico. Reabrir não reprocessa o PDF, corrige importações anteriores ou reescreve incorporações financeiras. Não há nova identificação global em documentos multiconta.
- O Free mantém **Enviar PDF → Converter → Baixar**. O ajuste no JavaScript evita que a própria revisão perca caracteres e recoloque um banco sugerido pelo layout contra o emissor. O PRO utiliza a mesma verificação no servidor. Não há novo cadastro, solicitação de unidade monetária ou confirmação geral.
- A reversão consiste em reverter os commits da entrega e republicar a versão anterior em uma operação autorizada. Preservar os arquivos e conferir as importações sobrepostas. Reverter código não desfaz importações em software de terceiros.

## Verificações de entrega

A especificação foi registrada em `1c8ec04`, antes da implementação. A base é o merge da #732 em `251d1d8`. As execuções locais foram sequenciais, com o Python do ambiente virtual do projeto e documentos sintéticos.

| Verificação | Resultado |
| --- | --- |
| TIA e PostgreSQL 16 local descartável | Prévia com `--impacted --dry-run --explain`, seguida de `--impacted` com complementos por comportamento. 489 testes passaram. A prévia ampliada selecionou 38 módulos. Para as lacunas por nome, foram incluídos testes de segmentação, comandos de revisão, exportação por conta e verificações de navegador. |
| Regressão e paridade | Após a correção de P5, 313 testes direcionados passaram, incluindo o teste original de emissor desconhecido. Os testes HTTP que antes aceitavam a conta divergente passaram a exigir recusa, além do sucesso no destino de origem. |
| Backend sem filtro, `scripts/test_backend.py --workers 1` | 6.710 passaram, 46 foram ignorados e duas falhas eram esperadas. Nenhuma falha inesperada em 22 min 03 s. PostgreSQL 16 local descartável para os testes canônicos. Os 46 ignorados dependem de outras configurações de banco (42), instâncias do PRO (3) ou Tesseract (1). |
| Navegador e frontend | Playwright passou em revisão, download passivo, editor e multiconta do Free. O PRO passou em 521 testes de 74 arquivos. Sessão administrativa aprovada. |
| HTTP local | O contrato atual devolve 405 para `POST /analyze`. A jornada ativa devolveu 200 para `POST /convert` com CSV, consulta de relatório e os três downloads. OFX inválido retornou 400. Testes HTTP usam PDFs no Free e no PRO e incluem reabertura pelo worker. |
| Lint | Ruff, sintaxe do JavaScript, navegação, texto UTF-8, verificação de tipos do PRO e ESLint sem erros. |
| Compatibilidade | Revisão com 170 estados e zero diferenças. H2 com 90 PDFs e 21 diferenças autorizadas em sete deles para cada referência. As outras 96 diferenças contra a referência congelada são herdadas. O [aceite H6](rel-03-5-4-auditoria.md#aceite-h6) documenta o vínculo à árvore definitiva e a correção da referência congelada. |

Para repetir a comparação no checkout da entrega, execute cada comando separadamente na raiz. Ambos devem retornar código 0. Confira no relatório PDF que as diferenças diretas têm aceite explícito e que a comparação congelada preserva os 96 aceites herdados. O comparador de revisão deve retornar 170 estados sem divergências.

```powershell
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref 251d1d8 --approvals docs/transaction-document-approvals.json
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref 251d1d8 --approvals docs/transaction-document-approvals.json
```
