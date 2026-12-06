# E3 — implementação da jornada documental e financeira

## Decisão de produto

O E3 é a referência para a nova experiência. A tentativa anterior de Central Financeira deixa de ser o destino das rotas financeiras. A demonstração financeira antiga também fica oculta, inclusive em ambientes que mantêm a flag anterior habilitada; seu código permanece como referência. O Conversor PRO permanece independente, sem alteração de acesso, plano ou jornada. Sua eventual oferta a usuários cadastrados no gratuito não faz parte desta mudança.

`/central` reúne a fila global de documentos e a consulta financeira por cliente. `/financial/{clientId}` redireciona para essa experiência. As URLs da tentativa `/central/{clientId}` também levam à nova central. Nenhuma tela daquela tentativa foi incorporada. Reutilizamos o commit de contratos de preparação/incorporação da PR 658, transporte autenticado, cadastros e o motor de extração.

## Jornada implementada

1. Importar extratos PDF, CSV, XLSX ou OFX pela fila global, sem selecionar previamente um cliente.
2. Acompanhar o processamento, localizar por documento/cliente e abrir a preparação.
3. Identificar cliente e contas, comparar os movimentos com o original e salvar correções.
4. Concluir a conferência. Os movimentos continuam fora da consulta financeira.
5. Selecionar documentos conferidos, verificar a prévia e confirmar o envio. A operação possui identidade persistida e não duplica movimentos em uma repetição.
6. Consultar movimentos, resumo mensal, contas e extratos. Agregações SQL abrangem o filtro completo, independentemente da página de movimentos.
7. Voltar ao documento, editar um rascunho em memória e confirmar a correção com motivo. A edição usa a versão carregada; o servidor recusa conflitos. O original permanece imutável e o histórico registra a mudança.
8. Exportar o documento revisado em OFX, CSV ou Excel, usando os contratos existentes e a versão apresentada.

As telas usam dados reais das APIs. Não há base sintética ou armazenamento financeiro em localStorage no produto. O ambiente local de aceitação usa dados sintéticos e PostgreSQL descartável, mas utiliza as rotas, parsers, persistência e comandos reais; somente o transporte S3 e a fila cloud recebem adaptadores locais.

### Fidelidade da fila ao E3

A primeira implementação simplificou indevidamente a fila em uma tabela e apresentou importação/envio como blocos na página. Essa diferença não era uma limitação das APIs. A correção restaura os grupos por próxima ação, os cartões de documentos, a ação “Continuar trabalho”, a barra de seleção e as janelas sobrepostas de importação/envio do E3. Os títulos permanecem compactos.

As janelas usam `dialog.showModal()`, mantêm a tela de origem, recebem o foco, fecham por Esc e devolvem o foco ao botão de origem. Durante o envio, o fechamento fica bloqueado; erros aparecem dentro da janela. Após importar, a consulta volta à fila sem filtros que ocultem os novos documentos. A confirmação financeira continua explícita e utiliza os mesmos contratos. Os grupos usam apenas estados disponíveis na API; não inventam diferenças financeiras nem acrescentam filtros sem suporte no servidor. A revisão detalhada e as demais diferenças ainda não têm paridade visual integral.

## Contratos

| Operação | API |
| --- | --- |
| Fila, busca e contadores globais | `GET /api/pro/document-work` com `search`, `client`, `status`, `offset` e `limit` |
| Documento preparado e histórico | `GET /api/pro/document-work/{analysis_id}` |
| Salvar revisão ou confirmar correção | `POST /api/pro/document-work/{analysis_id}` com versão, operação, contexto e motivo para correção financeira |
| Importação | Lotes existentes, com `purpose=financial_import` |
| Identificação versionada | `POST /api/pro/financial-incorporations/{analysis_id}/destination` |
| Prévia e envio | `POST /api/pro/financial-incorporations/preview` e `/confirm` |
| Comprovante | `GET /api/pro/financial-incorporations/receipts/{operation_id}` |
| Financeiro | `GET /api/pro/financial-center/clients/{client_id}`, preservando parâmetros existentes e acrescentando `search`, `direction` e `end_month` |

O contrato financeiro acrescenta `reports`, `statements` e `total`. Contas e moedas não são misturadas. O período tem limite de 12 meses. A visibilidade, a autorização, a expiração e a conferência da revisão continuam sendo verificadas no servidor. A preparação, a incorporação e a correção trabalham sobre a mesma autoridade de movimentos, sem criar um segundo livro financeiro editável.

## Limites desta implementação

