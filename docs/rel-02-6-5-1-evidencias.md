# REL-02.6.5.1 — Auditoria de compatibilidade

## Escopo

Base `f3bad439950d490b775afa1d1a1b5fb1cf0a5bda` da PR #726, árvore da aplicação `d6872202b4713fc6bccd91e2f19d61063dd52cd5`. A [decisão V2](rel-02-6-5-1-identidade.md) considera os casos A/B da [REL-02.6.1](rel-02-6-1-evidencias.md), a [consolidação de correções](rel-02-6-3-evidencias.md), o [isolamento por conta](rel-02-6-4-evidencias.md) e a [paridade de revisão](rel-02-6-4-1-evidencias.md). Não foi localizado relatório próprio da REL-02.6.2.

Somente documentos sintéticos, processos locais, HTTP em loopback e armazenamento local ou S3 simulado. A comparação de referência usa subprocessos sem variáveis de autenticação e de FITID. Um segundo ensaio usa valores fictícios. Não houve consulta a credenciais, produção ou documentos reais.

## Comparação direta com a #726

| Conjunto | Casos | OFXs alterados | FITIDs alterados | Entradas V2 distintas | Colisões V2 observadas |
|---|---:|---:|---:|---:|---:|
| PDF | 90 | 59 | 289/289 (100%) | 223 | 0 |
| Revisão | 170 | 160 | 414/414 (100%) | 20 | 0 |

Os cenários de revisão incluem estados sucessivos da mesma análise. As 703 ocorrências representam 239 entradas V2 distintas na união dos conjuntos. Na V1, o excesso de IDs repetidos dentro do mesmo arquivo foi 4 em PDF e 34 em revisão, incluindo contas diferentes. Reutilização entre contas não prova colisão criptográfica.

Nenhum dos 31 PDFs e 10 cenários restantes publicou FITID nas duas versões. Entre os PDFs houve 27 recusas esperadas (20 validações financeiras, uma ambiguidade de OCR, três conteúdos incompatíveis e três limites de tamanho ou páginas). Dos quatro sucessos, um extrato estava vazio, dois relatórios mantiveram saídas em planilha e um não tinha conta de destino. Na revisão, os mesmos estados se repetiram no armazenamento local e no S3 simulado, totalizando seis OFXs vazios e quatro relatórios sem OFX por ausência de conta de destino.

Seis PDFs contêm seis pares de linhas iguais nos atributos anteriores à ocorrência. As 12 linhas permaneceram na ordem original com IDs distintos dentro do arquivo. Não houve grupos assim nas capturas de revisão. Uma referência separada pode distinguir linhas para uma pessoa sem distinguir a classe sintética.

**Método** — Os comparadores H2 encontraram mudanças diretas exclusivamente em `$.artifacts.converted.ofx`. A auditoria posterior conferiu a igualdade integral dos textos ao substituir apenas o conteúdo das tags FITID por um marcador, a contagem de STMTTRN, a unicidade em cada saída e a ausência de interseção entre versões. Leitura independente de conta, moeda, DTPOSTED, TRNAMT e NAME, com contadores por classe, reproduziu os 703 hashes. Reutilizar o mesmo ID entre cenários exigiu a mesma entrada e ocorrência. Os demais campos das capturas ficaram iguais, inclusive movimentos, ordem, sinais, datas, históricos, controles, saldos, proveniência, CSV e planilhas. Não se alteraram verificadores ou tolerâncias.

**Referência congelada** — Sem as duas variáveis, a base coincide com as aprovações históricas. Das 103 diferenças da candidata, 44 podem ser herdadas integralmente. Restam 59 OFXs dos mesmos PDFs, 44 só com FITID e 15 com mudanças anteriores já presentes na #726 e a nova identidade. Não somar essas ocorrências novamente.

| Grupo | SHA-256 da lista de diferenças sem metadados de aprovação |
|---|---|
| PDF contra #726 | `c31ae9a64e3d7e0d420081cbcb19506e27211ad01c316a0c3eb6737ac55af150` |
| Revisão contra #726 | `a8d28387033f93d4d045d5579a082652791c8b7b3a18693c485e54ae2895f3bc` |
| PDF congelado, somente pendentes | `7de89cfcd9aec7191ae02f304cbe225379f976c6c670f43013221089e3ce885d` |

Hashes sobre JSON UTF-8 compacto, na ordem do comparador, com `ensure_ascii=False`. A auditoria não autoriza diferenças.

## Contraprovas e limites

