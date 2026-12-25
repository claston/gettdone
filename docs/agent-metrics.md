# Métricas locais do Codex

O coletor lê uma conversa (sessão) e apresenta seu consumo no terminal. Um turno
começa com uma solicitação e pode incluir várias respostas e ferramentas.
Use Python 3.11 ou superior, sem instalar pacotes. Execute na raiz do projeto
que foi o diretório de trabalho da sessão.

## Consulta de uma sessão com `inspect`

O identificador abaixo é fictício.

```powershell
python scripts/agent_metrics.py inspect --latest
python scripts/agent_metrics.py inspect --session sessao-teste
python scripts/agent_metrics.py inspect --latest --turns
python scripts/agent_metrics.py inspect --session sessao-teste --turns
```

O script procura arquivos de sessão em `CODEX_HOME/sessions` ou
`~/.codex/sessions`. Verifica o cabeçalho dos candidatos e exige o mesmo
diretório, inclusive para IDs explícitos. Worktrees diferentes ficam separados.
`--latest` usa o início da sessão principal e exclui subagentes identificados.
Confira o ID exibido, pois retomar uma conversa antiga não muda seu início.

## Atividades de engenharia

Execute na raiz de um worktree com Git disponível. Os exemplos são fictícios.

```powershell
python scripts/agent_metrics.py register --task EXP-001 --title "Investigação sintética" --category parser --complexity high --session sessao-a
python scripts/agent_metrics.py attach --task EXP-001 --session sessao-b
python scripts/agent_metrics.py show --task EXP-001
python scripts/agent_metrics.py list
```

Em `register` e `attach`, substitua `--session ID` por `--latest` para escolher
a sessão principal de início mais recente entre os worktrees do repositório.
Prefira o ID explícito quando houver atividades em paralelo. O cadastro exige
que o diretório do cabeçalho seja a raiz de um worktree existente listado pelo
Git. Outro clone, mesmo com o mesmo remoto, é um projeto separado. A consulta
`inspect` continua limitada ao diretório atual.

Use um ID local ou do Linear com letras ASCII, dígitos, hífen ou sublinhado.
O ID é literal e diferencia maiúsculas de minúsculas. Não há consulta ao Linear.
Escolha a categoria entre `parser`, `backend`, `frontend`, `infrastructure`,
`investigation`, `documentation`, `harness` e `other`. Informe a complexidade
percebida como `low`, `medium`, `high` ou `unknown`. O consumo não define essa escolha.
Cada sessão inteira pertence a uma única atividade. Repetir um vínculo ou
registrar um ID já cadastrado resulta em erro.

### Versão experimental do harness

Use um identificador como `H0`, `H1` ou `H2` para a configuração experimental
que você definiu. Registre o significado de cada versão antes de comparar
resultados. São aceitos os mesmos caracteres do ID da atividade.

```powershell
python scripts/agent_metrics.py register --task EXP-001 --title "Investigar leitura" --category parser --complexity high --session sessao-a --harness H0
python scripts/agent_metrics.py review --task EXP-001 --harness H1
```

O segundo comando corrige apenas a versão. Preserva inclusive a data da
avaliação e não cria uma avaliação fictícia. `show`, `list` e o CSV exibem
`harness_version`. Registros antigos ficam sem versão até informação explícita.
A versão é independente do modelo, da categoria `harness` e da versão do Codex.

No cadastro, o script guarda em `reference_commit` o hash completo não nulo
(40 ou 64 dígitos hexadecimais) de `session_meta.payload.git.commit_hash`
da sessão que originou o registro, quando disponível. `show` exibe essa
referência inicial. Ela não identifica necessariamente o commit entregue.
Anexar sessões não a substitui. Não há inferência pela branch ou pelo HEAD atual.

### Cadastro local

Um arquivo UTF-8 em `<git-common-dir>/agent-metrics/activities.json` reúne as
atividades do clone. Localize a base com `git rev-parse --path-format=absolute --git-common-dir`.
Esse diretório administrativo fica fora dos arquivos versionados e é compartilhado
pelos worktrees. O cadastro não acompanha um push nem um novo clone.

