# PRO V2 — Refinamento de Documentos e Movimentações

30/11/2026 · Recorte de apresentação autorizado após avaliação da primeira OFX-86. A aprovação desta experiência continua pendente do responsável pelo produto. Sem rollout produtivo e sem início da OFX-87.

## Referências e comparação

Referências consultadas diretamente: **E.2 no commit `79a7dbbf`** e **E1-A no commit `e01b96e5`**, incluindo os protótipos navegáveis e as capturas aprovadas. As cópias de consulta ficaram em `tmp/pro-v2-refinement/references/`, sem modificar o UX Lab. E1-B e D não orientaram esta implementação.

Capturas comparáveis: Chromium, escala de dispositivo 1, zoom padrão de 100%, viewport **1440 × 1000** e **390 × 844**, somente área visível. O protótipo usa seus dados demonstrativos; a aplicação usa dados sintéticos persistidos pelo backend real. Não se trata de comparação pixel a pixel de conteúdos idênticos.

| Aspecto | Primeira entrega | Refinamento e relação com a referência |
| --- | --- | --- |
| Hierarquia e contexto | Nome da empresa repetido no shell, breadcrumb e título; subtítulo Arquivos recebidos | Título Documentos; empresa permanece na navegação principal, como E.2 |
| Navegação documental | Abas Conferência / Arquivos / Entrega / Central Financeira | Ações Conferência e Preparar entrega ZIP; retorno à listagem sem remover os serviços anteriores |
| Listagem desktop | Cards e primeiro documento permanentemente aberto | Tabela Arquivo / Tipo / Empresa quando transversal / Período ou data / Situação / Consultar |
| Pesquisa e filtros | Sem pesquisa por arquivo; seletor de cliente redundante; filtros em blocos altos | Busca por nome, tipo e mês compactos; empresa na visão do escritório; conta na visão da empresa |
| Período | Data identificada em cada card | Intervalo real quando disponível; data de envio explicitamente identificada quando não há período; filtro Período a confirmar preservado |
| Detalhes | Painel lateral aberto sem solicitação | Diálogo contextual; tabela permanece montada; fechar/Escape devolvem o foco e preservam pesquisa e rolagem |
| Componentes e cores | Controles azuis anteriores dentro do shell verde | Tabela, botões, bordas, cores e cabeçalho alinhados ao shell E.2; visualizador PDF existente preservado |
| Retenção | Aviso permanente no topo | Política acessível em Disponibilidade e retenção; aviso de carência permanece visível; prazo individual em documentos com expiração definida |
| Movimentações | Tabela limitada por `min(560px, viewport - 450px)` | Altura usa o espaço restante; cabeçalhos/filtros/totais compactos; linhas mais densas; valores alinhados e cabeçalho fixo |
| Paginação financeira | Próxima página e retorno à primeira | Página anterior durante a consulta, mantendo acesso à primeira quando há mais de uma página anterior; URLs diretas continuam válidas |
| Origem financeira | Diálogo autorizado com retorno | Mantido; validada a preservação da posição da tabela ao abrir e fechar |

## Capturas

| Tela | Referência | Antes | Depois |
| --- | --- | --- | --- |
| Documentos desktop | [E.2](pro-v2-refinement/screenshots/reference-desktop-e2-documentos.png) | [Anterior](pro-v2-refinement/screenshots/before-desktop-documentos.png) | [Empresa](pro-v2-refinement/screenshots/after-desktop-documentos.png) · [Escritório](pro-v2-refinement/screenshots/after-desktop-documentos-escritorio.png) |
| Documentos mobile | [E.2](pro-v2-refinement/screenshots/reference-mobile-e2-documentos.png) | [Anterior](pro-v2-refinement/screenshots/before-mobile-documentos.png) | [Atual](pro-v2-refinement/screenshots/after-mobile-documentos.png) |
| Movimentações desktop | [E1-A](pro-v2-refinement/screenshots/reference-desktop-e1a-movimentacoes.png) | [Anterior](pro-v2-refinement/screenshots/before-desktop-movimentacoes.png) | [Atual](pro-v2-refinement/screenshots/after-desktop-movimentacoes.png) |
| Movimentações mobile | [E1-A](pro-v2-refinement/screenshots/reference-mobile-e1a-movimentacoes.png) | [Anterior](pro-v2-refinement/screenshots/before-mobile-movimentacoes.png) | [Atual](pro-v2-refinement/screenshots/after-mobile-movimentacoes.png) |

Detalhes: [PDF desktop](pro-v2-refinement/screenshots/after-desktop-documento-original.png), [PDF mobile](pro-v2-refinement/screenshots/after-mobile-documento-original.png), [entrega desktop](pro-v2-refinement/screenshots/after-desktop-entrega.png), [entrega mobile](pro-v2-refinement/screenshots/after-mobile-entrega.png).

Medição da tabela financeira, contando apenas linhas inteiras dentro da região e do viewport, no mesmo zoom:

