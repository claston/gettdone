# Trabalho sequencial — evidências da avaliação

01/12/2026. A [proposta de composição e escopo](pro-v2-sequential-work.md) acompanha esta evidência. O aplicativo avaliado é o PR #650, commit `d340ce62`. **Não há nova fila implementada nesta entrega; a experiência integrada de OFX-88/89 continua pendente.**

## O que foi realmente exercitado

| Ambiente | Dados e autoridade | O que a evidência permite concluir |
| --- | --- | --- |
| A, commit `79a7dbbf`, `/a` | 20 exemplos selecionados do seed original: 9 extratos, 8 comprovantes e 3 notas; Café Aurora 7, Estúdio Forma 7, Flora Botânica 6. Revisões reiniciadas para a rodada. | Sequência, correção, confirmação, pausa/retomada e seleção/exportação do protótipo funcionam. Salvamento apenas no navegador. |
| E.2, mesmo commit, `/e2` | 8 exemplos recebidos pela interface; 5 resultados bancários na sequência. | Correção de Flora, reload, download, confirmação com avanço e prévia/importação simuladas. Não comprova backend V2. |
| E1-A, commit `e01b96e5`, `/e1/a` | Dados próprios da referência. | As quatro consultas financeiras foram abertas diretamente; não houve reformulação financeira. |
| Aplicativo atual, `3194` → API `8094` → PostgreSQL local | 20 documentos sintéticos de três empresas: 8 extratos, 8 comprovantes e 4 documentos de apoio genéricos. Dois sem empresa associada e dois com valor extraído R$ 125,00 diante de R$ 100,00 no PDF. | Consulta e comandos reais do produto existente. Os três extratos canônicos iniciais já representam dados financeiros. Não é preparação independente V2. |

O cenário do aplicativo cria fontes/resultados sintéticos pelos repositórios existentes; não executa upload de nuvem, OCR ou extração real. Não há respostas API fabricadas/interceptadas no navegador. As adaptações do fixture completam os metadados de conta/bloco/período e saldos desconhecidos antes de criar o baseline; o método original de ingestão é restaurado antes de servir HTTP. A rotina de bootstrap verifica um OFX real antes de anunciar a API pronta. Nenhuma migration, política de ingestão ou método do produto foi alterado.

## Métricas observadas e método de contagem

Cliques abaixo são **acionamentos de comandos** registrados no percurso, não contagem de todas as teclas ou gestos físicos. Alterações de campo, reload e seleção são discriminados. Login, inicialização do fixture e deslocamentos do script para começar uma comparação são excluídos. Mudança do documento ativo não é chamada de retorno à lista nem confundida com mudança de rota.

| Percurso | Comandos medidos | Transições e contexto |
| --- | --- | --- |
| A: iniciar e confirmar 20 | 1 entrada + 20 confirmações = **21 cliques**, mais 4 alterações de campo (2 valores e 2 clientes) | **19 avanços de documento sem retorno intermediário obrigatório**. Um retorno automático ao terminar o último. Mesma rota e mesmo workspace de revisão. |
| A: pausa/retomada inserida no primeiro documento | **2 cliques adicionais**: Continuar depois e Começar conferência | Um retorno adicional à lista provocado pela ação de pausa. Reabriu o mesmo documento, pois ainda era a primeira pendência; não comprova retomada de um item arbitrário no meio da fila. |
| A: reload após corrigir o primeiro documento | 1 reload, fora dos cliques | Documento ativo e correção preservados no `localStorage`. Não mede sessão entre dispositivos. |
| A: selecionar 2 revisados e baixar | **5 cliques adicionais**: Conferidos, 2 seleções, Preparar exportação, Baixar arquivos | ZIP de exemplo com **16.479 bytes** recebido. Não é exportação de documentos reais do aplicativo. |
| A: rodada inteira | **28 cliques de comando**, 4 alterações de campo, 1 reload | 2 retornos à lista: pausa e fim. Nenhum retorno obrigatório entre as 20 confirmações. |
| E.2: rodada completa descrita abaixo | **15 cliques**, 1 alteração de campo/Tab, 1 reload e 2 Escape | Um avanço para o próximo resultado sem lista; um retorno à lista para reabrir Flora; fechamento posterior do recibo. Não é medição de 20 documentos E.2. |

