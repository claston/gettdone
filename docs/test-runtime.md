# Execução dos testes com pouca memória

Execute `scripts/test-backend.ps1` na raiz do checkout, ou `python scripts/test_backend.py` com o ambiente virtual do projeto ativado. Sem filtros, o runner solicita a suíte completa, incluindo os testes `pdf_golden` e `real_http`. Dependências opcionais continuam usando os critérios de skip dos próprios testes.

## Preflight local

Use o venv do projeto em checkout confiável. Em contribuições não confiáveis,
use ambiente isolado sem segredos e verificadores de origem confiável.

1. Planeje com `python scripts/test_backend.py --impacted --dry-run --explain`.
   Confira a base, os caminhos sem correspondência e os testes adicionais.
2. Rode `python scripts/test_backend.py --impacted` com os complementos. Antes
   do pytest, o runner confere o diff, roda Ruff para fontes Python do backend
   alterados e verifica os fontes da aplicação do worker quando aplicável.
   Para começar por outra qualificação, use `python scripts/test_backend.py --preflight`
   isoladamente. Ambos aceitam `--base`, com padrão `origin/main`.
   O planejamento não executa verificações. Um plano vazio continua sem aprovar testes.
3. Investigue recusas e faça os testes dirigidos de domínio, H3 e revisão quando
   aplicáveis. Execute a suíte integral sem filtros, lint completo e os
   comparadores exigidos. Os lints de texto e navegação já rodam no pre-commit.
4. Confirme a CI e a imagem final. Cada execução avalia seus próprios arquivos,
   sem cache de aprovação. Nova alteração exige requalificação pertinente.

O runner compara commits desde a bifurcação, índice e edição local separadamente
com `git diff --check`. A seleção inclui arquivos novos não ignorados. Ruff
verifica os arquivos atuais e amplia para o backend em lotes grandes. Mudanças
Python em `backend/app`, Dockerfiles Lambda, requisitos do worker e verificadores
de fontes acionam `scripts/worker_sources.py`. Ele lê as instruções de cópia
de `Dockerfile.lambda` e as regras de seu `.dockerignore`, aplicando o mesmo
verificador de servidor e QUIC da imagem. Sintaxe de empacotamento não suportada
exige revisão. Uma ocorrência em comentário ou nome de método também deve ser
investigada. Não altere a regra para aceitar a ocorrência.

A prévia também exige os pontos de entrada do worker e módulos essenciais à
inicialização. A imagem candidata ainda verifica os fontes reais em `/var/task/app`. A CI
compara a quantidade e o SHA-256 dos caminhos relativos e bytes com a seleção
dos arquivos Python do checkout do próprio runner. Essa prova não abrange
arquivos de dados, layouts ou prompts. Diferença ou evidência ausente bloqueia a
validação. Não compare o hash bruto entre checkouts com finais de linha
diferentes. O preflight não comprova dependências, bibliotecas nativas, TLS,
inventário Debian, canários, SBOM ou ausência de vulnerabilidades.

## Seleção durante o desenvolvimento (HE-08.2)

Com o ambiente virtual ativo, use os mesmos argumentos no Python ou no wrapper PowerShell.

```sh
python scripts/test_backend.py --impacted --dry-run
python scripts/test_backend.py --impacted --dry-run --explain
python scripts/test_backend.py --impacted
python scripts/test_backend.py --impacted --base origin/main backend/tests/test_review_regions.py
python scripts/test_backend.py
```

- Atualize a referência local antes de planejar. O runner usa o ancestral comum de `HEAD` e `origin/main` (ou `--base REF`), sem buscar dados na rede. Soma os caminhos dos commits, do índice, das edições locais e dos novos arquivos não ignorados. Uma renomeação conta pelos dois caminhos.
- Entram os testes novos e alterados em `backend/tests`, além de arquivos ou IDs explícitos como `backend/tests/test_pdf_parser.py::test_nome`. Para `modulo.py`, procura `test_modulo.py`, `test_modulo_*.py` e `modulo_test.py`. Um módulo inteiro já inclui seus casos. Para outros filtros do pytest, use o modo convencional.
- `--dry-run` lista a seleção sem coletar ou executar testes nem criar relatórios. `--explain` mostra cada motivo. Plano vazio retorna 5 e base inválida retorna 2. A execução mantém o código do pytest. Confira os casos ignorados no JUnit, cuja contagem de skips inclui xfail.
- Confira `Unmatched` e acrescente casos de efeitos indiretos. Mudanças globais, como configuração, dependências, runner e `conftest.py`, aparecem em `Global changes`. **Sempre execute a suíte completa sem filtros antes da entrega**, inclusive após aprovação parcial. Valide também os fluxos afetados fora do pytest.

