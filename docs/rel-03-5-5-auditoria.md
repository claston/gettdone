# EXP-033 · REL-03.5.5 · Auditoria de evidências financeiras

A [especificação](rel-03-5-5-evidencias.md) antecedeu a implementação. A comparação parte da main com #732 e #733. Toda a amostra é sintética. A revisão Free e PRO usa o motor compartilhado, sem formulário novo. A única nova recusa do PDF ocorre quando dois blocos comprovam unidades de contabilização diferentes. Essa decisão de produto foi autorizada separadamente.

## Resultado financeiro

| Medida | Principal P | Complementar C |
| --- | ---: | ---: |
| Estados / blocos de origem | 16 / 17 | 60 / 74 |
| Movimentos antes → depois | 83 → 83 | 289 → 289 |
| Respostas de extrato no OFX | 16 → 17 | 62 → 74 |
| Moeda publicada | 1 → 14 | 0 → 0 |
| Pares de limites publicados | 0 → 17 | 0 → 53 |
| Aberturas presentes no diagnóstico | 15 → 15 | 71 → 71 |
| Fechamentos em LEDGERBAL | 13 → 15 | 57 → 70 |
| Disponíveis em AVAILBAL | 0 → 0 | 0 → 0 |
| Estados com alteração de OFX | 16 | 40 |
| FITIDs alterados / observados | 77 / 83 | 0 / 289 |

A [matriz antes e depois](rel-03-5-5-matriz.csv) dá o nome histórico, origem, hashes e campos por estado. O sinal ∅ indica ausência. Valores sem seta permaneceram iguais. Limites à direita das janelas OFX são exclusivos. Cada barra vertical separa observações em ordem de bloco. O CSV conserva as datas completas dos controles. P21 e C42 repetem o mesmo documento. Edições de P01 e P04 são estados da mesma origem. As colunas representam medições separadas e não devem ser somadas como documentos ou usuários únicos.

Os PDFs e as respostas OCR das matrizes da EXP-031 foram reproduzidos em diretórios isolados com os mesmos dados de entrada e relógio fixo. Comparação de datas, valores, sinais, histórico, ordem, exclusão, identidade de linha e multiplicidade sem perdas. Em cada estado os bytes do CSV, do XLSX e do relatório são idênticos aos da base. Os 60 OFX de C correspondem aos do guardião nas duas pontas após alinhar os relógios fixos de DTSERVER e a leitura de CRLF. Nenhum campo financeiro foi removido dessa conferência.

## Onde ocorria a perda

| Decisão | Evidência e causa | Correção e limite |
| --- | --- | --- |
| P2 · moeda | Em 13 estados o diagnóstico conhecia BRL e a projeção o ignorava. O escritor comum limitava o código a BRL e USD. No OFX nativo o leitor perdia a distinção entre CURRENCY explícito na própria unidade e ausência. | Conferir rótulo no cabeçalho do bloco ou coluna efetivamente contabilizada. Usar a lista de unidades já reconhecidas. Manter TRNAMT, CURRENCY e ORIGCURRENCY sem calcular câmbio ou taxa. Na fatura de teste, US$ 12,50 originais não substituem o débito de R$ 60,00. |
| AR1 · persistência | O caminho comum de gravação retornava o padrão BRL mesmo diante de uma declaração EUR. Uma análise já gravada pode divergir do documento. | Em nova captura, gravar a unidade única comprovada. Rejeitar ingestão incompatível antes de escrever. Ler a autoridade com o mesmo bloqueio da versão durante a geração. Conflito não substitui a moeda gravada nem autoriza rotular o arquivo com a unidade conflitante. Não há migração ou reprocessamento. |
| P3 · período | A saída não consumia as janelas do diagnóstico. Em sete casos, os leitores perdiam limites ao achatar a tabela. | Recuperar janelas em C10 Santander OCR, C25/C26/C50 Bradesco, C27 Banrisul, C32 Caixa OCR e C35 Sicredi. As sete já estão incluídas nos 53 pares. No PDF, início civil e meia-noite seguinte ao fim impresso, com deslocamentos da fonte quando disponíveis. Sem ampliar por datas de movimentos. Edição fora da janela suprime o par até restauração. Preservar a política própria do OFX nativo. |
| P4 · controles | Em C36 o leitor descartava a data observada. A compatibilidade usava 01/07/2026, data do movimento, no lugar de 31/07/2026. O escritor não distinguia o disponível datado do fechamento na projeção de PDF. | Preservar o dia observado em C36 e as duas métricas impressas em C35, abertura 3.982,13 e fechamento −982,78. Publicar o disponível elegível separadamente, inclusive zero na sonda dedicada. Abertura permanece na análise. O OFX não possui campo equivalente. Não promover ajuste, cálculo, divergência ou rejeição a prova independente. |
| P5 · vínculo | Uma resposta única escondia controles mensais. A data editada não comprova a origem de uma linha. | Usar as linhas de origem e proteger a conta conforme #733. P21 e C42 passam de zero a dois fechamentos cada, sem fabricar fevereiro. C41 passa de um a doze. Uma linha sem vínculo não é descartada nem recebe o controle de outro bloco. |
| P2/P3 · inconclusivos | Símbolo isolado, código desconhecido, menção informativa, página compartilhada e limites parciais não provam uma declaração aplicável. | H1 permanece desligada. Não há nova moeda em C. C46, C49, C52 e C53 seguem sem janela publicada. Ausência de dados opcionais não impede os downloads do PDF. |

