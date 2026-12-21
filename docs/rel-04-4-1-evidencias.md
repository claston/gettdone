# EXP-046 · REL-04.4.1 · Resultado financeiro

[Contrato e critérios CFM/PC](rel-04-4-1-especificacao.md) · [Testes sintéticos](../backend/tests/test_movement_conservation.py) · [Comparação por cenário](rel-04-4-1-cenarios.csv)

## Decisão de integração

Entregar a proteção comum separadamente. Em CSV e XLSX, a troca de um complemento da TED fazia o conversor importar seu débito como abertura. Na composição local com a #737, seis casos da EXP-044 recuperaram dez ocorrências. A #737 continua bloqueada por R44-01. A verificação precisa receber o lançamento para poder protegê-lo. Q2 ainda perde o par antes da interpretação e chega com indicação de segurança. Para a futura EXP-047, comparar evidência física anterior ao corte com as linhas interpretadas, testar recuos e títulos verdadeiros com um árbitro independente e só então decidir sobre a fronteira da grade. Nenhuma mudança de geometria nesta entrega.

| Referência da EXP-046 | Commit testado | Árvore de backend/app |
| --- | --- | --- |
| A, main | `104c3c5029b9e92b866d9ff6855efd337c6edf9d` | `046712c141c2b305e8c6fef88926214ed9a6481f` |
| B, proteção independente | `6807bb9f0b56233f40351166b4d3f0e74ff817dc` | `5921db171f5c49f7af8dbdae5498e791329a4083` |
| C, #737 aberta, EXP-043 | `232deb4bc537682ad8cb574d44171e17eaafb6ae` | `1dac199539b64b7a3a58ec7f4028366963afb43b` |
| D, composição local sem branch remota | `06a750eb85178a242108e8a87aa8543b7427854e` | `b994832cc9dcb9663d5aa848765dd59ffd5aef41` |

A letra C da auditoria anterior era a EXP-041, `89cc53f7f635bac17e81cfbb7f6167cb28cc49f7`, árvore `c273b8d952fe3efa4f6c836d8bc37726a23b05f6`. Aqui o contraste de integração é a ponta efetiva da #737. D aplica a correção como `eb44c62` e inclui a especificação e a fixture congelada em `24afbdb`. Dois conflitos locais. Em `conversion_pipeline.py`, o mensal nativo do Itaú conserva a seleção integral e sua abertura de caixa. Em `export_artifact_service.py`, a opção `posting_columns_verified` continua dispensando o filtro legado. O diff de B para D tem os sete arquivos de aplicação da #737. Os leitores da candidata não entram em B.

## Causa e autoridade

A grade Santander de C lê em Q13 a TED 004653 de 30/04/2028, página 2, −13,67 e posição 51,83. O leitor confere quatro posições e os brutos. O filtro posterior procurava SALDO INICIAL ou SALDO ANTERIOR em qualquer parte do histórico e retirava o índice 2. Outro ramo aceitava SALDO sem posição própria a até cinco centavos da posição anterior. A soma era refeita sobre as linhas restantes. O fechamento verificado e a recomendação de segurança eram copiados da leitura inicial, sem conferir a correspondência por ocorrência. Os três formatos e o worker recebiam a mesma omissão.

A [política](../backend/app/application/movement_conservation.py) deixa a confirmação com o leitor. Quando ainda há candidatos misturados, uma só classificação abastece seleção e limites. No tabular, uma abertura exige primeira linha, rótulo inteiro e ausência de documento. Um fechamento pareado exige última linha sem documento, com rótulo integral. O valor informado entra na comparação de saldo. Uma descrição composta ou uma referência distingue os casos testados. Sem estrutura adicional, uma primeira linha literalmente igual ao controle e sem referência continua indistinguível da abertura convencional. Não se generaliza essa convenção a qualquer posição. No PDF legado mantêm-se a abertura datada e a posição numérica vinculada à anterior. O texto usado para recuperar saldos exige rótulo em posição própria. O fechamento calculado soma todas as ativas.

