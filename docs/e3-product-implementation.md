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

As janelas usam `dialog.showModal()`, mantêm a tela de origem, recebem o foco, fecham por Esc e devolvem o foco ao botão de origem. Durante o envio, o fechamento fica bloqueado; erros aparecem dentro da janela. Após importar, a consulta volta à fila sem filtros que ocultem os novos documentos. A confirmação financeira continua explícita e utiliza os mesmos contratos. Os grupos usam apenas estados disponíveis na API; não inventam diferenças financeiras.

### Revisão da experiência contra o protótipo

O protótipo continua sendo o contrato de experiência. Os ajustes abaixo corrigem diferenças de apresentação e interação que não eram impostas pelas APIs. A comparação usa as telas E3 de `ux-lab/experiment-01/src/work/` e seus screenshots, incluindo os componentes financeiros compartilhados do laboratório.

| Área | Implementação alinhada ao E3 |
| --- | --- |
| Estrutura e fila | Marca, ícones, títulos compactos, busca com ícone, cartões agrupados e próxima ação; o menu móvel permanece oculto no desktop. |
| Importação | Janela sobre a fila, espaço entre ícone e texto, botão “Escolher arquivos” estilizado que abre o seletor real, lista dos arquivos, progresso e erros na própria janela. |
| Conferência | Tela inteira, dados à esquerda e original à direita, identificação em duas colunas, saldos de origem, tabela editável com dez linhas por página e confirmação seguida do próximo documento da consulta. |
| Original | PDF real com navegação, zoom e seleção de texto; origem do movimento abre sua página. CSV/OFX preservados podem ser lidos como texto e baixados. |
| Janelas da revisão | Histórico, exportação OFX/CSV/Excel, cadastro de cliente/conta, descarte de rascunho e confirmação de correção com motivo. A versão salva precisa carregar antes de desbloquear ou avançar. |
| Financeiro | Contexto comum de empresa, período, datas e contas; quatro abas e navegação lateral; resumo em cartões, mensal com meses nas colunas, posição por conta, grade de extratos por conta e mês e cartões dos extratos. |
| Movimentações | Entradas e saídas separadas, busca e direção, paginação real, seleção, colunas opcionais, cópia/CSV e totais do filtro completo. Valores não dependem do tamanho da página. |
| Composição e origem | Valores abrem uma janela com período, conta, direção e moeda próprios, preservando a URL da consulta principal. Detalhes levam ao original ou à revisão do movimento. |
| Celular | Abas Dados/Original, cabeçalho compacto, rodapé de ação, rolagem localizada das tabelas e janelas dentro da largura disponível. O acesso à privacidade foi integrado à navegação/rodapé para não cobrir a confirmação. |

Diferenças ainda existentes não constituem uma nova aprovação de experiência: filtros documentais por tipo/mês, observação de conferência, agrupamento/ordenação avançados, pagador/recebedor, categorização e exportação financeira entre páginas precisam de contratos próprios. A exportação de movimentações identifica explicitamente o escopo atual (página ou seleção da página); a exportação de um documento revisado continua completa. A classificação de tipos e a edição de período não são simuladas: a revisão apresenta o período observado nos movimentos e o tipo financeiro disponível. A experiência desses controles deve continuar seguindo o E3 quando as respectivas capacidades forem implementadas.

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
| Financeiro | `GET /api/pro/financial-center/clients/{client_id}`, preservando parâmetros existentes e acrescentando `search`, `direction`, `end_month`, `start_date`, `end_date`, `source` e `currency` |

O contrato financeiro acrescenta `reports`, `statements`, `total` e `period` (datas inclusivas). Datas explícitas devem ser informadas em par e cobrir até 12 meses de calendário. O filtro por origem/moeda atua em SQL tanto sobre os movimentos quanto sobre suas agregações. A consulta principal fixa o período devolvido pela API para a tabela e os detalhes. Contas e moedas não são misturadas. A visibilidade, a autorização, a expiração e a conferência da revisão continuam sendo verificadas no servidor. A preparação, a incorporação e a correção trabalham sobre a mesma autoridade de movimentos, sem criar um segundo livro financeiro editável. Esta revisão de fidelidade não acrescenta migrações.

## Limites desta implementação

