# OFX Simples — UX Lab — Experimentos 01, 02, E.1, E.2 e 3

Oito protótipos navegáveis. **Experimento 3 combina a fila de trabalho do modelo A com a consulta de movimentações E1-A**: importar documentos, identificar, conferir e enviar explicitamente ao Financeiro. E.2 permanece como comparação da experiência anterior com conversor. A, B, C, D, E1-A e E1-B também continuam disponíveis; D não foi aprovado e foi preservado como registro do experimento. Projeto independente: não importa código, configurações, dados nem serviços do produto existente. O diretório `experiment-01` foi mantido para preservar os comandos do laboratório.

## Executar

Use Node.js 22 LTS e npm. Na raiz do repositório:

```powershell
cd ux-lab/experiment-01
npm ci
npm run dev
```

Abra **http://127.0.0.1:5173**. A página inicial permite escolher a alternativa e reiniciar a base.

| Rota                | Modelo de trabalho       | Como experimentar                                                                     |
| ------------------- | ------------------------ | ------------------------------------------------------------------------------------- |
| `/e3`               | Documentos → Financeiro   | Trabalhe na fila global, confira, envie os dados e revise a origem pela consulta financeira. |
| `/e2`               | Experiência integrada    | Converta, revise e baixe; importe quando desejar e consulte os originais em Documentos. |
| `/e1/a`             | Movimentações            | Pesquise, filtre, agrupe, corrija e exporte as linhas da consulta.                     |
| `/e1/b`             | Financeiro               | Compare meses e contas; clique em um total para chegar às movimentações e ao extrato. |
| `/a`                | Fila de pendências       | Comece pela próxima ação; resolva e avance pela fila.                                 |
| `/b`                | Explorador de documentos | Abra uma pasta, filtre o mês, visualize um arquivo e selecione o que exportar.        |
| `/c`                | Cliente e mês            | Escolha um cliente, confira os documentos recebidos naquele mês e prepare a pasta.    |
| `/d`                | Informações conectadas   | Investigue uma movimentação ou nota, verifique a origem e decida sobre suas relações. |
| `/d?view=converter` | Conversor direto de D    | Baixe OFX ou Excel antes de decidir continuar na Central.                             |

Para conferir o build:

```powershell
npm run build
npm run preview
```

O endereço do preview será informado no terminal. Não é necessário configurar variáveis de ambiente, contas ou credenciais. Depois de instalar as dependências, o laboratório funciona sem acesso à internet. Nenhum documento é enviado a um servidor.

## Experimentar o Experimento 3

Abra **http://127.0.0.1:5173/e3**. Para manter este preview em outra porta, execute `npm run dev -- --port 5183 --strictPort` e abra **http://127.0.0.1:5183/e3**.

1. Na **Central de Documentos**, use **Continuar trabalho**. Confira a primeira movimentação de Flora com o PDF original e corrija a diferença de R$ 50,00. **Confirmar e próximo** conclui a conferência e avança na fila; os dados ainda não foram enviados ao Financeiro.
2. Em **Conferidos**, selecione o extrato de novembro do Café Aurora e escolha **Enviar para…**. A prévia mostra empresa, conta, período, saldos e os 37 movimentos. Confirme o envio e escolha **Ver no Financeiro**.
3. A **Central Financeira** abre a consulta de movimentações no contexto de Aurora/novembro. **Extratos** mostra apenas os documentos enviados. A conta ainda sem extrato deixa a cobertura parcial explícita.
4. Abra uma movimentação e escolha **Revisar documento de origem**. Ajuste a descrição, informe o motivo e confirme a correção no Financeiro. Antes dessa confirmação, a consulta conserva a versão anterior. **Histórico** mostra os ajustes e o original permanece intacto.
5. Volte à Central de Documentos e use **Importar documentos** para receber os dois novos exemplos de extratos. Nota, comprovante e contrato também podem ser organizados e conferidos; não geram movimentos bancários neste experimento.

