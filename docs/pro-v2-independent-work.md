# Trabalho documental independente — implementação local

01/12/2026. Continuação dos PRs #650/#651, autorizada pelo pedido de implementação. Referências: [contrato de incorporação](pro-v2-incorporation-assessment.md), [sequência](pro-v2-sequential-work.md), OFX-87/88/89. A, E.2 e E1-A continuam como referências. Esta entrega não registra aceite visual nem autoriza produção.

## Capacidades implementadas

- `/work`: documentos reais do escritório, busca, cliente, período conhecido/desconhecido, tipo, situação e ordenação. A contagem identifica os documentos carregados. Seleção de até 100 documentos entre lotes e empresas.
- `/work-review`: composição ampla do visualizador e grade existentes, cliente/arquivo atual, ordem escolhida, anterior/próximo, confirmar e próximo, adiar, resultados e volta à fila. A confirmação espera a gravação; falha ou conflito conserva o documento e a edição. Apoio usa a conferência documental existente, sem transformar associação em requisito financeiro.
- Retomada na mesma sessão do navegador: seleção, ordem, documento ativo, adiados, filtros, empresa/período, rolagem da fila e página do PDF. O backend revalida acesso e disponibilidade. Logout limpa o contexto; não se armazenam linhas financeiras ou credenciais nessa sessão.
- Resultados: download individual por formato suportado; original para apoio. Nenhum ZIP transversal é prometido. Prévia e confirmação de incorporação são ações separadas; deixar preparado ou apenas baixar continua possível.
- PostgreSQL: preparação/candidato/aceitação explícita, inventário legado, token de prévia, recibo e membros apontando para os UUIDs existentes. Conversão, edição, revisão e download de preparação não habilitam consultas financeiras.
- Prévia identifica versão, empresa, contas, moeda, datas dos lançamentos, saldos informados, líquido calculado, avisos, exclusões e cobertura não confirmada. Sobreposição conservadora na mesma conta bloqueia a aceitação, mantendo revisão/download. Datas/valores/descrições iguais não são deduplicados automaticamente.
- Confirmação atômica, idempotência por organização/operação, hash recalculado no servidor, contexto explícito de edição e coordenação com comandos financeiros/fiscais. Outra incorporação ou edição invalida a prévia. Reprocessar a mesma fonte cria candidato separado; não altera o incorporado.

## Persistência, compatibilidade e rollback

Migration `20261201_01` é aditiva. Cria `canonical_analysis_lifecycle`, `financial_preparation_capabilities`, prévias, operações e membros; acrescenta intenção imutável ao job. O backfill inventaria canônicos anteriores como `legacy_accepted`, preservando IDs, versões, flags e correções, sem inventar ator ou consentimento humano. Reexecução do DDL não promove preparações existentes.

A capacidade nasce desativada e só é ativada no schema sintético pelo script de preview. Flags antigas de exposição permanecem falsas em preparação, inclusive se um escritor anterior tentar ligá-las. A guarda consulta o ciclo persistido após desativação da capacidade, inclusive para um job PRO anterior adotado tardiamente; a intenção original do job não é reescrita. Leitores financeiro/fiscal não devem incluir essas fontes. Free não recebe a nova intenção pela ativação da organização.

Após uso da capacidade explícita, o downgrade desta revisão preserva tabelas, recibos e proteções. Antes de qualquer ativação/uso, remove somente o contrato novo para permitir o downgrade/re-upgrade vazio já exercitado pelo projeto. Desativar a criação não remove o acesso aos recibos. Não executar downgrade destrutivo de revisões anteriores com dados explícitos. A execução em produção exige implementação/validação dos pontos pendentes abaixo, ensaio com volume representativo, janela de compatibilidade e autorização separada.

Mantém-se o horizonte pago vigente mais 30 dias. A consulta financeira agora respeita a carência já autorizada; gravações/aceitações exigem plano ativo. A guarda do job impede cascata sobre fonte aceita ainda retida. O expurgo elimina membros e recibos ao término da retenção; prévias vencidas são removidas pelo cleaner canônico. Nenhuma política comercial, plano ou cota foi ampliada.

Verificações para um futuro ensaio de implantação, depois de resolver as pendências e obter autorização de rollout:

