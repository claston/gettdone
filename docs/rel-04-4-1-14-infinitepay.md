# REL-04.4.1.14 · Grade nativa InfinitePay sem resumo

O [leitor nativo](../backend/app/application/parsers/pdf/infinitepay_native.py) recebe uma grade reconhecida pelo domínio InfinitePay e pelas colunas de movimentação. O leitor de sinais já determina o valor pelo sinal impresso, associa o horário à quantia por posição e confere o dia contra o período quando disponível. O resumo permite uma conferência adicional. Exigir seus quatro controles antes da leitura impedia recuperar até uma grade íntegra sem saldos.

## Decisão por evidência

| Condição | Tratamento |
|---|---|
| Abertura, entradas, saídas, fechamento e posições diárias | Conferir brutos, equação do período e posições como antes. Divergência mantém a recomendação de revisão. |
| Fragmento detectado pela paginação e sem resumo | Manter a regra anterior de trecho, inclusive os controles diários quando presentes, os limites desconhecidos e o aviso de incompletude. |
| Parte do resumo ou apenas posições diárias no documento sem indicação de trecho | Manter a recusa. Um controle que não pôde ser lido não equivale à sua ausência. |
| Nenhum controle e sem indício de trecho | Exigir o relatório de movimentações, cabeçalho ordenado e operações em cada página. Conferir o tipo, o detalhe, o sinal e a associação das células. Recusar indícios de outro relatório, conflito de conta, valor avulso ou resíduo da tabela. Preservar todas as ocorrências sob revisão. |

O novo caminho aceita Pix com indicação de transferência, devolução ou direção compatível, depósito de vendas identificado como depósito InfinitePay e tarifa explicitamente debitada. Não decompõe o valor assinado em venda, recebível, antecipação e taxa. Uma devolução usa apenas o efeito assinado da linha. Cada repetição do cabeçalho deve conservar as seis colunas e anteceder lançamentos. Quando há várias tabelas por página, a primeira operação de cada tabela precisa de data impressa no próprio grupo. A continuação de uma grade única ainda admite herdar a data anterior. Um rodapé de ajuda só é descartado quando contém o domínio completo reconhecido pela mesma regra que identifica o emissor e não contém valor. Uma venda prevista ou um cancelamento sem efeito de caixa comprovado fica fora da recuperação. Uma extensão requer evidência de liquidação e contraprova de evento apenas informativo.

A [orientação do emissor](https://ajuda.infinitepay.io/pt-BR/articles/8092260-como-gerar-um-extrato-de-movimentacoes) prevê filtros. A cobertura é a das linhas visíveis. Uma página removida sem contador, uma operação apagada sem resíduo ou um filtro sem indicação podem ser indetectáveis. Sem controles impressos, manter saldos desconhecidos, zero conferências e revisão recomendada. Nem o líquido nem a última data criam um saldo.

## Como verificar

- [Modelo independente, transformações e downloads](../backend/tests/test_infinitepay_no_summary.py) conferem centavos, ordem, repetições, posição, movimentações compensatórias, inclusão e remoção de controles, paginação, deslocamentos e paridade Free e PRO.
- [Contraprovas e reabertura](../backend/tests/test_infinitepay_cash_evidence.py) cobrem históricos, resíduos, agência e conta, datas fora da grade e revisão de uma ocorrência repetida.
- A [conservação S2](rel-04-4-1-9-especificacao.md) começa depois da interpretação. Não detecta uma operação que nunca chegou a ser reconhecida. Ver [CF-01 a CF-11](financial-contracts.md).

Quando o cabeçalho traz o intervalo civil explícito entre duas datas, o leitor o repassa ao mecanismo de evidência de período. O OFX usa fim exclusivo no dia seguinte. Sem a janela, as datas dos movimentos não fornecem esses limites.

O campo Valor (R$) qualifica o layout. Sozinho, não cria uma declaração de moeda em CURDEF. Sem agência ou conta, a análise mantém os campos ausentes. O escritor OFX conserva os padrões de compatibilidade existentes e o escopo V2. Eles não comprovam o destino de importação. Sem posição contábil confirmada, o novo caminho não publica LEDGERBAL. Conferir o destino antes de importar e evitar reimportar períodos sobrepostos, especialmente após completar a identificação. Os [validadores REL-03.6](rel-03-6-qualificacao.md) medem propriedades diferentes e não comprovam aceitação pelo sistema contábil.

A qualificação permanente usa documentos inteiramente fictícios. Nenhuma amostra de cliente faz parte da suíte.
