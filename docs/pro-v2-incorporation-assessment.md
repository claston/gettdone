# OFX-87 — Preparação canônica e incorporação explícita

01/12/2026. Proposta técnica para aprovação, baseada em `dbdabb07` e no feedback posterior ao PR #649. **Não implementa ingestão, migração, nova autoridade ou rollout.** A listagem de Documentos foi aceita como base; a experiência integrada permanece sem aceite. Esta avaliação substitui a alternativa ainda preliminar de [pro-v2-foundation.md](pro-v2-foundation.md).

## Decisão proposta

Adotar **preparação tecnicamente canônica na mesma infraestrutura e nos mesmos agregados da Arquitetura B**, com ciclo persistido separado da aceitação financeira. O comando de confirmação aceita uma versão e seu conjunto exato de movimentos; não reconverte, não cobra nova conversão e não copia linhas para outro livro financeiro editável. Consultas financeiras só incluem membros explicitamente aceitos ou preservados do fluxo anterior.

Preparação, revisão documental, incorporação e conciliação são operações distintas. Uma preparação pode existir sem empresa/conta; para incorporar cada bloco bancário deve ter destino inequívoco, moeda, datas e valores legíveis. Um documento de apoio não gera movimento bancário. A confirmação não promete cobertura completa nem conciliação.

| Alternativa | Integridade e custo | Decisão |
| --- | --- | --- |
| Resultado legado editável até a confirmação; promoção SQL depois | Já tem precondição de versão e recibos no `ReviewCommandService` (OFX-68). Reutiliza recuperação tardia, mas exige ampliar/demonstrar as garantias de identidade SQL, concorrência entre processos e histórico imutável por movimento antes da promoção; importar snapshot não reconstrói retrospectivamente toda essa trilha. Mantém dois protocolos de persistência na jornada. | Rejeitada para novos documentos V2. Manter somente adaptador de compatibilidade de documentos existentes. |
| Preparação canônica + aceitação explícita | Reutiliza IDs, versões, baseline imutável, operações idempotentes, barreira de escrita antiga e artefatos. Exige auditoria de todas as consultas e compatibilidade dos processos antigos antes de ativar. | Recomendada. |
| Copiar preparação para um novo livro financeiro editável | Duplica identidade/autoridade e exige sincronizar correções, vínculos, retenção e conflitos. | Rejeitada. |

O nome físico `bank_movements` não é prova de incorporação. A presença em SQL passa a indicar dados estruturados; a participação financeira exige uma relação de aceitação. A identidade da linha permanece a mesma na transição. Não criar dois editores concorrentes sobre original e cópia.

O baseline canônico é a leitura normalizada preservada, não o texto bruto do PDF. O original e suas referências continuam sendo a evidência; linhas inseridas manualmente mantêm essa proveniência, sem fingir extração. A preparação reutiliza o serviço único de comandos da OFX-68 e as garantias transacionais da OFX-69/70, sem substituir o conversor Free.

## Evidência no código e alcance obrigatório

| Caminho atual | Evidência e mudança necessária após aprovação |
| --- | --- |
| Conclusão | `PostgresConversionBatchRepository._transition` chama `CanonicalCompletion.__call__`, que identifica, cerca a edição antiga, pode reutilizar análise de bytes iguais e chama `ingest`. Para V2, concluir somente prepara; reutilizar conteúdo não reutiliza consentimento de outro destino. |
| Worker/retomada | `CanonicalCompletion.resume`, executor e worker Lambda voltam à conclusão. Persistir a intenção de preparação no servidor antes de enfileirar; retries não podem converter intenção em aceitação. |
| Identificação/refresh | `ReceivedStatements.confirm/sync` → `_recover_movements` → `CanonicalReceiptRecovery.recover/import_legacy`. Recuperar a autoridade técnica não é aceitar financeiramente. `document_preparation` identifica sem `ingest` direto, mas pode habilitar recuperação posterior. |
| Coordenador | `CanonicalIngestionService.ingest` aplica fence e persistência; definição encontrada sem outro uso de runtime. Deve compartilhar a mesma política, inclusive se passar a ser usado. |
| Revisão/exportação | `CanonicalProService.edit` → `PostgresMovementRepository.apply`: versão, hash, ator, operação e histórico já existem. `confirm` nesse repositório não deve ser confundido com novo comando de incorporação. O revisor atual pode editar a autoridade financeira. |
| Consulta financeira | `FinancialCenterService.month` usa snapshot por requisição, mas aceita análises por flags, contexto e TTL; não possui consentimento de incorporação. Mês padrão, contagens de fontes, totais, paginação e relatórios precisam do mesmo predicado de aceitação. |
| Documental/fiscal | `document_conference.py`, `document_evidence.py`, `pro_fiscal_service.py` e `workspace_revision.py` leem SQL canônico. Vínculo documental/fiscal só pode apontar para membro financeiro aceito; documento/preparação continuam consultáveis separadamente. |
| Retenção | `_source/_analysis/_unexpired/purge_expired` usam prazos da análise/job/lote. `canonical_analyses.job_id` tem FK com `ON DELETE CASCADE`; movimentos, revisões, operações e artefatos também encadeiam cascatas. `PaidDocumentCleanup` depende de não existir análise canônica. Alterar só uma query ou flag seria insuficiente. |
| Plano/carência | `document_retention.py`: plano pago vigente e 30 dias após término. `CanonicalProService.assert_entitled(read_only=True)` admite retenção; `FinancialCenterService.month` exige plano ativo. Não tratar a carência financeira como já implementada. |