```json
{
  "EXP-001": {
    "title": "Investigação sintética",
    "category": "parser",
    "complexity": "high",
    "registered_at": "2026-12-15T12:00:00+00:00",
    "sessions": ["sessao-a", "sessao-b"],
    "review": {
      "human_minutes": 30,
      "human_interventions": 3,
      "ci_attempts": 2,
      "rework": true,
      "outcome": "accepted",
      "acceptance_first_pass": false,
      "notes": "Foi preciso explicar um critério de validação.",
      "updated_at": "2026-12-15T13:00:00+00:00"
    }
  }
}
```

O registro usa UTC. Escolha títulos sem conteúdo sensível. O coletor não copia
JSONL, prompts, respostas, resultados de ferramentas ou métricas automáticas para o cadastro.
O arquivo exclusivo `activities.lock` protege a leitura, validação e atualização.
A gravação substitui o JSON atomicamente a partir de um temporário no mesmo
diretório. Se uma interrupção deixar o bloqueio, confirme que nenhum processo
está gravando antes de remover apenas `activities.lock`.

### Avaliar esforço humano e qualidade com `review`

A avaliação registra quanto acompanhamento foi necessário e se a entrega
atendeu aos critérios de aceite. Só o responsável pela atividade informa
esses dados. Mensagens, turnos, testes e CI não determinam o resultado.
Atividades antigas sem `review` aparecem como `pending`, com os demais
campos indisponíveis. Consultá-las não altera o cadastro.

| Opção | O que informar |
| --- | --- |
| `--human-minutes` | Minutos ativos acumulados ao preparar prompts, ler respostas, orientar, revisar código e validar resultados. Exclua espera passiva. |
| `--interventions` | Correções ou orientações adicionais necessárias para cumprir o escopo original. Uma intervenção pode envolver várias mensagens. Aprovações previstas e mudanças voluntárias de escopo por si só não contam. |
| `--ci-attempts` | Conte manualmente cada execução ou reexecução da esteira da PR uma vez, independentemente do número de jobs. |
| `--rework` | `yes` se foi preciso corrigir a primeira solução após apresentá-la para validação, `no` se não foi. |
| `--first-pass` | `yes` se a primeira entrega cumpriu integralmente os critérios sem correção adicional, `no` se não cumpriu. Não pode ser `yes` junto com retrabalho. |
| `--outcome` | `pending` (aguarda avaliação), `accepted` (aceita), `rejected` (recusada), `blocked` (impedida de avançar) ou `interrupted` (interrompida). |
| `--notes` | Até 500 caracteres em uma linha sobre dificuldades, orientações ou limitações. |

Não registre dados reais de clientes, credenciais ou informações financeiras
sensíveis. As observações ficam em texto simples, aparecem em `show` e podem
ficar no histórico do terminal quando passadas como argumento.

```powershell
python scripts/agent_metrics.py review --task EXP-001
python scripts/agent_metrics.py review --task EXP-001 --human-minutes 30 --interventions 3 --ci-attempts 2 --rework yes --outcome accepted --first-pass no --notes "Foi preciso explicar um critério de validação."
python scripts/agent_metrics.py review --task EXP-001 --outcome pending
python scripts/agent_metrics.py review --task EXP-001 --outcome accepted --notes null
```

Somente com o ID, o formulário mostra cada valor atual. Pressione Enter
para mantê-lo. Confira o resumo e confirme com `s` ou cancele com Enter.
Sem terminal interativo, forneça pelo menos um campo. Com campos na linha
de comando, a gravação dispensa confirmação.

Informe totais inteiros a partir de zero. Cada valor substitui o anterior.
Campos omitidos permanecem iguais, inclusive ao reabrir com `pending`.
Use `null` para voltar a desconhecido em qualquer campo opcional, inclusive
para apagar as observações. Zero e `no` são respostas conhecidas. Repetir
os mesmos dados preserva a data da última alteração em UTC.

`list` mostra o resultado e o tempo humano. Em `show`, consulte a avaliação
completa separadamente. Tempo humano ativo, tempo cronológico da atividade
e duração acumulada dos turnos podem se sobrepor. Não some essas medidas.

### Como interpretar `show`