O pipeline confere quantidade na normalização e, antes de criar a análise, a equivalência de data, texto e valor segundo o tipo explícito. Cada projeção precisa cobrir uma vez cada sequência física elegível, inclusive após reordenação. A conferência inclui sinal, referência, tipo de referência e, quando presentes na origem canônica, página, linha, regiões e escopo bancário da linha. O escopo inclui conta, moeda e bloco quando registrados ali. O vínculo não depende de FITID. Em caso de violação comprovada, a versão não é publicada. O log contém etapa e contagens. Não há nova advertência para históricos compostos.

A conferência termina nas projeções em memória. Identificação global, exatidão dos controles do leitor, somas independentes, persistência, revisão, arquivos e reimportação têm provas adicionais nos testes. Um erro comum anterior à fronteira pode passar por todas as representações. Correções documentais e DELETE/REPLACE nativos precedem a conferência. A conciliação só anota. Na revisão, as regras de CF-07 a CF-10 continuam responsáveis por inserção, edição, exclusão, restauração e evidência original. Uma alteração textual de uma linha identificada para SALDO INICIAL já não a apaga do OFX. O reconhecimento residual de abertura na revisão e na escrita é compartilhado e restrito às linhas legadas sem identidade, sequência ou documento. A recusa histórica da reimportação de controle literal ambíguo em OFX com escopo permanece, inclusive no contraste mensal do Itaú. Complementos de TED passam na volta.

## Reprodução e sensibilidade

Em A e C, a primeira rodada dirigida apresentou 17 falhas, dez aprovações e seis reservados fora da execução. A mutação inicial de centavo também acionava a proteção de precisão por representação numérica. Repetida com centavo exato, falhou pelo motivo esperado, assim como os dois casos de abertura −13,67 e a edição que deixava três STMTTRN. Depois da primeira correção, o teste adicional de texto livre ainda recuperava 51,83 de uma linha com duas colunas e 13,67 de um histórico com sufixo. A regra estrutural compartilhada corrigiu ambas as leituras. A bateria dirigida ampliada fechou em 143 aprovações.

| Entradas CSV e XLSX com quatro linhas, em HTTP local | A e C | B e D |
| --- | --- | --- |
| TED TRANSFERENCIA SALDO INICIAL ou SALDO ANTERIOR | 3, abertura −13,67, líquido 79,17, fechamento 65,50 | 4, líquido 65,50, sem abertura ou fechamento inventados |
| LOTE INICIAL ou SALDO FINAL no mesmo histórico | 4, líquido 65,50, limites ausentes | Idêntico |

São 32 uploads, cada qual com três downloads decodificados. O tabular usa o valor da coluna mapeada com o tipo explícito ou o sinal. Não se atribui recomendação de PDF a uma planilha. No Free a tela de envio continua restrita ao PDF. A prova tabular usa a API compartilhada.

Os testes de mutação cobrem perda unitária, de repetição e de par, duplicação, troca de valores entre ocorrências sem mudar brutos, um centavo, sinal, data, conta, moeda, bloco, texto, referência, linha de origem, substituição de uma ocorrência pela sua gêmea e exclusão indevida. Há um controle de permutação aceita e injeções no normalizador de um documento com selo seguro. O teste de perda anterior envia só duas linhas, decodifica os três downloads reais e demonstra a diferença para as quatro esperadas apesar do líquido correto. Essa última constatação pertence ao árbitro externo.

