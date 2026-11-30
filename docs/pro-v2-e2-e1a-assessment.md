# OFX Simples PRO — Evolução da experiência integrada conforme UX Lab E.2 + E1-A

Avaliação técnica e de produto, 30/11/2026, America/Sao_Paulo. **Proposta para aprovação; não autoriza implementação nem rollout.** O nome comercial permanece OFX Simples PRO. PRO V2 identifica apenas esta evolução internamente.

## Recomendação

Adotar a **alternativa C, híbrida**: preservar processamento, revisão, exportadores, autenticação, organização e autoridade financeira existentes; substituir seletivamente a apresentação de Clientes e Financeiro e adaptar Documentos e o shell à navegação E.2. Entregar as consultas tabulares E1-A sobre a mesma autoridade SQL. Não criar outro conversor, banco, backend, infraestrutura ou fonte de movimentos.

O principal trabalho não é trocar estilos. Hoje, a conclusão da conversão pode adotar movimentos canônicos automaticamente; a recuperação após identificação também pode fazê-lo. A experiência aprovada exige **conversão independente e incorporação financeira explícita**. Além disso, a API financeira atual oferece consulta mensal limitada, sem os contratos de saldos, cobertura, busca, agrupamentos e exportação da consulta exigidos pelo E1-A.

Recomendo começar, depois da aprovação, pela fatia **carteira → contexto da empresa → Movimentações → origem → retorno**, com documentos já disponíveis em preview. Em seguida, entregar **converter → revisar → baixar ou confirmar importação → consultar**, antes de ampliar relatórios. A seção E detalha dependências e critérios verificáveis.

## Base, método e limites

