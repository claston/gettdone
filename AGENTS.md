# AGENTS.md

## Working Agreement

This document defines the default execution rules for the `gettdone` repository.

### Escolha pelo efeito da mudança

Leia só as fontes aplicáveis na árvore de trabalho correta, inclusive [as regras de PRO](pro/AGENTS.md) se tocar em PRO. Combine riscos. Nenhuma rota dispensa as validações e proteções abaixo. Se uma Skill não aparecer no cliente, abra o link diretamente.

- Documentação ou investigação passiva — confira fontes, referências e limites. Respeite pedidos de somente leitura.
- Apresentação — siga Customer-facing Messages, confira o fluxo em desktop e celular, texto e navegação. Só avance para qualificação financeira se a mudança afetar significado, avisos críticos ou ações financeiras.
- Função ou infraestrutura — identifique o contrato, testes de fronteira e workflow afetados. Confira compatibilidade, segurança e reversão. Para o worker consulte [isolamento](docs/worker-runtime-isolation.md).
- Recusa, leitura ou sinal incorreto — [investigar documento](.agents/skills/investigate-financial-document/SKILL.md). Antes de acessar material particular, confira [autorização e isolamento](.agents/skills/investigate-financial-document/references/private.md). Sem original, delimite a prova sintética.
- Mudança ou revisão financeira, inclusive identidade OFX, persistência e publicação — [qualificar e revisar](.agents/skills/qualify-financial-change/SKILL.md). Avalie conservação S2, FITID V2 e aprovação humana H6 mesmo em alterações pequenas. Antecipe a revisão independente quando autorizada e disponível.

Atue dentro do escopo da atividade, inclusive para publicar branch ou PR. Aproveite autorizações explícitas ainda válidas. Exigem autorização própria os dados privados, coleta adicional, produção e sua infraestrutura, serviços pagos, operações destrutivas, política comercial, referências protegidas, H6, merge e deploy. Nunca publique dados particulares em código, logs, conversas de revisão ou CI.

### Estratégia de produto e desenvolvimento modular

1. O OFX Simples desenvolve produtos completos a partir de capacidades de software reutilizáveis.
2. Produtos, capacidades técnicas e módulos de apresentação são conceitos diferentes.
3. O Conversor PRO é um produto independente: sua jornada de conversão, revisão e exportação não exige cadastrar empresas, organizar documentos permanentemente ou utilizar a Central Financeira. Seu motor também pode ser utilizado como capacidade interna de outros produtos, sem dependência da interface do conversor.
4. A organização documental é uma capacidade compartilhável e não deve ser presumida como produto comercial independente.
5. Cada produto deve possuir uma experiência própria, orientada ao problema que resolve.
6. Reutilizar engenharia, contratos, componentes e conhecimento de domínio não significa reutilizar obrigatoriamente telas, menus e jornadas antigas.
7. Não expor entidades, estados, estruturas de persistência ou etapas internas de arquitetura sem valor operacional para o usuário.
8. Uma capacidade existente não precisa possuir interface própria nem ser exposta em todos os produtos.
9. Evitar acumular funcionalidades apenas porque já foram implementadas.
10. Priorizar jornadas verticais pequenas, completas e utilizáveis, capazes de demonstrar valor de produto.
11. Desenvolver novas capacidades de maneira incremental, considerando reutilização concreta por produtos futuros.
12. Modularidade não implica automaticamente microsserviços, novos bancos, repositórios ou infraestrutura distribuída.
13. Preservar a independência dos produtos existentes e evitar regressões.
14. A experiência aprovada no UX Lab deve orientar a implementação, sem ser silenciosamente reinterpretada pelas limitações das interfaces anteriores.
15. Preservar integridade, rastreabilidade, autorização, auditoria e autoridade única dos dados. Documento de origem, extração, preparação revisada e dados incorporados têm ciclos de vida distintos; extração não implica incorporação financeira. A incorporação exige confirmação explícita, idempotente, autorizada, versionada e auditável. Reprocessamento não sobrescreve automaticamente dados incorporados, suas correções, histórico ou vínculos.
16. Decisões experimentais de produto podem ser reconsideradas. Preservar conhecimento e investimento técnico não obriga a preservar indefinidamente experiências experimentais; isso não autoriza excluir código, dados ou funcionalidades em produção.
17. Antes de acrescentar um módulo, menu ou fluxo, identificar qual problema concreto do usuário ele resolve.
18. Evitar reescritas integrais e generalizações prematuras. Preferir fronteiras claras e reutilização comprovada.

## Branching Rules