Fontes locais: [completion/serviço](../backend/app/application/canonical_pro.py), [recuperação](../backend/app/application/canonical_receipt_recovery.py), [repositório](../backend/app/adapters/conversion/canonical_movements.py), [DDL original](../backend/app/application/canonical_movement_schema_v1.py), [retenção](../backend/app/application/document_retention_schema.py), [consulta](../backend/app/application/financial_center.py). As migrations congeladas não devem ser editadas; mudanças futuras exigem revisões aditivas.

## Modelo persistente a implementar

Nomes abaixo são contratos propostos, não tabelas já existentes.

| Entidade | Conteúdo e autoridade |
| --- | --- |
| Documento/job existente | Original privado, proprietário, checksum, formato, proveniência, prazo e tombstone de exclusão. Resultado de leitura imutável por tentativa; sem armazenamento duplicado do original. |
| `canonical_analysis_lifecycle` | Chave `analysis_id`/organização; intenção `legacy` ou `explicit`; estado `prepared`, `accepted`, `legacy_accepted` ou `candidate`; versão de ciclo; referência ao antecedente; versão revisada; prazos por domínio. Ausência de empresa é válida na preparação. Intenção nasce no servidor e não é alterável pelo cliente. |
| Análise/movimentos/revisões existentes | Baseline, correções, `version`, UUID, proveniência de bloco/página e trilha da Arquitetura B. Preparação e financeiro compartilham esta autoridade; comandos exigem contexto de ciclo. |
| `financial_acceptance_operations` | Organização + `operation_id` únicos, ator real, hash do pedido, prévia, destino, instante, versões, contagens efetivas, exclusões e motivos. Recibo imutável; repetição autorizada devolve a mesma resposta. Não inventar ator para legado. |
| `financial_acceptance_members` | Mapeia movimento aceito e fonte/bloco à operação, versão aceita e identidade comprovada. Unicidade do membro por organização; vínculo com o mesmo UUID existente. Não contém uma segunda linha editável. Linhas excluídas permanecem preparação documentada. |
| Prévia persistida | Token opaco vinculado a organização/ator, versões, escopo, conjunto completo, conflitos, política e validade. Hash calculado no servidor, nunca confiar em contagens/hash fornecidos pelo browser. TTL operacional curto proposto: 15 minutos, sempre limitado pela disponibilidade; expirar exige nova prévia. |

Uma confirmação pode aceitar vários blocos com destinos diferentes, explicitamente apresentados. A transação é atômica para o conjunto confirmado; exclusões intencionais fazem parte da prévia. Nada é silenciosamente descartado. A versão aceita é uma referência histórica; futuras edições financeiras aumentam a versão atual sem reescrever o recibo.