Cada consulta relê as sessões no `CODEX_HOME` atual e revalida o projeto.
Retomar uma sessão pode mudar os resultados. Se faltar um arquivo, se o
worktree tiver sido removido ou se o cabeçalho não corresponder ao projeto,
o vínculo permanece e as somas ficam indisponíveis. A validação depende dos
caminhos locais registrados, que podem mudar ou ser reutilizados.

O relatório soma cada métrica apenas quando disponível em todas as sessões.
Modelos e esforços são os observados. A taxa de cache divide o cache total
pela entrada total. Por exemplo, 50 de 100 e 0 de 900 resultam em 5%.
O tempo cronológico vai do primeiro início à última atividade e inclui lacunas.
A sobreposição compara essas janelas de sessão, que podem incluir esperas.
A duração acumulada soma turnos concluídos, inclusive os simultâneos.

A reconciliação principal é inconclusiva se qualquer sessão for inconclusiva
ou inacessível. Nos demais casos, qualquer divergência torna o resultado
divergente. As diferenças entre sessões não se anulam. Consulte os estados
individuais e o estado do total antes de interpretar números de sessões abertas
ou incompletas. Para investigar, execute `inspect --session ID --turns` na raiz
do worktree de origem.

## Exportar atividades em CSV

Na raiz do worktree, execute um dos exemplos abaixo. Os filtros são opcionais,
exatos e cumulativos. A seleção segue a ordem dos IDs, com uma linha por
atividade. Sem correspondências, o arquivo contém apenas o cabeçalho.

```powershell
python scripts/agent_metrics.py export --format csv
python scripts/agent_metrics.py export --format csv --category parser --complexity high --outcome accepted --output local/parser.csv
python scripts/agent_metrics.py export --format csv --task EXP-001 --include-notes --output local/revisao.csv
```

O destino padrão é `local/agent-metrics/exports/metrics-<data e hora UTC>.csv`,
ignorado pelo Git. O comando cria as pastas necessárias e recusa um arquivo
existente. O terminal mostra o caminho, a quantidade de atividades, quantas
têm dados incompletos e avisos por atividade. Consulte `show --task EXP-001`
para investigar um aviso.

O CSV é uma fotografia. O comando lê o cadastro uma vez e usa a mesma
consolidação de `show` para reler as sessões selecionadas, sem alterar o
cadastro ou os JSONL. As leituras são sequenciais. Novos turnos durante ou
depois da leitura podem mudar os resultados de outra exportação.

### Abrir no Excel brasileiro

Use **Dados → De Texto/CSV**, escolha UTF-8 (65001), delimitador ponto e
vírgula e localidade Português (Brasil). O arquivo inclui BOM. Selecione
Texto para IDs, versões e datas para preservar zeros à esquerda e o fuso.
Os decimais usam vírgula. Mantenha a taxa de cache como número, pois
`5,00` já significa 5%. Uma célula vazia indica valor desconhecido ou
indefinido. Zero e `não` são valores observados.

### Dicionário do CSV, versão 1

