# Do sintoma à contraprova permanente

Use com [investigação documental](../.agents/skills/investigate-financial-document/SKILL.md), [catálogo](knowledge.md) e [contratos financeiros](financial-contracts.md). A versão local só ensaia decisões em dados fictícios. Uma campanha com originais requer autorização própria, isolamento, responsável e descarte verificável. Nenhum comando abaixo consulta produção.

## Executar o contraste de bolso

Na raiz, com Python 3.11 ou posterior e o venv do projeto, execute em PowerShell.

```powershell
$py = 'backend\venv\Scripts\python.exe'
& $py -m unittest scripts.prospective.test_causal
& $py -c "from scripts.prospective.causal import demonstration; print(demonstration())"
& $py -c "from scripts.prospective.causal import example_card; import json; print(json.dumps(example_card(), indent=2))"
& $py scripts/knowledge.py M24
```

Duas inversões compensatórias mantêm o total. O comparador acusa centavos nas ocorrências 1 e 2 e divergência no CSV. A intervenção fictícia recebe um segundo testemunho independente por célula. Sem ele, suspende. O controle legível permanece correto. Isso testa o juiz e o risco de M24/PF20. Não há inferência pelo saldo, OCR real, alteração do motor nem equivalência demonstrada com um caso privado. Os cartões de exemplo simulam decisões, tempos e conferências de arquivos. Só o CSV mínimo é materializado em memória neste contraste.

## Preencher sem copiar o caso

A identidade da campanha vincula cada documento ao seu cartão. Mantenha fora da memória permanente a correspondência com conteúdo, tentativas, versões específicas por trabalho, gabarito privado, origem física e achados por ocorrência. `blank_card()` devolve o esquema fechado e `validate_card()` rejeita chaves adicionais, categorias desconhecidas e contradições. O vocabulário completo está em [causal.py](../scripts/prospective/causal.py). Um código válido atesta apenas a declaração do operador.

| Pergunta | Registro e verificação |
| --- | --- |
| O que falhou primeiro? | `symptom` descreve o efeito. Registre a primeira divergência em `first`, os vetos posteriores em ordem em `blockers` e explicações rivais em `hypotheses`. Repita o contraste sob cada veto. Uma recusa posterior pode ser legítima. |
| Onde está a prova? | `field`, `confidence` e `evidence` preparam a conexão com confiança por campo e inventário. Aponte o movimento, posição ou campo na ficha isolada pelo trio conta, página e ordinal. Não inclua esse vínculo na memória permanente. Distinguir ausência, conflito e testemunho positivo evita transformar falta de evidência em confiança numérica. |
| Qual era o esperado? | Em `oracle`, marque independente só após congelar o gabarito sem consultar a saída. Registre `base`, `worker` efetivo e `candidate` por revisão Git. Não complete versões desconhecidas a partir de horários ou da versão atual. |
| O que foi conferido? | `criteria` é fixo. `checks` e `files` registram os exames realizados. Verifique cobertura, ocorrências, posições, avisos, conservação, identidade, controles e entregas OFX, CSV, XLSX e relatório para o escopo integral deste piloto. Saídas não aplicáveis exigem outro protocolo pré-registrado. |
| O que mudou? | `verified_before` e `verified_after` dão a correção integral pelo gabarito. Nulo é desconhecido. `full` vai de incorreto a correto. `regression` faz o inverso. Em `partial`, mostre pelo menos uma ocorrência corrigida e registre o resíduo. `containment` impede publicar um erro sem devolver o livro correto. `unchanged` exige os dois estados verificados. `silent_error` exige erro demonstrado em aceite sem aviso pertinente. |
| O que ficou? | `mechanisms` e `properties` usam referências do TOML vigente. `generalization` indica potencial, a confirmar em reserva independente. `minutes` é o esforço total ativo. `recovery_minutes` é a parcela de recuperação. Subtraia para obter o restante da investigação. Registre `next` e `custody`. O estado declarado não substitui recibo de descarte. |

## Reprodução e entrega

1. Congele representação, transformações, versão, configuração e elegibilidade antes de testar. Identifique nativo (`native`), OCR local (`local`), resposta original (`textract`), intermediário normalizado (`intermediate`), fictício (`synthetic`) ou nova extração (`experimental`). No nativo confira objetos, cobertura, ordenação, rotação e coordenadas. No OCR verifique pixels usados, recorte, páginas, palavras, linhas, tabelas, vínculos e confiança realmente retidos. Sem resposta bruta, limite o diagnóstico ao intermediário. Não solicite nova extração para completar uma lacuna.
2. Repita com a mesma representação e as mesmas transformações na base e na candidata. Confirme o vínculo exato à tentativa e ao worker. Se `route` e `replay` divergirem, registre o experimento separado e mantenha inconclusiva a recuperação da rota original. A igualdade dos rótulos sozinha tampouco demonstra paridade.
3. Compare o gabarito independente com a reconstrução anterior ao veto, seleção S2, prévia, persistência, edição/restauração e **downloads efetivos** por conta, produto e versão. Em OFX verifique FITID V2 por ocorrência, moeda, referências, reimportação e risco de duplicar. Em XLSX recomponha crédito menos débito. Confronte histórico literal e normalização autorizada por formato. Valide revisão e cobertura à parte. A conservação após o reconhecimento pode preservar um erro anterior.
4. `compare` recebe duas sequências de `Occurrence`, duas coberturas e dois mapas de formato para bytes. A comparação ordinal preserva repetições e pode apontar diferenças em cascata após uma ausência. Interprete a primeira diferença e recalcule o alinhamento na investigação. Só compare bytes quando a serialização for determinística. Para arquivos com metadados voláteis, extraia projeções financeiras independentes e compare as sequências por formato. O auxiliar não lê formatos nem certifica por si só a validade de uma entrega. Duas coberturas parciais iguais continuam parciais.

## Aprender antes de descartar

1. Reproduza a primeira decisão incorreta e minimize uma variável por vez. Preserve dois contrastes independentes, um caso válido e um ambíguo. Congele a reserva antes de compartilhar diagnósticos com quem desenvolve.
2. Descreva apenas o mecanismo. Outra pessoa ou agente sem acesso ao original deve criar livro, textos, valores, datas, geometria e referências inéditos. Não copie amostras, recortes, caixas, hashes, identificadores ou dados mascarados.
3. No laboratório autorizado, contraste os dois percursos segundo a [escala E](../.agents/skills/investigate-financial-document/references/equivalence.md). E4 exige mesma decisão, gatilho, erro e efeito, remoção do gatilho e controle preservado. E5 exige também intervenção confirmada no original e nas entregas. Ausência de original impede revalidação. E6 requer relato humano posterior. Não inferir níveis a partir da CI.
4. Consulte M, propriedade e contrato, procurando decisões vizinhas e lacunas. Se faltar um mecanismo, submeta uma ficha nova a revisão em mudança separada antes de citá-la. Congele teste, contraprovas, alcance e próxima hipótese. A lista `steps` exige diagnóstico, redução mínima, ficção integral, contraste, negativos, positivos, ambiguidade, regressão, limites e revisão independente. Cada item é uma declaração explícita. `knowledge` registra a conclusão dessas etapas. Conte uma mesma contribuição técnica uma vez ao consolidar várias investigações.
5. Preservar só a ficha genérica revisada, teste fictício e limitações. A ligação por documento, os cartões operacionais e os derivados privados acompanham a custódia e o descarte da campanha. Saneamento, equivalência, autoridade financeira e promoção são decisões humanas. O piloto não altera o catálogo, aprova H6, publica dados nem automatiza essas decisões.
