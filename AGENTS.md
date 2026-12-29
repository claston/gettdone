# AGENTS.md

## Escolha pelo efeito da mudança

Trabalhe na árvore correta. Leia só os trechos aplicáveis e combine as rotas quando os riscos se acumularem. Se uma Skill não aparecer no cliente, abra o link diretamente. Se tocar em PRO, siga também [pro/AGENTS.md](pro/AGENTS.md).

- **Documentação ou investigação passiva** — verifique fontes, referências e limites da evidência. Respeite pedidos de somente leitura. Não execute mudanças ou testes fora do escopo autorizado.
- **Apresentação** — confira texto, navegação, ações e foco no desktop e no celular. No Free V1 preserve uma página, sem login nem painel no MVP, do envio ao processamento, prévia e download. Mostre `Menu` só no celular. Veja [destinos](scripts/lint_frontend_navigation.py), [visibilidade](scripts/smoke_acquisition_survey.py) e [mensagens ao cliente](docs/delivery.md#mensagens-ao-cliente). Qualifique financeiramente se mudar significado, aviso crítico ou ação financeira.
- **Função ou infraestrutura** — identifique contrato, testes de fronteira e workflow afetados. Confira compatibilidade, segurança e reversão. Para o worker consulte [isolamento](docs/worker-runtime-isolation.md).
- **Produto ou fronteira entre módulos** — identifique o problema e quem usa o resultado. Consulte [jornadas e responsabilidades](docs/architecture.md#jornadas-independentes) ao compartilhar capacidades. Para novo domínio, inclusive DDA, comece por [eventos e elegibilidade](docs/architecture.md#domínios-e-saídas) e [títulos](docs/generic-title-reports.md) quando aplicável.
- **Recusa ou erro de leitura, inclusive perda ou sinal incorreto** — [investigue o documento](.agents/skills/investigate-financial-document/SKILL.md). Antes de ler material particular confira [autorização e isolamento](.agents/skills/investigate-financial-document/references/private.md). Sem original, delimite a [prova sintética](.agents/skills/investigate-financial-document/references/equivalence.md).
- **Mudança ou revisão financeira** — inclusive interpretação, identidade OFX, persistência, restauração, exportação e publicação, siga [qualificação e revisão](.agents/skills/qualify-financial-change/SKILL.md) e o [mapa pelo efeito](docs/financial-contracts.md). Antecipe a revisão independente quando autorizada e disponível.

## Limites e invariantes

Atue com autonomia no escopo autorizado, inclusive para publicar branch ou PR. Aproveite autorizações explícitas ainda válidas. Dados privados, coleta adicional, produção e sua infraestrutura, serviços pagos, operações destrutivas, política comercial, decisões arquiteturais relevantes, referências protegidas, H6, merge e deploy exigem autorização própria. Nunca publique dados particulares em código, logs, revisões ou CI.

PDF para OFX é o foco atual. Preserve o motor determinístico e a independência do conversor. Reutilizar o motor não exige a mesma tela, cadastro de empresas, organização permanente ou Central Financeira. Extração, revisão e exportação não incorporam dados. A [incorporação](docs/financial-contracts.md#cf-12-incorporação) exige confirmação explícita, autorizada, idempotente, versionada e auditável. Reprocessar não sobrescreve o aceite, correções, histórico ou vínculos.

Free e PRO compartilham regras de conversão, validação e alertas financeiros. Preserve origem, sentido e repetições por ocorrência. Em [blocos de extrato](docs/financial-contracts.md#extratos-em-blocos), inclusive OCR, separe cobertura de legibilidade. Não invente dados, ajuste valores para fechar saldos ou apresente resultado parcial como completo. Diferencie revisão documental de erro específico.

Mesmo em alterações financeiras pequenas, avalie conservação S2 após reconhecimento, identidade OFX FITID V2 e [necessidade de H6](.agents/skills/qualify-financial-change/SKILL.md). Se houver diferença protegida nova, mantenha a candidata local até o aceite humano específico. [Aceites anteriores](docs/rel-03-5-4-auditoria.md#aceite-h6) não se transferem.

## Trabalho e validação

1. Antes de nova tarefa atualize a `main` local de `origin/main`. Em modo somente leitura, respeite a restrição e registre a base disponível. Para alterar código ou documentação crie uma branch focada. Siga o [ciclo de worktrees](docs/worktree-maintenance.md), preserve sessões, PRs e evidências e informe criações, remoções e permanências com motivo. Manutenção de outra sessão exige autorização explícita.
2. Prefira TDD, confirme a falha quando pertinente e faça mudanças incrementais verificáveis. Use o Python do venv do projeto quando disponível. Considere produção já implantada. Para [API, conciliação e migrações](docs/delivery.md#compatibilidade-e-api), siga os controles específicos antes de implementar.
3. Para toda alteração execute lint configurado e suíte completa antes de concluir. No Codex Windows execute **todo pytest e o runner fora do sandbox desde a primeira tentativa**. Planeje com `python scripts/test_backend.py --impacted --dry-run --explain`. Confira lacunas, mudanças globais e skips. Acrescente testes por comportamento e execute `--impacted`. Plano vazio ou parcial não aprova a entrega.
4. Antes de qualificação custosa execute o [preflight](docs/test-runtime.md#preflight-local), automático em `--impacted` ou isolado com `python scripts/test_backend.py --preflight`. Investigue achados do worker antes de prosseguir. Para seleção de movimentos, valores, sinais, saldos, associação ou conservação, em `backend` rode `python -m tests.h3_finance list --path <changed-file>` e `python -m tests.h3_finance quick`. Examine [diagnósticos H3](docs/h3-finance.md#diagnóstico-e-reprodução) à parte. Inclua `backend/tests/test_h3_finance.py` na seleção por impacto.
5. Para a suíte integral prefira `scripts/test-backend.ps1` ou `python scripts/test_backend.py` sem filtros. O runner gerencia workers, evidências e diretório temporário. Fora dele use `--basetemp` exclusivo da tarefa no temporário local do usuário e remova apenas esse diretório ao terminar. Preserve controles financeiros e validação da imagem construída.
6. Use Conventional Commits. Siga [entrega e checklist da PR](docs/delivery.md#publicação) quando autorizada, após os testes. Nunca integre diretamente na `main`.