**Exportar como** fica na revisão do documento. A consulta financeira também exporta suas linhas. Não há menu de conversor, troca de produto nem documentos dentro de um menu de cliente. **Reiniciar Experimento 3** restaura somente E3, após confirmação. No celular, use **Menu** e alterne **Dados / Original** durante a revisão.

Os exemplos usam extração simulada. O recebimento de arquivos reais preserva o original, mas **não extrai dados nem executa OCR**. E3 usa `ofx-ux-lab-e3-v1`, isolado dos demais experimentos, sem backend ou transmissão externa.

[Decisões, fluxo, limites e capturas de E3](docs/EXPERIMENT-03.md) · [Roteiros automatizados](tests/work.spec.ts)

O Financeiro também oferece **Resumo mensal**, **Contas bancárias** e **Cobertura dos extratos**, acessível em Extratos. Os totais abrem seus movimentos; os saldos abrem a composição por conta e o documento de origem. Escolha **Outubro a novembro de 2026** para comparar meses com dados recebidos e lacunas. Os cabeçalhos foram compactados para dar mais espaço às listas. [Testes dessas visões](tests/work-reports.spec.ts).

## Experimentar E.2

Abra **http://127.0.0.1:5173/e2**. A visão do escritório contém **Clientes**, **Conversor** e **Documentos**. Ao abrir um cliente, o menu passa a oferecer **Financeiro** e **Documentos** daquela empresa. **Voltar à carteira de clientes** retorna ao escritório.

1. **Somente converter:** abra **Conversor → Enviar arquivos** e use os oito exemplos selecionados. Abra **Revisar resultado**, compare o original e as linhas, e baixe **OFX**, **Excel** ou **CSV**. Múltiplos resultados são reunidos em ZIP. **Finalizar conversão** conserva os resultados no navegador sem cadastrar clientes ou contas e sem alterar o Financeiro.
2. **Aproveitar a conversão:** selecione os resultados e escolha **Importar no Financeiro**. A prévia mostra empresa, conta, período, movimentos e saldos. Inicialmente há dois extratos prontos: o complemento de agosto do Estúdio Forma e maio do Café Aurora. Importe-os e use **Ver movimentações** no resultado. Os 26 movimentos novos entram nos relatórios; os arquivos originais ficam em Documentos. O extrato repetido permanece intacto.
3. **Corrigir e identificar:** no resultado de Flora, abra a revisão e corrija a primeira linha de `2465,28` para `2415,28`, conforme o PDF. Confirme a revisão e importe. Para o extrato do Café Aurora sem conta, use **Adicionar conta** na prévia: **Banco Lago**, **9077-2**. Os oito movimentos passam a usar essa conta. É possível baixar a conversão antes dessas identificações; no OFX sem conta, o campo contém `NAO_IDENTIFICADA`, informado na interface.
4. **Começar pelo Financeiro:** reinicie E.2 e abra **Estúdio Forma**, período **Agosto de 2026**, aba **Movimentações**. Pesquise `PIX` e escolha **Importar extratos**. Selecione somente `forma_vertice_agosto_16-31.ofx`. A mesma revisão é aberta. Confirme a importação: empresa, período e busca são preservados, os 18 movimentos entram na consulta e a cobertura de agosto fica contínua.
5. **Organizar e rastrear:** em **Documentos → Enviar documentos**, envie os exemplos de nota, comprovante e contrato. Eles não geram movimentos. Abra o contrato, informe empresa e mês, baixe o original e recarregue para verificar a retomada. Um extrato recebido permite **Preparar extrato**; depois de importado, permite **Ver movimentações no Financeiro**. Em Café Aurora, novembro, procure `Papelaria`: o detalhe tem um extrato original e dois documentos de apoio simulados. Os valores dos relatórios também abrem sua composição.

**Reiniciar E.2**, no menu lateral, restaura somente esse experimento. No celular, use **Menu E.2**; o revisor alterna **Dados** e **Original**. No desktop, original e lançamentos ficam lado a lado. A busca da tabela aceita descrição, contraparte, data e valor; agrupamentos, filtros, colunas, seleção, atalhos e exportação da consulta são mantidos de E.1. O resumo mensal de E.2 usa tabela, sem gráfico.

