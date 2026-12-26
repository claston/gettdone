# Tempo e cobertura do gate PRO

Na PR para `main`, o agregado publica `lint-and-tests`, o contexto exigido pela
proteção junto com `analyze (python)` do CodeQL. Ele aguarda o PRO, o backend,
os testes históricos, os comparadores e as validações adicionais aplicáveis.
Em push, o agregado mantém o nome `pro-quality`. O worker continua exigindo
`lint-and-tests`, `pdf-golden` e `pro-quality` no push do commit exato de `main`.

## Organização

| Execução | Validações |
| --- | --- |
| `pro-checks` | Todos os testes Vitest, ESLint e TypeScript. |
| `pro-browser (workspace)` | Build de produção, workspace com 12 documentos e 541 linhas, resposta de confirmação atrasada em 6 segundos, navegação após inatividade. |
| `pro-browser (pdf)` | Build de produção, sincronização PDF/linhas, marcações manuais, navegação, relatórios financeiros e exportação. |
| `pro-browser (central)` | Módulos da Central e isolamento financeiro do conversor com PostgreSQL. |
| `pdf-golden` | Testes golden, restante da suíte em quatro processos, compatibilidade de PDF e revisão. |
| `backend-tests` (em push de `main`, `lint-and-tests`) | Lint, navegação, jornadas no Chromium e testes de migração e rollback com PostgreSQL. |

Cada suíte de navegador compila o mesmo commit e lockfile em modo de produção
com `NEXT_PUBLIC_API_URL=/` e usa servidor Next próprio. Os cenários de cada
suíte são sequenciais para preservar a medição de desempenho. Workspace e
Central usam bancos descartáveis independentes. A suíte PDF intercepta HTTP.

`scripts/run_pro_browser_suite.py` aguarda o servidor por até 30 segundos, executa
os cenários mesmo se o primeiro falhar e retorna falha se qualquer um deles
não passar. O resultado e a duração de cada cenário ficam em
`tmp/pro-browser-suites/suite-*.json`. Logs, screenshots e HTML de diagnóstico
continuam nos artefatos `pro-workspace-acceptance-<suíte>`.

## Resultado da integração

O push da branch testa sua ponta e compara com `origin/main`. A PR testa o
merge simulado e compara com a base do evento. Em push de `main`, a referência
é o commit anterior. Confira evento, commit, árvore e base no resumo do job.
Se houver divergência, investigue as duas execuções antes de integrar. Uma
mudança de destino ou uma PR anterior à adoção pode exigir atualizar a branch
ou reabrir a PR para gerar os checks do merge atual.

Na PR para `main`, `scope` verifica os dois pais do merge e compara tanto
base...ponta quanto base..merge, inclusive exclusões e renomeações. Os caminhos
de `scripts/ci_scope.py` selecionam os workflows locais de imagem da API,
worker Debian e classificação fiscal. A seleção percorre o diff completo.
Cada chamada deve terminar com sucesso e devolver a confirmação do último job.
Só uma exclusão explícita permite pular a chamada. Erro ao calcular o escopo,
job ausente, cancelamento ou falta de evidência bloqueiam o agregado.
O código das chamadas tem apenas leitura do conteúdo e não herda secrets.

Cada membro da matriz publica uma saída distinta. Os relatórios JUnit de
golden, PostgreSQL e testes dirigidos do PRO devem conter testes executados sem
skips. Na suíte geral, essa exigência vale para H3, conservação e identidade
OFX. As integrações opcionais mantêm seus critérios de execução.
Em reexecuções parciais, confira o conjunto de resultados da mesma execução.
Se faltar evidência, reexecute o workflow completo no mesmo commit ou atualize
a PR se a base mudou. Nunca aprove por nome de branch ou por um push paralelo.

## Preparação do navegador

