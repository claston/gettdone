# REL-02.6.3 — Correções no OFX nativo

## Evidência e decisão

Base `1b4b988`, implementação `ddb90ac`, árvore de aplicação
`d85cd1fb511c8fcdd526524e2eed269eead4fe93`. Os documentos são sintéticos.
Não houve consulta a histórico bancário, ambiente de produção ou arquivos de clientes.

O leitor anterior percorria cada par de tags `STMTTRN`, lia data, valor,
histórico, tipo e documento e descartava a identidade e a instrução.
A análise, a revisão e a exportação já recebiam movimentos em excesso.
No teste HTTP inicial, ambos os pedidos de conversão e os downloads OFX
retornaram 200. Os valores esperados foram definidos em centavos, a partir
dos lançamentos fictícios, antes de modificar o leitor.

| Entrada | Antes, líquido | Depois, líquido | Movimentos na saída corrigida |
| --- | ---: | ---: | --- |
| Tarifa A de −9,90 e B que substitui A por −10,00 | −19,90 | −10,00 | Um débito de 10,00 |
| A e C que exclui A com valor de −9,90 no registro de exclusão | −19,80 | 0,00 | Nenhum |
| Tarifas distintas de −9,90, sem instrução | −19,80 | −19,80 | Dois débitos de 9,90 |

Os dois primeiros resultados anteriores foram medidos sobre a base. A
terceira linha é o controle de compatibilidade do leitor convencional.
Efeito líquido zero não comprova saldo bancário zero.

## O que a especificação determina

