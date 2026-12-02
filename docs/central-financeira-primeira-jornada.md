# Central Financeira — primeira jornada

A Central tem composição própria em `/central`, no frontend Next existente. A jornada é empresa → movimentações → importação → conferência → confirmação → movimentações e origem. A confirmação financeira usa os mesmos registros editados, com identificação, versão e recibo persistidos no PostgreSQL.

Esta entrega permite avaliação local com novos arquivos. Não autoriza ativação em produção. Os princípios permanentes do PR #657 estão na base desta branch.

## Avaliar agora

- Frontend: <http://127.0.0.1:3197/central>
- API: <http://127.0.0.1:8097/docs>
- Conta exclusivamente sintética: `preview@example.test`
- Senha exclusivamente local: `Preview-v2-local-2026!`

1. Entre na Central e adicione uma empresa de avaliação, ou abra uma das empresas sintéticas.
2. Selecione **Importar extratos** e envie até 12 arquivos PDF, CSV, XLSX ou OFX. Cada operação trabalha com uma empresa e pode conter vários meses.
3. Acompanhe o processamento por arquivo. Arquivos com falha permanecem identificados e podem ser reprocessados ou desmarcados explicitamente.
4. Em **Identificação do destino**, selecione ou cadastre a conta. Para corrigir a empresa, altere **Empresa desta importação** e salve o destino de cada extrato. Isso invalida a conferência anterior.
5. Confira o original ao lado da grade. Altere, por exemplo, a descrição e o crédito de um lançamento. Aguarde **Alterações salvas** e conclua a conferência de cada documento.
6. Selecione **Conferir e confirmar importação**. Veja os arquivos, contas, versões, valores, lançamentos e eventuais exclusões. Só **Confirmar incorporação** inclui os movimentos na consulta financeira.
7. A Central retorna às movimentações no último mês importado. Alterne o mês para consultar os demais períodos, abra o comprovante e consulte a origem pela linha correspondente.
8. Atualize a página para verificar a persistência. Repetir uma confirmação com o mesmo identificador retorna o mesmo recibo.

Os arquivos de exemplo e as capturas produzidos pela validação estão em `tmp/central-preview/evidence-*/`. Use uma nova empresa/conta ao repetir os exemplos, pois períodos sobrepostos na mesma conta são bloqueados. O CSV de outubro tem entrada de R$ 125,50 e saída de R$ 25,25; o teste corrige a entrada para R$ 130,75. O PDF de janeiro/fevereiro contém dois blocos de extrato, quatro movimentos e referências às duas páginas originais.

## Executar o ambiente novamente

Pré-requisitos: dependências do backend em `backend/venv`, dependências de `pro`, Node 22 LTS, PostgreSQL local descartável e Playwright/Chromium para o teste de navegador. Nenhuma infraestrutura é provisionada pelos scripts.

O script aceita somente banco `ofx69_test` em loopback e gera um schema único `ofx69_test_<uuid>`. A conexão padrão é `postgresql://ofxv2@127.0.0.1:55439/ofx69_test`; para outro PostgreSQL local, use `CENTRAL_PREVIEW_DATABASE_URL`. Não use credenciais nem dados de produção.

Em um terminal PowerShell na raiz:

```powershell
backend\venv\Scripts\python.exe scripts\run_central_preview.py
```

Em outro terminal, na pasta `pro`:

```powershell
$env:CENTRAL_FINANCIAL_PREVIEW_ENABLED = 'true'
$env:NEXT_BUILD_DIR = '.next-central'
$env:NEXT_PUBLIC_API_URL = '/'
$env:BACKEND_API_URL = 'http://127.0.0.1:8097'
npm run dev -- --hostname 127.0.0.1 --port 3197
```

Para executar o aceite automático, com ambos os servidores ativos:

```powershell
backend\venv\Scripts\python.exe scripts\check_central_preview.py
```

O teste cria uma empresa nova pela interface, envia dois CSVs e um PDF, cadastra a conta, corrige dados, salva, confere, confirma e consulta os originais. Salva `result.json`, chamadas HTTP, arquivos e capturas em uma pasta exclusiva de evidências. Não substitui respostas HTTP por mocks. Apenas transporte de upload e entrega da fila usam adaptadores locais; parser, worker, comandos, API, autenticação e PostgreSQL são reais.

Para encerrar a API e remover seu schema sintético:

```powershell
New-Item -ItemType File -Path tmp\central-preview\runtime\stop -Force
```

