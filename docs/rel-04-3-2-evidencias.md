# EXP-041 · REL-04.3.2 · Evidências de integridade

20/12/2026. [Especificação e vínculos RC/CF](rel-04-3-2-especificacao.md) · [89 comparações sintéticas](rel-04-3-2-cenarios.csv) · [Testes](../backend/tests/test_native_cash_integrity.py)

## Parecer executivo

Os três P0 e os seis P1 foram reproduzidos e corrigidos no conjunto de prova. A correção de BX5 é uma recusa por falta de dia após Total. A variante com dia explícito recupera as cinco linhas. SX2, IX9 e IX13 recuperam os quatro movimentos e exigem revisão dos controles contraditórios. Não há evidência de perda de disponibilidade em documentos corretos da amostra. Não se mediu incidência em produção.

Os seis originais da EXP-037 conservaram o resultado da EXP-039. Três documentos com 57 movimentos conferidos e três recusas de controle. A jornada Free continua sem campos, cadastro ou confirmação obrigatória adicional. A próxima decisão cabe à revisão independente. Esta entrega não aprova integração.

## Reprodução e classificação

A base A foi 104c3c5029b9e92b866d9ff6855efd337c6edf9d. Na consulta à PR #737, B continuava em f2e1efae5201a5cd88afb540c060da4a65ca1f76, dez commits e árvore de aplicação a07b336ff9de732f832de8ce325c3795e676e72e. C foi medida em 5ec27a6bb1935b03c24b00d0094486534a61f3ab. A branch original da PR foi preservada.

Em cópias isoladas dos três commits, executar os scripts originais da EXP-040 conforme reproducao.md, com executar.py para cada versão, com e sem extra, e controles.py. Foram verificados os 593 hashes de entrega e as entradas dos dois conjuntos. Nenhum PDF foi regenerado. O script privado final_abc.py chama o extrator original de comparar.py, verifica A e B contra os resultados arquivados e classifica C separadamente. publish_matrix.py verifica as diferenças por ocorrência antes de gerar a projeção pública. As entradas, os relatórios por formato e abc.csv ficam em tmp/rel0432 no checkout original.

| Referência | HTTP 400 | HTTP 200 com revisão | HTTP 200 seguro | Total |
| --- | ---: | ---: | ---: | ---: |
| A | 73 | 11 | 5 | 89 |
| B | 36 | 21 | 32 | 89 |
| C | 43 | 27 | 19 | 89 |

B → C preservou 72 resultados nos campos comparados. Das 17 mudanças, oito recusas justificadas, uma nova conversão sob revisão, sete conversões mantidas com revisão nova e uma correção de histórico. Oito recusas abrangem B13, BX1, BX2, BX5, S16, SX3, SX5 e IX12. Destas, B13 e BX2 já não ofereciam OFX. O restante do risco atingia também a prévia e as planilhas. Em C os nove casos alterados que convertem têm OFX, CSV e XLSX.

Classificação acumulada desde A, preservando os méritos da EXP-039 nos casos inalterados e reavaliando os 17 deltas de C. São 29 correções comprovadas, 30 comportamentos corretos preservados, 8 recusas justificadas, 9 defeitos preexistentes, 6 limitações contratuais, 5 ambiguidades, 2 inconclusivos e nenhuma regressão nova observada. A categoria de limitação inclui os quatro cenários sem suporte na avaliação original. A recusa de S16 reconhece o número órfão, sem concluir que seja débito.

## Nove causas e critérios de aceite observados

