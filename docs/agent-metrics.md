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
    "sessions": ["sessao-a", "sessao-b"]
  }
}
```

O registro usa UTC. Escolha títulos sem conteúdo sensível. O coletor não copia
JSONL, prompts, respostas, resultados de ferramentas ou métricas para o cadastro.
O arquivo exclusivo `activities.lock` protege a leitura, validação e atualização.
A gravação substitui o JSON atomicamente a partir de um temporário no mesmo
diretório. Se uma interrupção deixar o bloqueio, confirme que nenhum processo
está gravando antes de remover apenas `activities.lock`.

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

## Privacidade e limites

Os JSONL internos podem mudar de formato e conter dados sensíveis. O script
processa linhas localmente, sem editar ou enviar registros. Não compartilhe
os arquivos nem publique a saída sem remover IDs, caminhos, nomes de branches
e métricas privadas. Use dados fictícios em testes e exemplos.
