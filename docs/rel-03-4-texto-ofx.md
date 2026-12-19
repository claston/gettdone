# REL-03.4 — Texto financeiro no OFX 1.0.2

## Auditoria das diferenças

A referência é `30af5f62ebdf7471e471b22f4eea7cf65ffa1d90`, com #727, #728, #729 e #730. Todo o material é sintético. As bases abaixo se sobrepõem e os estados de revisão incluem repetições. As contagens de categorias também se sobrepõem.

| Conjunto | Resultado | Diferenças de identidade |
| --- | --- | --- |
| PDF, 90 cenários | 60 OFX, 289 movimentos. Mudaram 38 arquivos com 88 movimentos, dos quais 72 mudaram de representação. [Lista por ocorrência](rel-03-4-diferencas.csv). | Zero em 289 |
| Revisão local e S3 simulado, 170 estados | 166 OFX com 414 movimentos. Nenhuma diferença nos snapshots. | Zero em 414 |
| REL-03.1, 50 cenários | 46 OFX anteriores, 122 movimentos. 43 saídas agora, com 114 movimentos. 19 arquivos e 47 movimentos apresentaram diferença de bytes ou texto. [Matriz completa](rel-03-4-matriz.csv). | Uma diferença em 114 comparáveis, no caso 28 |
| Controles adicionais | `both` preservou LOJA, PARCELA, 001 e XZ09. Em `lines` recuperou-se PARCELA 2 depois de COMPRA. | Uma diferença em `lines`, fora dos 50 |

**PDF.** Somente `$.artifacts.converted.ofx` mudou. Em 37 arquivos e 68 movimentos, o MEMO recuperou grafia, acentos ou pontuação, como `LIBER DEPOSITO BLOQ` → `LIBER.DEPÓSITO BLOQ`. A normalização financeira é equivalente em todos. Em 15 arquivos e 23 movimentos há bytes não ASCII. Em 14 arquivos e 19 movimentos deixou de ser repetido um NAME acima de 32. O MEMO permanece integral, inclusive nos 128 caracteres de `free_long_multiline_transfer`. Nesse teste de caracterização saiu apenas a linha NAME excedente da expectativa construída em memória. Nenhuma diferença de referência bancária, data, moeda, sinal, valor, multiplicidade, saldo, escopo ou proveniência nos snapshots comparados.

**Listas exatas.** O comparador direto acusou 38 diferenças. O congelado encontrou 103, das quais 65 já reconhecidas pela base e 38 referentes aos mesmos arquivos desta atividade. Zero erros de autorização da base ao aplicar o manifesto existente. SHA-256 das listas JSON de diferenças sem marca de aceite, UTF-8, chaves ordenadas, sem espaços e sem escape ASCII obrigatório, na ordem do comparador.

| Referência | Quantidade | SHA-256 |
| --- | ---: | --- |
| `30af5f6` | 38 | `353492b80333dda59c7218854e2ec5be17050669f007c2a55d2d72e26762cd0a` |
| Congelada `26d1b7b2` | 38 | `fbba55da76b3b3d2a947aaa45854ec1e315e3f3284c5e8b09ca8b67769bb8b10` |

**Matriz REL-03.1.** Dos 43 comparáveis, 16 documentos e 44 movimentos têm bytes não ASCII, 19 e 45 têm mudanças de texto, 2 e 2 recuperam escapes antes ausentes (16 e 44). Nos casos 16e e 16f, o primeiro histórico já tinha o texto certo antes da serialização. O primeiro passou de leitura distorcida para `Ação & Café <PIX> €` e o segundo de erro para `ÁGUA`. Em 36, `CAFE` passou a `CAFÉ €`. Em 23, NAME passou de PARCELA 2 a LOJA, mantendo MEMO PARCELA 2 e REFNUM AB12 e recuperando CHECKNUM 00001. É o único arquivo comparável com referência alterada. Comparados os demais campos do corpo por posição, não houve outra alteração financeira. DTSERVER é técnico.

## Aceite F3 e F7

O responsável pelo produto autorizou em 18/12/2026 exclusivamente as duas listas identificadas pelos hashes acima e a remoção da linha NAME redundante de `free_long_multiline_transfer` da expectativa em memória. O [manifesto](transaction-document-approvals.json) associa cada lista à sua referência e à árvore exata de `backend/app`. Os 19 NAME removidos reproduziam integralmente o MEMO anterior. A grafia original recuperada no MEMO produz a mesma chave normalizada. O aceite não se estende a outros caminhos, diferenças futuras ou alterações de identidade. A referência congelada permanece intacta.

### Controles sintéticos de integração