| Colunas | Interpretação |
| --- | --- |
| `schema_version`, `exported_at_utc` | Versão do CSV e início da exportação, comum às linhas. Todas as datas usam ISO 8601 em UTC. |
| `task_id`, `title`, `category`, `complexity` | ID literal, título, categoria e complexidade declarada. `unknown` é uma escolha de cadastro. |
| `registered_at_utc`, `reviewed_at_utc` | Cadastro e última atualização da avaliação, se houver. |
| `session_count` | Quantidade de sessões vinculadas, inclusive inacessíveis. |
| `models`, `reasoning_efforts`, `codex_versions` | Listas independentes de valores observados, sem repetição, em ordem lexical e separados por uma barra vertical entre espaços. A posição não indica correspondência. |
| `turn_count`, `user_message_count`, `tool_call_count` | Quantidades de turnos, mensagens humanas identificáveis e chamadas de ferramentas. |
| `elapsed_seconds`, `completed_turn_seconds`, `session_overlap` | Segundos cronológicos, segundos acumulados dos turnos concluídos e sobreposição de sessões (`sim` ou `não`). Podem incluir espera. |
| `input_tokens`, `cached_input_tokens`, `uncached_input_tokens` | Entrada total em tokens, parcela em cache e parcela sem cache. |
| `output_tokens`, `reasoning_tokens`, `total_tokens` | Saída, raciocínio já incluído na saída e total da fonte selecionada pelo coletor. |
| `cache_percentage` | Percentual da entrada total em cache, com duas casas. Fica vazio com entrada zero. |
| `compaction_count`, `compaction_tokens` | Número de compactações e tokens associados a respostas verificadas, já incluídos no consumo. Sem associação verificável, o consumo fica vazio. |
| `human_minutes`, `human_interventions`, `ci_attempts` | Minutos ativos informados, quantidade de intervenções corretivas e de tentativas de CI. Não some tempo humano aos tempos de sessão. |
| `rework`, `acceptance_first_pass` | Retrabalho e aprovação na primeira entrega (`sim` ou `não`). |
| `outcome` | `pending` (inclusive sem avaliação), `accepted`, `blocked`, `interrupted` ou `rejected`. Todos entram por padrão. |
| `reconciliation_status`, `total_status` | Reconciliação principal (`exata`, `divergente`, `inconclusiva`) e confiança no total (`reconciliado` ou `inconclusivo`). Um número disponível pode ter cobertura incerta. |
| `data_completeness` | `completa` ou `incompleta`, conforme a regra abaixo. |
| `harness_version` | Versão experimental opcional. Coluna adicional vazia quando não informada. |
| `notes` | Observações livres, somente com `--include-notes`. |

A marcação é conservadora. Uma linha é incompleta se faltar algum valor
obrigatório para a análise (inclusive taxa indefinida), a complexidade for desconhecida,
o resultado estiver pendente, alguma sessão estiver inacessível, incompleta ou
sem configuração identificada, a reconciliação não for exata ou o total for
inconclusivo. Isso não mede o sucesso da entrega. Os campos humanos opcionais
podem ficar vazios e uma avaliação parcial nunca exclui a atividade.
Notas, versão do harness e commit de referência não afetam a completude.

### Privacidade do CSV

A exportação é local. A seleção de colunas exclui IDs de sessão, diretórios,
usuários do sistema, branches, conversas e conteúdo de ferramentas. Textos
iniciados por `=`, `+`, `-` ou `@`, mesmo após espaços, recebem um apóstrofo
no início para impedir a execução como fórmula. O cadastro permanece intacto.
Títulos e IDs de atividade são exportados. Evite dados de clientes, valores
financeiros, caminhos e credenciais nesses campos. Não há anonimização de
texto livre. Use `--include-notes` apenas após revisar as observações.
Revise também o arquivo antes de compartilhar e mantenha destinos personalizados
fora do controle de versão.

## Relatório consolidado de produtividade

```powershell
python scripts/agent_metrics.py report
python scripts/agent_metrics.py report --group-by harness --category parser --complexity high
python scripts/agent_metrics.py report --group-by model --outcome accepted
python scripts/agent_metrics.py report --task EXP-001
```

O relatório relê as sessões com a consolidação de `show` e usa a mesma
seleção do CSV. Os filtros de atividade, categoria, complexidade e resultado
são cumulativos e valem para todos os cálculos. Filtrar apenas aceitas exclui
as tentativas rejeitadas e interrompidas do esforço por entrega.

**Volume e qualidade.** Cada atividade conta uma vez, incluindo as pendentes.
Sessões são vínculos cadastrados e turnos vêm da telemetria. As frações entre
parênteses mostram numerador e denominador. Cobertura indica quantas atividades
têm o campo preenchido entre as elegíveis. Zero e `não` contam como respostas.
Sem denominador, a taxa fica indisponível.

| Indicador | Cálculo e leitura |
| --- | --- |
| Aceite final | Aceitas / (aceitas + rejeitadas). Inclui entregas aceitas após correções. |
| Primeira entrega (First Pass Acceptance) | Respostas positivas / respostas conhecidas de `acceptance_first_pass`. Mede o aceite da primeira solução. |
| Retrabalho | Respostas positivas / respostas conhecidas de `rework`. A cobertura pode diferir da primeira entrega. |
| Sem intervenção | Aceitas com zero intervenções / aceitas com contagem informada. |
| CI e intervenções | Soma, média aritmética e mediana por atividade com o respectivo campo conhecido, qualquer que seja o resultado. |