O agregado atual tem uma empresa e uma moeda por análise. A implementação deve particionar a preparação por empresa/moeda quando houver evidência de vários destinos, preservando blocos/contas e referências ao mesmo original. A representação proposta usa jobs técnicos filhos da leitura, com linhagem para o job raiz, sem novo upload, reconversão ou cobrança de cota por partição. Cada filho mantém a unicidade análise/job e o mesmo repositório de comandos; original continua pertencendo à raiz. A autorização resolve raiz e filho no mesmo proprietário, e o expurgo considera todos os dependentes. Não usar esse recurso para adivinhar destino desconhecido. É expansão aditiva do contrato de job/proveniência a ser implementada e testada na OFX-87, não um mecanismo já existente.

Após aceitação, proibir comandos de preparação sobre esse agregado. Correções posteriores de extração exigem candidato com outro `analysis_id`/job de tentativa e linhagem. Enquanto o modelo atual permitir só uma análise por job, usar uma nova tentativa explícita; não remover a unicidade nem reapontar `result_analysis_id` do incorporado. Reprocessamento respeita cotas vigentes; confirmar uma preparação existente não consome cota de conversão. A aplicação automática de diferenças fica fora da primeira entrega e bloqueada.

## Estados e autoridades

```mermaid
stateDiagram-v2
    [*] --> Preparado: leitura concluída
    Preparado --> Preparado: organizar / corrigir / revisar / baixar
    Preparado --> Incorporado: confirmar prévia válida
    Incorporado --> Incorporado: comando financeiro explícito + CAS
    Incorporado --> Candidato: solicitar reprocessamento separado
    Candidato --> Candidato: revisar / baixar / comparar
```

A seta para candidato cria outra preparação; o incorporado permanece intacto. Registro `legacy_accepted` preserva origem no fluxo anterior sem afirmar confirmação humana. Identificação posterior de um legado ainda não adotado produz preparação, não novo `legacy_accepted`. O corte de compatibilidade deve ser um inventário durável, não uma regra baseada apenas na idade do arquivo.

Correção de empresa/conta antes da aceitação usa comando de preparação versionado. Depois, exige comando financeiro específico com prévia de impactos em vínculos, transferências, cobertura, saldos e classificações. Proibir transferência entre proprietários. Inicialmente bloquear reassociação de incorporados até esse comando existir; preservar consulta e exportação. Não liberar o CRUD de contexto como atalho.

## Prévia, confirmação e concorrência

Contratos propostos: `POST /api/pro/financial-incorporations/preview`, `POST /api/pro/financial-incorporations/confirm` e consulta autenticada do recibo por operação. O endpoint de revisão permanece e recebe contexto explícito `preparation` ou `financial`; o backend confere esse contexto contra o ciclo, independentemente da tela.

Prévia contém documentos, blocos, empresa/contas, período conhecido/desconhecido, moedas, quantidades e saldos sustentados pela origem; novos, comprovadamente existentes, suspeitas, sobreposições, divergências e exclusões motivadas. Separar saldo informado de calculado. Campo ausente é `null` com motivo, não zero. Só o conjunto legível/determinável pode ser aceito; ambiguidades que alterem valor/data/sinal/destino bloqueiam o bloco afetado e precisam ficar explícitas no conjunto confirmado.

Confirmação, em uma transação PostgreSQL:

1. Revalidar usuário ativo, proprietário, plano com escrita, fontes ainda acessíveis e destino; nenhum efeito Free.
2. Adquirir locks em ordem global definida: organização (mesma coordenação fiscal), contas ordenadas, análises ordenadas, membros/vínculos. Adaptar todos os comandos participantes à mesma ordem. Reutilizar barreira de adoção para legado sem invertê-la em relação a locks já existentes; teste de deadlock obrigatório antes da ativação.
3. Consultar recibo por organização/operação. Mesmo ator e hash retorna recibo após reautorizar leitura; chave repetida com outro payload/ator gera conflito. Timeout após commit não gera nova aceitação.
4. Recalcular sob lock as versões da preparação, revisão, contexto, política de retenção e revisão financeira das contas de destino. Outra incorporação, edição, exclusão ou mudança de disponibilidade que altere conflitos invalida a prévia. Só hash da preparação não protege contra incorporação concorrente de outro documento.
5. Verificar evidência de identidade/duplicidade em todo o conjunto de destino. Inserir membros, transição de ciclo, recibo e evento de auditoria atomicamente; incrementar revisão do recorte. Restrições únicas são a última barreira contra duplicação.
6. Commit antes de publicar artefatos; exportadores versionados reconstroem artefatos recuperáveis sem reconverter. Falha de objeto/timeout não desfaz silenciosamente consentimento nem gera segundo livro.