- Aplicar a cadeia Alembic em cópia descartável; comparar os UUIDs, versões, valores e flags do inventário anterior e confirmar que nenhuma capacidade foi ativada pela migration.
- Exigir zero preparações/candidatos com flags financeiras ligadas e zero aceitações explícitas sem recibo/membros correspondentes. Inventário `legacy_accepted` não exige recibo humano retroativo.
- Executar o binário anterior contra o schema expandido somente em dados legados; testar a barreira de versões mínimas com workers/eventos atrasados antes de ativar dados explícitos. Esse ensaio operacional ainda está pendente.
- Medir duração/locks do backfill, custo de prévia por organização e confirmação concorrente com volume representativo. Não há estimativa comprovada de downtime de produção nesta entrega.
- Após ativação autorizada, acompanhar conflitos CAS, retries, tempo de locks, fontes indisponíveis e backlog de expurgo, sem registrar conteúdo financeiro em logs. Simular carência, renovação antes do prazo e expurgo sem ressuscitar fontes eliminadas.
- Para rollback de código, manter uma versão compatível com dados explícitos e conservar o contrato aditivo. A desativação desta capacidade limita novas preparações; não é um bloqueio administrativo completo de todos os comandos já existentes. A barreira operacional completa permanece pendente.

## Ambiente local reproduzível

Pré-requisitos: venv do backend, dependências do PRO, Node compatível e PostgreSQL descartável em `127.0.0.1:55439/ofx69_test`, usuário local `ofxv2`. O script recusa banco fora desse destino de teste. Cada execução cria seu próprio schema e o remove no encerramento normal.

```powershell
backend/venv/Scripts/python.exe scripts/run_pro_work_preview.py
```

Em outro terminal, no diretório `pro`, usar Node >=20.9:

```powershell
$env:PRO_BUILD_DIRECTORY='.next-work'
$env:PRO_V2_PREVIEW_ENABLED='true'
$env:PRO_FINANCIAL_CENTER_ENABLED='true'
$env:NEXT_PUBLIC_API_URL='/'
$env:BACKEND_API_URL='http://127.0.0.1:8096'
npm run build -- --webpack
npm run start -- -H 127.0.0.1 -p 3196
```

Interface: `http://127.0.0.1:3196/work`. API: `http://127.0.0.1:8096`. Credenciais exclusivamente sintéticas: `preview@example.test` / `Preview-v2-local-2026!`. O manifesto local fica em `tmp/pro-work-preview/runtime/manifest.json`; não versionar esse arquivo.

São 20 documentos iniciais em três empresas: extratos, comprovantes, apoio, documentos sem identificação, divergências e fontes financeiras anteriores. Envios acrescentam documentos. API, PostgreSQL, parsers, revisão, artefatos e comandos são reais. Apenas transporte de upload e entrega da fila usam adaptadores locais; não há interceptação de respostas no navegador. O processamento local é síncrono no envio à fila e não simula latência/escala de infraestrutura de produção.

Encerrar a API criando `tmp/pro-work-preview/runtime/stop`; encerrar o processo frontend correspondente. Não parar outros previews ou o PostgreSQL compartilhado. O build `.next-work` é independente dos previews anteriores.

## Roteiro para avaliação do produto

1. Entrar em `/work` com as credenciais sintéticas acima. Usar **Enviar documentos** para selecionar vários CSVs, XLSX, OFX ou PDFs no conversor existente; depois voltar a **Trabalho**. Documentos enviados sem cliente/conta reconhecidos podem ser revisados e baixados; a atribuição segura de destino posterior está pendente e impede sua incorporação nesta fatia.
2. Para avaliar a incorporação ponta a ponta, selecionar os extratos sintéticos `avaliacao-04` e `avaliacao-05`, que pertencem a empresas/lotes distintos e já possuem destinos sintéticos. Abrir **Revisar seleção**.
3. Conferir o original, corrigir os dados e observar **Salvo**. O primeiro extrato contém uma divergência intencional: o original mostra 100,00 e a extração inicial mostra 125,00. Usar **Confirmar e próximo** após a conferência.
4. No seguinte, usar **Deixar para depois**; recarregar, voltar à fila e retomar a sequência. Conferir que filtro/ordem, seleção e documento ativo permanecem. Comprovantes e apoio também podem compor sequências e usam sua apresentação/conferência próprias.
5. Abrir **Resultados e downloads**, baixar o resultado revisado e verificar que isso não acrescenta movimentações ao Financeiro. Selecionar o primeiro resultado, preparar a prévia e conferir empresa, conta, versão, valores, avisos e exclusões.
6. Confirmar explicitamente, consultar o recibo e seguir **Consultar Financeiro**. A movimentação passa a participar das consultas; a origem continua acessível. Uma preparação ainda sem revisão, sem destino ou com sobreposição não pode ser confirmada.

