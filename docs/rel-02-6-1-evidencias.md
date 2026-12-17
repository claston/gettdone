# REL-02.6.1 — Integridade dos históricos financeiros

Investigação de 17/12/2026 sobre `f0d94c9`. Todos os documentos são sintéticos.
O [mapa de contratos](financial-contracts.md) orientou a verificação dos movimentos,
da ordem, das repetições, dos controles e da revisão (CF-01 a CF-03, CF-06 a
CF-08), da consulta e dos formatos (CF-09 a CF-11).

## Como o rodapé chegou ao OFX

O [Extrato B](../backend/tests/fixtures/rel01/Extrato-B.pdf) tem uma página.
A camada de texto separa a data, o histórico e o valor nas linhas 31, 32 e 33.
Na página, o valor está em y = 321 pontos e o rodapé em y = 73 e 51. Na leitura
linear do PDF, as três linhas seguintes ao valor são o título do aviso, seu
texto e o contador. As posições explicam a separação visual e não viraram
limites fixos no código.

Em `_parse_grouped_statement_lines`, o lançamento já existia quando o leitor
guardou essas três linhas como possíveis complementos. Ao terminar o documento,
`_flush_grouped_description_continuation` encontrou a mesma data ativa e juntou
todo o texto ao último PIX. No [Extrato A](../backend/tests/fixtures/rel01/Extrato-A.pdf),
a data e o controle de fechamento já haviam encerrado essa associação.
O histórico incorreto era observável em `parse_pdf_transactions`, antes de
normalizar o texto, salvar a análise ou gerar qualquer arquivo. O teste anterior
aceitava qualquer sufixo por conferir apenas o começo da descrição.

| Caso reproduzido | Antes | Depois |
| --- | --- | --- |
| B, 27/11, −R$ 75,40 | PIX ENVIADO GAMA SIMULAÇÃO / SEM VALOR BANCÁRIO Documento sintético para teste de conversão. Todos os dados são fictícios. 1 / 1 | PIX ENVIADO GAMA |
| Agrupado, títulos repetidos no meio da tabela | PIX RECEBIDO ALFA Documento 00901 Data Histórico Valor (R$) Saldo (R$) | PIX RECEBIDO ALFA Documento 00901 |
| Agrupado, página seguinte com data herdada | Data Descrição Documento Crédito (R$) Débito (R$) Saldo (R$) PAGAMENTO FORNECEDOR 654321 | PAGAMENTO FORNECEDOR 654321 |
| Agrupado, complemento no final da primeira página | PAGAMENTO | PAGAMENTO ENERGIA Ref. 0234 |
| Asaas, valor antes do texto, continuação na página seguinte | Taxa para Pix Página 1 de 2 ID TX-891 seguida do aviso | Taxa para Pix ID TX-891 |
| Bling, texto antes da próxima data | Página 1 de 2 Pagamento de conta. - Transferência Pix Página Editora Ltda | Pagamento de conta. - Transferência Pix Página Editora Ltda |

## Fronteira da correção

- O [reconhecimento de rodapés](../backend/app/application/parsers/pdf/page_footers.py)
  examina o fim de cada página. Exige linha inteira de paginação identificada
  por Página ou Folha com número e total, ou o conjunto terminal do aviso de
  simulação com declaração de dados fictícios. O contador sem rótulo só faz
  parte desse conjunto quando adjacente, inclusive na mesma linha do título.
  O texto de origem e a numeração continuam disponíveis para localizar o
  lançamento e avaliar a cobertura.
- O [agrupado](../backend/app/application/parsers/pdf/grouped_description.py)
  reconhece a repetição de duas sequências completas de colunas, na mesma
  página física para cada ocorrência. Aceita células separadas e linha única.
  A passagem com alinhamento respeita as mesmas fronteiras. Antes de limpar o
  estado na troca de página, o leitor guarda o complemento do lançamento da
  própria página quando há rodapé reconhecido ou repetição das colunas na próxima.
- [Asaas](../backend/app/application/parsers/pdf/layout_specific/asaas.py) e
  [Bling](../backend/app/application/parsers/pdf/layout_specific/bling.py) admitem
  texto antes da data. O Asaas também admite o valor antes do histórico. Se um
  possível contador rotulado for o único texto disponível, descartá-lo pode
  suprimir a movimentação. Os dois leitores preservam o texto ambíguo e marcam
  aquele lançamento para revisão. Os testes reproduzem isso com `Folha 1/1`
  e `Folha 1/2`.
- A análise também examinou o montador multilinha, que encerra a descrição
  após o valor, e as regras próprias de continuidade de Bradesco e Santander.
  O teste de [descrições posicionadas](../backend/tests/test_native_grouped_descriptions.py)
  confere CNPJ quebrado, agência, conta e regiões em duas páginas. Nenhum
  filtro global foi aplicado aos demais leitores, às edições ou à exportação.

O teste com e sem rodapé preserva no mesmo lançamento a expressão
`SIMULAÇÃO / SEM VALOR BANCÁRIO`, o nome `Página Editora Ltda`, a referência
`Ref. 1 / 1` e o identificador `E00000000202611271200ABC12345678`.
Uma fração avulsa `1 / 1` também permanece no histórico. Não há limite de
caracteres novo. Outros avisos, fragmentos sem contexto, páginas com leiautes
diferentes ou OCR com erros de reconhecimento podem exigir investigação própria.
A política de continuação não tenta adivinhar vínculos entre páginas.

## Movimentos e identidade

Os valores esperados foram transcritos do extrato antes da execução. A prévia
e os arquivos usam a normalização existente. A tabela mostra os históricos
impressos e as linhas dos valores no B, todos na página 1. As duas tarifas são
ocorrências legítimas distintas.