1. Always update local `main` from `origin/main` before starting a new task.
2. Always create a new branch for any code or documentation change.
3. Branches should stay focused on one objective.
4. Follow the [worktree lifecycle](docs/worktree-maintenance.md). Report worktrees created, removed or retained and why. Preserve open PRs and evidence. Only maintain another session's worktrees on explicit authorization.

## Development Rules

1. Prefer TDD for implementation work:
   - write or update tests first
   - run tests and confirm failure when appropriate
   - implement the change
   - run tests again and confirm success
2. Keep refactors incremental and verifiable.
3. Use Conventional Commits for every commit.
4. Always run Python tooling through project virtual environment (`venv\Scripts\python.exe`) when available.
5. Keep the original Free V1 converter aligned with its product constraints; these do not prescribe the experience of other products:
   - single-page flow
   - no login/dashboard in MVP
   - upload -> processing -> preview -> report download
6. Frontend copy and responsiveness baseline:
   - all user-facing PT-BR text must use proper Portuguese accents/casing (avoid unaccented fallbacks)
   - mobile menu toggle (`Menu`) must be hidden on desktop and only visible on mobile breakpoints
7. Text encoding baseline:
   - all frontend text files (`.html`, `.css`, `.js`) must be saved as UTF-8
   - before finalizing, run a mojibake scan for common broken sequences (for example: `Ã`, `Â`, `â€`, `�`)
   - if mojibake is found, fix the source text in-file (never rely on browser/runtime workarounds)

## Customer-facing Messages

1. Translate technical states into the customer's problem, its practical impact, and a real next step. This applies to frontend copy and backend messages displayed by the frontend. Keep implementation details (for example, canonical records, legacy converters, workers, queues, feature flags, and internal source states) in logs or support diagnostics unless they are necessary for a customer decision. Useful terms such as PDF, XML, and OFX are allowed when relevant to the task.
2. Keep the primary message short. Omit zero-count conditions, repeated warnings, and irrelevant status details. Use correct singular/plural forms. Optional details must help the customer understand or resolve the issue rather than expose implementation history.
3. Preserve the financial meaning: explicitly disclose incomplete totals, excluded documents, uncertainty, and genuine extraction ambiguity. Do not conceal a problem to simplify the screen, invent its cause, or claim that a company-wide count applies to the selected month/account. Do not add potentially overlapping counts without a deduplication guarantee.
4. Offer only actions that exist and match the label. Verify the destination and what it can actually do. Do not promise automatic recovery, request another upload by default, or label a general document list as a specific pending file when the API does not identify that file.
5. If the code and product context do not establish an accurate, clear message or appropriate next step, ask the user/product owner before publishing that message. Explain the unresolved meaning and propose wording when possible; do not guess or fall back to internal jargon. Continue independent work while awaiting clarification.
6. Review customer-facing copy in every affected flow before delivery, including API error text surfaced in that flow. Record the review in the PR checklist (or mark it not applicable with a reason). For critical financial warnings, validate the warning's presence, relevant states, and action destination; do not create tests for every wording-only edit.

## Financial Extraction Product Vision

For conversion, balances, financial validation, review, restoration or export, consult the [financial contracts map](docs/financial-contracts.md) on demand. Identify affected contracts and supplement automatic test selection by behavior when needed.

For changes to movement selection, amounts, signs, balances, association or conservation, use the [H3 financial properties](docs/h3-finance.md). From `backend` with the project venv, run `python -m tests.h3_finance list --path <changed-file>` and `python -m tests.h3_finance quick`. Review relevant diagnostics separately and add `backend/tests/test_h3_finance.py` to the impacted selection. Keep the full suite.

Free and PRO use the same conversion, financial validation, and review-warning rules. Do not introduce product-specific exceptions to these rules. A generic document review recommendation must not imply a concrete error in every transaction; retain specific warnings where there is evidence of a field-level problem.

1. The product extracts financial transactions from documents, primarily bank statements but not exclusively. Supported financial reports must preserve their original financial meaning.
2. A missing header, multiple months/periods, repeated monthly opening balances, or restarted page counters must not, by themselves, reject readable transactions. Apply this policy across readers and representations, including native PDFs and OCR.
3. Identify independent statement blocks, extract all their movements, attempt reconciliation within each block, and combine the results while preserving dates, values, signs, legitimate repeated transactions, and references to the original pages.
4. Attempt continuity validation between blocks of the same account. Gaps, overlaps, unconfirmed coverage, or balances that do not reconcile require explicit review; do not invent movements, adjust amounts, remove transactions, or report a falsely validated global balance.
5. Distinguish optional coverage metadata from context needed to interpret a transaction. Never invent an unreadable year/month, amount, sign, or account association. Surface genuine extraction ambiguity; never silently omit an unreadable later block or represent a partial extraction as complete.
6. Prefer shared extraction policies over bank-specific exceptions. Include regression cases for multiple periods, repeated opening balances and pagination, continuity/review, and source provenance. Splitting an otherwise readable file manually by month is a temporary workaround, not the intended product behavior.

