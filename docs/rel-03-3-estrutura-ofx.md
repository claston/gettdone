# REL-03.3 — Respostas OFX SGML 1.0.2

Base de integração em 18/12/2026 em `2bd9ec7` ([#728](https://github.com/claston/gettdone/pull/728)), sucessora de `85c447b` ([#727](https://github.com/claston/gettdone/pull/727)). A árvore completa de `2bd9ec7` é idêntica à de `7c2e8c7`, usada nos ensaios iniciais. Escopo F2. Apenas entradas sintéticas, arquivos locais e servidores de teste em loopback.

## Contrato de saída

Fonte primária consultada no [pacote 1.0.2 da FDX](https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip), SHA-256 `e8de7cfbdf5d801ccd9ece4b3eeeb7e7620b6a16c16202fff5206ab54608a5f2`. A DTD fixa ordem e cardinalidade. O texto de Ofexfin1.doc e Ofexfin4.doc define os valores. A notação abaixo mostra o subconjunto usado pelo conversor. `?` indica zero ou um e `+` indica uma ou mais ocorrências.

| Fonte | Sequência e decisão |
| --- | --- |
| OFXMAIN.DTD 188–202, OFXSIGN.DTD 14 e 41–43, §2.5.1 | `OFX → SIGNONMSGSRSV1, BANKMSGSRSV1?, CREDITCARDMSGSRSV1?`. Um único `SONRS → STATUS, DTSERVER, LANGUAGE, FI?`. Antes faltava o signon ou havia só FI. |
| OFXMAIN.DTD 224, §§2.5 e 3.1.4 | `STATUS → CODE, SEVERITY, MESSAGE?`. Sucesso técnico da geração em cada nível com `0` e `INFO`. Não atesta autenticação, conciliação ou completude financeira. Os avisos de revisão continuam independentes. |
| §§3.2.8 e 3.2.10, OFXSIGN.DTD 35 | `DTSERVER` registra em UTC o instante da geração, com segundos e `[0:GMT]`. `POR` identifica o idioma das mensagens. A instituição vem somente do documento. `FI → ORG, FID?` não identifica o conversor. |
| OFXBANK.DTD 121–124, 131, 139, OFXMAIN.DTD 104, §§3.2.3 e 11.4.1–2 | Um conjunto bancário contém `STMTTRNRS+`, o de cartões contém `CCSTMTTRNRS+`. Antes o conteúdo vinha direto. Agora cada resposta traz `TRNUID, STATUS` antes de `STMTRS` ou `CCSTMTRS`. O conteúdo é opcional na gramática para acomodar erros e está presente em todo extrato gerado. Não há cookie a ecoar. |
| OFXBANK.DTD 270, 273, 397, 403, 409, OFXMAIN.DTD 304–309, §§11.3–11.4 | `CURDEF`, conta do tipo correspondente, `BANKTRANLIST?`, `LEDGERBAL`, `AVAILBAL?`, `MKTGINFO?`. Banco usa `BANKID, BRANCHID?, ACCTID, ACCTTYPE, ACCTKEY?` e cartão usa `ACCTID, ACCTKEY?`. Lista exige os dois limites mesmo sem movimentos. Cada saldo tem valor e data próprios. F2 mantém as lacunas descritas abaixo. |

**Resposta avulsa.** O upload HTTP não contém uma solicitação de extrato OFX com identificador a devolver. Aplicamos o caso de operação originada pelo servidor do §3.2.3, com `TRNUID=0` em cada resposta, inclusive multiconta. Esse marcador pode se repetir. Nenhum UUID, identificador bancário ou FITID é usado para correlacionar uma solicitação inexistente. A [V2](rel-02-6-5-1-identidade.md) continua identificando cada ocorrência financeira.

**Implementação.** O [escritor](../backend/app/application/ofx_writer.py) monta uma resposta por bloco e um documento por exportação. O [exportador multiconta](../backend/app/application/statement_account_export.py) calcula as ocorrências no escopo original antes de agrupar. Deixou de recortar arquivos completos por texto e de reunir apenas vizinhos. Na entrada adicional cartão 1, banco A, cartão 2, banco B, a saída é A, B, 1, 2. Essa é a única permutação necessária entre tipos. Os quatro conteúdos financeiros foram comparados byte a byte por tipo e posição. Nenhuma fusão de períodos, saldos ou repetições.

O serviço de artefatos encaminha o relógio injetado pelo armazenamento. A primitiva também funciona sem injeção. Free, API, worker PRO, republicação, conta única, multiconta e relatórios especializados elegíveis usam a mesma montagem. Um download passivo pode entregar um arquivo antigo. Sem migração, reprocessamento, interface nova ou alteração no leitor, na revisão, nos centavos ou nos demais formatos. Para reverter, restaurar a versão anterior de API e worker em conjunto. Arquivos armazenados e importações feitas pelo cliente permanecem como estavam.

## Matriz independente

A [matriz por caso](rel-03-3-matriz.csv) repete a REL-03.1 com a precisão da REL-03.2 em ambos os lados. Dos 50 casos originais, 46 emitiram OFX, 45 pelo serviço e o caso 18w pela primitiva. As recusas 22 (−2,675), 27 (90071992547409,93) e 33 (−0,004) são F1. O caso 35 contém dois TRNAMT conflitantes (F8). Nenhum dos quatro entra como arquivo validado. Os ensaios auxiliares 26 e 32 já estavam fora dos 50. As duas últimas linhas do CSV são provas adicionais fora do denominador.

| Critério sobre 46 saídas | Base | F2 | Diagnóstico |
| --- | ---: | ---: | --- |
| OpenSP 1.5.2, DTD 102 oficial | 0 | 25 | Eliminados os erros de signon e dos envoltórios de resposta. O corpo SGML não valida cabeçalho, limites de texto ou veracidade dos dados. |
| ofxtools 1.2.0, `OFXTree.convert()` | 0 | 25 | Sumiram 23 primeiras falhas de TRNUID bancário, uma de cartão e uma de STATUS em SONRS. A árvore isolada não basta. O modelo pode parar no primeiro erro. |
| ofxparse 0.21, `fail_fast=True` | 43 | 44 | O caso 25 passou com o status. 16f e 16g ainda falham ao decodificar. O leitor tolera campos ausentes e pode distorcer texto. |
| libofx 0.10.9, sem `LibOFX ERROR` | 0 | 24 | Recuperou 122 pares de valor e FITID em ambas as versões. Usa a DTD 1.6 própria, emite avisos em datas curtas e acusa CURRATE/CURSYM sem suporte até em 15 e 41. |

| Resultado após F2 | Casos originais |
| --- | --- |
| DTD e modelo passam | 08, 12, 13, 14, 15, 16, 16b, 19, 23, 24, 25, 28, 29, 30, 31, 34, 36, 38, 39, 40, 41, 42, 43, 44 |
| Só a DTD passa | 17, MEMO acima de 255 no modelo (F7). NAME acima de 32 também gera aviso. |
| Só o modelo passa | 37, OpenSP sem catálogo não encontra a declaração de `amp` na DTD local. O escape é exigido pelo §2.3.2. Limitação do ensaio de texto, sem substituir a entidade ou editar a DTD. |
| Ambos recusam | 01, 02, 03, 04, 04m, 05, 06, 07, 09, 10, 10d, 11, 15b, 16e, 16f, 16g, 18, 18w, 20, 21 |

**Pendências sobrepostas.** F3 mantém a divergência UTF-8/1252, com caracteres rejeitados em 16e–g e texto distorcido em 16e. F4 inclui 18 arquivos sem moeda, 19 sem limites, 15b sem taxa e a cobertura de 31. F5 inclui 03, 04, 18, 18w e 21 sem saldo contábil. F6 inclui a conta incompleta de 18, os substitutos históricos, o identificador longo de 34 e as duas estruturas descritas abaixo. F7 inclui limites e perda de distinções entre referências e históricos. Não somar as categorias. A aprovação pela DTD não resolve essas pendências.

**Controles.** O controle independente 102 passou nos quatro critérios. Sem os dois STATUS, OpenSP, ofxtools e ofxparse recusaram o controle e libofx registrou erros apesar de recuperar a linha. O caso misto adicional passou de reprovação para aprovação na DTD, no modelo e no ofxparse. libofx acusou os campos de câmbio.

O OpenSP aceitou os dois originais e recusou 13 mutações separadas. Foram seis omissões no signon (conjunto, STATUS, CODE, SEVERITY, DTSERVER e LANGUAGE), quatro nos envoltórios (TRNUID ou STATUS de banco ou cartão), inversão de CODE e SEVERITY, inversão dos conjuntos e repetição do conjunto bancário.

**Prova de entrega.** Caso adicional elegível em BRL, banco 033, agência 01, conta 000123 CHECKING, janela 01/11 a 01/12/2026 exclusiva no fim, tarifa de −9,90 em 03/11, contábil 90,10 em 30/11 e disponível zero em 29/11. Antes falhavam DTD, modelo e libofx. Depois os quatro aceitaram a saída do serviço e os downloads HTTP sem reparos. Com o relógio em 18/12/2026 12h08min07s UTC, os arquivos Free, PRO e Free reimportado tiveram 1.286 bytes idênticos no Windows e SHA-256 `adaafa81efa1393521cd309f958d4e65a6302e8facd3142f0029d36f5b240b03`. FITID `38a74bcbf083e232932e2d23a64a4f0b`. O POST /convert e os GETs de relatório e OFX devolveram 200. A fração de centavo devolveu 400. POST /analyze devolve 405 nesta base. A prova é restrita ao conteúdo testado, sem homologação comercial.

## F6 — Identificação nativa originalmente inválida

**Decisão de produto de 18/12/2026.** Até a definição de F6, preservar os atributos de identidade já presentes nas entradas nativas aceitas pelo leitor. Não completar ORG, inferir instituição ou transferir campos entre agregados. **As saídas que conservam esses defeitos continuam não conformes à DTD 1.0.2.** A decisão cobre a preservação da origem e não autoriza as diferenças históricas de F2.

- `OFXSIGN.DTD` 35 permite omitir FI. Se presente, FI exige ORG seguido de FID opcional. Preserva-se o FID recebido mesmo se faltar ORG. Um FID isolado não identifica por si só uma organização comprovada.
- `OFXMAIN.DTD` 309 admite apenas ACCTID e ACCTKEY opcional em CCACCTFROM. BANKID, BRANCHID e ACCTTYPE pertencem à conta bancária. Se a origem indevidamente os trouxer no cartão, conservam-se os valores recebidos. F6 deve resolver essa incompatibilidade e o FI incompleto sem confundir contas ou renumerar movimentos inadvertidamente.

**Impacto financeiro.** O [escopo da V2](../backend/app/application/ofx_identity.py) contém, na ordem, tipo do agregado, BANKID, BRANCHID, ACCTID, ACCTTYPE, ACCTKEY, FID, ORG e CURDEF. Ausência é representada por `null`. A chave inclui também a versão, o dia civil, o valor assinado publicado, o histórico normalizado e o número da ocorrência. O FITID original é evidência separada. TRNUID e DTSERVER ficam fora da chave. Retirar um atributo pode mudar todos os FITIDs do escopo na reimportação e unir classes de repetição antes distintas.

**Contagem.** Nenhuma das 46 saídas da matriz original apresentou essas duas estruturas, antes ou depois. As quatro recusas não geraram arquivo. Essa contagem não abrange outros problemas de F6. Nos [dez cenários adicionais](../backend/tests/test_ofx_response.py), cinco entradas já tinham defeito. São as duas contraprovas iniciais e três variações de cartão. Os demais cinco são controles válidos. Cada linha inválida abaixo conserva seu FITID nas duas exportações. A última coluna mostra o controle sem os atributos indevidos, em uma entrada sintética separada.

| Origem não conforme | Casos | Prefixo preservado | Prefixo sem o atributo ou conjunto |
| --- | ---: | --- | --- |
| FI com FID e sem ORG | 1 | `b7814c9d` | `1e5ea7a6` |
| Cartão com BANKID | 1 | `8df83489` | `bc0bef0e` |
| Cartão com BRANCHID | 1 | `9bbafa0b` | `bc0bef0e` |
| Cartão com ACCTTYPE | 1 | `c7fca1d9` | `bc0bef0e` |
| Cartão com os três campos | 1 | `4570cf44` | `bc0bef0e` |

**Validação.** OpenSP verificou separadamente a entrada, a exportação e a reexportação de cada caso. As cinco entradas válidas passaram nas três etapas (15/15). São bancos sem FI, com ORG ou com ORG e FID, e cartões sem FI ou com ORG e FID. Nenhuma adquiriu os defeitos. Os cinco casos inválidos foram recusados nas três etapas (15/15 recusas) pelos respectivos campos. Os testes conferem ordem, conteúdo e ausência de campos extras, valores e os 32 caracteres de cada FITID calculado independentemente. Com o relógio fixo, as duas saídas de cada caso foram idênticas em bytes. Evidências locais em `tmp/rel033/f6`.

## Diferenças históricas e integridade

| Comparação com 7c2e8c7 | Arquivos alterados | SONRS | TRNUID | STATUS | Movimentos e FITIDs | LEDGERBAL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PDF | 60 de 90 | 60 | 62 | 122 | 289 | 57 |
| Revisão local e S3 simulado | 166 de 170 | 166 | 198 | 364 | 414 | 80 |

Exemplo do PDF vazio, antes e depois, com a indentação abreviada. O relógio dos PDFs é o de 01/01/2026 UTC. O de revisão parte de 02/11/2026 às 12h UTC e avança por comando.

```diff
 <OFX>
+  <SIGNONMSGSRSV1>
+    <SONRS>
+      <STATUS>
+        <CODE>0
+        <SEVERITY>INFO
+      </STATUS>
+      <DTSERVER>20260101000000[0:GMT]
+      <LANGUAGE>POR
+    </SONRS>
+  </SIGNONMSGSRSV1>
   <BANKMSGSRSV1>
     <STMTTRNRS>
+      <TRNUID>0
+      <STATUS>
+        <CODE>0
+        <SEVERITY>INFO
+      </STATUS>
       <STMTRS>
```

A auditoria reconstruiu a saída esperada por inserção exclusiva dessas linhas na base e exigiu igualdade integral, inclusive nos sete vazios. O histórico comparado só mudou em `$.artifacts.converted.ofx`. Contra a referência congelada `26d1b7b2`, há 43 diferenças anteriores herdáveis e os mesmos 60 OFXs, incluindo o vazio e as alterações de DTASOF e FITID já presentes na base. Não contar novamente. Mutações individuais em TRNUID, STATUS, DTSERVER, TRNAMT, FITID, DTPOSTED, ACCTID e NAME dispararam o comparador. Nenhum ajuste de tolerância, referência congelada, normalizador ou TIA.

| Conjunto | SHA-256 das diferenças exatas sem metadados de aprovação |
| --- | --- |
| PDF | `163b771c87e596d0fa25cb55ea3aad41b8031ea988b2abb0385c250d5276f951` |
| Revisão | `cf462c4e0bd5e1eb38cfb362147ea611c344fdf09a4e1fd1f760650fb7e93f2e` |
| PDF congelado | `d4cac0e00ff5e046af50e07d2b42aeadb685d93a8329b73e1944a231025d9072` |

JSON compacto em UTF-8 com `ensure_ascii=False`, ordem do comparador. Os hashes identificam escopo e não concedem aprovação.

Na matriz de 46 saídas, a mesma conferência integral incluiu os bytes de FI já existentes no caso 25. Zero mudanças financeiras nos 122 movimentos, incluindo sinais, centavos, referências, datas, ordem, repetições, contas, saldos e FITIDs. Os nove vetores independentes, três processos e três reimportações de cada um de 20 casos repetiram integralmente o resultado da REL-03.1. Nenhuma renumeração. Em 16e e 16f a normalização anterior de NAME e MEMO na reentrada continua observável.

## Validação antes do aceite

- Os nove primeiros testes de resposta falharam na base. Os dez testes de F2 incluem cartão nativo sem dica de tipo. Os dez de caracterização de F6 cobrem entradas válidas e inválidas.
- A primeira execução de H2 com um processo e seleção sem filtros em 1.018,76 s registrou 6.304 aprovações, 247 ignorados (243 PostgreSQL, três builds do PRO e um Tesseract), duas falhas esperadas do corpus PDF e duas falhas. O teste do worker comparou gerações em segundos distintos no byte 286 de DTSERVER. A expectativa exata de três arquivos em `test_free_converter_guard.py` ainda exigia a estrutura antiga.
- Após controlar o relógio do teste do worker, o TIA ampliado de 22 módulos passou com 380 aprovações e 24 ignorados de PostgreSQL. Essa reexecução é parcial. Os testes explícitos abrangem os exportadores por conta e de relatórios especializados e o auxiliar de leitura sem correspondência automática. Os documentos também ficaram fora da seleção automática.
- PRO com Node 22, 520 testes em 73 arquivos. ESLint, TypeScript, Ruff e verificação de texto UTF-8 passaram. Duas execuções dos comparadores produziram as mesmas diferenças e falharam por falta de aceite. O TIA ampliado com os casos de F6 passou com 390 aprovações e 24 ignorados em 117,77 s.

## Aceite F2

Em 18/12/2026, o responsável pelo produto autorizou exclusivamente os três conjuntos identificados pelos SHA-256 acima e a atualização das três expectativas exatas no [teste histórico](../backend/tests/test_free_converter_guard.py). Antes do registro, a auditoria confirmou os mesmos conjuntos contra `7c2e8c7` (#728) e `85c447b` (main). Em 226 saídas alteradas, houve 226 SONRS, 260 TRNUID e 486 STATUS, sendo 226 de geração e 260 das respostas bancárias. As 60 comparações congeladas e as três expectativas não representam saídas adicionais.

Os 260 blocos STMTRS permaneceram idênticos. Os 703 movimentos conservaram FITIDs, ordem, repetições, valores, sinais, datas, descrições e referências. Os 137 LEDGERBAL, as contas, as moedas e as ausências de dados permaneceram iguais. Não houve outra mudança financeira. Os sete arquivos sem movimentos continuaram vazios.

O [manifesto](transaction-document-approvals.json) conserva os 14 registros anteriores e acrescenta três para a árvore `backend/app` identificada por `8c0f0caf59481abbfb979083daef1c2f43d42f37`. Após a integração da #728, os comparadores recusaram as 60 e 166 diferenças diretas com os vínculos anteriores. A conferência contra a nova base reproduziu os três SHA-256 acima e os 260 blocos financeiros idênticos. Só os dois campos `reference_commit` de PDF e revisão passaram de `85c447b` para `2bd9ec7974acd8a3f46bb19fa72cf83325e66f03`. O terceiro registro permanece vinculado a `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`. Se a base mudar novamente, repetir a comparação antes da integração. Nenhuma mudança em baselines congeladas, comparadores, tolerâncias ou harness.

A releitura confirmou os 17 registros e as três listas exatas contra ambas as bases. Com o manifesto ativo, o controle aprovado passou e todas as oito mutações de um caractere foram recusadas. O teste das três expectativas e os testes de exportação por conta passaram nos 35 casos.

**Resultado local após o aceite.** A suíte completa de H2 com um processo terminou em 578,56 s com 6.316 aprovações, 247 ignorados pelas dependências locais indicadas acima, duas falhas esperadas do corpus PDF e três avisos de depreciação. Os comparadores retornaram zero erros. Dos 90 casos de PDF, 60 tiveram aceite direto. Contra a referência congelada foram 60 aceites diretos e 43 diferenças herdadas. Dos 170 casos de revisão, 166 tiveram aceite direto. A conferência de codificação cobriu os 20 arquivos alterados.

## Reprodução local

1. Na worktree isolada, use o Python do venv do projeto. Execute `scripts/test_backend.py --workers 1 --impacted --base 2bd9ec7 --dry-run --explain`, depois a seleção com os testes de CF-01, CF-02 e CF-06 a CF-11 e a suíte sem filtros. Os [testes de resposta](../backend/tests/test_ofx_response.py) leem a árvore SGML por conta e os [testes HTTP](../backend/tests/test_ofx_accounts.py) conferem os downloads em Free e PRO.
2. Execute `scripts/check_pdf_compatibility.py --base-ref 2bd9ec7` e `scripts/check_review_compatibility.py --base-ref 2bd9ec7` em diretórios novos para obter as diferenças brutas. Compare os campos `strict`, `frozen` e `differences`. Para verificar o aceite da CI, repita os dois comandos acrescentando `--approvals docs/transaction-document-approvals.json`. Os comparadores exigem a árvore da aplicação em commit.
3. Para o laboratório privado, siga `tmp/rel031/REPRODUZIR.md` do checkout original. Copie os scripts para diretórios separados, aponte os imports ao backend de cada revisão e mantenha os mesmos controles e leitores. As cópias locais, saídas, logs por caso e auditoria ficam em `tmp/rel033` da worktree. O laboratório não altera dependências da aplicação nem redistribui o pacote oficial.
4. OpenSP recebe somente os bytes a partir de `<OFX>` com as sete inclusões oficiais resolvidas localmente e catálogo vazio. Execute `onsgmls -s check/local.dtd check/08.sgm` e `ofxdump out/08.ofx`. Confira o código do primeiro e os diagnósticos e pares do segundo. ofxparse e ofxtools recebem os arquivos completos. O ensaio de reimportação compara os campos por ocorrência.
