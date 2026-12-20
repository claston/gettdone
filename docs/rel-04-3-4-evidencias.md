# EXP-043 · Integridade das fronteiras documentais

20/12/2026 · PR #737 · [Especificação e matrizes FD/PFD](rel-04-3-4-especificacao.md) · [130 transições](rel-04-3-4-cenarios.csv) · [Testes permanentes](../backend/tests/test_native_document_boundaries.py)

## Resultado executivo

Foram recuperados os pares de SP2, SP3 e IP2 com revisão dos totais contraditórios. IP1 também passou a converter com as quatro linhas. Nenhuma recusa adicional nos 130 casos. Os sete demais bloqueadores continuam protegidos nas contraprovas conhecidas. Não se mediu prevalência em produção. As evidências sustentam outra revisão independente, sem aprovar integração.

| Prova | Em C | Na candidata D | Líquido e fechamento em ambas |
| --- | --- | --- | --- |
| SP2 e SP3 | 2 seguras, +36,20 / 0 | 4 em revisão, +43,39 / −7,19 | +36,20 e 36,20 |
| IP2 | 2 seguras, +30,50 / −12,05 | 4 em revisão, +38,61 / −20,16 | +18,45 e 68,45 |
| IP1 | Recusa | 4 em revisão, +38,61 / −20,16 | Só em D, +18,45 e 68,45 |

Nos quatro PDFs, CSV, XLSX e OFX recuperam os dois movimentos da folha 2. As TEDs de 30/04/2028 estão nas linhas 1 e 2 de SP2 e 2 e 3 de SP3. Os PIX de 06/06/2029 estão nas linhas 2 e 3 de IP1 e IP2. Conferimos regiões, descrições, documentos, dias e posições. O OFX do Santander mantém 30/04 como referência. No IP2 a data da última posição passa de 03/06 para 06/06, sem alterar o saldo. A revisão explicita a divergência financeira e orienta conferir a comparação no PDF. A causa da revisão é a divergência dos brutos em relação ao resumo. Não se imputa erro individual a cada lançamento.

## Diagnóstico e decisão de engenharia

**Santander.** O estado de fechamento presumia que uma página sem a série completa de títulos estava fora do caixa. A nova leitura usa as faixas horizontais da última grade e a altura da folha atual, inclusive acima da posição vertical dos títulos antigos. O controle encerra a data ativa. Uma mudança de página sozinha permite manter o grupo datado. A recuperação exige coluna monetária, histórico e dia do grupo dentro do período, sem conflito de identidade. A conta do cabeçalho e os rótulos explícitos em ordem deslocada são verificados. Títulos herdados não geram nova evidência de moeda. Datas e referências órfãs impedem a emissão. Posições continuam confrontadas com o acumulado. Saldos por período, tabelas de percentuais e anexos de investimento identificados têm limite próprio.

**Itaú.** O desvio lexical da EXP-041 tratava uma página inteira como anexo por causa de uma expressão. Agora importam a linha, o início do título fora do histórico, o separador ou o fim da linha e a ausência de montante de caixa na mesma altura. O totalizador pode começar na coluna do histórico. Uma posição ocupa apenas saldo. O valor de entrada ou saída distingue um lançamento. As linhas contíguas alinhadas ao histórico preservam texto, região e referências. O fechamento continua sendo conferido por índice e não fornece o dia seguinte. A competência e a identidade continuam verificadas entre folhas.

**Efeito posterior.** Mesmo com a célula lida corretamente, o filtro genérico de abertura em pdf_parser, a seleção em conversion_pipeline e o filtro OFX em export_artifact_service podiam excluir uma movimentação pelo texto. Nos resultados do leitor mensal nativo, que já separa os controles, esses pontos respeitam a classificação da grade. A decisão é vinculada ao leitor e reaproveita os metadados existentes. Não houve alteração de modelos persistidos, API, algoritmos de conciliação, OCR, FITID V2, interface ou dependência da Central.