| Achado | B e mecanismo | C e prova |
| --- | --- | --- |
| F01 P0 | BX5 terminava no Total e só via resíduo com nova data. 3/5 seguros, +5 e −5 ausentes com saldo −0,58. | Sem dia comprovado, HTTP 400 antes da prévia. Com dia na folha seguinte, cinco sob revisão. BX3 passa de recusa a cinco, com +5 e −5 em 03/05, sem LEDGERBAL global. A data de grupo continua entre páginas antes do Total. |
| F02 P1 | B13 e BX2 uniam CC distintas por reconhecer só rótulos extensos. | Identidade do cabeçalho antes da união. Recusa nas duas variantes sem blocos autônomos. Agência e dígitos iniciais também distinguem os titulares. A grafia equivalente converte. |
| F03-S P0 | SX2 interrompia a grade no saldo, entregava só dois créditos de 13,27. | Até Saldos por Período, mais −5 e +5 em 30/04, documentos 00827 e 00828, posições 21,54 e 26,54. Quatro linhas com revisão. O subtotal de créditos não contempla o par. |
| F03-I P0 | IX9 e IX13 ignoravam o restante da folha e a segunda grade. 2/4 com saldo 27,27. | Quatro com revisão, −6,02 e +6,02 em 05/03 nas páginas de origem, posições 21,25 e 27,27. As somas do resumo ficaram desatualizadas. Os anexos tipados não entram no caixa. |
| F04-A P1 | SX0, SX1, SX5 e S16 tratavam como ausente um resíduo de 9,91. | Rótulos legíveis conflitantes conservam os dois créditos sob revisão. Rótulo danificado e quantia avulsa geram recusa. S01 e S04 preservam ausência limpa e zero impresso. |
| F04-B P1 | SX3 incorporava dois PIX de 17/04 ao histórico de 16/04. | Recusa mesmo sem documento ou valor, como em S18 com referência. Data na descrição permanece texto. |
| F05 P1 | IX12 atribuía 01/03 a pagamento sem dia após nova abertura. IX5 e IX6 tinham conflitos menos conclusivos. | IX12 recusado. IX5 e IX6 preservam os dois movimentos, pedem conferência do período e não afirmam erro de soma. IX0 e IX4 preservam viradas de mês e ano. |
| F06 P1 | BX1 usava 30/04 e chegava a seguro com posição em 01/05. | As duas aberturas não datam o PIX. Ambas recusadas sem dia de movimento. A contraprova datada permanece segura. |
| F07 P1 | BX6 perdia duas linhas após a distância fixa de 12 pontos. | A primeira descrição inclui FAVORECIDO SINTETICO e LOTE AZUL nos três formatos. B06 continua com três ocorrências. Rodapé de atendimento excluído. |

F01 e F04-A são guardas insuficientes novas. Em F02, F03-S, F03-I, F04-B, F05 e F06 a nova aceitação expôs regras anteriores incompletas. Os controles SX2-zero, SX3-zero e IX9/13-posterior reproduziram os cortes ou a absorção em A. A atribuição de origem para os demais combina fluxo de código e comparação diferencial. F07 já ocorria em A com valores também errados e recomendação de revisão. A análise conta nove pontos de falha independentes, agrupáveis em fronteiras, contexto e cobertura de células.

## Proteções permanentes

O primeiro ciclo teve 22 falhas e 3 controles aprovados em B, inclusive perda do par com líquido correto. Repetimos isoladamente as quatro falhas temporais. Acrescentamos três contraprovas vermelhas de data e moeda e uma de investimento. O arquivo reúne 29 casos parametrizados. As provas complementam as variantes e mutações da REL-04.3.

| PF | Caso automatizado | Propriedade |
| --- | --- | --- |
| 01 | test_pair | +7/−7 e +250/−250 em três bancos. Uma linha vira três. Crédito e débito bruto crescem igualmente, líquido e saldo ficam em 50. Ordem, descrição, documento, conta, dia e três formatos. |
| 02 | test_itau_and_santander_tail_with_contradictory_totals, test_bradesco_tail_with_new_day | Posições aparentes não eliminam movimentos posteriores nem validam totais obsoletos. |
| 03 | test_pair, test_bradesco_tail | Mudança de folha em grupo aberto versus falta de data após Total. |
| 04 | test_account | Variação de rótulos, conta e agência. |
| 05 | test_orphan, test_opening | Data da coluna sem valor versus data no texto. |
| 06 | test_opening | Posição e dia de lançamento separados. |
| 07 | test_subtotal, test_subtotal_label_does_not_remove_currency_or_change_fitid | Valor órfão, rótulos variantes e danificados, escopo de moeda estável. Zero e ausência também em test_native_document_recovery. |
| 08 | test_history | Complementos alinhados, exclusão do rodapé e efeito localizado no FITID. |
| 09 | test_opening, test_itau_opening_conflict | Reinício de dia, conflito documental e orientação sobre o período. |
| 10 | test_pair, test_bradesco_investment_after_total e pares adversos | Controles coerentes, revisão e recusa, sem promover posição de aplicação a movimento. |

