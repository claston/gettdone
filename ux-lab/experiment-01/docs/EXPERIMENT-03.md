# Experimento 3 — da fila de documentos às movimentações

Proposta navegável para validar a jornada antes da implementação do produto. Referências escolhidas: **A / Trabalho**, do Experimento 1, e **E1-A / Movimentações**. E.2 e os demais experimentos permanecem disponíveis para comparação.

## Decisões de experiência

| Necessidade | Experimento 3 |
| --- | --- |
| Saber o que fazer com os documentos recebidos | Fila global, agrupada por identificação, diferença de saldo e conferência; ação para continuar o trabalho. |
| Localizar documentos de um cliente | Busca e filtro na Central de Documentos. Não existe menu documental dentro de um cliente. |
| Transformar o documento em dados utilizáveis | Revisor com original e campos lado a lado; identificação, movimentos, saldos e observações. |
| Escolher onde usar os dados conferidos | Ação **Enviar para…**, com prévia e confirmação. Conferir e exportar não enviam ao Financeiro. |
| Consultar o financeiro de um cliente | Movimentações do E1-A, com empresa, período, contas, busca, agrupamento, filtros, seleção e exportação. |
| Entender entradas, saídas e saldos | **Resumo mensal** e **Contas bancárias**, com totais clicáveis que abrem a composição e os movimentos correspondentes. |
| Saber quais períodos foram recebidos | Matriz de **Cobertura dos extratos** dentro de Extratos; cada célula filtra a lista por conta e período, inclusive quando não há documento recebido. |
| Consultar os extratos aproveitados pelo financeiro | **Extratos** mostra somente os documentos efetivamente enviados. O acesso à Central de Documentos retorna à busca global, filtrada por cliente. |
| Corrigir uma movimentação e entender sua origem | O detalhe abre o documento de origem. Uma correção exige motivo e confirmação antes de alterar os dados aceitos no Financeiro. |
| Converter para outro formato | **Exportar como** dentro da revisão; exportação das linhas na consulta financeira. O produto Conversor não aparece nesta jornada. |

Contábil e Fiscal são indicados como destinos futuros, sem ações que simulem integrações inexistentes. A troca de produto está fora deste experimento.

Os cabeçalhos usam títulos de 20 px no desktop e 18 px no celular, com textos de apoio de 13 px e espaçamentos menores. Avisos de divergência e cobertura parcial continuam visíveis. A navegação financeira oferece **Resumo mensal → Movimentações → Contas bancárias → Extratos**, tanto no menu quanto nas abas.

Em **Resumo mensal**, escolha **Outubro a novembro de 2026** para comparar os períodos. Clique em entradas/saídas para consultar as linhas; clique em um saldo para abrir sua composição por conta e o original. **Contas bancárias** inclui transferências nas entradas e saídas; o resumo mensal as apresenta separadamente. Apenas envios confirmados ao Financeiro alimentam essas consultas. Empresa, período, contas e visão escolhida são preservados ao revisar a origem.

## Fluxo demonstrado

```mermaid
flowchart LR
  A[Importar na Central de Documentos] --> B[Identificar e conferir]
  B --> C[Documento conferido]
  C --> D[Prévia e confirmação de envio]
  D --> E[Movimentações e extratos do cliente]
  E --> F[Revisar documento de origem]
  F --> G[Motivo e confirmação da correção]
  G --> E
  C --> H[Exportar como]
```

O original, a preparação e os dados enviados têm estados distintos. No protótipo, ficam no mesmo navegador, mas uma edição na preparação não altera automaticamente a consulta financeira. O envio inclui todos os movimentos do extrato selecionado, independentemente dos filtros da tela.

## Percurso para avaliar

1. Abra `/e3`. A fila tem documentos a identificar, um extrato com diferença e um comprovante a conferir. Pesquise por cliente e experimente os filtros de tipo e período.
2. Abra o extrato de Flora. Compare a primeira linha com o PDF: o dado extraído tem R$ 50,00 a mais. Corrija o valor. A diferença desaparece e **Confirmar e próximo** passa a estar disponível.
3. Identifique o extrato do Estúdio Forma usando o cliente e a conta Banco Vértice indicados no original. A conferência não envia seus movimentos.
4. Em **Conferidos**, selecione o extrato de novembro do Café Aurora e escolha **Enviar para…**. Confira o destino, conta, datas, saldos e quantidade; confirme. Os 37 movimentos entram no Financeiro. Repetir o mesmo envio não duplica os dados.
5. Abra **Ver no Financeiro**. Compare **Movimentações** e **Extratos**. Como há outra conta do cliente sem extrato naquele mês, a consulta informa a cobertura parcial e não apresenta saldo consolidado como validado.
6. Abra o detalhe de uma movimentação, escolha **Revisar documento de origem** e altere sua descrição. A versão anterior permanece na consulta até **Confirmar correção no Financeiro**, informar o motivo e **Confirmar atualização**. Veja o antes/depois em **Histórico**.
7. Em **Importar documentos**, receba os dois exemplos ainda não usados. Também é possível guardar um arquivo do computador, identificá-lo, visualizar formatos suportados e baixar os mesmos bytes recebidos. Nesse caso, não há extração automática.
8. Recarregue a página: área, filtros, revisão aberta, correções e envios são retomados. **Reiniciar Experimento 3** pede confirmação e restaura somente sua base.