`scripts/requirements-pro-browser.txt` contém somente Playwright e as três
dependências das fixtures/da geometria PDF: pytest, pypdf e pypdfium2. Um teste
exige que as três versões compartilhadas sejam iguais às do backend. Playwright
foi fixado em `1.64.1`. Workspace e Central também instalam as dependências
do backend descartável.

O cache pip tem chave baseada nessa lista. O navegador instalado é apenas o
Chromium headless shell que os scripts já usavam (`launch(headless=True)` sem
`channel`). `--only-shell` evita baixar o Chromium de interface gráfica, conforme
a [documentação do Playwright](https://playwright.dev/python/docs/browsers#chromium-headless-shell).
As bibliotecas do sistema continuam sendo instaladas com `install-deps chromium`.
Python, pacotes do sistema e navegador aparecem em etapas separadas para medir
exatamente a origem de um atraso.

A lista de espelhos já fornecida pelo runner passa a priorizar
`https://archive.ubuntu.com/ubuntu/`; Azure e security continuam como fallbacks.
Somente as prioridades 1 e 2 dos dois endereços conhecidos são trocadas. As
assinaturas, versões e dependências exigidas pelo APT são preservadas. O formato
é o do [configurador oficial do runner](https://github.com/actions/runner-images/blob/main/images/ubuntu/scripts/build/configure-apt-sources.sh).

O gate agregado usa `always()` e verifica explicitamente os resultados de todas
as dependências: um job pulado pode aparecer como aprovado nas regras do GitHub,
por isso não se pode depender apenas do skip implícito do job agregador. Veja a
[documentação de condições do GitHub](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions).

## Medição e limites

Na base `6501f758`, o [CI 40055026066](https://github.com/claston/gettdone/actions/runs/40055026066)
levou **138 segundos** no `pro-quality`: 33 segundos para preparar Python/navegador
e 54 segundos para os testes de navegador. Na execução anterior
[40049808465](https://github.com/claston/gettdone/actions/runs/40049808465), o total
foi **187 segundos**, com 56 segundos de preparação e 67 de aceitação.

A comparação da versão nova deve medir desde o início do primeiro job PRO até
o término de `pro-quality`, incluindo filas entre jobs. A duração de poucos
segundos do agregador isolado não representa o tempo total do gate. Tempos de
fila, download e runner variam; cache frio deve ser identificado na medição.

No primeiro push da otimização, o conjunto PRO terminou em **108 segundos**
([CI 40057404489](https://github.com/claston/gettdone/actions/runs/40057404489)),
22% abaixo dos 138 segundos da base. Outra execução levou 463 segundos: o
espelho Azure baixou 25,9 MB em 6min21s, a 68,1 kB/s; os cenários passaram.
Esse atraso motivou a preferência do arquivo oficial HTTPS, sem retirar nenhum
pacote ou teste. O problema do espelho também está registrado no
[repositório dos runners](https://github.com/actions/runner-images/issues/12949).

A paralelização troca tempo de espera por mais runners simultâneos, com alguma
repetição de instalação e build. Não há teste ignorado por caminho alterado,
resultado de teste em cache ou afrouxamento de limites. As validações do backend,
golden PDFs e comparação com a versão base permanecem no mesmo workflow.

Na validação completa apareceu também uma dependência de ordem nos testes SSE:
clientes sem lifespan compartilhavam o controlador de capacidade do processo.
O módulo agora isola o lifespan por teste e exige `active_count == 0` após a
liberação real do worker, com espera limitada a dois segundos. As asserções dos
endpoints e o limite de produção não foram alterados; um vazamento de slot faz
o teste falhar em seu próprio teardown, em vez de bloquear o teste seguinte.

Para investigar instabilidade, restaure primeiro a execução serial do candidato
Debian ou o serviço PostgreSQL da suíte PDF, mantendo o agregado. Se precisar
reverter a integração dos workflows, restaure também os gatilhos de PR de cada
workflow chamado. Antes de integrar, verifique manualmente todos os resultados
da PR até restabelecer a cobertura obrigatória. Não há migração de dados.