A rodada E.2 executada abriu Flora, corrigiu R$ 2.465,28 para R$ 2.415,28, recarregou e conferiu a permanência da correção, baixou CSV de **4.094 bytes**, abriu prévia ainda pendente de revisão, retornou ao revisor e confirmou com avanço. Depois fechou a revisão para reabrir Flora, abriu a prévia habilitada, importou um extrato simulado e consultou seu documento. O [registro de eventos](pro-v2-sequential-work/evidence/e2-events.json) preserva esse desvio; as quatro trocas de consulta E1-A são outra comparação, fora desses 15 cliques.

Não foram medidos tempos como benchmark: memória/carga do ambiente local não representa uso de produção. Não foi medida ordenação/restauração de rolagem nos protótipos; ausência de medição não equivale a preservação. As metas de zero perda de contexto e de um comando para adiar/avançar estão na proposta e ainda precisam de implementação/aceite.

## Capturas dos protótipos

| Jornada | Capturas |
| --- | --- |
| A: fila com 20 e revisão em sequência | [Fila](pro-v2-sequential-work/evidence/a-20-queue.png) · [Original, diferença e sequência](pro-v2-sequential-work/evidence/a-sequential-review.png) · [Valor corrigido](pro-v2-sequential-work/evidence/a-corrected.png) |
| A: apoio e conclusão | [Conferência de apoio](pro-v2-sequential-work/evidence/a-support-review.png) · [Fim da sequência](pro-v2-sequential-work/evidence/a-sequence-completed.png) · [Exportação de selecionados](pro-v2-sequential-work/evidence/a-export-selection.png) |
| E.2: editar, salvar no navegador e avançar | [Antes](pro-v2-sequential-work/evidence/e2-review-before.png) · [Correção após reload](pro-v2-sequential-work/evidence/e2-correction-restored.png) · [Próximo resultado](pro-v2-sequential-work/evidence/e2-next-result.png) |
| E.2: confirmação financeira distinta | [Prévia antes de confirmar revisão](pro-v2-sequential-work/evidence/e2-preview-before-confirmation.png) · [Prévia pronta](pro-v2-sequential-work/evidence/e2-preview-ready.png) · [Recibo simulado](pro-v2-sequential-work/evidence/e2-simulated-receipt.png) · [Documento](pro-v2-sequential-work/evidence/e2-document-return.png) |
| E1-A: fronteira financeira preservada | [Movimentações](pro-v2-sequential-work/evidence/e1a-movements.png) · [Contas](pro-v2-sequential-work/evidence/e1a-accounts.png) · [Extratos importados](pro-v2-sequential-work/evidence/e1a-coverage.png) · [Resumo mensal](pro-v2-sequential-work/evidence/e1a-summary.png) |

[Fixture A](pro-v2-sequential-work/evidence/a-fixture.json) · [Eventos A](pro-v2-sequential-work/evidence/a-events.json). A inicialização da base usa JavaScript; todas as correções, confirmações, pausas e exportações registradas são acionadas pela interface. Nenhum componente do laboratório foi alterado.

## Aplicativo: fluxo atual e capacidade por cliente

O [registro do aplicativo](pro-v2-sequential-work/evidence/current-events.json) confirma o percurso **sem interceptação de API**: consultar → abrir original → revisar → corrigir descrição → aguardar save → confirmar → baixar OFX → voltar. São **6 cliques de comando e 2 alterações de campo** (busca e descrição), com duas mudanças de rota após a abertura da conferência. Um clique de original e um de download são opcionais para a navegação e estão incluídos nesses seis.

O lote desse documento contém apenas um arquivo: “Confirmar e próximo” confirmou, mas permaneceu nele. A volta à listagem ocorreu uma vez; para continuar pelo mesmo ponto de entrada em Documentos é necessário escolher outro arquivo. A busca `1081` voltou vazia. Não foram medidos ordenação e scroll nessa rodada, portanto não são apresentados como preservados nem perdidos. Não extrapolamos esses números para uma revisão completa dos 20 documentos.