E.2 começa com **3 empresas, 6 contas, 6 meses, 1.277 movimentos, 35 extratos importados e 37 documentos arquivados**. Os quatro extratos novos dos exemplos acrescentam **71 movimentos**; a base pode chegar a **1.348 movimentos, 39 extratos e 7 contas**, com maio disponível em uma das contas. Cobertura parcial continua explícita: isso não representa todos os bancos ou documentos da empresa.

Os dados extraídos são simulados nos exemplos. Arquivos reais podem ser enviados, organizados, visualizados e baixados; **não há extração real nem OCR**. O limite é de 1 MB por arquivo e cerca de 3 MB no navegador. A conversão, os documentos e a consulta financeira compartilham a chave local `ofx-ux-lab-e2-v1`, independente de E.1. Não há backend, transmissão externa ou sincronização entre dispositivos.

[Decisões e dificuldades de E.2](docs/EXPERIMENT-E2.md) · [17 capturas das jornadas](docs/SCREENS-E2.md) · [Roteiros automatizados](tests/integrated.spec.ts)

## Experimentar E.1 em dez minutos

1. Abra `/e1/a`, mantenha **Café Aurora** e selecione **Novembro de 2026**. Pesquise `Papelaria`, `1250,00` ou `06/11/2026`. Abra a movimentação de **R$ 1.250,00** e consulte **Extrato original**.
2. Em **Editar informações**, complemente pagador/recebedor, categoria ou observação. Experimente corrigir o valor para `-1200,00`: os totais mudam, o saldo bancário original permanece intacto e a diferença fica explícita. Em **Histórico**, desfaça a alteração.
3. Limpe a busca e agrupe por **Categoria**, **Conta**, **Pagador / recebedor** ou **Mês**. Expanda um grupo, selecione linhas e consulte os totais. **Exportar** baixa CSV ou Excel com todas as páginas filtradas, ou somente as linhas selecionadas quando houver seleção.
4. Abra `/e1/b`. Empresa, período, contas, filtros e correções são compartilhados. Escolha **Junho a novembro de 2026** e clique nas saídas de agosto no gráfico ou no resumo mensal. A tabela aberta explica exatamente aquele valor. Abra uma linha e seu extrato; volte ao financeiro sem perder o período.
5. Em **Contas bancárias**, compare saldos e transferências. Selecione somente Banco Jardim: as transferências enviadas continuam compondo a variação dessa conta, mas não são tratadas como saída para terceiros no resumo.
6. Escolha **Estúdio Forma / agosto**: falta o extrato de 16 a 31/08 do Banco Vértice. Em **Extratos importados**, veja a cobertura e importe o complemento fictício. A lacuna desaparece. Repetir o mesmo exemplo não duplica lançamentos.
7. Escolha **Flora Botânica / novembro**: há uma conta sem extrato no mês. O saldo consolidado fica **Não disponível**, e os fluxos são parciais. **Exportar relatório** preserva essas limitações no Excel.

**Reiniciar E.1**, no menu lateral, restaura somente a base financeira. No celular, use **Menu financeiro** e role as tabelas horizontalmente. No desktop, `/` dentro da consulta foca a busca, `↑`/`↓` percorrem as linhas, `Enter` abre o detalhe e `Espaço` seleciona. **Esc** fecha o detalhe. Empresa, período, contas, filtros, colunas, aba aberta e correções sobrevivem ao recarregamento; a seleção temporária de linhas é limpa.

E.1 contém **3 empresas, 6 contas, 6 meses e 1.277 movimentações em 35 extratos** na base inicial. Os dois complementos elevam a base a **1.332 movimentações e 37 extratos**. A importação usa exemplos predefinidos: não há extração de arquivos reais, OCR, motor de associação, conciliação ou backend. CSV, Excel, PDF e OFX baixados são arquivos reais com dados sintéticos. A consulta e a exportação não dependem de classificação ou associação documental.

