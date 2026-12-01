# PRO V2 — trabalho documental e revisão sequencial

Avaliação de 01/12/2026 sobre o aplicativo do commit `d340ce62` (PR #650). Esta entrega contém diagnóstico, proposta de escopo e evidência reproduzível. Não implementa a nova fila nem declara aceite da experiência. Complementa a [avaliação arquitetural](pro-v2-incorporation-assessment.md) e substitui a ideia de que melhorar a consulta individual seria suficiente para OFX-88/89.

## Decisão proposta

Criar **Trabalho** como uma visão operacional transversal do escritório, também acessível dentro da empresa. Usar uma tabela compacta para escolher documentos e uma área ampla, contínua, para trabalhar na seleção. Recuperar de A a sequência e a orientação por ação; de E.2, o contexto de navegação, a grade e a separação entre revisar, baixar e importar. Manter E1-A como referência exclusiva da consulta financeira.

Reaproveitar os comandos, controladores, visualizadores e exportadores atuais. Substituir a composição visual do revisor e sua navegação centrada em lote quando necessário. Não criar outro cadastro de documentos, outro editor de dados, outro motor de revisão ou um sistema genérico de tarefas.

Há duas dependências diferentes: **compor a experiência sequencial não exige trocar a persistência**; garantir que uma correção de preparação nunca altere dados financeiros exige a OFX-87. O revisor atual já pode editar a autoridade financeira. Uma interface nova, sozinha, não muda esse efeito.

## Referências consultadas e limites

| Referência | Uso nesta avaliação |
| --- | --- |
| A, rota `/a`, commit `79a7dbbfa22e5422421881fecec06e72e6d63abf` | Fila, identificação, correção, confirmação em sequência, pausa, retomada e exportação. A permanece nesse checkout fixo do laboratório. |
| E.2, rota `/e2`, mesmo commit | Conversor, original/grade, correção, download, confirmação e prévia de importação; estado simulado no navegador. |
| E1-A, commit `e01b96e5b91b8867bdcf39eb4218210f7f07eef2` | Movimentações, contas, extratos importados e resumo; fronteira de consulta, sem novo redesenho. |
| OFX-84–93 | Todas consultadas. 84–86 preservam o recorte autorizado; 87 permanece gate arquitetural; 88/89 recebem a proposta abaixo; 90–92 conservam o escopo financeiro; 93 deve incorporar o aceite de produtividade. Nenhum status foi promovido a concluído. |
| Arquitetura B | [OFX-68](review-command-service-ofx68.md), [OFX-69](canonical-movements-ofx69.md), [OFX-70](canonical-pro-ofx70.md), [contrato V2](pro-v2-foundation.md), [avaliação e inventário de ingestão](pro-v2-incorporation-assessment.md), [evidência anterior](pro-v2-assessment-evidence.md). |

O laboratório usa dados fictícios e `localStorage`; não comprova salvamento remoto, concorrência, auditoria ou ausência de incorporação automática. Os resultados do aplicativo usam ambiente local descartável e serviços reais. A matriz de evidências distingue esses níveis.

## Comparação das jornadas

| Etapa | Aplicativo atual | A | E.2 | Direção proposta |
| --- | --- | --- | --- | --- |
| Encontrar trabalho | Documentos organiza arquivos; a situação combina processamento/revisão. Não há fila transversal por ação. | Grupos de pendências e início da conferência; clientes na mesma sequência. | Conversor e contexto de empresa; sequência dos resultados convertidos. | Tabela do escritório com situação acionável, filtros e seleção explícita. |
| Abrir a revisão por Documentos | Consultar arquivo → conferência → link para outra rota. | Uma ação inicia a sequência no modal amplo. | Revisar resultado abre original e grade. | Uma ação abre o workspace da seleção. Consulta individual continua em Documentos. |
| Corrigir e salvar | Grade, autosave, operações versionadas, recibos, conflitos, histórico e proveniência já existem. | Correções no navegador; comprovante mostra campos informativos, não uma grade bancária. | Grade de preparação, correção, diferença de saldo e download. | Mesmas regras/comandos reais; composição por tipo; estado de gravação visível. |
| Confirmar e avançar | Já existe avanço ao próximo pendente do lote/cliente. O acesso por um lote de um arquivo não alcança o arquivo de outro lote. | Confirma e avança na fila capturada, inclusive entre empresas. | Avança entre resultados convertidos, não uma seleção arbitrária transversal de documentos. | Confirmar a versão salva e avançar na seleção, sem retorno intermediário obrigatório. |
| Adiar | Próximo pendente/navegação não representam um adiamento persistido de trabalho. | “Continuar depois” fecha a revisão. Não significa adiar este documento e seguir no próximo. | Fechar e reabrir revisão; não é um comando de adiamento da fila. | “Deixar para depois” mantém pendência e avança; “Voltar à fila” encerra a sessão visual. |
| Retomar contexto | `return_to` conserva parte dos parâmetros; busca/ordem/posição locais não têm contrato completo após desmontagem. | Fila e documento ativo persistidos no navegador; isso não prova retomada entre dispositivos. | Estado de navegação no navegador. | URL + sessão visual por usuário/escopo; revalidar documentos e versões no retorno. |
| Selecionar e baixar | Exportadores por arquivo/lote/cliente e pacote por empresa/mês já existem; não equivalem à seleção transversal do novo trabalho. | Conferidos → seleção → exportação, com exclusões por formato. | Download da conversão separado da importação. | Selecionar revisados e usar exportadores existentes; explicar exclusões e formatos por tipo. |
| Importar | Contrato V2 explícito ainda ausente; dados atuais podem já ser financeiros. | Não estabelece contrato financeiro. | Prévia e confirmação simuladas. | Somente após OFX-87/88, explícita e versionada; jamais efeito de confirmar revisão. |

**O que não copiar dos protótipos:** a exigência universal de cliente/mês de A; um bloqueio de toda revisão apenas porque falta metadado opcional; uma divergência de saldo tratada como prova de erro em cada linha; estado local anunciado como salvamento remoto; sequência E.2 limitada implicitamente aos convertidos; o encerramento da revisão usado como sinônimo de adiamento. A central de associações D não participa desta proposta.

## Composição de Trabalho, Documentos e Financeiro

| Espaço | Responsabilidade | Entrada e saída |
| --- | --- | --- |
| Documentos | Localizar e organizar arquivos, consultar original/extração, contexto e ações do arquivo. | “Revisar” pode iniciar Trabalho com uma seleção; retornar ao mesmo recorte documental. |
| Trabalho | Identificar o que precisa de ação, revisar em sequência, resolver problemas comprovados e preparar resultados. | Escritório sem empresa obrigatória; empresa aplica filtro inicial. Conversor pode encaminhar os resultados para esta mesma experiência. |
| Financeiro | Consultar dados efetivamente incorporados, preservando o legado e as regras de OFX-87. | Movimentações/E1-A; origem abre evidência contextual. A fila não decide o que entra na consulta. |

Navegação proposta: escritório com Clientes, Trabalho, Conversor e Documentos; empresa com Financeiro, Trabalho e Documentos. Conversor continua acessível como ferramenta independente. O rótulo Trabalho não deve apontar silenciosamente para os trabalhos mensais existentes de `/works`: esses objetos têm outra finalidade e continuam acessíveis nos fluxos vigentes.

Tabela de Trabalho: seleção, arquivo/tipo, empresa, período identificado, situação, próxima ação. Conta só quando pertinente; motivo curto sob a situação, detalhes ao abrir. Ordenação inicial estável por necessidade de ação e recebimento, com opção explícita de ordenar; jamais reordenar a seleção ativa após cada save. Não exibir cartões de KPI, estágios técnicos ou um diagrama de pipeline.

Filtros: empresa (incluindo não identificada), período do documento, tipo, situação e pesquisa por arquivo. “Período não identificado” é filtro próprio; não substituir silenciosamente por data de upload. Um arquivo com vários períodos aparece por interseção com o recorte, conservando todo o conteúdo e sua proveniência. Não apresentar a extensão entre a primeira e a última transação como cobertura confirmada.

A lista deriva dos IDs existentes de documento/job, resultado e revisão. `GET /api/pro/documents` já fornece contexto, tipo, disponibilidade, situação, `bank_reviewed` e verificação manual. Não fornece hoje toda a elegibilidade de incorporação nem todos os motivos de extração. Carregar detalhe autorizado quando necessário; não inferir erro específico de uma recomendação genérica de revisão.

No primeiro recorte de apresentação, seleção limitada aos documentos efetivamente carregados, com quantidade explícita. Não chamar isso de “todos do escritório”. Pesquisa atual percorre páginas autorizadas; filtros globais de situação, totais e seleção de todo o recorte exigem contrato paginado de consulta. Essa evolução é de leitura sobre fontes existentes, não um cadastro paralelo, mas também não deve ser anunciada como capacidade já existente da API.

## Situação visível e ação correspondente

Uma situação principal por documento, acompanhada apenas do motivo relevante. Não modelar os sete nomes como uma cadeia obrigatória. Reavaliar após respostas do servidor; ausência de associação com movimento nunca gera pendência.

| Situação candidata | Evidência necessária | Ação real ou proposta condicionada |
| --- | --- | --- |
| Em processamento | Job ainda em execução/espera, com disponibilidade atual | Acompanhar; original se disponível. Não oferecer confirmação antes do resultado. |
| A identificar | Falta/ambiguidade de informação necessária à ação escolhida | Abrir identificação. Empresa não é requisito para converter/baixar; metadado opcional não torna todo documento pendente. |
| A revisar | Resultado disponível sem confirmação válida para a versão; ou recomendação real de revisão | Abrir o revisor apropriado ao tipo. Aviso genérico no documento; alertas de campo só com evidência. |
| Revisado | Confirmação vigente da versão bancária ou verificação documental correspondente | Baixar quando houver resultado/exportador; continuar disponível para outra finalidade. Editar invalida a confirmação conforme os comandos existentes. |
| Pronto para importar | Extrato elegível, destino e versão válidos, sem bloqueio indicado pelo servidor | Abrir prévia da OFX-87. **Não derivar hoje de `bank_reviewed` nem exibir como entregue.** |
| Concluído | Finalidade efetivamente atendida e reconhecida pelo domínio existente/aprovado | Proposta: conclusão documental para apoio conferido; conversão independente pode terminar com resultado revisado disponível. Nunca exigir importação. A definição final de conclusão/download precisa ser aprovada antes de publicar esse rótulo. |
| Precisa de atenção | Falha, conflito de gravação, indisponibilidade, ambiguidade real ou outra restrição identificada | Mostrar impacto e ação específica existente: resolver conflito, conferir campo, ajustar identificação ou consultar disponibilidade. Não prometer reprocessamento/recuperação sem suporte. |

Prioridade visual: indisponibilidade/erro impeditivo, processamento, contexto indispensável, revisão e resultado disponível. Podem coexistir fatos (revisado e incorporado, por exemplo), sem adicionar contagens potencialmente sobrepostas. Um extrato com saldo desconhecido não deve ser apresentado como saldo validado. Um comprovante sem associação pode estar concluído documentalmente.

O marcador de adiamento pertence à sessão visual da seleção, não altera revisão, prazo ou situação financeira. Persistir um motivo compartilhado entre operadores seria uma capacidade adicional a avaliar; não criar uma tabela de tarefas para viabilizar “Deixar para depois”.

## Workspace proposto

```mermaid
flowchart LR
    D[Documentos: localizar e consultar] -->|Revisar seleção| W[Trabalho: original e dados]
    C[Conversor: resultados existentes] --> W
    Q[Fila do escritório ou empresa] -->|Iniciar ou retomar| W
    W -->|Salvar e confirmar revisão| N[Próximo da seleção]
    N --> W
    W -->|Deixar para depois| N
    W -->|Voltar com contexto| Q
    W --> R[Resultados revisados]
    R --> B[Baixar pelos exportadores existentes]
    R -->|Somente após OFX-87/88| P[Prévia e confirmação explícita]
    P --> F[Financeiro: consulta E1-A]
```

Cabeçalho compacto: voltar à fila, empresa e arquivo ativos, tipo/período, “7 de 20”, estado de gravação. Empresa sempre visível quando a sequência cruza clientes. Faixa lateral recolhível com a seleção; não duas listas grandes concorrendo com a grade. Centro dividido entre original e dados, com largura ajustável e origem/página sincronizadas. Rodapé estável: anterior, próximo, deixar para depois, confirmar e próximo. Download disponível quando suportado, sem ocupar o lugar da ação principal de revisão.

Extrato usa a grade de transações, validações, saldos e referências existentes. Relatório financeiro usa suas observações e semântica; comprovante usa dados e verificação pertinentes. Genérico oferece original, identificação e anotação/verificação somente onde o produto já as suporta. Não criar linhas bancárias a partir de comprovantes ou campos fictícios editáveis. Campos não editáveis devem permanecer claramente informativos.

No celular, alternar Original/Dados mantendo documento, página, seleção e alterações; controles anterior/próximo acessíveis sem rolagem longa. No desktop, workspace ocupa a área principal, sem abrir outro diálogo a cada arquivo. Diálogos ficam reservados a conflitos, descarte explícito e futuras confirmações que exigem decisão. Navegação por teclado preserva os atalhos existentes e não captura teclas enquanto se edita um campo.

### Salvamento, confirmação e navegação

1. Ao iniciar, capturar IDs ordenados e contexto da seleção; revalidar autorização e disponibilidade de cada item. A seleção atravessa lotes, mas cada comando resolve o lote/job/análise real do item ativo.
2. Editar usa o mesmo controlador/repositório e as mesmas versões. Mostrar “Salvando…” enquanto a gravação está em curso; “Salvo” somente após recibo confirmado. Não inventar sucesso por atualização otimista ou tempo decorrido.
3. Confirmar e próximo termina a edição focada, aguarda gravação/recuperação e confirma a revisão da versão atual. Avançar somente após sucesso; erro ou conflito mantém o documento ativo com os dados necessários à recuperação. Não marcar revisado localmente para contornar falha HTTP.
4. Próximo/anterior/deixar para depois também respeitam o salvamento pendente. Navegar não confirma. Adiamento deixa o documento pendente, registra apenas a posição na sessão e avança ao próximo disponível. No fim, mostrar quantos foram confirmados e quais ficaram para depois, sem duplicar contagens.
5. Se outro operador alterar a versão, expirar o resultado ou mudar acesso/contexto, invalidar a confirmação/seleção afetada e revalidar. Não pular silenciosamente itens indisponíveis nem manter empresa anterior em resposta atrasada.
6. Baixar aguarda gravações e usa a mesma versão/autorização dos exportadores. Seleção de formatos informa itens incluídos e excluídos; suporte/genérico pode oferecer original, nunca OFX inventado. Download não incorpora nem prova que um arquivo foi recebido pelo sistema contábil.

O controlador atual já bloqueia confirmação com save sujo/em andamento/erro e faz flush antes de exportar. `selectConversion`, porém, troca o ativo sem esse mesmo protocolo; o novo avanço entre lotes deve completar esse contrato, sem reimplementar a gravação. O callback de confirmação contextual atual também pode preparar identificação; não reutilizá-lo como uma suposta confirmação independente V2 antes da OFX-87.

Uma adaptação pequena é expor a espera de gravação já usada pelo controlador e colocar a sequência ordenada acima dele. Cada item resolve `job_id`, `batch_id`, cliente e análise autorizados; trocar de lote só desmonta o controlador anterior após confirmar o save. `nextPendingConversion` hoje procura o primeiro pendente após ordenar por situação, não o próximo ID de uma seleção congelada. Essa regra de navegação deve mudar sem criar outro comando de edição. O indicador canônico existente pode contextualizar o fluxo legado; a futura distinção preparação/incorporado deve vir do servidor da OFX-87.

### Retorno e retomada

URL para contexto compartilhável: origem (Trabalho/Documentos/empresa), empresa, período, tipo, situação, busca e ordem. Sessão visual por usuário e escopo: IDs selecionados na ordem, ativo, adiados, âncora/offset da lista, painel, página do original e foco da grade. Guardar apenas o necessário à navegação; não duplicar dados extraídos/financeiros em outro armazenamento de edição.

Voltar restaura filtros/ordem/seleção e âncora, depois revalida os itens. Reload reabre o ativo se autorizado/disponível. Saída da conta limpa a sessão visual; troca de empresa não reutiliza contexto inválido. `reviewReturnTo` hoje aceita uma lista restrita de rotas/parâmetros: ampliá-la com a nova rota e parâmetros controlados, mantendo proteção contra retorno externo.

Primeira entrega: retomada no mesmo navegador/sessão, informada com precisão. Retomada entre dispositivos ou operadores não existe por consequência de `localStorage`; requer decisão explícita sobre metadados de sessão compartilhados. O salvamento de dados e a confirmação continuam no servidor independentemente dessa limitação de navegação.

## Reaproveitar e substituir

| Capacidade/componente | Tratamento |
| --- | --- |
| `documentsService`, organização, recebimentos, retenção e autenticação | Reutilizar fontes/segurança. Criar projeção de apresentação; ampliar consultas de leitura apenas quando o filtro global exigir. |
| `DocumentTable`/`DocumentDialog` | Preservar consulta em Documentos. Reutilizar células/visualizador; criar tabela operacional e entrada direta no workspace, sem transformar o diálogo atual na fila. |
| `WorkspaceScreen` | Substituir seletivamente cabeçalho, navegação e distribuição visual. Não considerá-lo um bloco visual indivisível. |
| `useWorkspaceController` | Reutilizar autosave, confirmação, histórico, conflito e exportação. Adaptar seleção/avanço com espera de gravação e identidade por item, em passos pequenos e testáveis. |
| `createHttpWorkspaceRepository`, `ClientWorkspace` | Reutilizar transporte, paginação, caches, versões e autoridade. O modo cliente já reúne lotes e inclui tipos de apoio: neste fixture abriu 8 documentos (4 extratos, 3 comprovantes, 1 genérico). Seus rótulos ainda dizem “Extratos do cliente”/“Exportar extratos”. Ampliar para a seleção transversal, sem outro writer. |
| `TransactionGrid`, `DocumentViewer`/PDF, navegação por origem | Reutilizar edição e proveniência; nova composição responsiva. |
| `FinancialReportReview`, `DocumentEvidenceReview`, controles fiscais/documentais | Compor conforme o tipo e capacidade efetivos; não impor a grade bancária. |
| `ReviewCommandService`, `CanonicalProService`, repositório SQL | Preservar comandos, CAS, recibos, histórico, barreira de autoridade e recuperação. Sem alterações nesta avaliação. |
| `OfficeDocumentControls`, verificação manual, exportação por arquivo/lote/cliente e pacote | Reutilizar finalidades existentes. Pacote por empresa/mês não vira exportação transversal completa apenas com novo rótulo. |
| Relações documentais | Ação contextual opcional; não é navegação principal nem condição universal de conclusão. |

## Recortes independentes e dependências

| Recorte proposto | Pode avançar sem mudar OFX-87? | Limite verificável |
| --- | --- | --- |
| P1 — entrada Trabalho, tabela compacta, filtros disponíveis e seleção explícita | Sim, sobre consulta existente | Sem situação/contagem/ação inventada. Se a API só permitir página, declarar o alcance. |
| P2 — contexto de retorno, sequência de IDs, progresso, anterior/próximo/adiar e workspace amplo | Sim, como apresentação e orquestração dos comandos existentes | Validar com API real e autoridade atual; nenhuma promessa de isolamento financeiro ainda. A adaptação entre lotes precisa garantir gravação antes de trocar o controlador. |
| P3 — composição por tipo, original/grade, estados de save/conflito, download já suportado | Sim | Manter as capacidades reais por documento; conservar a autoridade existente. Free não recebe alterações. |
| P4 — filtros/contagens globais de situação e exportação de seleção entre empresas | Em parte | Consultas/agrupamento precisam de extensão de contrato se ausentes. Reutilizar exportadores; não declarar apresentação pura quando houver nova API. |
| Revisão de preparação sem efeito financeiro, elegibilidade, prévia/recibo e reprocessamento candidato | Não | OFX-87 aprovada e implementada, depois OFX-88. Desligar recuperação num fixture não comprova essa garantia em produção. |
| Retenção separada por domínio e carência aprovada | Não | Contrato arquitetural/comercial e compatibilidade de expurgo; conservar prazos atuais até lá. |

P1–P3 podem ser desenvolvidos e avaliados antes da incorporação explícita; habilitação para novos dados V2 depende do gate de autoridade. Uma confirmação no fluxo antigo pode continuar sendo exercitada como fluxo antigo, com seu efeito declarado. O aceite completo do pedido não se encerra com esses recortes.

## Atualizações propostas para OFX-88 e OFX-89

**OFX-88:** ampliar a composição do revisor para uma seleção sequencial, incluindo resultados de diferentes lotes/clientes; manter um único motor. Adicionar progresso, anterior/próximo, confirmar e próximo, deixar para depois e retorno/retomada. Aceitar grade por tipo, save/recibo, conflito, refresh e versão obsoleta. Separar os subitens de apresentação P2/P3 do gate da independência financeira. Confirmar revisão não importa; exportação e revisão independente permanecem possíveis sem empresa prévia quando tecnicamente cabíveis. Importação e edição de já incorporados seguem OFX-87. Não concluir a issue apenas com o novo shell.

**OFX-89:** separar organização/consulta em Documentos de trabalho operacional. Acrescentar a fila transversal/contextual derivada dos documentos e resultados existentes, estados condicionais, filtros/seleção com alcance preciso e ações por tipo. Acrescentar preservação de recorte/ordem/posição, retorno vindo de Documentos e ligação à revisão compartilhada da OFX-88. Comprovantes/genéricos não exigem associação nem etapas bancárias. P1 é independente; totais globais/exportação transversal e campos faltantes devem ser inventariados antes de classificá-los como apresentação.

Manter dependências 87→88→89 para o aceite integrado, sem usá-las para bloquear toda construção visual independente. Registrar os subitens no corpo/comentário, sem criar atividade marcada como entregue por protótipo. OFX-84 recebe o ajuste de direção e OFX-93 a matriz abaixo; OFX-90–92 não mudam de objetivo.

## Aceite de produtividade a executar na implementação

O fixture do aplicativo contém 20 documentos de três empresas: 8 extratos, 8 comprovantes e 4 genéricos; inclui 2 sem empresa associada e 2 resultados com aviso de extração. Os três extratos iniciais representam dados financeiros existentes. O fixture A seleciona 20 exemplos originais de três empresas, com suas divergências/identificação; não é o mesmo conjunto de dados nem um teste equivalente de persistência.

| Passo | Resultado exigido |
| --- | --- |
| Localizar trabalho | Encontrar casos por empresa/período/tipo/situação, sem falsos totais nem pendência de associação. |
| Iniciar e corrigir | Abrir seleção em uma ação; original e dados; corrigir valor/descrição/identificação apenas onde pertinente. |
| Confirmar e avançar | 20 confirmações no máximo para 20 documentos aptos; um comando por confirmação, nenhum retorno obrigatório entre documentos. Medir separadamente os gestos de correção. |
| Adiar e retomar | Uma ação para adiar e avançar. Reabrir com mesmo ativo/ordem/filtros/posição; nenhuma confirmação falsa do adiado. |
| Selecionar e baixar | Seleção de revisados com alcance visível; artefatos reais conferidos contra a versão salva e exclusões. Apoio/genérico não produz OFX bancário. |
| Preparar incorporação | Somente após OFX-87/88; mostrar elegibilidade/prévia e exigir confirmação explícita. Sem efeito financeiro dos passos anteriores. |
| Concorrência/disponibilidade | Save lento/falho, conflito, timeout após commit, refresh, expiração e troca de empresa não perdem alterações nem avançam indevidamente. |

Métricas: cliques de comando (seleções e campos em separado), mudanças de rota/tela, substituições do documento ativo, aberturas/fechamentos de diálogo, retornos obrigatórios à lista entre documentos, retornos voluntários e perda de cada atributo de contexto. Não somar abertura de PDF, correção e exportação a “um clique por documento”. Não comparar um lote de um arquivo com a melhor jornada por cliente sem registrar essa diferença de escopo.

Metas de desenho, ainda não resultados: uma entrada na sequência; zero retornos obrigatórios entre os 20 documentos aptos; zero perda de empresa/período/filtros/ordem/posição ao voltar; confirmação não avança durante save/conflito; adiamento não fecha o workspace. Tempos e cliques não substituem a avaliação humana de legibilidade, esforço e confiança.

Capturas, eventos medidos, comandos de reprodução e limitações constam na [evidência desta rodada](pro-v2-sequential-work-evidence.md). Testes funcionais não aprovam a experiência; implantação, alteração de persistência/ingestão e rollout permanecem fora desta entrega.