O encerramento aguarda os trabalhos locais antes de remover exclusivamente esse schema. Os arquivos/evidências locais permanecem para inspeção. Encerre o frontend pelo terminal que o iniciou. A sessão e os IDs da execução anterior deixam de funcionar quando o schema é removido.

## Capacidades reutilizadas

O histórico experimental #648–#656 foi preservado. A seleção usou a árvore `c358967d4f99035498fafa54dd732e755880cd7a` como referência, sem merge da pilha. A maior parte das capacidades abaixo já está na base atual.

| Capacidade | Implementação reutilizada/adaptada | Composição na Central |
| --- | --- | --- |
| Recebimento e processamento | `batch-upload-service`, `ConversionBatchService`, `DocumentConversionPipeline`, worker existente | Importação de 1–12 arquivos com propósito explícito por job |
| Autenticação e empresa | `ProSessionGate`, catálogo/contas/contextos existentes | Tela de acesso, empresas e destino próprios |
| Leitura de PDF | `RealDocumentViewer`, `SimplePdfViewer` | Original ao lado da grade e consulta à página de origem |
| Edição e conferência | `TransactionGrid`, `ReviewPanels`, `useWorkspaceController`, comandos canônicos | Autosave, revisão sequencial e correção dentro da importação |
| Preparação e consentimento | Contratos experimentais de preparação, prévia e recibos | Adaptados para intenção por importação, destino auditado e uma empresa por operação |
| Autoridade e auditoria | `bank_movements`, CAS, `movement_operations`, revisões e recuperação existentes | Mesmos UUIDs antes/depois da confirmação; original preservado |
| Consulta financeira | `FinancialCenterService`, serviço HTTP e proveniência existentes | Tabela por mês/conta, comprovante e origem |
| Testes reais | Runtime PostgreSQL, fixtures de extratos multiperíodo e Playwright | Ambiente gravável e novos uploads, com evidência antes/depois |

`WorkspaceScreen`, o shell integrado e a navegação transversal experimental não compõem a Central. Os grupos de rotas e componentes dos produtos existentes continuam independentes. Não há geração/download intermediário de OFX, dashboard, gráficos ou menus de módulos futuros.

## Contratos financeiros e migração

`20261201_01` é aditiva: acrescenta intenção ao job, ciclo de preparação, capacidade por organização, prévias, operações de aceite e vínculos aos movimentos existentes. O inventário marca registros anteriores como `legacy_accepted`, preservando identidade e acesso, sem inventar consentimento histórico. A capacidade nasce desabilitada; a rota da Central também fica indisponível sem a configuração de preview.

- O Conversor continua com intenção `legacy`, inclusive em organizações habilitadas para a Central. O Free mantém seu fluxo. Só a criação PRO com `purpose=financial_import` solicita preparação explícita.
- Preparados e candidatos ficam fora das consultas financeiras/fiscais e das flags antigas de visibilidade. Revisar ou salvar não incorpora.
- A correção de destino exige empresa e contas do mesmo proprietário, mapeamento completo, versão da análise e do contexto. Atualiza o contexto e os movimentos em uma transação, cria auditoria e exige nova conferência. Origem, valores e arquivo original não são reescritos por esse comando.
- A prévia fixa movimentos, destino, versões, avisos, exclusões e revisão financeira. Expira em até 15 minutos, limitada também à validade dos documentos. Confirmar revalida tudo, sob coordenação da organização, e persiste recibo e associação atomicamente.
- Reenvio da mesma operação é idempotente; versões alteradas, prévias antigas e confirmações concorrentes não duplicam movimentos. O mesmo arquivo reprocessado produz candidato e não substitui o financeiro aceito.
- A proteção SQL impede que um worker antigo associe uma importação explícita à análise de outro job. Preparação não autoriza usar workers antigos para novas importações: a ativação exige componentes compatíveis.
- Leituras, edição, aceite e conclusão de jobs compartilham ordem de bloqueio. Há regressões para leitura de um documento enquanto o próximo do mesmo lote termina e para prévia concorrente com autosave.
- A renovação e o encerramento dos planos preservam as regras de retenção já existentes. As novas tabelas não alteram preço, cota nem prazo.

Upgrade, inventário, coexistência com Conversor/Free, downgrade/re-upgrade com recibo, expiração, concorrência e retenção são exercitados em PostgreSQL real. Após uso, o downgrade preserva o contrato aditivo e os recibos; rollback operacional é de código/configuração, sem remover tabelas de consentimento. Antes de qualquer uso, o downgrade restaura os guards anteriores e remove somente as estruturas novas. Os testes de migração existentes também exercitam o caminho vazio.

## Limites e bloqueios concretos