[Decisões, referências e limites de E.1](docs/EXPERIMENT-E1.md) · [Capturas desktop e celular](docs/SCREENS-E1.md) · [Roteiros automatizados](tests/finance.spec.ts)

## Experimentar D em dez minutos

1. Abra `/d`. Em **Trabalho**, investigue o pagamento de **R$ 1.250 do Café Aurora**. Abra os motivos da sugestão, confira o trecho de origem, confirme a nota e o comprovante. Experimente o caminho inverso em **Investigar documento** e desfaça uma decisão.
2. Investigue o crédito de **R$ 970**: o relatório apresenta venda de R$ 1.000 e taxa de R$ 30. A taxa explica o líquido sem criar uma segunda saída no extrato.
3. Abra a pendência **Acompanhar pagamento parcial**: a nota de R$ 900 tem R$ 600 relacionados; os R$ 300 restantes não são tratados como atraso. Em Estúdio Forma, a NF 180 tem dois pagamentos conhecidos.
4. Em **Recebidos → Adicionar informações**, importe a nota XML e o comprovante PIX sugeridos. Volte ao PIX de **R$ 240**: a dúvida antiga ganhou novas evidências, ainda dependentes de decisão humana. Importe o extrato repetido para observar a preservação dos movimentos.
5. Corrija a divergência de **Estúdio Forma** de `-780,00` para `-870,00`, marque os campos como revisados e deixe uma anotação. Recarregue a página. Consulte **Origem** e **Histórico** e experimente desfazer a correção.
6. Em **Clientes → Café Aurora**, pesquise por fornecedor, valor, data ou nome do arquivo. Selecione informações e use **Preparar seleção** para baixar Excel, OFX ou ZIP. O preparo mostra exclusões e permite abrir exatamente o item a revisar.
7. Experimente o **Conversor direto**. O download funciona sem adicionar nada à Central; **Continuar com estas informações na Central** preserva cliente e conta.

Use **Reiniciar cenários D** no menu lateral para voltar à base parcialmente organizada ou começar pelo recebimento progressivo. No celular, o botão **Menu da Central** abre as entradas. A origem e o histórico ficam em abas dentro da mesma investigação. **Esc** fecha o espaço; filtros, seleção, anotações e informação aberta sobrevivem ao recarregamento.

### Dados e limites de D

- **4 clientes, 12 movimentações, 10 documentos e 15 arquivos de origem** na base inicial; novembro e outubro de 2026, várias contas e fornecedores. Os dez cenários obrigatórios estão mapeados no [documento do experimento](docs/EXPERIMENT-02.md).
- Sete exemplos de recebimento cobrem XML, PDF, OFX, comprovante e relatórios CSV/XLSX, incluindo um extrato já conhecido. As importações podem ser feitas em qualquer ordem e repetidas. D usa exemplos predefinidos, sem leitura de arquivos reais, OCR ou motor de correlação.
- O estado de D usa `ofx-ux-lab-d-v1`, separado de A/B/C. Resetar D preserva o trabalho das alternativas anteriores. Os dados ficam somente neste navegador; não há integração ou transmissão externa.
- Extração, sugestão e confirmação humana são estados diferentes. A base contém algumas decisões humanas simuladas anteriores. Novas relações exigem uma ação da pessoa; um comprovante de apoio não soma outra parcela à nota. Confirmar uma relação não revisa automaticamente todos os campos.
- **Excel** contém campos revisados e relações confirmadas, com referências à origem. **OFX** inclui apenas os movimentos bancários revisados selecionados, agrupados por cliente/conta, sem inventar taxas ou saldo global. É uma amostra para avaliar a experiência, sem garantia de aceitação por sistemas contábeis. **ZIP** reúne os originais integrais dos itens elegíveis e suas relações confirmadas; esses arquivos podem conter outros lançamentos além da seleção, conforme aviso no preparo.
- Originais sintéticos permanecem intactos após correções. Campos não revisados, documentos sem identificação e cópias confirmadas ficam fora da exportação de dados. A interface não exige classificar todas as naturezas para exportar nem afirma completude mensal ou conciliação.

