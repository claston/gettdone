# REL-02.6.4 — Contas e identidade de origem no OFX nativo

## Reprodução e critérios independentes

A base é `baddab2637e1`, após a PR #724. A implementação está em `5c239d8` e
`d04071c`. A árvore de aplicação é `9f7ca54a868b85f0a6eda509be9dd83a484145ec`.
Os dados desta investigação são sintéticos. Os testes usam HTTP em loopback,
armazenamento temporário e o processador local de lotes. Não há consultas a
produção, documentos de clientes ou fontes de câmbio.

O primeiro teste HTTP leu o SGML baixado com expressões locais, sem pedir ao
leitor em teste que confirmasse a própria saída. O documento contém dois
extratos BRL do banco 033, agência 01, com o mesmo FITID A, a mesma data e o
mesmo histórico. Cada saldo contábil está datado de 30/11/2026 às 23h59min59s
no fuso −03. O disponível é de 29/11/2026. Os valores esperados são os da
entrada, comparados em centavos por bloco.

| Conta | Movimentos antes | Movimentos depois | Contábil antes → depois | Disponível antes → depois |
| --- | --- | --- | --- | --- |
| 12345 | Conta ausente | 1 × −9,90 | Ausente → 90,10 | Ausente → 0,00 |
| 67890 | Conta ausente | 1 × −9,90 | Ausente → 190,10 | Ausente → 0,00 |
| 000000 | 2 × −9,90 | Conta ausente | Ausente → ausente | Ausente → ausente |

A execução inicial `20261217T224942Z-9c46fbe8` teve 17 falhas. Outro cenário
mostrou uma transferência, duas linhas de estorno e uma possível duplicidade
entre contas distintas. Após a correção os três indicadores ficam em zero.
Com as mesmas seis linhas reunidas em uma conta, continuam em 1, 2 e 1.
A edição de uma ponta de um par antes mantinha a transferência conciliada.
O teste adicional também falhou antes de corrigir o recálculo.

## Contratos e decisões

