# Avaliação OFX-87 e conferência documental — evidências

01/12/2026. Continuação do PR #649; proposta em [pro-v2-incorporation-assessment.md](pro-v2-incorporation-assessment.md). Sem mudança de ingestão/autoridade, migração ou produção. A experiência integrada não está aprovada.

## Referências examinadas diretamente

E.2 `79a7dbbf`: `integrated/IntegratedApp.tsx`, `Review.tsx`, modelo e arquivos de download. E1-A `e01b96e5`: `finance/FinanceApp.tsx`, `Reports.tsx`, `MovementTable.tsx`, `Detail.tsx` e modelo. As cópias navegáveis foram abertas em 5192/e2 e 5191/e1/a, sem modificar o UX Lab do usuário. E1-B e D não orientaram o trabalho.

No E.2 foram percorridos: adicionar oito exemplos → abrir revisão de Flora → comparar PDF → corrigir R$ 2.465,28 para R$ 2.415,28 → validar diferença resolvida → baixar CSV → abrir prévia ainda bloqueada por revisão não confirmada → retornar e confirmar revisão → prévia válida → importar um extrato → recibo → Documentos → original. São interações do **protótipo local**, não evidência de incorporação implementada na aplicação.

No E1-A foram abertas diretamente Movimentações, Contas bancárias, Extratos importados e Resumo mensal. A leitura de seus componentes confirmou agrupamentos, seleção, exportação, detalhamento e matriz de cobertura que não existem integralmente na aplicação atual. [Script do percurso de referência](pro-v2-assessment/reference_journey.py); requer as cópias fixadas servidas nas portas mencionadas e Playwright da venv. As referências foram encerradas após a inspeção.

| Interação E.2 | Evidência |
| --- | --- |
| Original e dados extraídos com divergência | [Antes da correção](pro-v2-assessment/screenshots/e2-review-before.png) |
| Correção e download independente | [Dados corrigidos](pro-v2-assessment/screenshots/e2-review-corrected.png) |
| Alternância no celular | [Dados](pro-v2-assessment/screenshots/e2-review-mobile-data.png) · [Original](pro-v2-assessment/screenshots/e2-review-mobile-original.png) |
| Confirmação distinta da revisão | [Prévia bloqueada](pro-v2-assessment/screenshots/e2-incorporation-preview.png) · [Pronta](pro-v2-assessment/screenshots/e2-incorporation-ready.png) · [Recibo](pro-v2-assessment/screenshots/e2-incorporation-result.png) |
| Conferência por documento | [Original e identificação](pro-v2-assessment/screenshots/e2-document-conference.png) |

E1-A: [Movimentações](pro-v2-assessment/screenshots/e1a-movements.png), [Contas](pro-v2-assessment/screenshots/e1a-accounts.png), [Cobertura/extratos](pro-v2-assessment/screenshots/e1a-coverage.png), [Resumo](pro-v2-assessment/screenshots/e1a-summary.png).

## Recorte independente entregue

Conferência documental passa a ser a consulta contextual de um arquivo, com identificação e original lado a lado no desktop e alternância no mobile. Os controles de organização e revisão são os existentes. A confirmação de relações de apoio por movimentação continua acessível em **Outras consultas → Relações documentais** e pela ação de comparação do documento; não é requisito para revisar ou baixar um arquivo.

| Condição equivalente | Antes, PR #649 | Depois |
| --- | --- | --- |
| Desktop 1440 × 1000, escala 1/zoom 100% | [Consulta vertical](pro-v2-refinement/screenshots/after-desktop-documento-original.png) | [Conferência lado a lado](pro-v2-assessment/screenshots/after-desktop-conference.png) |
| Mobile 390 × 844, escala 1/zoom 100% | [Consulta anterior](pro-v2-refinement/screenshots/after-mobile-documento-original.png) | [Dados](pro-v2-assessment/screenshots/after-mobile-data.png) · [Original](pro-v2-assessment/screenshots/after-mobile-original.png) |

Diferenças explícitas: o diálogo atual consulta identificação/estado, não contém a grade de edição E.2. O revisor continua em sua rota e composição anterior, com os mecanismos de salvamento/versionamento existentes. A troca para esse revisor ainda não preserva toda a busca/rolagem local ao desmontar a listagem. Dados preparados separados, prévia de incorporação, confirmação/recibo e candidatos dependem da OFX-87/88. Relações documentais preservam a apresentação anterior como consulta secundária. A consulta do original permanece restrita aos formatos suportados pelo serviço real, atualmente PDF nesse diálogo.

## Validação executada