[Hipóteses de valor e dúvidas de produto](docs/EXPERIMENT-02.md) · [Capturas de D](docs/SCREENS-02.md)

## Primeira rodada de exploração — A, B e C

1. Abra uma alternativa e escolha **Enviar documentos → Usar 3 documentos de exemplo**.
2. Abra **Identificar documento**. O PDF contém **Estúdio Forma**, **novembro de 2026** e um **comprovante**. Preencha esses campos e confirme.
3. Abra o extrato de novembro do **Café Aurora**, do **Banco Jardim**, conta **1086-1**. Compare a diferença de **R$ 125,00** com o PDF original. No terceiro lançamento, corrija `-360.90` para `-485.90` e escolha **Confirmar e próximo**.
4. Deixe uma anotação em outro documento. Recarregue a página para retomar o mesmo ponto.
5. Localize o extrato de outubro do Café Aurora, que já está conferido. Selecione e prepare uma exportação em **OFX**, **Excel** e **ZIP**.
6. Em C, escolha Café Aurora/novembro e **Preparar pasta**: observe os documentos incluídos e os que ainda precisam de conferência.
7. Volte ao início. Reinicie os dados antes de comparar outra alternativa a partir das mesmas condições.

No desktop, a revisão permite **J** para o próximo documento e **K** para o anterior, sem interferir na digitação. **Esc** fecha a janela; `/` foca a busca em A e B. No celular, alterne entre **Dados do documento** e **PDF original**. Correções, filtros, seleção e documento aberto são salvos automaticamente.

## Base de demonstração — A, B e C

- 8 clientes fictícios, 24 extratos, 18 comprovantes e 12 notas fiscais: **54 documentos**.
- Setembro, outubro e novembro de 2026; duas contas bancárias por cliente nos extratos.
- Exatamente 3 documentos sem cliente e 4 sem mês; são 7 documentos distintos.
- Exatamente 2 extratos com uma diferença simulada de R$ 125,00: Café Aurora/Banco Jardim e Flora Botânica/Banco Vértice.
- 20 documentos conferidos e 34 pendentes na base inicial.
- PDFs sintéticos gerados localmente, com os dados originais preservados durante a edição dos campos.

As três alternativas usam **a mesma base e as mesmas correções**. Cada uma guarda seu próprio contexto de navegação. A chave de armazenamento é `ofx-ux-lab-01-v1`; **Reiniciar dados** restaura os 54 documentos e limpa o progresso das três alternativas. Arquivos baixados anteriormente permanecem na pasta de downloads do dispositivo.

## O que é simulado — A, B e C

- **Extração:** os exemplos têm dados financeiros sintéticos predefinidos. Não existe OCR nem leitura automática real de lançamentos.
- **Envio de PDFs:** aceita múltiplos PDFs e arrastar/soltar. Cliente, tipo e mês são sugeridos apenas quando aparecem no nome, por exemplo `cafe-aurora_comprovante_2026-11.pdf`. Não se usa o cliente da tela para atribuir arquivos sem evidência. PDFs desconhecidos permanecem sem identificação.
- **Limite local:** PDFs enviados têm limite de 1 MB por arquivo e aproximadamente 3 MB de dados disponíveis por navegador. A identificação manual e a visualização do original funcionam para PDFs enviados; para revisar lançamentos, use os exemplos. Valores ausentes não são exportados como zero.
- **Conferência:** identifica metadados ausentes e compara os lançamentos de demonstração com o saldo final do próprio extrato. Não há conciliação, correspondência entre documentos, classificação fiscal ou integração com ERP.
- **Downloads:** os arquivos são reais, mas contêm dados de demonstração. OFX contém lançamentos de extratos conferidos, um arquivo por extrato; múltiplos OFX vão em ZIP. Excel gera `.xlsx` com abas de documentos e lançamentos. ZIP contém os PDFs originais organizados por cliente/mês/conta ou tipo. IDs diferentes no nome evitam substituir arquivos de mesmo nome.
- **Recebimento:** conferir todos os arquivos disponíveis não atesta que o cliente enviou todos os documentos do mês. Pendências excluídas da exportação são explicitadas, sem somar contagens sobrepostas.
- **Persistência:** somente o armazenamento deste navegador. Não há autenticação, backend, banco, telemetria ou serviços externos. Não use dados reais neste experimento.