**Supervisão humana.** O total soma todos os minutos ativos conhecidos.
A média e a mediana das aceitas usam só os tempos informados desse conjunto.
O esforço por entrega aceita divide os minutos das aceitas, rejeitadas e
interrompidas pelo número de aceitas. Se faltar tempo em qualquer uma dessas
tentativas ou se não houver aceite, o indicador fica indisponível.
Por exemplo, uma aceita em 10 min e uma rejeitada em 20 min dão média de
10 min nas aceitas e esforço de 30 min por entrega aceita.

**Consumo.** A duração acumulada dos turnos concluídos e as chamadas de
ferramentas têm soma, média e mediana sobre os totais conhecidos por atividade.
A duração inclui possíveis esperas e sobreposições. Ela não mede processamento
ativo do modelo nem economia de tempo humano. O cache ponderado divide a soma
dos tokens em cache pela soma da entrada, sem fazer média dos percentuais.
Entrada zero não define uma taxa. Cache e entrada sem cache compõem a entrada.
Reasoning já integra a saída e tokens de compactação já integram o consumo.
Use o total consolidado sem somar essas parcelas novamente. Contagens de turnos,
tokens e compactações ficam indisponíveis se faltar algum valor da respectiva série.

**Qualidade da telemetria.** Completas e parciais seguem `data_completeness`
do CSV, inclusive os campos humanos. Sem avaliação significa ausência de
`review`. Uma avaliação pode existir com resultado pendente. Divergências e
reconciliações inconclusivas contam atividades conforme `show`. Um total
observado pode continuar visível mesmo com divergência. Confira a atividade
antes de interpretar o agregado.

**Agrupamentos.** `--group-by` aceita `category`, `complexity`, `model`,
`reasoning` ou `harness`. A tabela mostra tamanho, aceite final, esforço por
entrega aceita, tokens e linhas parciais em ordem alfabética. Cada atividade
entra em uma única linha. Dois ou mais valores distintos observados na dimensão
escolhida formam o grupo `Mista`. Dois modelos com o mesmo reasoning continuam
no grupo desse reasoning. Sem observação, o grupo é `indisponível` ou
`Sem versão` para harness. O aviso para grupos com menos de cinco atividades
é uma convenção descritiva. Mesmo acima desse limite, diferenças de escopo,
complexidade e cobertura impedem atribuir causalidade ou estabelecer rankings.

## Leitura do relatório de sessão

O resumo informa a branch inicial, versão, modelos, esforços de raciocínio,
mensagens, turnos e chamadas. O tempo decorrido vai do início à última atividade.
A soma das durações usa apenas turnos concluídos, preferindo `duration_ms`.
Ambos podem incluir esperas e não medem trabalho ativo ou tempo humano.

Com `--turns`, use o número da primeira coluna para relacionar as duas tabelas.
Pares distintos de modelo e esforço aparecem em linhas adicionais do mesmo turno.
Horários em UTC. Uma chamada pode agrupar várias operações. Sem um ID explícito,
contextos e chamadas só usam o intervalo de um único turno aberto identificável.
Tokens exigem ID de turno. Um traço indica informação desconhecida.

O coletor mantém separadas quatro fontes: `usage` por `response_id` deduplicado,
`turn_token_usage` final de cada turno, `thread_token_usage` consolidado e
`token_count.total_token_usage` alternativo. O resumo prefere o acumulado da
thread. Se ele estiver ausente, incompleto ou sem atualização após um novo
registro de consumo, usa os turnos completos, depois respostas distintas e,
por último, a fonte alternativa. Os fallbacks são identificados como tendo
cobertura incerta. Uma fonte não substitui outra apenas por ter horário mais
recente ou valor maior. Registros divergentes para o mesmo `response_id`
impedem a soma incremental de ser tratada como confiável.

A entrada inclui cache. Subtraia o cache para obter a entrada sem cache. A taxa
divide cache por entrada e fica indefinida se a entrada for zero. A saída já
inclui reasoning.

Exemplo sintético com 100 tokens de entrada, 80 em cache e 20 de saída,
dos quais 5 de reasoning. São 20 de entrada sem cache, 80% de cache e
120 tokens totais. Se outro turno consumir 30 e a sessão registrar 150,
a diferença será zero.

