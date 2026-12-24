# Papéis monetários em extratos PDF

Complemento de [CF-01 a CF-06 e CF-11](financial-contracts.md) e da [conservação S2](rel-04-4-1-9-especificacao.md). A interpretação antecede a captura da versão de revisão. Uma posição válida pode ter o mesmo valor, o sinal oposto ou outra data em relação a um lançamento. Conciliação por si só não identifica o campo.

## Contrato da tabela

* Na grade simples de conta, use a ordem **impressa** dos campos de valor e saldo. A posição é opcional. Preserve a ocorrência sem posição, inclusive em continuação sem cabeçalho. Um novo cabeçalho substitui a ordem anterior. Conserve o documento e o histórico na mesma linha lógica da data. Não reconstrua o movimento pela variação das posições.
* Uma coluna identificada de crédito ou débito ou o campo de tipo da grade bancária inglesa define a direção. O sinal explícito do valor também tem autoridade. Se as duas provas se contradizem ou falta a identificação de um campo necessário, interrompa a conversão antes de publicar. Sem esses campos, continuam valendo as regras próprias do leitor. Uma palavra na narrativa não demonstra a existência de um campo de tipo. A regra não se estende a faturas, títulos ou relatórios comerciais.
* Uma abertura e um quadro de saldo datado ficam fora dos movimentos. Uma seção identificada de posição de fundos, com evidência de cotas e posições, não produz lançamentos de conta corrente. Preserve aplicações, resgates e transferências de uma seção bancária independente. Na ausência de movimentos bancários, use a interrupção de posição de investimentos. Preserve os leitores de investimentos já suportados.

## Propriedades e precondições

Antes da publicação, a leitura genérica também é confrontada com evidências independentes da página. A conferência inclui uma data completa com valor assinado em extrato genérico de conta corrente e as duas colunas direcionais preenchidas ao lado de uma posição, com um lado zerado. Cada ocorrência exige uma contrapartida na mesma página, data e valor com sinal. Se faltarem ocorrências ou o leitor escolher a coluna zerada, a conversão é interrompida. Essa proteção não altera o texto de origem nem tenta completar a leitura por diferença.

Os [testes de interpretação](../backend/tests/test_statement_monetary_roles.py) comparam cada ocorrência com um livro fictício. PF19 especializa a associação de origem e PF20 complementa a conservação com a cobertura antes da seleção. A ordem, os centavos, a multiplicidade e a disponibilidade dos positivos são observados separadamente da recomendação de revisão.

| Propriedade | Transformação admissível e condição | Resultado exigido |
|---|---|---|
| PF15 | M06, incluir resumo independente, datado, sem alterar a tabela | Nenhum recebimento adicional |
| PF16 | M01, M02 e M08, inserir, omitir ou reordenar posições opcionais mantendo o cabeçalho e o valor legíveis | Mesmos movimentos. Confrontar somente os saldos presentes |
| PF17 | M04 e M05, variar narrativa, espaços e pontuação sem alterar o campo financeiro | Mesma direção. Um conflito estruturado impede a saída |
| PF18 | M03, M07 e M09, variar posição, girar a página ou anexar seção patrimonial identificável | Nenhum fluxo adicional. Recusa segura da posição isolada |
| PF19 | M08, mudar ordem e quebra dentro da mesma ocorrência identificável | Mesma data, proprietário do histórico, referência e página |
| PF20 | M10, repetir uma operação ou imprimir lançamentos compensatórios distintos | Uma saída por ocorrência, inclusive quando o líquido é zero |

Os testes não atestam cobertura de todo PDF, nem autorizam inferir campos ilegíveis. Uma alteração de controle pode mudar o diagnóstico sem alterar o livro. A correção de um campo publicado pode mudar o FITID V2 em nova conversão. Não reimporte automaticamente períodos anteriores.