### Retrospectiva com dados sintéticos

Planos em worktrees isolados, sem caminhos explícitos. Os números comparam o primeiro commit e o último de cada PR contra a mesma base. As quatro primeiras linhas medem seleção, sem inferir aprovação dos testes.

| PR | Base | Inicial → final | Módulos | Limite observado |
| --- | --- | --- | --- | --- |
| #706 | `e914690` | `131972c` → `e88d4c6` | 1 → 2 | O teste de colunas Unicred entrou por ter mudado. Não houve par para `native_unicred_grid.py`. |
| #707 | `1f1f6fa` | `7fb518e` → `8c27d6f` | 36 → 37 | A família do parser inclui Unicred. Como na #706, o plano inicial não cobre a verificação de compatibilidade dos PDFs na CI. |
| #715 | `df9122f` | `a5ef820` → `43dfb9a` | 39 → 39 | Inclui controles do Itaú. Faltam pares diretos para `itau_complete_rows.py` e `itau_complete_table.py`. Não executa o frontend. |
| #716 | `1fc8fa2` | `39aef7e` → `ca95fd1` | 6 → 6 | `review_commands.py` não selecionou `test_review_command_service.py` nem `test_review_regions.py`. Executados à parte, os dois casos falharam em `39aef7e` e passaram em `30b4ce0`. |
| #717 | `9df37e2` | `fd9f717` → `4ff157b` | 45 → 45 | Cinco caminhos sem par, inclusive `grouped_controls.py`. A mudança em `pdf_parser.py` incluiu as oito regressões registradas e revelou mais uma. |

Na #717, o pytest registrou 499 sucessos e nove falhas na candidata. Oito ocorreram em `test_pdf_parser.py` (cinco de escolha do leitor e três de abertura) e uma em `test_pdf_parser_itau_examples.py` (aplicações e sinal negativo). Os mesmos nove IDs passaram na base e na correção, com 509 sucessos na seleção corrigida. O planejamento local levou de 0,245 a 0,399 s nos dez planos iniciais e finais.

## Paralelismo e resultados

- `--workers auto` é o padrão. Reserva 512 MiB e estima 640 MiB por worker, com limite de quatro processos e da quantidade de CPUs. É uma estimativa conservadora, não um limite imposto de memória.
- No Windows, considera o menor valor entre memória física disponível e capacidade disponível de commit. No Linux, considera `MemAvailable` e, quando presentes, os limites de cgroup v2. Sem informação confiável, escolhe um processo.
- Quando seleciona um processo, usa `pytest -n 0`, evitando criar também um controlador xdist. Uma máquina com aproximadamente 790 MiB livres segue esse caminho.
- `--workers 2` ou `PYTEST_WORKERS=2` permite uma decisão explícita. O runner avisa se a escolha exceder seu orçamento estimado; não inicia processos adicionais durante a execução.
- Um lock do sistema operacional impede duas execuções pelo runner no mesmo checkout. Ele não controla comandos pytest diretos nem outros checkouts.
- Cada execução preserva `junit.xml` e `run.json` em `tmp/test-runs/<UTC-id>/`. O JSON registra comando, workers, memória disponível, duração e código de saída. O XML permite comparar tempos por caso.
- O diretório temporário exclusivo fica no temp local do usuário e é removido em saídas normais, falhas e interrupções tratadas. Um encerramento forçado do processo pode impedir essa limpeza.

No Codex Windows, execute também o runner com `sandbox_permissions: require_escalated`, conforme `AGENTS.md`. Para rodar só um arquivo, passe seu caminho após os argumentos do runner; para medir uma regressão, mantenha iguais a seleção, os recursos externos e a quantidade de processos.