## Production Compatibility Rules

1. Assume the application is already deployed in production.
2. Every change must consider backward compatibility with the currently running production version.
3. Database changes must be backward-compatible by default:
   - prefer additive migrations (new tables/columns/indexes) over destructive changes
   - avoid removing or renaming columns/tables used by existing code paths without a phased rollout
   - when a breaking schema change is unavoidable, document and implement a safe migration/rollback plan
4. For migrations affecting existing data or behavior, include explicit validation steps for upgrade and rollback safety.

## Validation Rules

1. Always run test suite before finalizing work.
2. Always run lint checks when configured.
3. For API changes, run the app and validate endpoints with real HTTP requests.
4. In the Codex Windows environment, run every `pytest` command outside the filesystem sandbox on the first attempt (`sandbox_permissions: require_escalated`); do not first run the same command sandboxed. Pytest temporary-directory creation and enumeration can fail with `WinError 5` inside the sandbox, including when `--basetemp` points into the workspace.
5. For full-suite runs, use an explicit task-specific `--basetemp` under the user's local temporary directory (for example, `C:\Users\<user>\AppData\Local\Temp\gettdone-pytest-<task>`) and remove that exact temporary directory after validation.
6. Prefer `scripts/test-backend.ps1` (Windows) or the project virtual environment's Python with `scripts/test_backend.py` for full backend runs. The runner selects workers from available memory, owns and cleans its unique local temporary directory, records JUnit/timing results, and rejects overlapping runner executions in the same checkout. Keep the default full selection; use `--workers` only for an intentional override. The Windows sandbox rule above also applies to the runner.
7. During development, preview `--impacted --dry-run --explain` on the same runner, then run `--impacted` with any additional test paths. Review unmatched files, global changes and skips. Filename matching misses indirect effects. An empty plan never passes and a partial pass never replaces the full run without filters. See [test runtime](docs/test-runtime.md).
8. Run the [local preflight](docs/test-runtime.md#preflight-local) before expensive qualification. The actual `--impacted` run includes it automatically. If starting with another path, use `python scripts/test_backend.py --preflight` from the root with the project venv. Investigate any worker source finding before proceeding. Keep full tests, financial controls and built-image validation.

Minimum API validation for V1:

- one [`POST /convert` happy path](backend/tests/test_financial_document_http_real_api.py) with a supported file such as synthetic CSV
- one `GET /report/{analysis_id}` happy path
- one negative-path request (`invalid file`, `unsupported format`, or `expired/nonexistent analysis_id`)
- verify the [disabled `POST /analyze` route](backend/tests/test_analyze_report_http_real_api.py) still returns 405

When reconciliation logic changes, include at least one validation case for:

- internal transfer match
- reversal/storno match
- possible duplicate grouping

## Delivery Rules

1. Push the branch after tests pass when publication is in scope. The following PR steps apply to authorized delivery.
2. Open Pull Request using `.github/pull_request_template.md`.
3. PR body sections are mandatory and must be completed with concrete data:
   - `## Summary`
   - `## Why`
   - `## Type of change`
   - `## How to test`
   - `## Data / storage impact`
   - `## Checklist`
   - `## Risks and rollback`
4. If a PR is opened outside template standard, edit the existing PR before finalizing.
5. Prefer opening/editing PRs with:
   - `gh pr create --body-file .github/pull_request_template.md`
   - `gh pr edit <number> --body-file <filled_body_file>`
6. Include command outputs in `How to test` whenever possible.
7. Do not merge directly into `main`.

## Migration PR Checklist

For any PR that changes database schema, include this checklist in the PR body and fill with concrete evidence:

- [ ] Migration is additive or proven safe for backward compatibility with production.
- [ ] Existing API/worker code remains compatible during rollout window (before and after deploy).
- [ ] Destructive operations (DROP/RENAME/type narrowing) are avoided; if unavoidable, phased plan is documented.
- [ ] Forward path validated: migration runs successfully in a production-like environment.
- [ ] Rollback path documented and tested (or explicitly marked as not reversible with mitigation).
- [ ] Data backfill/migration strategy documented (if applicable), including idempotency and retry safety.
- [ ] Runtime impact assessed (locks, long transactions, index build strategy, expected downtime = none/minimal).
- [ ] Monitoring/alerts and post-deploy verification steps are defined.
