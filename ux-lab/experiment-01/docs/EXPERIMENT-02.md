# Experimento 02 — informações conectadas

## Decisão de experiência antes da implementação

O objeto principal da investigação é uma informação financeira com origem verificável. A entrada pode ser uma pendência ou a pasta de um cliente; ambas abrem o mesmo espaço de investigação, preservando mês, conta, busca e seleção. Uma relação é apresentada como uma afirmação que o usuário pode examinar, confirmar, corrigir, rejeitar e desfazer — não como uma linha em um grafo.

O percurso proposto é **Recebidos → Trabalho ou Clientes → Investigar → Reutilizar**. O **Conversor** permanece acessível diretamente e entrega OFX ou Excel antes de qualquer adesão à Central. A transição para a Central é opcional e explícita.

No espaço de investigação, a pessoa vê primeiro o valor, o contexto e a dúvida concreta; depois as evidências e o motivo das sugestões. A origem exibe o trecho correspondente e o arquivo integral. O histórico é uma seção secundária, disponível sem abandonar a investigação. A navegação inversa começa em uma nota e mostra os pagamentos conhecidos, com parcelas explicitamente alocadas.

## Hipóteses de valor

- **Menos procura:** uma movimentação reúne as evidências já conhecidas e explica por que podem se relacionar. Valor possível: reduzir o tempo de busca entre extrato, comprovante e nota.
- **Menos retrabalho:** documentos recebidos depois enriquecem informações existentes. Valor possível: esclarecer uma pendência sem reimportar ou refazer decisões anteriores.
- **Trabalho sobre exceções:** a fila destaca decisões úteis e permite seguir para a próxima, enquanto a carteira preserva a visão por empresa. Valor possível: distribuir a atenção sem exigir categorização de tudo.
- **Confiança verificável:** extração, sugestão e confirmação humana são distintas, a origem é preservada e as decisões são reversíveis. Valor possível: reduzir a necessidade de refazer conferências fora do produto.
- **Dados reutilizáveis:** exportações levam campos revisados, origem e relações confirmadas. Valor possível: aproveitar o trabalho já realizado em outro sistema, além de transportar arquivos.

São hipóteses, não benefícios comprovados nem evidência de disposição a pagar. Não foram realizadas entrevistas ou testes com usuários neste experimento.

## Dúvidas ainda abertas

1. Quem verifica as relações: auxiliar, analista, cliente ou mais de uma pessoa? Qual decisão exige uma segunda revisão?
2. Qual frequência e volume de novos documentos fazem a Central gerar valor recorrente, em vez de utilidade episódica?
3. Qual evidência é suficiente para cada relação? Valor e data iguais isoladamente não resolvem a identificação.
4. Como representar adiantamentos, estornos, várias moedas e alterações fiscais sem confundir pagamento, nota e obrigação? Esses casos não são implementados aqui.
5. Qual é a expectativa explícita de documentos por cliente? O protótipo não infere documentos obrigatórios nem completude mensal.
6. Quanto do tempo economizado vem de melhores dados de origem, e quanto vem da interface? Dados sintéticos não medem precisão de extração ou correlação.
7. Quais campos e formatos são realmente consumidos pelos sistemas contábeis usados pelos clientes? Os downloads são demonstrativos, sem integrações reais.
8. Como pessoas diferentes compreenderiam uma sugestão rejeitada ou uma correção desfeita? O histórico local demonstra o conceito, sem colaboração real.
9. Em que momento o usuário do conversor deseja continuar na Central, e que evidência de valor justifica esse convite?

## Critério para uma próxima rodada

Observar a pessoa explicar o pagamento de R$ 1.250, a taxa de R$ 30 e o saldo de R$ 300 ainda não relacionado; depois pedir que rejeite uma associação fraca, descubra a origem, desfaça uma correção e esclareça uma movimentação com um documento novo. Registrar tempo, necessidade de ajuda, confiança nas decisões e interpretação dos valores. Não usar quantidade de telas como medida de sucesso.

## Onde experimentar cada cenário

| Caso                                 | Caminho no protótipo                                             | Decisão ou limite observado                                                                |
| ------------------------------------ | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| 1. Pagamento, nota e PIX de R$ 1.250 | Trabalho → PIX Papelaria Ponto & Linha, Café Aurora              | Duas evidências, uma única parcela da nota; confirme e investigue no sentido inverso.      |
| 2. Venda 1.000, líquido 970, taxa 30 | Trabalho → Crédito de vendas, Rede Velo                          | O relatório explica a diferença; nenhuma saída bancária de R$ 30 é fabricada.              |
| 3. Nota 900, pagamento 600           | Trabalho → Acompanhar pagamento parcial                          | R$ 300 sem relação conhecida; acompanhamento não significa inadimplência.                  |
| 4. Movimento sem apoio               | Trabalho → PIX de R$ 240 ou Clientes → Café Aurora → outubro     | A ausência se limita ao que é conhecido nesta base.                                        |
| 5. Nota sem movimento conhecido      | Clientes → Café Aurora → Documentos → NF 117, Ateliê de Serviços | O valor da nota não é tratado como obrigação ou pagamento faltante.                        |
| 6. Extrato repetido                  | Recebidos → Adicionar informações → Mesmo extrato do Café Aurora | Não adiciona movimentos nem apaga decisões.                                                |
| 7. Duas notas de R$ 420              | Trabalho → Investigar duas notas de mesmo valor                  | A insuficiência de evidência fica explícita; a alocação não pode ultrapassar o pagamento.  |
| 8. Transferência de R$ 2.500         | Trabalho → Verificar transferência entre contas                  | Duas contas do Café Aurora; confirmação humana reversível, sem receita/despesa automática. |
| 9. Informação que chega depois       | Recebidos → nota XML PX-240 e comprovante → Investigar o PIX     | Acrescenta evidências à movimentação já existente, sem confirmar automaticamente.          |
| 10. Correção rastreável              | Trabalho → Conferir valor no original, Estúdio Forma             | Extraído -780, original -870; correção, revisão, histórico e desfazer.                     |

Caso adicional: Clientes → Estúdio Forma → Documentos → NF 180. A nota de R$ 1.800 tem duas parcelas confirmadas de R$ 1.100 e R$ 700. Isso permite testar o sentido inverso e distinguir nota, parcelas e comprovantes.

## O que esta implementação permite concluir

O protótipo torna as hipóteses observáveis: é possível executar as decisões, inspecionar as fontes, receber novas evidências, retomar o contexto e verificar os arquivos exportados. As relações são predefinidas e os valores são fictícios. Ele não demonstra precisão de IA, adequação fiscal, ganho de produtividade em uso real ou disposição a pagar. Esses pontos precisam de pesquisa com auxiliares e escritórios, usando critérios de sucesso acordados antes da próxima rodada.

[Execução e limites](../README.md) · [Galeria](SCREENS-02.md) · [Roteiros Playwright](../tests/central.spec.ts)