1. **Ativação em produção bloqueada:** falta aprovar e integrar o expurgo de prévias/recibos à retenção já existente. Não foi criado um novo job de exclusão, nem uma nova política de retenção. A existência de payloads financeiros nessas tabelas exige resolver esse ponto antes de habilitar organizações reais.
2. **Compatibilidade operacional:** API e workers devem receber suporte à intenção explícita antes de ativar a capacidade. Fazer backup e medir a migração em clone de tamanho representativo: inventário e troca de triggers podem manter locks durante a transação. Não houve medição em volume de produção nem rollout.
3. **Sobreposição:** intervalos de movimentos sobrepostos na mesma conta são bloqueados conservadoramente. Não há resolução de sobreposição nem conciliação nesta jornada. Períodos disjuntos são aceitos; não se afirma cobertura ou continuidade global de saldos.
4. **Leitura local:** o preview usa PDF nativo, CSV, XLSX e OFX. OCR em nuvem não está configurado no ambiente isolado. As regras compartilhadas de extração permanecem no motor; não foram criadas exceções por produto.
5. **Original XLSX:** está disponível para download; não há visualizador de planilha embutido. PDF tem navegação por página; CSV/OFX exibem o conteúdo original.
6. **Continuidade de navegação:** a importação pode ser reaberta pelo endereço que contém o lote. Não foi criado um módulo transversal de trabalho ou uma lista completa de importações pendentes.
7. **Aceite de produto:** a implementação e o teste automático não substituem a aprovação da primeira jornada pelo responsável do produto. OFX-93 continua aberta.

Antes de eventual ativação, definir alertas de falhas/latência dos comandos, conflitos de confirmação, processamento interrompido, espera por locks e crescimento das novas tabelas. Verificar no pós-deploy: configuração desabilitada por padrão, conversão Free/PRO, isolamento de preparados, recibos e acesso/expiração. Em falha, desabilitar novos ingressos na Central e reverter o código compatível, mantendo dados e comprovantes.

## Linear

As issues existentes foram reconciliadas com histórico preservado: OFX-84 agrupa a Central; OFX-86 a OFX-90 cobrem a jornada; OFX-93 concentra o aceite. OFX-91/92 foram adiadas, OFX-79/83 tiveram a hipótese comercial suspensa e OFX-20 distingue a futura Central do Conversor PRO sem mexer na oferta atual. OFX-68/69 foram concluídas com evidência dos PRs técnicos #535/#536; OFX-22 foi concluída com evidência da conversão em lote já entregue, preservando pendências operacionais em OFX-54. Sobreposições antigas apontam para as capacidades e responsáveis atuais. Segurança, infraestrutura e proteção do Free foram preservadas.

## Evidência desta entrega

Veja o [registro resumido do aceite](evidence/central-financeira/acceptance.json), a [conferência do PDF](evidence/central-financeira/review-pdf.png), as [movimentações no desktop](evidence/central-financeira/movements-desktop.png), a [consulta no celular](evidence/central-financeira/movements-mobile.png) e a [origem em PDF](evidence/central-financeira/source-pdf.png). Todos contêm somente dados sintéticos.

- Suíte geral backend: **5.781 aprovados, 188 ignorados por condições de ambiente, 2 xfail**. Os contratos PostgreSQL foram executados separadamente com DSN local; não estão sendo contados como aprovados a partir dos skips.
- Aceite real de navegador: **0 movimentos antes da confirmação; 7 depois**. Dois CSVs, PDF com dois períodos, correção de valor/descrição, autosave, destino, revisão sequencial, recibo, reload, original intacto, PDF renderizado e viewport de 390 px. Nenhum erro JavaScript capturado.
- Contratos de preparação: **24 aprovados**, mais **1 regressão adicional aprovada** para impedir que um worker antigo associe uma importação explícita a uma fonte existente. Compatibilidade PostgreSQL: **100 aprovados**; a migração PRO que usa DSN específico foi aprovada separadamente, assim como o teste HTTP público CSV/report/negativo.
- Frontend: **542 testes aprovados em 84 arquivos**, com Node 22 e `--pool=threads --maxWorkers=1`. Typecheck aprovado; lint sem erros (três avisos existentes no arquivo gerado de consentimento). Ruff aprovado. Comparação de revisão com `1a625fa8`: **170 casos, nenhuma diferença não autorizada**. Os testes de espera de sessão/demonstração e a expectativa da mensagem pública foram ajustados antes da execução final.
- A execução gera relatórios em `tmp/central-preview/`; o teste e o runtime são versionados para repetição. O PR registra os resultados finais dos contratos, regressões, frontend, lint e build.