| Reserva congelada em [conservation_cases.json](../backend/tests/fixtures/conservation_cases.json) | Relação verificada em `test_reserved` | PC | Primeira rodada |
| --- | --- | --- | --- |
| R1 | Virada de ano, prefixo e crédito oposto, líquido zero | 01,03,04 | CSV e XLSX passaram |
| R2 | Débitos idênticos de um centavo com a palavra crédito | 02,04,06 | CSV e XLSX passaram |
| R3 | Ordem descendente, bissexto, texto multilinha com data e valor, zero | 04,05,07 | CSV e XLSX passaram |
| R4 | Abertura aparente com referência, uma ocorrência | 01,04,07 | CSV e XLSX passaram |
| R5 | TED com os dois complementos, banco 033 | 08,10 | OFX passou |
| R6 | Conta distinta, banco 341, outra ordem, par e saldo final no histórico | 03,08,10 | OFX passou |

Seis casos, dez combinações, zero correções motivadas pela reserva. A generalização é sintética do implementador. As relações executáveis de mudança do histórico, permutação e adição de uma repetição estão em `test_history_and_order_preserve_each_posting`. PC-09 usa o teste de edição e as suítes de revisão, exclusão e restauração indicadas no contrato.

## Reexecução das auditorias

Usados os bytes e SHA-256 congelados das EXP-040, 042 e 044, inclusive OCR simulado localmente. A matriz registra cada entrada por origem e caso. As colunas de centavos preservam ordem e sinais. AB e CD mostram os campos que mudaram ou igualdade. Cada versão recebeu 176 execuções, com 175 hashes distintos. BN03 e BP4 são os mesmos bytes em dois testes históricos. As quatro sondas SP2, SP3, IP1 e IP2 já pertencem aos 130. A cópia X14 de S14 não volta ao denominador.

| Conjunto | A e B, seguro / revisão / recusa | C e D, seguro / revisão / recusa | Diferenças novas |
| --- | --- | --- | --- |
| 130 históricos | 8 / 20 / 102 | 37 / 35 / 58 | Nenhuma em A→B ou C→D |
| 46 da EXP-044 | 5 / 26 / 15 | 31 / 9 / 6 | Nenhuma em A→B. Seis recuperações em C→D |

Comparados HTTP, erro, linhas sem identificador volátil, proveniência, escopo, revisão, conciliação, brutos, líquido, saldos, controles, CSV, células XLSX, OFX exceto DTSERVER e retorno. As 59 saídas OFX de cada A/B e 111 de cada C/D foram reimportadas. BP3 em C/D mantém a indisponibilidade de OFX por conflito de conta. Estabilidade não certifica os casos antigos. A não tem a ampliação da leitura Santander da #737. Em Q13, A e B só chegam a duas linhas com revisão.

| Caso | C → D | Evidência e identidade |
| --- | --- | --- |
| Q9 | 3 → 4, líquido 43,39 → 36,20, abertura −7,19 → 0 | Recupera −7,19, documento 000778. Permanece a revisão dos brutos contraditórios. |
| Q11 e Q12 | 2 → 4 em cada, líquido 65,50 | −13,67 e +13,67 com SALDO INICIAL |
| Q13 | 3 → 4, líquido 79,17 → 65,50 | Recupera −13,67. Mantém a devolução e o fechamento 65,50. |
| Q15 e Q16 | 2 → 4 em cada, líquido 65,50 | −13,67 e +13,67 com SALDO ANTERIOR |
| Q14 | 4 → 4 | Contraste LOTE INICIAL |
| Q2, Q4, Q8, Q5 e Q6 | Sem recuperação | Corte anterior à interpretação. Os três primeiros ainda seguros e os demais em revisão. |
| S14 da EXP-044 | Sem mudança nos quatro ambientes | A revisão genérica permanece. A EXP-044 identificou erro de competência anterior à proteção. |

Em D, Q11–Q16 têm entradas 79,17, saídas −13,67, abertura zero, fechamento 65,50, quatro referências e posições, e os arquivos reimportam a sequência. Q9, Q12, Q13, Q14, Q16 e o controle negativo Q2 foram repetidos no Free, reabertura, worker PRO e marcação de revisão, com os três formatos. A marcação não corrige Q2.

## Identidade e compatibilidade

