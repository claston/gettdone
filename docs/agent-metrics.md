# Métricas locais do Codex

O coletor lê uma conversa (sessão) e apresenta seu consumo no terminal. Um turno
começa com uma solicitação e pode incluir várias respostas e ferramentas.
Use Python 3.11 ou superior, sem instalar pacotes. Execute na raiz do projeto
que foi o diretório de trabalho da sessão.

## Consulta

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

## Leitura do relatório

O resumo informa a branch inicial, versão, modelos, esforços de raciocínio,
mensagens, turnos e chamadas. O tempo decorrido vai do início à última atividade.
A soma das durações usa apenas turnos concluídos, preferindo `duration_ms`.
Ambos podem incluir esperas e não medem trabalho ativo ou tempo humano.

Com `--turns`, use o número da primeira coluna para relacionar as duas tabelas.
Pares distintos de modelo e esforço aparecem em linhas adicionais do mesmo turno.
Horários em UTC. Uma chamada pode agrupar várias operações. Sem um ID explícito,
contextos e chamadas só usam o intervalo de um único turno aberto identificável.
Tokens exigem ID de turno. Um traço indica informação desconhecida.

Cada turno usa o último `turn_token_usage` ou, na ausência dele, soma
`usage` de respostas identificadas e deduplicadas. A entrada inclui cache.
Subtraia o cache para obter a entrada sem cache. A taxa divide cache por entrada
e fica indefinida se a entrada for zero. A saída já inclui reasoning.

Exemplo sintético com 100 tokens de entrada, 80 em cache e 20 de saída,
dos quais 5 de reasoning. São 20 de entrada sem cache, 80% de cache e
120 tokens totais. Se outro turno consumir 30 e a sessão registrar 150,
a diferença será zero.

A diferença é o total independente da sessão menos a soma dos turnos.
Uma reconciliação exata exige dados suficientes e turnos encerrados.
Totais diferentes com dados completos geram divergência. Um turno em aberto,
interrupção, linha parcial ou ausência de total independente pode tornar a
verificação inconclusiva mesmo com diferença zero. O resumo pode usar uma
soma alternativa que não serve como referência independente.

## Privacidade e limites

Os JSONL internos podem mudar de formato e conter dados sensíveis. O script
processa linhas localmente, sem editar ou enviar registros. Não compartilhe
os arquivos nem publique a saída sem remover IDs, caminhos, nomes de branches
e métricas privadas. Use dados fictícios em testes e exemplos.
