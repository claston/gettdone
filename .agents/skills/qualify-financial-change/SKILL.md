---
name: qualify-financial-change
description: Qualifique ou revise mudanças financeiras em leitores, valores, saldos, associação, identidade FITID, persistência e exportação. Inclui avaliação de PR e diferenças protegidas. Não use para texto sem efeito financeiro.
---

## Delimitar o efeito

Ao rever uma decisão conhecida ou fechar uma campanha, [confira as lacunas e preserve a contraprova](../../../docs/knowledge.md#da-primeira-pista-ao-encerramento).

Identifique base, candidata, escopo autorizado e contratos afetados no [mapa](../../../docs/financial-contracts.md). Para uma revisão, abra o [roteiro independente](references/review.md) e preserve o modo solicitado. Para defeito documental ainda sem causa, comece pela [investigação](../investigate-financial-document/SKILL.md). Não acesse originais por inferência.

1. Fixe o esperado independente e demonstre a falha na base e um controle válido. Corrija a primeira decisão causal com as abstrações existentes, sem exceção por arquivo ou relaxamento de guarda. Meça recusas legítimas e excessivas. Delimite correção, contenção e [equivalência](../investigate-financial-document/references/equivalence.md).
2. Antecipe o [preflight local](../../../docs/test-runtime.md#preflight-local) antes da qualificação custosa. Ele já roda em `--impacted`. Se começar por outro caminho, use `python scripts/test_backend.py --preflight` com o venv do projeto. Siga o [H3](../../../docs/h3-finance.md) até a prévia. Combine seleção por caminho e por comportamento, incluindo PF13 e PF20 para perdas. Rode os testes dirigidos. Antes de publicar mudanças materiais, faça [revisão antecipada](references/review.md) quando autorizada e possível.
3. Verifique [conservação S2](../../../docs/rel-04-4-1-9-manutencao.md) após reconhecimento, inclusive revisão, persistência e publicação. Ela não detecta todo erro anterior. Compare por ocorrência e conta os arquivos **baixados** Free e PRO em OFX, CSV e XLSX. Confira multiplicidade, sinais, saldos elegíveis, alertas e ausência de publicação parcial indevida.
4. Avalie o [identificador OFX FITID V2](../../../docs/rel-02-6-5-1-identidade.md) mesmo sem tocar na fórmula. Confira escopo bancário publicado, moeda, data, valor, histórico normalizado e repetições nos [vetores fixos (Golden Vectors)](../../../backend/tests/test_ofx_identity.py). Compare renumerações, sobreposições, edição, restauração, reimportação e risco de duplicar.
5. Na [seleção por impacto (TIA)](../../../docs/test-runtime.md), acrescente os módulos relevantes, inclusive H3 e conservação quando aplicáveis. Confira omissões e skips. Mantenha suíte integral, lint e demais validações da raiz. Para leitura, revisão ou saída afetadas, compare a árvore limpa com a base da PR e a referência congelada aplicável. Na raiz, com o Python do projeto e o commit de base em `$base`, execute os mesmos comparadores da [CI](../../../.github/workflows/ci.yml).

```powershell
& $py scripts/check_pdf_compatibility.py --base-ref $base --approvals docs/transaction-document-approvals.json
& $py scripts/check_review_compatibility.py --base-ref $base --approvals docs/transaction-document-approvals.json
```

Separe diferenças herdadas das novas, por ocorrência. Uma diferença protegida nova exige [H6, autorização humana específica](../../../docs/rel-03-5-4-auditoria.md#aceite-h6) vinculada à base, árvore qualificada e diferenças exatas. Mantenha a candidata local até a decisão. Não recicle aprovações, edite baselines ou afrouxe tolerâncias. Requalifique se a árvore relevante mudar.

Entregue referência, causa, contraprovas, comandos e resultados reais, pendências e decisão. Preserve invariantes em contrato e teste, estruturas em fixtures independentes, procedimento recorrente na Skill e decisão arquitetural na documentação correspondente. Mantenha hipóteses em diagnóstico e resultados da atividade em relatório local sanitizado. [Métricas locais](../../../docs/agent-metrics.md) são opcionais.