**Alternativas.** Aplicamos a inspeção residual da REL-04.2 e as verificações por posição da REL-04.3.2, com implementação local e reutilização dos mecanismos existentes. Um segundo leitor comum de conteúdo residual repetiria a geometria, teria de conhecer dois tipos de investimento e afetaria bancos alheios ao incidente. Uma recusa indiscriminada perderia SP1–3 e IP1–2. O ponto compartilhado foi preservar a decisão já comprovada até a saída. A inclusão de cada complemento usa uma lista ordenada consumida uma vez na página. Permanecem buscas locais entre datas, linhas e grupos, sem releitura integral do PDF por movimento.

## Comparação diferencial e disponibilidade

A = 104c3c5, B = f2e1efa, C = 89cc53f, D = b4785fd. O CSV usa centavos assinados na ordem física. As colunas de brutos mostram créditos, débitos e líquido. Formatos em ordem CSV, XLSX, OFX. Para A e B, 400 indica recusa. Para C e D a coluna de avaliação conserva a classificação histórica dos [89 casos](rel-04-3-2-cenarios.csv) e separa os 30 desafios da fase A e 11 sondas dirigidas da fase B da EXP-042. Essas fases não são as revisões Git. A e B foram reutilizadas após verificação dos manifestos e reprodução de C sem diferença nos campos comparados.

| Revisão | Seguro | Revisão recomendada | Recusa |
| --- | ---: | ---: | ---: |
| A | 8 | 20 | 102 |
| B | 65 | 23 | 42 |
| C | 40 | 31 | 59 |
| D | 37 | 35 | 58 |

- 37 seguros, 31 sob revisão e 58 recusas ficaram estáveis. Três inconsistências seguras passaram a recuperações integrais com revisão e uma recusa passou a recuperação integral com revisão. Dos 72 downloads disponíveis em D, 71 casos têm os três formatos. BP3 conserva as planilhas com OFX indisponível.
- Os 89 preservam 29 correções comprovadas, 30 comportamentos corretos, oito recusas protetoras, nove defeitos anteriores, seis limitações, cinco ambiguidades e dois inconclusivos. Permanecem os defeitos de I00, I03–08, I17 e I20, as ambiguidades B02, B04, B15, S12 e IX15 e os inconclusivos I13 e I18. B04 conserva a repetição sob revisão. Permanecem F08–F10 fora do escopo.
- Nos 41 mais recentes, 17 integrais seguros, oito integrais sob revisão, 11 recusas fundamentadas, duas restrições de disponibilidade e três inconclusivos (BN10, BP2 e BP3). Nenhum novo erro financeiro demonstrado nesse recorte. Não somar casos inconclusivos a aprovações.
- **BN02** continua recusado por diferença de representação do DV Bradesco. A recusava, B oferecia planilhas sem OFX. BP1 funciona com grafia idêntica. A equivalência de identificadores requer prova própria. **SN10** mantém a recusa de A/B/C pela posição intermediária de 12/04, cuja data difere do fechamento de 30/04. SP4 confirma a hipótese retirando essa posição. Uma futura leitura teria de validar a posição em seu índice sem emprestar o dia. A falha ocorre na classificação de um controle já lido, antes de qualquer omissão de página. Nenhuma dessas restrições decorre diretamente do corte sem cabeçalho ou de uma palavra no histórico. Permaneceram fora da correção.

## Sensibilidade, propriedades e regressões intermediárias

Os 44 novos casos deram **38 falhas e seis controles verdes em C** com o mesmo arquivo de teste usado em D. Os 44 passaram em D. A primeira etapa, antes do código, tinha 34 falhas em 37. A bateria direcionada final passou 225 testes, incluindo as 29 proteções anteriores, identidade e qualificação. F01 conserva o par datado e recusa o órfão. F02 mantém contas distintas separadas. F04-A distingue ausência limpa e subtotal danificado. F04-B rejeita data órfã. F05 e F06 não herdam o dia da reabertura. F07 mantém complementos e exclui rodapés. SX2, IX9 e IX13 seguem com quatro movimentos sob revisão.

