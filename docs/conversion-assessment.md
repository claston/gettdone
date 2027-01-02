# Avaliação passiva da qualidade de conversões

O módulo [conversion_assessment](../backend/app/application/conversion_assessment.py) lê uma versão completa de uma análise em memória. O laboratório chama a função explicitamente. Não há chamada nas rotas, no worker, na publicação ou nas métricas administrativas. Nenhum arquivo, evento ou contrato de API recebe o resultado. Para desligar o experimento basta deixar de chamá-lo.

## Uso interno

Em um teste com uma análise sintética do pipeline, passe o dicionário completo, com as transações do relatório. Para uma versão já editada use o conteúdo daquela versão. A prévia da API pode omitir linhas e evidências. Não consulte armazenamento nem regenere relatórios para preencher lacunas.

```python
from dataclasses import asdict
from app.application.conversion_assessment import assess_snapshot

quality = assess_snapshot(asdict(analysis_data))
for block in quality.blocks:
    if block.comparison:
        difference_in_cents = block.comparison.difference
```

O chamador informa `processing` quando não há análise concluída. Apenas `completed` inicia a avaliação financeira. `version` reproduz `updated_at` quando existe. A política `shadow.v1` é independente da [classificação v3](../backend/app/application/conversion_quality.py). Uma versão incompatível, uma estrutura inválida ou a falta da proveniência necessária mantém a revisão e limita a conclusão. Não envie a avaliação a logs ou telemetria. Ela contém valores e referências internas.

| Eixo | Interpretação |
| --- | --- |
| Processamento | Fase informada e faixa de confiança técnica do leitor, sem limiar financeiro |
| Movimentações | Ocorrências ativas por bloco, sem deduplicação. `observed` registra a presença de linhas, sem certificar seus campos. A ausência de atividade depende do contrato de análise vazia |
| Cobertura | `grid_checked` exige concordância entre grade esperada, lida, ativa e taxa do leitor. Vale para a grade, sem assegurar páginas externas ou continuidade civil. Baixa densidade não comprova perda |
| Controles | Extremos, origem, fonte, data disponível e comparação em centavos por bloco. Diferença = informado menos esperado. A validação vale para o controle indicado |
| Inferências | Campo, bloco, ocorrência quando localizada e origem do cálculo. O leitor decide se existe hipótese. Posições projetadas não fornecem novas observações |
| Identificação | Origem dos campos de banco, agência, conta, tipo e moeda conforme o [diagnóstico OFX](../backend/app/application/ofx_evidence.py). Valores padrão não preenchem lacunas |
| Revisão | Necessidade experimental de conferência financeira. `none`, `information`, `caveat` e `required` não registram decisão humana nem substituem orientações dos produtos |
| Exportação | Diagnóstico OFX por bloco, motivos e formatos CSV e XLSX declarados na política existente. `listed` não demonstra criação, download ou aceitação pelo destino. Restrições continuam sob autoridade da publicação |

## Limites da prova

Com movimentos de +80, −20 e +15 e posições impressas de 150, 130 e 145, uma abertura de 70 já deduzida pelo leitor mantém origem `calculated`. A primeira equação pode invalidar uma hipótese desatualizada. Ela não entra na lista de intervalos independentes. Se o sinal de −20 veio dos saldos, o intervalo 150 → 130 fica `dependent`. O trecho 130 → 145 pode continuar `supported`. Uma posição reconstruída afeta também o intervalo seguinte. Sem associação confiável dos avisos, a avaliação omite a prova intervalar.

O controle com abertura impressa de 1.000,00, líquido de 335,00 e fechamento impresso de 1.335,01 mantém os dois termos em centavos, 133501 e 133500. A diferença de +1 exige revisão sem imputar falha às linhas. Uma abertura consolidada não substitui caixa. Contas, moedas e naturezas distintas não produzem um saldo global.

A avaliação depende dos fatos retidos pelos leitores. A indicação de valor observado pode também abranger uma abertura verificada por cálculo. Na falta de fonte impressa inequívoca, a origem dessa abertura fica indeterminada. Alterações compensadas podem preservar o líquido e a coerência dos extremos sem preservar cada ocorrência. As evidências atuais não permitem rastrear toda dependência transitiva, certificar a leitura visual ou inferir o uso em um importador externo. O laboratório cobre extratos com evidências PDF, escopos OFX e relatórios financeiros tipados. Outros formatos e análises antigas podem permanecer inconclusivos.

Veja os [testes sintéticos](../backend/tests/test_conversion_assessment.py) e os [contratos financeiros](financial-contracts.md), especialmente CF-03 a CF-06 e CF-09 a CF-11.

## Comparação sintética

No laboratório, use [compare](../backend/tests/assessment_comparison.py) com a análise completa fictícia, produto `free` ou `pro` e fase `initial`, `edit` ou `restore`. O resultado confronta v3 com os controles por bloco, dependência das inferências, cobertura e revisão. Veja os [contrastes executáveis](../backend/tests/test_assessment_comparison.py). Uma divergência orienta investigação e não aprova uma exportação.

Cada chamada devolve uma projeção categórica de uma única versão. Repetir a entrada não acumula contagens. O chamador deve comparar cada versão uma vez. Não há coleta, log, retenção nem alteração do worker ou das rotas. Relatórios acima de 5.000 linhas ou partes ficam fora da comparação antes da cópia. A memória depende do tamanho da análise copiada. Uma falha resulta em `failed`, sem a exceção original. Use apenas dados sintéticos.