O reinício do fixture restaura os 20 documentos iniciais. Os testes automatizados modificam somente esse conjunto sintético e podem acrescentar arquivos; não executar novamente a mesma jornada de incorporação sem recriar o fixture.

## Validação e evidências

```powershell
backend/venv/Scripts/python.exe scripts/smoke_pro_work.py
backend/venv/Scripts/python.exe scripts/smoke_pro_work_http.py
backend/venv/Scripts/python.exe scripts/smoke_pro_work_upload.py
```

Executar a jornada de navegador antes dos envios HTTP para partir do conjunto inicial. A primeira edita e revisa duas empresas/lotes, adia, recarrega, retorna/retoma, baixa, confirma a prévia e consulta o Financeiro. A contagem SQL não muda até a confirmação. A segunda envia dois CSVs pelo transporte local e pelo worker real, verifica preparação, CSV e `GET /report/{analysis_id}` e respostas negativas. Evidências brutas: `tmp/pro-work-preview/evidence/`.

`POST /analyze` já estava desativado (405), conforme os testes existentes; não foi reativado para satisfazer artificialmente o checklist antigo. A validação positiva usa o fluxo de conversão vigente; o relatório e as respostas negativas são exercitados por HTTP real.

Para reproduzir os testes PostgreSQL e a suíte completa neste banco local descartável:

```powershell
$taskDsn = 'postgresql://ofxv2@127.0.0.1:55439/ofx69_test'
foreach ($testVariable in @('CANONICAL_MOVEMENTS_TEST_DATABASE_URL',
  'ADMIN_METRICS_TEST_DATABASE_URL', 'BLACK_FRIDAY_TEST_DATABASE_URL',
  'AUTH_RATE_LIMIT_TEST_DATABASE_URL', 'PASSWORD_RESET_TEST_DATABASE_URL',
  'PURCHASE_TEST_DATABASE_URL', 'TEST_PRO_CONVERSION_PG_DSN')) {
  Set-Item -LiteralPath "Env:$testVariable" -Value $taskDsn
}
$env:PRO_ORGANIZATION_TEST_DATABASE_URL = 'postgresql://ofxv2@127.0.0.1:55439/ofx24_test'
backend/venv/Scripts/python.exe -m pytest backend/tests/test_financial_preparation.py backend/tests/test_financial_preparation_postgres.py backend/tests/test_conversion_pro_migration.py -q
./scripts/test-backend.ps1 --report-dir tmp/pro-work-preview/final-tests
```

No Codex Windows, esses comandos pytest/runner devem ser executados fora do sandbox de filesystem, conforme AGENTS.md. O runner escolhe os processos pela memória disponível e remove seu diretório temporário exclusivo. Os scripts de navegador acima usam o ambiente 3196/8096; os testes antigos que exigem outras variáveis/ambientes de navegador não são substituídos silenciosamente por eles. O caso OCR dependente de Tesseract não roda sem esse binário.

| Verificação | Evidência |
| --- | --- |
| Backend completo | **5958 passed, 7 skipped, 2 xfailed**, 1638,19 s (27 min 18 s), runner com um processo escolhido automaticamente. A execução anterior encontrou um erro de downgrade vazio; a correção passou nos 23 testes canônicos e nesta repetição completa. |
| Frontend completo | Validação final: 90 arquivos, **566 testes aprovados**, zero falhas; JSON em `tmp/pro-work-preview/frontend-final.json`. A CI identificou três expectativas antigas após a revisão das mensagens; foram atualizadas sem remover as verificações de conflito, preservação de edição e invalidação de cache. Os dez testes desses arquivos e a suíte completa passaram novamente. |
| Contrato novo e migration PRO | Consolidação final: **20 passed em 82,56 s** — cinco testes puros, 14 casos PostgreSQL do contrato e uma migration PRO anterior. Inclui concorrência, prévia obsoleta, isolamento, reprocessamento, rollback/re-upgrade, carência e expurgo. A guarda após adoção tardia/desativação foi reproduzida falhando antes da correção. XML: `tmp/pro-work-preview/final-contract-junit.xml`. |
| Regressão canônica | **23 passed**, 154,26 s; inclui downgrade/re-upgrade vazio e bloqueio de rollback inseguro. Recuperação de legado: **24 passed**, 143,60 s. Serviço canônico: **9 passed**. |
| Build | Build Next otimizado com TypeScript concluído; `/work` e `/work-review` presentes. |
| Lint | Ruff aprovado; ESLint sem erros, três avisos anteriores em `public/privacy-consent.js`. |
| Navegador/API/SQL | [Resultado completo](pro-v2-independent-work/results.json): quatro documentos selecionados em duas sequências; uma conferência de apoio preservada após reload. A movimentação aceita aparece na tabela financeira e seu original abre nessa consulta. Zero respostas simuladas e zero erros JavaScript. |
| Independência financeira | Snapshot SQL de IDs, versões, valores e descrições permanece igual durante edição/revisão/download. A confirmação acrescenta um movimento: 87 → 88 no fixture completo, incluindo a organização isolada usada para controle. |
| Avisos financeiros críticos | Resultado ainda não revisado bloqueia o botão de confirmação na prévia real; a seleção elegível mostra o aviso de cobertura não confirmada. Destino do recibo e abertura do original no Financeiro validados no navegador. |
| HTTP real | [Upload, worker, CSV, relatório Excel e respostas negativas](pro-v2-independent-work/http-results.json). `POST /analyze` preserva o 405 anterior. |
| Upload pela interface | [Dois arquivos enviados e convertidos](pro-v2-independent-work/upload-results.json), localizados pela busca da fila. PostgreSQL confirma ambos preparados e o Financeiro inalterado; zero respostas simuladas/erros JavaScript. |
| Encoding | UTF-8 verificado. As três ocorrências amplas de `Ã` são a palavra correta `DEMONSTRAÇÃO` em fontes anteriores; não são mojibake. |

