# Papéis monetários em extratos PDF

Complemento de [CF-01 a CF-06 e CF-11](financial-contracts.md) e da [conservação S2](rel-04-4-1-9-especificacao.md). A interpretação antecede a captura da versão de revisão. Uma posição válida pode ter o mesmo valor, o sinal oposto ou outra data em relação a um lançamento. Conciliação por si só não identifica o campo.

## Contrato da tabela

* Na grade simples de conta, use a ordem **impressa** dos campos de valor e saldo. A posição é opcional. Preserve a ocorrência sem posição, inclusive em continuação sem cabeçalho. Um novo cabeçalho substitui a ordem anterior. Conserve o documento e o histórico na mesma linha lógica da data. Não reconstrua o movimento pela variação das posições.
* Uma coluna identificada de crédito ou débito ou o campo de tipo da grade bancária define a direção. C e D exigem célula comprovada ou sufixo monetário. O sinal explícito do valor também tem autoridade. Se as duas provas se contradizem ou falta a identificação de um campo necessário, interrompa a conversão antes de publicar. Sem esses campos, continuam valendo as regras próprias do leitor. Uma palavra na narrativa não demonstra a existência de um campo de tipo. A regra não se estende a faturas, títulos ou relatórios comerciais.
* Uma abertura e um quadro de saldo datado ficam fora dos movimentos. Uma seção identificada de posição de fundos, com evidência de cotas e posições, não produz lançamentos de conta corrente. Preserve aplicações, resgates e transferências de uma seção bancária independente. Na ausência de movimentos bancários, use a interrupção de posição de investimentos. Preserve os leitores de investimentos já suportados.

## Limites de autoridade

Um cabeçalho vale até ser substituído. Na continuação sem nova grade, preserve a ordem vigente. Confira a posição da célula de tipo antes de usar seu conteúdo, inclusive após o histórico. Em uma célula vazia, exija sinal explícito. Uma seção pendente não produz caixa e a retomada explícita de lançamentos restaura a leitura. Diferencie o transporte de saldo de um lançamento efetivo que menciona saldo. Um sufixo numérico do histórico, por si só, não comprova o número do documento.

A leitura de caixa separa posições de cotas ou ativos com título e estrutura reconhecíveis. Uma linha datada sem papel demonstrável dentro desse recorte exige interrupção. Preserve a próxima seção bancária, inclusive em outra página e com data, histórico e valor em linhas distintas. Na identificação bancária, use o trecho da conta. Um emissor do anexo não comprova o banco do lançamento.

Nas grades vinculadas ao cabeçalho, a quebra de página e a repetição de colunas preservam o estado de pendência. Um título de efetivação encerra esse estado. Um novo título de conta sem evidência de efetivação deixa a fronteira incerta. No OCR com pendências, confira a sequência de linhas datadas com as células antes de excluir operações. Se as duas representações não coincidirem, interrompa a publicação.

## Propriedades e precondições

Antes da publicação, a leitura genérica também é confrontada com evidências independentes da página. A conferência inclui uma data completa com valor assinado em extrato genérico de conta corrente e as duas colunas direcionais preenchidas ao lado de uma posição, com um lado zerado. Cada ocorrência exige uma contrapartida na mesma página, data e valor com sinal. Se faltarem ocorrências ou o leitor escolher a coluna zerada, a conversão é interrompida. Essa proteção não altera o texto de origem nem tenta completar a leitura por diferença.

A conferência também procura grades de movimento com saldos opcionais e retomadas explícitas com operações assinadas, mesmo quando o leitor selecionou outra estratégia. Usa as páginas originais, anteriores ao recorte patrimonial. Compartilha regras de data, tokenização monetária e reconhecimento de controles. A contagem por página, data e valor não distingue trocas de histórico, lançamentos idênticos de contas diferentes nem todos os campos ilegíveis. Complemente-a com as verificações de associação do [H3](h3-finance.md). A conservação S2 começa com as ocorrências reconhecidas.

Os [testes de interpretação](../backend/tests/test_statement_monetary_roles.py) comparam cada ocorrência com um livro fictício. PF19 especializa a associação de origem e PF20 complementa a conservação com a cobertura antes da seleção. A ordem, os centavos, a multiplicidade e a disponibilidade dos positivos são observados separadamente da recomendação de revisão.

Nas grades de saldo opcional, a conferência reserva primeiro as ocorrências com direção comprovada. Uma magnitude sem direção exige uma ocorrência restante de mesmo módulo, página e data. Uma entrada declarada como recebida não pode ser coberta por um débito. O número de linha local de uma tabela OCR pode se repetir em outra tabela da mesma página. O núcleo H3 cobre a retomada, C/D e tarifa sem sinal. A ordem das células e as fronteiras entre tabelas são exercitadas no [adaptador OCR](../backend/tests/test_statement_ocr_roles.py).

| Propriedade | Transformação admissível e condição | Resultado exigido |
|---|---|---|
| PF15 | M06, incluir resumo independente, datado, sem alterar a tabela | Nenhum recebimento adicional |
| PF16 | M01, M02 e M08, inserir, omitir ou reordenar posições opcionais mantendo o cabeçalho e o valor legíveis | Mesmos movimentos. Confrontar somente os saldos presentes |
| PF17 | M04 e M05, variar narrativa, espaços e pontuação sem alterar o campo financeiro | Mesma direção. Um conflito estruturado impede a saída |
| PF18 | M03, M07 e M09, variar posição, girar a página ou anexar seção patrimonial identificável | Nenhum fluxo adicional. Recusa segura da posição isolada |
| PF19 | M08, mudar ordem e quebra dentro da mesma ocorrência identificável | Mesma data, proprietário do histórico, referência e página |
| PF20 | M10, repetir uma operação ou imprimir lançamentos compensatórios distintos | Uma saída por ocorrência, inclusive quando o líquido é zero |

Os testes não atestam cobertura de todo PDF, nem autorizam inferir campos ilegíveis. Uma alteração de controle pode mudar o diagnóstico sem alterar o livro. A correção de um campo publicado pode mudar o FITID V2 em nova conversão. Análises persistidas mantêm os fatos anteriores. A nova exportação dessa análise não refaz a leitura do PDF. Antes de importar uma nova conversão do mesmo período, confira possíveis duplicidades com os lançamentos já importados.