| Transformação reservada por banco | Par em R$ | Santander em 24/04 e Itaú em 17/06 |
| --- | ---: | --- |
| Sem grade | 12,13 | Quatro seguros |
| Quebra entre os dois movimentos | 13,50 | Quatro seguros em três páginas |
| Cabeçalho parcial | 14,87 | Quatro seguros |
| Resumo contraditório | 16,24 | Quatro com revisão |
| Sem novo dia | 17,61 | Recusa |
| Outra conta | 18,98 | Recusa |
| Posição de anexo após a cauda | 20,35 | Quatro seguros |
| Segunda linha datada sem valor | 21,72 | Recusa |

Primeira execução reservada com 14/16, segunda e final com 16/16. Nenhuma expectativa financeira alterada. S-owner revelou que o cabeçalho impresso antes da grade pode vir depois dela no fluxo do PDF. Restauramos a leitura dos rótulos explícitos além da identidade do segmentador. I-partial revelou a filtragem posterior por SALDO ANTERIOR. Uma variante com esse texto exato também exigiu preservar o lançamento no OFX. A primeira leitura dos anexos reais interpretou a tabela de índices do Santander e o totalizador indentado do Itaú como caixa. A contraprova do Santander Básico expôs a posição CDB. Os limites foram corrigidos pela estrutura. Três testes adicionais detectaram a seção numerada sem barra, a data órfã após fechamento na mesma página e uma posição conflitante em folha separada.

O primeiro teste de página institucional inseriu uma terceira folha sem atualizar o contador de duas. A revisão por cobertura parcial estava correta. Corrigimos os contadores do gerador permanente, sem tocar nos 16 reservados. PFD-01 a 08 são reutilizáveis como verificações de sequência, conservação, risco e independência. Os marcadores de seção, colunas e grupos temporais são específicos. Na próxima revisão convém variar a ordem dos objetos PDF, anexos sem título, desalinhamento e termos de saldo até a última representação. Estes desafios foram produzidos pelo implementador. Não constituem validação independente.

## Identidade, evidência privada e formatos

As 57 ocorrências dos três originais foram confrontadas uma a uma com os oráculos da EXP-039 e as observações da EXP-041. Bradesco 5, Santander 4 e Itaú 48, todos seguros. Nenhuma diferença nos campos canônicos comparados, inclusive saldos, regiões, referências, avisos e multiplicidade. Verificados banco, agência, conta, BRL, períodos, saldos e datas elegíveis, 36 downloads em quatro estados e reemissão dos 57 FITIDs. D03 conserva a recusa sem padrão transacional. As duas capturas D04 mantêm a ambiguidade e D05 a falha financeira. OCR apenas arquivado. Originais e resultados por linha permanecem locais.

Nos 130 casos, os 197 FITIDs comparáveis foram preservados. Há dez emissões adicionais, sete IDs distintos entre arquivos sintéticos. Nenhuma identidade anterior incorreta foi substituída em C → D. A correção de histórico BX6 em B → C e seu risco de duplicação continuam [documentados](rel-04-3-2-evidencias.md). Quem já importou um arquivo parcial deve conferir as ocorrências existentes antes de reapresentá-lo. A deduplicação depende do importador.

| Emissões adicionais | FITID V2 |
| --- | --- |
| SP2 e SP3, TED MAR e TED SOL, idênticos a SP1 | 4e38200971deede1c21ef818e4141268 e 34a3d822ec51811382ad4261868b63a3 |
| IP1, TED LUA e PAGAMENTO PINHO, antes sem emissão | 5666566d34a7d02898332e440051886d e 0afb69244777a4ab66cb041dac60930d |
| IP1, PIX AZUL | eaf873b1b310fa1129c84804a6bed270 |
| IP2, PIX AZUL INVESTIMENTOS | 6177d5cd9524abcf6811c6e004e3c8c9 |
| IP1 e IP2, PIX ROXO independente | a2b6bbd2285686b25a6d8286d13ad752 |