O marcador interno de captura distingue a projeção nova dos diagnósticos históricos. A revisão sem alterações reutiliza a versão. Texto, valor, exclusão e restauração usam os controles de origem. O padrão de persistência não se torna evidência documental. Não há campo público novo, cadastro, confirmação obrigatória ou integração com a Central. Onde a resposta de revisão não informa moeda, o valor é exibido com duas casas sem prefixo R$ presumido. O contrato público não permite exibir todas as unidades comprovadas no PDF.

## AR2 · Interoperabilidade e reconversão

O [inventário de FITIDs](rel-03-5-5-fitids.csv) mostra cada par, documento, conta, bloco, ocorrência e justificativa. O vetor de escopo sem moeda segue a ordem de `FitIdScope` até `org`. O número do bloco segue a ordem das respostas de destino. O campo final do escopo passa de ausente à unidade indicada. Os demais componentes são iguais. A comparação dos STMTTRN sem FITID preservou todos os demais campos. A sequência foi reconstituída a partir de cada OFX e conferida separadamente com Node e SHA-256, inclusive os vetores de novembro nos dois escopos. O algoritmo, a versão, os vetores históricos, a normalização e a serialização permanecem intactos.

- Os 77 pares de P equivalem a nove pares distintos, devido à reutilização do mesmo extrato e das revisões. A projeção sem H1 não altera os 20 identificadores hipotéticos da inferência.
- A réplica ampliada tem 69 estados, incluindo os 16 de P. Os mesmos 16 OFX foram conferidos e contados uma vez. As sondas adicionais X registraram 44 trocas fora das matrizes. São 24 em quatro variantes de seis linhas (USD, EUR, CHF e CAD), seis com conta opaca, sete na fatura internacional, quatro em duas contas BRL, duas no único bloco declarado da sonda parcial e uma na chamada direta 18w com EUR, sem PDF. O inventário totaliza 121 ocorrências e 53 pares distintos. Os formatos tabulares, recusas e disponibilidade da réplica ampliada permaneceram iguais.
- **R1 · risco de duplicação.** Reconverter com a nova unidade produz outro FITID em cada linha listada. Importar as duas versões no mesmo destino pode duplicar lançamentos em sistemas que deduplicam pelo FITID. Conferir conta, data, valor, histórico e ocorrência antes de importar períodos já incorporados. A identidade interna não usa o FITID. Restaurar reproduz a versão financeira de origem sob o mesmo escopo.
- Em 83 de 86 estados testados, três reimportações sucessivas mantiveram os campos publicados de conta, moeda, datas, valores, históricos, controles e FITIDs. P05 e C57 não têm lançamentos e o leitor OFX exige STMTTRN. O terceiro caso é X-parcial, detalhado abaixo.