No celular, **Menu** abre a navegação e o revisor alterna dados e original. No desktop, o menu móvel fica oculto e a revisão apresenta dados e original lado a lado.

## Base e limites

- Três empresas e seis contas. A base inicial tem oito documentos: quatro pendentes, dois conferidos ainda não enviados e dois extratos de outubro já enviados ao Financeiro como histórico de demonstração, com 74 movimentos. A importação oferece mais dois extratos.
- Os exemplos financeiros reaproveitam os dados sintéticos do E1, sem compartilhar seu armazenamento. A tabela do E1-A é reutilizada como componente. Nenhuma tela do frontend financeiro de produção foi incorporada.
- PDFs, OFX, CSV e Excel exportados são arquivos reais com dados sintéticos. O original de demonstração é gerado com dados imutáveis; os campos revisados não reescrevem o arquivo.
- Nota, comprovante e outros documentos podem ser identificados e conferidos. Não geram automaticamente movimentos bancários nem são enviados ao Financeiro. Uma seleção mista mostra o bloqueio e exige retirar os documentos incompatíveis.
- Os exemplos possuem dados previamente extraídos. Arquivos reais ficam preservados, sem OCR, leitura bancária, associação automática ou classificação inteligente. Categorias presentes nas movimentações são dados da demonstração.
- Limites de upload: 1 MB por arquivo e cerca de 3 MB de originais codificados. Duplicidade de arquivos recebidos é verificada pelo conteúdo, inclusive quando o nome muda. O histórico guarda campos e referências, sem copiar os bytes do original a cada edição.
- Correções financeiras deste recorte passam pelo documento de origem. Alterações de valor devem reconciliar com o saldo do extrato; não há conciliação bancária, contas a pagar/receber, edição entre múltiplos módulos, inclusão manual de linhas ou reprocessamento real.
- Sem autenticação, autorização de produção, backend, banco compartilhado ou integração contábil/fiscal. O histórico local demonstra a experiência de rastreabilidade; não substitui uma trilha de auditoria de produção.
- Chave local exclusiva `ofx-ux-lab-e3-v1`. Resetar E3 não altera A/B/C, D, E1 ou E2.

## Capturas

| Momento | Desktop | Celular |
| --- | --- | --- |
| Fila de documentos | [Abrir](screenshots/desktop-e3-fila.png) | [Abrir](screenshots/mobile-e3-fila.png) |
| Conferência e original | [Abrir](screenshots/desktop-e3-revisao.png) | [Abrir](screenshots/mobile-e3-revisao.png) |
| Movimentações | [Abrir](screenshots/desktop-e3-movimentacoes.png) | [Abrir](screenshots/mobile-e3-movimentacoes.png) |
| Extratos enviados | [Abrir](screenshots/desktop-e3-extratos.png) | [Abrir](screenshots/mobile-e3-extratos.png) |
| Resumo mensal | [Abrir](screenshots/desktop-e3-resumo.png) | [Abrir](screenshots/mobile-e3-resumo.png) |
| Contas bancárias | [Abrir](screenshots/desktop-e3-contas.png) | [Abrir](screenshots/mobile-e3-contas.png) |
| Cobertura dos extratos | [Abrir](screenshots/desktop-e3-cobertura.png) | [Abrir](screenshots/mobile-e3-cobertura.png) |

## Verificação

```powershell
npm run test
npm run lint
npm run build
npm run check:encoding
npm run test:e2e
```

Os testes de E3 cobrem separação entre conferência e envio, bloqueios, revisão com motivo, preservação do original após recarregar, envio sem duplicação, arquivos recebidos, persistência, reset isolado e navegação em desktop/celular. A suíte completa também percorre os experimentos anteriores. A validação móvel usa Chromium emulado, não um aparelho físico.

O build mantém o aviso de tamanho de bundle pelas bibliotecas de PDF e Excel do laboratório. Não há dependências novas, mudanças de API, migrações ou alterações no produto em produção.

Validação em **05/12/2026**, Windows e Chromium: **38 testes unitários e 124 cenários de navegação aprovados**. Após o ajuste final dos filtros de consulta e da fila no celular, os **24 cenários de E3 e das capturas gerais passaram novamente**. TypeScript/build, ESLint e verificação UTF-8/mojibake passaram. Preview local em `/e3` respondeu HTTP 200. Oito capturas próprias de E3 foram revisadas; as capturas da página inicial também incluem a nova entrada.

Complemento das visões financeiras e compactação: **38 testes unitários e 28 cenários E3 em desktop/celular aprovados**, incluindo cobertura de múltiplos meses, ausência de extratos ainda não enviados, retomada da visão e revisão da origem. Build, ESLint e verificação de UTF-8 passaram. As 14 capturas de E3 refletem os cabeçalhos compactos e os relatórios adicionados.

## Questões para a próxima rodada com o produto

- A fila global permite encontrar rapidamente a próxima pendência e o documento de um cliente?
- A diferença entre **conferir** e **enviar** está clara no uso, sem exigir explicações externas?
- O retorno das movimentações ao documento conserva o contexto necessário para corrigir?
- **Central de Documentos**, **Conferidos**, **Enviados** e **Extratos** comunicam bem seus papéis?
- Quais dados de notas e comprovantes devem alimentar o próximo módulo, depois de validar o primeiro percurso com extratos?
