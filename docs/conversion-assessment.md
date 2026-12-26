# Avaliação passiva da qualidade de conversões

O módulo [conversion_assessment](../backend/app/application/conversion_assessment.py) lê uma versão completa de uma análise em memória. O [observador opcional](../backend/app/application/assessment_shadow.py) compara a avaliação com a v3 em Free e PRO. A classificação oficial, o histórico, a revisão e a autorização de exportação continuam independentes dessa comparação.

## Operação

O padrão é desligado. Para habilitar em um ambiente autorizado, defina `CONVERSION_ASSESSMENT_SHADOW=1` nos processos da API e do worker e recarregue sua configuração. Qualquer outro valor desliga. Para reverter, remova a variável em ambos e recarregue. A versão anterior pode operar em paralelo. Não há migração, preenchimento retroativo ou limpeza de dados financeiros.

1. Durante a gravação, o observador guarda no contexto da chamada a projeção com as linhas completas e limitações de exportação. Descarta listas redundantes e recibos. Uma prévia avulsa nunca substitui o relatório.
2. O executor local e o worker aguardam a confirmação de um trabalho novo. No caminho direto de compatibilidade vale o retorno bem-sucedido do pipeline. Na rota de edição, só uma nova versão gravada gera observação, após sair da transação e do bloqueio de revisão. A avaliação opera sobre uma cópia isolada. Não há nova consulta, geração de arquivo ou gravação de metadados.
3. A saída é uma linha de erro padrão com prefixo literal `conversion_assessment ` e JSON de vocabulário fechado. O coletor de logs existente determina captura e retenção. O evento não é um erro operacional por usar esse fluxo. Uma exceção interna produz `failed` quando possível. A perda do fluxo de logs não provoca nova tentativa, nem altera a resposta. O custo é síncrono. Monitorar latência, memória e saturação do coletor.

### Unidade e cobertura

| Grupo | Unidade |
| --- | --- |
| `initial` | Execução concluída com nova extração. Exclui recusas, falhas de gravação, reentregas terminais e retomadas canônicas sem nova extração |
| `edit` | Nova revisão salva pela rota de conversão, inclusive ajustes de destino |
| `restore` | Nova revisão com ao menos uma ação de restauração, inclusive comandos mistos |

O produto vem do trabalho autorizado. Edições sem esse vínculo ficam em `unknown`. Consultas, downloads, confirmações sem alteração, repetições idempotentes e edição fora da rota de conversão ficam fora do conjunto. Não correlacione eventos por horário. Não há chave para deduplicar retransmissões pelo coletor ou associar uma edição ao envio. Contam-se observações, sem inferir arquivos únicos, entregas ou aceitação externa.

| Resultado | Leitura |
| --- | --- |
| `assessed` | O avaliador produziu dimensões utilizáveis. Pode haver divergência material, cobertura parcial ou origem desconhecida |
| `inconclusive` | Sem blocos avaliáveis, movimentação desconhecida ou ambígua, bloco ambíguo ou aviso sem localização. Conserva os sinais disponíveis |
| `missing` | Sem relatório completo ou com mais de uma captura na mesma operação |
| `oversize` | Mais de 5.000 linhas físicas ou partes. Limite de custo da observação, sem truncamento ou alteração de critério financeiro |
| `incompatible` | Política ou vocabulário incompatível com o registro |
| `failed` | Exceção na captura ou avaliação. A exceção e sua mensagem são descartadas |

O esquema 1 identifica `2026-10-26.v3` e `shadow.v1`. A v3 é reaplicada à versão observada com os sinais do leitor. Em revisões esses sinais podem continuar sendo os da extração original. A comparação não consulta nem atesta a gravação do histórico oficial. As listas trazem presença distinta por versão, sem ordem de ocorrências, contagem de linhas, referências, valores ou texto livre. Causas fora da lista permitida são agrupadas em `other`. Os campos de identidade indicam apenas a origem da evidência. A moeda documental não atesta compatibilidade com a conta canônica. A revisão conserva as limitações de proveniência abaixo.

### Consulta offline

Use apenas mensagens desse prefixo, uma por linha, removendo o envelope do coletor na origem. Restrinja acesso e retenção conforme os logs operacionais. Não envie logs gerais ao relatório nem publique recortes pequenos. Em PowerShell, a partir de `backend`, com o Python do projeto em `$py`, o exemplo usa dez conclusões iniciais elegíveis contadas independentemente na mesma janela.

```powershell
Get-Content -Encoding UTF8 observacoes.log | & $py -m app.assessment_report --eligible 10
```

O [relatório](../backend/app/assessment_report.py) rejeita linhas prefixadas inválidas sem reproduzi-las. Compare `initial_observed` e `initial_evaluated` (inclui inconclusivas) com `initial_eligible`. A diferença `initial_gap` pode indicar perda, duplicação ou janelas incompatíveis. Omita `--eligible` sem uma base comparável. Nesse caso o denominador e a diferença ficam nulos. Zero elegíveis não produz uma taxa.

Em cada grupo, `transition/resultado/v3/revisão` mostra a matriz observada. Por exemplo, `assessed/clean/required` e `assessed/review/none` mostram direções distintas de desacordo. Leia também os motivos de cada par e as distribuições por dimensão. Informação e ressalva têm colunas próprias. Não some motivos sobrepostos. O resultado experimental não serve para alterar limiares ou medir precisão sem gabarito. Veja os [testes de isolamento, cobertura e repetição](../backend/tests/test_assessment_shadow.py).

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