| Verificação | Resultado |
| --- | --- |
| PRO completo | 559 testes / 88 arquivos aprovados; 274,39 s. Log local `tmp/pro-v2-assessment/vitest.log`. |
| Componentes afetados após composição final | 20 testes em dois arquivos aprovados; 50,03 s. |
| Build + TypeScript | Next 16.4.6, 13 páginas estáticas; aprovado. O primeiro build detectou opção inválida no teste novo (`exact`); corrigida antes do build final. |
| Lint | ESLint zero erros, três avisos anteriores em `public/privacy-consent.js`; Ruff backend/script, texto/navegação e UTF-8/mojibake aprovados. |
| Conferência e navegação reais | [Resultado](pro-v2-assessment/screenshots/results.json): login, pesquisa, PDF/download real, alternância móvel sem perder original, Escape/retorno, relações opcionais, entrega, paginação/rolagem; sem mock de requisição, sem erro no browser. |
| Jornada financeira preservada | [Resultado](pro-v2-assessment/screenshots/financial-results.json): 87 movimentos inalterados, HTTP 200 nas consultas autorizadas e 404 para outra empresa/proprietário/original, avisos de totais incompletos e destino corretos; ida/volta, reload e mobile aprovados. |
| Backend completo | 5941 passed, 6 skipped, 2 xfailed, 3 warnings in 1833.22s (full default backend runner). Skips: 5 legacy browser environments, 1 Tesseract unavailable. Xfails: 2 pre-existing synthetic PDF gaps. JUnit: tmp/test-runs/20261201T102536Z-753b2d82/junit.xml |
| Regressão do navegador legado | Workspace browser suite: 4 scenarios passed (workspace, idle_navigation, organization/received statements, document_preparation); V2 disabled build passed. Essa suíte usa fixtures/interceptação de API e não é apresentada como evidência da jornada integrada real. |

Tentativa inicial de Vitest dentro do sandbox falhou ao criar processo (`EPERM`); executado novamente fora dele. Isso não foi contado como teste vermelho funcional. Regressão nova verifica a conferência pelo arquivo, detalhes abertos, destino real do revisor e retorno; não replica cada texto. Nenhuma falha intermediária foi contada como aprovação.

A inspeção do CI anterior (#649) encontrou uma corrida em `smoke_received_statements.py`: o indicador de carregamento já estava visível, mas a requisição ainda não havia chegado ao interceptor. O teste agora aguarda essa chegada com limite de cinco segundos antes da mesma asserção de requisição única; nenhum cenário foi removido. Foi gerado também um build com V2 desligada para revalidar a suíte `workspace`.

## Experimentar localmente

Preview: **http://127.0.0.1:3190/dashboard**. Usuário sintético `preview@example.test`, senha `Preview-v2-local-2026!`. API real em 8090, PostgreSQL local descartável; build isolado com fonte desta branch. Os comandos de inicialização continuam no [guia anterior](pro-v2-refinement.md#como-experimentar).

1. Abra Café Aurora → Documentos; pesquise `1081` e consulte o arquivo.
2. Abra PDF original, compare identificação, conta/período disponíveis e estado; baixe o original. Feche com Escape e confira que a busca permanece.
3. No celular, alterne Dados do documento/Original e volte à listagem.
4. Abra Outras consultas → Relações documentais para conferir a capacidade antiga preservada; Entrega/ZIP continua independente.

Este preview continua limitado à consulta documental e às operações de cadastro já autorizadas pelo auxiliar anterior. **Não é prova de upload, revisão com escrita ou incorporação V2.** Nenhuma dessas jornadas foi declarada concluída. Os smokes V2 de consulta não usam respostas simuladas; os dados são sintéticos e persistidos em PostgreSQL. O próximo ambiente de aceite integrado deverá permitir efetivamente enviar, revisar, salvar e incorporar, após aprovação e implementação dos contratos.

## Entrega e limite de autorização

Branch `feat/pro-v2-incorporation-assessment`, sobre `feat/pro-v2-ux-refinement`; PR usa #649 como base para isolar este objetivo. `main` foi atualizada antes do início. UX Lab preexistente preservado, sem staging. Rollback da apresentação: reverter o commit ou desligar a apresentação V2 e recompilar; sem rollback de dados. Feedback registrado em OFX-87/88/89/90/91/92; nenhuma dessas jornadas foi marcada como concluída.

A avaliação arquitetural está concluída como proposta. A próxima ação depende da aprovação expressa das decisões no documento técnico; testes aprovados não concedem aprovação de experiência nem rollout.