## Identidade e governança H6

O único FITID substituído entre exportações comparáveis B e C é o primeiro de BX6. Em 02/05/2028, +8,11, documento 00401, o texto PIX RECEBIDO ganhou os dois complementos. O identificador incorreto b7f5044e0e3becadd116ce7baefe1a92 passou a c7bc2412a517922983c34088c9fbfea1. Os dois débitos repetidos mantiveram seus identificadores e ordinais. Reimportar um arquivo corrigido sobre o antigo pode duplicar o crédito em sistemas que deduplicam por FITID.

Em SX2, IX9 e IX13 os identificadores anteriores permanecem. Entraram dois novos por arquivo. O mesmo par do Itaú tem as mesmas identidades nas duas distribuições de páginas. BX3 ganhou cinco identificadores por passar a converter. Recusas não emitem identidade nova. O risco de reapresentação dos casos sintéticos não constitui alteração do algoritmo, dos vetores ou do corpus protegido.

## Originais e paridade

Os hashes dos arquivos e dos oráculos anteriores foram conferidos em ambiente privado. Foram sete ocorrências em seis documentos. O OCR de controle usa exclusivamente as respostas locais arquivadas. A comparação de cada linha incluiu data, valor assinado, histórico, documento, saldo disponível, ordem e origem física. As 57 ocorrências canônicas coincidiram inclusive nas regiões, linhas de origem, referências repetidas e avisos.

| Documento | Resultado em C |
| --- | --- |
| D01 Bradesco | 5/5, seguro, cinco documentos com quatro referências distintas |
| D02 Santander | 4/4, seguro, só créditos com coluna de débito vazia |
| D06 Itaú | 48/48, seguro, caixa e aplicações conferidos separadamente |
| D03 | Mesma recusa por ausência de padrão transacional, sem presumir instituição |
| D04 | Duas ocorrências, mesma ambiguidade financeira de OCR |
| D05 | Mesma falha de validação financeira de OCR |

Em cada recuperado, Free, reabertura, worker PRO e revisão do lote produziram resultados equivalentes. Conferência dos 36 downloads contra a referência. Banco, agência, conta, BRL, períodos, saldos elegíveis e data do saldo conferiram. A reimportação OFX e nova emissão preservaram os 57 FITIDs distintos, datas, valores, referências e históricos. Os resultados individuais coincidiram com os da EXP-039. Os arquivos reais não entraram na qualificação externa nem no repositório.

## Impacto e limites

As mudanças de aplicação se restringem a native_cash_columns.py e native_itau_monthly.py. Reutilizamos a identificação de titular do segmentador, a divisão anterior em blocos e as recomendações de revisão. Não há novo motor de documentos. O Santander tem resumo e uma seção de saldos específica. O Itaú separa controles de aplicação e caixa. O Bradesco usa a faixa de consulta, o Total e o alinhamento de complementos. As três instituições compartilham testes de conservação de ocorrências. Sem alteração de infraestrutura, API, banco de dados, interface, tolerâncias ou regras gerais de exportação.

Os P2 continuam fora da implementação. F08 ainda pode indicar divergência pela janela da consulta vazia. F09 permanece reproduzível na resolução do emissor. F10 é a recusa anterior da tabela web. Continuam ambíguos B02, B04, B15, S12 e IX15. Em B04 a repetição entre blocos continua visível sob revisão. Em S12 não há dia nem documento próprio nos fragmentos. I13 e I18 não chegam à hipótese testada. A grafia do MEMO das aplicações em IX10 conserva a caixa do original. O reconhecimento de rodapés e blocos depende do layout. Ausência sem vestígio e adulteração internamente coerente continuam exigindo referência externa. Não há medição de desempenho ou generalização para toda a produção.

## Prova histórica

