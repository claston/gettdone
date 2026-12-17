# REL-02.5 — Data de referência do saldo contábil

## Contrato de exportação

O conversor gera SGML com `VERSION:102`. O capítulo 11 de `Ofexfin4.doc` e o arquivo
`OFXBANK.DTD` do [pacote oficial OFX 1.0.2](https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip),
publicado pelo [grupo OFX da FDX](https://financialdataexchange.org/about-fdx/ofx-work-group/),
definem `LEDGERBAL` com `BALAMT` e `DTASOF`, a data de referência daquele saldo.
`DTPOSTED` pertence à movimentação. `DTSTART` e `DTEND` delimitam a consulta de
movimentos. O saldo disponível tem agregado próprio, `AVAILBAL`. A emissão do
documento tampouco comprova a data do fechamento.

O escritor usava a maior data de movimentação mesmo com fechamento posterior.
Sem movimentos, podia recorrer ao período ou ao relógio. O fluxo por conta
também substituía a data depois de gerar o OFX.

1. Preservar o critério existente para decidir se o fechamento pode ser publicado.
   Se faltar o valor, omitir o agregado. Zero é um valor válido.
2. Usar a data do fechamento contábil impresso quando a evidência identifica o
   saldo publicado, com o mesmo valor e no mesmo escopo. Um resumo que vincula
   explicitamente o fechamento a um período único pode comprovar essa relação.
   O intervalo isolado não basta. Em blocos contínuos vale o fechamento do último
   bloco validado. Uma lacuna não autoriza um saldo global.
3. Um fechamento manual, mesmo de valor idêntico, não herda a data impressa.
   Uma abertura inferida não invalida a data de um fechamento comprovado.
   A edição de uma linha que muda apenas o total calculado mantém a referência
   do fechamento original enquanto ele for o valor publicado.
4. Por decisão do responsável pelo produto, sem data comprovada usar a maior
   data entre as movimentações ativas exportadas, inclusive para saldos manuais
   ou inferidos elegíveis. Recalcular a cada geração sem gravar essa data como
   evidência. Na ausência de ambas as fontes, omitir `LEDGERBAL`. Essa escolha
   evita inventar uma data e limita a conformidade com a DTD, que exige o agregado
   na resposta bancária. O formato de horário existente permanece inalterado.

Os dois produtos usam a mesma resolução na [exportação](../backend/app/application/export_artifact_service.py)
e no [escritor](../backend/app/application/ofx_writer.py). O fluxo agrupado reutiliza
`balance_controls`. Quando necessário, os leitores preservam valor e data em
`original_closing_reference`, campo privado opcional da análise temporária.
Análises antigas continuam legíveis. Sem evidência preservada, aplica-se a regra
de compatibilidade na regeneração. Não há migração nem reescrita de downloads antigos.

## Cenários sintéticos

As expectativas vêm das linhas de saldo, do escopo e das edições do teste.
As datas abaixo são de `DTASOF`. Os lançamentos mantêm suas próprias datas.

| Cenário | Antes | Depois |
| --- | --- | --- |
| Extrato A, Free e PRO, R$ 1.335,00 | 27/11 | 30/11 |
| BB, período até 31/01, saldo em 29/01 | 01/01 | 29/01 |
| BB, janeiro e fevereiro contínuos | 01/02 | 28/02 |
| BB com lacuna entre blocos | Sem saldo global | Sem saldo global |
| Wise BRL e USD, com movimentos | 10/04 | 30/04 |
| Wise BRL e USD, sem movimentos, saldo datado | Data de geração | 30/04 |
| BTG, saldo zero, emissão em 08/06 | 05/06 | 07/06 |
| SumUp, abertura inferida | 29/09 | 30/09 |
| Nubank OCR, fechamento do período | 14/09 | 30/09 |
| Santander, contas separadas com fechamento comprovado | 30/09 | 30/09 |
| Manual, exclusão e restauração da última linha | 27/11 → 19/11 → 27/11 | 27/11 → 19/11 → 27/11 |
| Sem movimento ou data própria, saldo de R$ 150,00 | Data de geração | Sem agregado no OFX |

Veja os [testes de referência](../backend/tests/test_ledger_reference_date.py),
[downloads Free e PRO](../backend/tests/test_passive_conversion.py) e
[revisão](../backend/tests/test_review_balances.py). A reprodução inicial em
`fc15249` falhou nos sete exemplos de Extrato A, Wise e BTG.

<a id="aceite-das-diferencas"></a>
## Aceite das diferenças

Em 17/12/2026, o responsável pelo produto autorizou registrar as diferenças
exatas após conferência. A [lista de aprovações](transaction-document-approvals.json)
vincula cada par de arquivos à árvore de aplicação
`862be646b0f2999435bffedda06fa18fdd571cd6`.

- Contra `fc15249`, 15 casos BB mudaram apenas `DTASOF` para 31/07, 31/08,
  07/10 ou 31/12. A conferência comparou data e valor com a linha de fechamento
  do PDF nativo ou do OCR sintético e verificou a identidade do restante do OFX.
- Um PDF vazio e seis exportações de revisão sem movimentos e sem data própria
  perderam somente o agregado de R$ 150,00 com data de geração. A revisão cobre
  conversão, configuração e download em armazenamento local e S3 simulado.
- As 16 diferenças de PDF também constam contra a referência congelada
  `26d1b7b`. São os mesmos casos. Os verificadores cobriram 90 documentos
  e 170 cenários de revisão sem diferenças pendentes. Nenhuma alteração em
  movimentos, atributos, referências congeladas, tolerâncias ou verificadores.