| Ordem | Linha | Data de 2026 | Histórico | Centavos | FITID esperado após a correção |
| --- | --- | --- | --- | ---: | --- |
| 1 | 18 | 03/11 | PIX RECEBIDO ALFA | 35050 | OFXS-6F85BE669F32711A |
| 2 | 21 | 04/11 | PAGAMENTO ENERGIA | -12030 | OFXS-687CE831F7EFA311 |
| 3 | 24 | 06/11 | TARIFA BANCÁRIA | -990 | OFXS-BA01FE2B30A55535 |
| 4 | 27 | 06/11 | TARIFA BANCÁRIA | -990 | OFXS-515DEF4395C54F12 |
| 5 | 30 | 19/11 | CRÉDITO SERVIÇOS BETA | 20000 | OFXS-11E7CB4DFD93943C |
| 6 | 33 | 27/11 | PIX ENVIADO GAMA | -7540 | OFXS-2784FC7554D4918D |

Entradas de R$ 550,50, saídas de R$ 215,50 e líquido de R$ 335,00.
O B continua sem saldos informados ou posições calculadas. O A tem abertura
de R$ 1.000,00 e fechamento de R$ 1.335,00 em 30/11.

Os IDs usam exclusivamente a chave de teste `rel-02-6-1-synthetic`. A referência
independente foi calculada com HMAC-SHA256 sobre os campos transcritos, por
exemplo `2026-11-27|-75.40|PIX ENVIADO GAMA|1`. O [algoritmo](../backend/app/application/ofx_identity.py)
permanece intacto. Apenas a sexta identidade do B mudou, de
`OFXS-5286F92C1A09F26E` para `OFXS-2784FC7554D4918D`. Os seis IDs coincidem
com os do A sob a mesma chave. Em outros arquivos, corrigir um histórico
também pode alterar a numeração de ocorrências com a mesma data, valor e texto
normalizado.

**Risco de reimportação** — O sistema de destino pode considerar nova uma
movimentação já importada com outro FITID. Antes de reimportar um período,
compare conta, data, valor, histórico e número de ocorrências com os lançamentos
já existentes. Uma coincidência de data e valor não comprova duplicidade.
Análises e arquivos antigos não são reescritos. Restaurar uma análise anterior
recupera a evidência salva naquela conversão.

## Evidência reproduzível

- A primeira rodada sobre a base teve 16 falhas e 14 aprovações. A variação
  posterior de cabeçalho, quebra sem contador e aviso curto revelou mais cinco
  falhas. A asserção do [extrato com data herdada](../backend/tests/test_pdf_parser_bank_agency.py)
  falhou antes de incluir sua sequência de colunas. Os dois casos de texto
  único falharam na primeira implementação.
- [Integridade das descrições](../backend/tests/test_pdf_description_integrity.py)
  cobre leitura nativa, texto de OCR simulado, linhas, regiões, complementos e
  os fluxos HTTP Free e PRO. A edição e a restauração do último PIX conferem
  análise reaberta, relatório, CSV, XLSX, NAME, MEMO e identidade restaurada.
  [Downloads repetidos](../backend/tests/test_passive_conversion.py) exigem
  igualdade integral com as seis descrições e os seis IDs fixos nos dois produtos.
- Em HTTP local, quatro versões do B com as mesmas linhas de movimento
  (original, sem rodapé, apenas paginação rotulada e aviso abreviado) deram os
  mesmos campos OFX verificados, inclusive as seis identidades. O CSV sintético
  retornou 200 em `POST /convert`, o relatório retornou 200 e o ID inexistente
  retornou 404. A rota desativada `POST /analyze` retornou o 405 previsto
  [no contrato HTTP](../backend/tests/test_analyze_report_http_real_api.py).
- Na árvore de aplicação `774960acb2b837dc9c3a0e5aba1b323ed2da4254`,
  passaram os 46 testes focados. Os comparadores verificaram 90 documentos
  e 170 cenários de revisão, ambos com zero diferenças contra `f0d94c9`.
  As 59 diferenças ante a referência congelada já constavam na base e
  herdaram exatamente as [aprovações existentes](transaction-document-approvals.json).
  Nenhuma diferença nova exigiu aceite. Nos dois PDFs com contador como
  único texto, a prévia preservou os dois movimentos e somente o segundo
  recebeu a indicação de revisão. A orientação geral permaneceu
  “Validação automática incompleta”.
- Não há migração, modificação de análise salva, alteração de tolerância,
  referência congelada, aprovação ou infraestrutura de testes. A reversão do
  código afeta apenas novas leituras e não desfaz importações no destino.

Comandos na raiz do repositório, com o ambiente virtual do projeto no Windows.

```powershell
backend\venv\Scripts\python.exe scripts/test_backend.py --impacted --dry-run --explain
backend\venv\Scripts\python.exe scripts/test_backend.py --impacted backend/tests/test_native_grouped_descriptions.py backend/tests/test_grouped_balance_controls.py backend/tests/test_review_balances.py backend/tests/test_multi_period_statements.py backend/tests/test_ofx_writer.py backend/tests/test_pdf_grouped_line_rules.py backend/tests/test_review_regions.py backend/tests/test_ledger_reference_date.py backend/tests/test_s3_analysis_storage.py
backend\venv\Scripts\python.exe scripts/test_backend.py
backend\venv\Scripts\python.exe -m ruff check backend/app backend/tests
backend\venv\Scripts\python.exe scripts/lint_frontend_text.py
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref f0d94c9 --approvals docs/transaction-document-approvals.json
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref f0d94c9 --approvals docs/transaction-document-approvals.json
```