Também foi aberto diretamente o workspace existente do Café Aurora. Ele reuniu **8 documentos de diferentes lotes: 4 extratos, 3 comprovantes e 1 apoio genérico**. “Próxima pendente” abriu outro arquivo com **1 clique e zero retornos à lista**. Essa evidência corrige a hipótese de que o revisor inteiro só funcionaria com arquivos individuais. A lacuna é disponibilizar e compor essa continuidade para uma seleção entre empresas, com contexto de trabalho preservado. A confirmação de todos os oito, adiamento persistido e exportação desse conjunto misto não foram executados.

Foram verificados: 20 linhas na consulta geral; filtro sem empresa com 2 arquivos; original PDF válido de comprovante e apoio; conferência do comprovante com informação R$ 125,00 e **zero campos editáveis nesse painel**. O aplicativo não oferece ali a mesma edição da grade bancária.

O save respondeu **HTTP 200**, autoridade `postgres_v1`, versão **2**; a confirmação respondeu **HTTP 200**; o OFX recebido tinha **19.217 bytes**. A consulta SQL posterior constatou a descrição alterada na autoridade financeira e os mesmos valores das 61 linhas. Isso é comportamento do fluxo atual sobre dados já financeiros, **não** comprovação da independência exigida pela OFX-87. Nenhum novo consentimento/incorporação V2 foi simulado no aplicativo.

| Jornada real | Capturas |
| --- | --- |
| 20 documentos e identificação | [Consulta geral](pro-v2-sequential-work/evidence/current-20-documents.png) · [Dois sem empresa](pro-v2-sequential-work/evidence/current-unidentified.png) |
| Arquivo → revisão → confirmação/download → retorno | [Conferência](pro-v2-sequential-work/evidence/current-conference.png) · [Revisor do lote individual](pro-v2-sequential-work/evidence/current-single-batch-review.png) · [Salvo e revisado](pro-v2-sequential-work/evidence/current-saved-and-reviewed.png) · [Busca perdida no retorno](pro-v2-sequential-work/evidence/current-return-search-lost.png) |
| Tipos de apoio | [Original do comprovante](pro-v2-sequential-work/evidence/current-receipt-original.png) · [Painel informativo](pro-v2-sequential-work/evidence/current-receipt-review.png) · [Original de apoio genérico](pro-v2-sequential-work/evidence/current-support-original.png) |
| Continuidade já existente por cliente | [Oito documentos](pro-v2-sequential-work/evidence/current-client-sequence.png) · [Após avançar, no celular](pro-v2-sequential-work/evidence/current-client-mobile.png) |

Revisão de mensagens para OFX-88/89: contextualizar a autoridade de edição e substituir a etapa ambígua “Revisar importação”; retirar rótulos bancários de documentos genéricos (“Instituição não identificada”, “0 lanç.”); tornar o alcance de “Exportar extratos” coerente com a seleção mista; verificar a repetição de avisos de bloco na grade após editar uma descrição, sem promover um aviso documental a erro comprovado de cada campo. São achados do fluxo existente, sem mudança de copy nesta entrega. Preservar alertas financeiros relevantes e as regras compartilhadas Free/PRO.

## Validação desta entrega

| Verificação | Resultado |
| --- | --- |
| PRO, a partir de `pro/`, `vitest run --maxWorkers=1` | **559 passed, 88 arquivos**, 216,95 s. A execução inicial a partir da raiz foi descartada por caminhos relativos incorretos; nenhum teste do produto foi alterado. |
| Backend, `scripts/test-backend.ps1 --report-dir tmp/pro-v2-sequential/tests` | **5941 passed, 6 skipped, 2 xfailed, 3 warnings**, 1934,22 s de pytest, exit 0. Runner escolheu 1 processo por memória; oito DSNs locais configurados. |
| Limites do backend | Cinco skips de browser legado dependem de URLs/flags próprias; um OCR depende de Tesseract ausente. Dois xfails conhecidos de PDFs sintéticos: datas ISO e escolha de coluna crédito/débito. Não contados como aprovação. |
| Lint | Ruff dos scripts, ESLint configurado do PRO (0 erros; 3 avisos anteriores em `privacy-consent.js`), lints de texto/navegação aprovados. UTF-8/mojibake verificado também nos novos documentos/scripts/JSON. |
| Evidência | A: 20 confirmações, quatro correções e ZIP; E.2: correção/reload/CSV/prévia/confirmação/retorno; E1-A: quatro consultas; aplicativo: HTTP/PostgreSQL, save/revisão/OFX e consulta de tipos diferentes. |
| API/compatibilidade | Nenhuma rota ou contrato do aplicativo mudou; mínimo `/analyze`/`report` para mudanças de API não se aplica. Motor, Free, migrações, ingestão e produção inalterados. |