## Testes e capturas

```powershell
npx playwright install chromium --only-shell
npm test
npm run lint
npm run check:encoding
npm run test:e2e
```

O Playwright inicia e encerra seu próprio Vite em `127.0.0.1:4175`. Não execute duas suítes simultaneamente na mesma pasta. Se já existir um servidor nessa porta, ele será reutilizado fora de CI.

- [Roteiros automatizados](tests/journeys.spec.ts): identificação, edição, bloqueios, PDF, conteúdo dos downloads, retomada, reset, filtros, seleção, teclado, envio de arquivos e ausência de chamadas externas.
- [Roteiros de D](tests/central.spec.ts): os dez cenários, relações manuais e inversas, desfazer, descoberta progressiva, duplicidade, busca, retomada, isolamento do conversor, conteúdo dos downloads e capturas em desktop/celular.
- [Roteiros de E.1](tests/finance.spec.ts): busca, agrupamentos, colunas, seleção, exportação de todas as páginas, correções reversíveis, original preservado, cobertura, importação repetida, detalhamento de totais, retomada e ausência de chamadas externas.
- [Roteiros de E.2](tests/integrated.spec.ts): conversão independente, correção e importação, conta nova, retorno ao Financeiro, duplicidade, documentos sem movimentos, originais preservados, upload real sem extração, clientes, detalhamento, retomada, isolamento de E.1 e capturas.
- [Roteiros de E3](tests/work.spec.ts): fila global, identificação, conferência sem incorporação, envio explícito, seleção mista, revisão pela origem, correção com motivo, importação, duplicidade, retomada, exportação contextual, reset isolado e capturas.
- [Capturas automatizadas](tests/screenshots.spec.ts): início, A/B/C, revisão, pasta do cliente e exportação em desktop (1440 × 1000) e celular (390 × 664, Chromium com emulação de dispositivo).
- `npm run screenshots` atualiza somente as capturas.
- `npx playwright show-report` abre o relatório da última execução.
- [Galeria das telas](docs/SCREENS.md).
- [Decisões de design e referências](docs/DESIGN.md).
- [Roteiro comparativo para experimentar as alternativas](docs/RESEARCH.md).

Para executar somente D, use `npx playwright test tests/central.spec.ts`. No ambiente Windows do Codex, os processos de build e de navegador podem precisar executar fora do sandbox. A suíte deste projeto é independente; nenhuma suíte Python ou endpoint do produto existente é necessária para executá-lo.

Para executar somente E.1, use `npx playwright test tests/finance.spec.ts`. Para suas 16 capturas, use `npx playwright test tests/finance.spec.ts --grep capturas`.

Para executar somente E.2, use `npx playwright test tests/integrated.spec.ts`. Para suas 17 capturas, use `npx playwright test tests/integrated.spec.ts --grep capturas`.

Para executar somente E3, use `npm run test:e2e -- tests/work.spec.ts tests/work-reports.spec.ts`. Para suas 14 capturas, acrescente `--grep capturas`.

## Organização mínima

Validação do Experimento 01 em 29/11/2026, Windows com Node **22.23.5** e Chromium **145**: **4 testes unitários e 22 cenários Playwright passaram**; TypeScript, build, ESLint e scan de UTF-8/mojibake concluídos. Foram registradas **21 capturas**. O build informa um aviso de tamanho de bundle pelas bibliotecas locais de PDF e Excel; isso não impede a execução do experimento. A adaptação móvel é validada em emulação Chromium, não em dispositivos físicos ou Safari.

