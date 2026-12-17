# REL-02.6.4 — Contas e identidade de origem no OFX nativo

## Reprodução e critérios independentes

A base é `baddab2637e1`, após a PR #724. A primeira versão da PR #725
(`269fad6`) foi ajustada na mesma branch após a decisão sobre a REL-02.3.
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
   a sequência de IDs, datas e valores ativos com a assinatura original.
   A exportação preserva as observações elegíveis, inclusive após edição.
   Mantém-se a invalidação preventiva das sugestões no armazenamento
   canônico do PRO. Nenhum saldo global é inferido ou validado.

## Revisão de uma ou várias contas

Na versão inicial da PR #725 (`269fad6`), qualquer mudança nos IDs, nas datas
ou nos valores ativos suprimia todos os controles do bloco. Oito testes
falharam antes do ajuste, incluindo os ciclos HTTP Free e PRO. A política
aprovada para a mesma PR aplica o princípio da [REL-02.3](../backend/tests/test_review_balances.py)
aos documentos de conta única e multiconta. Uma edição por si só não retira a
elegibilidade de uma observação bancária.

Na REL-02.3, quando há uma abertura independente de 1.000,00 e um fechamento
impresso de 1.335,00, a edição que leva o cálculo a 1.336,00 produz uma
diferença de −1,00 (informado menos calculado). O fechamento publicado continua
em 1.335,00, com sua referência original. Uma posição calculada isoladamente
ou um controle rejeitado na leitura continuam inelegíveis.

No OFX nativo, o leitor não dispõe de abertura independente para essa equação.
A [política de revisão compartilhada](../backend/app/application/review_balances.py)
compara IDs, datas e valores das linhas ativas e conserva a referência da
primeira versão. Para o OFX, calcula em cada bloco a **variação líquida**,
igual ao líquido revisado menos o original, com valores decimais. Essa medida
quantifica a edição. Não comprova erro no fechamento bancário. Não se deduz
abertura, saldo corrente ou novo saldo disponível. Saldos manuais globais
continuam bloqueados no OFX com origem identificada.

### Matriz sintética dos controles

Na conta 12345, o conjunto completo inclui `LEDGERBAL` 90,10 com
`DTASOF` 20261130235959[-3:BRT], `AVAILBAL` 0,00 com `DTASOF` 20261129,
`DTSTART` 20261101 e `DTEND` 20261201. O líquido inicial é −9,90.
Na prova com dois lançamentos, o crédito de 10,00 eleva o líquido original a
0,10 e ambos os saldos observados são zero. A conta de controle 67890 usa
os mesmos instantes, com saldo contábil de 190,10.

| Ação | OFX em `269fad6` | OFX após ajuste | Variação e revisão após ajuste |
| --- | --- | --- | --- |
| Alterar apenas o histórico | Completo | Completo | Sem variação ou novo alerta |
| Alterar débito de 9,90 para 12,00 | Sem controles | Completo | −2,10, conferir lançamentos |
| Alterar também o crédito de 10,00 para 12,10 | Sem controles | Completo, ambos os zeros | 0,00, edição sem divergência líquida |
| Mudar a data para 30/11 | Sem controles | Completo | 0,00, dentro do período |
| Mudar a data para 01/12 à meia-noite BRT | Sem controles | Somente `DTEND` omitido | 0,00, conferir data final |
| Mudar a data para 31/10 | Sem controles | Somente `DTSTART` omitido | 0,00, conferir data inicial |
| Excluir a tarifa original | Sem controles | Completo, bloco vazio | +9,90, conferir lançamentos |
| Restaurar a sequência original | Completo | Completo | Variação removida, OFX original recuperado |
| Editar sem saldo contábil de origem | Sem controles | Disponível datado e período | Nenhum fechamento criado |
| Disponível sem data obrigatória | Conversão recusada | Conversão recusada | Evidência insuficiente |
| Editar a conta 12345, observar 67890 | Completo em 67890 | Completo em 67890 | Segunda resposta idêntica byte a byte |

O comparativo de valor e saldo foi repetido com e sem a segunda conta.
A edição de uma conta não pode compensar uma divergência em outra. Em
períodos diferentes da mesma conta, o alerta e os controles são locais ao
bloco. A numeração de ocorrências para FITIDs sintéticos continua por conta.
Mudanças em repetições idênticas podem alterar o número de ocorrência de
um lançamento posterior da mesma conta.

