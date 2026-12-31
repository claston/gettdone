# Investigar por mecanismo

**Oportunidade para a EXP-066.** Ao comparar uma campanha com a base remota vigente, verificar automaticamente se outra campanha já publicou um dos novos IDs para uma decisão distinta. Sinalizar a colisão antes da publicação, preservar a ficha publicada e apontar referências a atualizar. Distinguir esse caso da manutenção legítima de uma ficha existente. A verificação atual de uma só árvore não cobre essa concorrência.

Quando houver dúvida sobre uma decisão já enfrentada, procure o sintoma ou o símbolo. Abra a contraprova e o limite de uma ficha antes de abrir o código na sua revisão. A [Skill de investigação](../.agents/skills/investigate-financial-document/SKILL.md) continua sendo o ponto de partida.

```powershell
$py = 'backend\venv\Scripts\python.exe'
& $py scripts/knowledge.py saldo substitui quantia
& $py scripts/knowledge.py M26
& $py scripts/knowledge.py etapa:associação documentos:PDF
& $py scripts/knowledge.py check_reference_witnesses
& $py scripts/knowledge.py pf:PF27 --lacunas
& $py scripts/knowledge.py --desde origin/main --limite 100
```

A [consulta](../scripts/knowledge.py) lê apenas o [catálogo](mechanisms.toml) local. Use Python 3.11+ ou busque diretamente no TOML. Termos livres somam pistas sem acentos, inclusive em nomes de arquivos. Filtros `campo:trecho` exigem presença conjunta. O padrão mostra até três resultados. Use `--json` para as fichas completas da seleção. Um resultado vazio não descarta o risco.

## Leia a prova em três eixos