- Antes da implementação, 6 falhas e 4 sucessos no recorte inicial. As falhas incluíam o uso de chave, o zero negativo, as referências de 13 e 33 caracteres e a caracterização congelada sob configuração fictícia.
- A falha anterior da suíte vem de dois OFXs, `free_catalog_inline_signed_values` e `free_long_multiline_transfer`. A chave fictícia muda os dois FITIDs de cada um na V1, além da diferença de saldo do extrato vazio que o teste já esperava. Todas as saídas V2 comparadas coincidiram entre ausência de variáveis e valores fictícios.
- Os vetores foram calculados com `node:crypto` sobre arrays transcritos à parte, inclusive a segunda ocorrência e o caso decimal acima da precisão inteira segura de um número binário de 64 bits em centavos. Os [testes de fronteiras](../backend/tests/test_application_import_boundaries.py) exercitam processos independentes.
- Na [matriz de identidade](../backend/tests/test_ofx_identity.py), o recorte de uma só tarifa equivale à primeira ocorrência. Inverter X e Y mantém a sequência de IDs e troca a associação bancária. A origem segue disponível. A edição de documento longo de uma tarifa em B mantém os seis IDs por três reimportações. Um MEMO bancário parecido sem a correspondência V2 permanece inteiro. Não se reconstrói retroativamente a origem de um arquivo V1.

## Validação antes do aceite

| Etapa | Resultado |
|---|---|
| TIA com `--impacted --dry-run --explain` e `--impacted` | 22 módulos. O exportador multiconta ficou sem correspondência automática. Foram incluídos explicitamente os testes de exportação por conta, paridade, controle de saldos, restauração, documentos e fronteiras. Após interrupção por memória, 359 passaram, 7 falharam, nenhum skip. |
| Expectativas em aberto | Quatro casos A/B de conversão passiva e dois de revisão de B esperam os seis IDs V1. A sétima falha é a comparação congelada do guard. |
| PRO | 516 testes em 73 arquivos passaram com Node 22.23.5 e dois processos do Vitest. O Node 21 local falhou na inicialização. |
| Suíte integral sem filtros | A primeira tentativa parou com MemoryError após 1.639 sucessos, 155 skips e 6 falhas. A segunda foi interrompida em 12% sem JUnit final. Nenhuma equivale a aprovação. |
| Contraprova dos módulos interrompidos | 60 testes passaram em conjunto em `test_document_source_columns`, `test_embedded_ocr_quality`, `test_ofx_identity`, `test_ofx_corrections_http` e `test_application_import_boundaries`. |
| Qualidade | Ruff passou em backend/app, backend/tests, runner e comparadores. Os comparadores reprovaram as diferenças de FITID ainda sem autorização. |

Os relatórios locais em `tmp/rel02651` incluem `tia-retry.log`, `recheck.log`, `pro-valid.log`, `full.log`, `full-serial.log` e os diretórios `pdf-clean` e `review-clean`. Para repetir a comparação bruta, execute na raiz, com o Python da venv e ambiente de teste sem as variáveis de segredo, os comandos abaixo. Use diretórios de saída novos. O comparador exige código da aplicação commitado para validar aprovações por árvore.

```powershell
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref f3bad43 --output-dir tmp/rel02651/pdf-recheck
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref f3bad43 --output-dir tmp/rel02651/review-recheck
```

<a id="aceite-v2"></a>
## Aceite V2

Em 18/12/2026, o responsável pelo produto aprovou explicitamente a quebra de compatibilidade V1 → V2 e autorizou registrar exclusivamente os três conjuntos identificados pelos hashes acima. O aceite cobre 289 FITIDs em 59 PDFs e 414 em 160 cenários de revisão contra a #726 e os mesmos 59 PDFs contra a referência congelada. As 11 entradas históricas do manifesto foram preservadas. A árvore de aplicação aprovada é `705334babdf70ee38b1acebdbeb4b05d640788a5`, do commit `9b5bc71`. O aceite não inclui alterações financeiras adicionais ou novas tolerâncias.

As 59 diferenças da #726 contra a referência congelada tinham justificativa exata. A [REL-02.5](rel-02-5-dtasof.md#aceite-das-diferencas) cobre 15 datas de saldo BB e a retirada do saldo sem data do extrato vazio. As [aprovações anteriores](pro-release-2026-12-13.md#compatibilidade-da-extração) cobrem 12 aberturas e 11 fechamentos impressos, além de 20 campos opcionais de rendimento nulos em quatro linhas e cinco representações. Os 15 OFXs do BB combinam agora a mudança histórica de DTASOF e os novos IDs. Os demais 44 registros históricos permanecem herdáveis.

Na simulação em memória, PDF, revisão e referência congelada rejeitaram 15 alterações indevidas cada. Foram modificados isoladamente FITID, dia, centavo, sinal, NAME, MEMO, conta, saldo, data de saldo, remoção, ordem, página de origem, descrição, valor e controle estruturado. Alterar somente a árvore ou a referência também invalidou os vínculos em cada grupo. O [manifesto](transaction-document-approvals.json) contém os arquivos completos, sem máscara de FITID.

