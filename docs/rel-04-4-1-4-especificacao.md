# EXP-046D · REL-04.4.1.4 · Classificação contextual

Contrato incremental sobre [CFM e PC](rel-04-4-1-especificacao.md), [ICF](rel-04-4-1-2-especificacao.md) e [contratos financeiros](financial-contracts.md). Base 104c3c5, referência E f20ae05. A implementação G pertence somente à #738. H é uma composição temporária para avaliação.

## Diagnóstico anterior à correção

A reprodução pelos bytes congelados em A e E confirmou Y05, Y11 e Z7 nos dois formatos. O histórico integral, competência, data ISO, direção explícita, sequência e documento ainda existem na captura. O reconhecimento restrito de competência e a exigência de sucessor deixam passar a reabertura de 76,41. Em Z7 a igualdade com o acumulado substitui indevidamente a prova de série. O fechamento qualificado referenciado é excluído antes de examinar o valor da próxima linha. A comparação de mês com a linha imediatamente anterior perde a transição no mesmo dia. E conserva os índices 2, 3, 5, 6 em lugar de 2, 3, 4, 6. A conferência posterior usa as exclusões como premissa. Os 111 testes separam coincidência, série e reabertura, mas não cruzam essas condições. Os comparadores de PDF e revisão não exercitam essa fronteira tabular.

I20 e I21 chegam como candidatos mistos sem abertura. O retorno antecipado impede até mesmo considerar as parcelas. Em V0–V8 o conflito antecede a seleção. A guarda do leitor agrupado supõe valor destacado anterior, um token terminal sem sinal e sucessor assinado. Restringir a intervenção a evidências observáveis dessa estrutura. Não redesenhar cobertura, inferir coordenadas ou reprocessar o acervo.

## Escolha

| Opção | RC e generalização | Compatibilidade, disponibilidade, testes | Custo |
|---|---|---|---|
| A. Ampliar rótulos | Parcial em RC-01, insuficiente em RC-02 | Risco de apagar fornecedores e referências. Exemplos isolados simples | Linear, estado constante |
| B. Contexto documental limitado | Resolve os dois por limite de período, posição anterior, par e parcelas | Mantém ordem física, permite controles opostos e explicita conflito localizado | Linear, estado acumulado e decisões por controle |
| C. Enumerar interpretações locais | Pode distinguir conflitos adicionais com vários controles concorrentes | Mais decisões e recusas difíceis de justificar. Exige limites artificiais e novos oráculos | Espaço de hipóteses cresce por região |

Escolha B. Comparar o efeito de incluir ou excluir uma ocorrência apenas quando uma posição documental independente discriminar essas leituras. Nunca buscar uma combinação de exclusões para zerar uma diferença. Não presumir posição inicial zero. Manter candidatos confirmados, versões de revisão e correções OFX nas fronteiras anteriores. Conferir motivos admissíveis e vincular a publicação à versão recebida. Nenhuma nova persistência, dependência operacional ou autorização H6.

## Critérios permanentes

Cada linha registra o problema, a evidência, a decisão exigida, o aceite observável, o teste planejado e o limite. M identifica uma transformação de duas execuções da EXP-046D.

| CCF | ICF · CFM · PC | Risco e evidência | Decisão e aceite | Prova | Limite |
|---|---|---|---|---|---|
| 01 | 02 · 03 · 07 | Texto parecido, tipo, coluna e ordem | Usar rótulo integral e região. Conservar complementos | M06, W13 | Sem reconstrução de células perdidas |
| 02 | 10 · 04 · 05 | Documento coincide com saldo | Exigir série corroborada ou preservar lançamento. Manter 0456 | Z7, G04, M07 | Número isolado não prova série |
| 03 | 02 · 03 · 07 | Reinício de competência | Cruzar calendário, valor acumulado e limites. Y05 fecha 55,41 | M01, W14 | Cobertura temporal não decorre da igualdade |
| 04 | 02 · 03 · 07 | Período vazio | Aceitar abertura terminal contínua. Y11 fecha 76,41 | M02 | Não fabricar operação de valor zero |
| 05 | 02 · 05 · 06 | Posição somada | Separar fechamento e posição diária comprovada. J4 fecha 49,21 | M11, J4 | Divergência impressa não autoriza ajuste |
| 06 | 07 · 03 · 07 | Total datado contado duas vezes | Exigir forma completa, região e parcelas compatíveis. I20/I21 dão 26,87 | M05, G12 | Sem totalizadores livres ou linhas sem data |
| 07 | 03 · 06 · 02 | Repetição ou compensação apagada | Uma vez por sequência, mesmo com líquido idêntico | M04, M10 | Sem deduplicação por FITID |
| 08 | 01 · 02 · 04 | Colisão com posição | Preservar valor coincidente sem prova de controle | M03, Z6 | Não arbitrar só por igualdade |
| 09 | 04 · 12 · 06 | Troca de exclusões | Motivo válido por ocorrência e conferência de continuidade | Z7, injeções | Não comprova verdade anterior ao leitor |
| 10 | 07 · 11 · 10 | Colunas ou natureza concorrentes | Indicar registro ou página antes de liberar versão ambígua | M12, V0–4 e V8 | Sem confirmação manual nova |
| 11 | 05 · 07 · 05 | Mutação conjunta | Manter referência imutável antes da seleção e conferir as projeções | U01–10, M09 | Não implementar outro leitor |
| 12 | 09 · 11 · 10 | Recusa indiscriminada | Preservar pares válidos, históricos comerciais e versões legítimas | M06, N1, K2–3 | Limites de representação de cada formato |
| 13 | 10 · 09 · 10 | Divergência de representação | Comparar centavos, data, sequência e referência em CSV/XLSX | M08, Y e Z | Só campos observáveis |
| 14 | 06 · 08 · 09 | Entrega alterada | Vincular estado financeiro e conta, conferir disco e downloads | U11–16, HTTP | Serialização posterior coberta por testes |
| 15 | 11 · 10 · 08 | Ajuste aos exemplos | Congelar modelo em centavos antes do código, reduzir falhas e repetir com nova semente | Campanha e M01–12 | Evidência interna, sem homologação |

## Experimento

Usar gerador determinístico restrito ao contrato e bibliotecas de teste já instaladas. Primeiro fixar lançamentos e suas referências. Depois inserir observações e escolher representação. Registrar classe observável, parâmetros e resultado por ocorrência em centavos. Testar documentos válidos, conflitos propositais e continuidade contraditória em grupos separados. Congelar a campanha anterior e os exemplos reduzidos. Separar custo de rotina e exploração ampliada. Repetir matriz histórica, controles protegidos e injeções sem alterar comparadores ou tolerâncias.