Conflitos retornam 409 com motivo e próximo passo (atualizar prévia/revisar destino). Não revelar existência de dados de outro proprietário; usar autorização opaca 404. Não persistir transação SQL aberta durante interação do usuário.

## Identidade, sobreposição e repetição

| Situação | Política |
| --- | --- |
| Mesmo checksum | Identifica arquivo igual, não autorização nem igualdade do destino; mesma fonte/versão já aceita retorna comprovante existente. |
| Mesma identidade bancária estável | Reusar membro comprovado somente com escopo de conta, origem e verificação de colisões; registrar referência e quantidade já existente. FITID isolado sem contexto não basta. |
| Períodos sobrepostos sem correspondência inequívoca | Bloquear a incorporação ambígua; manter conversão, revisão, original e download. Não pedir fracionamento manual por mês como solução definitiva. |
| Mesmo dia/valor/descrição | Suspeita, nunca deduplicação automática. Preservar ocorrências legítimas distintas. |
| Transferência/estorno | Preservar ambas as linhas e sinais; relação comprovada não elimina linha nem equivale a conciliação. |
| Blocos/paginação reiniciada | Guardar bloco e página originais, tentar reconciliação por bloco e continuidade da mesma conta; lacuna/continuidade desconhecida permanece aviso. |

Na primeira entrega, sobreposição cuja resolução exigiria comparação/aplicação de diferenças fica bloqueada para aceitação. Um saldo que não reconcilia não deve virar saldo validado; qualquer possibilidade de aceitar um conjunto ainda incompleto deve mostrar o aviso e as exclusões na confirmação e no recibo.

## Retenção, exclusão e compatibilidade

Proposta para aprovação: **aplicar ao financeiro e à sua evidência o horizonte pago vigente + 30 dias de carência já usado nos documentos**, com relógios por domínio, sem ampliar planos/cotas nem criar guarda permanente. Leitura/exportação durante carência; escrita e novas confirmações bloqueadas. Expirar resultado temporário não expira automaticamente financeiro aceito. Renovação só preserva dados ainda retidos, nunca ressuscita tombstones.

Prazos distintos: original; resultado/artefato temporário; preparação; financeiro/recibo/revisões; evidência mínima de proveniência. A evidência mínima guarda IDs/hash/bloco/página e contexto, não outra cópia do arquivo. Downloads de original exigem disponibilidade própria, mesmo quando a linha financeira continua acessível. Ausência do original deve ser visível.

Exclusão de documento remove o acesso ao original e sua preparação não aceita conforme política; não apaga membros financeiros. Exclusão financeira é comando separado, auditado e versionado; avaliar vínculos/classificações, invalidar consultas e impedir reimportação acidental por retry. Expurgo físico no fim da retenção elimina também histórico/recibos sob a política aprovada; não manter um recibo com dados pessoais indefinidamente. Prazos legais/comerciais diferentes exigem decisão de produto, não inferência técnica.

Durante retenção financeira, preservar job/lote como tombstones de proveniência. Nova guarda no banco deve impedir DELETE de job/lote que acionaria cascata sobre membro financeiro retido. Não executar remoção/renomeação de tabelas. Refatorar a autorização financeira para depender do seu domínio e não de `j.result_analysis_id`/menor TTL; autorização de original continua separada. Substituir, em migration posterior segura, triggers que hoje propagam indiscriminadamente prazos do job à análise. Não simplesmente retirar a proteção de baseline/escopo.

### Rollout futuro em fases — não executado

