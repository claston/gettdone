# E.2 — Conversor, Documentos e Financeiro

Implementação local de 30/11/2026, disponível em `/e2`. O experimento preserva as versões A/B/C/D e E1-A/E1-B, incluindo seus dados locais. As mudanças financeiras desta rodada aparecem somente em E.2.

## Decisões de experiência

| Decisão                                    | Comportamento para experimentar                                                                                                                                                                    |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Escritório e empresa como perspectivas     | Clientes, Conversor e Documentos no escritório; Financeiro e Documentos dentro de uma empresa. A troca não exige configurar outro ambiente.                                                        |
| Conversor independente                     | Baixar é a ação principal. Enviar, revisar, corrigir e finalizar não importa movimentos nem exige cadastrar empresa/conta. Os resultados ficam disponíveis para uso posterior.                     |
| Importação como decisão explícita          | A prévia apresenta destino, período, movimentos, saldos e restrições. Somente a confirmação acrescenta dados financeiros e arquiva os extratos correspondentes.                                    |
| Um único revisor                           | Conversor, Importar extratos e Preparar extrato abrem o mesmo componente e as mesmas correções. Desktop mantém dados e original lado a lado; celular alterna abas.                                 |
| Documentos utilizáveis sem dados bancários | Notas, comprovantes e documentos genéricos podem ser recebidos e organizados independentemente. Identificar um documento não cria um movimento.                                                    |
| Consulta financeira preservada             | Tabelas, saldos, agrupamentos, colunas, seleção, exportação e detalhamento de E.1. Resumo mensal sem gráfico, menos espaço vertical no extrato e períodos comuns antes do intervalo personalizado. |
| Origem acessível nos dois sentidos         | Movimento → original; original importado → linhas daquele arquivo; total → registros correspondentes. Dois documentos de apoio aparecem apenas no detalhe de um pagamento.                         |
| Retomada sem repetir trabalho              | Persistem empresa, conta, período, filtros, resultados da conversão, correções e arquivo em revisão. A importação iniciada no Financeiro restaura o contexto da consulta.                          |

As referências financeiras e os limites de sua adaptação estão registrados em [E.1](EXPERIMENT-E1.md). E.2 mantém esses padrões e usa a navegação documental das rodadas anteriores; não acrescenta uma central de tarefas ou associações.

## Cenários demonstráveis

Use **Conversor → Enviar arquivos** para ver o conjunto completo. Os mesmos exemplos podem ser recebidos por Documentos ou pela importação iniciada no Financeiro.

| Arquivo                             | Resultado da conversão / organização                                                     | Efeito de importar                                                                                         |
| ----------------------------------- | ---------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `forma_vertice_agosto_16-31.ofx`    | Empresa e conta identificadas; 18 movimentos.                                            | Preenche a lacuna de 16 a 31/08 do Estúdio Forma/Banco Vértice.                                            |
| `flora_vertice_novembro.pdf`        | 37 movimentos; primeira linha extraída com R$ 50,00 a mais. Original mostra R$ 2.415,28. | Exige corrigir R$ 2.465,28 para R$ 2.415,28 e confirmar a revisão. Depois completa novembro daquela conta. |
| `aurora_conta_nao_identificada.pdf` | Café Aurora identificado, conta ainda não cadastrada; 8 movimentos.                      | Selecionar ou adicionar Banco Lago, 9077-2. Não inventa uma conta para permitir a importação.              |
| `aurora_jardim_maio.pdf`            | 8 movimentos; empresa e conta identificadas.                                             | Acrescenta maio ao Banco Jardim, com saldo final igual ao inicial de junho.                                |
| `aurora_jardim_novembro_copia.pdf`  | Cópia do extrato já disponível.                                                          | Mantém os movimentos e correções existentes; não duplica nem substitui registros.                          |
| `flora_nota_052.pdf`                | Nota de R$ 1.800,00.                                                                     | Pode ser arquivada; não cria uma entrada ou saída bancária.                                                |
| `forma_comprovante_pix.pdf`         | Comprovante de R$ 870,00.                                                                | Pode ser arquivado, sem criar outra saída.                                                                 |
| `contrato_espaco.pdf`               | Documento genérico, inicialmente sem empresa e mês.                                      | Identificação manual em Documentos, sem processamento obrigatório.                                         |

A base inicial tem **3 empresas, 6 contas, 6 meses, 1.277 movimentos e 35 extratos importados**. Documentos começa com os 35 extratos e dois arquivos de apoio. Os quatro extratos novos acrescentam **71 movimentos**: 18 + 37 + 8 + 8. O conjunto pode chegar a **1.348 movimentos e 39 extratos**, com sete contas e sete meses representados. Maio está disponível apenas para uma conta; a nova conta tem somente novembro. Essa cobertura limitada permanece visível.

## Preservação dos dados e significado financeiro