**REL-03.6.** 39 controles e 31 arquivos de corpus. 21 aceitos pelos validadores estritos e dez rejeições já conhecidas, cinco por revisão. IX5/6/9/13 não comprovam DTSTART e DTEND, BX3 não tem LEDGERBAL elegível. ofxparse e o leitor interno conferiram os campos dos 31. OpenSP em quatro modalidades, libofx e ofxtools aceitaram os quatro arquivos corrigidos. Também aceitaram as três saídas parciais de C, evidência de que validade estrutural não prova cobertura.

**Paridade e limite.** Em SP2, SP3, IP1 e IP2, HTTP de loopback, reabertura, worker e revisão PRO mantiveram as quatro linhas nas três saídas. Reimportação e nova emissão preservaram histórico, referência e FITIDs. Outro controle, com histórico literal SALDO ANTERIOR na coluna de lançamento, manteve as cinco linhas nas quatro etapas e três formatos. Ao importar esse OFX como arquivo novo, a regra preexistente de ambiguidade do importador recusa o arquivo explicitamente. O OFX não transporta a posição visual que resolveu a ambiguidade no PDF. Mantivemos a regra de importação. Não extrapolar a paridade de exportação para reimportação universal.

## H6 e desempenho

Comparadores executados com árvore limpa e manifesto original. 90 PDFs sem diferenças diretas ou de geometria, 170 estados de revisão sem diferenças diretas. 119 diferenças congeladas, todas herdadas com o mesmo digest da EXP-041. Nenhuma nova autorização H6 necessária. Sem alteração nos vetores, baselines, manifesto, critérios ou infraestrutura.

| Referência extraída | Git ou SHA-256 |
| --- | --- |
| Aplicação base | 046712c141c2b305e8c6fef88926214ed9a6481f |
| Commit e árvore backend/app de D | b4785fd05b3864246d1149504b06bc9e837641a1 · 1dac199539b64b7a3a58ec7f4028366963afb43b |
| Commit e árvore congelados | 26d1b7b231daa09d69d68ee0fcfed515cef8ec4b · b9ae7c48c668dafa2be4a77765db97c79335acf5 |
| Baseline | b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25 |
| Manifesto | 03dce5e7c94d2f7fc07770e11763de7d86facaf67c153fc95fb1fcbac9909abc |
| Corpus local | a8ddf4c825dce8bd37986c7ce5731a6830e96ea1ee015b18b9efae4e8cc5fa26 |
| Aplicação no comparador de revisão | d731fbe22b899b6eaafdf255b395366f12c091fbfb34edd8df86d664ebb1dd06 |
| Listas vazias de diferenças diretas | 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945 |
| 119 herdadas | b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd |

Medição exploratória, uma passagem de aquecimento e mediana de três em máquina sob carga. Com 25 folhas e 97 movimentos em grades repetidas, Itaú C/D 55,4/62,5 ms e Santander 220,8/245,2 ms. Sem títulos redundantes, D levou 59,9 e 169,0 ms respectivamente. Com nove páginas e 33 movimentos, D levou 23 e 107 ms nas grades repetidas. A observação sugere custo adicional, sem indicar crescimento desproporcional nessas amostras. A carga concorrente, o tamanho da amostra e o perfil local impedem estimar regressão de latência em produção. Não houve medição isolada de pico de memória.

## Reprodução e validação local

