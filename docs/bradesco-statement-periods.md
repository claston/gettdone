# Extrato mensal Bradesco em PDF nativo

Este perfil usa a posição das células para ler a grade de lançamentos. Ele mantém as regras compartilhadas de [movimentos, ordem, saldos e exportação](financial-contracts.md) e de [conservação após a leitura](rel-04-4-1-9-especificacao.md).

## O que pertence a uma operação

- A linha física e a coluna delimitam cada valor. O leitor reconstrói os caracteres antes de interpretar os centavos e o sinal. A posição da referência de outra linha não pode cortar o histórico.
- Uma data visível precisa identificar um dia civil. Datas curtas exigem uma interpretação única no intervalo. Só uma célula vazia pode dar continuidade a uma data já comprovada.
- As repetições mantêm ordem, multiplicidade, referência quando impressa e página de origem. Uma contraparte na continuação do histórico não identifica o emissor.
- Entre dois lançamentos da mesma grade e página, uma referência explícita completa pode ligar o complemento ao documento impresso em uma só das linhas, mesmo além do ponto médio. Dois-pontos e traços são separadores válidos. Duas linhas próximas podem formar uma única marca documental. Números soltos, prefixos de documentos compostos e coincidências na narrativa não comprovam o vínculo.
- O corte precisa preservar a ordem, as faixas impressas e o pertencimento das datas. Referências explícitas conflitantes ou sem dono único impedem a entrega automática. A [regressão de associação](../backend/tests/test_bradesco_history_ownership.py) confere também a estabilidade dos dois FITIDs quando só a apresentação muda.
- Na quebra de página, se o complemento destacado aponta para o documento da operação vizinha e contradiz a associação da página, a leitura é suspensa. Não há eixo comum que justifique mover o texto de uma página para outra.
- Agência e conta precisam ser compatíveis com os cabeçalhos do bloco. As unidades monetárias da grade devem concordar. A indicação de reais nas três colunas financeiras permite publicar BRL para aquele bloco. Uma moeda recém-comprovada altera o escopo do FITID V2 e pode provocar duplicação ao reimportar arquivos anteriores.

## Término do período

A separação exige período declarado, vínculo com a conta, fechamento da grade principal, posições conferíveis e uma seção adicional reconhecida. O título sozinho não autoriza descartar uma continuação. Em uma segunda grade de lançamentos recentes, a abertura e as datas precisam sustentar a classificação. Uma continuação dentro do período segue a validação de continuidade dos blocos. Conflitos de titularidade, de data ou de fronteira impedem uma exportação ambígua.

O campo opcional `document_parts` identifica o intervalo incluído e as seções excluídas. Os papéis `recent`, `future` e `scheduled` distinguem lançamentos recentes, futuros e agendados. A data de uma ocorrência sem dia impresso continua ausente no inventário adicional. Uma página pode participar das duas partes. Os controles financeiros do complemento não entram no saldo do período convertido.

Free e PRO mostram o intervalo e a exclusão na revisão e junto ao download. A informação de escopo convive com os avisos de conciliação. Uma divergência entre valores impressos exige revisão mesmo se todas as células estiverem legíveis.

## Verificação

Confira as [células e a identidade publicada](../backend/tests/test_bradesco_monthly_cells.py), [fronteiras temporais](../backend/tests/test_bradesco_statement_periods.py), [históricos](../backend/tests/test_bradesco_monthly_history.py), [associação](../backend/tests/test_bradesco_history_ownership.py) e [persistência e downloads](../backend/tests/test_bradesco_monthly_history_http.py). Compare também o OFX com a referência de integração e a referência congelada. Qualquer diferença protegida exige análise individual conforme o [procedimento financeiro](../.agents/skills/qualify-financial-change/SKILL.md).

## Aceite H6

Em 27/12/2026, o responsável pelo produto autorizou a inclusão de `CURDEF=BRL` comprovada nas colunas financeiras e a mudança decorrente em dez ocorrências de FITID V2. O algoritmo permanece igual. O responsável aceitou o risco de duplicação ao reimportar um período já incorporado com identificadores anteriores.

O aceite vale para o commit qualificado `814d42dca2756027cab42ad471fc6f0797232040` e exclusivamente para a árvore `backend/app` igual a `c213a9270e6ef6325ee233956c007ceeec6f2ad3`. O [manifesto](transaction-document-approvals.json) registra os valores exatos de `$.artifacts.converted.ofx` contra a base direta `771516954e5a77e04b1882e42e2540f77081b544` e a referência congelada `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`.

| Caso sintético | Ocorrências na ordem do OFX |
| --- | --- |
| `bradesco_missing_period` | 1 a 3 |
| `bradesco_native_wrapped` | 1 a 3 |
| `bradesco_printed_totals_diverge` | 1 e 2 |
| `bradesco_reordered_header` | 1 e 2 |

As duas comparações cobrem as mesmas dez ocorrências. As 115 diferenças herdadas conservam seus registros anteriores. O aceite não abrange outros campos, diferenças adicionais, outra árvore, mudanças de referência ou de tolerância.