A [especificação OFX Banking 2.3 da FDX](https://financialdataexchange.org/wp-content/uploads/2025/12/OFX-Banking-Specification-v2.3.pdf)
define o escopo do FITID na seção 3.2.3, a moeda na seção 5.2, a conta na
seção 11.3 e as respostas bancária e de cartão nas seções 11.4.2 e 11.4.3.
A seção 11.4.4.1 descreve os lançamentos e as instruções de correção.
A separação por bloco físico, as recusas por ambiguidade e a retenção dos
controles na edição são decisões conservadoras do conversor.

1. O leitor antigo percorria `STMTTRN` globalmente. O resumo de conta única
   voltava vazio quando havia duas origens. A resolução de correções já usava
   escopo em memória, mas o descartava antes da conciliação. A saída comum
   recebia uma lista plana e usava a conta padrão. O FITID bancário também
   desaparecia e os controles datados nunca chegavam ao escritor.
2. O [leitor de blocos](../backend/app/application/parsers/ofx_statements.py)
   delimita respostas, contas de origem, lançamentos, janelas e saldos em SGML
   ou XML. A identidade local considera espécie de conta, instituição, banco,
   agência, número, tipo, chave e moeda. Os campos opacos preservam zeros,
   caixa e referências XML. O destino da transferência não identifica a origem.
   Uma única resposta antiga sem cabeçalho continua legível. Havendo várias
   respostas, uma associação inconclusiva impede a conversão inteira.
3. O [resolvedor](../backend/app/application/parsers/ofx_corrections.py)
   aplica a política da REL-02.6.3 à identidade e moeda da referência. A ordem
   física não desempata referências ambíguas. Mantêm-se os lançamentos ativos
   e suas repetições. Uma exclusão pode deixar um bloco sem lançamentos.
4. O [leitor OFX](../backend/app/application/parsers/ofx.py) reaproveita
   `statement_account` nas linhas e em `document_parts`. A linha acrescenta
   `ofx_source` com o FITID recebido, referências de correção, documento,
   identificador do servidor, data de origem e evidência cambial disponíveis.
   Esses dados seguem com a prévia, o resultado estruturado, a revisão e o
   armazenamento existente. A inclusão manual herda somente a conta e o bloco.
   Uma referência de origem jamais é promovida a chave de linha ou da Central.
5. A [conciliação e exportação](../backend/app/application/statement_account_export.py)
   compartilham os contratos multiconta já usados por PDFs. Cada conta tem
   sua própria sequência de ocorrências para o
   [FITID sintético](../backend/app/application/ofx_identity.py), inclusive
   entre períodos. O algoritmo, o segredo e as chaves existentes permanecem
   intactos. Duas contas podem legitimamente exportar o mesmo FITID sintético.
   Ao reimportar, a evidência é o identificador recebido nesse novo arquivo.
   Não se tenta recuperar o FITID da primeira instituição a partir do sintético.
6. A [revisão](../backend/app/application/review_commands.py) compara, por bloco,
   a sequência de IDs, datas e valores ativos com a assinatura original. Uma
   edição financeira retém os saldos originais para consulta e suprime os
   controles e a janela no OFX daquele bloco. Restauração exata recupera as
   observações. Alterar apenas o histórico preserva saldos. A igualdade dos
   totais não basta. Mantém-se a invalidação preventiva das sugestões no
   armazenamento canônico do PRO. Nenhum saldo global é inferido ou validado.

## Moedas, formatos e limites

- `CURDEF` é a moeda de contabilização padrão. `ORIGCURRENCY` indica que o
  emissor já converteu o valor. Em cartão BRL, a compra de −55,00 com referência
  USD e `CURRATE` 5.5000 mais a tarifa de −9,90 produz −64,90 BRL nas duas
  leituras. O conversor não aplica a taxa. `CURRENCY` substitui a moeda na
  transação ainda sem conversão. Taxa informada não comprova consolidação.
- A leitura separa as moedas. Free e PRO recusam totais mistos, inclusive
  quando só parte das respostas declara a moeda. A mensagem orienta a
  conversão por moeda. Os totais públicos continuam numéricos e de uma só
  moeda. A apresentação do Free usava BRL fixo e a inclusão canônica do PRO
  aplicava o padrão BRL a OFX. Ambos usam agora a moeda informada. A grade PRO
  identifica banco, conta e moeda. A ausência de moeda em todo o arquivo
  mantém o comportamento histórico local. Totais multimoeda ficam para
  uma evolução independente.
- O [escritor](../backend/app/application/ofx_writer.py) emite respostas por
  bloco, separa conta e cartão, mantém os instantes de origem, `LEDGERBAL`
  e `AVAILBAL` distintos, inclusive zero. Um saldo informado não comprova
  abertura, continuidade ou conferência independente. O formato histórico
  de conta única numérica sem tipo, chave nem moeda continua juntando o dígito
  verificador na saída. Não se aplica essa normalização entre blocos.
- CSV identifica a origem de cada linha ativa. Não representa um extrato
  vazio nem saldos independentes. Os dois XLSX incluem origem e aba Resumo
  com controles por bloco. O documento editável continua separado do FITID.
  Um ajuste global não substitui os dados nativos. A inclusão em vários
  blocos exige referência explícita na API. As telas de inclusão geral não
  selecionam a conta. A conciliação avulsa com planilha, limitada a reais e
  sem coluna de conta comprovada, recusa várias contas e moeda estrangeira.
- O leitor não cobre integralmente a gramática OFX, documentos concatenados,
  várias identificações FI ou um arquivo convencional inteiro sem lançamentos.
  Com todos os movimentos excluídos por instruções bancárias, a conversão de
  origem pode concluir vazia. A reimportação sem nenhum lançamento continua
  sujeita à recusa convencional. Não há recuperação retroativa de dados
  descartados, registro global de identidades, migração ou alteração de PDF.

## Evidências reproduzíveis

- [Matriz, moedas, revisão e reimportação](../backend/tests/test_ofx_accounts.py),
  [lote PRO](../backend/tests/test_ofx_corrections_http.py) e
  [apresentação do Free](../backend/tests/test_ofx_accounts_frontend.py).
  Editar de 9,90 para 12,00, apagar e restaurar a primeira tarifa conserva
  a segunda resposta OFX byte a byte. A restauração recupera o arquivo inteiro.
- Verificação complementar com as 24 permutações de quatro blocos em SGML
  e XML. Duas tarifas A na conta 0001, agência 01 do banco 033, uma substituição
  de A por B na agência 02, exclusão de A no banco 041 e crédito A de 7,00
  na conta 0002. As 48 combinações mantiveram os IDs ativos, valores e saldos
  contábeis de 100,00, zero, 12,00 e −23,00 em suas respectivas origens.
- O OFX gerado a partir da fixture sintética consolidada do Santander foi
  reimportado três vezes. Agência 0017, conta 123456, crédito de 50,00,
  débito de 20,00 e saldo de 130,00. Agência 0039, conta 987654, mesmos
  movimentos e saldo de 230,00. Ambos conservaram a referência de 30/09/2026.
- Validação HTTP manual em loopback. `POST /convert`, `GET /report/{id}` e
  download OFX retornaram 200 para BRL, USD e EUR. Moedas mistas e conta
  ambígua retornaram 400 em sessão independente. Relatório inexistente
  retornou 404. A rota desativada `POST /analyze` manteve o 405 esperado.


## Validação local

| Execução | Resultado |
| --- | --- |
| `scripts/test_backend.py --impacted --dry-run --explain` e seleção ampliada | 24 módulos, 246 aprovados, 34 pulados, 3 avisos |
| Primeira execução sem filtros de `scripts/test_backend.py` | 6.164 aprovados, 247 pulados e 2 falhas esperadas, 3 avisos |
| `scripts/check_pdf_compatibility.py` contra `baddab2` | 90 casos, zero erros ou diferenças de geometria. Sem medição de desempenho local |
| `scripts/check_review_compatibility.py` contra `baddab2` | 170 casos, zero erros |
| PRO com Node 22, `npm run test:run -- --maxWorkers=1` | 73 arquivos e 513 testes aprovados |
| PRO, `npm run typecheck` e `npm run lint` | Sem erros. Três avisos em `public/privacy-consent.js` |
| Ruff, texto e navegação do Free, sintaxe JS, UTF-8 e diferenças Git | Sem erros |

O seletor automático não abrangeu todos os consumidores. A seleção manual
incluiu documentos, revisões, conciliação, HTTP, restauração, exportação,
contas, persistência canônica e apresentação. A primeira suíte completa
começou antes dos últimos reforços. O resultado da repetição sem filtros e
os links de CI ficam na PR. O Prettier global (`npm run format:check`)
sinalizou 193 arquivos, incluindo formatação anterior em um teste da grade.
Não foi aplicada uma reformatação geral.

Para repetir no Windows, use o Python de `backend\venv\Scripts` com o
runner acima sem filtros. Para cada comparador use
`--base-ref baddab2 --approvals docs/transaction-document-approvals.json`.
Os comparadores usaram a mesma árvore de aplicação e as aprovações existentes,
sem tocar nas tolerâncias. Para repetir a prova curta de isolamento, execute
`scripts/test_backend.py --impacted backend/tests/test_ofx_accounts.py backend/tests/test_ofx_accounts_frontend.py backend/tests/test_ofx_corrections_http.py`
com o mesmo Python.

## Integração e reversão

Os metadados adicionais permanecem nos objetos JSON existentes. Artefatos
antigos sem origem não ganham associação retroativa. Consumidores posicionais
de planilhas e CSV devem conferir os novos cabeçalhos. Uma versão anterior
não garante isolamento em uma nova exportação. Em caso de reversão, reverta
os commits juntos, preserve os originais e suspenda o reprocessamento de OFX
multiconta até a correção. Não há operação de banco de dados.