### X-parcial · Limitação de interoperabilidade

**Exceção aceita em 19/12/2026.** O responsável pelo produto aprovou a EXP-033 e aceitou expressamente X-parcial para preservar a evidência monetária comprovada sem atribuir moeda ao bloco que não a informa. A avaliação desta limitação fica reservada à EXP-035. O leitor e a política monetária permanecem inalterados nesta entrega.

O teste `test_x_partial_main_reimports_but_new_block_scoped_ofx_is_refused` em [test_financial_evidence_export.py](../backend/tests/test_financial_evidence_export.py) reproduz a saída histórica pelo caminho de compatibilidade e confere seu SHA-256 contra o OFX auditado da main. Exige três reimportações aceitas para essa saída e a recusa monetária específica para os dois blocos da candidata.

**A nova representação introduziu a recusa de reimportação de X-parcial.** A regra monetária do leitor já existia. O arquivo produzido pela main era aceito. A conversão do PDF continua oferecendo OFX, CSV e XLSX e preserva os quatro lançamentos. Quem baixar o novo OFX não conseguirá reabri-lo neste conversor para esse cenário.

O mesmo PDF sintético da conta 123456 declara BRL em janeiro. Em março há apenas a menção “Moeda original: USD”, que não identifica a unidade de contabilização. A main consolidava os dois meses em uma resposta sem CURDEF. A candidata separa os meses, mantém a lacuna de fevereiro e publica BRL apenas em janeiro. A combinação de moeda declarada e ausente aciona a recusa de integridade nos dois leitores. Não há prova de duas moedas efetivamente lançadas.

| Arquivo de origem | Leitor da main | Leitor da candidata |
| --- | --- | --- |
| OFX da main, uma resposta sem moeda | Aceito em três ciclos | Aceito em três ciclos |
| OFX da candidata, duas respostas com BRL e ausência | Recusado no primeiro ciclo | Recusado no primeiro ciclo |

O teste cruzado utilizou as duas versões de aplicação identificadas abaixo, com os mesmos bytes de cada artefato para os dois leitores. A verificação dos ciclos aceitos incluiu conta, datas, valores, históricos e FITIDs. Para reproduzir, combinar as páginas sintéticas de `bb_month(1)` e `bb_month(3)` com os rótulos “Moeda: BRL” e “Moeda original: USD” antes de “Cliente:”, como na [regressão de isolamento](../backend/tests/test_financial_evidence_export.py). As assinaturas abaixo identificam a execução com relógio fixo.

| Artefato de X-parcial | SHA-256 |
| --- | --- |
| PDF sintético | `ed4131ba9a5a141931c649a02e28a10994579e1d16d8fdda757c22febcd8d972` |
| OFX da main | `6fc5d7234c1a9cea36189ae1eda9fc2e39a54cb0e1272e1f94063e3c33bc5d97` |
| OFX da candidata | `8f1e30dddd70b7c0b86b79193535ad2fb9bca5a6f405002458545780e647a718` |

A verificação ampliada de aceitação cruzou 288 estados por versão de saída, sendo 122 das matrizes e sondas com OFX e 166 de revisão. Ambos os leitores aceitaram 278 arquivos da main e 277 da candidata. Dez estados sem lançamentos foram recusados nas duas versões. X-parcial foi a única nova recusa. Nenhum leitor mudou o resultado ao receber o mesmo arquivo. Não se atribuiu moeda a março nem se flexibilizou a leitura. A evolução depende de um contrato que represente a incerteza local sem tratá-la como unidade comum já comprovada.

## Conferência H2 e escopo do H6

[Registro por ocorrência protegida](rel-03-5-5-h6.csv). Os hashes são SHA-256 do JSON em UTF-8, chaves ordenadas, separadores compactos e caracteres Unicode literais. Cada entrada inclui caso, caminho, mudança e valores anterior e posterior. O resumo legível de tags é auxiliar. Os hashes abrangem os valores completos.

