# Extrato mensal Bradesco por período

A leitura nativa distingue o intervalo solicitado da emissão. O objetivo é entregar os movimentos efetivados do intervalo declarado, com os mesmos critérios no Free e no PRO. A seleção ocorre antes da captura de conservação. Confirmação de datas adicionais, exportação de anexos e classificação de outras famílias ficam fora deste contrato.

Na coluna de histórico, uma linha separada entre dois lançamentos pode indicar o documento do anterior ou do seguinte. O leitor compara o número completo após a marca DOC com as duas referências da grade, preservando zeros iniciais. A margem não decide esse vínculo. Números soltos e fragmentos de outros identificadores não têm essa autoridade. Sem marca documental, continuam valendo os critérios visuais. Referências incompatíveis, fronteira impressa contraditória ou linhas que exigiriam inverter a ordem impedem a separação automática.

Os [testes de associação](../backend/tests/test_bradesco_history_ownership.py) comparam os dois históricos, as referências e os identificadores exportados. A conferência de saldo e a conservação posterior à leitura, sozinhas, não detectam uma troca de complementos.

|Requisito e motivação|Componente e aceitação observável|Prova sintética e limite|
|---|---|---|
|EP-01 Finalidade da consulta|Grade mensal reconhece intervalo e tabela adicional com identidade compatível|MS-01/02, título isolado não basta|
|EP-02 Objetos separados|Geometria recompõe algarismos, separadores e sinal pela linha impressa|MS-08, sem juntar colunas ou completar dígitos|
|EP-03 Vínculos indivisíveis|Faixas de histórico usam referências, recuo, linha de base e estrutura visual|MS-09/16, empate sem prova suspende a leitura|
|EP-04 Continuação de página|Leitor procura fechamento e transição documentada até o fim|MS-04/11, palavra no histórico não delimita|
|EP-05 Independência de datas|Abertura não fornece dia de lançamento e emissão não determina janela|MS-01/03/05, data inicial necessária no principal|
|EP-06 Destino de cada fluxo|Confrontar linhas monetárias com lançamentos e posições|MS-10, líquido sozinho não prova cobertura|
|EP-07 Fechamento próprio|Conferir brutos e posições do período selecionado|MS-06, controle divergente impede qualificação plena|
|EP-08 Autoridade da moeda|Colunas monetárias concordantes comprovam a unidade local no OFX|MS-12/14, sem inferir por banco ou por anexo|
|EP-09 Disponibilidade|Excluir tabela independente mesmo sem dia inicial confirmado|MS-03/07, sem atribuir data por aproximação|
|EP-10 Risco de corte|Verificar fluxos posteriores a cada total e manter continuações|MS-10/15, rejeitar fronteira insegura|
|EP-11 Perda após seleção|Conservação mantém sequência, multiplicidade e atributos até a publicação|test_movement_conservation, não comprova a leitura física|
|EP-12 Operação sobre a linha correta|Revisão alinha IDs de prévia e relatório inclusive na restauração|test_review_identity, FITID não é ID de edição|
|EP-13 Coerência na entrega|Reabrir e comparar prévia, relatório, OFX, CSV e XLSX|MS-13/14, planilhas usam a normalização contratual|
|EP-14 Compreensão do escopo|Free e PRO distinguem período exportado de lançamentos adicionais|MS-13, sem solicitar confirmação ou revisão por esse motivo|
|EP-15 Compatibilidade|Manter leitores sequenciais, outras famílias e proteção histórica|Comparadores de conversão e revisão, mudanças protegidas exigem decisão|
|EP-16 Variação de layout|Repetir o modelo em escalas, espaçamentos e ordens distintas|MS-08/09/16, somente grade nativa identificada|
|EP-17 Completude local|Aplicar as verificações do principal mesmo diante de anexo independente|MS-15, saldo ou total isolado não comprova completude|
|EP-18 Explicação da exclusão|Partes da análise registram motivo, papel e origem das linhas excluídas|MS-02/13, não transforma evidência em lançamento exportável|

As relações MS estão nos testes de períodos e históricos Bradesco. Os [contratos financeiros](financial-contracts.md) regem sinais, revisão, identificação e publicação. O fim civil do período é inclusivo na análise e exclusivo no OFX. A data técnica de geração não é a data observada de um saldo.

## Aceite H6

O responsável pelo produto autorizou exclusivamente as dez substituições de FITID em quatro OFXs sintéticos da grade mensal Bradesco. Em cada ocorrência, as colunas monetárias comprovam a unidade BRL. A inclusão de `CURDEF` fornece essa moeda ao algoritmo FITID V2 existente. O recálculo com e sem a unidade reproduz cada par de identificadores. Valores, sinais, datas, históricos, ordem, multiplicidade, contas e saldos permaneceram iguais em relação à base direta.

A autorização vale apenas para a árvore `042f058f1ad975b1b4b4ee76adaa6b64f7d3b3a8` de `backend/app`. O [manifesto](transaction-document-approvals.json) contém os quatro pares de artefatos exatos para a referência direta `c63d17d70c335837430108dc3c69fdba1eb3977c` e os quatro correspondentes para a referência congelada `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`. Os dois registros cobrem as mesmas ocorrências. As diferenças históricas já aprovadas conservam sua própria validação.

Um importador que identifica movimentos pela conta e pelo FITID pode duplicá-los ao receber novamente um intervalo convertido antes sem moeda. Confira os períodos já importados antes de repetir a operação.

## Aceite H6 da associação

Após a correção do vínculo de históricos, o responsável pelo produto autorizou separadamente a árvore `0f5f4b8d81b93450ecaec0878c7fbb1911ea8244` de `backend/app`. O aceite cobre exclusivamente os mesmos quatro OFXs sintéticos por referência e as mesmas dez substituições de FITID por inclusão de BRL descritas acima. Os artefatos coincidem integralmente com os da árvore anterior. O risco de duplicação na reimportação permanece.

Os dois novos registros no [manifesto](transaction-document-approvals.json) distinguem a referência direta `c63d17d70c335837430108dc3c69fdba1eb3977c` da congelada `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`. As 115 diferenças herdadas continuam sujeitas às validações anteriores.