Com `--turns`, o relatório mostra as somas incrementais e dos acumulados finais
dos turnos, os totais das duas fontes de sessão e as diferenças de cada uma
em relação a `thread_token_usage`. A reconciliação principal compara thread
e turnos finais, desde que haja cobertura e encerramento dos turnos. Fontes
incompletas, turnos abertos e registros parciais tornam a avaliação inconclusiva.
A linha legada `Total nos turnos` pode usar respostas como fallback; a linha
`Soma dos acumulados finais dos turnos` identifica apenas os acumulados reais.
Uma diferença comprovada é exibida como divergente, sem escolher um total
correto por aproximação. A diferença da fonte alternativa permanece visível
mesmo quando a reconciliação principal é exata.
O resumo informa `Estado do total: inconclusivo` quando as fontes principais
ou a cobertura do registro não permitem estabelecer um total confiável.

Eventos `compacted` e itens `ContextCompaction` identificam compactações. O
consumo associado é obtido da resposta correspondente, quando identificável.
O relatório apresenta entrada em cache, entrada sem cache, saída e total das
compactações como subconjuntos do consumo já registrado; não os soma de novo.
Se a associação não for verificável, os valores ficam indisponíveis e a
limitação é exibida.

Mensagens humanas são contadas a partir de `event_msg.user_message` e de
`event_msg.item_completed` com item `UserMessage`. IDs compartilhados evitam
contagem duplicada. Mensagens de contexto com `role=user` não entram nessa
contagem. Sem identificador que permita deduplicação segura, a contagem é
mostrada como indisponível; a quantidade de turnos não é usada como substituta.

## Evidência opcional de uma intervenção financeira

Para uma atividade já registrada, anote o mecanismo principal e o escopo técnico sustentado pelo [contrato de equivalência](../.agents/skills/investigate-financial-document/references/equivalence.md). Use códigos genéricos, sem identificador, valor, caminho ou texto de documento. Este exemplo em PowerShell parte da raiz e usa uma atividade fictícia.

```powershell
$py = (Resolve-Path backend/venv/Scripts/python.exe).Path
& $py scripts/agent_metrics.py evidence --help
& $py scripts/agent_metrics.py evidence --task DEMO --mechanism sinal --intervention direct --equivalence E4 --minutes-e4 8 --original unavailable
& $py scripts/agent_metrics.py evidence --task DEMO --early-review yes --findings 0
& $py scripts/agent_metrics.py show --task DEMO
& $py scripts/agent_metrics.py export --format csv --task DEMO --include-evidence
```

`evidence` registra declarações técnicas locais e preserva os campos omitidos. Use `null` para retirar um dado. Não transforma a execução de testes em equivalência. E5 exige `--original validated`. Para resultado parcial ou integral do original, registre também `--equivalence E5` e `--recovery partial` ou `full`. Use `--intervention containment` para contenção preventiva. Reserve `inconclusive` para uma verificação sem conclusão. Deixe ausente o que não foi aferido.

Os marcos `--minutes-repro`, `--minutes-e4`, `--minutes-recovery` (primeira recuperação) e `--minutes-e5` são minutos inteiros desde o início da atividade. Não some sessões concorrentes. Indique `--post-release-regressions` só após observação. O CSV padrão e o cálculo de completude continuam iguais. A exportação ampliada inclui apenas os campos adicionais pedidos, com ausências em branco.

A avaliação humana pode ser curta, como `review --task DEMO --outcome accepted --human-minutes 2` no mesmo script. Somente com relato humano posterior sobre produção registre `review --task DEMO --production-confirmed yes` (E6) ou `no` para uma negativa explícita. A ferramenta não autentica o relato. Mantenha o alcance da confirmação em evidência privada. Não confunda o aceite da entrega com E6.

## Privacidade e limites

Os JSONL internos podem mudar de formato e conter dados sensíveis. O script
processa linhas localmente, sem editar ou enviar registros. Não compartilhe
os arquivos nem publique a saída sem remover IDs, caminhos, nomes de branches
e métricas privadas. Use dados fictícios em testes e exemplos.
