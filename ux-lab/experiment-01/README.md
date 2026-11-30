# OFX Simples — UX Lab — Experimentos 01 e 02

Quatro protótipos navegáveis. A, B e C comparam formas de preparar documentos para a contabilidade; D explora informações financeiras e fiscais conectadas, com origem verificável e decisões reversíveis. Projeto independente: não importa código, configurações, dados nem serviços do produto existente. O diretório `experiment-01` foi mantido para preservar os comandos e a comparação no mesmo laboratório.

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
- [Capturas automatizadas](tests/screenshots.spec.ts): início, A/B/C, revisão, pasta do cliente e exportação em desktop (1440 × 1000) e celular (390 × 664, Chromium com emulação de dispositivo).
- `npm run screenshots` atualiza somente as capturas.
- `npx playwright show-report` abre o relatório da última execução.
- [Galeria das telas](docs/SCREENS.md).
- [Decisões de design e referências](docs/DESIGN.md).
- [Roteiro comparativo para experimentar as alternativas](docs/RESEARCH.md).

Para executar somente D, use `npx playwright test tests/central.spec.ts`. No ambiente Windows do Codex, os processos de build e de navegador podem precisar executar fora do sandbox. A suíte deste projeto é independente; nenhuma suíte Python ou endpoint do produto existente é necessária para executá-lo.

## Organização mínima

Validação do Experimento 01 em 29/11/2026, Windows com Node **22.23.5** e Chromium **145**: **4 testes unitários e 22 cenários Playwright passaram**; TypeScript, build, ESLint e scan de UTF-8/mojibake concluídos. Foram registradas **21 capturas**. O build informa um aviso de tamanho de bundle pelas bibliotecas locais de PDF e Excel; isso não impede a execução do experimento. A adaptação móvel é validada em emulação Chromium, não em dispositivos físicos ou Safari.

`src/data.ts` contém a base e as regras simples do experimento; `App.tsx` contém as três experiências; `Review.tsx` faz a conferência; `PdfPreview.tsx` mostra o original; `TransferDialogs.tsx` cuida do envio e da preparação; `files.ts` cria PDFs e downloads. React, TypeScript, Vite e Lucide, com CSS local e controles nativos acessíveis. Sem biblioteca de UI adicional: as três alternativas têm necessidades visuais distintas e controles simples.

Todos os arquivos do laboratório estão nesta pasta. Removê-la reverte o experimento sem alterar o produto em produção.

D está em `src/central`: `Central.tsx` organiza as quatro entradas; `Investigation.tsx` mantém a investigação no contexto; `model.ts` concentra exemplos e regras locais; `Origin.tsx` e `files.ts` preservam as fontes e geram downloads. Não há dependências novas nem alterações no backend de produção.

Validação do Experimento 02 em 29/11/2026, no mesmo ambiente: **15 testes unitários**, **30 roteiros de D** e **22 roteiros de regressão de A/B/C** aprovados. A execução completa passou com 50 cenários; após incluir a regressão da busca na aba Atenção, os 30 cenários de D passaram novamente. Build, TypeScript, ESLint e UTF-8/mojibake também passaram. O laboratório contém **37 capturas**, sendo **16 de D**. A suíte atual contém 52 cenários de navegação, executáveis com `npm run test:e2e`.
