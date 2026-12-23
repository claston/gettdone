# Associação de históricos no extrato mensal do Bradesco

No extrato nativo mensal por período, um lançamento pode ocupar duas linhas de texto em torno de uma única quantia. Um débito de R$ 8,00 e um crédito de R$ 8,00 fecham o saldo mesmo quando o início da descrição do crédito passa para o débito. A conservação de movimentos já reconhecidos e a validação aritmética não detectam esse erro de leitura.

## Como conferir uma alteração

1. Use o [modelo sintético em centavos](../backend/tests/test_bradesco_monthly_history.py). Confira, por ocorrência, o dia, o histórico inteiro, o valor assinado, a referência e a página. No par mínimo, compare os espaçamentos de 15, 16, 17 e 24 pontos.
2. Confira as duas partes do crédito na região de origem. O PDF usa coordenadas verticais de baixo para cima. A região publicada usa a origem no alto da página.
3. Execute o [teste HTTP de Free e PRO](../backend/tests/test_bradesco_monthly_history_http.py) para verificar o mesmo par após persistência, revisão sem alteração, downloads e reimportação. Compare também os FITIDs entre representações equivalentes.
4. Para mudanças de palavras, preserve os espaços entre objetos separados visualmente mesmo se o PDF os declarar em outra ordem. Compare também uma palavra contínua e controles de outros leitores. Uma correção do histórico normalizado pode mudar o FITID V2 numa nova conversão. Reimportar o período pode duplicar operações no sistema de destino.

## Limites da leitura

O [leitor de colunas](../backend/app/application/parsers/pdf/native_cash_columns.py) mantém o agrupamento das quantias e as coordenadas de referência para datas, documentos e sinais. Só a fronteira do histórico entre dois lançamentos usa o ponto médio dos centros monetários, na mesma direção em que a seleção dos caracteres considera os centros. O saldo e o total continuam como limites de controle. O texto fica restrito à página e à coluna.

Se um caractere visível estiver tão perto da divisão que a diferença das duas distâncias não ultrapasse a resolução vertical da grade (2 pontos), a associação é incerta. Isso equivale a até 1 ponto de cada lado da divisão. O leitor interrompe a interpretação pelo erro de validação existente. A regra não se aplica a espaços em branco. A separação horizontal entre palavras usa metade da largura mediana dos glifos visíveis, seguindo a convenção de leitura horizontal nativa, somente para o histórico mensal.

A data de abertura registra uma posição. O primeiro lançamento precisa de evidência de dia de movimento. Depois de estabelecido, o dia pode continuar em linhas sem repetição de data, inclusive na virada de página. Uma divergência independente de total mantém os movimentos legíveis sob revisão.

A regra não resolve caracteres monetários ilegíveis, referências fragmentadas, reconstrução entre páginas ou cobertura de novos blocos. Veja também [CF-01, CF-02, CF-06 e CF-11](financial-contracts.md).
