# Mapa de contratos financeiros do conversor

Escolha pelo que pode mudar. Abra só os símbolos e testes do percurso e acrescente os módulos relevantes à [seleção por impacto](test-runtime.md). Confira os casos ignorados e execute também a suíte completa.

Para investigar perda de uma operação já reconhecida, consulte a [especificação S2](rel-04-4-1-9-especificacao.md) e o [roteiro de manutenção](rel-04-4-1-9-manutencao.md).

Para relacionar um sintoma aos testes, [localize o mecanismo no H3](h3-finance.md#localizar-um-mecanismo). Para mudanças de identidade, persistência e publicação, siga a [qualificação financeira](../.agents/skills/qualify-financial-change/SKILL.md).

| Mudança | Comece por | Confira também |
| --- | --- | --- |
| PDF, bloco perdido ou repetição | [Extratos em blocos](#extratos-em-blocos), [CF-02](#cf-02-ordem-e-repetições) | [Repetições entre blocos e FITID](../backend/tests/test_statement_account_exports.py), [CF-11](#cf-11-formatos-e-paridade) |
| Valor ou direção em célula | [CF-01](#cf-01-movimentos-e-sinais), [PF28 em tabelas](h3-finance.md#integridade-monetária-e-direção) | [Papéis monetários](rel-04-5-papeis-monetarios.md) |
| Débito em outra linha no OCR | [CF-06](#cf-06-divergência-e-revisão), [PF27](h3-finance.md#pertencimento-monetário-por-ocorrência) | [Célula e entrega](../backend/tests/test_monetary_ownership.py), [CF-01](#cf-01-movimentos-e-sinais) |
| Título, obrigação ou novo domínio | [Eventos](financial-document-events.md), [títulos genéricos](generic-title-reports.md) | [Elegibilidade por saída](architecture.md#domínios-e-saídas), [downloads de títulos](../backend/tests/test_generic_title_reports_http.py) |
| Saldo recuperado do PDF | [CF-03](#cf-03-saldos-impressos), [CF-04](#cf-04-cálculo-e-inferência) | [CF-05](#cf-05-independência), [CF-06](#cf-06-divergência-e-revisão) |
| Edição ou restauração | [CF-07](#cf-07-valor-e-histórico), [CF-08](#cf-08-restauração) | [CF-06](#cf-06-divergência-e-revisão), [CF-09](#cf-09-consulta-e-saldo-manual), [CF-10](#cf-10-ledgerbal), [CF-11](#cf-11-formatos-e-paridade) |
| Saldo em OCR reprovado ou troca de conta | [CF-06](#cf-06-divergência-e-revisão), [CF-09](#cf-09-consulta-e-saldo-manual), [CF-10](#cf-10-ledgerbal) | [CF-11](#cf-11-formatos-e-paridade) |
| Download ou regeneração OFX | [CF-09](#cf-09-consulta-e-saldo-manual), [CF-11](#cf-11-formatos-e-paridade) | [CF-10](#cf-10-ledgerbal), [FITID V2](rel-02-6-5-1-identidade.md), [versão autorizada](../backend/tests/test_movement_conservation.py) |
| Destino financeiro da conversão | [CF-12](#cf-12-incorporação) | [CF-08](#cf-08-restauração) |

**Produto** resume invariantes aprovadas. **Hoje** identifica descrições de implementação iniciadas em `f965601`. Os recortes evoluíram em revisões diferentes. Confira o símbolo e os **Testes** na árvore em uso antes de inferir cobertura. **Limite** indica lacuna e **Pendente** indica decisão de produto. O caso B é o extrato sintético sem saldos de CF-11.

## Extratos em blocos

Aplique a mesma política em PDF nativo, OCR e demais leitores. Cabeçalho ausente, vários meses, aberturas mensais repetidas ou paginação reiniciada, isoladamente, não justificam recusar movimentos legíveis. Distinga informação opcional de cobertura dos dados indispensáveis para atribuir ano, mês, valor, sinal ou conta. Nunca os invente.

Identifique blocos independentes, extraia todos os movimentos, tente conciliar cada bloco e reúna os resultados preservando datas, valores, sinais, repetições legítimas e páginas de origem. Confira a continuidade entre blocos da mesma conta. Lacuna, sobreposição, cobertura incerta ou saldos divergentes exigem revisão explícita. Não ajuste valores, crie ou remova movimentos para fechar a conta, valide indevidamente o saldo global ou omita um bloco posterior ilegível.

Prefira políticas compartilhadas. Cubra esses limites nos [testes de múltiplos períodos](../backend/tests/test_multi_period_statements.py) e confira `test_repeated_blocks_of_one_account_keep_distinct_ofx_transaction_ids` na [exportação por conta](../backend/tests/test_statement_account_exports.py). Separar manualmente por mês é uma saída temporária.

## CF-01 Movimentos e sinais

**Produto** — Preserve data, histórico, centavos, sinal e origem. Não invente campos ilegíveis nem importe avisos como movimentos.

**CSV e XLSX** — Na [célula monetária](../backend/app/application/normalization/amount.py), confira a grafia completa antes de remover separadores. Espaços entre moeda e parênteses preservam o débito. Valide o agrupamento, os dígitos e a precisão. Uma magnitude sem sinal pode receber a direção declarada. Sinal explícito, parênteses, sufixo D/C, tipo financeiro e coluna de débito ou crédito preenchida devem concordar. O conflito ou um dígito incerto suspende a leitura antes de S2. Um zero sem sinal na coluna oposta pode acompanhar uma única quantia não nula.

Confira os [papéis das colunas](../backend/app/application/parsers/column_mapping.py) e a [decisão por linha](../backend/app/application/parsers/tabular_amount.py) também na conciliação. Tipo e Natureza admitem categorias. Quando a coluna mostra direção em outra linha, uma lacuna exige evidência independente para uma quantia não nula. A coluna dedicada D/C tem esse papel desde o cabeçalho. Sem indicação de direção, uma magnitude comum continua positiva. Histórico e campos documentais não determinam o sinal. Um cabeçalho posterior no XLSX não autoriza omitir lançamentos anteriores.

Use [PF28](h3-finance.md#integridade-monetária-e-direção) e o [ciclo de downloads](../backend/tests/test_structured_amount_downloads.py) de CF-07, CF-08 e CF-11. Corrigir o sinal em uma nova leitura pode mudar o FITID V2 e renumerar repetições. Confira o que já foi importado antes de importar novamente.

**Extrato com coluna Tipo** — Na [grade de lançamentos](../backend/app/application/parsers/pdf/layout_specific/business_columns.py), vincule cada campo ao cabeçalho vigente. Separe os controles pelo rótulo completo. Uma descrição como “Estorno tarifa” pode acompanhar um crédito. Se Tipo estiver vazio, exija sinal explícito no valor. Suspenda sinais incompatíveis e células de origem incerta. Saldo e Documento são opcionais. Um número no histórico só vira referência quando o campo tem suporte documental. A mudança de grade encerra essa autoridade e repetir o cabeçalho não efetiva itens futuros.

Compare o inventário de origem com a prévia mesmo quando o líquido fecha. No H3 use PF05, PF12, PF16, PF17, PF19 e PF20. Os [testes de células e rotas](../backend/tests/test_business_type_columns.py) exercitam paginação e pertencimento. Confira também os [arquivos baixados e a restauração](../backend/tests/test_business_type_downloads.py). Corrigir sinal ou histórico pode mudar a identidade V2 de um lançamento já importado.

**Precisão monetária (REL-03.2)** — Antes de converter o texto em número, confira se o valor é finito e representa centavos exatos. `100,100` equivale a `100,10` nos formatos com vírgula decimal. Uma fração de centavo diferente de zero impede a conversão, mesmo quando o arredondamento daria zero. A [validação monetária](../backend/app/application/normalization/money.py) reutiliza [o contrato decimal](../backend/app/application/canonical_movements.py) e verifica a representação numérica, as duas casas do OFX e a célula numérica do XLSX. Entradas, saídas e líquido são somados em decimal e verificados antes da publicação.

**OFX SGML e XML** — Compare as ocorrências de `TRNAMT` pelo valor assinado e de `DTPOSTED` pelo conteúdo completo dentro de cada `STMTTRN`, antes de consolidar as correções. Um conflito impede a conversão do arquivo inteiro. A verificação não agrupa lançamentos, contas ou períodos. Veja [casos de fronteira, sinais, saldos e reimportação](../backend/tests/test_ofx_precision.py) e CF-02.

**Hoje** — Na Unicred, [`parse_native_unicred_grid`](../backend/app/application/parsers/pdf/native_unicred_grid.py) separa as colunas e a seção de lançamentos futuros. [`parse_pdf_transactions`](../backend/app/application/pdf_parser.py) preserva a abertura impressa mesmo sem a primeira posição.

**Testes** — [Unicred](../backend/tests/test_pdf_parser_unicred_columns.py) cobre `test_native_unicred_pipeline_preserves_bank_and_financial_totals`, `test_native_unicred_excludes_dated_future_entries_after_statement_footer` e `test_native_unicred_rejects_negative_value_in_credit_column`.

**Histórico** — A [REL-02.6.1](rel-02-6-1-evidencias.md) separa rodapés comprovados no agrupado, Asaas e Bling e cabeçalhos de colunas repetidos no agrupado. Os [testes de integridade](../backend/tests/test_pdf_description_integrity.py) preservam complementos, referências e lançamentos com texto ambíguo. Em CF-11, os casos A e B exigem igualdade integral de históricos e FITIDs. Uma fração avulsa não comprova paginação.

**Data e narrativa** — Em uma lista agrupada, a data do título governa o grupo. Uma referência dentro do histórico ou a emissão do extrato não altera o dia do movimento. Em uma tabela com horários, o contato encerra o complemento textual e a próxima linha financeira continua sujeita à validação. Uma seção de lançamentos futuros pode atravessar páginas. Nos extratos assinados, distinga a posição impressa da citação de saldo pelo papel da linha e das colunas. Veja [PF30 a PF32](h3-finance.md#narrativa-e-limites-do-grupo). Uma nova leitura pode recuperar operações e alterar o FITID por data ou histórico. Confira a conta e as ocorrências já importadas antes de reimportar.

## CF-02 Ordem e repetições

**Produto** — Preserve repetições legítimas e páginas de cada bloco. Lacunas exigem revisão, sem afirmar continuidade.

**Dia impresso em OCR** — Associe cada data à linha física da própria página e seção antes de herdar o dia de um grupo aberto. Considere as linhas de controle concorrentes, a inclinação e o espaço entre linhas. Uma data de emissão, de abertura ou de fechamento não inicia um lançamento. O encerramento diário interrompe a herança. Um dia isolado pode iniciar um grupo na página seguinte quando a continuidade está comprovada, sem conflito de conta, período ou dia. Ambiguidade de pertencimento exige suspensão mesmo com saldos corretos. A ordem dos objetos do OCR não substitui as posições impressas. Preserve as referências originais ao ordenar. Consulte a [PF29](h3-finance.md#dia-da-movimentação-em-ocr) e a [associação geométrica](../backend/app/application/parsers/pdf/row_geometry.py). Uma correção do dia pode mudar o FITID V2 e renumerar ocorrências equivalentes. Antes de importar um período repetido, confira os movimentos já incorporados.

**Consulta impressa e autoridade dos leitores** — A identificação da apresentação pode mudar sem mudar a consulta financeira. A [grade nativa](../backend/app/application/parsers/pdf/native_cash_columns.py) e a [representação sequencial](../backend/app/application/parsers/pdf/monthly_text_scope.py) precisam demonstrar o vínculo das operações com a própria tabela antes de publicar. Um título genérico não identifica um banco. Conta, moeda, dias e referências dependem de evidência local. Confira períodos repetidos, inclusive quebrados entre linhas. Não use a data de abertura como data herdada. Uma coluna ilegível não autoriza a soma de dois livros.

Preserve os movimentos posteriores comprovados fora da seleção e informe a exclusão. Se a consulta coincide com a tabela principal completa, somente os saldos dessa tabela podem chegar à prévia, ao resumo XLSX e ao OFX. Uma divergência restrita ao anexo excluído não invalida os controles da principal. Se o corte atravessa uma tabela, nem o saldo final impresso nem uma posição intermediária estabelecem o fechamento da consulta. Em CF-06, separe controle aritmético divergente de associação documental incerta. Em CF-11, confira [PF26](h3-finance.md#restrições-financeiras-entre-rotas) e o efeito da separação entre histórico e documento sobre a identidade V2 ao reimportar.

**Tabela complementar com datas internas e posteriores** — Na [grade mensal nativa](../backend/app/application/parsers/pdf/bradesco_monthly.py), a consulta impressa delimita a seleção. Quando uma segunda tabela de lançamentos recentes atravessa o fim da consulta, confira as duas grades inteiras antes de separar as ocorrências. Exija conta e moeda compatíveis, posições individuais, totais próprios, abertura ligada à última posição impressa e primeiro dia explícito posterior ao último movimento da tabela principal. Preserve repetições e datas herdadas dentro da grade com origem comprovada. Suspenda a combinação se um título, a geometria, o vínculo de conta ou uma sobreposição deixarem dúvida material.

Em CF-05, CF-06 e CF-10, uma diferença aritmética isolada exige revisão dos valores legíveis. Mantenha o recorte até o último dia solicitado inclusive e informe quantas operações posteriores ficaram fora. A data de consulta e os saldos das tabelas completas não comprovam a cobertura nem os extremos do recorte. Em CF-11, confira a ausência de janela global e de saldo final no OFX e de limites no resumo XLSX, inclusive após edição e restauração. Veja [PF25](h3-finance.md#uma-tabela-atravessa-o-fim-do-período).

**Extrato agrupado com valores assinados** — Na [continuação diária](../backend/app/application/parsers/pdf/grouped_pagination.py), só uma linha compatível pode herdar o dia aberto na página anterior. Uma data nova, a troca de escopo ou uma posição de encerramento interrompe a associação. Um cabeçalho compatível pode repetir o período e o resumo. Vincule o complemento identificado à linha de origem e mantenha as referências de ambas as páginas. Confira a [invariância PF24](h3-finance.md#invariância-à-paginação).

Uma referência ou um pagamento no início da página não identifica o emissor. Preserve a identificação institucional explícita. Distinga o estado da operação do nome da contraparte e confira o favorecido que introduz o próximo pagamento.

Compare entradas e saídas separadamente, posições diárias em ordem contábil e os extremos do mesmo livro. Uma divergência impede apresentar os limites na prévia, no resumo XLSX e em LEDGERBAL, inclusive após regeneração. Preserve as operações legíveis sob revisão. A concordância das somas não certifica a cobertura ou o histórico. Recuperar uma repetição, corrigir uma descrição ou retirar uma atribuição indevida de banco pode alterar FITIDs na reimportação. Veja [as contraprovas e as entregas](../backend/tests/test_grouped_pagination.py).

**Parcelas de um grupo diário** — Na [grade de poupança](../backend/app/application/parsers/pdf/statement_components.py), o título diário e a primeira data devem concordar no período local. Uma data isolada também pode abrir um grupo vertical. A célula de valor, a natureza e a direção sustentam cada ocorrência. Não transpor a data para outra seção, página ou conta. Conferir separadamente o saldo após cada linha, cada intervalo entre totais e a composição das posições parciais quando impressos. Nenhuma diferença cria uma parcela. Na tabela simples de conta corrente, exigir um grupo de rendimentos delimitado por datas consecutivas na mesma grade. Ver [contraprovas e downloads](../backend/tests/test_statement_components.py) e [propriedades H3](h3-finance.md#componentes-do-grupo-diário).

**Grupos diários entre páginas** — No [leitor diário](../backend/app/application/parsers/pdf/layout_specific/nubank_daily.py), o intervalo repetido indica cobertura. O dia e a direção vêm do grupo aberto. A mudança de página ou a repetição do dia não encerra o histórico. Preserve os complementos e as referências da ocorrência de origem, inclusive entre valores iguais. Confira [as fronteiras e os downloads](../backend/tests/test_daily_page_continuity.py) e [os controles posicionados](../backend/tests/test_nubank_ocr_daily_blocks.py). A igualdade de subtotais não comprova associação nem valida sozinha o saldo do período. Uma nova leitura com data ou histórico corrigido pode alterar o FITID em CF-11.

**Cobertura após um saldo** — Na [REL-04.2](rel-04-2-especificacao.md), o [leitor BB assinado](../backend/app/application/parsers/pdf/bb_signed_ocr.py) examina também os valores e datas posteriores, inclusive na mesma página. Aberturas reconhecidas pela grade separam blocos. Sem nova abertura, o saldo anterior ao próximo movimento passa a ser um controle intermediário. Consulte os [testes de cobertura](../backend/tests/test_bb_document_coverage.py) para CF-01, CF-03, CF-06, CF-10 e CF-11.

O [autoatendimento BB com colunas C/D](../backend/app/application/parsers/pdf/bb_cash_ocr.py) tem a mesma obrigação no OCR e no PDF textual posicional. Preservar os critérios locais de sinal, depósitos pendentes, valores fragmentados entre páginas e saldos de rodapé.

**Identidade sintética** — A [decisão V2](rel-02-6-5-1-identidade.md) numera ocorrências desde 1 na ordem ativa de cada combinação de conta publicada, moeda, dia, valor assinado e histórico normalizado, inclusive entre blocos. Um recorte que separe duas tarifas iguais pode reutilizar o primeiro ID. Nunca descarte linhas por essa coincidência. O FITID não serve como chave de incorporação em CF-12.

**OFX nativo** — A [REL-02.6.3](rel-02-6-3-evidencias.md) consolida substituições e exclusões pela identidade bancária dentro do arquivo antes da normalização. Referências ambíguas ou sem original impedem a conversão. Veja os [testes do leitor](../backend/tests/test_ofx_corrections.py) e a [revisão e reimportação em HTTP](../backend/tests/test_ofx_corrections_http.py) para CF-07, CF-08 e CF-11.

**Contas e moedas** — A [REL-02.6.4](rel-02-6-4-evidencias.md) vincula lançamentos e controles ao extrato de origem antes da conciliação. O FITID recebido é evidência por conta. A exportação segue usando o sintético. Veja os [testes de isolamento](../backend/tests/test_ofx_accounts.py) para CF-01, CF-05, CF-07, CF-08, CF-10 e CF-11. A moeda original de uma compra já convertida pelo emissor não altera a de contabilização. Totais em várias moedas exigem uma evolução independente.

**Hoje** — [`combine_statement_results`](../backend/app/application/parsers/pdf/statement_blocks.py) reúne blocos. A projeção de CF-04 distingue sequência física de ordem contábil.

**Testes** — Em [múltiplos períodos](../backend/tests/test_multi_period_statements.py), compare `test_legitimate_repeated_transactions_are_preserved_and_duplicates_can_still_be_reviewed` e `test_a_later_invalid_block_is_not_silently_dropped`. [Agrupado](../backend/tests/test_grouped_balance_controls.py) cobre `test_descending_accounting_order_preserves_physical_rows` e `test_discontinuous_blocks_retain_separate_page_references`.

## CF-03 Saldos impressos

**Caixa e aplicações na tabela completa** — Na [conferência diária](../backend/app/application/parsers/pdf/itau_terminal_controls.py), compare cada posição com o acumulado do seu escopo em ordem contábil. O caixa inclui todas as operações. A aplicação e o resgate têm efeito inverso na carteira e efeito nulo no total. Rendimento pago continua no fluxo externo. Uma posição patrimonial não cria operação. A conta pode ficar negativa. Uma aplicação automática precisa ter recursos suficientes para cada resgate.

Na ausência de posição terminal separada, cada saldo diário deve vir após os movimentos do dia. Os valores impressos de caixa, investimento e total devem explicar as mesmas três aberturas ao longo da grade, inclusive quando um controle não aparece em todos os dias. Confira também as somas diárias. Se a abertura impressa confere com o caixa, preserve-a. Para separar uma abertura consolidada, exija posição de investimento, total e confirmação por investimento anterior aos movimentos ou por mais de uma data de caixa. Marque a abertura calculada para revisão e use o último caixa impresso com sua data. A cobertura incompleta continua sinalizada.

Se faltar sustentação ou houver conflito, mantenha os movimentos legíveis e deixe os limites indisponíveis. Diferencie insuficiência de evidência de divergência demonstrada. A posição terminal separada mantém sua própria regra de comparação. Em CF-07 a CF-11, preserve a ordem mesmo com uma única data e evite projetar saldos individuais fora do período. Confira [os downloads e a restauração](../backend/tests/test_cash_balance_scope.py) e as [propriedades PF21 e PF22](h3-finance.md#escopo-e-publicação-de-saldos).

**Itaú mensal sem saldo por lançamento** — No [leitor nativo](../backend/app/application/parsers/pdf/native_itau_monthly.py), a coluna de saldo pode ficar vazia nas operações. Exija cobertura da grade, datas e conta compatíveis, totais identificados por direção e fechamento de conta corrente separado do consolidado. Aplicações automáticas debitam a conta e resgates a creditam. Confira esses fluxos contra o totalizador próprio e as posições do investimento. O resumo consolidado exclui as transferências internas. Uma posição patrimonial, um saldo a liberar ou um detalhamento em anexo não cria lançamento.

Com investimentos, a abertura de caixa calculada pelo fechamento e pelos movimentos exige revisão. Repetir a equação não valida essa abertura. Sem investimento identificado, confira a abertura do resumo contra o fechamento da conta e cada direção do fluxo. Mantenha vazias as posições individuais ausentes. Nos [testes de entrega](../backend/tests/test_itau_monthly_aggregate.py), confira o fechamento da conta na data final do período, as duplicatas e a restauração em CF-11. Ambiguidade na grade ou nos controles usados para recuperar o extrato suspende a entrega inteira.

**Hoje** — Na leitura agrupada, [`detached_control` e `with_grouped_controls`](../backend/app/application/parsers/pdf/grouped_controls.py) registram origem, natureza, data, página e linha dos controles. Abertura e fechamento não são posições individuais. Saldo disponível não substitui fechamento contábil. No Itaú, [`check_terminal_table`](../backend/app/application/parsers/pdf/itau_terminal_controls.py) distingue caixa, aplicação, agregado e posição terminal.

**Testes** — [Agrupado](../backend/tests/test_grouped_balance_controls.py) contrasta `test_original_controls_are_not_individual_balances` e `test_available_snapshot_is_not_a_ledger_closing`. [Itaú](../backend/tests/test_itau_terminal_controls.py) contrasta `test_conventional_cash_controls_remain_verified` e `test_uncertain_terminal_is_not_silently_skipped`.

## CF-04 Cálculo e inferência

**Hoje** — No extrato agrupado elegível, [`project_grouped_balances`](../backend/app/application/parsers/pdf/grouped_controls.py) pode inferir a abertura de uma posição posterior ou do fechamento datado do período. Marca a inferência para revisão. [`opening_from_posting` e `calculate_running_balances`](../backend/app/application/normalization/balance.py) consideram o trecho anterior e projetam posições. Fechamento calculado permanece distinto do impresso. Sem base de cálculo, mantenha o saldo desconhecido, distinto de zero.

**Testes** — [Agrupado](../backend/tests/test_grouped_balance_controls.py) cobre `test_late_position_in_grouped_pdf`, `test_independent_bounds` e `test_undated_terminal_does_not_borrow_last_movement_date_or_prove_opening`.

**Limite** — A inferência depende do leitor. Compare [controles opcionais](optional-statement-controls-2026-11-10.md) e [`test_missing_opening_keeps_movements_and_checks_only_available_intervals`](../backend/tests/test_optional_statement_controls.py). Após edição, siga CF-05 e CF-07.

## CF-05 Independência

**Fidelidade e conciliação** — Verifique a cobertura contra o documento antes de comparar saldos. Cada lançamento precisa de data, direção, valor e vínculo inequívocos com a conta, o histórico e a referência, quando impressa. Uma coluna opcional vazia não desloca as demais. Confira a sequência física, inclusive áreas gráficas, transições de página e a retomada de movimentos depois de controles. Uma operação pendente ou uma posição não ganha efeito financeiro por conter um número de documento.

Em qualquer família com controles comparáveis, subtraia de cada posição impressa a anterior e o fluxo assinado entre elas, em centavos exatos. Sem posição anterior, a primeira apenas ancora o intervalo seguinte. Recomece em cada controle impresso, inclusive após uma divergência. Diferenças que se anulam no total continuam exigindo revisão. Uma posição posterior não substitui uma abertura ou um fechamento explícito.

Entregue os movimentos comprovados com revisão quando faltar evidência de conciliação. Só descreva a diferença como observada entre informações impressas quando os dois controles tiverem o mesmo escopo e todos os movimentos intermediários estiverem cobertos, com valores independentes dos saldos. Se a origem permanecer incerta, informe a limitação. Ambiguidade material sobre a operação, o sinal ou o pertencimento suspende a entrega. Veja [PF23](h3-finance.md#intervalos-entre-controles) e os [testes de células assinadas](../backend/tests/test_bb_native_cells.py).

**Produto** — Não ajuste movimentos para forçar conciliação.

**Limite** — Na reconciliação circular da OFX-47, os saldos que reconstroem um valor não fornecem confirmação independente. [`_maybe_reconcile_single_token_balance_noise`](../backend/app/application/pdf_parser.py) pode reinterpretar um valor sem sinal explícito como saldo e derivar o movimento pela diferença.

**Testes** — [Leitor tabular](../backend/tests/test_pdf_parser.py) caracteriza a heurística em `test_accumulate_tabular_row_reconciles_single_token_balance_noise_when_sign_is_implicit` e sua restrição em `test_accumulate_tabular_row_keeps_single_token_amount_when_sign_is_explicit`. Nenhum comprova independência. Na revisão do agrupado, [`_check_closing`](../backend/app/application/review_balances.py) exige origens impressas para comparar os extremos. Veja [`test_inferred_opening_does_not_become_independent_validation`](../backend/tests/test_review_balances.py).

## CF-06 Divergência e revisão

Antes de conciliar, confirme a origem, o papel, a direção e o valor de cada ocorrência. Uma posição financeira ou uma quantia no histórico não substitui a célula do lançamento. A [geometria](../backend/app/application/parsers/pdf/monetary_geometry.py) e os limites de página, seção, conta e período devem sobreviver à troca de leitor. Suspenda as ocorrências ambíguas mesmo quando os totais fecham. Preserve as independentes com aviso de cobertura parcial quando a separação for comprovada. Uma divergência apenas aritmética admite revisão com os movimentos comprovados. Verifique a [PF27](h3-finance.md#pertencimento-monetário-por-ocorrência) e compare os FITIDs quando mudar o contexto identificado.

**Produto** — Preserve movimentos legíveis e sinalize divergências. Um aviso global não prova erro em cada linha.

**Hoje** — Compare controles de mesma natureza e período. [`statement_balance_check`](../backend/app/application/balance_checks.py) registra informado menos esperado. Sem diferença ou sem dados suficientes, pode retornar `None`. [`apply_statement_review`](../backend/app/application/parsers/pdf/statement_review.py) marca `financial_controls_validated=0` tanto por falha financeira quanto por cobertura parcial. O indicador isolado não distingue os motivos. [`build_pdf_review_guidance`](../backend/app/application/pdf_review_guidance.py) orienta a revisão.

**Testes** — [Agrupado](../backend/tests/test_grouped_balance_controls.py) cobre igualdade e um centavo de diferença em `test_independent_bounds`, incompatibilidade em `test_control_outside_printed_period_is_preserved_without_comparison` e conflito local em `test_conflicting_individual_position_is_not_overwritten_by_a_matching_summary`. Para publicação de saldo em OCR, siga CF-10.

## CF-07 Valor e histórico

Antes de editar, confira a [identidade de cada ocorrência](rel-04-4-1-11-identidade.md) entre a prévia e o relatório, inclusive nas linhas excluídas. A equivalência de conjuntos da conversão permite ordens que o editor posicional não pode usar. Veja [permutação, contas, reabertura e falha atômica](../backend/tests/test_review_identity.py).

**Precisão na revisão** — Free e PRO conferem os valores originais de crédito, débito e saldos manuais antes de salvar. Uma edição inexata preserva a versão anterior e seus arquivos. A restauração recupera o valor assinado sem arredondá-lo. Os [testes HTTP](../backend/tests/test_ofx_corrections_http.py) comparam a edição de um centavo e a restauração em OFX, CSV e XLSX. Em CF-10, saldos datados nulos e saldos iguais a zero continuam distintos. Em CF-11, a projeção validada precede o cálculo do FITID V2.

**Hoje** — [`ReviewCommandService.apply`](../backend/app/application/review_commands.py) atualiza totais das linhas ativas. Em extratos elegíveis, [`review_statement_balances`](../backend/app/application/review_balances.py) preserva os controles originais, refaz as posições em ordem contábil quando há base e exige revisão após mudança financeira. Alterar só o histórico preserva saldos e divergências. Veja os [comandos compartilhados](review-command-service-ofx68.md).

**Testes** — [Revisão](../backend/tests/test_review_balances.py) cobre `test_review_export_reopen_and_restore` e `test_out_of_period_date_does_not_compare_or_display_stale_calculations`. Em [edições](../backend/tests/test_convert_edits_api.py), consulte `test_convert_edits_recalculates_running_balances_after_edit_and_xlsx_export`, `test_convert_edits_rejects_invalid_credit_debit_pair` e `test_convert_edits_can_correct_description_of_an_imported_zero_amount`.

**Limite** — Confira [`supports_statement_review`](../backend/app/application/review_balances.py) antes de aplicar CF-07 a CF-09. A projeção exige um extrato identificado. Multiconta, múltiplos blocos, cartão e limites indisponíveis seguem outros caminhos.

## CF-08 Restauração

**Hoje** — [`revertRowToOriginal`](../frontend/ofx-convert.js) e [`saveTransactions`](../pro/src/data/http-workspace-repository.ts) enviam comandos de linha. Ao recuperar a sequência original de identificadores, datas e valores ativos, sem saldos manuais, [`_restore_evidence`](../backend/app/application/review_balances.py) recupera posições e estado financeiro, inclusive divergências anteriores.

**Testes** — Compare CF-07 com [`test_revert_recovers_an_original_mismatch_not_a_clean_statement`](../backend/tests/test_review_balances.py) e [`test_statement_evidence_and_difference_survive_s3_reload_and_reversion`](../backend/tests/test_s3_analysis_storage.py). Para versão e auditoria, veja [`PostgresMovementRepository.apply`](../backend/app/adapters/conversion/canonical_movements.py) e [PostgreSQL](../backend/tests/test_canonical_movements_postgres.py) em `test_insert_delete_restore_and_review_have_stable_ids_and_audit` e `test_stale_generation_cannot_publish`.

**Limite** — A restauração depende das evidências salvas. Não recupera dados já descartados de conversões antigas.

## CF-09 Consulta e saldo manual

**Identificação no PDF** — Na [REL-03.5.4](rel-03-5-4-identificacao.md), um complemento inequívoco pode preencher um campo ausente. Tanto o ajuste por download quanto a edição passam por [verificação de destino](../backend/app/application/bank_association.py) antes de gravar. Se a identificação divergir da origem ou do complemento já firmado sem prova de correção, preserve a versão e os arquivos anteriores. A consulta passiva continua disponível. Contas com escopo próprio mantêm a proibição de ajustes globais.

**Hoje** — [`TempAnalysisStorage.get_convert_report_path`](../backend/app/application/storage_service.py) reutiliza arquivos sem ajustes. Em CF-07, salvar sem edições nem ajustes preserva a versão. [`LegacyAnalysisState._normalize_convert_overrides`](../backend/app/application/legacy_analysis_state.py) distingue saldo manual, inclusive zero, de ausência. Informá-lo não cria evidência impressa. Um GET com ajustes OFX pode gravar alterações. Confira CF-10.

**Testes** — [`test_report_download_without_overrides_does_not_republish_legacy_metadata`](../backend/tests/test_s3_analysis_storage.py) proíbe escrita no S3 simulado. Em [saldos manuais](../backend/tests/test_review_balances.py), compare `test_explicit_closing_survives_later_edits_without_inventing_opening`, `test_manual_opening_only_is_not_an_observed_closing` e `test_manual_bounds_retain_original_controls_and_independent_difference`.

**Caso B** — O fechamento manual persiste após editar um valor. Informar só a abertura permite calcular posições, sem criar fechamento observado nem `LEDGERBAL`.

## CF-10 LEDGERBAL

**OCR com mais de um bloco** — O [adaptador OCR](../backend/app/application/pdf_parser.py) conserva a partição de movimentos, a validação e a data observada de cada fechamento. Dois saldos locais elegíveis podem ser publicados com revisão de continuidade e sem saldo global. Uma divergência localizada não invalida o controle independente do outro bloco. A moeda publicada integra o FITID V2. Veja a [comparação da REL-04.2](rel-04-2-evidencias.md).

**Controles por bloco** — Na [REL-03.5.5](rel-03-5-5-evidencias.md), mantenha abertura, fechamento contábil e disponível em observações separadas. O OFX não tem saldo inicial equivalente. Para o disponível use apenas a posição datada elegível em `AVAILBAL`. Em um PDF com vários meses, o vínculo das linhas vem da origem. A janela de uma resposta nunca cobre a lacuna entre duas delas.

**Hoje** — Um saldo retornado por [`ConversionPipeline.run_parsed_document`](../backend/app/application/conversion_pipeline.py) não basta para publicação. Em [`get_convert_report`](../backend/app/routers/report.py), [`ReviewCommandService.prepare_export`](../backend/app/application/review_commands.py) verifica o vínculo de CF-09 antes de considerar ajustes. Para o mesmo destino, não herda saldos se `balance_bounds_unavailable` estiver ativo. Caso contrário, aceita controles validados ou extrato elegível sem `financial_validation_failed` nas linhas. Ajustes explícitos têm precedência. [`build_ofx_statement`](../backend/app/application/ofx_writer.py) publica o fechamento recebido, inclusive zero, quando há uma data de referência conforme CF-11.

**Teste que revelou a regressão da REL-02.3** — [`test_printed_image_upload_and_reports_over_real_http`](../backend/tests/test_image_statement_print_wrapper.py), OCR simulado e identificação no download. Com abertura correta, publica 130,00. Com `mismatched_opening=True`, exige `financial_controls_validated=0`, revisão, dois movimentos e nenhum `LEDGERBAL`, apesar dos 130,00 na análise.

**Produto** — Em uma ou várias contas, uma edição preserva cada controle originalmente elegível, sua natureza, data e proveniência, inclusive quando gera divergência. Mantenha saldos observados, calculados e manuais separados. Uma edição não promove um controle rejeitado ou ausente. Recalcule os resultados do bloco, sinalize a divergência antes de exportar e preserve os demais blocos. Confira [a REL-02.3](../backend/tests/test_review_balances.py) e [a matriz da REL-02.6.4](rel-02-6-4-evidencias.md#revisão-de-uma-ou-várias-contas).

**PDF multiconta** — A [REL-02.6.4.1](rel-02-6-4-1-evidencias.md) preserva a elegibilidade anterior à primeira edição de cada bloco. Ela exige validação de origem, abertura e fechamento conhecidos, datas dentro do período e conciliação original. A revisão não concede elegibilidade a blocos recusados ou a linhas antigas sem confirmação. Se um lançamento sair do período impresso, identifique o limite afetado e suspenda o cálculo com aquela abertura. Preserve a observação datada. Ao recuperar a sequência original, restaure as posições e os alertas da fonte.

**PDF de conta única** — O aviso de revisão do documento, isoladamente, não retira do download padrão uma posição já publicada pelo conversor. Publicação e validação financeira são decisões distintas. Uma troca não resolvida suspende a nova projeção, inclusive em extratos inativos. A [proteção dos sete casos com aviso](../backend/tests/test_statement_review_parity.py) exige tanto o saldo original quanto a continuidade da revisão.

**OFX nativo** — Sem abertura independente, compare o líquido revisado com o original do bloco. Não deduza uma abertura nem afirme divergência do saldo bancário. Conserve `LEDGERBAL` e `AVAILBAL` com seus próprios `DTASOF`. Se uma data nova ultrapassar o período, avise e omita somente o limite comprometido. Veja [os testes de revisão e restauração](../backend/tests/test_ofx_accounts.py).

**Grade OCR com crédito, débito e saldo individual** — A [geometria](../backend/app/application/parsers/pdf/ocr_column_geometry.py) determina o pertencimento e a ordem física. O [leitor](../backend/app/application/parsers/pdf/ocr_positioned_ledger.py) mantém os índices originais para consulta. A posição não supre uma quantia ausente. Uma nova abertura encerra a herança de data. Sem data comprovada no início da tabela adicional, só se entrega o livro independente se ambas as tabelas tiverem abertura, intervalos e totais próprios conferidos. A prévia deve identificar a exclusão e exigir revisão, sem validar o conjunto. O saldo datado no arquivo se refere ao recorte. A separação entre documento e histórico e a moeda explícita podem alterar o FITID V2 em relação a leituras anteriores. Antes de reimportar, confira a conta e as ocorrências já incorporadas. Veja [provas e limites](h3-finance.md#colunas-com-saldo-individual-em-ocr).

## CF-11 Formatos e paridade

**Moeda e período** — Confira a [auditoria da EXP-033](rel-03-5-5-auditoria.md) e [os testes de propagação](../backend/tests/test_financial_evidence_export.py). A declaração de moeda pertence ao bloco. O padrão de gravação não comprova BRL. Em PDF, se dois blocos independentes comprovarem moedas de contabilização distintas, recuse antes de somar. Valores originais, câmbio informativo e compras contabilizadas na mesma unidade não caracterizam mistura. Preserve a autoridade já gravada. No OFX, publique apenas a janela civil completa e aplicável, com fim exclusivo no dia seguinte. Limites de OFX nativo continuam sob a regra de CF-10.

**Identidade publicada** — Use o par agência e conta do mesmo bloco. Preserve zeros e identificadores opacos. No PDF comum, o OFX une o DV numérico simples e conserva o valor de origem na análise. A [regressão de associação](../backend/tests/test_bank_association.py) cobre a restauração, conflitos e colisões entre contas. Confira a [auditoria de FITID e reimportação](rel-03-5-4-auditoria.md) antes de integrar.

**Diagnóstico interno** — Na [REL-03.5.1](rel-03-5-evidencia-ofx.md), consulte `diagnose_ofx` sobre a versão autorizada. Para análises canônicas, use o método do repositório que compara a moeda da análise na mesma transação. O diagnóstico permanece passivo. Para novas capturas de PDF, a [projeção por bloco](../backend/app/application/pdf_statement_export.py) consulta o diagnóstico para filtrar períodos e controles elegíveis. Um campo ausente não bloqueia o download. O V2 usa o escopo publicado. Confira CF-03 a CF-10 para a diferença entre controle, elegibilidade e revisão.

**Produto** — Free e PRO compartilham as regras financeiras e os avisos. Para o mesmo extrato e versão, preserve os mesmos movimentos em OFX, CSV e XLSX quando elegíveis. A paridade não habilita um formato vedado pela [política do documento](../backend/app/application/conversion/contracts/financial_documents.py).

**Resposta OFX 1.0.2** — A [REL-03.3](rel-03-3-estrutura-ofx.md) separa o instante técnico de geração (`DTSERVER`) das datas financeiras e o identificador da resposta avulsa (`TRNUID=0`) do FITID V2. Um único signon precede os conjuntos de banco e cartão, nessa ordem. Preserve uma resposta por bloco, a ordem dentro de cada tipo e os saldos de CF-10. Sucesso de geração não valida o extrato. Confira os [testes de estrutura e restauração](../backend/tests/test_ofx_response.py) e os [downloads Free e PRO](../backend/tests/test_ofx_accounts.py). Compare arquivos completos com relógio controlado.

**Texto OFX** — Na [REL-03.4](rel-03-4-texto-ofx.md), a leitura respeita a declaração e preserva NAME, MEMO, CHECKNUM e REFNUM de origem. Mantenha a grafia extraída separada do histórico de conciliação, da chave [FITID V2](../backend/app/application/ofx_identity.py) e da apresentação. Exporte SGML 102 com USASCII e CHARSET 1252 em bytes Windows-1252 estritos, NFC, CRLF, sem BOM, com escape único. Converta quebras e tabulações de formatação em espaços apenas na saída. Os mesmos bytes chegam por HTTP, armazenamento e ZIP.

**Limites por formato** — MEMO contém o histórico completo até 255 caracteres. NAME admite 32 e mantém o complemento independente. Omita a repetição longa. CHECKNUM admite 12 e REFNUM 32, com zeros à esquerda. Documento genérico longo só cabe em anotação inequívoca recuperável em MEMO. Não invente referência. Se o texto não couber, contiver controle ambíguo ou não for representável, suspenda todo o OFX daquele extrato e explique o campo e as alternativas. Preserve revisão e formatos fiéis, inclusive CSV quando o XLSX também for inviável. Reavalie após a edição. Confira os [testes de bytes, limites, lote e três reimportações](../backend/tests/test_ofx_text.py) em CF-01, CF-07, CF-08 e CF-11.

**Identidade nativa pendente de F6** — Até a [decisão definitiva sobre os campos inválidos](rel-03-3-estrutura-ofx.md#f6--identificação-nativa-originalmente-inválida), preserve FID recebido sem ORG e BANKID, BRANCHID ou ACCTTYPE recebidos em CCACCTFROM. Essas saídas continuam não conformes. Não crie esses defeitos em entradas válidas. Remover os campos pode renumerar os FITIDs na reimportação.

**Paridade** — [PDF, OCR simulado e OFX reimportado](../backend/tests/test_statement_review_parity.py) verificam valores esperados por conta, inclusive após edição compensatória, exclusão, retorno manual e restauração. [HTTP e lote PRO](../backend/tests/test_statement_account_exports.py) cobrem o isolamento e a reabertura. O OFX não transporta a abertura impressa nem o histórico da revisão do PDF.

**Hoje** — [`ExportArtifactService.write_convert_artifacts`](../backend/app/application/export_artifact_service.py) projeta as linhas ativas. Compare valores com sinal no OFX e CSV com crédito menos débito no XLSX.

**Testes** — [`test_download_and_empty_review_preserve_financial_state`](../backend/tests/test_passive_conversion.py) compara downloads repetidos nos dois produtos, inclusive tarifas idênticas e ausência de saldo. [Itaú](../backend/tests/test_itau_terminal_controls.py) exige o mesmo aviso e OFX sem saldo em `test_free_terminal_delivery` e `test_pro_terminal_delivery`.

**Data do saldo** — A [REL-02.5](rel-02-5-dtasof.md) vincula `DTASOF` ao fechamento efetivamente publicado. [`_closing_date`](../backend/app/application/export_artifact_service.py) verifica origem, escopo e valor. Sem data comprovada, inclusive para fechamento manual, [`_resolve_ledger_asof`](../backend/app/application/ofx_writer.py) usa a maior data dos movimentos ativos exportados apenas por compatibilidade. Sem ambas as datas, omite o agregado. Confira os [cenários de referência](../backend/tests/test_ledger_reference_date.py).

**FITID e revisão** — Em CF-07 e CF-08, republicar com a mesma chave financeira e ocorrência recupera o [FITID V2](../backend/app/application/ofx_identity.py). Alterar conta, moeda, dia, valor ou histórico normalizado muda a chave e pode renumerar repetições. Documento editável, saldos e anotações ficam fora. Em CF-09, consultar um arquivo já gerado pode devolver a versão anterior. É proibido usar segredos de autenticação para gerar identidade financeira. Veja os [vetores, recortes e ciclos de reimportação](../backend/tests/test_ofx_identity.py) e [limites de compatibilidade](rel-02-6-5-1-identidade.md).

**Mudanças de extração** — Uma nova leitura do mesmo documento pode mudar a agência, conta, moeda ou descrição normalizada. Mesmo sem alteração na fórmula V2, uma correção de escopo pode renumerar todos os lançamentos da conta. Uma correção de histórico pode afetar a linha e as classes de repetição envolvidas. Confira os [testes de caracterização](../backend/tests/test_ofx_identity.py) e o [aceite restrito da transição](rel-02-6-5-1-evidencias.md#aceite-v2). Free e PRO avisam sobre duplicação antes de baixar OFX. Nunca deduza que o cliente já importou um período.

## CF-12 Incorporação

**Produto** — Converter, revisar, exportar ou reprocessar não incorpora movimentos nem substitui dados aceitos. A confirmação deve ser explícita, autorizada, idempotente, versionada e auditável.

**Hoje** — Siga [`FinancialIncorporations.confirm`](../backend/app/application/financial_incorporations.py) e o filtro [`accepted_source_sql`](../backend/app/application/financial_visibility.py).

**Testes** — [Isolamento](../backend/tests/test_converter_financial_isolation.py) cobre `test_only_explicit_send_contributes_and_converter_does_not_block_send` e `test_same_file_in_converter_cannot_reuse_or_edit_an_accepted_import`. [`test_edit_invalidates_preview_and_requires_review_again`](../backend/tests/test_financial_preparation_postgres.py) cobre confirmação obsoleta. Como em CF-08, os casos PostgreSQL exigem banco local descartável.
