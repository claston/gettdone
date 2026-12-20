# EXP-038 · REL-04.2 · Integridade documental entre páginas

Especificação incremental v1.0, 20/12/2026. Referência H2 em `9ee4c2003bce460544b416c5b7c75f19ff556b81` (#735). Complementa [CF-01 a CF-11](financial-contracts.md) e a [qualificação REL-03.6](rel-03-6-qualificacao.md). Dados sintéticos. A conferência aritmética de um trecho e a cobertura do documento são verificações independentes.

## Decisão e hipótese

S01 da EXP-037 reproduzido em HTTP e lote. A data e o rótulo em linhas OCR distintas não satisfazem a regra de reinício na primeira linha datada de `statement_blocks`. No BB assinado, o primeiro saldo encerra a varredura de valores e páginas e dispensa o exame das datas órfãs. A qualidade observa apenas as linhas emitidas. A paginação impressa pode estar perfeita mesmo assim.

Usar a geometria já interpretada no leitor de cinco colunas, antes da projeção. Manter as políticas comuns de conta, divisão por período, combinação, revisão e exportação. Não unir linhas arbitrárias no texto compartilhado. Tratar abertura identificada como início de escopo independente, inclusive na mesma página. Sem nova abertura, um lançamento posterior continua a grade e invalida a posição terminal anterior como fechamento global. Uma data de lançamento não delimita o período contratado. Na falta de continuidade comprovada entre blocos, pedir revisão, mantendo controles locais elegíveis. Não deduzir sinais ou lançamentos pelo saldo. Manter os diagnósticos existentes para linhas ambíguas. Sem nova política de bloqueio.

## Matriz de aceite e rastreabilidade

Testes planejados em `backend/tests/test_bb_document_coverage.py` e nas suítes indicadas. Cada comparação considera a ordem e a multiplicidade.

| ID | Critério observável | Verificação |
| --- | --- | --- |
| CD-01 | Depois do saldo, examinar também o restante da página e todas as páginas seguintes. | S01, M1, M6, M7 |
| CD-02 | Em S01, quatro movimentos nos dias 1 a 4 de julho de 2026, +50, −20, +50, −20. Posições 100 → 130 e 130 → 160. Preservar repetições e zero, distinguir desconhecido. | S01, M1, M7, matriz de saldos |
| CD-03 | Data junto ao rótulo, separado, em fragmentos horizontais ou verticais produz o mesmo resultado. | M2, M5 |
| CD-04 | Controles independentes por período. Lacuna, sobreposição ou continuidade não comprovada exigem revisão. Respeitar segregação ou recusa multiconta vigente. | Matriz de períodos e contas, test_multi_period_statements, test_statement_account_exports |
| CD-05 | Linha ambígua não libera trecho seguro. Divergência mantém movimentos e revisão, sem promover controle reprovado. | M7, sensibilidade, test_statement_review_parity |
| CD-06 | Página vazia, comunicação institucional e rodapé com data e valor fora da grade não alteram movimentos ou avisos. | M3, M4, controle de uma página |
| CD-07 | Free e lote PRO via HTTP, persistência, reabertura, OFX, CSV, XLSX e reimportação aplicável preservam as mesmas ocorrências. | Paridade HTTP, test_ofx_qualification, test_statement_review_parity |
| CD-08 | Mesmo escopo publicado, moeda, dia, valor, histórico normalizado e ordinal mantêm FITID V2. Sem novas diferenças protegidas não autorizadas. | M1–M6, test_ofx_identity, guardiões H2 de PDF e revisão |
| CD-09 | Linhas, páginas, regiões, referências, posição datada e bloco correspondem à fonte após transformação. | S01, M1–M6, test_financial_evidence_export |
| CD-10 | Nenhum campo extra, confirmação ou cadastro para converter e baixar no Free. | Paridade HTTP com identificação anônima e fluxo existente |

## Contraprovas

**Adendo v1.1, antes da segunda intervenção.** A sonda com `bb_source()` identificou o mesmo defeito no autoatendimento BB com colunas C/D. Cada página isolada entrega um débito de 20. Juntas, o leitor interrompe a construção das grades no primeiro 999 SALDO e só retorna o débito de julho e a posição 80, considerados seguros. CD-01 a CD-09 também se aplicam a esse leitor posicional compartilhado entre OCR e PDF nativo. Em `test_cash_columns`, exigir dois débitos, posições 80 e 60 nos respectivos blocos, páginas 1 e 2 e revisão sem períodos declarados. Testar continuação, apêndice e linha ambígua. Não mudar a política de C/D nem o tratamento monetário. A inatividade explícita continua coberta em `test_review_recovery_lot.py`.

M1 redistribui linhas entre páginas. M2 divide o rótulo. M3 intercala páginas sem movimentos. M4 repete títulos e rodapés. M5 muda quebras de linha. M6 reúne blocos em uma página. M7 acrescenta movimentos legíveis ou um trecho ambíguo após um fechamento. Confrontar valores esperados independentes com a projeção e ajustar apenas a origem física esperada.

O avaliador deve detectar página perdida, lançamento perdido, repetição perdida, centavo, inversão de sinal, troca do fechamento, término no primeiro saldo e classificação segura indevida. Sem evidência residual, só uma referência externa permite detectar uma exclusão. A conformidade estrutural do OFX não atesta integridade financeira.

## Limites e entrega

Sem alteração de identidade, vetores, comparadores, tolerâncias, aprovações, dados históricos, UI ou infraestrutura. Não alterar outros bancos ou resolver separadores monetários nesta entrega. Executar TIA ampliada, suíte completa sequencial, lint, qualificação e H2 contra referências ativas. Repetir offline a coorte disponível da EXP-037 em separado. Qualquer diferença protegida nova exige análise e autorização H6 específica antes do registro.
