# E.1 — Central Financeira

## Decisão de experiência

E1-A começa em Movimentações: tabela densa, ordenação, busca, filtros combinados, agrupamentos, seleção com totais, cópia e exportação do recorte. O saldo bancário permanece distinto do total das linhas filtradas. O detalhe abre sem abandonar a consulta.

E1-B começa no Financeiro: posição bancária, evolução mensal e relatório por categoria. Os valores abrem a composição por conta ou as movimentações correspondentes, com os mesmos filtros e totais. A análise funciona sem associação documental e sem classificação completa.

As alternativas compartilham empresas, extratos, correções e contexto de empresa/período/contas. A diferença está no ponto de partida e na navegação: registros para totais em A; totais para registros em B. A, B, C e D dos experimentos anteriores permanecem disponíveis.

## Referências estudadas em 30/11/2026

| Referência                                                                                                                                                                                                     | Padrão usado neste recorte                                                                                                                                                 |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Nibo — Contas e Extratos](https://ajuda.nibo.com.br/pt-BR/articles/7026167-como-usar-a-tela-contas-e-extratos)                                                                                                | Seleção de conta/período e posição por conta próxima do extrato.                                                                                                           |
| [Nibo — Resumo](https://ajuda.nibo.com.br/pt-BR/articles/7026258-como-usar-a-tela-resumo)                                                                                                                      | Comparação mensal e acesso aos componentes de um valor.                                                                                                                    |
| [Nibo — Relatórios Gerenciais](https://ajuda.nibo.com.br/pt-BR/articles/7026282-quais-sao-os-relatorios-do-nibo-gestao-financeira)                                                                             | Relatórios por categoria e detalhamento dos números, sem trazer resultado contábil ou agendamentos.                                                                        |
| [Conta Azul — Extrato de Movimentações](https://ajuda.contaazul.com/hc/pt-br/articles/46668737520141)                                                                                                          | Período, contas, colunas configuráveis e exportação da consulta.                                                                                                           |
| [Conta Azul — Fluxo de Caixa Mensal](https://ajuda.contaazul.com/hc/pt-br/articles/7322635478157-Relat%C3%B3rios-financeiros-como-interpretar-o-relat%C3%B3rio-Fluxo-de-caixa-mensal)                          | Matriz mensal de entradas/saídas e saldos inicial/final. Usamos somente registros bancários importados, sem previsão.                                                      |
| [Conta Azul — Posição de contas](https://ajuda.contaazul.com/hc/pt-br/articles/7322828420877-Relat%C3%B3rios-financeiros-como-interpretar-o-relat%C3%B3rio-Posi%C3%A7%C3%A3o-de-contas-por-cliente-fornecedor) | Padrão de relatório filtrável. O produto de referência inclui obrigações por cliente/fornecedor, que ficam fora deste experimento; aqui a posição é estritamente bancária. |
| [Excel — Filtros de tabela](https://support.microsoft.com/pt-br/excel/get-started/filter-data-in-a-range-or-table-in-excel)                                                                                    | Filtros cumulativos, busca textual/numérica, indicação do recorte e totais sobre as linhas visíveis.                                                                       |
| [Excel — Tabela Dinâmica](https://support.microsoft.com/pt-br/excel/pivottable-options)                                                                                                                        | Agrupamentos com subtotais e acesso às linhas de um grupo.                                                                                                                 |

São adaptações de interação, não reprodução de identidade visual ou regras contábeis dos produtos de referência.

## Semântica financeira

- Entradas e saídas representam movimentos bancários. Não são chamadas de receitas/despesas contábeis; variação do saldo não é lucro.
- Transferências conhecidas aparecem separadamente. Na visão de uma única conta, sua entrada/saída continua necessária para explicar o saldo.
- Valores monetários são calculados em centavos inteiros. Saldo inicial + entradas − saídas = saldo calculado, quando há cobertura contínua.
- Saldo informado pelo extrato e valor corrigido pelo usuário permanecem distintos. Uma correção de valor altera os totais e mostra a diferença em relação ao original; não altera o documento nem inventa ajuste bancário.
- Lacunas de cobertura ficam explícitas. Ausência de extrato não significa saldo zero ou ausência de movimentos. Saldos de datas diferentes não são somados como se fossem simultâneos.

## Perguntas para comparar as alternativas

1. A pessoa encontra uma saída específica e sua origem mais rapidamente em A?
2. Em B, consegue explicar a variação entre dois meses e chegar às linhas que a compõem?
3. Entende a diferença entre total filtrado, saldo de conta e transferências internas?
4. Reconhece o limite de uma análise com extratos incompletos?
5. Consegue responder às perguntas financeiras habituais sem exportar para uma planilha?

O protótipo avalia apresentação e navegação. Não mede qualidade de extração nem substitui validação com empresários e contadores.

## Dados e limites implementados

- Café Aurora, Estúdio Forma e Flora Botânica; duas contas por empresa; junho a novembro de 2026.
- Base inicial: **1.277 movimentações em 35 extratos**. Base completa dos exemplos: **1.332 movimentações em 37 extratos**. Todos os 37 arquivos satisfazem a igualdade entre saldo inicial, movimentos e saldo final; os cálculos usam centavos inteiros.
- Lacunas deliberadas: Estúdio Forma/Banco Vértice de 16 a 31/08 e Flora Botânica/Banco Vértice durante novembro. Os dois complementos podem ser importados. Repetir uma importação não duplica os registros.
- Recebimentos, pagamentos, aportes, tarifas e pares de transferências internas; há contrapartes e categorias desconhecidas. Esses movimentos permanecem na análise. Não há previsão de caixa, títulos em aberto, classificação fiscal ou apuração de resultado.
- Importação simulada com quatro arquivos oferecidos no diálogo (dois complementos e dois repetidos), sem upload de documentos reais ou extração. A consulta inicia com os extratos já importados para permitir comparação imediata.
- PDF sintético e OFX original gerados a partir da base imutável. O detalhe identifica arquivo, conta, intervalo e referência da linha. Para OFX, a visualização apresenta uma representação legível e permite abrir o conteúdo textual original.
- Edição de descrição, contraparte, categoria, observação e valor extraído, com histórico e desfazer. Valor de transferência conhecida permanece protegido para não desequilibrar um par. O saldo calculado e o informado pelo banco são apresentados separadamente quando uma correção produz diferença.
- CSV e Excel exportam todas as linhas filtradas, em todas as páginas; uma seleção explícita restringe a exportação. Excel inclui o contexto da consulta e a cobertura. O relatório mensal preserva saldos indisponíveis e limitações. Nenhuma exportação depende de conferência ou de documentos associados.
- Estado local compartilhado em `ofx-ux-lab-e1-v1`, sem alterar as chaves de A/B/C/D. Persistem dados importados, correções, empresa/período/contas, filtros, agrupamento, colunas e a aba de cada alternativa. Seleção de linhas e janelas abertas são temporárias. Não há transmissão externa ou sincronização entre dispositivos.

O resumo considera o período e as contas do cabeçalho. A busca e os filtros da tabela refinam somente seus registros e totais, sem transformar o saldo bancário em soma de linhas filtradas. Nos relatórios, transferências conhecidas ficam em linhas próprias; na tabela de movimentações, os totais incluem as transferências que estiverem no recorte e indicam isso no rodapé.

## Roteiro de comparação

Use as mesmas perguntas nas duas alternativas, reiniciando E.1 entre participantes:

| Pergunta | Cenário verificável |
| --- | --- |
| Qual foi o pagamento à Papelaria em novembro? | Café Aurora; 06/11; saída de R$ 1.250,00; origem preservada no detalhe. |
| Quais registros explicam as saídas de agosto? | Café Aurora; gráfico, resumo mensal e tabela devem levar às mesmas linhas e ao mesmo total. |
| Quanto havia em cada conta no fim de novembro? | Abra os saldos por conta e sua composição. Compare a seleção de uma conta com o consolidado. |
| É possível analisar sem classificar tudo? | Abra “Sem categoria” no relatório; os registros podem ser consultados e exportados. |
| Os valores de agosto de Estúdio Forma representam o mês inteiro? | Não: falta a segunda metade do extrato do Banco Vértice. Consulte a origem e importe o complemento. |
| O saldo de novembro de Flora Botânica é zero? | Não: o saldo consolidado está indisponível porque falta um dos extratos. |

Registre tempo, erros de interpretação, perda de contexto e necessidade de exportação. As alternativas são hipóteses de design, sem uma vencedora definida antes dos testes com usuários.

[Execução local e percurso guiado](../README.md) · [Galeria de capturas](SCREENS-E1.md) · [Roteiros Playwright](../tests/finance.spec.ts) · [Verificações matemáticas](../src/finance/model.test.ts)

## Verificação da entrega — 30/11/2026

- Windows, Node 22.23.5, Chromium 145: **23 testes unitários aprovados**, dos quais 8 verificam cálculos, cobertura, filtros, importação repetida e edições de E.1.
- **76 cenários Playwright aprovados**: 24 de E.1 e 52 dos protótipos anteriores. Depois do ajuste final de largura dos relatórios, os 24 de E.1 e os 2 roteiros de capturas gerais foram repetidos: **26 aprovados**.
- TypeScript, build Vite, ESLint e scan UTF-8/mojibake aprovados. Rotas `/e1/a`, `/e1/b` e página inicial conferidas também no build servido localmente, sem erros de JavaScript.
- 16 capturas novas, com revisão visual de tabelas, detalhe, original e cobertura parcial. Celular testado por emulação Chromium, sem validação em Safari ou aparelho físico.
- Revisão de linguagem: ausência de extrato não vira saldo zero; correção não altera o original; totais filtrados, transferências e limitações de cobertura permanecem explícitos. Não há promessa de conciliação, resultado contábil ou recebimento completo da empresa.
- Limitação técnica conhecida: aviso de bundle acima de 500 kB, pelas bibliotecas locais de PDF e Excel e pela coexistência dos experimentos. Nenhuma arquitetura de produção, API, migração ou integração foi alterada.