Os scripts de auditoria, manifestos de entradas, saídas por formato, memória das 57 linhas, JUnit e instruções de repetição estão em tmp/rel0434 no checkout original, fora do Git. A partir dessa pasta, replay_matrix.py usa o executor HTTP da EXP-040 e os PDFs originais. A referência é determinada pelo checkout apontado no script. Para cada revisão C e D, passar o rótulo de saída C ou Final e executar novamente acrescentando sondas. transition.py confere as projeções e gera o CSV. reserve.py verifica as entradas contra o oráculo antes de executar. verify_data.py, delivery.py, roundtrip.py e identity-C.py cobrem os originais. Nenhum download de cliente foi incluído nos validadores externos.

- TIA com prévia explicada e 57 caminhos adicionais, 99 módulos selecionados contra origin/main. O seletor por nome não associou diretamente native_cash_columns, native_itau_monthly nem verified_statements. Incluímos explicitamente os contratos de banco, blocos, revisão, persistência, HTTP e exportação. A primeira configuração PostgreSQL usou um nome local rejeitado pelas proteções da suíte, causando duas falhas e 48 erros. Com ofx24_test em instância exclusiva de loopback, a repetição teve 1.555 aprovações, nenhum salto e três avisos em 540,37 s.
- HTTP local com POST /convert e GET /report/{analysis_id} em 200, relatório inexistente em 404 e POST /analyze desativado em 405. Conferimos a orientação de divergência, a recusa existente, a ausência de alerta nos pares coerentes e os três downloads. Nenhuma tela, mensagem nova ou etapa de cadastro. A recusa genérica continua sem indicar a célula.
- Node 24.21.0. PRO com 521 aprovações em 74 arquivos, tipos, ESLint sem erros e build webpack. Três avisos preexistentes sobre variáveis sem uso em privacy-consent.js. Sessão administrativa, texto UTF-8 e navegação passaram. Free em Chromium passou no download, restauração e revisão, com editor em 320, 390, 768, 1.024 e 1.440 px.
- PRO em Chromium passou nos três grupos obrigatórios. Doze documentos revisados e exportados, abertura em 11.667 ms e edição em 169 ms com recibo atrasado em 6 s. Sincronização de 30 páginas e 541 movimentos, três relatórios, navegação após inatividade e módulos da Central. O teste de dois editores com PostgreSQL passou.
- Em C e D com o mesmo build, dois testes opcionais da Central falharam nos mesmos pontos. test_financial_center_browser.py, linha 77, não encontrou o filtro “De”. test_document_conference_browser.py, linha 103, não encontrou a região esperada e exibiu erro de operação. A EXP-041 já registrava ambos em A. A causa interna ficou indeterminada. Não houve alteração na Central.
- Suíte completa com `backend\venv\Scripts\python.exe scripts/test_backend.py --workers 1`, sem seleção, PostgreSQL 16 local e Tesseract. Resultado em 1.484,85 s com 6.964 aprovações, três saltos de navegador exercitados separadamente, duas falhas esperadas do corpus sintético e três avisos. Processo concluído com código zero. Os testes marcados como falha esperada eram date_and_amount_formats e tabular_credit_debit. Ruff passou. O espaço livre no início da suíte era 0,29 GB com 1.308 MiB de RAM disponível. Usamos compactação NTFS em temporários da tarefa. O runner removeu seus diretórios e encerramos a instância descartável.

Para reproduzir as 225 verificações direcionadas, usar `python -m pytest -q` no venv com os módulos de backend/tests test_native_document_boundaries.py, test_native_cash_integrity.py, test_native_document_recovery.py, test_itau_monthly_native_controls.py, test_statement_account_blocks.py, test_recovery_first_layout_batch.py, test_ofx_identity.py e test_ofx_qualification.py. Os comparadores scripts/check_pdf_compatibility.py e scripts/check_review_compatibility.py usam `--base-ref 104c3c5 --approvals docs/transaction-document-approvals.json`. Para reverter o incremento, desfazer os commits da EXP-043 na ordem inversa. A referência C permanece bloqueada para integração.
