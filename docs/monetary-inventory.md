# Observação monetária anterior à seleção

O diagnóstico serve para distinguir uma quantia não reconhecida, uma decisão do leitor e uma exclusão posterior. É facultativo, em memória e restrito a uma conversão síncrona por contexto. Não altera o modelo da análise, os avisos, a autorização, S2, a persistência ou a identidade de exportação. Para fontes particulares, aplique primeiro o [isolamento documental](../.agents/skills/investigate-financial-document/references/private.md).

## Como observar uma conversão local

No diretório backend, use uma representação já disponível e o mesmo documento que lhe deu origem. A chamada explícita fixa a fonte de comparação. A associação entre os bytes e a representação é responsabilidade do chamador. Não envie o documento novamente ao OCR. A variável `trilha` pode conter dados bancários em memória. Não a serialize, imprima ou encaminhe ao suporte.

```python
from app.application.monetary_trace import shadow

with shadow(extracao) as trilha:
    resultado = pipeline.run(filename="exemplo.pdf", raw_bytes=pdf, analysis_id="local")
```

O contexto é restaurado mesmo em recusa. Inspecione a trilha também nesse caso, sem suprimir a exceção do conversor. Em `shadow()` sem fonte explícita, o diagnóstico depende das representações produzidas pelo leitor. O adaptador nativo, o gateway OCR e a grade vetorial têm observações próprias. Uma segunda combinação de provedor e hash, sem fonte fixada, suspende o vínculo geométrico. Vistas distintas do mesmo provedor e hash ainda exigem comparação separada. O primeiro inventário permanece acessível. A origem vetorial tem caixa de linha. A grade textual preserva o trecho da banda reconstruída e os identificadores de origem. O texto exato de cada objeto continua na extração.

## O que conferir

1. Antes da seleção, `inventory` retém página, banda, intervalo, identidade local, moeda explícita ou de contexto, marcas, datas, hipótese de papel e caixas disponíveis. Uma coluna sem papel inequívoco pode ficar desconhecida. A ordem e o escopo são locais à representação. Uma quebra de página não prova mudança de conta. O número de escopo não é o identificador bancário.
2. `first_veto` devolve o primeiro veto **instrumentado**. Consulte todos os eventos em ordem. A tentativa de releitura pode recuperar a marca e ser interrompida por outra decisão. Um veto de bloco contém o conjunto envolvido. Nem toda linha é a causa. Uma confirmação interrogativa ou um estado de falha da própria instrução não autoriza a baixa. Um cabeçalho repetido completo e alinhado não prolonga o histórico da página anterior. Corrigir esse histórico pode alterar o FITID V2 em uma nova conversão.
3. Os eventos de captura, seleção e publicação conferida expõem os candidatos imutáveis de S2. Compare por sequência dentro da mesma análise. Uma ausência entre captura e seleção indica a decisão de metadado já autorizada por S2. O campo `matches` mantém arestas por magnitude, página e centro da caixa numérica. Repetições, conflitos e ausências são resultados diferentes. Não use o histórico de vínculos como prova independente de papel, titularidade, data ou sinal. Uma página de controle sem movimento pode estar correta.
4. Para PF20, derive os `Fact` esperados de um livro externo congelado antes de ler. Use uma chave de ocorrência independente e estável, sem recorrer ao índice da saída ou ao valor. Compare a cada fronteira com `compare`. O comparador aceita permutação e exige chaves únicas na referência. Confira a ordem contratual separadamente. Para PF13 mantenha a [conservação após reconhecimento](rel-04-4-1-9-manutencao.md). A etapa de publicação conferida ainda não é um arquivo baixado. Abra OFX, CSV e XLSX de cada produto e confronte as ocorrências, os avisos, as posições e o escopo conforme [CF-11](financial-contracts.md#cf-11-formatos-e-paridade).
5. Confira `errors`, contagem física de páginas, `gaps`, fontes, objetos sem caixa e itens sem ligação. Um erro de observação invalida a medida atingida. O limite de comparações geométricas evita processar um grafo excessivo. Texto ilegível, fonte ausente e saldo conciliado não autorizam declarar o documento completo.

O detector cobre grafias decimais com vírgula em extratos. Não é um leitor alternativo de documentos. Geometria parcial, citações, montantes sem separação e tipos colados ao texto continuam requerendo evidência. A ausência de evento em um leitor não instrumentado não demonstra ausência de veto. Veja as [contraprovas do inventário](../backend/tests/test_monetary_inventory.py) e de [estado e continuação](../backend/tests/test_posting_observations.py).
