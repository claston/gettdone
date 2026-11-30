# PRO V2 — Contrato aprovado e primeira jornada real

30/11/2026 · America/Sao_Paulo. Evolução do **OFX Simples PRO**; V2 é identificação interna. Estratégia C híbrida aprovada após a [avaliação do PR #647](https://github.com/claston/gettdone/pull/647). Este documento incorpora a aprovação posterior do responsável pelo produto e prevalece sobre as decisões pendentes daquele parecer.

## Autorização desta entrega

Implementar **V2-0 e V2-1**: registrar contratos e entregar carteira → empresa → Movimentações → origem → retorno, com API/PostgreSQL reais e dados sintéticos em ambiente isolado. Não alterar ingestão, adoção canônica, retenção, planos/preços/cotas, Free, parsers/OCR ou produção. V2-2a e posteriores exigem nova aprovação. Não apresentar a importação V2 como concluída.

## Referências de UX que orientam a implementação

| Referência fixa | Aplicação |
| --- | --- |
| [E.2, commit 79a7dbb](https://github.com/claston/gettdone/tree/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01) · [capturas](https://github.com/claston/gettdone/blob/79a7dbbfa22e5422421881fecec06e72e6d63abf/ux-lab/experiment-01/docs/SCREENS-E2.md) | Carteira tabular, navegação escritório/empresa, conversor independente, organização documental e integração. |
| [E1-A, commit e01b96e](https://github.com/claston/gettdone/tree/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01) · [capturas](https://github.com/claston/gettdone/blob/e01b96e5b91b8867bdcf39eb4218210f7f07eef2/ux-lab/experiment-01/docs/SCREENS-E1.md) | Entrada direta em Movimentações, tabelas densas, valores alinhados, consultas de contas/resumo/extratos, filtros e origem. |

Escritório: Clientes / Conversor / Documentos. Empresa: Financeiro / Documentos / Conversor independente. Financeiro inicia Movimentações, sem dashboard intermediário. E1-B/gráficos, calendário como entrada e central de associações D não compõem a nova experiência. Não exibir menus futuros vazios ou ações sem contrato implementado. Na fatia atual, somente Movimentações aparece como consulta financeira; contas/resumo/extratos ganham navegação quando suas entregas existirem.

O Lab continua independente. Sequência de Product Design: experimentar → prototipar → aprovar UX → avaliar tecnicamente → implementar → validar comportamento e visual → aprovar a experiência. Diferenças devem ser explicitadas, nunca usadas para redesenhar silenciosamente a referência. Testes aprovados não constituem aprovação visual.

## Decisões D1–D9 aprovadas e limites

| Decisão | Contrato |
| --- | --- |
| D1 — autoridade e aceitação | Documento de origem, dados preparados e registros incorporados possuem ciclos distintos. Persistência técnica não significa incorporação. Somente confirmação explícita autoriza novos dados V2 no Financeiro. Arquitetura B, CAS, histórico e recuperação precisam ser preservados também na preparação. A representação física ainda será decidida antes de V2-2a. |
| D2 — compatibilidade | Preservar IDs, correções, histórico, autoridade e disponibilidade existentes. Registrar origem no fluxo anterior quando necessário, sem inventar confirmação retroativa, ocultar ou excluir automaticamente dados já incorporados. |
| D3 — sobreposição | Bloquear conservadoramente apenas a incorporação ambígua; manter documento, conversão, revisão e download. Distinguir bytes idênticos, movimento comprovadamente existente, intervalo sobreposto, suspeita e repetição legítima. Data/valor/descrição não comprovam duplicidade. |
| D4 — retenção | Manter política paga vigente; direção aprovada: leitura/exportação na carência autorizada, sem escrita. Distinguir original, resultado temporário, financeiro e evidência/histórico. Expirar resultado não implica excluir automaticamente Financeiro; guarda financeira permanente não foi aprovada. Free/trial preservados. Ajustes de entitlements/expurgo não pertencem a V2-1. |
| D5 — identificação | Antes da incorporação, corrigir na preparação. Depois, usar operação financeira versionada/auditada com avaliação de vínculos, saldos e origem; nunca mover silenciosamente dados entre empresa/conta ou entre proprietários. |
| D6 — semântica | Entrada bancária não é receita, saída não é despesa, variação não é lucro. Revisão/incorporação não são conciliação. Categorias/contrapartes/transferências exigem evidência e contexto de contas selecionadas. |
| D7 — formatos | Começar por formatos seguros suportados; apoio pode existir sem conversão bancária. Não construir importador genérico de planilhas nesta etapa. |
| D8 — compatibilidade de UI | Preservar implementações/dados/rotas usadas. Funcionalidades fora da nova navegação não são apagadas. Retirada definitiva exige avaliação específica. |
| D9 — estratégia | Alternativa C e entregas verticais aprovadas. Autorização atual limitada a V2-0/V2-1 e atualização do Linear. Sem rollout em produção. |

Direção futura: Financeiro poderá receber entrada manual, planilhas estruturadas, obrigações, balancetes, consultas e informações fiscais. Cada informação deve preservar seu significado: balancete não gera movimento bancário; obrigação a pagar não equivale a pagamento. Não antecipar tabelas/serviços/abstrações dessas capacidades agora.

## Contrato da futura incorporação explícita

Não incorporam novos dados V2: upload, leitura PDF/OFX/CSV/XLSX, conclusão de processamento, identificação de empresa/conta, associação/organização, revisão/correção, confirmação documental, download, refresh, reprocessamento, worker ou retry.

A prévia deve apresentar destino, origens, período, quantidade e saldos disponíveis, novos, comprovadamente existentes, possíveis duplicidades/sobreposições, divergências e exclusões motivadas. Permitir corrigir identificação ou voltar à revisão, sem exigir edição de cada linha adequada. Confirmar exatamente a versão exibida; qualquer alteração posterior invalida a prévia.

O recibo precisa registrar ator, instante, empresa/conta, fonte, versão incorporada, quantidade efetiva, exclusões/motivos e identificador idempotente. Uma repetição retorna o mesmo resultado; duas confirmações concorrentes não duplicam movimentos. Uma nova revisão não pode ser aceita usando a confirmação de versão antiga.

Depois da incorporação, edição financeira é explícita e usa a mesma autoridade SQL, CAS e auditoria. Se o revisor também operar nessa autoridade, sua interface deve contextualizar a alteração financeira. Reprocessamento produz candidato comparável, sem sobrescrever movimentos, classificação, vínculos ou conciliação. Correção do candidato não atualiza implicitamente o incorporado. Não criar sincronização bidirecional de fontes editáveis. O comparador completo pode vir depois, mas a proteção contra sobrescrita é pré-requisito inicial.

## Caminhos de adoção e acoplamentos encontrados

Inventário conferido no código de `main` usado como base (`1a625fa8`); **nenhum destes caminhos foi modificado nesta entrega**.

| Caminho / evidência | Efeito atual e obrigação futura |
| --- | --- |
| [PostgresConversionBatchRepository](../backend/app/adapters/conversion/postgres_batches.py), `_transition` → `canonical_completion`; [dependencies](../backend/app/dependencies.py), `CANONICAL_PRO_COMPLETION_ENABLED` | Completar job pode executar a adoção dentro da transação. A futura proteção precisa estar no backend e persistir para retries, não apenas na UI. |
| [CanonicalCompletion](../backend/app/application/canonical_pro.py), `__call__` | Consulta coorte/plano/contexto, identifica no mesmo commit, cerca o legado e chama `repo.ingest`. Também reutiliza autoridade de bytes idênticos por proprietário/cliente e possui shadow com rollback. Preservar distinção entre shadow sem persistência, preparação técnica e aceitação financeira. |
| `CanonicalCompletion.resume` + [conversion_lambda](../backend/app/workers/conversion_lambda.py) | Recupera marcador persistido e volta a `mark_completed`; retry pode reencontrar a conclusão. O contrato de aceitação deve sobreviver ao crash e ser respeitado nesse caminho. |
| [ConversionJobExecutor](../backend/app/application/conversion/conversion_job_executor.py) e worker Lambda | Processamento de PDF e formatos estruturados conclui pelo repositório configurado. A proteção não pode depender da extensão ou do tipo de parser. |
| [ReceivedStatements](../backend/app/application/received_statements.py), `confirm` / `sync` → `_recover_movements` | Confirmar identificação e atualizar recebimentos podem chamar recuperação tardia. `receive` organiza identidade/conta; a adoção acontece pelo completion ou pela recuperação subsequente. Não confundir essas responsabilidades. |
| [CanonicalReceiptRecovery](../backend/app/application/canonical_receipt_recovery.py), `recover` → `import_legacy` | Lê resultado retido/corrigido sob `legacy_guard`, valida, cerca a escrita antiga e promove sem reconversão. Há caminho de retomada. Reutilizar a segurança, subordinando futura aceitação à intenção explícita/versionada. |
| [rotas de recebimentos](../backend/app/routers/received_statements.py) | `POST /api/pro/receipts/refresh` e confirmação documental de identidade chegam aos caminhos anteriores quando a recuperação está habilitada. GET da carteira não é prova de consentimento. |
| [document_preparation](../backend/app/routers/document_preparation.py), `preparation(... automatic=True)` | Pode associar identidade/contexto por evidência; nesta função não foi encontrado `ingest` direto. A identificação pode habilitar uma adoção posterior por outro caminho. Deve permanecer preparação, sem consentimento implícito. |
| [pro_organization](../backend/app/routers/pro_organization.py) e [OrganizationService](../backend/app/application/pro_organization.py) | CRUD/contexto não é comando de aceitação. Reassociação de origem incorporada precisa respeitar guards e futura operação financeira, sem contornar autoridade com atualização documental. |
| [CanonicalIngestionService](../backend/app/application/canonical_ingestion.py) | Coordenador chama fence + `repository.ingest`; a busca de referências em `backend/app` encontrou a definição, sem ligação adicional de runtime. Deve ser auditado/protegido caso reutilizado. Não inferir uso produtivo apenas por existir. |
| [CanonicalProService](../backend/app/application/canonical_pro.py), adapters de [canonical_pro](../backend/app/routers/canonical_pro.py) e revisor/exportadores | Após adoção, correções do revisor já escrevem na mesma autoridade SQL e projeção do job. Isso é ativo a preservar, mas precisa de contexto explícito financeiro no V2; candidato posterior não pode usar os mesmos comandos como se fosse preparação independente. |
| [PostgresMovementRepository](../backend/app/adapters/conversion/canonical_movements.py), `_analysis`, `_unexpired`, `purge_expired`; [FinancialCenterService](../backend/app/application/financial_center.py) | Leitura/expurgo atuais dependem do menor prazo entre análise/job/lote; há remoção de análise e limpeza de artefatos. Logo separar ciclo financeiro exige revisar acesso, FKs/cascatas, retenção e cleanup, não apenas criar um status de importação. |

Reprocessamento completo com candidato e aceitação de diferenças não foi encontrado como contrato de negócio implementado. `retry_failed`, novo job e retomada do worker precisam de testes distintos: nenhuma dessas operações deve substituir uma autoridade incorporada por acidente. Downloads/revisão/organização não devem adquirir chamada de aceitação durante a refatoração futura.

## Proposta técnica preliminar para V2-2a — ainda não implementada

O parecer inicial sugeriu adiar a promoção SQL usando a recuperação tardia existente. A aprovação posterior exige avaliar explicitamente o risco de perder garantias de preparação; por isso **o momento da persistência não fica decidido apenas por aquela sugestão**.

| Alternativa técnica | Benefício | Risco / prova necessária |
| --- | --- | --- |
| Preparar no resultado legado e promover SQL só na confirmação | Reutiliza `CanonicalReceiptRecovery`, evita alterar consultas para ignorar preparação canônica. | Preparação não recebe automaticamente todas as garantias atuais de UUID/CAS/revisões SQL; baseline legado importado não reconstrói histórico anterior. Exige demonstrar concorrência, recuperação, auditoria e preservação de correções antes da confirmação. |
| Preparação tecnicamente canônica com estado de ciclo e aceitação explícita | Pode reutilizar os comandos, IDs, versões, trilha e recuperação da Arquitetura B desde a preparação. Persistir linhas tecnicamente não as torna registros financeiros incorporados. | Todas as leituras/exports financeiros e efeitos fiscais/documentais precisam exigir aceitação; nunca filtrar só na tela. Depois de aceitar, o mesmo agregado deve ser autoridade financeira explícita; nova preparação/reprocessamento cria candidato separado com linhagem, não outro editor concorrente. Retenção/cleanup ainda precisam ser desacoplados. |

**Recomendação preliminar:** investigar primeiro a segunda alternativa, preservando a autoridade e os comandos existentes durante a preparação. Não é autorização para adicionar colunas/tabelas agora. A decisão final exige um desenho de transação e provas de invariantes, comparado à primeira alternativa, antes de implementar OFX-87. Não copiar movimentos para outra tabela financeira editável nem representar linhas preparadas como incorporadas pela simples presença em SQL.

Contrato técnico a fechar:

1. **Intenção/ciclo persistidos no servidor:** documento e tentativa têm identidade estável; estado preparado não participa de consultas financeiras. Aceitação versionada, contexto e recibo são persistentes. Dados antigos recebem tratamento de compatibilidade que explicita origem anterior, sem ator/consentimento fictício.
2. **Prévia e commit:** snapshot/hash + versão + destino; transação revalida proprietário, conta/empresa, acesso, mudanças e conflitos sob os locks existentes. O mesmo `operation_id` retorna recibo; payload diferente sob a mesma chave é conflito. Não consumir nova conversão.
3. **Depois do commit:** baseline/versão aceita e proveniência preservados; comandos financeiros explícitos mantêm CAS/revisões. Candidato de reprocessamento usa outra tentativa/identidade de preparação e referência ao incorporado; comparação não modifica o financeiro. Quando atualização for autorizada, comando de diferenças preserva identidade/associações conforme política aprovada, nunca substituição cega.
4. **Todas as entradas:** completion, recovery, identidade, refresh, revisão, exportação, worker/retry e coordenadores devem compartilhar a mesma política. Gates de UI/coorte não equivalem à aceitação financeira.
5. **Migração segura:** aditiva, processos antigos/novos compatíveis, novos documentos distinguíveis sem depender do browser; definir janela que impede worker antigo de autoaceitar documento V2. Rollback de apresentação não retorna canônico ao escritor legado nem apaga aceitações.
6. **Vida útil:** distinguir referência ao original e disponibilidade de sua evidência da autoridade financeira. Não perpetuar SQL por acidente nem apagar Financeiro porque um resultado temporário venceu. O desenho final precisa revisar queries de expiração, FKs, cleanup, artefatos, renovação/carência e exclusão autorizada em conjunto.

## Persistência e retenção ainda pendentes

- Representação técnica dos estados/recibos/linhagem e escolha final entre as alternativas acima; alcance de eventual migração e prova de compatibilidade com workers antigos.
- Duração/regras de acesso e expurgo de financeiro incorporado e evidência após fim da vigência/carência paga; relação com resultados temporários e originais. Não há aprovação de retenção financeira permanente.
- Ajuste da consulta/exportação financeira para carência somente leitura: hoje `FinancialCenterService` exige plano ativo. Direção de produto aprovada; implementação/validação ainda pendentes e não escondidas por esta UI.
- Comportamento preciso de exclusão autorizada de documento, exclusão financeira e anonimização; tratamento de FKs/cascatas e recibos/histórico que devam sobreviver à origem.
- Política auditada de correção de empresa/conta após aceitação, preservação/invalidação de vínculos e futura aplicação de diferenças do candidato.
- Custos/limites operacionais e comerciais da OFX-66. Nenhuma decisão acima muda preço/plano nesta entrega.

## Implementação de V2-1 e reaproveitamento

| Entrega | Componentes/contratos |
| --- | --- |
| Preview opt-in, desligado por padrão | `PRO_V2_PREVIEW_ENABLED=true`, condicionado a `PRO_FINANCIAL_CENTER_ENABLED=true` e API configurada; [product-visibility](../pro/src/config/product-visibility.ts). Sem mudar autorização no servidor. |
| Escritório/empresa e troca de contexto | [WorkspaceShell](../pro/src/components/pro-v2/workspace-shell.tsx) dentro do `ProSessionGate` existente; usa catálogo real, rotas existentes, contexto em URL e memória apenas da sessão. Estado do escritório é remontado por usuário. |
| Carteira tabular e cadastro/edição | [WorkspaceClientsPage](../pro/src/components/pro-v2/clients-page.tsx), `organizationService`, `ClientForm` existente e edição versionada por `receivedService`. Nome abre diretamente o Financeiro; Documentos continua acessível. |
| Movimentações | [MovementsPage](../pro/src/components/pro-v2/movements-page.tsx) usa `loadFinancialMonth` e o endpoint existente, cursor de 50 linhas, mês/uma ou várias contas/filtro de revisão e dia compatível com URLs atuais. Sem tabelas novas ou comandos financeiros. |
| Origem e retorno | [SourceDialog](../pro/src/components/pro-v2/source-dialog.tsx), endpoint autenticado existente de PDF e `SimplePdfViewer`. Fonte vem da linha autorizada, não de parâmetro arbitrário de arquivo. URL preserva origem/recorte; consulta não abre edição. |
| Valores e avisos | Reutiliza `decimalCents`/`financialMoney`; totais vêm do conjunto do servidor, nunca da página. Datas/contas/ambiguidade preservadas. Aviso de fontes excluídas continua no escopo da empresa e aponta para documentos da empresa. |
| Preview persistido real | [runtime sintético](../backend/tests/pro_v2_runtime.py), [servidor local](../scripts/run_pro_v2_preview.py) e [aceite real](../scripts/smoke_pro_v2.py). Usa migrations existentes, serviços de identidade/organização, repositórios PostgreSQL, autoridade canônica e arquivos privados locais. Sem interceptação de respostas no navegador. |

O seed incorpora dados sintéticos por mecanismos existentes para representar registros do fluxo anterior. **Isso não implementa nem aprova o fluxo de incorporação V2.** Nenhum `ingest`, recovery, worker ou parser produtivo foi modificado. O servidor auxiliar bloqueia uploads/alterações financeiras no ambiente de avaliação; não é outro backend de produto.

## Diferenças explícitas em relação ao Lab

- A carteira apresenta identificação e contas cadastradas reais. Os contratos atuais não fornecem contagens financeiras/documentais globais confiáveis; essas contagens fictícias do Lab não foram copiadas nem substituídas por contagem parcial sem rótulo. Proposta para V2-3/4: agregação por empresa no backend, com o mesmo escopo de autorização e distinção de documentos disponíveis/incorporados, sem somar páginas do navegador.
- V2-1 consulta um mês por vez. Períodos arbitrários/múltiplos meses, busca financeira, agrupamento, seleção/colunas configuráveis, ordenação livre e exportação integral da consulta pertencem a V2-4. Não há controles simulados para essas capacidades.
- Contas, resumo e extratos importados ainda não têm as novas telas completas; os menus correspondentes aparecem nas etapas V2-5/6. Saldo inicial/final/cobertura confirmada não são inventados a partir do DTO atual.
- Os totais bancários incluem transferências; não há comprovação suficiente no contrato atual para reproduzir a segregação econômica do Lab. A interface informa essa base e não chama variação de lucro. Proposta para resumo/contas: expor o pareamento sustentado por evidência e considerar o conjunto de contas selecionadas antes de separar transferências de outros fluxos.
- A API resume o mês/contas antes de aplicar revisão/dia à lista. Para dia, a tela usa somente os dias do recorte. Para revisão, quando um dia mistura registros revisados/pendentes, os totais desse filtro ficam indisponíveis de forma explícita; não usar o total mensal como total filtrado. Agregação completa fica para V2-4.
- A origem abre consulta de PDF em diálogo, com página e retorno ao recorte; não abre o revisor editável como efeito colateral. Para OFX/CSV/XLSX, o diálogo identifica a origem e informa o limite da visualização atual; não oferece download de original que o endpoint existente não suporta. Proposta para V2-3: estender o acesso autenticado de originais aos formatos suportados e oferecer download/visualização adequados, mantendo isolamento e regras de acesso/expiração.
- Documentos e Conversor continuam nas rotas existentes. Suas telas ainda não são a implementação completa E.2; a reorganização profunda e a importação explícita pertencem às próximas etapas. Menus antigos dessas telas não são prova de entrega V2.
- Conta/plano, sessão e privacidade reais permanecem disponíveis. Controles do Lab para reset/exemplos não são transportados para o produto.

## Linear: reorganização executada

Busca prévia de equivalentes no projeto e por V2 não encontrou atividades equivalentes. Foram criadas as entregas abaixo com referências fixas, dependências, critérios de aceite e relações com capacidades anteriores; as futuras permanecem em Backlog.

| Atividade | Escopo / dependência |
| --- | --- |
| [OFX-84](https://linear.app/ofxsimples/issue/OFX-84) | Principal: evolução integrada E.2 + E1-A. |
| [OFX-85](https://linear.app/ofxsimples/issue/OFX-85) | V2-0: contrato, inventário e proposta técnica. |
| [OFX-86](https://linear.app/ofxsimples/issue/OFX-86) | V2-1: carteira/empresa/Movimentações/origem/retorno; depende de OFX-85. |
| [OFX-87](https://linear.app/ofxsimples/issue/OFX-87) | V2-2a: preparação/aceitação, ciclos de vida, prévia/recibo/idempotência; depende de OFX-85/86 e nova aprovação. |
| [OFX-88](https://linear.app/ofxsimples/issue/OFX-88) | V2-2b: conversor independente/contextual com revisão compartilhada; depende de OFX-87. |
| [OFX-89](https://linear.app/ofxsimples/issue/OFX-89) | V2-3: Documentos; depende de OFX-88. |
| [OFX-90](https://linear.app/ofxsimples/issue/OFX-90) | V2-4: consulta completa E1-A; depende de OFX-88/89. |
| [OFX-91](https://linear.app/ofxsimples/issue/OFX-91) | V2-5: contas/extratos/cobertura; depende de OFX-89/90. |
| [OFX-92](https://linear.app/ofxsimples/issue/OFX-92) | V2-6: resumo/composição; depende de OFX-91. |
| [OFX-93](https://linear.app/ofxsimples/issue/OFX-93) | V2-7: aceite integrado/rollout autorizado; depende das entregas anteriores. |

OFX-79/65/74/23/62/66/73/70 receberam complemento de aprovação sem substituir texto ou alterar status histórico. OFX-81/82/83, Arquitetura B, revisão/lotes, proteção Free e demais capacidades têm relações de reaproveitamento nas atividades novas. Nenhuma atividade antiga foi cancelada, reaberta ou encerrada por inferência. O aceite da experiência não está automaticamente concluído por haver código.

## Cenários obrigatórios futuros de V2-2

Registrados também em OFX-87/88 e no aceite integrado OFX-93; exigem PostgreSQL e HTTP reais, além de componentes/Playwright:

1. PDF → OFX sem movimentos no Financeiro.
2. Ler OFX sem incorporar automaticamente.
3. Identificar empresa sem incorporar.
4. Revisar/corrigir preparação sem alterar Financeiro.
5. Confirmar explicitamente a versão revisada.
6. Repetir confirmação/requisição sem duplicar.
7. Bloquear incorporação de sobreposição parcial ambígua, preservando conversão/download.
8. Acessar evidência correspondente a uma movimentação.
9. Reprocessar incorporado sem alteração financeira automática.
10. Corrigir preparação posterior sem sobrescrever registros financeiros.
11. Preservar classificações, vínculos e informações adicionadas.
12. Excluir/expirar resultado sem exclusão financeira indevida, conforme política aprovada.
13. Alterar incorporado por operação financeira versionada/auditada.
14. Preservar dados/correções do comportamento anterior.
15. Worker/refresh/identificação/preparação/retry não incorporam automaticamente.
16. Isolamento entre empresas/proprietários.
17. Consistência entre movimentos, saldos, relatórios e exportações.
18. Free integralmente preservado.

Acrescentar concorrência, prévia obsoleta, falha após commit, estorno, transferências internas e repetições legítimas. Não flexibilizar critérios nem contabilizar skips como testes aprovados.

## Acesso local, evidências e validação

### Experimentar neste computador

- PRO: **http://127.0.0.1:3187/dashboard**. API local: `http://127.0.0.1:8087`.
- Usuário sintético: `preview@example.test`; senha de demonstração: `Preview-v2-local-2026!`. Não são credenciais de produção.
- Abrir Café Aurora → Movimentações; alternar mês/contas e páginas; abrir o ícone Origem de uma linha, recarregar e voltar; trocar para Estúdio Forma e retornar; conferir Flora Botânica sem movimentos. Testar também com largura de 390 px.
- PostgreSQL 16 exclusivo em `127.0.0.1:55439`, database `ofx69_test`, usuário local `ofxv2`. Cada execução do servidor cria um schema aleatório e o remove ao encerrar normalmente. São 87 movimentos sintéticos em quatro fontes: 69 de Aurora, 16 de Forma e dois de outro proprietário, invisíveis ao usuário principal. Nenhum dado de produção é consultado.
- A prévia permite consultar os exemplos e cadastrar/editar clientes. Upload, revisão com escrita e incorporação financeira estão bloqueados pelo servidor auxiliar; as próximas jornadas não são apresentadas como aceitas. O acesso aos exemplos também respeita os prazos existentes dos jobs/resultados; reiniciar o servidor recria os exemplos.

### Reproduzir o ambiente

Executar na raiz do repositório, com PostgreSQL 16, Node **24.21.0**, dependências `pro/node_modules` e `backend/venv` instaladas. Os comandos abaixo criam apenas um cluster local descartável, sem apontar para banco implantado. Se esse cluster já estiver ativo, reutilizar a instância na porta 55439.

```powershell
$v2Pg = 'C:\Program Files\PostgreSQL\16\bin'
$v2Data = Join-Path (Get-Location).Path 'tmp/pro-v2-preview/postgres'
# Somente na primeira criação:
& "$v2Pg/initdb.exe" -D $v2Data -U ofxv2 --auth=trust --encoding=UTF8 --locale=C
& "$v2Pg/pg_ctl.exe" -D $v2Data -l tmp/pro-v2-preview/postgres.log -o '-h 127.0.0.1 -p 55439' start
& "$v2Pg/createdb.exe" -h 127.0.0.1 -p 55439 -U ofxv2 ofx69_test

# Terminal 1: API real + seed, mantê-lo aberto.
backend/venv/Scripts/python.exe scripts/run_pro_v2_preview.py --database-url postgresql://ofxv2@127.0.0.1:55439/ofx69_test
```

Em outro terminal, com Node 24.21.0 no PATH:

```powershell
Set-Location pro
$env:PRO_V2_PREVIEW_ENABLED = 'true'
$env:PRO_FINANCIAL_CENTER_ENABLED = 'true'
$env:NEXT_PUBLIC_API_URL = '/'
$env:BACKEND_API_URL = 'http://127.0.0.1:8087'
npm run build
npm run start -- -H 127.0.0.1 -p 3187
```

Com ambos ativos, na raiz:

```powershell
backend/venv/Scripts/python.exe scripts/smoke_pro_v2.py --database-url postgresql://ofxv2@127.0.0.1:55439/ofx69_test
```

O smoke usa login HTTP/UI, API real, PostgreSQL e PDF privado real, sem interceptar requests. Confere edição versionada de cliente/atualização da carteira, paginação, filtros, origem, voltar/avançar/reload, empresa vazia, isolamento, layout móvel, ausência de menu móvel no desktop e aviso de fonte excluída com destino documental correto. Compara todas as 87 linhas financeiras antes/depois; o cenário de fonte suspensa restaura sua flag mesmo em falha. Resultados/capturas ficam em `tmp/pro-v2-preview/screenshots/`.

Encerrar os dois servidores com Ctrl+C. O encerramento normal do auxiliar limpa seu próprio schema; uma interrupção forçada do processo pode impedir essa limpeza. O nome está em `tmp/pro-v2-preview/runtime/manifest.json`; não alterar schemas de outras execuções. Para parar o cluster criado acima, após encerrar validações que o utilizem: `& "$v2Pg/pg_ctl.exe" -D $v2Data stop -m fast`. Nenhuma remoção de diretórios de banco é necessária.

O CI inclui `pro-browser (v2)` com PostgreSQL 16 descartável e os mesmos scripts. As seleções anteriores `workspace`, `pdf`, `works` e o gate agregado `pro-quality` permanecem obrigatórios; a entrega não afrouxa os testes existentes.

### Evidências e comparação visual

Capturas do navegador real, com dados sintéticos:

| Jornada | Desktop (1440 × 1000) | Celular (390 × 844) |
| --- | --- | --- |
| Carteira | [Clientes](pro-v2/screenshots/desktop-clientes.png) | [Clientes](pro-v2/screenshots/mobile-clientes.png) |
| Consulta | [Movimentações](pro-v2/screenshots/desktop-movimentacoes.png) | [Movimentações](pro-v2/screenshots/mobile-movimentacoes.png) |
| Origem | [PDF](pro-v2/screenshots/desktop-origem.png) | [PDF](pro-v2/screenshots/mobile-origem.png) |
| Estados relevantes | [Fonte excluída/totais parciais](pro-v2/screenshots/desktop-totais-parciais.png) · [Empresa sem movimentos](pro-v2/screenshots/desktop-sem-movimentacoes.png) | [Menu móvel](pro-v2/screenshots/mobile-menu.png); tabela com rolagem interna e diálogo responsivo verificados no smoke. |

[Resultado verificável do aceite](pro-v2/screenshots/results.json). As capturas são de página inteira e podem ter altura maior que o viewport.

Comparação visual realizada com os commits fixos: sidebar clara, separação escritório/empresa, cabeçalho compacto, carteira em tabela e ação primária verde seguem E.2. Movimentações preserva tabela densa, cabeçalho fixo, valores alinhados à direita, faixas de totais e acesso à origem do E1-A. Em celular, a rolagem horizontal fica na tabela, sem alargar a página; o menu fica oculto no desktop. A paginação reserva espaço para o controle existente de privacidade. As diferenças funcionais estão registradas acima. Não é comparação pixel a pixel nem aceite visual do responsável pelo produto.

### Resultados de validação

| Validação | Resultado |
| --- | --- |
| PRO completo, Node 24.21.0: `vitest run --maxWorkers=1` | **552 passed**, 87 arquivos, 173,47 s. Inclui 14 testes novos de V2; seleção integral, sem mudar timeouts/assertions. Depois do ajuste final de teclado do menu, seus quatro testes foram reexecutados e aprovados, incluindo foco inicial, ciclo de Tab e Escape. |
| PRO lint / TypeScript / build | ESLint: zero erros, três avisos preexistentes em `public/privacy-consent.js`. `tsc --noEmit`: sucesso. `npm run build`: sucesso, 13 páginas estáticas; flags V2 somente nesta prévia. |
| Integração V2 real | Smoke aprovado; login/catálogo/consulta HTTP 200; conta de outra empresa, cliente e original de outro proprietário retornam 404. Sem erros de JavaScript e com as 87 linhas financeiras preservadas. |
| Contrato de CI | `pytest tests/test_pro_quality_workflow.py -q`: **20 passed**; exige as quatro suítes e preserva rejeição de falha/skip no gate agregado. |
| Backend completo + PostgreSQL | `scripts/test-backend.ps1`, seleção integral e oito DSNs reais: **5.941 passed, 6 skipped, 2 xfailed**, 3 avisos de depreciação, 1.511,35 s (25min11s), exit 0. Runner escolheu um processo; JUnit/timings em `tmp/test-runs/20261130T214732Z-9c3fb406/`. Diretório temporário exclusivo removido pelo runner, verificado após a execução. |
| Python / texto / navegação / formatação | Ruff do backend e scripts novos aprovado; `lint_frontend_text.py`, `lint_frontend_navigation.py`, Prettier dos componentes novos e `git diff --check` aprovados. Leitura UTF-8 e scan de mojibake nos arquivos novos sem ocorrências. |

Registro de intercorrências: o teste inicial de módulos ausentes confirmou a etapa vermelha. Uma execução do Vitest foi impedida pelo sandbox (`spawn EPERM`); executar fora dele resolveu. A primeira suíte PRO completa teve um timeout no teste antigo de identidade, sob execução concorrente; a seleção inteira com um processo passou, sem alteração de critérios. A primeira suíte backend terminou com 5.940 aprovações e uma falha: o teste ainda exigia exatamente três suítes de navegador. Foi atualizado para exigir quatro, preservando as anteriores e acrescentando a V2 real. O build no Windows exigiu limpeza apenas da pasta gerada `.next` antes da nova compilação. Nenhum desses resultados intermediários é contado como aprovação.

O primeiro CI V2 expôs um erro na espera de inicialização: `/login` não é uma rota desta aplicação; o gate de sessão apresenta login em `/dashboard`. A espera foi corrigida para a rota real, com reprodução vermelha/verde no contrato de CI (20 testes aprovados) e execução do próprio script de espera contra os servidores locais reais. Nenhum critério de prontidão foi removido; a API continua exigindo HTTP 200 e a jornada completa continua obrigatória.

**Skips e xfails não são aprovações:** cinco testes de navegador legado dependem de builds/URLs próprios (`OFX70_BROWSER_URL`, `OFX74_BROWSER_URL`, `PRO_FISCAL_BROWSER_URL` e o build de conferência); não foram apontados para a nova UI. O sexto skip depende de Tesseract, indisponível nesta máquina. Os dois xfails são lacunas já conhecidas do corpus sintético de PDF: prefixos de data ISO em linhas genéricas e inferência de coluna débito/crédito. Nenhum skip/xfail foi adicionado ou relaxado nesta entrega. A jornada V2 foi validada separadamente no navegador real; os gates anteriores continuam no CI.

## Rollback e próximo passo

Manter `PRO_V2_PREVIEW_ENABLED` ausente ou `false` no build/servidor conserva as telas anteriores; recompilar e reiniciar ao mudar essa configuração. A flag altera somente apresentação e não concede acesso, aceita movimentações ou muda autoridade. Reverter o commit restaura a apresentação sem migração/rollback de dados. O ambiente local usa schemas exclusivos; o encerramento normal do servidor auxiliar remove apenas o schema que ele criou.

Após avaliar e aprovar a experiência V2-1, revisar o contrato técnico de OFX-87 e as decisões de persistência/retenção. Só então autorizar V2-2a. Não avançar por inferência a partir do aceite desta primeira fatia.