A [FDX publica o OFX Banking 2.3](https://financialdataexchange.org/about-fdx/ofx-work-group/).
A [seção 3.2.3](https://financialdataexchange.org/wp-content/uploads/2025/12/OFX-Banking-Specification-v2.3.pdf#page=87)
define `FITID` como identificador atribuído pela instituição, único por
instituição e conta, com até 255 caracteres e sem ordenação obrigatória.
Na [seção 11.4.4.1, páginas 230 e 231 do PDF](https://financialdataexchange.org/wp-content/uploads/2025/12/OFX-Banking-Specification-v2.3.pdf#page=230),
`CORRECTFITID` aponta para uma transação enviada anteriormente. A ação
`REPLACE` substitui a transação referenciada pelos dados da nova versão.
`DELETE` retira a referenciada. O sinal vem de `TRNAMT`. A
[versão 2.2, seção 11.4.4.1](https://financialdataexchange.org/common/Uploaded%20files/OFX%20files/OFX%202.2.pdf#page=225)
traz a mesma semântica.

Essas seções não estabelecem um desempate por posição física, data ou
maior identificador para instruções conflitantes. O tratamento de cadeias,
reenvios e falta de histórico abaixo é uma política conservadora do conversor.

## Como o leitor decide

1. Quando há uma das marcas de correção, o [resolvedor](../backend/app/application/parsers/ofx_corrections.py)
   delimita as contas de origem e os registros. O escopo considera o tipo de
   conta de origem, banco, agência, conta, tipo e chave quando presentes.
   Exige banco e conta em extratos bancários. Para cartão exige instituição
   identificável e conta. Aceita um contexto de instituição por arquivo.
   Não utiliza a conta de destino de uma transferência. Preserva zeros,
   maiúsculas e minúsculas e interpreta referências XML nos identificadores.
2. Cada instrução liga uma identidade anterior à próxima. O índice é local
   ao arquivo. Uma retransmissão com o mesmo escopo, identificador e conteúdo
   integral do bloco entra uma só vez. Linhas comuns nunca são deduplicadas
   por valor, data, texto ou semelhança. Um identificador repetido que
   participe de uma correção torna a associação ambígua.
3. Percorre as cadeias a partir dos originais, sem recursão. A → B → D
   conserva apenas D, mesmo se D vier primeiro. Se a última ação for exclusão,
   não resta movimento da cadeia. Uma referência externa, ciclo, bifurcação,
   identificador conflitante, ação inválida, instrução incompleta ou tentativa
   de corrigir uma exclusão impede a conversão inteira. O leitor não tenta
   localizar o alvo em outro arquivo.
4. O [leitor OFX](../backend/app/application/parsers/ofx.py) materializa
   as linhas ativas em ordem física, com os campos da versão vigente.
   A origem canônica registra a linha e a sequência do bloco no documento.
   A revisão preserva a linha de origem, a data e o número de documento quando
   disponível. A identidade bancária serve à resolução em memória. Não ocupa
   o campo de documento nem substitui o identificador sintético na saída.
   Se o [processamento](../backend/app/application/conversion_pipeline.py)
   interpretar uma substituição como metadado de saldo, a conversão é recusada
   antes de salvar a análise.
5. O conversor exporta o conjunto consolidado. A restauração recupera a
   versão bancária vigente. A prévia nunca recebe lançamentos bancários
   revogados como linhas apagadas que o usuário possa reativar. Não se emitem
   instruções contra identificadores que o destinatário talvez desconheça.

A recusa usa `InvalidFileContentError`. No Free, retorna HTTP 400 na
conversão síncrona. No PRO, o arquivo falha sem análise ou resultado e os
demais arquivos do lote podem concluir. As duas interfaces admitem a mensagem
pública da exceção. O texto orienta a conferir com o banco a presença do
original e da correção da mesma conta. O código de telemetria genérico
para conteúdo inválido ainda pode mencionar PDF.

## Reprodução e cobertura

- [Testes de leitura e reprodução HTTP](../backend/tests/test_ofx_corrections.py).
  A primeira execução teve 18 falhas, inclusive −1.990 e −1.980 centavos
  onde se esperavam −1.000 e zero. As rodadas adicionais antes das respectivas
  proteções expuseram inversão por tipo, campos duplicados malformados,
  concatenação de arquivos, equivalência XML e perda por histórico de saldo.
- Verificação adicional com `itertools.permutations` e os geradores desse
  mesmo módulo. Todas as 60 ordens distintas de A, B, B, D e uma tarifa
  independente conservaram −9,90 e +2,25. Nas 120 ordens de A, B, D, exclusão
  de D e tarifa, restou apenas −9,90. Nas 24 ordens de A, B, C e tarifa,
  as duas ações sobre A causaram recusa. Uma cadeia de 2.500 substituições
  em ordem inversa, com valor igual ao número da versão, terminou com um
  único lançamento de 2.500,00.
- [Testes HTTP Free e PRO](../backend/tests/test_ofx_corrections_http.py).
  No cenário misto, o crédito de 45,00 e a tarifa final de 10,00 produzem
  35,00. Editar para 12,00 e restaurar para 10,00 produz 33,00 e 35,00.
  O teste lê a planilha do relatório, CSV, XLSX e OFX, compara os identificadores
  após restauração e reimporta a saída. No PRO, o lote reúne resultado válido,
  recusa por original ausente e exclusão total. Não há dependência da Central.
- HTTP manual em loopback com análise temporária. `POST /convert`,
  `GET /report/{id}` e `GET /convert-report/{id}?format=ofx` retornaram 200
  nas três linhas da matriz. A referência ausente retornou 400 e o relatório
  inexistente, 404. A [rota desativada](../backend/tests/test_analyze_report_http_real_api.py)
  `POST /analyze` retornou o 405 esperado.
- O plano por impacto não associou `parsers/service.py` a um teste próprio.
  A seleção foi complementada com as jornadas HTTP, documentos, revisão e
  exportação. Foram 118 aprovações em nove módulos, sem casos ignorados.
  Os comparadores da árvore acima contra a base verificaram 90 documentos
  e 170 cenários de revisão com zero erros. Nenhum ajuste de referência,
  tolerância ou aprovação. Ruff e as verificações de texto UTF-8, mojibake
  e navegação passaram.
- Suíte local completa em 604,20 s, execução `20261217T220536Z-abf90d69`.
  Foram 6.135 aprovações, 247 casos ignorados (243 de PostgreSQL, três de
  navegador PRO e um de Tesseract), dois casos com falha esperada e três
  avisos de depreciação. Os 40 testes novos passaram. Os dois casos de falha
  esperada cobrem datas ISO e inferência de coluna no leitor de PDF.

Comandos a partir da raiz, usando o ambiente virtual do projeto.

```powershell
backend\venv\Scripts\python.exe scripts/test_backend.py --impacted --dry-run --explain
backend\venv\Scripts\python.exe scripts/test_backend.py --impacted backend/tests/test_ofx_parser.py backend/tests/test_ofx_writer.py backend/tests/test_transaction_document.py backend/tests/test_conversion_workspace_http_real_api.py backend/tests/test_passive_conversion.py backend/tests/test_review_balances.py
backend\venv\Scripts\python.exe scripts/test_backend.py
backend\venv\Scripts\python.exe -m ruff check backend
backend\venv\Scripts\python.exe scripts/lint_frontend_text.py
backend\venv\Scripts\python.exe scripts/lint_frontend_navigation.py
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref 1b4b988 --approvals docs/transaction-document-approvals.json
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref 1b4b988 --approvals docs/transaction-document-approvals.json
```

## Limites e reversão

- Só há resolução local das instruções de `STMTTRN`. O leitor convencional
  permanece em uso sem marcas de correção. Não há conformidade XML/SGML
  integral. Estruturas não reconhecidas, declarações especiais ou reenvios
  divergentes podem resultar em recusa conservadora.
- A exclusão total gera análise de zero movimentos e OFX sem `STMTTRN`.
  A releitura desse OFX vazio continua sujeita à recusa existente para
  arquivos convencionais sem lançamentos. Não se fabrica um movimento de
  valor zero nem se presume um período ou saldo.
- O isolamento trata as referências bancárias. A organização e a exportação
  geral de várias contas permanecem como antes. Não há histórico global de
  identidades, trilha persistente de todas as versões bancárias nem aplicação
  retroativa a análises já salvas ou a sistemas de destino.
- Sem migração ou alteração do algoritmo de FITID. Reverter o commit de
  implementação restaura o comportamento anterior para novas leituras,
  inclusive o risco de duplicação. Nesse caso, suspender o uso de arquivos
  com correções até a reaplicação da proteção.