- **Estado**. Hipótese aponta onde investigar. Observação descreve um efeito ou controle. Demonstrada exige contraste discriminante no alcance indicado. Uma causa pode estar isolada em uma função sem prova de entrega.
- **Transferência**. Use a [escala E0–E5](../.agents/skills/investigate-financial-document/references/equivalence.md). “Não medido” difere de E0. O nível se limita ao recorte em `alcance`. M04 e M05 preservam E4 para a interpretação da referência e a retirada da página inteira, respectivamente. Repita os [contrastes fictícios em quatro sementes](h3-finance.md#contrastes-causais-de-ocr). M22 protege duas recusas e uma troca de ano sintéticas. M43 e M44 isolam a origem do ano e a ordem de seleção. A transferência para um original permanece sem medição.
- **Proteção**. Direta alcança a decisão no recorte. Parcial deixa variantes materiais abertas. Correlata exercita apenas um risco vizinho. Ausente usa `testes = ["nenhum"]`. `--lacunas` reúne as três últimas. Mesmo uma proteção direta tem limites. Para preparar uma atividade, leve ID, lacuna, contraprova e destino sugerido. Confirme responsável e situação na campanha vigente.

A coluna `decisao` orienta um diagnóstico. Só o [contrato vigente](financial-contracts.md) estabelece a regra. Confira a [arquitetura](architecture.md) e o estado da [ADR relacionada](decisions/062.md) antes de reutilizar uma proposta. As PF são pontos de entrada no [H3](h3-finance.md#localizar-um-mecanismo). Um teste nomeado não comprova toda a contraprova proposta. A fonte identifica a síntese histórica e revisões para inspeção com `git show`. O primeiro conjunto foi conferido em `b5aa06a` a partir da EXP-065B. Sua consulta independe dos cadernos locais.

Na revisão `427c956`, a EXP-065D1 acrescentou testes de agenda móvel (M18), precisão e avisos (M26 e M30) e recuo da posição (M27). Os níveis históricos da D1 distinguem a estrutura inicial E2, a grade E3 e a perda da primeira palavra E4. A equivalência E4 de M27 é independente dos dois pares da EXP-065A. Confira se a sua revisão contém a proteção e repita o contraste antes de estender uma conclusão.

Na revisão `fce8c3d`, M25 e M28 registram E4 apenas para as decisões que causavam as recusas. As proteções de referência (M32), sinal (M33) e abertura (M34) são sintéticas, com alcance E3. Os originais não foram reprocessados. A retomada deve confrontar os campos mesmo quando retirar o gatilho já devolve todas as datas e quantias.

## Da primeira pista ao encerramento

1. **Abrir**. Parta da versão e do sintoma. Registre localmente base, candidata, percurso efetivo, esperado independente, fatos observados, campos desconhecidos e próxima evidência. Escolha uma ficha e uma alternativa que possa refutá-la. Coincidência de banco é insuficiente.
2. **Questionar**. Reproduza a primeira divergência, varie só um fator e preserve um controle válido e uma ambiguidade. Teste o próprio oráculo com uma mutação que conserve a soma. M26 pede separar posição e quantia antes da seleção. M27 pede mover linha e palavra juntas. Aumentar a tolerância ou preservar a saída com S2 não resolve essa distinção.
3. **Durante a campanha**. Preserve o resultado inicial, a intervenção e seu resultado em separado, inclusive tentativas descartadas, razão do retrabalho e limite da prova. Se o mecanismo mudar, registre o que invalidou a decisão. Mantenha hipóteses em diagnóstico local até haver um efeito verificável que justifique indexar a pergunta como hipótese.
4. **Fechar**. Se a decisão já existe, atualize apenas a ficha afetada. Para outra decisão, copie um bloco `[[mecanismo]]`, atribua um ID inédito e substitua todos os campos. Em divisões, cite sucessores e preserve o histórico Git. Use símbolos de topo `caminho.py::nome`, nós pytest e as PF, CF e ADR pertinentes. Antes de promover evidência, confira a fonte, o contraste, o limite e a privacidade com um revisor. Registre a proteção no teste do consumidor. Encaminhe o que ficou sem prova.
5. **Verificar**. Rode `python scripts/knowledge.py --verificar`, consulte o ID e o sintoma e execute os testes afetados conforme a [qualificação](../.agents/skills/qualify-financial-change/SKILL.md). Confira o diff integral. Só publique síntese técnica autorizada e exemplos criados do zero. [Privacidade e isolamento](../.agents/skills/investigate-financial-document/references/private.md) também valem para hipóteses, nomes e metadados. Nunca importe cartões, suportes ou resultados privados automaticamente.

A verificação estática confere campos, duplicações literais normalizadas, níveis, símbolos, testes e identificadores. Não avalia semântica, sigilo nem cobertura. Com histórico Git, `--desde REV` seleciona as fichas cujos arquivos mudaram em relação a REV, incluindo edições rastreadas. Mudanças nos mapas CF, ADR ou PF pedem revisão geral. Verifique também efeitos indiretos de seleção, adaptadores e emissores. Em cópia rasa sem a base, confira os arquivos diretamente. Suspenda a confiança na conclusão até repetir o contraste pertinente.

Antes de atualizar a base, anote a revisão anterior. Depois da atualização, use esse SHA em `--desde` com `--limite 100` e compare com `git diff --name-only SHA`. Na EXP-065D2, o mapa CF marcou todas as fichas e os três primeiros resultados omitiram M25 e M28. Confira primeiro as ligações diretas de código e testes, depois os arquivos sem ligação e as consequências em outras etapas. Um símbolo preservado pode ter mudado de função.

## Transferir sem impor uma arquitetura

M17 preserva um evento de pagamento. M08 verifica colunas de uma planilha de movimentos. Ambos admitem conferência por ocorrência, mas data de vencimento, liquidação, lançamento e competência fiscal precisam de autoridades próprias. Para um futuro módulo contábil, compare vínculo e multiplicidade contra fatos independentes antes de propor uma propriedade comum. Exija dois consumidores com a mesma invariância e uma mutação detectável. Mantenha a gramática de cada leitor local. Nenhuma ficha autoriza incorporação, mudança de contrato ou H6.