- Produção examinada pelo código de `origin/main`, atualizado antes da avaliação: [`1a625fa84c5232e2d71b9f0de6fd3d4fa7eddab3`](https://github.com/claston/gettdone/commit/1a625fa84c5232e2d71b9f0de6fd3d4fa7eddab3). Isso identifica a base do repositório, **não comprova qual versão está implantada**.
- UX Lab encontrado neste mesmo repositório, na branch `feat/ux-lab-experiment-e2`, diretório `ux-lab/experiment-01`. Não está na árvore de `main` examinada. Foi consultado em worktree isolada, sem incorporá-lo à aplicação.
- E.2: [`79a7dbbfa22e5422421881fecec06e72e6d63abf`](https://github.com/claston/gettdone/tree/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01). E1-A: [`e01b96e5b91b8867bdcf39eb4218210f7f07eef2`](https://github.com/claston/gettdone/tree/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01); suas referências permanecem no commit E.2.
- Inspeção de componentes, serviços, rotas, schemas, testes, workflows, runbooks, código dos protótipos e capturas desktop/mobile. Execuções desta avaliação estão registradas ao final, separadas dos testes apenas encontrados no repositório.
- Linear consultado em 30/11: projeto OFX Simples PRO, issues destacadas na seção F, descrições completas das principais dependências e parecer arquitetural da OFX-64. Nenhuma issue, comentário, status ou descrição foi alterado.
- Não houve consulta a documentos privados, banco produtivo, buckets ou configuração implantada. Flags encontradas e testes existentes não demonstram ativação, migração/backfill aplicado, S3 real validado ou aceite comercial.
- **Constatação** descreve código ou referência consultada; **proposta** descreve trabalho futuro; **decisão pendente** exige aprovação. Não foram alterados código funcional, APIs, migrations, preços, planos, retenção ou produção.

### Referências de experiência efetivamente encontradas

| Referência | Evidência fixa | Comportamento e limite |
| --- | --- | --- |
| E.2 integrado | [EXPERIMENT-E2.md](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/docs/EXPERIMENT-E2.md), [IntegratedApp.tsx](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/src/integrated/IntegratedApp.tsx) | Escritório com Clientes/Conversor/Documentos; empresa com Financeiro/Documentos/Conversor independente; prévia explícita; revisão compartilhada; retorno ao contexto anterior. |
| E1-A | [FinanceApp.tsx](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/src/finance/FinanceApp.tsx), [MovementTable.tsx](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/src/finance/MovementTable.tsx), [Reports.tsx](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/src/finance/Reports.tsx) | Movimentações como entrada; tabela densa, filtros cumulativos, colunas, ordenação, agrupamentos, seleção, exportação do recorte integral, detalhe e origem; contas e resumo mensal tabulares. |
| Regras demonstradas | [integrated/model.ts](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/src/integrated/model.ts), funções `importProblem`, `incorporate`, `position`, `coverage` | Repetição conhecida não duplica; sobreposição e continuidade de saldo incompatível bloqueiam a importação demonstrada; original não é reescrito pela correção. |
| Jornadas e visual | [integrated.spec.ts](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/tests/integrated.spec.ts), [finance.spec.ts](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/tests/finance.spec.ts), [galeria E.2](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/docs/SCREENS-E2.md), [galeria E.1](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/docs/SCREENS-E1.md) | Playwright desktop e celular emulado; capturas são evidência visual, não aprovação automática de UX nem comparação por pixels já instalada no PRO. |

E.2 e E.1 são React/Vite com dados fictícios e estado local, respectivamente `ofx-ux-lab-e2-v1` e `ofx-ux-lab-e1-v1`. Os exemplos possuem extração predefinida; upload real no Lab não constitui OCR/conversão bancária real. Limites locais de arquivo, `localStorage`, categorias predefinidas, pares de transferências e vínculos demonstrativos não são contratos produtivos a copiar.

O pedido atual resolve divergências de apresentação: usar a navegação E.2, mas **Financeiro abre Movimentações**, com os indicadores e consultas E1-A; não reproduzir a entrada por resumo de E.2 nem a alternativa E1-B. Seleção/diálogos de E1-A são temporários; filtros/colunas são persistidos. Preservar seleção e rolagem durante uma visita é um critério adicional a verificar, não uma capacidade produtiva já demonstrada.

## A. Diagnóstico do sistema atual

### Inventário com evidências

Os caminhos relativos abaixo referem-se à base `1a625fa8`. Os identificadores A01–A20 são utilizados na matriz e no plano.

| Ref. | Capacidade real / evidência | Limite e tratamento recomendado |
| --- | --- | --- |
| A01 | Frontend PRO Next.js/React/TypeScript: [package.json](../pro/package.json), [app-shell.tsx](../pro/src/components/app-shell.tsx), [app](../pro/src/app), [globals.css](../pro/src/app/globals.css). Navegação já contém Clientes, Documentos e Conversor. | Ainda não há shell completo escritório/empresa. `/financial/...` ativa Documentos na navegação principal. Adaptar hierarquia/contexto; preservar auth e layouts de revisão. |
| A02 | Carteira/recebimento: [clients-page.tsx](../pro/src/components/clients-page.tsx) serve `/dashboard`, com busca, cadastro/edição, cards por cliente, mês/contagens e links Documentos/Extratos/Financeiro; [received-statements-page.tsx](../pro/src/components/received-statements-page.tsx) preserva a experiência anterior. Serviços: [received_statements.py](../backend/app/application/received_statements.py), [organization_suggestions.py](../backend/app/application/organization_suggestions.py), [canonical_identity.py](../backend/app/application/canonical_identity.py). | Reaproveitar carteira, links e reconhecimento conservador já existentes; substituir a composição em cards/mês pela tabela E.2. Identificação desconhecida é documento a tratar, não empresa fictícia. Não confundir componente legado com entrada atual. |
| A03 | Lotes: [new-conversion-form.tsx](../pro/src/components/new-conversion-form.tsx), [batch-upload-service.ts](../pro/src/data/batch-upload-service.ts), [conversion_batches.py](../backend/app/routers/conversion_batches.py), [conversion_batch_service.py](../backend/app/application/conversion/conversion_batch_service.py). | Upload, estimativa, cotas, estados por arquivo, retomada e exportação existem. `importContext` já transporta cliente, mas não equivale à confirmação financeira pedida. Adaptar intenções/retorno sem criar outro upload. |
| A04 | Revisão: [workspace-screen.tsx](../pro/src/components/workspace/workspace-screen.tsx), [use-workspace-controller.ts](../pro/src/components/workspace/use-workspace-controller.ts), [transaction-grid.tsx](../pro/src/components/workspace/transaction-grid.tsx), [real-document-viewer.tsx](../pro/src/components/workspace/real-document-viewer.tsx), [review_commands.py](../backend/app/application/review_commands.py). | PDF × movimentos, autosave, conflito/recuperação, revisão e formatos especializados são ativos maduros. Adaptar entrada/saída e composição; não substituir pelo revisor fictício do Lab. |
| A05 | Assíncrono: [document_conversion_pipeline.py](../backend/app/application/conversion/document_conversion_pipeline.py), [postgres_batches.py](../backend/app/adapters/conversion/postgres_batches.py), [dependencies.py](../backend/app/dependencies.py), [runbook](../doc/runbook-aws-async-conversions.md). Jobs/lotes, outbox e worker existentes. | Independente da nova navegação. Não alterar parsers/OCR, filas, limites nem isolamento Free/PRO para implementar telas. |
| A06 | Documentos: [documents-page.tsx](../pro/src/components/documents/documents-page.tsx), [pro_documents.py](../backend/app/routers/pro_documents.py), [office_documents.py](../backend/app/routers/office_documents.py). Consulta transversal ou por cliente, mês, conta, tipo, lote e sem identificação. | Base ainda é job de conversão, com paginação de fontes limitada. Busca global, recebimento documental sem conversão obrigatória e estados do novo fluxo precisam de adaptação; não assumir upload genérico irrestrito. |
| A07 | Preparação/conferência: [import-preparation.tsx](../pro/src/components/workspace/import-preparation.tsx), [document_preparation.py](../backend/app/routers/document_preparation.py), [document_conference.py](../backend/app/application/document_conference.py), [document_matching.py](../backend/app/application/document_matching.py). | Confirmação documental, sugestões/vínculos, desfazer e invalidação existem. Preparação pode identificar/associar; não é prévia transacional de importação financeira. Vínculos ficam discretos e opcionais na nova UX. |
| A08 | Financeiro real: [live-financial-center.tsx](../pro/src/components/financial/live-financial-center.tsx), [financial-center-service.ts](../pro/src/data/financial-center-service.ts), [financial_center.py](../backend/app/application/financial_center.py), [router](../backend/app/routers/financial_center.py). | Consulta mensal SQL com calendário/lista, filtro de conta/dia/pendência, cursor e origem. Entrada padrão é Calendário. Não implementa a consulta profissional completa E1-A. Substituir apresentação e ampliar consultas. |
| A09 | Autoridade: [canonical_movement_schema_v1.py](../backend/app/application/canonical_movement_schema_v1.py), [canonical_movements.py](../backend/app/adapters/conversion/canonical_movements.py), [canonical_pro.py](../backend/app/application/canonical_pro.py). | `bank_movements` com UUID, DATE, NUMERIC, moeda, versão, baseline/proveniência; revisões/recibos/artefatos. Única autoridade nos documentos adotados; legado continua em outros documentos. Não criar segunda tabela editável de movimentos. |
| A10 | Adoção tardia: [canonical_receipt_recovery.py](../backend/app/application/canonical_receipt_recovery.py), `CanonicalReceiptRecovery.recover`, `PostgresMovementRepository.import_legacy`/`legacy_guard`, [runbook](manual-client-financial-center-recovery.md). | Já importa o resultado corrigido retido sem reconversão, sob lock/barreira. Hoje ligada à confirmação/refresh de recebimentos; adaptar para consentimento, prévia, idempotência de comando e deduplicação entre fontes. Não é preciso inventar a promoção do zero. |
| A11 | Organização SQL: [organization_schema_v1.py](../backend/app/application/organization_schema_v1.py), [pro_organization.py](../backend/app/routers/pro_organization.py), [received_statement_schema_v1.py](../backend/app/application/received_statement_schema_v1.py). | Organização privada por proprietário, clientes, contas, períodos/contextos versionados, recebimentos e contas documentais. Não exigir CRUD de período nem distribuir conta do documento cegamente às linhas multiconta. |
| A12 | Semântica e conciliação: [reconciliation/engine.py](../backend/app/application/reconciliation/engine.py), [reconcile.py](../backend/app/routers/reconcile.py), [pro_fiscal_schema.py](../backend/app/application/pro_fiscal_schema.py), [document_conference_schema.py](../backend/app/application/document_conference_schema.py). | Há heurísticas de transferência/estorno/duplicidade, classificações fiscais e vínculos documentais. Não foi encontrada entidade geral de lançamentos financeiros independentes/obrigações com alocações de conciliação completa. Esses recursos não são equivalentes. |
| A13 | Exportações: [report.py](../backend/app/routers/report.py), [canonical_artifacts.py](../backend/app/application/canonical_artifacts.py), [office_documents.py](../backend/app/routers/office_documents.py), [office runbook](office-mvp.md). | OFX/CSV/XLSX, lote e pacote documental com prévia/manifesto/revalidação existentes (pacote até 30 documentos/64 MB). Exportar a consulta financeira paginada completa exige contrato novo; pacote documental não o substitui. |
| A14 | Sessão/acesso: [pro-session-gate.tsx](../pro/src/components/pro-session-gate.tsx), [pro-api-client.ts](../pro/src/data/pro-api-client.ts), [backend-proxy.ts](../pro/src/config/backend-proxy.ts), [pro_organization.py](../backend/app/routers/pro_organization.py), `CanonicalProService.assert_entitled`. | Sessão e autorização no servidor; isolamento por proprietário/empresa. Contexto na URL não concede acesso. Não ampliar para equipes nem liberar trial financeiro por esconder/exibir menu. |
| A15 | Planos/cotas: [office_plan.py](../backend/app/application/office_plan.py), [office_billing.py](../backend/app/application/office_billing.py), [quota_validator_service.py](../backend/app/application/conversion/quota_validator_service.py), [entitlements](batch-conversion-entitlements.md). | Plano privado versionado de escritório, cobrança/cotas e permissões existentes. Modalidade por conversão PDF não torna todo uso isento em todos os planos. Preservar regras e consumo; confirmar importação não reconverte nem consome nova conversão. |
| A16 | Retenção: [document_retention.py](../backend/app/application/document_retention.py), [document_retention_schema.py](../backend/app/application/document_retention_schema.py), [paid_document_cleanup.py](../backend/app/application/paid_document_cleanup.py), [runbook atual](pro-document-preparation.md). | Vigência paga + 30 dias; consulta/download documental na carência, escrita requer plano ativo, sem ressurreição. Política Free/trial continua temporária. História financeira eterna não foi implementada/aprovada. |
| A17 | Auditoria: `movement_revisions`, `movement_operations`, `movement_artifacts` (A09); `pro_document_review_events`, `pro_document_link_events`, eventos comerciais/trabalhos. | Há história por domínio, com retenção. Não há prova de uma tela única de todo o histórico. Não fabricar revisões anteriores à adoção de documento legado. |
| A18 | Rollout: [product-visibility.ts](../pro/src/config/product-visibility.ts), [dependencies.py](../backend/app/dependencies.py), [canonical-pro-ofx70.md](canonical-pro-ofx70.md), migration [coortes](../backend/alembic/versions/20261102_02_canonical_pro_rollout.py). | Flags de conclusão/recuperação, coortes e leitura/edição/UI por análise; visibilidade de Financeiro e demos. Nova experiência necessita controle próprio, distinto da autoridade/comercial. Estado efetivo de produção não foi verificado. |
| A19 | Testes: [test_financial_center.py](../backend/tests/test_financial_center.py), [test_canonical_movements_postgres.py](../backend/tests/test_canonical_movements_postgres.py), [test_canonical_receipt_recovery.py](../backend/tests/test_canonical_receipt_recovery.py), testes PRO junto aos componentes. | Reuso substancial de regressões. SQL real depende de DSN descartável; não contar skips como prova. Novas jornadas/contratos ainda não estão cobertos pela suíte atual. |
| A20 | Qualidade/observabilidade: [ci.yml](../.github/workflows/ci.yml), [run_pro_browser_suite.py](../scripts/run_pro_browser_suite.py), [free-converter-guard.md](free-converter-guard.md), [office_telemetry.py](../backend/app/application/office_telemetry.py), [product-analytics.tsx](../pro/src/components/product-analytics.tsx). | CI PRO com unitários/lint/tipos, build/navegador e gate agregado; telemetria e logs operacionais sem conteúdo financeiro. Não comprova painel de margem, SLO ou carga produtiva. |

### Rotas e contratos atuais

| Jornada | Contrato encontrado | Adaptação necessária |
| --- | --- | --- |
| Entrada e carteira | `/dashboard` serve Clientes; `/clients` é catálogo legado sob flag e normalmente redireciona para `/dashboard`; `/conversions`, `/documents`; [rotas protegidas](../pro/src/app/(protected)/(app)) | Preservar URLs antigas/retornos e acessos diretos já existentes. O nome técnico `/dashboard` não exige uma tela de dashboard. |
| Contexto financeiro | `/financial/{clientId}`, `GET /api/pro/financial-center/clients/{client_id}` | Hoje `month`, `account` repetível (até 50), `day`, `pending`, `limit` até 100 e `cursor`; falta intervalo multimensal, busca/ordenação/grupos, detalhe completo, saldos, fontes e exportação da consulta. |
| Conversão/revisão | `POST /api/pro/conversion-batches`, `POST .../{batch_id}/submit`, `GET .../{batch_id}`, `/review/{batchId}/{conversionId}`, `/client-review/{clientId}/{conversionId}` | Reusar processamento por arquivo e workspace. Distinguir intenção de converter e importar sem exigir cadastros para converter. |
| Edição/download | `POST /api/pro/convert-edits/{processing_id}`, `GET /api/pro/convert-edits/{processing_id}/operations/{operation_id}`, rotas existentes de relatório e `GET /api/pro/conversion-batches/{batch_id}/export` | Mesma identidade/versão no download e importação; manter adapters e contratos antigos. |
| Documentos | `GET /api/pro/documents`, `GET/POST /api/pro/documents/{job_id}/preparation`, `POST .../{job_id}/verification`, `GET .../{job_id}/parts/{part_id}`, `POST .../package/preview`, `POST .../package/download` | Preparation/verification não são consentimento financeiro. Extratos importados deve ser recorte desta origem, sem nova cópia de arquivos. |
| Catálogo/identificação | `/api/pro/organization/catalog`, `/clients`, `/accounts`, `/periods`, contexto por job; `/api/pro/receipts/refresh` | Reusar CRUD mínimo e evidência, sem tornar período entidade de navegação. Refresh/identificação não podem importar implicitamente novos documentos V2. |
| Retorno seguro | [review-return.ts](../pro/src/domain/review-return.ts), [documents-navigation.ts](../pro/src/domain/documents-navigation.ts) | Allowlist já preserva mês/conta/aba/dia/pendência e filtros documentais; ampliar para intervalo, busca, grupos, colunas e origem sem abrir redirecionamento externo. |

### Lacunas determinantes

1. **Consentimento financeiro:** `CanonicalCompletion.__call__` pode inserir movimentos ao concluir o job; `ReceivedStatements` pode chamar recuperação ao confirmar/atualizar identificação. Colocar um botão “Importar” depois disso não satisfaz o pedido.
2. **Consultas E1-A:** o DTO atual não fornece saldo inicial/final por conta/bloco, saldo bancário de cada linha, contraparte, categoria e relatório multimensal completos. `attributes`/baseline e classificações existentes são insumos possíveis, não API pronta. Ausência permanece nula/indisponível.
3. **Cobertura:** o serviço devolve cobertura geral `unknown`, com evidência pontual de extrato sem atividade. Primeiro/último movimento não provam intervalo coberto. É preciso projetar evidências documentais por conta/bloco e validar continuidade.
4. **Sobreposição:** a colisão atual sinaliza mais de uma análise por conta/dia; não é comparação exata de transações. Não funde linhas. E.2 demonstra bloqueio por intervalos. A resolução de fontes distintas e efeito nos totais precisam de decisão específica.
5. **Guarda e leitura:** documentos na carência podem ser lidos; `FinancialCenterService.month` chama `assert_entitled` sem `read_only=True`, inclusive na revalidação. A consulta financeira não herda automaticamente a carência documental. Alinhar decisão e testes antes de prometer retomada financeira.
6. **Recebimento sem processamento:** a listagem documental atual deriva de jobs; receber um contrato genérico sem exigir conversão deve reutilizar armazenamento/ACL/retention e acrescentar esse caminho, sem anunciar formatos não validados.
7. **Domínio distinto:** revisão do documento, associação documental, classificação e conciliação financeira não são a mesma coisa. Não existe motivo para exigir vínculos antes de consultar os movimentos.
8. **Outros relatórios financeiros:** conversor/revisor/exportadores possuem caminhos especializados, mas adoção canônica e recuperação recusam payload `financial_document`. Não anunciar sua importação como extrato bancário já suportada. Preservar significado e formatos disponíveis desses relatórios; ampliar sua incorporação exigiria contrato próprio aprovado, sem transformá-los automaticamente em entradas/saídas de conta.

## B. Matriz de aderência E.2 + E1-A

“Reutilizar” indica capacidade preservada; “Adaptar” exige mudança de contrato/composição; “Substituir” refere-se à apresentação, não apagar dados ou backend. Uma mesma experiência pode conter mais de uma classificação quando envolve camadas diferentes.

| Experiência aprovada | Estado atual e evidência | Classificação / entrega necessária |
| --- | --- | --- |
| Escritório: Clientes, Conversor, Documentos | Três destinos já existem, mas contexto e destaque financeiro divergem (A01). | **Adaptar** shell e ordem, seletor de escopo, navegação mobile. |
| Carteira tabular com acessos diretos | Carteira em cards, links diretos, busca, edição, reconhecimento e catálogo existentes (A02/A11). | **Substituir** composição visual; **reutilizar** dados/identificação/formulários/links; **construir** contagens exatas se não disponíveis, sem somar páginas incompletas. |
| Empresa: Financeiro/Documentos/Conversor independente | Rotas separadas e retorno parcial (A01/A08). | **Adaptar** contexto; **ocultar da interface** módulos futuros vazios; Financeiro abre Movimentações. |
| Conversão em lote independente | Upload, revisão, exportações maduros; adoção automática em coortes (A03–A05/A09). | **Reutilizar** motor/editor; **adaptar** adoção/retorno para manter independência real. |
| PDF lado a lado, correções e autosave | Componentes reais, origem por página/região, conflito e recuperação (A04). | **Reutilizar**, adaptando comandos de concluir/voltar e contexto; manter especializações. |
| Prévia e confirmação de importação | Preparação documental não fornece transação financeira explícita (A07/A10). | **Construir** contrato de prévia/recibo; **adaptar** recuperação existente; mostrar destino, período, contagem, saldos, novos/existentes/excluídos e motivo. |
| Importar a partir do Financeiro | Upload aceita contexto de cliente; retorno não conserva toda a consulta E1-A (A03). | **Adaptar** jornada compartilhada; confirmar cada empresa/conta por evidência; retornar ao recorte original. |
| Movimentações como página inicial | Calendário padrão e lista limitada (A08). | **Substituir** apresentação pela tabela E1-A; manter serviço/autorização. |
| Intervalo e múltiplas contas | API mensal aceita várias contas; UI atual usa seleção mais restrita (A08). | **Adaptar** API/UI para intervalo e contexto por empresa. |
| Indicadores de saldo/entradas/saídas/variação | Entradas/saídas observadas existem, saldos e cobertura não completos (A08/A09). | **Construir** projeções por conta/data/bloco e estados de disponibilidade; não chamar variação de lucro. |
| Busca, filtros, colunas, ordenação, agrupamento | Lab completo; API real só conta/dia/pendência/cursor (A08). | **Construir** consulta no servidor e preferências da UI; não filtrar apenas a página carregada. |
| Seleção, exportação, detalhe sem perder consulta | Exportadores por análise/lote e origem existem (A04/A13). | **Adaptar** componentes; **construir** exportação do recorte integral e seleção por IDs estáveis/versionados. |
| Descrição original, contraparte, categoria e saldo informado | Baseline/attributes/classificações são parciais; DTO não os expõe integralmente (A09/A12). | **Adaptar** mapeamento explícito com proveniência; **construir** comandos apenas para campos aprovados; não inferir contraparte/categoria financeira como fato. |
| Contas tabulares | Catálogo e evidência por conta existem (A11). | **Construir** consulta com saldos datados, entradas/saídas, calculado versus informado, cobertura e drill-down. |
| Resumo mensal tabular | Serviço mensal calcula parte dos fluxos; relatório E1-A só no Lab. | **Construir** agregação multimensal, transferências comprovadas e drill-down usando o mesmo recorte dos registros. |
| Extratos importados / cobertura por conta | Documentos/recebimentos/origem disponíveis, cobertura incompleta (A06/A08/A11). | **Adaptar** visão contextual de Documentos; **construir** evidência por intervalo, quantidade e saldo original. |
| Documentos escritório e empresa | Mesma listagem aceita cliente/tipo/mês/conta, sem cópias (A06). | **Reutilizar** catálogo/objetos; **adaptar** apresentação, pesquisa global e estados de importação. |
| Receber notas, comprovantes e genéricos sem movimento | Apoio reconhecido segue tratamento documental; formato genérico sem conversão não garantido (A05–A07). | **Reutilizar** separação já existente; **construir/adaptar** recebimento sem processamento obrigatório. |
| Origem nos dois sentidos | Movimento abre revisor; Documentos não oferece toda a consulta financeira por fonte (A06/A08). | **Adaptar** filtros por origem e detalhe, mantendo autorização e disponibilidade. |
| Apoios relacionados discretamente | Vínculos, desfazer, revisão por versão existentes (A07/A12). | **Reutilizar** leitura; **ocultar da interface principal** a obrigação de associar. Não remover vínculos. |
| Download individual/lote e pacote ZIP | Capacidades implementadas (A13). | **Reutilizar**; adaptar posição secundária na experiência; manter manifestos/exclusões. |
| Retomar trabalho e histórico | Resultados/versões/retention existentes, política financeira limitada (A16/A17). | **Adaptar** UX ao prazo real; **fora do escopo** retenção permanente sem decisão. |
| Conciliação completa, ERP/fiscal completo, gráficos/E1-B/D | Há partes de fiscal e associações, não o escopo amplo (A12). | **Fora do escopo**; **ocultar da nova navegação** entradas vazias, preservando caminhos existentes usados até aprovação de retirada. |

## C. Alternativas de implementação

Esta comparação de A/B/C é de **estratégia de apresentação e integração**. Não reabre a alternativa B enxuta de persistência já aprovada na OFX-64.

| Critério | A — adaptar telas atuais | B — substituir apresentação amplamente | C — preservar componentes maduros e substituir seletivamente |
| --- | --- | --- | --- |
| Fidelidade E.2/E1-A | Média; calendário/recebimentos/conferência impõem estrutura divergente. | Alta, se transportar interação sem copiar o mock como backend. | Alta: shell/carteira/consulta seguem referências; revisor real é composto no fluxo. |
| Esforço | Menor início, maior sequência de remendos; contratos financeiros continuam necessários. | Alto: reimplementa estados de UI, erros e adaptação do editor sem ganho financeiro. | Médio a alto, concentrado em consultas e importação; menor área de substituição. |
| Retrabalho | Alto onde estrutura atual contraria UX. | Alto em componentes maduros descartados. | Menor, com fronteiras de componentes e contratos explícitos. |
| Manutenção | Condicionais acumuladas entre calendário, documentos e contexto. | Dois frontends prolongados elevam custo se corte for amplo. | Uma aplicação, adapters existentes e fatias removíveis por flag; evitar bifurcação permanente. |
| Regressão | Baixo por patch isolado, crescente por acoplamento. | Alto no revisor, exportação e sessão reimplementados. | Moderado, circunscrito e testável por jornada. |
| Reuso | Alto, inclusive estruturas que prejudicam fidelidade. | Backend alto; frontend menor. | Motor, editor, sessão, storage e exportadores altos; consulta reconstruída. |
| Segurança | Mantém guards, mas UI remendada pode confundir escopo. | Mais pontos a reconectar/testar. | Mesmo backend/guards; novos endpoints recebem a mesma matriz de autorização. |
| Integridade | Nenhuma alternativa resolve importação explícita só com frontend. | Mesmo risco de duplicação se copiar modelos locais. | Promoção explícita reutiliza autoridade/locks; consultas sem segunda fonte. |
| Evolução futura | Limitada pelo acoplamento atual. | Boa com custo inicial maior. | Boa por separar navegação, preparação, confirmação e consulta sem criar ERP. |
| Rollout incremental | Possível, mas difícil isolar mudanças espalhadas. | Mais complexo manter paridade e links antigos. | Natural por jornada/coorte, com controle de interface separado de autoridade. |

**Escolha recomendada: C.** O ganho da B em fidelidade pode ser obtido substituindo os componentes inadequados, sem refazer o editor. A não elimina a lacuna de importação e consulta; economizar apenas na aparência deixaria a experiência aprovada incompleta. Não há evidência que justifique reescrita integral ou nova infraestrutura.

## D. Arquitetura, integridade e compatibilidade

### D.1 Fonte única e fronteiras de domínio

Preservar a decisão da [OFX-64](https://linear.app/ofxsimples/issue/OFX-64) e seu [parecer arquitetural](https://linear.app/ofxsimples/document/ofx-64-avaliacao-arquitetural-as-isto-be-da-central-financeira-8c074754baa4): baseline/evidência separados do movimento atual, comandos versionados e uma autoridade por análise. A implementação subsequente de OFX-68/69/70 está no código, mesmo com status históricos divergentes no Linear.

```mermaid
flowchart LR
  O[Original e evidências existentes] --> P[Conversão e revisão existentes]
  P --> X[Download OFX CSV Excel]
  P --> V[Prévia de importação proposta]
  V --> C[Confirmação explícita versionada]
  C --> M[bank_movements e histórico existentes]
  M --> Q[Consultas E1-A propostas]
  M --> X
  Q --> O
  O --> D[Documentos e extratos importados]
  D --> V
  D --> Q
```

O diagrama é TO-BE: a mudança de autoridade acontece uma vez, sem manter P e M como editores independentes da mesma análise. Após importação, o revisor resolve M pelo adapter existente. Uma nota, comprovante ou contrato permanece documento/evidência; não vira movimento bancário. Um futuro lançamento financeiro independente representa obrigação/direito/evento e não deve ser criado para satisfazer esta consulta. Conciliação/alocação é relação posterior, fora do escopo inicial.

### D.2 Importação explícita sem reconversão

**Proposta:** para novos documentos da experiência V2, adiar a criação dos movimentos canônicos até a confirmação da prévia. O resultado da conversão continua persistido e revisável no mecanismo existente, durante sua retenção; isso não o incorpora à consulta financeira. Não implementar um segundo conjunto de movimentos financeiros em SQL, nem apenas esconder movimentos já criados e chamar isso de importação opcional.

Reutilizar `CanonicalReceiptRecovery`, `import_legacy`, `legacy_guard`, barreiras de storage, `ReviewCommandService`, aliases, artefatos e recibos. A recuperação atual é uma base técnica; requer adaptação porque não recebe a versão aprovada na prévia nem representa um comando explícito com resultado por arquivo.

Fluxo proposto:

1. Converter/revisar e concluir saves pelo mesmo controller. Permitir baixar/finalizar sem empresa/conta/período cadastrado, conforme capacidades e avisos reais do exportador.
2. Gerar prévia somente com origens autorizadas: versão revisada, hash do snapshot, empresa/conta por bloco, período conhecido, contagem, saldos originais disponíveis, diferenças, duplicidades e itens fora da importação. A empresa aberta é sugestão de destino, não prova de titularidade.
3. Confirmar com `operation_id`, versão/hash esperado e seleções. Revalidar identidade, entitlement, validade, conta/empresa, snapshot e sobreposições dentro do escopo bloqueado. Alteração desde a prévia exige recarregá-la; não confirmar dados diferentes silenciosamente.
4. Adquirir proteção distribuída já existente, pré-validar representação SQL, estabelecer barreira para writers legados e promover o **estado corrigido atual**, preservando inserções/exclusões, ordem, valores/sinais, avisos, referências e configuração de exportação. Não executar parser/OCR novamente.
5. Gravar autoridade, contexto e recibo idempotente consistente. Uma falha antes/depois do commit deve permitir retry sem duplicar nem perder a correção. Falha de artefato após commit não desfaz a importação nem oferece arquivo antigo como atual.
6. Retornar por documento: importado, já existente ou não importado, contagem efetiva e destinos acessíveis. Em lote misto, confirmar apenas o subconjunto explicitamente elegível, com exclusões visíveis; unidade transacional recomendada é por documento, com recibo do pedido agregando resultados. Não comunicar sucesso global de itens que falharam.

Proposta de contratos, **ainda inexistentes**: prévia/confirmar/consultar recibo de importação sob namespace PRO; manter rotas antigas. Fixar nomes/DTOs no incremento 2 após decisão D1 da seção G. Respostas devem conter IDs/versionamento e motivos de revisão separados da mensagem ao cliente.

**Todos os caminhos automáticos precisam respeitar a nova intenção persistida no servidor:** conclusão do worker/inline, confirmação de identidade, refresh de recebimentos, preparação e retries. Esconder o botão no frontend ou desligar globalmente recuperação/conclusão prejudicaria usuários atuais. Usar modo opt-in por documento/coorte para novos envios; preservar autoridade dos já canônicos.

Para documentos preexistentes já canônicos, não desfazer adoção, apagar movimentos ou recriar consentimento retroativo. Propor estado de compatibilidade “já disponível no Financeiro” com proveniência técnica de migração, sem inventar ação humana. O tratamento de visibilidade desses documentos é decisão D2. A promoção legada existente usa o snapshot atual como baseline de adoção: não demonstra histórico completo de correções anteriores. A nova jornada deve registrar prospectivamente correções/prévia/consentimento, mantendo original e marcando lacunas históricas sem fabricar autor ou valor anterior.

Para novos documentos V2, preservar o resultado inicial como evidência imutável antes da primeira correção e registrar alterações do resultado no serviço de comandos, com a retenção da origem. Esse histórico documental não deve se tornar outra coleção de movimentos bancários consultável. A promoção deve transportar a evidência disponível e a autoria real das correções; não atribuir toda a revisão ao usuário que apenas confirmou a importação. A suficiência do recibo legado para isso precisa ser validada na etapa 2; não assumir auditoria completa a partir de um hash de operação.

### D.3 Identidade, repetição, sobreposição e reprocessamento

- Reenvio de bytes idênticos já é reutilizado em `CanonicalCompletion` por hash/formato, proprietário e cliente, conservando correções e prazo original. Essa garantia depende do caminho/coorte e não deve ser atribuída automaticamente a `recover` ou a um endpoint novo.
- Extrair/reutilizar essa decisão na confirmação explícita, incluindo disputa concorrente e alias de origem; repetir `operation_id` com mesmo conteúdo devolve o mesmo recibo. Mesmo ID com conteúdo diferente deve gerar conflito.
- Mesma data/valor/descrição não comprova mesma operação. Preservar repetições legítimas, moedas, páginas e ocorrências. FITID não é identidade autoritativa entre documentos.
- O Lab bloqueia intervalo sobreposto; o serviço atual conserva fontes e suspende totais incertos. Recomenda-se, na primeira importação V2, manter a fonte disponível para revisão e bloquear a **incorporação ambígua**, explicando o arquivo/conta/intervalo, sem descartar movimentos. Essa decisão não elimina casos válidos com complemento parcial: precisam de resolução explícita futura antes de totalizar sem duplicação. Aprovar D3; não chamar esse limite de deduplicação completa.
- Quando uma sobreposição puder ser resolvida com evidência suficiente, representar equivalência/exclusão da consolidação de forma auditada, mantendo ambas as origens, sem apagar a correção nem alterar exportação individual silenciosamente. Não antecipar motor avançado de correlação.
- Reprocessamento gera candidato comparável e decisão explícita; nunca substitui o confirmado por resultado recém-extraído. A consulta deve ser útil mesmo sem conciliação ou vínculo de apoio.

### D.4 Saldos, cobertura e consultas

Criar projeções de leitura sobre a autoridade existente, com predicado de autorização/escopo compartilhado entre tabela, totais, relatórios e exportação. Não reconstruir uma carteira financeira somando JSONs de jobs legados ou somente a página visível.

| Informação | Regra proposta |
| --- | --- |
| Entradas/saídas | Fluxos bancários com sinal e moeda preservados; não receita/despesa. Manter números da tabela separados dos indicadores de posição e do subtotal selecionado. |
| Saldo inicial/final informado | Evidência do extrato, conta, bloco e data; não substituir por cálculo após correção. Ausência é indisponibilidade, não zero. |
| Saldo calculado | Inicial + entradas − saídas somente quando o contexto permite; apresentar diferença para informado e limitações de continuidade. |
| Contas em datas distintas | Mostrar data por conta; não somar como posição simultânea. Consolidado indisponível quando não houver base comum sustentada. |
| Cobertura | Período documental por bloco/conta, lacunas, sobreposições e origem; não inferir de primeira/última transação nem do número de arquivos. Cobertura apenas das contas e fontes conhecidas. |
| Vários meses/blocos | Extrair/consultar todos os movimentos legíveis, preservar origem; cabeçalho ausente, saldos iniciais mensais repetidos e paginação reiniciada não justificam rejeição por si. Reusar política compartilhada Free/PRO. |
| Transferências | Apenas evidência/pares confiáveis autorizam separar transferências. Na conta isolada entram no fluxo/saldo; no consolidado do conjunto selecionado, neutralizar apenas par comprovado com ambos os lados no recorte. Lado externo ao recorte não pode desaparecer. |
| Estornos/duplicidades possíveis | Preservar movimentos/sinais e ressalvas; sugestão não é conciliação nem licença para apagar/somar como certo. |
| Busca/filtros/seleção | Refina linhas e totais do recorte; não redefine o saldo bancário. Uma seleção explícita restringe exportação; sem seleção, exportar todas as páginas filtradas. |
| Multimoeda | Separar totais por moeda; sem conversão cambial inventada. |
| Fontes incompletas | Divulgar totais incompletos/indisponíveis no recorte correto. Contagens de fontes legadas/suspensas da empresa não são contagens do mês/conta selecionados. |

API proposta: filtros por intervalo, contas, texto/valor/direção, fonte, categoria quando conhecida; ordenação por allowlist com desempate estável; cursor ligado ao recorte e versão; totalizações/agrupamentos no servidor; limites explícitos e respostas com disponibilidade/razão/evidências. Contas, resumo e extratos devem usar os mesmos critérios de inclusão. Novos índices somente após medir planos de consulta e volume sintético representativo, sem nova infraestrutura antecipada.

Relações com vários documentos de apoio não podem multiplicar uma linha monetária nos joins. Consultar evidências separadamente ou por predicados que preservem a cardinalidade do movimento; testar um movimento com dois apoios e dois movimentos legítimos com os mesmos valores. Contagem de documentos, quantidade de movimentos e quantidade de operações de importação permanecem medidas distintas.

Saldo informado por linha e descrição original podem vir de baseline/attributes quando comprovados. Categoria/contraparte demandam contrato que diferencie extraído, sugerido e confirmado; a classificação fiscal atual não deve ser reutilizada como categoria universal sem mapeamento. Corrigir na consulta deve usar o mesmo serviço versionado e invalidar relações/derivados pertinentes. A primeira fatia pode abrir o editor existente; o detalhe sem perda de contexto permanece requisito da experiência completa.

### D.5 Retenção, recuperação e segurança

Reusar vigência paga + 30 dias e o expurgo existente. Não elevar TTL global. A consulta histórica só alcança dados ainda autorizados; preservação do arquivo e do movimento após expiração é assunto distinto. A OFX-66 mantém estudo financeiro/comercial aberto. Guardar metadados mínimos não autoriza manter valores/descrições/baseline fora do prazo.

Antes de liberação, conferir operacionalmente migração `20261128_01`, lifecycle por tags, API/workers compatíveis, backfill e manutenção conforme [pro-document-preparation.md](pro-document-preparation.md). Código integrado não prova implantação coordenada. Rollback não pode retornar a leitores ou lifecycle que removem documentos pagos pelo antigo prazo temporário.

Controles obrigatórios nos novos contratos:

- Autorizar proprietário, organização, empresa, conta, análise, documento e prazo no servidor, antes de prévia, confirmação, consulta e download; revalidar após trabalho longo/antes da publicação.
- Sessão/CSRF/origem/header existentes; permitir somente retornos internos; impedir conta de outra empresa, IDs enumeráveis, exportação de outra seleção e reaproveitamento de recibo entre usuários.
- Nenhum conteúdo financeiro persistido no navegador como fonte; preferências sem payload sensível podem ser guardadas por usuário/empresa. Limpar seleção/linhas ao mudar de escopo, revogar sessão ou expirar origem; refetch ao retornar do editor.
- Snapshot/versionamento na exportação, autorização também do original/parte, limites de tamanho/quantidade, nomes seguros contra path traversal e proteção contra fórmulas em CSV/Excel. Não presumir que todos os formatos já tenham cobertura equivalente; incluir ataques no teste do novo exportador de consulta.
- Preservar original imutável, proveniência de páginas/blocos e auditoria de confirmação/identificação; acesso ao histórico segue o mesmo escopo e prazo.
- Recuperar comandos por recibo e armazenamento por processos de manutenção; backup/restore em ambiente descartável deve reaplicar expurgos/revogações. Não prometer recuperação de arquivo já removido.
- Logs/eventos com IDs opacos, códigos, versões, duração e contagens; sem CPF/CNPJ, nomes de arquivos sensíveis, descrição de movimento ou conteúdo do documento. Não enviar dados financeiros à telemetria de produto.

### D.6 Migração, rollout e rollback propostos

Schema futuro deve ser aditivo: estado/intenção de importação, recibo/versionamento e metadados de cobertura somente quando necessários; não substituir `bank_movements` nem renomear tabelas usadas pelos binários atuais. Definir default compatível para registros antigos e modo explícito para novos documentos V2. Nunca transformar todos os registros antigos em “importação confirmada pelo usuário”.

Sequência: preview com dados sintéticos → backend capaz de reconhecer estados novos e antigos → validação de todos os writers/worker → nova interface em coorte interna → piloto autorizado → expansão após aceite funcional e visual. Controle de UI V2 será novo; flags existentes de autoridade permanecem independentes. Ocultar UI não altera entitlement nem guarda.

Para cada migration: upgrade sobre schema anterior com dados sintéticos; leitura/escrita pelos clientes compatíveis; downgrade/reupgrade seguro ou irreversibilidade explicitada; interrupção/retry de backfill; concorrência, retenção e locks medidos; monitoramento e roteiro pós-deploy. Nenhuma migration foi criada/aplicada como alteração desta avaliação.

Rollback de interface: desativar experiência V2 e manter APIs capazes de servir os documentos novos, retornos e revisões. Rollback de importação: suspender novas confirmações preservando recibos/dados já incorporados. **Não reativar adoção automática para documentos V2 ainda não confirmados** ao voltar a uma tela antiga. Depois de escrita SQL, manter autoridade canônica e binário compatível; não voltar a writer JSON/S3 sobre essas análises. Nenhum rollback apaga documentos/alterações para restaurar aparência anterior.

Monitorar: importações sem consentimento (zero), duplicações confirmadas (zero), divergência entre consulta/exportação (zero), acesso entre proprietários (zero), conflitos 409/retries, erros de artefato/retorno, adoções pendentes, p95/p99 e CPU/RAM, consultas SQL/locks, falhas/atraso de expurgo e desempenho Free. Gates de paridade e limites existentes não devem ser afrouxados para liberar a nova UI. Critérios quantitativos de carga dependem de baseline controlado, não do tempo da máquina local desta avaliação.

## E. Plano incremental de entregas verticais

Escala relativa: **P** = localizada; **M** = vários componentes/contrato delimitado; **G** = domínio/concorrência/consultas e ponta a ponta. Não são semanas nem compromisso de prazo. O esforço total depende sobretudo de promoção explícita, resolução de sobreposição e cobertura. Fatiar incrementos G em PRs compatíveis, mantendo uma jornada demonstrável a cada entrega.

### 0. Registrar contrato aprovado e fechar decisões — P/M

- **Objetivo/escopo:** congelar as referências E.2/E1-A, resolver D1–D4 da seção G e definir dados sintéticos de aceite. Esta avaliação é o insumo; não repetir exploração visual.
- **Reuso/alterações:** documentação do UX Lab, A09/A10/A16; documentar intenção de importação, estado antigo, retenção/acesso e matriz de versões. Sem nova infraestrutura.
- **Dependências/riscos:** aprovação da estratégia pelo proprietário; risco de confundir autorização desta avaliação com implementação.
- **Aceite funcional/UX:** contratos distinguem conversão, documento e importação; nenhuma alteração silenciosa de UX, retenção ou semântica de saldo.
- **Verificação:** revisão conjunta produto/engenharia dos exemplos de repetição, conflito e carência; referências e decisões acessíveis a agentes futuros.

### 1. Carteira → empresa → Movimentações → origem → retorno — M

- **Objetivo/escopo:** primeira fatia navegável em preview com dados reais sintéticos já disponíveis; escritório/empresa claros, carteira com acesso direto, Financeiro entra em Movimentações sem dashboard.
- **Reuso/alterações:** A01/A02/A08/A14 e allowlist de retorno; substituir composição de carteira/entrada financeira, criar estado de consulta por empresa e controle de UI. Sem alterar ingestão ainda.
- **Dependências/riscos:** etapa 0; uso apenas de fontes canônicas existentes na fatia de consulta. A interface não deve anunciar saldos/relatórios ou importação V2 ainda ausentes. Não liberar para onboarding V2 até etapa 2.
- **Aceite funcional:** abrir empresa, consultar linhas autorizadas, abrir original, voltar; URL/reload/back preservam recorte; troca de empresa não conserva conta/seleção inválida nem mostra dados anteriores.
- **Aceite UX:** navegação E.2 e tabela/entrada E1-A, foco/teclado, valores alinhados; Menu só mobile; nenhum calendário intermediário ou menu futuro vazio. Aceite parcial declarado, sem marcar E1-A completo.
- **Testes:** componentes de shell/carteira/retorno e Playwright desktop/mobile com duas empresas, origem e consulta vazia/indisponível; comparação visual das telas entregues.

### 2. Converter → revisar → baixar ou confirmar importação → consultar — G

- **Objetivo/escopo:** independência real do conversor, reutilização da revisão e aproveitamento explícito no Financeiro; incluir o início pelo Financeiro com retorno ao contexto original.
- **Reuso/alterações:** A03/A04/A09/A10/A13; prévia, comando/recibo, intenção por documento e guard em todos os caminhos automáticos; cadastro mínimo de conta/empresa na prévia; retorno sem nova conversão. Entregar em PRs de contrato aditivo, comando e UI integrados no preview.
- **Dependências/riscos:** etapa 1 e D1/D2/D3; risco alto de adoção acidental, concorrência, histórico e repetição. Esta etapa precede relatórios avançados.
- **Aceite funcional:** download independente não cria `bank_movements` para documento V2; confirmar importa a versão revisada uma vez; retry conserva resultado; conflito não importa estado desatualizado; origens já canônicas permanecem preservadas; nenhum consumo de nova conversão para importar.
- **Aceite UX:** mesmo revisor nas duas entradas; prévia informa destino/contagens/saldos disponíveis/repetidos/exclusões e permite correção sem cadastros complexos; terminar conversão sem Financeiro é evidente; retorno não exige percorrer módulos.
- **Testes:** cenários 1–7 e 14, SQL real multiprocesso, crash nos pontos de barreira/commit/artefato, API real e exportações da mesma revisão, worker/refresh/identificação respeitando consentimento, Playwright e prévia mobile.

### 3. Receber/organizar documentos → preparar extrato → consultar origem — M/G

- **Objetivo/escopo:** Documentos transversal e contextual E.2, com apoio/genéricos disponíveis sem gerar movimentos; extrato não incorporado usa a mesma preparação.
- **Reuso/alterações:** A06/A07/A11/A13/A16; adaptar pesquisa global/paginação, estados de importação e upload sem processamento obrigatório, usando storage/ACL/retenção existentes. Preservar pacote ZIP como ação disponível.
- **Dependências/riscos:** etapa 2 para incorporar; cadastro mínimo sem empresa é permitido. Resolver formatos do recebimento sem inventar suporte a arquivo arbitrário; risco de cobrar/processar apoio indevidamente.
- **Aceite funcional:** sem identificação permanece acessível; corrigir tipo/empresa com auditoria; abrir/baixar original; filtrar escritório/empresa/período; apoio não altera movimentos/saldos; extrato abre registros da própria fonte.
- **Aceite UX:** documentos não são fila obrigatória de pendências; pesquisa/lista profissional, ações condizentes com destino; extrato importado é visão contextual, não cadastro duplicado.
- **Testes:** cenários 11–13/16/17, paginação vazia com continuação, dois proprietários, expiração, original/partes/ZIP, correção de identificação e Playwright.

### 4. Consulta profissional completa de Movimentações — G

- **Objetivo/escopo:** produtividade E1-A com intervalo, várias contas, pesquisa/filtros, colunas, ordenação, agrupamentos, seleção e exportação; detalhe preserva trabalho.
- **Reuso/alterações:** A08/A09/A12/A13; ampliar consultas/DTOs e mapear campos comprovados; compartilhar predicados de escopo entre tabela/totais/exportação. Compor detalhe/editor sem segunda escrita.
- **Dependências/riscos:** etapas 2/3 e contratos D.4; risco de totais limitados à página, mistura de moedas ou campos inferidos indevidamente. Preferências não persistem payload financeiro.
- **Aceite funcional:** consulta/exportação incluem todas as páginas do recorte; seleção por ID; correção mantém histórico e atualiza totais da versão; busca não altera saldo de posição; sinais/decimais exatos.
- **Aceite UX:** fidelidade à densidade E1-A, atalhos/teclado, colunas configuráveis, detalhe sem perder ordenação/filtros/seleção/rolagem quando ainda válidos; no celular manter acesso às colunas/ações sem sobreposição.
- **Testes:** cenários 7/8/11/14/17, filtros combinados e agrupamentos, exportação >100 linhas/seleção, falha/revogação durante exportação, fórmula maliciosa, consulta sob edição, comparação visual.

### 5. Contas e extratos importados com saldos/cobertura — G

- **Objetivo/escopo:** explicar saldos por conta e a disponibilidade dos extratos que os sustentam; acessar seus movimentos/originais.
- **Reuso/alterações:** A06/A08/A09/A11; projeção de blocos/períodos/saldos de origem, continuidade e divergências; Extratos importados como filtro sobre Documentos.
- **Dependências/riscos:** etapas 3/4; não inventar campos ausentes nem rejeitar arquivo legível por múltiplos meses. Risco de consolidar saldos de datas diferentes e cobertura presumida.
- **Aceite funcional:** inicial + fluxos reconcilia calculado quando aplicável; informado conserva valor/data; lacuna/sobreposição/conta não identificada não vira zero; conta abre recorte correspondente; várias páginas/blocos mantêm proveniência.
- **Aceite UX:** tabelas E1-A, datas e ressalvas junto dos valores, ação para documento/origem real, cobertura descrita apenas das contas/fontes disponíveis.
- **Testes:** cenários 4/6/9/12/15; multimoeda, multiconta, vários períodos, abertura mensal repetida, contador de páginas reiniciado, blocos OCR/nativos, lacunas e continuidade; Playwright/capturas.

### 6. Resumo mensal tabular → registros correspondentes — M/G

- **Objetivo/escopo:** vários meses com saldo inicial, entradas/saídas, transferências recebidas/enviadas, variação e saldo final; navegação para composição e exportação coerente.
- **Reuso/alterações:** consultas e evidências das etapas 4/5, A12/A13; agregação multimensal sem gráficos. Reusar pares comprovados; não converter heurística em certeza.
- **Dependências/riscos:** etapa 5 e decisão de evidência para transferências; risco de neutralizar um lado fora do recorte ou rotular fluxo bancário como resultado econômico.
- **Aceite funcional:** cada célula detalhável corresponde ao mesmo predicado/versão dos registros; saldos levam à composição de conta/data; moedas separadas e meses parciais explícitos; ausência não vira zero.
- **Aceite UX:** tabela E1-A legível/densa, um clique para componentes, retorno preservado, sem dashboard/gráficos ou associação obrigatória.
- **Testes:** cenários 8–10/15/17, transferências com duas/uma conta selecionada e datas em meses diferentes, estorno e duplicidade possível; comparar resumo, consulta e exportação.

### 7. Aceite integrado e rollout controlado — M

- **Objetivo/escopo:** liberar somente a experiência completa e aprovada, com compatibilidade, métricas e recuperação ensaiadas.
- **Reuso/alterações:** A18–A20, suíte browser/gate Free, runbooks de autoridade/retenção; completar observabilidade e roteiro de rollback da UI/importação.
- **Dependências/riscos:** etapas 1–6, decisões resolvidas, validação operacional de retenção e autorização específica para produção. Não vincular conclusão técnica a lançamento comercial automático.
- **Aceite funcional:** 18 cenários abaixo, migrations/rollback quando houver, dois proprietários, revisão concorrente e expiração aprovados; consultas/exports não divergem; Free e planos preservados.
- **Aceite UX:** comparação com referências fixas e observação de usuário nas jornadas, aceite explícito de produto; testes funcionais verdes não substituem esse aceite.
- **Testes:** suites completas, lints/tipos/build, API real, Playwright, visual, gates diferenciais Free/revisão, carga controlada, canário sintético e rollback após gravação. Não reduzir seleção/limiares para passar.

## Plano de validação rastreável

As bases listadas são **testes existentes a reaproveitar**, não prova de que os novos requisitos já passaram. U = unitário/domínio; I = integração PostgreSQL/HTTP real; P = Playwright; V = revisão visual e de interação.

| Nº | Cenário obrigatório / resultado esperado | Base e complemento proposto | Etapa |
| --- | --- | --- | --- |
| 1 | Converter e baixar OFX sem cadastrar empresa; nenhum movimento V2 incorporado. | A03/A04; `batch-upload-service.test.ts`, `http-workspace-repository.test.ts`; I para ausência SQL e P do Lab adaptado. | 2 |
| 2 | Revisar e importar os mesmos dados sem reconversão. | `test_canonical_receipt_recovery.py`, testes do controller; I: versão/exportação/recibo iguais e nenhum job novo; P/V. | 2 |
| 3 | Iniciar na empresa e retornar à consulta após importar. | `review-return.test.ts`, `smoke_document_preparation.py`; P: empresa, conta, intervalo, busca e rolagem. | 2 |
| 4 | Várias empresas/contas no mesmo lote, destino correto por evidência. | `test_financial_center.py`, `test_received_statements.py`; I/P com conta desconhecida e contexto conflitante. | 2/5 |
| 5 | Reimportar sem duplicar ou sobrescrever revisão. | `test_identical_reimport_reuses_review_and_original_retention`; I: novo endpoint, mesmo/novo lote, requisições concorrentes e recibo após timeout. | 2 |
| 6 | Sobreposição explícita, sem somar duas vezes ou apagar repetição legítima. | `test_uncertain_cross_document_duplicates_are_explicit_not_merged`; U/I/P para política aprovada, intervalos e complementos. | 2/5 |
| 7 | Corrigir antes da confirmação, invalidar prévia desatualizada. | `test_review_command_service.py`, `test_canonical_movements_postgres.py`; I/P de duas sessões, CAS, inclusão/exclusão e versão. | 2/4 |
| 8 | Movimentos e totais correspondem ao recorte integral. | `financial-center-service.test.ts`, `test_financial_center.py`; U/I para filtros/grupos/seleção e >1 página; P/V. | 4/6 |
| 9 | Contas com saldos consistentes e datas explícitas. | A09 e testes de blocos/períodos; U/I/P para calculado/informado, falta de saldo, multimoeda e datas diferentes. | 5 |
| 10 | Célula do resumo abre exatamente sua composição. | Roteiros `finance.spec.ts`/`integrated.spec.ts`; U/I de predicado compartilhado, P de drill-down/retorno, V. | 6 |
| 11 | Movimento abre original/página autorizada e retorna. | `smoke_financial_center.py`, testes PDF/review-return; I de acesso/expiração, P de detalhe e PDF. | 1/3/4 |
| 12 | Documento abre movimentos da própria fonte, inclusive alias repetido. | `test_received_statements_http.py`, A06/A10; I/P com fonte multi-mês/multiconta e ausência explícita. | 3/5 |
| 13 | Notas/comprovantes/genéricos não geram movimento indevido. | `test_office_documents.py`, `test_document_conference.py`; I: contagem/valor SQL inalterados e upload sem conversão; P/V. | 3 |
| 14 | Alternar empresa preserva contexto válido sem vazamento. | `test_two_tenants_and_other_client_rows_never_enter_totals`, `review-return.test.ts`; P de resposta atrasada, seleção e cache entre empresas/usuários. | 1/2/4 |
| 15 | Cobertura parcial/indisponibilidade explícita; sem zero fictício. | `test_documented_no_activity_is_distinct_from_unknown_coverage`, testes de fontes suspensas/multimoeda; U/I/P/V dos novos saldos e ações. | 5/6 |
| 16 | Retomar dentro do prazo; carência/renovação/expurgo corretos. | `test_document_retention.py`, `test_document_retention_postgres.py`, `test_document_retention_backfill.py`; I/P conforme D4, sem ressurreição. | 3/7 |
| 17 | OFX/CSV/XLSX/lote/ZIP preservados e consulta exportada integralmente. | `test_office_documents.py`, testes de artefatos canônicos; I: versões, exclusões, fórmulas/nomes, expiração e download real; P. | 2–7 |
| 18 | Free preservado em funcionalidade/qualidade/experiência/desempenho. | `scripts/free_converter_guard.py`, `check_pdf_compatibility.py`, `check_review_compatibility.py`, `test_free_converter_guard.py`; suites e baseline controlado sem afrouxar thresholds. | Todas/7 |

Complementos obrigatórios: transferência interna, estorno/storno e possível duplicidade quando a lógica de conciliação/agregação for tocada; extração de múltiplos blocos, abertura mensal repetida, paginação reiniciada e proveniência em nativo/OCR; expiração durante leitura/exportação; confirmação concorrente e recuperação após crash; versão/retorno após revisão; dois proprietários e IDs cruzados; consulta útil sem categoria e sem associação.

Para API alterada, subir aplicação local com dados sintéticos e validar chamadas HTTP reais de upload/conversão, prévia/confirmação/replay, consulta, report/download e caminhos 400/403/404/409/503 aplicáveis. A regra histórica cita `POST /analyze`; esse endpoint está desativado (405) na base, conforme runbooks/testes existentes. Preservar a recusa e usar `POST /convert` e o lote PRO para o caminho positivo, mais `GET /report/{analysis_id}` e ID inexistente. Não reativar API histórica para satisfazer o roteiro antigo.

### Aceite visual e Product Design

Fixar SHA, rota, estado dos dados, viewport, navegador e cenário das capturas. Usar as referências E.2 para carteira/conversor/documentos/prévia/revisão/escopo e E1-A para movimentos/contas/resumo/extratos. Compor as diferenças já decididas no pedido: entrada em Movimentações, ausência de E1-B/D e resumo sem gráficos. Comparação visual com dados equivalentes, mascarando apenas campos voláteis; nunca ocultar avisos/totais para obter imagem semelhante.

Desktop 1440×1000 e celular equivalente ao projeto Playwright do Lab são pontos iniciais; validar também janela estreita, zoom e navegação por teclado. Revisar densidade, alinhamento monetário, altura do cabeçalho, foco, acessibilidade de filtros/colunas, diálogo de prévia com confirmação visível e Menu oculto no desktop. Registrar diferenças deliberadas e obter aprovação se alterarem experiência significativa. Capturar screenshot não constitui, por si, comparação visual aprovada.

Roteiro de usuário: converter/baixar sem empresa; reaproveitar revisão no Financeiro; iniciar importação na empresa; localizar um pagamento e sua origem; explicar um mês parcial; voltar sem reconstruir filtros. Medir erros de interpretação, perda de contexto e necessidade de suporte. Fluxo futuro: experimentação no Lab → protótipo → aprovação UX → avaliação técnica → implementação → validação funcional/visual → aceite final. O código produtivo não é ambiente de experimentação de novos desenhos.

Revisar copy em toda a jornada, incluindo erros de API. Exemplo real a corrigir na implementação: o 403 financeiro menciona “movimentos canônicos”; traduzir o direito disponível e o próximo passo real após resolver D4. Não escrever mensagem de indisponibilidade como erro certo de todas as transações. Avisos financeiros devem mostrar impacto/recorte e ação cujo destino foi validado. Não prometer recuperação nem pedir novo upload por padrão.

## F. Proposta de reorganização no Linear

**Nenhuma alteração feita no Linear.** Os estados abaixo são os consultados em 30/11/2026. Status concluído não foi usado como prova de capacidade; status aberto também não foi interpretado como ausência de código.

| Atividade / estado consultado | Proposta de tratamento, sujeita a aprovação |
| --- | --- |
| [OFX-79](https://linear.app/ofxsimples/issue/OFX-79) — In Progress | Preservar marco/histórico do Escritório V1. Organização/revisão/entrega são reutilizadas; ZIP deixa de ser objetivo central e nome comercial permanece PRO. Relacionar nova atividade principal, sem cancelar/renomear automaticamente a anterior. |
| [OFX-81](https://linear.app/ofxsimples/issue/OFX-81) — Done | Reutilizar cliente/mês/verificação e contexto (A02/A06/A07). Complementar em novas atividades de apresentação; não reabrir a entrega concluída por mudança de UX. Mês documental não comprova cobertura financeira. |
| [OFX-82](https://linear.app/ofxsimples/issue/OFX-82) — Done | Reutilizar prévia/ZIP/manifesto e proteções (A13). Manter exportação documental como capacidade secundária, sem removê-la. |
| [OFX-83](https://linear.app/ofxsimples/issue/OFX-83) — In Progress | Continuam válidos piloto/aceite, operação de retenção, suporte/custos. Reavaliar roteiro comercial após aprovação da UX; não mudar preço/cota/condições nem declarar piloto pago concluído. |
| [OFX-80](https://linear.app/ofxsimples/issue/OFX-80) — Done | Gate histórico útil; esta avaliação complementa a base nova e a referência E.2/E1-A, sem sobrescrever conclusões históricas. |
| [OFX-64](https://linear.app/ofxsimples/issue/OFX-64) — Done | Decisão arquitetural permanece válida; não reabrir escolha de fonte única SQL. |
| [OFX-68](https://linear.app/ofxsimples/issue/OFX-68), [OFX-69](https://linear.app/ofxsimples/issue/OFX-69) — In Progress; [OFX-70](https://linear.app/ofxsimples/issue/OFX-70) — Done | Código de comandos, SQL e adapters efetivamente encontrado (A04/A09/A10). Reutilizar e complementar promoção/consentimento; separar eventuais gates operacionais pendentes de implementação já integrada. Não encerrar status por inferência. |
| [OFX-54](https://linear.app/ofxsimples/issue/OFX-54) — In Progress; [OFX-22](https://linear.app/ofxsimples/issue/OFX-22) — Backlog | Bootstrap/upload/lotes estão presentes (A03/A05/A14). Propor reconciliação de escopo/evidências; não recriar lote porque issue está aberta. |
| [OFX-33](https://linear.app/ofxsimples/issue/OFX-33), [OFX-57](https://linear.app/ofxsimples/issue/OFX-57), [OFX-58](https://linear.app/ofxsimples/issue/OFX-58) — Done | Reutilizar workspace, autosave, PDF e correções. Novas tarefas adaptam jornada, não reimplementam o revisor. |
| [OFX-23](https://linear.app/ofxsimples/issue/OFX-23), [OFX-62](https://linear.app/ofxsimples/issue/OFX-62) — Backlog; [OFX-24](https://linear.app/ofxsimples/issue/OFX-24) — In Progress | Reconhecimento, catálogo e organização já existem. Carteira E.2 supera detalhes visuais antigos de KPIs/pendências; preservar regras de identidade e histórico, propor complemento específico. |
| [OFX-59](https://linear.app/ofxsimples/issue/OFX-59) — In Progress | Reutilizar recorte entregue de apoio/segmentação/vínculos; separar associação avançada futura do recebimento sem processamento e consulta inicial. |
| [OFX-65](https://linear.app/ofxsimples/issue/OFX-65), [OFX-74](https://linear.app/ofxsimples/issue/OFX-74) — Backlog | Calendário/lista e leitura real foram encontrados (A08), apesar do status. A entrada por calendário e menus futuros são superados pela decisão atual; reaproveitar serviço/segurança/origem, criar escopo E1-A em novas atividades. |
| [OFX-76](https://linear.app/ofxsimples/issue/OFX-76) — Backlog | Ordenação/origem continuam relevantes. Na consulta, ordenação escolhida pelo usuário deve coexistir com referência/ordem original no revisor/exportador; complementar critérios, sem modificar FITID/ordem original silenciosamente. |
| [OFX-73](https://linear.app/ofxsimples/issue/OFX-73) — Backlog | Aproveitar investigação de identidade, sobreposição, recuperação e limites de domínio. Não usar todo o escopo de lançamentos independentes/conciliação como pré-requisito da consulta E1-A. |
| [OFX-66](https://linear.app/ofxsimples/issue/OFX-66) — Backlog | Continua necessária para histórico financeiro além da origem/custos/margem. Considerar guarda paga implementada; não pressupor apenas 24h nem aprovar retenção permanente nesta proposta. |
| [OFX-67](https://linear.app/ofxsimples/issue/OFX-67) — In Progress | Manter gates Free e ensaio controlado. Notas antigas de scanner/PR não comprovam estado operacional atual; conferir na liberação sem apagar histórico. |
| [OFX-78](https://linear.app/ofxsimples/issue/OFX-78), [OFX-25](https://linear.app/ofxsimples/issue/OFX-25), [OFX-61](https://linear.app/ofxsimples/issue/OFX-61), [OFX-30](https://linear.app/ofxsimples/issue/OFX-30) — Backlog | Conciliação completa, fechamento ampliado e equipes ficam fora desta evolução inicial; não cancelar nem tornar bloqueadores gerais da consulta. Preservar capacidades existentes em uso. |
| [OFX-20](https://linear.app/ofxsimples/issue/OFX-20), [OFX-26](https://linear.app/ofxsimples/issue/OFX-26), [OFX-28](https://linear.app/ofxsimples/issue/OFX-28), [OFX-72](https://linear.app/ofxsimples/issue/OFX-72) — Backlog | Oferta/degustação/funil/piloto permanecem separados; demos sintéticas não constituem direito financeiro real. Sem alterações comerciais neste trabalho. |

### Atividade principal proposta, ainda não criada

**Título:** OFX Simples PRO — Evolução da experiência integrada conforme UX Lab E.2 + E1-A.

**Objetivo:** incorporar a UX aprovada no PRO existente, preservando conversor independente, autoridade única, revisão, documentos, exportações e regras comerciais, com Financeiro iniciado em Movimentações e importação explícita. Referência: este relatório, SHAs do Lab e matriz B.

**Aceite da principal:** jornadas 1–18 e visual aprovados; ausência de dashboard/E1-B/D; nenhum movimento novo incorporado por simples conversão V2; mesma revisão para download/importação; tabela/contas/resumo/cobertura consistentes; origem bidirecional; retenção/acesso honestos; Free preservado; rollback ensaiado. Produção depende de autorização própria.

**Filhas propostas** (rótulos provisórios, sem inventar números OFX):

| Chave | Título / escopo | Dependências |
| --- | --- | --- |
| V2-0 | Registrar contrato de UX, consentimento e compatibilidade aprovados | Aprovação da estratégia; D1–D4 |
| V2-1 | Carteira e contexto de empresa com entrada direta em Movimentações | V2-0; reuso OFX-23/62/74 |
| V2-2a | Prévia e confirmação idempotente da importação sobre resultado revisado | V2-0/1; reuso OFX-68/69/70 e recuperação |
| V2-2b | Conversor independente e importação contextual com mesmo revisor/retorno | V2-2a; OFX-33/54/22 |
| V2-3 | Documentos transversais/contextuais, recebimento sem conversão e origem bidirecional | V2-2; OFX-59/81/82 |
| V2-4 | Movimentações E1-A: consulta, detalhe, seleção e exportação integral | V2-2/3; OFX-74/76 |
| V2-5 | Contas, extratos importados e cobertura por conta/bloco | V2-3/4; decisão de sobreposição |
| V2-6 | Resumo mensal tabular com transferências comprovadas e drill-down | V2-5 |
| V2-7 | Aceite integrado funcional/visual, preview, canário e rollback | V2-1–6; OFX-67/66/83 conforme gates pertinentes |

Copiar para cada filha os critérios/riscos/testes da seção E; preservar links de dependência/histórico das anteriores. Propor a reorganização ao proprietário antes de criar/alterar atividades. Não usar “Done” de tarefa nova para encerrar automaticamente atividade histórica mais ampla.

## G. Decisões pendentes

| ID | Decisão necessária | Recomendação concreta | Bloqueia |
| --- | --- | --- | --- |
| D1 | Transição de adoção automática para consentimento explícito sem segunda autoridade | Novos documentos V2 só criam movimentos SQL após confirmação; resultado de conversão permanece revisável/downloadável; adaptar recuperação/guards e registrar intenção no servidor. Não adotar “movimentos invisíveis” por efeito técnico. | Contrato e etapa 2 |
| D2 | Tratamento dos documentos já canônicos e usuário atual | Preservar IDs/autoridade/correções e disponibilidade atual; indicar compatibilidade sem inventar consentimento retroativo; não excluir/ocultar dados existentes automaticamente. | Coorte e migração da etapa 2 |
| D3 | Sobreposição e diferenças de saldo na importação | Na primeira fatia, conservar fonte e revisão, impedir incorporação ambígua com motivo e acesso aos originais. Definir resolução explícita de sobreposição/complementos antes de consolidar. Não exigir saldo/cabeçalho opcional nem inventar ajuste para fechar diferença. | Casos 6/9/15; importação e saldos |
| D4 | Consulta financeira durante carência e após expiração da origem | Documentos seguem guarda atual; decidir se Central pode ler na mesma carência, pois código atual exige plano ativo. Sem histórico financeiro além da política vigente até decisão OFX-66. | Promessa de retomada e rollout financeiro |
| D5 | Correção de empresa/conta em análise já canônica | Prévia resolve destino antes da nova adoção; já importados exigem comando versionado e invalidação de vínculos, não CRUD documental direto. Aprovar escopo de correção sem ampliar permissões. | Reassociação após importação |
| D6 | Categorias/contrapartes e evidência de transferências | Expor o disponível com origem/estado; categorias não são classificação contábil; transferências só segregadas com evidência adequada ao recorte. Não copiar dados fictícios ou regra fiscal como fato bancário. | Campos completos e resumo |
| D7 | Formatos do recebimento documental sem conversão | Definir allowlist e limites a partir dos formatos seguros já suportados; armazenar apoio/genérico sem exigir leitura bancária. Não construir importador genérico de planilhas. | Etapa 3 |
| D8 | Funcionalidades existentes fora da nova navegação | Ocultar placeholders; manter exportações e rotas usadas por usuários atuais. Mapear uso antes de remover capacidades fiscais/conferência/trabalhos; retirada exige aprovação. | Corte final da UI |
| D9 | Adoção da estratégia, plano e reorganização Linear | Aprovar C, referências fixas e entregas verticais; manter Lab independente. Sem aprovação, o resultado permanece planejamento. | Início da implementação |

Não é necessário rediscutir decisões já explícitas: sem dashboard/gráficos/E1-B/D, Financeiro inicia Movimentações, conversor independente, mesmos parsers/regras financeiras Free/PRO, nome comercial PRO, sem mudança de preço/plano ou produção. Esforço/calendário, volume de piloto e metas de desempenho devem ser dimensionados com dados; não são compromissos desta avaliação.

## H. Recomendação de início

Após aprovar a estratégia e registrar as decisões da etapa 0, iniciar **V2-1: carteira → empresa → Movimentações → origem → retorno** em preview. É pequena o suficiente para avaliar navegação/contexto e reutilização real, sem esperar todos os relatórios. O segundo corte deve ser V2-2a/2b, com a importação explícita e o conversor independente: ele resolve o maior descompasso de domínio antes de expandir consultas.

Registrar este relatório como contrato técnico da evolução e as referências fixas do Lab como contrato de experiência. Nas futuras PRs, identificar a fatia, cenários cobertos, comparação visual, copy/API revisadas, compatibilidade e rollback. Experiências novas voltam ao UX Lab para aprovação; não adaptar silenciosamente a UX às limitações atuais do software.

## Validação desta avaliação

Execuções em 30/11/2026, sobre a base examinada, sem alterar implementação ou testes. **Estes resultados verificam a base e o comportamento demonstrativo do Lab; não validam a implementação futura nem constituem aprovação de UX.**

| Verificação executada | Comando / ambiente | Resultado |
| --- | --- | --- |
| Backend completo | `& .\scripts\test-backend.ps1`, fora do sandbox, Python do venv; seleção completa e quantidade de processos escolhida pelo runner | **5.776 passed, 171 skipped, 2 xfailed, 3 warnings**, em 925,04 s de pytest. Runner: exit code 0, 938,081 s. |
| Ruff | `backend\venv\Scripts\python.exe -m ruff check backend` | **All checks passed!** |
| Texto e navegação públicos | Python do venv com `scripts/lint_frontend_text.py` e `scripts/lint_frontend_navigation.py` | Ambos passaram. |
| PRO lint e TypeScript | Em `pro`: `npm.cmd run lint` e `npm.cmd run typecheck` | Ambos exit code 0; lint com três avisos preexistentes de variável `_` não utilizada em `pro/public/privacy-consent.js` (linhas 44, 70 e 83). |
| PRO testes unitários/componentes | Node 24.21.0; `node node_modules/vitest/vitest.mjs run --maxWorkers=1 --no-file-parallelism`, em `pro` | **538 passed, 83 files passed**, 152,45 s, na repetição completa. Ocorrência transitória anterior detalhada abaixo. |
| UX Lab unitário | Worktree isolada no commit E.2, Node 24.21.0; `node node_modules/vitest/vitest.mjs run --maxWorkers=1 --minWorkers=1` | **31 passed, 4 files passed**, 2,92 s. |
| UX Lab lint/encoding | Na mesma worktree: ESLint e `scripts/check-encoding.mjs` | Passaram; UTF-8/mojibake sem problema. |
| UX Lab navegação E.2/E1-A | Playwright: `test tests/integrated.spec.ts tests/finance.spec.ts --config playwright.config.ts --grep 'E2:|E1-A:|E1:' --grep-invert capturas --reporter=line`, com Node 24 e `CI=true` | **38 passed (2,9 min)**: 19 jornadas desktop e 19 em celular emulado, um worker. Inclui conversor independente, revisão/importação, repetição sem duplicação, rastreabilidade e contexto. |
| Evidência visual | Inspeção das capturas existentes: Clientes E.2 desktop, Movimentações E1-A desktop, prévia E.2 desktop/mobile e Movimentações E.2 desktop | Referências observadas, sem afirmar comparação automática por pixels entre produção e Lab. As capturas não foram regeneradas nesta avaliação. |
| Documento e fontes frontend | Verificação de 77 links locais, leitura UTF-8, busca por sequências comuns de mojibake e `git diff --check` | Links locais válidos; nenhum mojibake real encontrado. Três ocorrências na palavra demonstração escrita em maiúsculas, nos arquivos PRO, foram conferidas como português correto. Nenhuma correção funcional foi necessária. |

Limites e ocorrências da execução:

- Dos **171 skips do backend**, 165 exigem PostgreSQL descartável/isolado, cinco exigem builds PRO locais com as flags correspondentes e um exige Tesseract. Não foram configurados banco ou builds para esses cenários nesta avaliação documental. Os dois xfails são lacunas conhecidas dos casos sintéticos: prefixo de data ISO e inferência que escolhe a coluna de débito zerada. Os três avisos são deprecações de lifespan/on_event e integração HTTPX/Starlette.
- O runner escolheu um processo, considerando 769 MiB disponíveis. Evidência local em `tmp/test-runs/20261130T171954Z-c4e1091e/{run.json,junit.xml}`. Confirmada a remoção da pasta temporária exata `C:\Users\erica\AppData\Local\Temp\gettdone-pytest-run-6lk8b0a6`; relatórios locais não são versionados neste PR.
- O Node padrão da máquina, 21.7.3, falhou ao iniciar Vitest por incompatibilidade de `styleText`; nenhum teste havia executado nessa tentativa. As execuções válidas utilizaram o Node 24.21.0 já disponível localmente, compatível com a versão principal usada no CI, sem alterar dependências ou configuração do projeto.
- A primeira suíte completa do PRO com Node 24 terminou com **537 passed / 1 failed** em 83 arquivos: timeout de 2.500 ms aguardando `Salvo` em `workspace-screen.test.tsx:629`. A repetição do arquivo completo, mantendo os mesmos testes e tempos limite, passou: **20 passed**, 17,42 s. A repetição posterior da suíte completa também passou: **538 passed**, 152,45 s. A ocorrência permanece registrada; não houve mudança de implementação para tratá-la.
- Não há mudança de API ou conciliação neste PR; a validação manual de novos endpoints HTTP é **não aplicável**. As chamadas reais, regressões financeiras e validações SQL necessárias às futuras entregas estão especificadas na seção E. Nenhuma migração, acesso à produção, alteração de retenção ou atualização do Linear foi executada.