O responsável pelo produto autorizou separadamente a expectativa textual de três controles. Nos Extratos A e B, as duas ocorrências de TARIFA BANCÁRIA e uma de CRÉDITO SERVIÇOS BETA por extrato conservam a grafia impressa em NAME e MEMO. No OCR simulado do Banrisul, PIX NOME HUBER SERVICOS FICTICIOS passa a `PIX NOME: HUBER SERVIÇOS FICTÍCIOS` no MEMO. A execução do mesmo worker com a base arquivada e a candidata confirmou os mesmos três FITIDs, datas e valores. O PIX de 01/04/2026 tem valor −20,00 e FITID `d5d8177bc6b6ca11f3feadaafcc98915`. Os testes exigem os bytes C1, C9, C7 e CD onde aplicáveis e continuam verificando o texto normalizado. Esses controles não geram entradas no manifesto.

## Aceite separado dos FITIDs sintéticos

Em autorização independente de 18/12/2026, o responsável pelo produto aceitou apenas as duas mudanças abaixo. Não são aprovações do comparador. O [teste dos históricos multilinha](../backend/tests/test_ofx_text.py) fixa os dois identificadores novos e acompanha três ciclos, além de separar linhas externas ao campo e repetições legítimas.

**FITID V2.** A fórmula não mudou. As duas recuperações têm texto delimitado pelo próprio MEMO dentro de STMTTRN. A segunda linha termina antes do fechamento desse mesmo lançamento. Cabeçalhos e rodapés fora do campo não são capturados. Texto livre mal posicionado pelo emissor dentro de um campo sem fechamento explícito não tem separador semântico inferível.

| Caso | Chave de histórico antes → depois | FITID anterior → novo |
| --- | --- | --- |
| 28 | LINHA 1 → LINHA 1 LINHA 2 | `f8dfb33173ac6c86a0d19b2138dd2b45` → `35791d179fdbc5c00a51ce0eaa0a2730` |
| lines | COMPRA → COMPRA PARCELA 2 | `7da02e9fa5e03da011b379e09c27b423` → `a3f696652a51936f843035cc6a61736c` |

Ambos têm um débito de 9,90 em 01/11/2026. A reimportação no sistema contábil pode duplicar uma ocorrência já importada com o ID anterior. Foram comparados os documentos completos, exceto o relógio de geração, em três ciclos pelo serviço. Permaneceram estáveis 42 arquivos, todos os 114 movimentos, e seis controles adicionais. O extrato 05 não tem registros e o leitor já não aceita essa reentrada. Os três documentos indisponíveis em OFX não entram no cálculo de identidade pós-exportação.

## Política de produto

Fonte primária consultada localmente no [pacote oficial OFX 1.0.2 da FDX](https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip), SHA-256 `e8de7cfbdf5d801ccd9ece4b3eeeb7e7620b6a16c16202fff5206ab54608a5f2`. Ofexfin1.doc §§2.1–2.3 e 3.2, Ofexfin2.doc §5.1, Ofexfin4.doc §11.4 e OFXBANK.DTD 505–509.