Em C→D permanecem as 207 emissões OFX dos 130 históricos e as 146 dos 46 casos em C. As dez emissões adicionais em D representam cinco FITIDs distintos, pois as variantes compartilham lançamentos. Os identificadores novos pertencem a linhas antes omitidas. Nenhum FITID histórico foi trocado. Os vetores, o algoritmo V2, os comparadores, tolerâncias e aprovações permanecem intactos.

Somente no ambiente privado local, D reproduziu as 5 ocorrências Bradesco, 4 Santander e 48 Itaú da EXP-039. Conferência individual de data, valor assinado, histórico, documento, página, regiões, posição, banco, agência, conta, moeda, período, fechamento e identificadores. As quatro projeções de cada documento coincidiram, a volta preservou 57 FITIDs distintos e os três outros documentos mantiveram suas recusas. Usados os arquivos locais da EXP-037 e as referências anteriores, sem S3 ou OCR externo. Nenhuma evidência privada no Git.

Os comparadores obtiveram das próprias revisões limpas os pares A/B e C/D acima. Em cada par, zero diferenças diretas em 90 PDFs e 170 estados de revisão. As 119 diferenças de cada comparação congelada já eram herdadas da referência `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`, árvore `b9ae7c48c668dafa2be4a77765db97c79335acf5`, SHA-256 do arquivo `b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25`. Nenhuma diferença protegida nova sujeita a H6.

**Qualificação REL-03.6.** Executados os 39 controles com os leitores locais, mais 24 observações de corpus e duas contraprovas de A. Os campos financeiros coincidiram em ofxparse e no leitor interno. Os validadores estritos aceitaram Q9 e as quatro sondas SP2, SP3, IP1 e IP2 em C e D. Recusaram Q11–Q16 nas duas revisões por ausência de CURDEF. Os dois exemplos estruturados em A e B não comprovam moeda ou período. No par compensado, A publica duas ocorrências e um LEDGERBAL fictício de 51,83 em 17/04. B publica as quatro sem esse saldo. Os validadores estritos também apontam a estrutura de STMTRS em B. Não preencher lacunas com dados inventados para passar no validador. Reimportação interna e aceitação por terceiros são garantias diferentes.

## Custo e avaliação de engenharia

Windows, Python do projeto, relógio monotônico. CSV com pares adjacentes PIX e ESTORNO de valores opostos, dias de 1 a 28, leitor, normalização, conciliação e análise reais. Dois processos isolados, chamadas alternadas, duas rodadas de aquecimento e dez pares medidos por tamanho. Mediana por chamada. A coluna isolada mede somente `verify_publication` com as projeções prontas. Picos de alocação Python por `tracemalloc` em chamadas separadas, sem medir memória nativa.

| Linhas | Verificação em ms | Pico isolado em bytes | Pipeline A / B em ms | Pico A / B em bytes |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 0,024 | 928 | 8,68 / 8,85 | 52.222 / 52.433 |
| 100 | 0,253 | 7.248 | 30,44 / 39,62 | 223.635 / 224.204 |
| 1.000 | 2,466 | 55.760 | 243,62 / 220,56 | 2.147.042 / 2.149.751 |
| 10.000 | 25,023 | 442.832 | 1.916,10 / 1.637,43 | 20.796.130 / 20.835.140 |

Uma primeira rodada sem alternância deu 1.455 / 2.525 ms em 10 mil linhas sob carga concorrente. A direção da diferença mudou na rodada pareada. Não há base para concluir ganho de velocidade nem estimar latência de produção. O custo isolado foi aproximadamente linear. A verificação usa um índice de origem e um vetor de presença por projeção, sem cópia integral das transações. O pico global aumentou 39.010 bytes em 10 mil linhas. O pico isolado não se soma ao pico do pipeline. A busca prévia de pares da conciliação pode ser quadrática em outras distribuições. Sem nova chamada de OCR, IA ou serviço.