1. Migration aditiva cria ciclo, prévias, membros, recibos e índices; antigas APIs continuam operando só dados legados. Novos documentos explícitos ainda desabilitados. Validar upgrade em cópia descartável e o executável anterior contra schema expandido.
2. Inventariar todas as análises canônicas anteriores, inclusive suspensas, e fazer backfill idempotente de `legacy_accepted`, preservando UUID, correções, vínculos e as restrições de disponibilidade existentes. O backfill não reabilita fontes suspensas/expiradas. Gravar origem `legacy_auto`, sem ator de confirmação. Retomar por chave/checkpoint; comparar contagens e hashes antes/depois.
3. Atualizar APIs, workers, leitores fiscais/documentais, exportadores e TODOS os cleaners. Guarda de capacidade persistida impede ativar intenção explícita enquanto houver consumidor antigo. Drenar filas e execuções antigas, verificar versão/capacidade e testar eventos atrasados. Feature flag de UI sozinha não é barreira. Não deixar preparado visível para SQL antigo sem filtro de aceitação.
4. Só depois, habilitar coorte isolada. Preparações nascem sem flags de exposição financeira antiga; consulta de preparação passa por autorização própria de ciclo. Isso é defesa adicional, não substitui atualizar os leitores. Rollback de UI não altera ciclo. Em falha, desabilitar criação/confirmação, manter leitura e exportação no binário compatível, preservar recibos e preparação; **não** voltar workers/leitores/cleaners antigos enquanto existirem dados explícitos. A versão mínima de rollback é a versão de compatibilidade da fase 3.
5. Monitorar quantidade preparada que aparece no financeiro (=0), aceitações sem recibo (=0), conflito CAS, repetição idempotente, tempos/locks, fontes sem acesso, backlog de expurgo e invariantes de UUID/contagem/valor. Sem log de conteúdo financeiro. Rollout produtivo exige autorização separada.

Antes de ativar: medir índices/locks com volume representativo, construir índices sem bloqueio prolongado quando necessário, planejar migrations com timeout/retry e verificar tamanho dos artefatos. Não alegar tempo de downtime sem ensaio. Downgrade destrutivo fica proibido após aceitação; rollback de código compatível é o caminho seguro.

## Conferência: composição independente e limite real

E.2 `integrated/Review.tsx` e `IntegratedApp.tsx` separam o diálogo documental, o revisor lado a lado, a prévia e a confirmação. A interface atual `DocumentConference` é uma consulta por **movimentação já financeira** e confirma **relações de apoio**. Não é o revisor E.2 e não deve ocupar a entrada principal da conferência documental.

| Componente | Decisão nesta execução |
| --- | --- |
| `SimplePdfViewer`, autorização/download de originais | Reutilização integral, original ao lado da identificação no desktop; alternância Dados/Original no mobile. |
| `DocumentDialog`, `DocumentRow`, `ConversionOrganization`, `OfficeDocumentControls` | Nova composição de conferência por arquivo; detalhes abertos no contexto do documento, uma única visualização do original, retorno à tabela montada. Sem novo motor ou comando de revisão. |
| `DocumentConference` / comparação de apoio | Preservado em Outras consultas → Relações documentais e na ação contextual do apoio. Removido da ação principal chamada Conferência; nenhuma associação obrigatória. |
| `WorkspaceScreen`, controlador, grade, autosave, CAS, conflitos, histórico e exportadores | Reutilizar em OFX-88 com nova composição E.2, contexto de edição informado pelo servidor e retorno persistido. Não apresentar agora revisão como preparação independente: a autoridade atual pode ser financeira. |
| Prévia/confirmar incorporação | Ausentes; OFX-87/88. Nenhum botão simulado nesta entrega. |

O recorte entregue é **consulta e composição documental**, não a conclusão do revisor integrado. A busca e a posição permanecem ao abrir/fechar a conferência na mesma página. A navegação para a rota de revisão mantém `return_to`, mas ainda não garante persistência da busca local/rolagem após desmontagem: requisito de OFX-88/89. Não contar essa diferença como concluída.

## Lacunas funcionais e sequência proposta

| Jornada | Estado após este recorte | Próximo trabalho |
| --- | --- | --- |
| Carteira/empresa → Movimentações → origem | Implementada na primeira fatia, com testes; não equivale a aceite integrado | Preservar OFX-86 |
| Documentos: tabela/busca/filtros/original | Base aceita; conferência contextual agora recomposta | OFX-89: integrar estados e navegação de preparação/incorporação |
| Conferência documental | Consulta independente; relações opcionais preservadas | Aceite de UX do recorte; revisão integrada ainda parcial |
| Conversão/revisão/download | Motores e serviços existentes; experiência E.2 e independência financeira incompletas | OFX-87 antes de OFX-88 |
| Incorporação explícita/recibo/candidato | Ausentes | OFX-87: implementar contrato aprovado, depois OFX-88/89 |
| Movimentações: múltiplas contas, mês, totais, origem | Parcial; servidor suporta recorte mensal e contas | OFX-90: intervalo, busca descrição/valor/data/contraparte, filtros combinados, ordenação, agrupamentos, colunas, seleção, exportação integral/seleção, detalhes e retorno |
| Contas bancárias | Listagem básica; saldos/cobertura ausentes | OFX-91: inicial, entradas/saídas, calculado/informado, datas, moeda, divergências e drilldown |
| Extratos importados | Ausente; Documentos não substitui essa consulta | OFX-91: matriz conta × tempo, completo/parcial/desconhecido, extratos aceitos, período, quantidade, saldo informado, original e movimentos |
| Resumo mensal | Ausente | OFX-92: tabela multimestre, saldos, entradas/saídas, transferências comprovadas, variação, composição e exportação; sem gráficos |