JUnit local: `tmp/pro-v2-sequential/tests/20261201T111925Z-35414cc9/junit.xml`. O runner removeu seu diretório exato `C:\Users\erica\AppData\Local\Temp\gettdone-pytest-run-fklh2id1`; ausência verificada. O PR-base #650 estava aberto com todos os oito checks remotos aprovados nesta consulta; isso não aprova a nova experiência proposta.

Após as capturas, os servidores desta rodada (3194, 8094, 5191 e 5192) foram encerrados. O schema da execução final foi removido pelo encerramento normal; três schemas de tentativas anteriores foram removidos após conferir que todos os seus IDs pertenciam aos resultados sintéticos desta tarefa. Os previews anteriores foram preservados.

## Reprodução

Pré-requisitos: venv do projeto com Playwright/Chromium; Node 24 instalado; dependências PRO e do laboratório já disponíveis. `ux-lab/` do usuário permanece intocado. Usar checkouts isolados dos dois commits indicados, como os existentes em `tmp/pro-v2-refinement/references/e2/ux-lab/experiment-01` e `.../e1/ux-lab/experiment-01`.

1. Servir o checkout E.2 com Vite em `127.0.0.1:5192` (A e E.2 estão no mesmo checkout) e E1-A em `127.0.0.1:5191`.
2. Na raiz do repositório, executar `backend/venv/Scripts/python.exe docs/pro-v2-sequential-work/reference_journey.py` e `backend/venv/Scripts/python.exe docs/pro-v2-sequential-work/integrated_journey.py`. Cada execução usa navegador novo e gera capturas/eventos.
3. Para o aplicativo, usar PostgreSQL descartável em `postgresql://ofxv2@127.0.0.1:55439/ofx69_test`, o mesmo serviço local dos previews anteriores. O helper recusa banco não local/nome diferente e cria um schema aleatório.
4. Executar `backend/venv/Scripts/python.exe docs/pro-v2-sequential-work/current_runtime.py`. Aguardar a mensagem `Assessment API` em 8094. O manifest fica em `tmp/pro-v2-sequential/runtime/manifest.json`; usar suas credenciais sintéticas, nunca dados de cliente.
5. Servir o build do aplicativo com preview V2 habilitado, `NEXT_PUBLIC_API_URL=/` e proxy para `http://127.0.0.1:8094`, em `127.0.0.1:3194`. Nesta rodada foi copiado o build já validado do PR #650, alterando **apenas o destino de proxy da cópia** em `.next/routes-manifest.json`; o preview anterior 3190 permaneceu intacto. O build isolado está em `tmp/pro-v2-sequential/web`.
6. Executar `backend/venv/Scripts/python.exe docs/pro-v2-sequential-work/current_journey.py` uma vez sobre o fixture novo. A jornada escreve somente nesses dados descartáveis e comprova o efeito financeiro atual. Não reutilizar esse cenário como demonstração da preparação V2.
7. Encerrar a API criando `tmp/pro-v2-sequential/runtime/stop`; aguardar a saída normal, que remove o schema no `finally`. Encerrar somente os processos de frontend/referências iniciados para essa avaliação. Capturas/JSON permanecem no repositório; arquivos e resultados sintéticos ficam em `tmp` ignorado pelo Git.

No Windows, executar Chromium e pytest fora do sandbox de filesystem conforme as regras do ambiente; pytest usa o runner do projeto. Os scripts não publicam sites, não enviam arquivos para serviços externos e não fazem rollout.

## Limites de aceite

Os 20 documentos existem no aplicativo e as interações possíveis são comparadas com os protótipos. Isso **não** entrega confirmação/adiamento/retomada numa única seleção transversal, nem edição de todos os tipos, nem download transversal completo, nem incorporação explícita V2. Esses critérios continuam na OFX-88/89 e no aceite integrado OFX-93.

A autorização arquitetural da OFX-87 permanece pendente. Revisar a proposta permite aprovar um recorte concreto de apresentação separadamente; testes aprovados, capturas e navegação dos protótipos não constituem aprovação da experiência.