<!-- refs -->
| Referência | Git ou SHA-256 |
| --- | --- |
| Referência direta de PDF e revisão | `efed046c5fae17f0ac774847bf0969c41e04652a` |
| Árvore direta de backend/app | `a05177e71905d6173031b85fa4f57f767b8b5348` |
| Referência congelada lida de FROZEN_BASELINE | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Árvore congelada de backend/app | `b9ae7c48c668dafa2be4a77765db97c79335acf5` |
| Commit de aplicação medido | `cc03508d63de11b1ee06d877ac31711fb6419b5e` |
| Árvore candidata de backend/app | `e6bc4b19253d4a5ff52fcf8c1d4c7f5afdae9671` |
| SHA-256 do corpus H2 | `8f5759397b3129f35a692032acdac1791502350d0a7cce09d3885c17b6bd391d` |
| SHA-256 do arquivo congelado | `b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25` |
| SHA-256 das diferenças diretas de PDF | `09992a854267981f71f04b326dc474d786cdf8d67b60c98a9072d431157402ee` |
| SHA-256 das diferenças diretas de revisão | `b2162fb89f3893c11c926f849f2dce0233f3f5ff9d94d57741f632876b834759` |
| SHA-256 das diferenças congeladas novas | `bff734fcb2eae63f6076025e782ad0575ca1401243e837aff3459ea54b2663bc` |
| SHA-256 dos três grupos (pdf, review, frozen) | `5679572ca1e5bf3cfdd2275925f900039828305df3187d8e2600b268e5789a6c` |
| SHA-256 de rel-03-5-5-matriz.csv (UTF-8, LF) | `5e521b51262e5c84be9ee3f3df8bad0a881edccf34cad53d3025a30007a45fb6` |
| SHA-256 de rel-03-5-5-fitids.csv (UTF-8, LF) | `31c00a309553b4984705e6a4e5b7230856c7c0c0248a595b1d948278357dacfb` |
| SHA-256 de rel-03-5-5-h6.csv (UTF-8, LF) | `a66fd26a97796c6db48253d95a7f10984c2cbef853eed97053daa09a32dc0066` |

O comparador de PDF cobre 90 casos. São 42 diferenças diretas em 40 casos, com 40 OFX e duas métricas em C35. O de revisão cobre 170 estados. São 64 diferenças em 32 estados multiconta, 16 locais e 16 em S3 simulado. Cada um acrescenta a captura interna e os limites aplicáveis do OFX. As duas comparações diretas preservam integralmente os STMTTRN. Não há diferença de geometria.

A referência congelada possui 117 diferenças históricas válidas perante a main. Destas, 77 seguem idênticas e herdadas. Os 40 OFX alterados substituem valores compostos que já diferiam da referência congelada. Em 39 deles há 247 posições de FITID com histórico anterior à EXP-033. Todas coincidem com a main. Somando as duas métricas novas, há 42 diferenças congeladas a tratar, 119 no total. Nenhuma aprovação herdada foi estendida a um valor novo. A revisão tem somente referência direta. Os resultados foram recalculados pelos comparadores ativos e confrontados com os relatórios gerados, sem alteração de comparadores, tolerâncias ou baselines.

## Rastreabilidade

| Requisito | Implementação | Testes e evidências |
| --- | --- | --- |
| RF-01 · moeda | `statement_currency`, `parsers/pdf/ofx_evidence`, `parsers/ofx_statements` | [Propagação](../backend/tests/test_financial_evidence_export.py), [contas e câmbio](../backend/tests/test_ofx_accounts.py), P01, X-cartao, X-contas, X-parcial |
| RF-02 · período | Leitores PDF, `pdf_statement_export`, `ofx_writer` | Testes de janela, restauração, Wise com três fusos e [datas de referência](../backend/tests/test_ledger_reference_date.py), C10 a C53 conforme matriz |
| RF-03 · saldos | `ofx_evidence`, `export_artifact_service`, `ofx_writer` | [Saldos de revisão](../backend/tests/test_review_balances.py), [sete avisos](../backend/tests/test_statement_review_parity.py), P04m, P06, P09, C35, C36, C41 |
| RF-04 · isolamento | `statement_account_export`, `pdf_statement_export` | [Vínculo bancário](../backend/tests/test_bank_association.py), [contas](../backend/tests/test_statement_account_blocks.py), P21, C41, C42 |
| RF-05 · restauração | `canonical_artifacts`, `PostgresMovementRepository`, armazenamento local e S3 | [Ingestão atômica e versões](../backend/tests/test_canonical_movements_postgres.py), P10, P10d, P11, P16e, P16f e guardião de revisão |
| RF-06 · formatos | Escritor e projeções de artefatos | [Vetores V2](../backend/tests/test_ofx_identity.py), [download passivo](../backend/tests/test_passive_conversion.py), matriz e inventário |
| RF-07 · jornada | Pipeline compartilhado, Free e PRO | HTTP, worker, [paridade de apresentação](../backend/tests/test_ofx_accounts_frontend.py) e [revisão PRO](../pro/src/components/workspace/balance-review.test.tsx) |