Contratos de consulta a ampliar: um predicado compartilhado de organização/empresa/contas/datas/pesquisa/estado + versão do recorte para página, totais, agrupamento, seleção e exportação. Cursor deve vincular hash do filtro/ordem e versão; mudança de dados invalida a continuidade com próximo passo claro. Não manter snapshot SQL entre requests; exigir mesma revisão financeira ou reconstruir uma consulta versionada. Seleção por IDs/versionados ou seleção de todo o recorte com exclusões explícitas; revalidar autorização e disponibilidade na exportação. Resultados de outra empresa nunca reutilizados em cache. Contraparte/categoria somente com evidência; valores decimais exatos, proteção contra fórmulas e moedas separadas.

Cobertura/saldos derivam de blocos de extrato aceitos com limites e saldos declarados, não apenas menor/maior data de movimentos. Completo exige evidência de cobertura/continuidade; ausência de movimentos não prova ausência de atividade. Saldo de datas diferentes não é consolidável. Resumo usa o mesmo predicado de suas composições; transferência interna depende das contas selecionadas e de vínculo comprovado. Não produzir receita/despesa/lucro a partir de sinais bancários.

Trabalho independente possível antes da mudança de autoridade: esta composição documental; inventário de campos/proveniência; especificação e testes de contratos de consulta; infraestrutura de preservação de contexto e composição do revisor. Após aprovação: (1) compatibilidade/ciclo/retenção e confirmação OFX-87; (2) conversor e revisão OFX-88 + integração documental OFX-89; (3) consultas OFX-90 e cobertura OFX-91 sobre contrato comum estabilizado, sem dependência artificial da conclusão de toda UI; (4) resumo OFX-92 sobre cobertura/consulta; (5) aceite integrado OFX-93. Sem nova rodada de Product Design.

## Prova exigida para implementar a arquitetura

Estes são **critérios futuros**, não testes já aprovados da proposta: PostgreSQL e HTTP reais, dois processos, origens privadas, dados sintéticos de várias empresas/contas/meses. Cobrir PDF/OFX/CSV/XLSX → preparar → corrigir/salvar → baixar sem financeiro; confirmação da versão revisada; operação repetida e concorrente; timeout após commit; revisão/prévia/destino obsoletos; bytes repetidos, repetição legítima, sobreposição parcial e bloco ambíguo; reprocessamento sem sobrescrita; classificação/vínculos preservados; edição financeira com CAS; exclusão/expiração independente; carência/renovação; legado sem consentimento inventado; worker/refresh/retry; isolamento; consistência página/totais/agrupamentos/exportações; transferência, estorno e duplicidade; Free e cotas.

As jornadas de escrita de OFX-88/89 só podem ser dadas como concluídas em ambiente que realmente permita upload, revisão, salvamento e confirmação com SQL/HTTP reais. A prévia local anterior bloqueia escritas e não serve como prova dessas jornadas. Capturas e testes desta execução estão em [evidências](pro-v2-assessment-evidence.md); testes funcionais não constituem aprovação de UX.

## Aprovação solicitada

Aprovar ou ajustar: preparação canônica + membros de aceitação; recibo/versionamento e bloqueio de sobreposição ambígua; candidatos separados e reassociação financeira inicialmente bloqueada; horizonte pago + 30 dias por domínio sem expurgo por TTL temporário; compatibilidade em fases com rollback mínimo seguro. Essas decisões tornam a solução implementável, mas **nenhuma autoridade/ingestão será alterada antes da aprovação**. A aprovação arquitetural não concede rollout nem declara OFX-89/90 concluídas.
