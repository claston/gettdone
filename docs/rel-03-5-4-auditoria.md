# EXP-032 • Auditoria de identidade para decisão H6

Base `251d1d86dbc25b2b2cc65b7322114fa016cbdbc5`. Aplicação definitiva `a05177e71905d6173031b85fa4f57f767b8b5348`, produzida por `308654a` e comparada em `6d7654e` com a árvore de trabalho limpa. Apenas documentos e controles sintéticos. O escopo do aceite está [registrado ao final](#aceite-h6).

**[FITIDs anteriores e corrigidos por ocorrência](rel-03-5-4-fitids.csv)**. Importar identificadores como texto. A coluna de ordem segue a sequência física de cada OFX. As trincas abaixo representam banco, agência e conta publicados. CHECKING permanece igual. `000`, `0001` e `000000` podem ser substitutos históricos. Nenhum deles comprova identificação por si só.

| Fonte e cenário | Antes → candidato | Movimentos com novo FITID | Prova e interpretação |
| --- | --- | ---: | --- |
| C09 • generic_opening_control_is_metadata | 033/0001/000000 → 000/0001/000000 | 2 | O título “Extrato de Conta Corrente BANCO TESTE” identifica um emissor sem código no catálogo. A grade sugeria Santander. O código da análise passa de 033 a desconhecido. O escritor usa o padrão histórico 000. |
| C25 • bradesco_reordered_header | 237/0001/1234 → 237/1234/1234567 | 2 | “Ag: &#124; CC: 1234 123456-7 &#124; Entre” contém os dois valores na ordem dos rótulos. Totais conferem. |
| C26 • bradesco_printed_totals_diverge | 237/0001/1234 → 237/1234/1234567 | 2 | Mesmo par de C25 com totais impressos divergentes. O aviso e a rejeição do controle para validação permanecem. |
| C29 • lot_origin_rotated_native | 000/0001/000000 → 000/0001/123456 | 3 | A linha “0001 - 12345.6 CCOR” fica sob “Ag. Conta”. A agência passa a ser documentada. O 033 da TED não identifica o titular. |
| C50 • bradesco_native_wrapped | 237/0001/1234567 → 237/1234/1234567 | 3 | “Ag: 1234 &#124; CC: 123456-7”. O cabeçalho reaparece na continuação. |
| C51 • bradesco_missing_period | 237/0001/00123456 → 237/1234/00123456 | 3 | “Ag: 1234 &#124; CC: 0012345-6”. A ausência de período permanece. |
| C52 • bradesco_separate_section_opening | 237/0001/123456 → 237/1234/123456 | 4 | “Ag: 1234 &#124; CC: 12345-6”. A abertura da outra seção não fornece a identidade. |
| P05 • Wise BRL sem atividade | 000/0001/000000 → 000/0001/12345678 | 0 | O leitor Wise confirma “Número da conta” seguido de 12345678, mesmo sem linhas. Mantém saldo de 1,50 e data de 30/04/2026. |
| continuation • Bradesco com continuação sem novo par | 237/0001/123456 → 237/1234/123456 | 3 | “Extrato de: Ag: 1234 &#124; CC: 12345-6” na primeira página de [bradesco_continuation](../backend/tests/test_audited_financial_extractions.py). A continuação não indica outro destino. |
| santander • PJ sem movimento | 033/0001/000000 → 033/0001/12.345678-9 | 0 | “Agência”, “0001”, “Conta Corrente” e “12.345678-9” na [página 2 do resumo](../backend/tests/fixtures/empty_statements.py). Sem fechamento datado. |
| 18w • primitiva de escrita | 000/0001/001 → 000/0001/A-001X | 1 | O parâmetro literal da sonda REL-03.4 é A-001X. Sem documento de origem. A unidade permanece ausente na saída desse controle. |
| Wise-BRL e Wise-USD • controles adicionais | 000/0001/000000 → 000/0001/12345678 | 6 + 6 | Mesmo rótulo de P05 com seis movimentos em cada unidade, sem conversão cambial. |
| opaque • variante de Extrato-A | 000/0001/000000 → 000/0001/A-001x | 6 | A conta sob “Conta corrente” foi substituída no PDF sintético por A-001x. As duas tarifas iguais permanecem distintas. |

## Resultado e risco

- H2 comparou 90 PDFs. As 21 diferenças diretas nos sete primeiros casos também aparecem contra a referência congelada. São sete arquivos OFX, seis agências, três contas, o nome e o código de C09, dois nomes de emissor nas linhas canônicas e uma indicação de origem no cabeçalho. Há 96 diferenças herdadas sem nova aprovação necessária. O comparador de revisão não encontrou diferenças em 170 estados.
- Os sete casos H2 alteram 19 ocorrências. A matriz complementar de controle altera outras 22, incluindo 18w, a continuação Bradesco, Wise nas duas moedas e a variante opaca. Total de 41 ocorrências, 39 FITIDs distintos antes e 39 depois, pois C25 e C26 repetem os mesmos lançamentos. Não somar cópias do mesmo período como ocorrências de produção.
- Conferência dos OFX após excluir apenas as tags de identificação e FITID, com a mesma normalização de relógio do H2 ou geração fixa nas sondas. Todo o restante coincide, inclusive data, ordem, sinal, valor, texto, referências, moeda, saldos, datas e limites quando presentes. CSV e planilhas coincidem nos casos comparados. O algoritmo e os vetores V2 não mudam.
- Não há interseção de FITIDs antigos e novos em nenhum arquivo alterado com movimento. Um importador que use somente FITID pode duplicar todos os lançamentos de um período sobreposto já importado ou encaminhá-los para outra conta. Conferir a conta de destino e o período antes de reimportar. Nenhuma medição real de duplicidade ou homologação externa.

## Referências da comparação

A árvore é o objeto Git de `backend/app` em cada commit. Ela não inclui testes, documentação ou frontend. O prefixo inicial correto é `eba11bde`. A forma `eba11be` omite um caractere.

| Commit | Árvore de aplicação | O que mudou |
| --- | --- | --- |
| `929d529` | `eba11bde251e95bcd57eef0b79a6cf2517263708` | Primeira implementação da associação bancária. |
| `14e9842` | `ad4b84ff9d0e270233bbd94deee1c8ce8d829d04` | Continuação sem cabeçalho, identificador composto da Caixa, distinção do conflito do emissor e mensagem de limite OFX. O relatório marcou alterações locais porque havia documentação em edição. A aplicação já estava commitada. |
| `308654a` | `a05177e71905d6173031b85fa4f57f767b8b5348` | Ajuste de P5 somente em `bank_association.py` no código da aplicação. O outro arquivo do commit acrescenta regressões. |

Os três relatórios possuem os mesmos conjuntos completos de diferenças, inclusive os valores anteriores e posteriores. Os pares de FITID são definidos por caso e ordem no OFX. Os 19 movimentos do H2 correspondem a 17 IDs distintos antes e depois porque C25 e C26 contêm os mesmos movimentos.

A comparação direta parte de `251d1d86dbc25b2b2cc65b7322114fa016cbdbc5`. O [comparador H2](../scripts/free_converter_guard.py) aponta para [free_converter_document_baseline.json](../backend/tests/fixtures/free_converter_document_baseline.json), com referência congelada `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`. A referência `c3cf02c` citada no primeiro pedido de aceite pertence a outro arquivo, `free_converter_baseline.json`. A correção dessa citação não muda os dados comparados. O SHA-256 das 21 diferenças congeladas reproduzidas diretamente com a referência ativa é o mesmo da auditoria abaixo.

As duas comparações alcançam os mesmos 21 campos e os mesmos resultados finais. Os sete arquivos OFX anteriores da referência congelada pertencem a outra versão do escritor. Cada conjunto precisa ser conferido contra sua própria referência. Os 19 pares publicados no CSV comparam a entrega com a base direta.

## Verificação incremental de P5

A suíte detectou na árvore intermediária que uma restrição impedia o complemento de agência em análises antigas com emissor incerto. O [teste de origem](../backend/tests/test_statement_issuer_evidence.py) ficou inalterado. Após a correção, passaram as variantes de cabeçalho simples e conflitante, as duas rotas de ajuste e os [controles negativos de destino](../backend/tests/test_bank_association.py).

A comparação entre `14e9842` e `6d7654e` confirmou igualdade dos 90 resultados financeiros de PDF, dos 170 estados de revisão, dos 62 estados complementares e do arquivo CSV completo desta auditoria. Os sete PDFs afetados são idênticos byte a byte. A única entrada regenerada com bytes diferentes foi o PDF sintético protegido por senha, com a mesma rejeição. O SHA-256 do corpus final é `d8ed88d882d8fb9e9cec6d645697e30475893812871213da1521ce4cd34cd1b1`.

| Conjunto idêntico nas três árvores | SHA-256 |
| --- | --- |
| 21 diferenças diretas | `f25bc5acc1e24792836820c24bc303d5087e61fe14ec01d1bd0275b4e34a070d` |
| 21 diferenças contra a referência congelada, excluindo as 96 herdadas | `7781310a2457749636e2041e6f6d9cafe5a910dce2c7f5ab99350a985cc454c7` |
| 19 pares de FITID por caso e ordem | `4bca64e6b6ec4d5bed12a5e892b73eb7e4c69c7df08178dd5bff386f4293151d` |

Para reproduzir os resumos, usar JSON em UTF-8, sem espaços adicionais, chaves ordenadas e caracteres não ASCII literais. Conservar a ordem dos vetores de diferenças do comparador. Para os FITIDs, ordenar as listas `[caso, ordem, anterior, corrigido]` por caso e posição física a partir de 1. A conferência incluiu igualdade direta dos registros antes do cálculo dos resumos.

Com o leitor do produto, os movimentos originais reproduziram os 41 FITIDs antigos e os 41 novos trocando somente a identificação publicada. Duas gerações por caso (28 saídas) e três ciclos de reimportação nos 12 casos com movimentos (36 ciclos) preservaram as identidades e os dados financeiros. Em cópias na memória, o comparador recusou 15 adulterações no PDF e as mesmas 15 na revisão, abrangendo centavo, sinal, dia, histórico, ordem, exclusão, repetição, conta, banco, agência, saldo, data do saldo, FITID, moeda e referência.

## Como verificar

1. Execute os dois comparadores com a base acima e o manifesto do repositório, conforme a [especificação](rel-03-5-4-identificacao.md). No relatório PDF, filtre por caso e examine as diferenças diretas e as diferenças contra a referência congelada sem aceite herdado. Na execução de `14e9842`, o SHA-256 do corpus gerado foi `cacda2786d9b088016a99bf9e2cf5793e85cf900d05f1f598269476ccb6492e0`.
2. Para as sondas fora do H2, passe os mesmos bytes pelo pipeline de cada revisão em diretórios temporários separados e salve a análise com relógio fixo em 19/12/2026, 01h UTC. O conjunto complementar inclui estados da réplica sintética REL-03.4, revisões, o controle 18w e os geradores acima. Use [wise_lines](../backend/tests/test_wise_statements.py) com e sem atividade e [variant](../backend/tests/test_grouped_balance_controls.py) para a conta opaca. Para 18w, invoque `build_ofx_statement` com uma entrada PIX de 10 em 01/11/2026, conta A-001X e moeda EUR.
3. Em 62 estados complementares, houve 55 OFX e 57 de cada artefato CSV, XLSX e relatório. Só os sete OFX adicionais listados mudaram. Na Caixa inativa, a separação de agência, operação e conta mantém `104/1234/0000000123456`. Estados recusados e formatos indisponíveis mantiveram o mesmo resultado.
4. Compare as ocorrências pela ordem física, inclusive os lançamentos iguais. Os dois registros de ordem zero indicam arquivos sem movimentos. Os testes de [associação](../backend/tests/test_bank_association.py) exercitam três ciclos de reimportação para os casos com movimento. O leitor local continua sem aceitar uma lista de transações inteiramente vazia.

## Aceite H6

Em 19/12/2026, o responsável pelo produto autorizou expressamente o registro das 21 diferenças da EXP-032 em C09, C25, C26, C29, C50, C51 e C52 e das 19 ocorrências de FITID correspondentes na comparação com a base direta. O aceite vale exclusivamente para a árvore `a05177e71905d6173031b85fa4f57f767b8b5348`. O responsável reconheceu o risco de duplicação ao reimportar períodos já importados com identificadores antigos.

O aceite da base direta é vinculado a `251d1d86dbc25b2b2cc65b7322114fa016cbdbc5`. Em complemento à autorização inicial, o responsável autorizou substituir exclusivamente a referência congelada `c3cf02c` por `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`, mediante confirmação da referência ativa. Verificamos a constante `FROZEN_BASELINE`, o campo `reference_commit` do arquivo indicado e a chamada de `compare_frozen_with_trusted_base` no [comparador de PDF](../scripts/check_pdf_compatibility.py). A reprodução com a referência ativa devolveu as mesmas 21 diferenças congeladas, com o resumo `7781310a…454c7` registrado acima.

O [manifesto](transaction-document-approvals.json) recebeu dois conjuntos exatos, um por referência, para os mesmos 21 campos. A árvore autorizada não recebeu registro para `c3cf02c`. Os valores anteriores e posteriores foram comparados campo a campo com os relatórios que fundamentaram o aceite. O arquivo congelado permaneceu inalterado.

Os 96 registros de diferenças herdadas mantêm o aceite anterior. Sondas complementares não fazem parte das exceções do manifesto. Nenhuma outra diferença, árvore, mudança de política, alteração de baseline ou tolerância, merge ou implantação foi autorizada por esse aceite.
