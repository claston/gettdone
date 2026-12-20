# EXP-033 · REL-03.5.5 · Propagação de evidências financeiras

Especificação incremental v1.1 de 19/12/2026 sobre a [REL-03.5](rel-03-5-evidencia-ofx.md) e a [associação bancária da EXP-032](rel-03-5-4-identificacao.md). Base de reprodução em main com #732 e #733. H2, somente documentos sintéticos.

A EXP-031 encontrou BRL documental no diagnóstico de 13 estados sem CURDEF, limites civis omitidos nas duas matrizes, sete janelas consumidas pelos leitores, uma data de saldo substituída pela data do último movimento e fechamentos locais ausentes no consolidado. Os 77 FITIDs são uma hipótese a medir novamente.

| Requisito e decisão | Aceite observável | Contratos |
| --- | --- | --- |
| RF-01 · P2 moeda e AR1 autoridade | Em novas leituras publicar e gravar a unidade declarada e reconhecida no bloco. Conferir BRL, USD, EUR, outras unidades, compra em USD lançada em BRL e recusa de mistura efetiva. Símbolo, layout, padrão, código desconhecido ou contraditório não comprovam unidade. Manter separados origem, inferência e ajuste. Não converter valores. | CF-01, 02, 09, 11 |
| RF-02 · P3 período | Publicar o par civil inclusivo como início do primeiro dia e início do dia seguinte ao último no calendário do escritor, respeitando os deslocamentos documentados. Preservar instantes nativos e políticas de revisão. Sem janela civil fabricada por movimentos, geração, lacuna, cobertura parcial ou edição fora dos limites. Restaurar recupera o original. | CF-02, 06–08, 11 |
| RF-03 · P4 controles | Manter abertura, contábil e disponível distintos, inclusive zero e divergência aritmética. Usar data da própria observação antes da compatibilidade REL-02.5. Ausência, cálculo, inferência, ajuste e rejeição não comprovam um controle bancário. Conservar as regras REL-02.3 a 02.5 e 02.6.4.1. | CF-03–10 |
| RF-04 · P5 vínculo | Mesma conta com lacuna conserva blocos separados. Validar escopos multiconta, inatividade e recusa de troca. Atribuir linhas por vínculo de origem estável, nunca pela data editada. | CF-02, 05, 09–11 |
| RF-05 · AR1 persistência | Conferir gravação, reabertura, revisão passiva, texto, valor, exclusão, restauração e regeneração em disco, S3 simulado e PostgreSQL. Nenhuma alteração da moeda já gravada, versão histórica ou incorporação. | CF-07–12 |
| RF-06 · AR2 identidade | Comparar OFX 1.0.2, CSV, XLSX e relatório segundo seus campos existentes. Conservar data, sinal, valor, descrição, ordem e multiplicidade. V2 e vetores intactos. Auditar cada mudança de escopo, reimportação e duplicidade antes do H6. | CF-01, 02, 10, 11 |
| RF-07 · jornada | Mesmas regras no Free, PRO, API e worker. Preservar Enviar PDF → Converter → Baixar, formatos e recusas de integridade. Sem H1, nova confirmação, migração ou ativação integral de D + C. | CF-06, 09, 11, 12 |

Exigir regressões inicialmente vermelhas, seleção por impacto complementada, suíte sequencial completa, lint, HTTP, paridade de frontend e comparações diretas e congeladas de PDF e revisão. Autorizar diferenças protegidas somente após reconciliação da árvore definitiva. Sem autorização, manter a candidata local.

## Adendo v1.1 · Decisão do responsável durante a EXP-033

O exemplo com janeiro em USD e março em BRL produzia líquido 60 ao somar indevidamente 30 de cada bloco. Antes de totalizar, recusar a análise em PDF apenas se ao menos dois blocos financeiros independentes declararem, cada um de forma inequívoca, unidades de contabilização diferentes. A recusa impede os três arquivos. A mensagem autorizada é “Este extrato contém movimentações em moedas diferentes. Para garantir que os valores estejam corretos, envie um extrato separado para cada moeda.”

Manter a conversão em caso de ausência, ambiguidade, valor original, referência de câmbio, compra internacional em fatura de moeda única, várias contas na mesma moeda ou extrato inteiro em BRL, USD ou EUR. Não preencher o bloco sem prova. As recusas de integridade anteriores permanecem válidas. Evolução futura depende de um contrato que represente totais separados por unidade. Esta versão não introduz câmbio, total multimoeda nem extensão pública. A decisão de produto não autoriza diferenças protegidas do H6.

Ver [medições e limites](rel-03-5-5-auditoria.md).