- Conversão, arquivamento e importação são ações distintas. Arquivar um extrato não o inclui nos relatórios; importar não exige converter novamente. Documentos de apoio têm uma opção separada de arquivamento na prévia.
- Empresa e conta são sugeridas pelos dados conhecidos do exemplo. A empresa que estava aberta não é evidência suficiente para atribuir todos os arquivos recebidos a ela.
- A importação impede duplicação de uma fonte conhecida, sobreposição de períodos na mesma conta e saldo incompatível entre períodos adjacentes. A interface mostra o arquivo e o motivo; não ignora esses casos silenciosamente.
- Os originais e saldos informados pelo banco permanecem imutáveis. Correções de extração ficam separadas e entram no histórico ao importar. Alterações financeiras posteriores continuam disponíveis no detalhe e podem ser desfeitas.
- O reenvio de um arquivo já importado não sobrescreve informações confirmadas. Reclassificar empresa ou tipo de um extrato importado é protegido, pois afetaria movimentos existentes.
- Valores são calculados em centavos inteiros. Cada extrato original satisfaz saldo inicial + movimentos = saldo final. O erro de extração de Flora está apenas nos dados preparados, nunca no original.
- Entradas e saídas são bancárias; variação do saldo não é lucro. Transferências conhecidas ficam separadas nos relatórios e continuam compondo o saldo das contas envolvidas.
- Saldo indisponível não é zero. A cobertura descreve somente os arquivos recebidos, contas e intervalo selecionados. Nenhuma mensagem afirma conhecer toda a situação financeira da empresa.
- Busca e filtros da tabela restringem as linhas e seus totais. Eles não transformam o saldo bancário da conta em um total da busca. A exportação inclui contexto e limitações.

## Dificuldades encontradas e resolução

1. **Preservar E.1 sem manter estados concorrentes dentro de E.2.** Os dados sintéticos e funções puras de E.1 são reutilizados. E.2 possui uma única base local para seus módulos, separada da chave de E.1. Nenhum arquivo dos módulos anteriores foi alterado.
2. **Desvincular a conversão da importação sem perder a continuidade.** O resultado da conversão persiste. O mesmo revisor alimenta download, preparo por Documentos e importação financeira. Não há passo de conversão repetido para uma fonte já preparada.
3. **Voltar ao contexto correto após enviar documentos de várias empresas.** O Financeiro conserva empresa, contas, período, aba e filtros enquanto a conversão está aberta. A confirmação informa as empresas afetadas e permite abrir seus movimentos; não muda silenciosamente a consulta original.
4. **Adicionar contas sem depender do catálogo fixo de E.1.** Os primeiros testes identificaram uma falha na busca por uma conta nova. Busca, agrupamento e exportação foram ajustados para usar as contas locais de E.2, com regressão automatizada.
5. **Manter a identidade visual do original ao corrigir sua identificação.** Os PDFs sintéticos usam seus dados originais imutáveis. O teste compara os bytes antes e depois de editar a identificação e recarregar. Arquivos enviados mantêm os próprios bytes.
6. **Mostrar uma prévia extensa em telas pequenas.** Desktop apresenta os arquivos em tabela; no celular, cada arquivo organiza destino, valores e conferência verticalmente. A lista rola dentro da prévia e o comando de confirmação continua visível.

## Limites do experimento

- Extração predefinida somente para exemplos. Arquivos reais podem ser enviados em conjunto, organizados, visualizados quando o formato permitir e baixados. Não há OCR, leitura bancária real ou importador genérico de planilhas.
- Limites locais: 1 MB por arquivo e cerca de 3 MB de arquivos enviados. A duplicidade de uploads reais usa o conteúdo do arquivo, incluindo uma cópia renomeada. A proteção dos exemplos usa a identidade da fonte; não é um motor genérico de deduplicação bancária.
- OFX, XLSX, CSV, ZIP e PDFs sintéticos são arquivos reais de demonstração. No conversor independente, um OFX sem conta usa `NAO_IDENTIFICADA`, informado antes do download; uma diferença de saldo não recebe saldo final artificial. A aceitação por sistemas contábeis não foi validada.
- Estado somente neste navegador, chave `ofx-ux-lab-e2-v1`. Não há backend, autenticação, envio externo ou sincronização. **Reiniciar E.2** preserva os demais experimentos.
- As duas relações de apoio do pagamento à Papelaria são predefinidas. Não há sugestão, motor de associação, conciliação, gestão fiscal, contas a pagar/receber ou escrituração.
- Mobile validado com emulação Chromium. Sem validação em dispositivos físicos ou Safari. O bundle mantém o aviso de tamanho das bibliotecas locais de PDF e Excel.

## Avaliação sugerida

Peça à pessoa para converter e baixar antes de mostrar a importação. Depois, peça que aproveite um resultado no Financeiro, localize o documento original e explique o saldo do mês. Observe se ela diferencia download, arquivamento e importação sem recorrer à documentação. No segundo percurso, comece no Financeiro e avalie se a volta à consulta preserva seu trabalho.

Os [roteiros Playwright](../tests/integrated.spec.ts) cobrem essas jornadas em desktop e celular. As [17 capturas](SCREENS-E2.md) registram os estados principais; o protótipo é a referência para avaliar a interação.