- SGML 102, ENCODING USASCII e CHARSET 1252. O §5.1 admite páginas de código sob USASCII. Gravação binária Windows-1252 estrita após NFC, sem BOM, linha vazia após o cabeçalho, CRLF uniforme por interoperabilidade e Content-Type `application/x-ofx` sem recodificação. CRLF é escolha de emissão. A V2 continua a usar JSON UTF-8.
- Na entrada, a declaração válida tem precedência. Sem declaração, tenta-se UTF-8 e depois Windows-1252. BOM e páginas declaradas são tratados explicitamente. Se UTF-8 antigo também for 1252 válido, o caminho de recuperação de arquivos do conversor exige que a leitura declarada contradiga a V2 e que a alternativa recomponha todas as ocorrências. Isto não autentica o emissor. Bytes ambíguos sem essa evidência conservam a leitura declarada.
- CHECKNUM A-12, REFNUM A-32, NAME A-32 alternativo a PAYEE, depois MEMO A-255. Cada campo é opcional e ocorre no máximo uma vez. Limites em caracteres de valor antes do escape. Letras, pontuação e símbolos representáveis são admitidos em dados SGML. Escapar uma vez apenas `&`, `<` e `>` na saída. Aspas não delimitam valores de elementos. A leitura decodifica referências completas após separar a estrutura.
- Manter os campos de origem separados. O histórico editável continua sendo MEMO, ou NAME quando falta MEMO. NAME distinto é complementar. Uma descrição isolada acima de 32 permanece inteira em MEMO. O texto de origem de PDF é associado pela identidade da linha, sem alterar a conciliação. Edições prevalecem. Quebras de linha e tabulações de formatação viram espaços apenas na projeção.
- Não truncar nem dividir arbitrariamente. Descrição com 260 caracteres no caso 17 gerou `6d668a5c…`. Cortar cinco geraria `9d6ea9c9…` e usar só os 228 restantes após divisão 32+228 geraria `c3be8ca2…`. Nem a DTD nem a estrutura dos campos permitem concluir que duas partes são um único histórico. O mesmo caso tem REFNUM de 40 caracteres. O caso 29 tem CHECKNUM de 13. Suspender só OFX para ambos. Um documento genérico longo pode manter a anotação existente se recuperável integralmente, sem promoção a REFNUM. Dois dos 60 PDFs usam esse mecanismo. Nos testes adicionais da Wise e do Sicredi, histórico e documento ultrapassam juntos a capacidade de NAME, mas cabem em MEMO. Sem NAME, só se recupera a anotação quando há um único separador, o histórico tem mais de 32 caracteres e o FITID corresponde à ocorrência exata. Uma anotação bancária com FITID alheio continua intacta. Com mais de uma separação possível e sem NAME, a exportação fica indisponível.
- O caso 16g contém 東京. Com referências numéricas o ofxtools devolveu a sequência literal, o ofxparse recuperou os ideogramas e o libofx os perdeu. UNICODE com corpo UTF-8 recuperou o texto nesses três leitores na sonda, mas falhou no OpenSP padrão. O §5.1 admite UNICODE sem garantir essa combinação específica de bytes em todos os importadores. A evolução exige outra avaliação de compatibilidade. Nenhum segundo perfil foi ativado.
- Os casos 16g, 17 e 29 preservam revisão e alternativas. Oito movimentos permanecem nesses documentos, sem OFX parcial. A falha de um campo nunca autoriza excluir só a linha. Nenhum dos 60 PDFs ou 166 estados de revisão ficou sem OFX pela política. Os casos 22, 27 e 33 continuam recusados por precisão e 35 por conflito de TRNAMT.

## Validação independente

| Critério | Base de 46 | Mesmos 43 antes | Mesmos 43 depois |
| --- | ---: | ---: | ---: |
| DTD 102 com OpenSP 1.5.2 | 25 | 23 | 20 |
| ofxtools 1.2.0, modelo completo | 25 | 24 | 24 |
| ofxparse 0.21 estrito | 44 | 42 | 43 |
| libofx 0.10.9 sem ERROR | 24 | 22 | 22 |

Os 20 aceitos pela DTD também passaram no modelo. A DTD local sem catálogo não declara as entidades que §2.3.2 manda emitir nos casos 16 e 44. O OpenSP padrão rejeita o byte 0x80 do euro em 16 e 36. O caso 37 já tinha erro de entidade. A DTD não verifica comprimentos e aceitou o controle CHECKNUM de 13, que o modelo recusou. Os erros financeiros restantes incluem moeda, taxa e período (F4), saldo (F5) e conta (F6).

O modelo devolveu os quatro campos esperados nos 24 arquivos convertidos. O ofxparse recuperou nomes, históricos e cheques, mas a propriedade REFNUM consultada não expôs AB12 e A&B em 23 e 37. O dump do libofx devolveu os quatro campos conforme emitidos nos 43, inclusive onde houve diagnóstico estrutural. Não equivale a homologação. A sonda com CRLF e tabulação juntou palavras nesse leitor. Um espaço explícito conservou a separação.

## Verificadores de PDF e revisão

O defeito de leitura se reproduziu ao abrir o byte C1 de ÁGUA como UTF-8. A alteração comum em [free_converter_guard.py](../scripts/free_converter_guard.py) recebe bytes e verifica a separação do cabeçalho ASCII, campos únicos, OFXHEADER 100, DATA OFXSGML, VERSION 102, USASCII e 1252. A candidata exige CRLF e decodificação Windows-1252 estrita. Só o processo de referência, com árvore de aplicação `8c0f0caf59481abbfb979083daef1c2f43d42f37` da REL-03.3, lê o corpo histórico em UTF-8 estrito. A referência congelada já é um snapshot textual. Não há nova tentativa com outra codificação.

Na amostra controlada, sequências típicas de UTF-8 inseridas em 1252 são tratadas como suspeitas. Essa verificação não se aplica a arquivos enviados por clientes. Certas sequências são válidas nas duas codificações e bytes ASCII isolados não permitem distinguir as duas. A comparação do texto esperado permanece necessária. Os [testes de mutação](../backend/tests/test_free_converter_guard.py) cobrem caracteres corrompidos, perda de acento, byte indefinido, cabeçalho contraditório, valor, sinal, data, FITID, exclusão, duplicação e inversão. A comparação financeira, as tolerâncias, H2 e TIA foram preservados.