- A completude do período permanece sem verificação automática. A interface informa discretamente o escopo dos totais e mantém os avisos condicionais de documentos fora da consulta. Não apresenta essa limitação como pendência de conferência.
- “Extratos por conta e mês” usa os movimentos efetivos dos relatórios mensais para habilitar a consulta de documentos, preservando os limites do período selecionado. O intervalo entre o primeiro e o último movimento de um documento não comprova atividade nos meses intermediários. A grade não certifica que todos os extratos foram enviados.
- Os saldos identificados no documento aparecem na revisão; não são promovidos automaticamente a saldo consolidado da empresa. As consultas mostram “Saldo indisponível”, com explicação expansível no próprio campo, acessível por teclado e toque. A revisão e o envio explícito ao Financeiro permanecem independentes dessa informação.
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

- Backend completo via runner oficial e PostgreSQL local descartável: **5945 passed, 45 skipped, 2 xfailed (1121.87 s)**. Runner com seleção completa, contagem automática de workers e temporário próprio limpo ao terminar. Casos focados de E3/Financeiro: **27 passed**.
- Frontend completo: **87 arquivos / 548 testes passaram** (`vitest run --maxWorkers=2`). Após os últimos ajustes, os quatro arquivos de testes E3 passaram novamente (**11 testes**), incluindo identificação separada de contas com agência/número iguais em bancos distintos.
- Build final de produção (`next build --webpack`) e TypeScript passaram. Ruff, ESLint dos componentes alterados, lint de texto e navegação, UTF-8/mojibake e whitespace passaram. ESLint completo sem erros, com três avisos preexistentes em `public/privacy-consent.js`.
- `scripts/check_e3_preview.py` passou no Chromium com APIs e SQL reais, dados sintéticos e tela de 390 px. Verificou seletor de arquivos estilizado, janela sem deslocamento da fila, foco/Esc, cadastros em janelas, conferência em tela inteira, paginação, proteção do rascunho, confirmação e próximo, **zero movimentos antes e 12 depois** do envio, quatro visões financeiras, composição sem alterar contexto, aviso de cobertura e seu destino, correção com motivo, original preservado, recarga, CSV e filtros de data/origem/moeda. Caminhos negativos 400/404 passaram. PDF real foi aberto na página de origem, navegou/alterou zoom e foi consultado no celular. **Nenhum erro JavaScript**.
- Os contratos históricos `POST /analyze` e `GET /report/{analysis_id}` não existem nesta base. Foram exercitados os contratos atuais de lote, revisão, envio, consulta, exportação e erro.
- Resultado e capturas sintéticas: [`evidence/e3-fidelity/`](evidence/e3-fidelity/). As imagens `prototype-*` preservam a referência usada na comparação: [fila aprovada](evidence/e3-fidelity/prototype-desktop-e3-fila.png) / [fila implementada](evidence/e3-fidelity/documents.png), [revisão aprovada](evidence/e3-fidelity/prototype-desktop-e3-revisao.png) / [revisão com PDF real](evidence/e3-fidelity/review-pdf.png), [movimentações aprovadas](evidence/e3-fidelity/prototype-desktop-e3-movimentacoes.png) / [movimentações implementadas](evidence/e3-fidelity/movements.png).


Ambiente local isolado da revisão de fidelidade: executar `scripts/run_central_preview.py` com `CENTRAL_PREVIEW_PATH=tmp/e3-fidelity-preview/runtime`, `CENTRAL_PREVIEW_PORT=8104` e `CENTRAL_PREVIEW_WEB_PORT=3204`. Compilar/iniciar Next com `NEXT_DIST_DIR=.next-e3-fidelity`, `BACKEND_API_URL=http://127.0.0.1:8104`, `NEXT_PUBLIC_API_URL=/`, porta 3204. As credenciais sintéticas e o identificador do schema ficam em `tmp/e3-fidelity-preview/runtime/manifest.json`. O teste `scripts/check_e3_preview.py` aceita apenas essa origem local. Os padrões do runner (8103/3203, `tmp/e3-preview/runtime`) continuam disponíveis para a prévia anterior. O runner aceita apenas banco local descartável; não utilizar esse fixture em produção nem encerrar uma instância com arquivos de teste do usuário para gerar screenshots.
