# Publicação dos e-mails de cadastro — PR #701

O proprietário pediu em 14/12/2026 verificar e publicar o #701. A consulta ao GitHub confirmou que o PR ainda estava aberto, com falha no gate histórico de compatibilidade e sem integração à produção. A versão foi atualizada com a `main` `c90f363`, preservando a página Produtos, suas métricas e demais funcionalidades já publicadas.

## Escopo

- Confirmação de cadastro em HTML com alternativa em texto, link de uso único e validade.
- Boas-vindas quando a conta com e-mail/senha se torna utilizável, com chave de idempotência no provedor.
- Planos do catálogo público e contato já configurado; nenhuma nova variável ou migração.
- Verificação do status `live` do deploy específico no Render. O sucesso da solicitação de deploy, por si só, não conclui a publicação.

Não há envio retroativo para contas existentes ou alteração do fluxo Google. Falhas no envio de boas-vindas são registradas e não desfazem a ativação da conta. O fluxo de cadastro aprovado e os textos dos modelos foram preservados.

## Compatibilidade

A comparação local de 90 PDFs contra a produção `c90f363` não encontrou diferenças entre as versões. As 43 diferenças contra a referência histórica são exatamente as já aprovadas: 23 campos de saldo impresso e 20 campos opcionais `net_yield` nulos. Caso, caminho, tipo de alteração e valores anterior/posterior foram comparados integralmente com o registro existente.

O registro existente foi vinculado também à árvore `0a69e2665721c5d0c7fd913e4bc2db680c35efe7`. Não há alteração da extração, do baseline, das regras do teste ou ampliação das diferenças permitidas. Nenhuma nova diferença financeira foi aprovada.

## Verificação e publicação

O teste HTTP local usa identidades sintéticas e um provedor simulado: cadastro 200, confirmação 200, reutilização do token 400, login 200, cadastro direto 200. Três mensagens foram capturadas, sem envio real. Conversão CSV 200, relatório 200 e relatório inexistente 404 também passaram; a rota antiga `/analyze` continua respondendo 405.

Resultados da suíte completa, dos gates e do deploy são registrados no corpo do PR. A publicação deve ocorrer pelo PR com os checks aprovados, seguida da imagem GHCR e do deploy Render. A verificação em produção não cria cadastros nem envia e-mails reais. O status do deploy confirma a implantação; recebimento em caixas Gmail/Outlook exige um destinatário de teste explicitamente autorizado.

Na versão integrada, a suíte completa terminou com **5.857 passed, 246 skipped, 2 xfailed**, em 799,79 segundos. Os gates de PDF (90 casos) e revisão/exportação (170 casos) terminaram com `errors: []` e código de saída 0. Ruff e os lints de texto/encoding e navegação passaram. Os modelos capturados foram revisados no Chromium a 800 e 390 pixels, com links corretos e sem rolagem horizontal. Os relatórios ficam em `tmp/test-runs/signup-release-701/20261214T112737Z-75898a71/` e `tmp/signup-release-701/`; casos condicionais de PostgreSQL são validados no CI.

## Rollback

Reverter o PR e republicar a imagem anterior restaura os modelos e o comportamento de envio anteriores. Não há rollback de esquema. Contas e tokens já utilizados continuam válidos; mensagens já entregues não podem ser revogadas. Monitorar `signup_welcome_delivery_failed`, `signup_confirmation_render_failed`, `signup_email_catalog_unavailable` e os erros de entrega já existentes.
