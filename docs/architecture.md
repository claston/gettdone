# Arquitetura do OFX Simples

**Foco atual.** Converter PDF para OFX é o negócio principal. **Visão futura.** Evoluir o motor determinístico para estruturar dados financeiros e contábeis que possam ser materializados em diferentes formatos e sistemas. Um novo destino precisa de um problema concreto, sem obrigar todos os leitores a antecipá-lo.

Para corrigir uma leitura ou saída, vá direto ao [mapa financeiro](financial-contracts.md). Para discutir uma fronteira, escolha a jornada e localize a autoridade sobre o dado. As [propostas de ADR](decisions/062.md) registram opções para essa discussão.

## Jornadas independentes

**Princípios aprovados.** Produto define o problema e a experiência. Capacidade é a operação reutilizável. Tela é uma forma de oferecê-la. Antes de acrescentar um menu ou módulo, explicite a tarefa que a pessoa conseguirá concluir. Priorize uma jornada pequena e completa. Uma capacidade pode permanecer interna. Preserve a experiência aprovada no UX Lab sem impor limitações de telas antigas nem expor estados técnicos sem utilidade.

| Intenção | Fronteira a preservar | Evidência na implementação |
| --- | --- | --- |
| Converter no Free ou Conversor PRO | Enviar, conferir e exportar sem depender da gestão, de cadastro de empresas ou de arquivo permanente. Superfícies e limites podem variar. O mesmo fato financeiro recebe a mesma interpretação e alerta. | [Caso de uso sem tela](../backend/tests/test_convert_document_use_case.py) e [isolamento da gestão](../backend/tests/test_converter_financial_isolation.py) |
| Trabalhar com dados na Gestão de Documentos | Importar para preparar, conferir e usar os dados. A exportação pode vir depois. A organização documental é compartilhável. Confirmar a preparação ou vincular um comprovante não atesta pagamento. | [Preparação documental no PRO](pro-document-preparation.md) e [confirmação e desfazimento por HTTP](../backend/tests/test_document_conference.py) |
| Incorporar na Gestão Financeira | Só uma intenção de importação seguida do aceite autorizado da versão e do destino pode incorporar. Repetir a confirmação deve produzir um único efeito e recuperar o recibo. | [CF-12](financial-contracts.md#cf-12-incorporação) e [prévia obsoleta, concorrência e auditoria](../backend/tests/test_financial_preparation_postgres.py) |

**Hipóteses comerciais.** Empacotar essas capacidades, vender uma delas separadamente, mudar direitos, planos ou preços são decisões do proprietário. Os nomes das jornadas não definem uma oferta. Reconsiderar um experimento não autoriza retirar funcionalidades, código ou dados em produção.

## Percurso vigente

Recorte do código em `52cfceb`, conferido em 29/12/2026. O diagrama mostra responsabilidades e caminhos possíveis. A configuração pode mudar o percurso. Presença no código não comprova ativação em produção.

```mermaid
flowchart TD
    U["Envio pela API"] --> P["Processamento do documento"]
    B["Lote e worker"] --> P
    P --> E["Extrato e movimentos"]
    P --> T["Relatório com eventos e observações"]
    E --> V["Análise e controles do extrato"]
    V --> R["Revisão quando aplicável"]
    V --> X["Saídas elegíveis"]
    R --> X
    T --> F["Validações e política do relatório"]
    F --> X
    V -->|importação explícita| D["Preparação e prévia financeira"]
    D -->|confirmação autorizada da versão| A["Incorporação e recibo"]
```

- [`ConvertDocumentUseCase`](../backend/app/application/conversion/convert_document_use_case.py) delega a execução. O [worker](../backend/app/workers/conversion_lambda.py) processa trabalhos de lote. Siga o [pipeline do documento](../backend/app/application/conversion/document_conversion_pipeline.py) até o [leitor efetivo](../backend/app/application/parsers/service.py). Produto, modo de OCR e intenção financeira são escolhas distintas.
- Há acoplamento real. O [adaptador de extração](../backend/app/application/conversion/document_extractor.py) pode carregar o documento já interpretado em `legacy_parsed_document`. O [adaptador de extrato](../backend/app/application/conversion/statement_parser.py) ainda o consome. As interfaces, sozinhas, não demonstram independência entre extração e interpretação.
- A [análise](../backend/app/application/conversion_pipeline.py) alimenta a persistência e a [geração de arquivos](../backend/app/application/export_artifact_service.py). A [revisão](../backend/app/application/review_commands.py) pode mudar a versão ativa. Confirme a autoridade e o arquivo efetivamente baixado. [Consulta e regeneração](financial-contracts.md#cf-09-consulta-e-saldo-manual) podem devolver versões diferentes.
- Origem, extração, preparação revisada e dados incorporados têm ciclos distintos. [`FinancialIncorporations.confirm`](../backend/app/application/financial_incorporations.py) e [visibilidade financeira](../backend/app/application/financial_visibility.py) delimitam o aceite. O mesmo arquivo enviado outra vez não concede permissão para sobrescrever correções, histórico ou vínculos. Uma tentativa com resultado incerto pede verificação do estado e recibo antes de repetir.

## Domínios e saídas

Um **documento** é evidência. Uma **movimentação bancária** registra efeito em conta. Uma **obrigação** registra um compromisso com valores, situação e datas por papel. Um **lançamento financeiro** é o registro sob autoridade da gestão, sujeito ao seu próprio ciclo de aceite. A **conciliação** relaciona registros ou confronta controles. Uma sugestão de vínculo não funde ocorrências nem comprova liquidação.

**Exemplo de projeto, sem alegação de suporte a DDA.** Um título a vencer poderia sair em CSV ou Excel com vencimento, valor, situação e origem. Faltando prova de pagamento, preserve essa ausência. Não gere débito bancário, baixa ou OFX por inferência. Em sentido inverso, a sigla DDA no histórico de um débito efetivado não transforma um extrato em lista de obrigações.

Comece pelo [contrato de eventos e observações](financial-document-events.md), pelos [títulos genéricos](generic-title-reports.md) e por [`FinancialExportPolicy`](../backend/app/application/conversion/contracts/financial_documents.py). Os [testes de títulos](../backend/tests/test_generic_title_reports.py) e [downloads HTTP](../backend/tests/test_generic_title_reports_http.py) demonstram a analogia. Um novo layout precisa de prova própria. Na qualificação, confira os arquivos elegíveis baixados e a recusa dos formatos vedados. Diferencie títulos genéricos do perfil específico de [recebimentos com destino](../backend/tests/test_financial_document_events.py).

| Pergunta independente | Evidência que importa |
| --- | --- |
| A leitura foi fiel? | Cada ocorrência com sinal, data, papel, referência e origem. Totais iguais podem esconder uma troca de linhas. |
| O documento está completo? | Inventário independente por página, bloco e conta. Sem cobertura comprovada, explicite a incerteza. |
| Os controles conciliam? | Compare grandezas do mesmo escopo. Uma abertura inferida da própria equação não a valida. Informe divergências impressas sem corrigir o documento artificialmente. |
| Qual é a confiança? | Distinga campo ambíguo, recomendação documental e [avaliação passiva](conversion-assessment.md). Um indicador não certifica a extração. |
| O que pode ser entregue? | Aplique a [política do emissor](../backend/app/application/financial_document_export.py) à versão e ao destino. Diferencie dado legível sob revisão, formato inviável e associação insegura que exige suspensão conforme [CF-06](financial-contracts.md#cf-06-divergência-e-revisão). |

## Evolução modular

**Direção aprovada.** Preserve o motor determinístico. À medida que surgirem motivos comprovados, separe responsabilidades no ponto em que a evidência muda de forma. Este é um modelo de raciocínio para evolução, sem prescrever seis serviços, uma nova sequência obrigatória ou um tipo universal.

```mermaid
flowchart LR
    E["Extrair texto e geometria"] --> S["Reconstruir linhas e blocos"]
    S --> I["Interpretar por domínio"]
    I --> V["Validar escopo e controles"]
    V -->|se necessário| R["Revisar com evidência"]
    V --> M["Materializar por destino"]
    R -->|nova versão| V
```

Ao mudar uma fronteira, identifique o que o próximo consumidor precisa saber, o que poderia se perder e qual contraprova detectaria essa perda. Prefira uma mudança reversível no percurso existente. Exija benefício demonstrável antes de reescrever, generalizar, adicionar dependências, custos fixos, bancos, repositórios ou serviços. Reverter código não desfaz efeitos já aceitos ou entregues a terceiros.

## Mapa de decisões e fontes

| Pergunta | Onde decidir ou conferir |
| --- | --- |
| O que a tarefa autoriza? | Pedido vigente e [instruções do repositório](../AGENTS.md). Autonomia de execução não transfere decisões protegidas. |
| Qual o comportamento esperado? | Princípios aprovados acima e [contratos por efeito](financial-contracts.md). Para proteção específica consulte [S2](rel-04-4-1-9-manutencao.md), [FITID V2](rel-02-6-5-1-identidade.md) ou [procedimento de H6](../.agents/skills/qualify-financial-change/SKILL.md). |
| O que acontece nesta revisão? | Código do percurso efetivo e testes de fronteira na mesma árvore. Uma divergência com a regra aprovada é um achado a investigar. Não atualize a referência protegida para acomodá-la. |
| Como sustentar uma mudança? | [Investigação](../.agents/skills/investigate-financial-document/SKILL.md), [propriedades e contraprovas](h3-finance.md#prova-preventiva), [qualificação](../.agents/skills/qualify-financial-change/SKILL.md) e [revisão independente](../.agents/skills/qualify-financial-change/references/review.md) conforme o efeito. |
| Uma alternativa já foi aceita? | Consulte o estado e os critérios no [registro de ADRs](decisions/062.md). Planos datados e resultados de laboratório são contexto histórico. Decisões relevantes pendentes cabem ao proprietário. |

Mantenha cada regra junto da sua fonte. Uma nova invariante pertence ao contrato e ao teste, um procedimento recorrente à Skill pertinente e uma decisão de arquitetura ao registro. Na raiz deixe apenas o gatilho e o caminho. Preserve relatórios de campanha e [métricas opcionais](agent-metrics.md) localmente.