A suíte backend final está registrada em `tmp/pro-work-preview/final-tests/20261201T165914Z-f7fd428f/` (JUnit e metadados do runner); [resumo versionado](pro-v2-independent-work/validation-summary.json). Os sete skips são cinco jornadas antigas de navegador com ambientes próprios, um caso dependente de Tesseract ausente e uma migration PRO com variável de conexão distinta. Essa migration foi executada e aprovada na consolidação separada de 20 casos. Os dois xfails são lacunas anteriores do corpus sintético (datas ISO e inferência de coluna débito/crédito), não declaradas resolvidas. A suíte completa inclui 18 casos do contrato; a regressão adicional de adoção tardia está na consolidação final de 20 casos.

Capturas do ambiente com escrita:

![Fila Trabalho](pro-v2-independent-work/work-queue.png)
![Envio de vários documentos](pro-v2-independent-work/work-upload.png)
![Arquivos enviados localizados na fila](pro-v2-independent-work/work-upload-results.png)
![Revisão com original e grade](pro-v2-independent-work/work-review.png)
![Prévia financeira](pro-v2-independent-work/incorporation-preview.png)
![Confirmação bloqueada por resultado não revisado](pro-v2-independent-work/incorporation-blocked.png)
![Recibo](pro-v2-independent-work/incorporation-receipt.png)
![Consulta financeira](pro-v2-independent-work/incorporated-financial.png)
![Original aberto pela consulta financeira](pro-v2-independent-work/incorporated-source.png)
![Conferência de apoio](pro-v2-independent-work/support-review.png)
![Fila no celular](pro-v2-independent-work/work-mobile.png)

## Limitações e pendências explícitas

- Não concluir OFX-87 inteira nem liberar produção: falta particionar uma mesma análise por múltiplas empresas/moedas, com jobs filhos e retenção da origem raiz.
- Reassociação segura de preparações ainda não foi implementada. As proteções de escopo existentes permanecem; resultados sem destino podem ser revisados/baixados, mas não incorporados. Reassociação financeira continua bloqueada.
- Relógios independentes de original/preparação/financeiro e tombstones completos não estão implementados. Esta fatia conserva o mecanismo vigente de prazos pagos propagados a job/lote/análise e acrescenta a guarda de fonte aceita. Não afirmar que expirar isoladamente qualquer componente já preserva todo o financeiro.
- Falta a barreira operacional completa de versões mínimas de todos os consumidores/cleaners e o ensaio do executável anterior contra o schema expandido. A capacidade persistida e as flags protegidas são defesas implementadas, não autorização de rollout.
- Sobreposição é bloqueada conservadoramente; não há comparação/aplicação automática de diferenças nem reuso de identidade bancária comprovada entre fontes distintas.
- Downloads entre empresas são individuais; não há pacote misto transversal. Comprovantes e apoio não participam da incorporação bancária desta fatia.
- A retomada não é sincronizada entre dispositivos e não preserva cursor de célula ou redimensionamento de painéis.
- O fixture tem pelo menos 20 documentos; a jornada automatizada usa quatro documentos em duas sequências, cobrindo três empresas. Não se afirma que todos os 20 foram incorporados nem que o teste substitui aceite de produto.