### Revisão e formatos

- A recomendação de revisão acompanha o resultado estruturado. A análise
  mantém, por bloco, o líquido original, o revisado, a variação e os limites
  comprometidos em `statement_account.ofx_review`. A restauração integral
  remove essa projeção. Alterar apenas o texto após uma edição financeira
  mantém a comparação anterior. Uma igualdade líquida não equivale à restauração.
- Free e PRO mostram a diferença e identificam a conta antes do download,
  inclusive após excluir a última linha do bloco. No PRO, o ZIP verifica os
  avisos depois de salvar as edições pendentes. A decisão de prosseguir
  não altera os controles. O seletor do Free continua restrito a PDF.
- OFX mantém os lançamentos revisados e as observações originais. Os dois
  XLSX mostram no Resumo os saldos datados, o período original e a comparação
  dos líquidos. CSV conserva as linhas ativas com origem e moeda, sem uma
  linha fictícia para sinalizar um bloco vazio.

### Interoperabilidade para a REL-03

A [especificação OFX Banking 2.3, seções 3.2.7 e 3.2.8](https://financialdataexchange.org/wp-content/uploads/2025/12/OFX-Banking-Specification-v2.3.pdf#page=89)
estabelece início inclusivo e fim exclusivo para a busca. Uma data bancária
original pode anteceder o início da busca. Só se confrontam datas inseridas
ou alteradas com os limites presentes. Comparam-se os instantes com o fuso
declarado e o instante que o escritor produz para a nova data. Meia-noite
BRT de 01/12 é anterior a meia-noite de 01/12 no fuso −05 e coincide com
meia-noite BRT. A prova de fuso falhou antes de ajustar a comparação.

O escritor mantém o dialeto SGML 1.02. Importadores estritos podem recusar
um intervalo com apenas um limite, um bloco sem movimentos ou a falta de
saldo contábil elegível. Um importador também pode tentar reconciliar um
saldo de origem com o líquido editado. A saída OFX não transporta o aviso
da interface nem o histórico de revisão, e a reimportação isolada não
recupera a comparação. Avaliar na REL-03 a validação estrutural por versão,
o comportamento dos importadores nesses casos e a representação de datas
sem hora informada. Não se fabricam limites, saldos ou ajustes de compensação.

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
  Após editar uma tarifa para 12,00, as duas configurações de contas
  apresentaram variação de −2,10 e os saldos e datas originais.
- Chromium local com respostas sintéticas restauradas no Free em BRL, USD e
  EUR, nas larguras de 390 e 1.440 px. Os 18 cancelamentos antes de baixar
  OFX, CSV e Excel impediram a requisição. Cada aviso identificou somente
  a conta afetada. O [diálogo do PRO](../pro/src/components/workspace/document-download.test.tsx)
  e o [lote após salvamento](../pro/src/components/workspace/workspace-actions.test.tsx)
  foram exercitados com Vitest.

## Validação local

| Execução | Resultado |
| --- | --- |
| `scripts/test_backend.py --impacted --dry-run --explain` e seleção ampliada | 28 módulos, 309 aprovados, 34 pulados, 3 avisos |
| Execução sem filtros de `scripts/test_backend.py` | Resultados finais registrados na [PR #725](https://github.com/claston/gettdone/pull/725) |
| `scripts/check_pdf_compatibility.py` contra `baddab2` | 90 casos, zero erros ou diferenças de geometria. Sem medição de desempenho local |
| `scripts/check_review_compatibility.py` contra `baddab2` | 170 casos, zero erros |
| PRO com Node 22, `npm run test:run -- --maxWorkers=1` | 73 arquivos e 515 testes aprovados |
| PRO, `npm run typecheck` e `npm run lint` | Sem erros. Três avisos em `public/privacy-consent.js` |
| Ruff, texto e navegação do Free, sintaxe JS, UTF-8 e diferenças Git | Sem erros |

O seletor automático não abrangeu todos os consumidores. A seleção manual
incluiu documentos, revisões, conciliação, HTTP, restauração, exportação,
contas, persistência canônica e apresentação. O resultado sem filtros e os links de CI ficam na PR. O Prettier global (`npm run format:check`)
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