## Reprodução local

Na raiz da worktree, use o Python do ambiente virtual do projeto. Execute os testes sequencialmente. A opção de aprovações exige a árvore de aplicação já versionada.

```powershell
python scripts/test_backend.py --impacted --dry-run --explain
python scripts/test_backend.py --impacted --workers 1 backend/tests/test_passive_conversion.py backend/tests/test_financial_document_events.py backend/tests/test_statement_review_parity.py backend/tests/test_statement_account_exports.py backend/tests/test_review_balances.py backend/tests/test_ledger_reference_date.py backend/tests/test_s3_analysis_storage.py backend/tests/test_financial_document_http_real_api.py backend/tests/test_nov09_remaining_rejections_http.py backend/tests/test_nov10_priority_recovery_http.py backend/tests/test_pdf_identifier_amount_http_real_api.py backend/tests/test_wise_statements_http_real_api.py
python scripts/test_backend.py --workers 1
python scripts/check_pdf_compatibility.py --base-ref 30af5f6 --approvals docs/transaction-document-approvals.json
python scripts/check_review_compatibility.py --base-ref 30af5f6 --approvals docs/transaction-document-approvals.json
```

A [matriz](rel-03-4-matriz.csv) reutiliza os casos sintéticos e as sondas locais descritas em `tmp/rel031/REPRODUZIR.md`. Gere os arquivos pelo serviço com a mesma entrada em ambas as revisões. Leia os bytes antes de interpretar os campos. Na candidata use 1252, inclusive no controle direto do escritor. Compare cada ocorrência por posição e inspecione também os campos do objeto de cada leitor e o dump do libofx. Nos ciclos, retire apenas o instante de geração da comparação. Os scripts experimentais e arquivos intermediários locais não integram o produto.

## Validação da entrega

- O [comparador de PDF](../scripts/check_pdf_compatibility.py) reproduziu as duas listas exatas contra a árvore `a943c0954cce1d8c74289929202fa9cc549264de`. Nenhum erro, nenhuma diferença geométrica de plataforma. O CSV de 72 ocorrências regenerado conferiu byte a byte com a auditoria. O [comparador de revisão](../scripts/check_review_compatibility.py) não registrou diferenças em 170 estados.
- Em loopback, POST /convert com CSV sintético, GET /report/{analysis_id} e GET /convert-report/{analysis_id} retornaram 200. O download trouxe `application/x-ofx` e byte C1 em ÁGUA. OFX inválido retornou 400. POST /analyze retornou 405, comportamento já testado na base. O controle com relógio fixo compara bytes do PDF exportado e reimportado, downloads repetidos, worker e ZIP. Uma edição incompatível impede o OFX individual e o lote. A correção o restabelece.
- CSV e XLSX não nativos mantêm a convenção anterior de histórico de conciliação para textos representáveis. A grafia extraída fica associada à linha para o OFX. Um histórico incompatível permanece disponível na revisão e nas exportações que o comportem. Em OFX nativo as colunas de origem adicionais preservam os campos simultâneos. O CSV usa a proteção existente contra fórmulas. O limite do XLSX e controles ilegais no XML da planilha impedem sua geração quando não for fiel.
- Os campos de metadados são opcionais. Análises antigas sem a grafia extraída não podem reconstruí-la por inferência. Artefatos históricos já publicados não são regravados. Não houve migração, uso de dados de clientes ou acesso à produção.
- A candidata final reproduziu os 43 arquivos da matriz e seis controles byte a byte, descontado apenas DTSERVER. A seleção de impacto complementada reuniu 38 módulos, com 569 testes aprovados e 34 pulados. Os contratos indiretos de armazenamento, planilhas, reimportação, documentos genéricos e HTTP foram verificados também na suíte sem filtros.
- Backend sequencial em 633,10 s, com 6.419 aprovados, 247 pulados e 2 falhas esperadas preexistentes nos cenários de data ISO em linha e inferência da coluna de débito. Dos pulados, 243 exigem PostgreSQL local isolado, três precisam de builds de navegador e um depende do Tesseract. Os dois diretórios temporários do runner foram removidos. Os vetores V2 foram reexecutados sem alterar seus valores.
- PRO com 521 testes aprovados em 74 arquivos, ESLint e TypeScript sem erros. As dependências locais vieram de instalação com o mesmo SHA-256 do arquivo de versões. Ruff, verificação de UTF-8 e navegação, teste de sessão administrativa e conferência de espaços do Git passaram.