Comparadores originais com `--base-ref 104c3c5 --approvals docs/transaction-document-approvals.json`. Ambos registraram candidate_dirty=false e nenhuma diferença direta. São 90 PDFs, zero diferenças de geometria e 170 estados de revisão. Nenhum impacto detectado em outros bancos no corpus. A comparação local não impôs orçamento de desempenho.

| Referência efetiva | Git ou SHA-256 extraído |
| --- | --- |
| Árvore de aplicação em A | `046712c141c2b305e8c6fef88926214ed9a6481f` |
| Árvore definitiva de aplicação em C | `c273b8d952fe3efa4f6c836d8bc37726a23b05f6` |
| Commit congelado | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Árvore congelada | `b9ae7c48c668dafa2be4a77765db97c79335acf5` |
| free_converter_document_baseline.json | `b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25` |
| Manifesto de aprovações da CI | `03dce5e7c94d2f7fc07770e11763de7d86facaf67c153fc95fb1fcbac9909abc` |
| Corpus medido | `a93f15dd8c7a20ce847affbcbeb245d9a9b4a4f31824fb25c265ef93baf7622c` |
| Aplicação no comparador de revisão | `aadc7c62ab329c93d33b06aa598ea7ee66383fb11d92389708bb03cd2bc37b1c` |
| Cada lista vazia de diferenças diretas | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |
| 119 diferenças históricas, 119 herdadas | `b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd` |

A extração local de hashes lê os dois comparison.json, a referência FROZEN_BASELINE e as árvores Git. Digests das listas em JSON compacto UTF-8 com chaves ordenadas. O PDF sintético protegido por senha varia entre gerações. Nenhuma diferença protegida nova exigiu autorização H6. O hash das 119 diferenças corresponde ao da EXP-039.

## Qualificação REL-03.6

Duas execuções de scripts/qualify_ofx.py com os mesmos 39 controles. A primeira acrescentou as seis provas anteriores e nove exportações alteradas de C. A segunda acrescentou oito exportações disponíveis em B e seis pares válidos de C. As tabelas privadas qualified.csv e qualified_controls.csv têm SHA-256 `b7d35885875a31654aaf7d4e60073c37c6f42505be6e2ab9b047b4171e6ef7c6` e `8b8f1fb2237ac878f15c956d0c0d53cf76e7d7d16d205fdaf0842c4cb60714ec`.

| Grupo adicional | OpenSP nas quatro modalidades, libofx e ofxtools | ofxparse e leitor interno |
| --- | --- | --- |
| Seis provas anteriores, BX6, SX0, SX1 e SX2 | 10 aceites em C | Todos os campos avaliados iguais |
| IX5, IX6, IX9 e IX13 | Quatro recusas em B e C por ausência de DTSTART e DTEND | Campos iguais |
| BX3 | Sem saída em B. Recusa estrita em C por ausência de LEDGERBAL | Cinco linhas iguais |
| Oito saídas de B | Quatro aceites e as quatro recusas Itaú acima | Campos iguais |
| Seis transformações válidas | Duas Itaú aceitas. Bradesco e Santander sem CURDEF no escopo histórico, quatro recusas estritas | Campos iguais |

Nas recusas, libofx ainda recuperou os campos comparados, mas retornou erro. ofxtools não construiu o modelo. A disponibilidade do download não garante importação estrita. Não se adicionaram períodos, moeda ou saldo fictícios para satisfazer a DTD. Os controles financeiros do PDF e o contrato do formato são verificações independentes.

## Regressões intermediárias e decisões de engenharia