## Trabalho repetido eliminado

Os testes HTTP reutilizam um listener TCP por processo. Cada caso mantém seu próprio ciclo de inicialização e encerramento do FastAPI, overrides, armazenamento e clientes. A infraestrutura aguarda tarefas de background antes de encerrar o ciclo e liberar o próximo caso. Cookies pertencem aos clientes, e conexões remanescentes são fechadas na troca de aplicação.

O cliente de teste continua sendo HTTPX sobre TCP real. Seu transporte aceita somente HTTP em `127.0.0.1`, rejeita HTTPS e destinos externos e ignora proxies do ambiente. Isso evita carregar certificados TLS em cada cliente para requisições locais sem TLS. Nenhum cliente de produção é alterado.

As instâncias SQLite de teste em memória recebem uma cópia independente do banco inicializado uma vez por processo, assim como já acontecia com os arquivos SQLite temporários. Bancos existentes e PostgreSQL continuam percorrendo a inicialização habitual; dados de um teste não entram no template.

As fixtures canônicas de PostgreSQL continuam criando schemas novos e executando todas as migrations reais. A preparação chama Alembic no mesmo interpretador, preserva o logging do pytest e restaura as variáveis de ambiente depois. Testes explícitos de CLI, upgrade e rollback continuam exercitando subprocessos. A preparação aceita apenas os bancos locais descartáveis já autorizados pelos testes.

## Limites da comparação histórica

O resultado de aproximadamente 40 segundos foi obtido com cerca de 1.260 testes e quatro workers. Em novembro, a suíte já tinha 4.051 casos; execuções seriais, preparação repetida e pressão de memória elevaram o tempo. Não se deve comparar diretamente os dois tempos como se a carga e o hardware disponível fossem iguais.

A otimização mantém as asserções e a seleção dos testes existentes. Não altera timeouts dos clientes, não remove testes lentos e não modifica código, migrations ou configurações de produção.

## Medições locais em 3 de novembro de 2026

Máquina Windows com aproximadamente 8 GB de RAM total. O runner encontrou apenas 778 MiB disponíveis ao iniciar a execução completa otimizada. Ambas as execuções completas abaixo foram seriais e sem habilitar as integrações opcionais de PostgreSQL.

| Execução | Resultado | Tempo do pytest |
| --- | --- | --- |
| Antes da alteração | 3.993 aprovados, 1 falha por timeout HTTP, 55 skips, 2 xfails | 1.141,54 s |
| Depois da alteração | 4.025 aprovados, 55 skips, 2 xfails | 358,11 s |

Redução observada de 68,6%, ou aproximadamente 3,2 vezes mais rápido. A execução otimizada adicionou 31 casos de regressão de infraestrutura e aprovou o caso que antes falhou; não excluiu casos existentes. O tempo total do processo, incluindo inicialização e término do pytest, foi 360,958 s. O XML ficou em `tmp/test-runs/20261103T122312Z-1d3f787b/junit.xml`.

Na amostra dos mesmos nove casos de `test_oct28_new_statement_failures_http.py`, a soma dos tempos por caso caiu de 11,218 s para 3,145 s. Essa comparação usa os mesmos identificadores de teste nos dois XMLs, sem misturar os testes novos com a amostra original.

Os valores são observações desta máquina, não garantias de tempo para qualquer hardware. A medição completa ainda está acima dos 40 segundos históricos; a suíte atual é mais de três vezes maior e a medição usa um único processo. Compare futuras execuções pelos relatórios retidos e registre separadamente a habilitação das integrações PostgreSQL.

Validações complementares: 82 testes de PostgreSQL e infraestrutura aprovados em 141,77 s, incluindo upgrade/downgrade/reupgrade, processos concorrentes e contratos HTTP; 36 testes pelo wrapper PowerShell em modo automático aprovados em 3,19 s, escolhendo um processo com 685 MiB livres; e 45 regressões de HTTP/SQLite/runner aprovadas com dois workers em 17,04 s. A última execução usa um override intencional para verificar isolamento entre workers, não como recomendação para uma máquina com pouca memória.