- Saldo consolidado e cobertura completa permanecem **não confirmados**. A existência de movimentos em um período não comprova que todos os extratos foram recebidos. Os saldos identificados no documento aparecem na revisão; não são promovidos automaticamente a saldo consolidado da empresa.
- Entradas e saídas incluem transferências. O resumo não apresenta receita, despesa ou lucro inferidos. A identificação comprovada de transferências e a composição de saldos por blocos ainda precisam dos contratos de OFX-91/92.
- O percurso completo desta entrega é para extratos. Notas e comprovantes não são convertidos artificialmente em movimentos bancários. A conferência estruturada desses tipos, os destinos contábil/fiscal, agrupamentos avançados e exportação de seleção entre vários documentos ainda não têm paridade com todas as possibilidades do laboratório.
- A fila mostra as importações explícitas desta jornada; arquivos do conversor não são migrados automaticamente. Dados financeiros anteriores permanecem preservados e consultáveis segundo suas permissões existentes.
- A primeira identificação possui cadastro simples de cliente/conta; não altera cadastro e habilitação de usuários ou planos.

Esses limites devem ser considerados no aceite. Esta PR não deve ser descrita como paridade integral com o protótipo nem como ativação em produção.

## Implantação e rollback

1. Aplicar a migração aditiva `20261201_01` antes do código que consulta as tabelas de preparação. Ela preserva os registros existentes como `legacy_accepted`, sem fabricar confirmação humana.
2. Publicar API e workers compatíveis. Verificar que um worker anterior não reutiliza o resultado de outro documento para uma importação explícita.
3. Publicar o frontend e validar as rotas novas com uma conta de teste. A migração não habilita automaticamente as capacidades: a ativação de `financial_preparation_capabilities` e `canonical_pro_cohorts` continua explícita por organização.
4. A rotina de limpeza existente agora remove prévias expiradas e comprovantes somente após o encerramento da retenção e a remoção de seus vínculos financeiros. A limpeza dos originais e resultados mantém a autoridade e os prazos existentes.
5. Antes de habilitar em produção, confirmar a execução do agendador de limpeza, medir o volume representativo e realizar aceite da jornada contra o ambiente de destino.

Rollback preferencial: desabilitar novas importações na capacidade persistida e restaurar a versão anterior do frontend. Preservar tabelas, movimentos, comprovantes e revisões. Não apagar dados para voltar a apresentar a experiência anterior. Rollback de aplicação não implica downgrade destrutivo do schema.

## Validação

- `scripts/check_e3_preview.py`: navegador Chromium, APIs reais, PostgreSQL isolado, importação, identificação, edição, conferência sem incorporação, confirmação, consultas, correção com motivo, original preservado, recarga e navegação móvel.
- `backend/tests/test_e3_product.py`: fila, autorização, totais independentes da paginação, motivo obrigatório e retenção das prévias/comprovantes.
- `pro/src/components/e3/review.test.tsx`: confirmação explícita, motivo e preservação do rascunho em conflito.
- Runner completo do backend: 5.943 passaram, 45 foram ignorados e 2 têm falha esperada. A única falha foi um acesso incorreto a um mapa no teste novo; após corrigir o teste, a execução dos cinco casos E3 e da compatibilidade da rota no navegador passou (6 testes). A execução completa não foi repetida após essa correção do teste.
- Frontend: 84 arquivos / 542 testes passaram. A última aceitação no navegador encontrou um bloqueio indevido em “Salvar identificação”; o caso foi acrescentado ao teste existente, os quatro testes de revisão passaram novamente e o build foi refeito.
- Ruff, TypeScript, build de produção, lint de texto/navegação e verificação de whitespace passaram. ESLint sem erros, com três avisos preexistentes em `public/privacy-consent.js`.
- A especificação antiga cita `POST /analyze` e `GET /report/{analysis_id}`, que não são rotas desta base. Foram exercitados os contratos atuais de lote, revisão, envio, consulta, exportação e documento inexistente (404).
- A aceitação final do build corrigido passou: zero movimentos antes da confirmação, dois depois, correção persistida, original preservado, exportação CSV e telas de 390 px sem transbordamento. Não houve erro JavaScript. Capturas e resultado sintético: [`evidence/e3-product/`](evidence/e3-product/).
- Correção posterior de fidelidade da fila: 85 arquivos / 545 testes do frontend passaram (`--maxWorkers=2`, após um timeout de 5 s num teste preexistente durante a primeira execução concorrente). TypeScript, ESLint e build passaram. O navegador validou também diálogo modal nativo, fila sem deslocamento, Esc, devolução de foco, celular e envio confirmado. A expectativa antiga do menu em `smoke_received_statements.py` foi atualizada para a entrada da central e o cenário completo passou localmente; essa era a falha do job `pro-browser (workspace)` da primeira versão da PR.

Ambiente local: executar `scripts/run_central_preview.py`, apontar `BACKEND_API_URL` para `http://127.0.0.1:8103`, `NEXT_PUBLIC_API_URL=/` e iniciar Next na porta 3203. As credenciais sintéticas e o identificador do schema são gravados em `tmp/e3-preview/runtime/manifest.json`. O runner aceita apenas banco local descartável; não utilizar esse fixture em produção.
