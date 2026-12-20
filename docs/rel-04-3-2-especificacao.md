# REL-04.3.2 · Integridade na recuperação nativa

EXP-041, v1.0, 20/12/2026. Incremento da [REL-04.3](rel-04-3-especificacao.md), [REL-04.2](rel-04-2-especificacao.md) e [contratos](financial-contracts.md). A = 104c3c5, B = f2e1efa, sem divergência da PR #737. Antes de alterar os leitores, repetimos os 57 + 32 casos em A e B por HTTP, com os scripts congelados e contas fictícias. Os 593 hashes de entrega conferem. Registros privados em tmp/rel0432, incluindo cenarios-independentes.csv, ctrl-base.log e ctrl-cand.log.

## Matriz de decisão e contraprovas

Nove causas locais independentes em três famílias. As linhas vinculam o defeito financeiro em B, a origem confirmada e os dois lados do aceite aos testes de test_native_cash_integrity.py. Valores em reais. Em A os exemplos centrais eram recusados, salvo BX6, que já perdia texto e ainda confundia posições e valores. B06, BX3 e S18 são controles.

| ID e casos | RC / CF | Diagnóstico e risco em B | Comportamento exigido e proteção |
| --- | --- | --- | --- |
| F01 BX5 BX3 | 01,05,06,09 / 01,02,03,06 | Guarda nova após Total exige data e dinheiro. 3 de 5 seguros, faltam +5 e −5. | Bradesco, verificar resíduos nas colunas mesmo sem dia. Aceitar continuação do grupo aberto, encerrar data no total e impedir exportação parcial se faltar novo dia. Testes bradesco_tail, pair. |
| F02 B13 BX2 | 01,05,07,10 / 01,07,11 | Comparação extensa herdada não alcança Ag e CC. A nova saída autônoma mistura 1 crédito e 2 débitos em planilhas. | Reusar identidade do cabeçalho antes da união. Aceitar abreviação equivalente, recusar conta ou agência incompatível sem blocos autônomos. Teste account. |
| F03-S SX2 | 02,05,06,09 / 01,02,03,06 | SALDO EM interrompe grupos e inspeção. 2 de 4 seguros sem −5 e +5. Também em A com zero. | Santander, percorrer até a seção seguinte, preservar o par e conferir posições e totais. Com resumo contraditório exigir revisão. Excluir Saldos por Período. Testes pair, santander_tail. |
| F03-I IX9 IX13 | 03,05,06,09 / 01,02,03,06 | Corte por Saldo final na folha e nas próximas. 2 de 4 seguros sem −6,02 e +6,02. Também em A com data posterior. | Itaú, examinar a grade residual e nova grade, distinguir anexos, validar controles intermediários e totais globais. Nunca validar o par omitido. Testes pair, itau_tail. |
| F04-A SX0 SX1 SX5 S16 | 02,04,09 / 03,04,05,06 | Ausência nova por igualdade literal. 9,91 ignorado, dois créditos seguros. S16 só prova resíduo. | Santander, examinar a faixa de resumo. Aceitar ausência limpa, zero ou subtotal íntegro. Impedir validação de rótulo danificado, quantia órfã ou divergência. Teste subtotal. |
| F04-B SX3 S18 | 02,05,07,09 / 01,06,07 | Datas sem quantia não consumidas viram texto do crédito de 16/04. Também em A com zero. | Santander, exigir associação de dias da coluna a lançamentos, preservar datas descritivas. Recusar linhas órfãs com ou sem documento. Teste orphan. |
| F05 IX12 IX5 IX6 | 03,06,07,09 / 01,03,06 | Abertura filtra datas sem invalidar o dia ativo. Pagamento indevidamente em 01/03. Conflitos de título e posição também em A com dia posterior. | Itaú, reiniciar dia, exigir data do novo grupo, confrontar posição e título com resumo. Preservar virada de mês. IX5/6 justificam revisão, sem prova de janela exportada errada. Teste opening. |
| F06 BX1 | 01,07,09 / 01,03,07 | Contexto herdado da posição, 30/04 sem prova, inclusive seguro com abertura em 01/05. | Bradesco, consumir data de posição separadamente. Recusar PIX órfão, aceitar dia explicitamente repetido ou grupo comprovado. Teste opening. |
| F07 BX6 B06 | 01,05,10,11 / 02,07,11 | Limite herdado de 12 pontos perde favorecido e lote agora com segurança indevida. | Bradesco, vincular continuação por coluna e espaçamento do texto, parar no rodapé. Conferir normalização e FITID da ocorrência. Teste history. |

## Validação prevista

RC-08 cobre PF-01 a PF-10 por pares positivos e negativos. PF-01/02/10 medem os dois lados do par e as ocorrências em cada formato, inclusive quando líquido e saldo coincidem. PF-03/04/05/06/08 cobrem continuação, conta, data órfã, posição e histórico. PF-07/09 verificam resumo e reinício. RC-10/11/12 exigem reabertura, worker, reimportação, H2, vetores e jornadas existentes sem campos novos. Preservar sinal, multiplicidade, proveniência e identidade das ocorrências inalteradas. Uma exclusão sem vestígio requer oráculo externo.

Manter as políticas de segmentação, revisão e recusa atuais. Cada leitor conhece seus próprios limites semânticos. Não ampliar para OCR, tabela web, emissor ou janela da consulta vazia (F08–F10). Resultados e vínculos finais em [evidências](rel-04-3-2-evidencias.md).