No ensaio sintético com seis movimentos, os dois produtos e os dois modos de execução preservaram os seis IDs. A API republicou a edição neutra no histórico após troca da configuração fictícia do worker. Em seis processos novos, 36 de 36 IDs coincidiram. Ao excluir a primeira tarifa, a segunda herdou a ocorrência 1. Ao editar seu histórico para outra classe, a primeira mudou de ID e a segunda foi renumerada. Restaurar a sequência recuperou os seis IDs. Recortes sobrepostos mantiveram os três IDs da interseção quando ambas as tarifas estavam presentes. Um recorte de cada tarifa separadamente produziu o mesmo ID. Documentos em CHECKNUM de 12/13 e REFNUM de 32/33 caracteres mantiveram o texto e os IDs de duas linhas por três ciclos. A classificação como REFNUM não pode ser inferida do texto longo no MEMO.

Para reproduzir o aceite em ambiente de teste sem credenciais, use a referência da #726 e a aplicação commitada.

```powershell
backend\venv\Scripts\python.exe scripts/check_pdf_compatibility.py --base-ref f3bad43 --approvals docs/transaction-document-approvals.json --output-dir tmp/rel02651/pdf-approved
backend\venv\Scripts\python.exe scripts/check_review_compatibility.py --base-ref f3bad43 --approvals docs/transaction-document-approvals.json --output-dir tmp/rel02651/review-approved
```

## Verificação após o aceite

| Controle | Resultado local |
|---|---|
| Suíte completa, `scripts/test_backend.py --workers 1` | A execução sequencial terminou em 15min12s sem novo OOM, com 6.217 aprovações, 247 skips (243 PostgreSQL, três builds do PRO e um Tesseract), duas falhas esperadas do corpus sintético e zero falha inesperada. As duas interrupções locais anteriores não se repetiram. Não houve investigação adicional de memória nem mudança no harness. |
| Comparadores H2 com o manifesto | 90 PDFs e 170 cenários, nenhum erro. As 59 e 160 diferenças diretas tiveram correspondência exata. Na referência congelada, 44 herdadas e 59 aprovadas, nenhuma pendente. |
| TIA complementada, um processo | 371 testes passaram em 22 módulos, sem skips. Inclui cinco casos de caracterização de novas informações de conta, moeda ou histórico. |
| Conversão e reimportação | Seis IDs estáveis ao reconverter, renomear o PDF e variar rodapés sem alterar os lançamentos. HTTP local cobriu conversão, relatório, revisão, edição, restauração e resposta 400 a uma correção ambígua. A rota anterior `POST /analyze` retorna 405. |
| Free | Chromium em três páginas, desktop e celular. Conversão, restauração, avisos, downloads sucessivos, Excel e saldo zero passaram. |
| PRO | 517 testes em 73 arquivos, incluindo visibilidade do aviso e associação às ações de exportação. Teste de sessão administrativa passou. TypeScript sem erros. ESLint sem erros e com três avisos anteriores em `privacy-consent.js`. |
| Qualidade | Ruff, verificação de texto UTF-8 e navegação passaram. Harness, TIA, comparadores, referência congelada e tolerâncias preservados. |

O JUnit da execução `20261218T111051Z-09d2ab19` confirma os dois casos esperados, um de prefixo de data ISO e outro de inferência da coluna de débito. Os seis testes que falharam na primeira tentativa passaram no conjunto completo. A execução sequencial demonstra que a validação pôde ser concluída nesta máquina. Não mede a variação de consumo de memória da V2.

## Risco operacional

**Comprovado** — Os formatos V1 e V2 não se sobrepõem. Arquivos existentes e republicações podem coexistir. Nenhum dado persistente precisa ser migrado.

**Hipótese** — Um destino que verifique apenas a conta e o FITID pode aceitar novamente todo o período. A frequência e o tratamento por software contábil são desconhecidos. Em recortes com repetições, o destino também pode descartar um evento legítimo.

**Comunicação aprovada** — Free e PRO mostram um aviso junto à exportação OFX, inclusive em lotes do PRO com movimentos bancários. O aviso não exige confirmação e não altera as ações de download. A orientação não pressupõe que o usuário já importou o extrato.

> Já importou este período? Atualizamos a identificação dos lançamentos no OFX. Importar o mesmo período novamente pode gerar duplicidades no seu sistema contábil. Confira a conta e as datas antes de importar.

**Reversão** — Interromper republicações durante a troca, reverter API e worker em conjunto e comparar saídas sintéticas com a versão restaurada. Preservar artefatos emitidos. Voltar à V1 também pode renumerar movimentos já importados em V2 e reintroduz a dependência ambiental anterior. Não há cancelamento ou estorno automático.
