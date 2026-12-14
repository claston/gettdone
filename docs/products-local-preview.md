# Prévia local da página Produtos

Página comercial para pequenos escritórios de contabilidade, com o link **Produtos** ao lado de **Planos**. Apresenta Central de Documentos, Central Financeira e a proposta de Lançamentos Contábeis. Não apresenta preços. O módulo contábil está identificado como **Em desenvolvimento**, inclusive na mensagem do WhatsApp.

## Abrir a prévia

Na raiz deste checkout, usando o Python do ambiente virtual do projeto:

```powershell
& '<caminho-do-venv>\Scripts\python.exe' scripts/run_products_preview.py --whatsapp 5511911808493
```

- Produtos: <http://127.0.0.1:8137/produtos.html>
- Admin local: <http://127.0.0.1:8137/__preview__/admin>
- Página inicial com a navegação: <http://127.0.0.1:8137/index.html>

O servidor escuta somente em `127.0.0.1`. Usa SQLite, sessão e administrador próprios em `tmp/products-preview/`, diretório ignorado pelo Git. O acesso facilitado ao Admin existe somente nesse script de prévia. Não há publicação, alteração de contas reais ou acesso ao banco de produção. Analytics externos ficam desativados no servidor de prévia. O telefone informado é o contato público existente do OFX Simples; abrir o botão real direciona ao WhatsApp.

## O que o Admin mede

O painel **Interesse nos produtos para escritórios** acompanha o período e o filtro de identidade selecionados no Admin:

- **Visitas à página:** carregamentos da página Produtos; recarregar conta novamente.
- **Visitantes:** identidades distintas com visita no período. A identificação usa conta ou navegador; não representa pessoas verificadas.
- **Cliques no WhatsApp:** cliques nos contatos da página, também separados por solução.
- **Visitantes que clicaram:** identidades com visita e clique posterior ou simultâneo no período. A taxa usa os visitantes desse mesmo período.

A medição requer consentimento para analytics. Acessos autenticados de administradores são excluídos. Uma pessoa em navegadores diferentes pode ser contada mais de uma vez; uma identidade pode aparecer em várias soluções. Cliques não comprovam envio de mensagem ou contratação. Visitas sem consentimento não aparecem no painel.

Para experimentar a contagem, abra Produtos em uma janela anônima, aceite os opcionais e depois atualize o Admin na janela principal. O teste de navegador gera dados sintéticos locais, por isso o painel pode já conter visitas e cliques de teste.

## Implementação e compatibilidade

Os contatos usam o telefone de `/public-config`, com mensagens diferentes por solução. Se a configuração estiver indisponível, os links levam à página Contato existente. Os eventos são armazenados na tabela existente `product_events`; não há migração de banco. O campo `products_interest` é uma adição à resposta de `/admin/dashboard/overview`. O frontend também aceita respostas de uma versão anterior sem esse campo.

## Validação

```powershell
& '<caminho-do-venv>\Scripts\python.exe' scripts/smoke_products.py
& '<caminho-do-venv>\Scripts\python.exe' scripts/test_backend.py --report-dir tmp/test-runs/products
& '<caminho-do-venv>\Scripts\python.exe' -m ruff check backend scripts/run_products_preview.py scripts/smoke_products.py
& '<caminho-do-venv>\Scripts\python.exe' scripts/lint_frontend_text.py
& '<caminho-do-venv>\Scripts\python.exe' scripts/lint_frontend_navigation.py
```

No ambiente Codex Windows, pytest e o runner de backend devem ser executados fora do sandbox, conforme `AGENTS.md`. O teste de navegador valida consentimento, visitas repetidas, visitantes distintos, cliques, Admin e larguras de 320 a 1440 pixels. Intercepta o WhatsApp sem enviar mensagens. As capturas ficam em `tmp/products-preview/screenshots/`.

A revisão de texto confirmou a ausência de preços, o aviso de indisponibilidade do módulo contábil, a identificação dos exemplos fictícios e a distinção entre interesse, mensagem e contratação. Foram verificados os destinos dos contatos e o menu em desktop e celular.

Resultado desta prévia: suíte completa com **5.851 passed, 246 skipped, 2 xfailed**, sem falhas, em 468 segundos. Casos condicionais ignorados e detalhes estão no JUnit em `tmp/test-runs/products/20261214T024705Z-f8669369/`. A validação local utilizou SQLite; os casos condicionais de PostgreSQL não foram executados. Ruff, lint de texto/encoding, navegação e sintaxe JavaScript passaram. A aceitação no Chromium validou também o filtro sem visitantes e a exclusão de acessos autenticados do administrador.

O teste HTTP cobre eventos de interesse, autorização do Admin, conversão CSV em `POST /convert` (200), download em `GET /report/{analysis_id}` (200) e identificador inexistente (404). A rota antiga `POST /analyze` responde 405 na versão atual; esse comportamento foi preservado.