## Validação e integração

1. A primeira rodada de regressão acusou 13 falhas e três sucessos. As provas adicionais detectaram perda de CURRENCY, conflito de ingestão e falsos positivos por menções informativas. A seleção por impacto de 62 módulos encontrou uma expectativa que confundia AVAILBAL com LEDGERBAL. A asserção passou a exigir ausência de fechamento, disponível e data exatos. A seleção final, complementada por comportamento, indicou 68 módulos.
2. A primeira suíte integral encontrou sete falhas. O teste de três arquivos completos passou a exigir os pares exatos de julho e setembro impressos pelos PDFs, conservando cada outro byte. O escritor voltou a aceitar os limites explícitos já preparados de listas vazias sem `basis`. Seis combinações de conta, cartão e saldo agora conferem os dois instantes literais. A seleção de confirmação passou nos 119 testes. Repetir as matrizes, ciclos e guardiões nessa árvore produziu artefatos e diferenças idênticos.
3. O runner completo em um processo, com PostgreSQL local descartável e limpeza dos temporários, terminou em 31 min 51 s com 6.742 aprovados, 46 ignorados, duas falhas esperadas do corpus sintético e três avisos de depreciação. Os 26 testes de movimentos canônicos PostgreSQL passaram. Dos ignorados, 42 dependem de outras configurações de banco, três de servidores PRO de aceitação e um do Tesseract local.
4. O PRO passou em 521 testes de 74 arquivos com Node 22 e um worker, no TypeScript e no ESLint. No Free passaram os testes de navegador de revisão, download passivo, multiconta e editor. Ruff, verificação de UTF-8, navegação e espaços em branco passaram.
5. Em HTTP real local, o POST para /analyze retornou 405 na aplicação atual. O POST para /convert aceitou CSV e PDF em EUR. O relatório e os três downloads retornaram 200. O OFX inválido e o PDF com mistura comprovada retornaram 400. O worker rejeitou a mesma mistura sem artefato parcial. Não houve acesso a dados reais, serviço de produção ou benchmark integral.

## Aceite H6

Em 19/12/2026 o responsável pelo produto autorizou expressamente as 148 diferenças descritas nesta auditoria, limitadas às duas referências, ao commit de aplicação, à árvore e ao SHA-256 consolidado da tabela acima. O aceite inclui as 121 ocorrências documentadas de mudança de identidade por moeda comprovada e o risco R1 de duplicidade. O [manifesto](transaction-document-approvals.json) registra separadamente 42 diferenças diretas de PDF, 64 de revisão e 42 contra a referência congelada. As 77 herdadas conservam seus registros anteriores. A autorização não abrange diferenças adicionais ou outra árvore de aplicação.

## Parecer de integração

A validação funcional passou. Após o registro, os dois guardiões terminaram com código zero nos 90 casos de PDF e 170 estados de revisão. A conferência dos três grupos reproduziu o SHA-256 autorizado, com 77 diferenças herdadas preservadas e nenhuma diferença sem autorização. Recomenda-se integrar após a aprovação da CI, considerando a limitação de reimportação de X-parcial e o risco R1. Reverter o código desta entrega preserva o esquema e os registros anteriores. Não refazer incorporações nem substituir arquivos já importados automaticamente.