`src/data.ts` contém a base e as regras simples do experimento; `App.tsx` contém as três experiências; `Review.tsx` faz a conferência; `PdfPreview.tsx` mostra o original; `TransferDialogs.tsx` cuida do envio e da preparação; `files.ts` cria PDFs e downloads. React, TypeScript, Vite e Lucide, com CSS local e controles nativos acessíveis. Sem biblioteca de UI adicional: as três alternativas têm necessidades visuais distintas e controles simples.

Todos os arquivos do laboratório estão nesta pasta. Removê-la reverte o experimento sem alterar o produto em produção.

E3 está em `src/work`: `WorkApp.tsx` organiza as duas áreas; `Documents.tsx` apresenta a fila; `Review.tsx` confere documentos; `Transfers.tsx` recebe arquivos e confirma envios; `Financial.tsx` reutiliza a tabela do E1-A; `model.ts` separa preparação e movimentos aceitos; `files.ts` preserva originais e exporta dados. Não reutiliza o frontend financeiro de produção nem modifica A, E1-A ou E.2.

D está em `src/central`: `Central.tsx` organiza as quatro entradas; `Investigation.tsx` mantém a investigação no contexto; `model.ts` concentra exemplos e regras locais; `Origin.tsx` e `files.ts` preservam as fontes e geram downloads. Não há dependências novas nem alterações no backend de produção.

Validação do Experimento 02 em 29/11/2026, no mesmo ambiente: **15 testes unitários**, **30 roteiros de D** e **22 roteiros de regressão de A/B/C** aprovados. A execução completa passou com 50 cenários; após incluir a regressão da busca na aba Atenção, os 30 cenários de D passaram novamente. Build, TypeScript, ESLint e UTF-8/mojibake também passaram. Naquela entrega, o laboratório continha **37 capturas**, sendo **16 de D**, e 52 cenários de navegação.

E.1 está em `src/finance`: dados, consultas e cálculos em `model.ts`; tabela em `MovementTable.tsx`; relatórios em `Reports.tsx`; detalhe/importação em `Detail.tsx`; downloads em `files.ts`. Usa as bibliotecas já instaladas, sem dependências novas ou mudanças na produção.

Validação de E.1 em **30/11/2026**, Windows, Node **22.23.5**, Chromium **145**: **23 testes unitários e 76 cenários Playwright passaram**. Após o ajuste final de largura dos relatórios, os **24 cenários de E.1 e os 2 roteiros de capturas gerais passaram novamente**. TypeScript/build, ESLint e scan de UTF-8/mojibake passaram. O build foi aberto em navegador nas duas novas rotas e na página inicial, sem erros de JavaScript. Há **53 capturas no laboratório**, sendo **16 de E.1**. Continua o aviso de tamanho do bundle pelas bibliotecas de PDF/Excel; a adaptação móvel foi validada em emulação Chromium.

E.2 está em `src/integrated`: `IntegratedApp.tsx` organiza as perspectivas e os módulos; `Review.tsx` é o revisor compartilhado; `model.ts` mantém a base local, conversões e importações; `Financial.tsx`, `MovementTable.tsx` e `Reports.tsx` adaptam a consulta de E.1; `documents.ts` e `files.ts` preservam originais e criam downloads. Os dados sintéticos e funções puras de E.1 são reutilizados, sem editar seu módulo ou seu estado.

Validação de E.2 em **30/11/2026**, Windows, Node **22.23.5**, Chromium **145**: **31 testes unitários e 102 cenários Playwright passaram**, incluindo 26 percursos de E.2. Após o ajuste final que mantém a descrição anterior quando uma edição vazia é rejeitada, os **4 percursos de correção e retomada passaram novamente**. TypeScript/build, ESLint e scan de UTF-8/mojibake passaram. O build foi aberto em `/e2`, nas seis rotas anteriores e na página inicial, sem erros JavaScript nem chamadas externas. O laboratório contém **70 capturas**, sendo **17 de E.2**. Continua o aviso de tamanho do bundle de PDF/Excel; mobile foi validado em emulação Chromium.