| Viewport | Altura antes → depois | Registros inteiros antes → depois |
| --- | --- | --- |
| 1366 × 768 | 318 → 338 px | 6 → 8 |
| 1440 × 1000 | 550 → 570 px | 12 → 15 |
| 1920 × 1080 | 560 → 650 px | 13 → 17 |

[Medição bruta](pro-v2-refinement/screenshots/table-metrics.json) · notebook [antes](pro-v2-refinement/screenshots/before-laptop-movimentacoes.png) / [depois](pro-v2-refinement/screenshots/after-laptop-movimentacoes.png). A tabela continua oferecendo rolagem para as 50 linhas da página; os totais e avisos permanecem visíveis.

## Componentes e compatibilidade

Reutilizados: `WorkspaceShell`, autenticação e catálogo, `DocumentsPage` e seus serviços, `DocumentConference`, `OfficePackage`, `DocumentRow`, `ConversionOrganization`, `OfficeDocumentControls`, `SimplePdfViewer`, autorização de originais e exportadores. A apresentação anterior permanece ativa quando `PRO_V2_PREVIEW_ENABLED` está ausente ou desligada.

Novos componentes: `DocumentTable` e `DocumentDialog`, com apresentação e consulta/download autorizado de PDF. O diálogo não mantém um original visível após indisponibilidade conhecida. Não há nova cópia de arquivos no servidor nem alteração de ingestão, recuperação, adoção, autoridade financeira, banco, permissões, retenção ou Free.

O conteúdo operacional de Conferência e Entrega ainda usa os componentes anteriores. Seu acesso e suas cores foram integrados à apresentação nova; não houve redesenho do comparador documental ou do revisor. Evidências: [Conferência desktop](pro-v2-refinement/screenshots/after-desktop-conferencia.png) e [mobile](pro-v2-refinement/screenshots/after-mobile-conferencia.png).

## Estados comprovados e limites

Conversão concluída e revisão bancária aparecem separadamente. Documentos não identificados, falhas de leitura, processamento e indisponibilidade usam os campos existentes. O tipo documental real distingue apoio já identificado de documento desconhecido; a categoria ampla “Outros e a identificar” não basta para concluir desconhecimento. Um aviso de atenção prevalece visualmente mesmo quando há revisão anterior concluída. Um extrato revisado não é apresentado como incorporado por confirmação do usuário.

O catálogo documental atual **não fornece um estado de incorporação financeira por documento**. Por isso este recorte não afirma “ainda não incorporado”, “incorporado por você” ou “disponível no Financeiro” com base apenas em conversão/revisão. A ligação completa entre preparação e incorporação permanece em **OFX-87/88/89**. Não há botão de incorporação fictício.

A API não pesquisa nomes. A busca percorre suas páginas autorizadas, inclusive páginas vazias com continuação; resultados só são exibidos após a busca terminar. Falha ou cancelamento não apresenta resultado parcial como completo. Essa solução tem custo proporcional à quantidade de páginas; uma busca indexada no servidor continua sendo evolução futura, sem alterar o contrato nesta entrega. A listagem sem pesquisa mantém a paginação existente e informa somente a quantidade da página.

Originais PDF têm visualização e download, pois esse é o formato suportado pela rota existente. Outros formatos mantêm as ações existentes no revisor; não recebem um botão de original sem serviço correspondente. Registros já expirados e omitidos pela API não são reconstruídos pela interface.

**Documentos** continua sendo a lista geral. **Extratos importados**, contas, cobertura e saldos são a consulta especializada futura da **OFX-91**, orientada por E1-A. Pesquisa financeira avançada, agrupamentos, colunas, intervalo personalizado, exportação integral e resumo permanecem em **OFX-90/91/92**. OFX-89 não está integralmente concluída.

## Como experimentar

Preview desta revisão: **http://127.0.0.1:3190/dashboard**, API local em `http://127.0.0.1:8090`. Usuário sintético `preview@example.test`; senha de demonstração `Preview-v2-local-2026!`.

1. Abra Café Aurora e Documentos. Pesquise `1081`, consulte o arquivo, visualize/baixe o PDF e feche com Escape. A pesquisa e a listagem permanecem.
2. Experimente tipo, mês, conta e Período a confirmar. No escritório, filtre Empresa sem trocar o contexto principal.
3. Abra Conferência e Preparar entrega ZIP. As capacidades anteriores continuam disponíveis; o seed de consulta contém extratos com revisão pendente, que não devem entrar automaticamente na entrega.
4. Em Movimentações, role a tabela, abra a origem e volte. Avance para a segunda página e use Página anterior. Repita com largura de 390 px.

Para reproduzir, com o PostgreSQL descartável da [fundação](pro-v2-foundation.md) na porta 55439:

```powershell
backend/venv/Scripts/python.exe scripts/run_pro_v2_preview.py --database-url postgresql://ofxv2@127.0.0.1:55439/ofx69_test --port 8090 --frontend http://127.0.0.1:3190 --runtime-directory tmp/pro-v2-refinement/runtime
```

Em outro terminal, Node 24.21.0 e dependências instaladas:

```powershell
Set-Location pro
$env:PRO_V2_PREVIEW_ENABLED = 'true'
$env:PRO_FINANCIAL_CENTER_ENABLED = 'true'
$env:NEXT_PUBLIC_API_URL = '/'
$env:BACKEND_API_URL = 'http://127.0.0.1:8090'
npm run build
npm run start -- -H 127.0.0.1 -p 3190
```

O auxiliar cria e remove seu próprio schema. O diretório de runtime separado permite manter a prévia anterior intacta. Nesta máquina, o build de avaliação foi gerado em cópia ignorada em `tmp/pro-v2-refinement/build/pro`, com o mesmo código de aplicação; apenas a raiz de resolução do Turbopack foi ajustada nessa cópia para acessar as dependências compartilhadas. Não há configuração de produção alterada.

O preview de consulta mantém bloqueados upload, revisão com escrita e incorporação. Seus controles preservam os fluxos existentes, mas a API auxiliar responde explicitamente quando uma operação de escrita não está habilitada nesse ambiente. A próxima etapa de engenharia requer aprovação própria.

## Validação

| Verificação | Evidência |
| --- | --- |
| PRO completo | **558 testes em 88 arquivos aprovados**, 218,63 s, com os arquivos estabilizados. Log: `tmp/pro-v2-refinement/vitest-frozen.log`. |
| Backend completo e reexecução | Runner padrão: **5.939 passed, 1 failed, 7 skipped, 2 xfailed**, 2.215,26 s. A única falha foi a configuração local de `PRO_ORGANIZATION_TEST_DATABASE_URL`: o teste exige `ofx24_test`, mas recebeu `ofx69_test`. Com o banco correto, o mesmo caso passou: **1 passed em 24,11 s**, sem alteração de código/teste. Não houve nova execução completa após corrigir o ambiente. JUnit: `tmp/test-runs/20261201T020525Z-6387568f/junit.xml`; temporários removidos. |
| Limites da suíte backend | Sete skips: cinco jornadas legadas dependem de URLs/flags próprias, um teste PostgreSQL depende de `TEST_PRO_CONVERSION_PG_DSN` e um OCR depende de Tesseract não instalado. Dois xfails documentam limitações anteriores de PDFs sintéticos. As jornadas V2 desta entrega foram executadas separadamente com backend real. |
| Data local | Após preservar a data local dos timestamps de envio/expiração, os 16 testes do componente documental, o build e os dois smokes passaram novamente. |
| Regressão de disponibilidade | Fechar um documento que deixou de constar na resposta não abre silenciosamente outro arquivo; teste aprovado. |
| Estados documentais | Reproduzida a omissão de atenção no documento não identificado; teste vermelho/verde. Também cobertos apoio identificado e atenção após revisão. |
| Navegador documental | Login, pesquisa, filtro transversal, tabela, original/download PDF real, Escape/retorno, entrega, paginação e rolagem; sem interceptar requisições. [Resultado](pro-v2-refinement/screenshots/results.json). |
| Jornada financeira completa | [Resultado](pro-v2-refinement/screenshots/financial-results.json): 87 linhas financeiras inalteradas, acesso indevido a conta/empresa/original retorna 404, avisos de totais incompletos e destino documental corretos, back/forward/reload, troca de empresa e teclado móvel aprovados. |
| Build e TypeScript | Build Next 16.4.6 concluído, 13 páginas estáticas, sem alteração do servidor produtivo. |
| Lint | ESLint: zero erros; três avisos anteriores em `public/privacy-consent.js`. Ruff dos scripts, lint de texto/navegação e scan UTF-8/mojibake aprovados. |
| CI | A seleção `pro-browser (v2)` executa os dois smokes sequencialmente e preserva suas capturas. Os demais gates continuam obrigatórios. |

Intercorrências resolvidas: o Node 21 do PATH não atende ao tooling instalado; utilizou-se Node 24.21.0. O preview separado exigiu origem própria na API; não se afrouxou essa proteção. O build isolado precisou incluir as dependências compartilhadas na raiz de resolução do Turbopack. Os seletores do smoke anterior foram atualizados para o título Documentos e para Página anterior; mantidos os testes do destino do aviso e da paginação. A busca foi revalidada em build estável, sem hot reload durante a jornada. Falhas intermediárias não são contadas como aprovações.

## Rollback

Desligar `PRO_V2_PREVIEW_ENABLED` e recompilar retorna à apresentação anterior. Reverter o commit de refinamento restaura a primeira OFX-86. Não há migration ou rollback de dados. A branch parte da OFX-86/PR #648, ainda separada de `main`; nenhum merge direto em `main` ou deploy foi realizado.