**FDE.** Uma política reutilizada por quatro entradas e pelas duas listas internas, com três projeções exercitadas. Três decisões de interpretação da abertura (seleção, valor inicial e exclusão da soma final) passaram a usar uma seleção. Duas verificações literais posteriores passaram a usar uma função de compatibilidade. As dez propriedades PC têm cobertura em testes novos ou existentes. A proteção acrescenta uma passagem de verificação e diagnóstico com etapa e contagens. O diff de aplicação de A para B soma 153 inserções e 82 remoções em seis arquivos. A complexidade adicional se concentra em um módulo. Sem estimativa de horas economizadas. O próximo ponto a investigar separadamente é a cobertura anterior à leitura. Outro limite é a falta de evidência em controles literais antigos sem identidade.

## Validação e reprodução

O commit `24afbdb` congelou a especificação, os testes iniciais e a reserva antes da implementação. O commit B inclui a proteção e as demais contraprovas. O fechamento documental mantém a mesma árvore da aplicação. Na raiz do repositório, usar o Python do ambiente virtual do backend.

| Execução local | Resultado |
| --- | --- |
| `python -m pytest -q backend/tests/test_movement_conservation.py` | 56 testes sintéticos. A seleção ampliada em D passou em 193 testes. |
| `python scripts/test_backend.py --impacted --dry-run --explain` e `--impacted` com a seleção explícita | 67 módulos, 1.242 aprovações e nenhum salto. O seletor não associou automaticamente a montagem padrão do pipeline, o estado legado, a fixture e a especificação. Incluídos os contratos indiretos de revisão, persistência, correção, identidade, saldos e exportação. |
| `python scripts/test_backend.py --workers 1` sem filtros, PostgreSQL local descartável | 6.913 passaram, 4 ignorados, 2 falhas esperadas e 3 avisos em 2.274,55 s. Havia 3,12 GiB livres em disco e 923 MiB de memória disponível na partida. |
| Execuções complementares | OCR sintético com Tesseract passou. Edição concorrente e isolamento com navegador e PostgreSQL passaram em seis testes. Os dois testes opcionais da Central que exigem configuração própria ficaram fora. As falhas esperadas são os limites conhecidos de data ISO e coluna de débito zero do leitor genérico. |
| HTTP local | Conversão, relatório, downloads, reabertura e reimportação exercitados. Relatório ausente devolve 404. A rota antiga `POST /analyze` devolve 405 por contrato. |
| Qualidade e interface | Ruff, texto UTF-8, navegação, sessão administrativa e 12 cenários de navegador das páginas passaram. No PRO, 521 testes em 74 arquivos, ESLint, tipos e build passaram. O Vitest exigiu trocar o Node local 21 pela versão 24.21 da CI. |
| `python scripts/run_pro_browser_suite.py --suite` com `central`, `pdf` e `workspace` | Os cinco cenários passaram. Em tentativas anteriores no Windows, a abertura excedeu 12 s ou a confirmação de salvamento não apareceu em 5 s. Repetidos PDF e workspace isoladamente com o build padrão e os limites originais. Em sequência, abertura e edição de 541 linhas levaram 5.138 e 119 ms em A, 4.432 e 128 ms em B. As árvores de PRO e scripts são idênticas e a API é simulada. A variação local não permite atribuir uma causa única nem concluir ganho de desempenho. |

Para repetir a comparação histórica, executar `scripts/check_pdf_compatibility.py` e `scripts/check_review_compatibility.py` com `--base-ref` apontando para A ou C e `--approvals docs/transaction-document-approvals.json` na respectiva árvore limpa de B ou D. Os materiais de execução ficam fora do Git em `tmp/rel0441/`. As rotinas locais `replay.py` e `structured.py` recebem A, B, C ou D. A primeira verifica os hashes das entradas das auditorias anteriores. `audit.py` compara os resultados, `challenge.py` exerce o worker de D e `paired.py` mede o custo alternando A e B. A matriz versionada contém apenas cenários sintéticos. Os testes permanentes dispensam esses materiais locais.
