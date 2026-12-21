# REL-04.4.1.7 · Testes de evidências

Uma venda de mesmo valor que a anterior pode ter histórico TOTAL. Para testar essa perda, é necessário saber quais células vieram do documento antes de observar o resultado. A suíte usa [a razão assinada da CCF](../backend/tests/financial_scenarios.py) e [as composições e contraprovas da PEC](../backend/tests/test_tabular_evidence.py). O primeiro nível fixa o papel de cada ocorrência. O segundo intercala controles e modifica a apresentação. O último escreve CSV e XLSX. O oráculo compara a projeção da razão em centavos nas duas listas por índice físico, data, valor, referência e texto original. Verifica abertura, fechamento e orientação de revisão separadamente.

## Reprodução

Com o Python do ambiente virtual e a raiz de backend no caminho de importação, execute os quatro módulos de conservação e classificação e os vetores de identidade. Para ampliar o recorte, use o laço abaixo a partir de backend. Não requer documentos locais de clientes.

```python
from tests.test_tabular_evidence import compose, convert, observe, cents, build_pdf_review_guidance

for seed, reserve in [(4617, False), (762337, False), (873523, True)]:
    for rows, expected, start, end in compose(seed, 24, reserve=reserve):
        last = max(x[1][:7] for x in expected)
        gap = any(p.memo == "SALDO FINAL" and op == "POSIÇÃO" and p.day[:7] < last
                  for p, _, op in rows)
        for fmt in ("csv", "xlsx"):
            data = convert(rows, fmt).analysis_data
            assert observe(data, data.preview_transactions) == expected
            assert observe(data, data.report_transactions) == expected
            assert (cents(data.opening_balance), cents(data.closing_balance)) == (start, end)
            guidance = build_pdf_review_guidance(data)
            assert bool(guidance) == gap
            if gap:
                assert "períodos" in guidance["message"]
```

O histórico de 4614 e 970341 continua reproduzível pelo [roteiro da CCF](rel-04-4-1-4-geracao.md). A rodada acrescentou 15122026. As três sementes exercitam os mesmos 20 estratos e 14 estruturas da medição anterior. Para cada uma, 576 casos exigem publicação correta, 32 exigem reconhecer ambiguidade e 32 exigem rejeitar contradição. A medida de diversidade da EXP-046F incluiu 24 razões, três materializações estruturais e duas físicas por razão no gerador de 144 arquivos, além dos contrastes dirigidos.

## O que varia

Cada razão tem um a três meses, dois a cinco movimentos por mês, pelo menos duas ocorrências de mesmo valor no mesmo dia, referências com zeros, texto multilinha e um rótulo financeiro em lançamento. Reaberturas, seções, posições, direção da lista e qualificadores variam. O segundo conjunto de estruturas inclui dois resumos brutos referenciados por mês, inclusive quando a troca de competência não imprime uma nova abertura. A reserva é interna e foi usada para encontrar e corrigir falhas. Não constitui auditoria independente.

| Semente | Arquivos | Razões | Estruturas | Padrões de movimentos e controles | Combinações semânticas | Estruturas fora de 4617 |
|---|---:|---:|---:|---:|---:|---:|
| 4617 | 144 | 24 | 56 | 50 | 72 | 0 |
| 762337 | 144 | 24 | 62 | 56 | 72 | 50 |
| 873523 | 144 | 24 | 61 | 61 | 72 | 61 |

Razão usa saldo inicial e multiconjunto datado de movimentos com referência e histórico. A estrutura usa ordem, espécie de linha e data. O padrão retém só movimento ou controle por linha. A combinação semântica usa texto, operação e presença de referência. As representações físicas não duplicam essas medidas. Não somar colunas entre sementes. As 14 estruturas anteriores usaram outro critério, incluindo esquema e direção.

## Falsificação e correção

- A execução RED fixa em G as perdas P26/P13, o par L8/L9, os sete reinícios numerados nas duas representações e as ambiguidades da reserva. A sonda na entrada da decisão compara os próprios candidatos. A discriminação também é testada alterando só Tipo.
- A primeira expectativa de ausência de aviso foi refutada em 26 arquivos. Havia fechamento no dia 28 e reabertura no dia 1º com dias descobertos. A expectativa passou a exigir o aviso, com preservação das linhas e dos arquivos originais. A regra do produto foi mantida. Na semente congelada o placar foi de 28/144 em G a 144/144 na candidata.
- A primeira reserva interna revelou 36 avisos indevidos ao comparar totais mensais com parcelas acumuladas desde o começo do documento. D6 detectou dupla contagem de subtotal datado após o último lançamento. Dois mínimos preservam essas fronteiras. O caso de número avulso e valor zero demonstra que igualdade dos dois cálculos não escolhe o papel.
- O caso auxiliar divergente mantém o movimento comprovado e exige aviso. A versão de controle troca apenas a posição e exige ausência do aviso. Os pares de compensação preservam líquido e acrescentam duas identidades. Uma alteração artificial na seleção tenta remover uma compra, promovê-la a fechamento ou publicar o resumo. A guarda deve impedir as três.

A comparação dos controles usa centavos exatos. Os casos publicados têm seus próprios requisitos de escopo. Não há inferência de incidência comercial, novo limite de tolerância ou mudança dos instrumentos históricos.