- A primeira leitura do resumo abreviado retirou BRL de SX0 e SX1, alterando os mesmos dois FITIDs em cada entrada. Os originais `054efca736831b4c45903f3ac3c950f6` e `355ed2fe6003b99a2767d0fec6b411bc` passaram temporariamente a `8104d314936640c3a3c809be04835798` e `1a10e8e3670d8b1c7f989e3cd3f41cbb`. A separação entre leitura de unidade e validação do subtotal restaurou ambos. Repetição B/C comprovada em CSV, XLSX e OFX.
- A primeira extensão da leitura datada após Total incluiu a posição Invest Fácil do D01 e provocou recusa. Identificamos a seção de investimentos e acrescentamos contraprova permanente. D01 voltou a 5/5.
- Uma versão intermediária mudou a aridade de retorno de _summary. O teste do Santander Básico falhou e o contrato de três valores foi restaurado.
- O teste inicial de segurança do Itaú pressupunha que todos os leitores publicavam o mesmo contador. A inspeção confirmou o contrato específico de statement_validation_failed e saldo nativo. O teste agora exige também recomendação segura nos pares válidos. Para IX5 e IX6 usamos a orientação preexistente de período não comprovado. A revisão financeira incide nos conflitos de soma.
- A primeira execução local sem o manifesto da CI não reconheceu a herança das 119 diferenças. Outra medição coincidiu com a criação do CSV e indicou árvore suja. A prova acima foi repetida em cópia limpa, com o manifesto original. Nenhuma autorização foi criada.
- Nenhum comparador, vetor, limite, política comercial ou mecanismo de seleção foi alterado. Nenhuma decisão de produto adicional ou intervenção humana foi necessária para essas correções.

## Execução local e limites de validação

- `backend\venv\Scripts\python.exe scripts/test_backend.py --workers 1` sem filtros, PostgreSQL 16 em loopback e Tesseract. 6.878 aprovações, 45 testes pulados, duas falhas esperadas já marcadas e três avisos em 1.600,08 s. Diretório exclusivo da execução removido. Inclui 29 casos novos, 33 de recuperação, 31 de completude BB, 20 de identidade com Golden Vectors e 41 de qualificação OFX.
- A prévia da TIA não associou diretamente os dois leitores nem verified_statements.py. Complementamos por comportamento, incluindo revisão, persistência, reabertura, identidade, exportação, múltiplos períodos, HTTP e worker. A seleção intermediária teve 1.426 aprovações. A última prévia com `--impacted --dry-run --explain` e execução com `--impacted --workers 1` abrangeram 96 módulos. Foram 1.502 aprovações sem testes pulados em 371,95 s. O cruzamento dos JUnit confirmou que os 42 testes de PostgreSQL pulados na execução completa passaram com as variáveis adicionais da CI.
- HTTP real em loopback no Free e PRO. POST /convert e GET /report/{analysis_id} retornaram 200 e o relatório inexistente retornou 404. POST /analyze retornou 405, rota ausente no aplicativo atual. Nenhum contrato de API mudou. Conferimos a recomendação, as advertências, a instrução para comparar o PDF, a orientação sobre período e a recusa antes do download. A mensagem de recusa existente é comum a vários motivos e não individualiza a célula. Não foram criados textos, botões ou telas.
- Ruff de backend/app e backend/tests, diff, texto UTF-8, verificação de codificação, navegação, sessão administrativa, tipos e ESLint passaram. Build de produção PRO em webpack. O Node global 21 falhou antes do Vitest. Com Node 24.21.0 da CI, um teste não encontrou a indicação da demonstração. A repetição individual e a suíte inteira passaram, 521/521 em 74 arquivos, sem alterar prazos. Não isolamos a causa da oscilação.
- Chromium Free passou no download, restauração, revisão e editor em 320, 390, 768, 1.024 e 1.440 px. PRO passou na sincronização de 30 páginas e 541 lançamentos, relatórios, navegação após inatividade, módulos da Central e dois editores com PostgreSQL. O primeiro lote expirou esperando “Salvo”. A repetição isolada passou com atraso de recibo de 6 s, abertura em 7,646 s, edição em 188 ms e 12 revisões e exportações.
- Os três testes opcionais de navegador pulados na suíte foram executados separadamente. O dos dois editores passou. Em C e em A, test_financial_center_browser.py procurou o filtro mensal “De” e test_document_conference_browser.py não encontrou a região de conferência, com erro de operação na página. Reproduzimos as duas falhas no backend 104c3c5 com o mesmo build PRO, cuja árvore está inalterada. Não atribuímos causa ao erro de operação. Nenhuma mudança na Central.

A publicação destina-se à revisão independente. Para reverter antes de integrar, reverter os commits da EXP-041 em ordem inversa e manter o bloqueio da candidata anterior. Não há migração nem alteração retroativa de arquivos já importados.
