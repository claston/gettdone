# Oferta do Kit de Infográficos da Reforma Tributária

> A chamada no conversor foi substituída pela [pesquisa de perfil e aquisição](acquisition-survey.md).
> A página do kit, os links e as métricas históricas continuam disponíveis.
> Este documento registra a campanha anterior e suas opções de rollback.

## Experiência

A oferta ativa após a conversão gratuita passa a ser o kit da Amplicode,
com a chamada “Reforma Tributária: materiais visuais para seus clientes.”
e o botão “Conhecer o kit”. O botão abre
`/kit-reforma-tributaria.html?from=conversao` em outra aba.

A nova página descreve o material como kit, identifica a indicação de afiliado
e abre `https://go.hotmart.com/T107857309M`. O GET público conferido em
04/12/2026 retornou HTTP 200 e levou ao produto `T106774112C` na Hotmart,
mantendo `ref=T107857309M`. Uma consulta HEAD isolada retornou 401;
ela não deve ser usada como evidência de indisponibilidade do Hotlink.

[Apresentação pública do produto](https://hotmart.com/pt-br/marketplace/produtos/kit-70-infograficos-prontos-da-reforma-tributaria-cbs-ibs-split-payment-e-simples-nacional-hibrido-para-instagram-whatsapp-e-atendimento-a-clientes/T106774112C).

O produtor descreve mais de 70 infográficos para feed, stories e envio em PDF,
com temas como CBS, IBS, Split Payment e Simples Nacional. A página local
atribui essa descrição ao produtor. A revisão não incluiu os arquivos pagos
nem validação jurídica do material. Não há promessa de atualização permanente,
arquivos editáveis, resultados comerciais, preço fixo ou integração com o conversor.

`frontend/assets/kit-reforma-tributaria.png` preserva a capa original de
600 × 600 px publicada pelo produtor, sem edição ou geração de imagem:
[arquivo de origem](https://hotmart.s3.amazonaws.com/product_pictures/db2c1cfd-04c5-46e6-aaf9-f9e5d491c545/reformatributariakitimagens.png).
O arquivo é servido localmente; sua origem é identificada na legenda.
A página reutiliza o CSS da apresentação de Excel e Power BI.

As regras de elegibilidade permanecem: conversão concluída em modo gratuito,
visitante anônimo ou conta gratuita. A chamada permanece ausente dos planos
pagos e do workspace PRO. Downloads continuam independentes da navegação
e da telemetria. A apresentação e o Hotlink funcionam sem JavaScript.

## Campanhas e compatibilidade

`course-promotion.js` distingue as três páginas pelo caminho exato e mantém
uma seleção explícita da campanha ativa (`ACTIVE_COURSE_ID = "reforma"`).
As páginas de Excel e Power BI e Notas Explicativas continuam com seus
links, origens e métricas próprios. O conteúdo da chamada de Power BI permanece
disponível na configuração para permitir a volta à campanha anterior.

São reutilizados os quatro eventos existentes em `product_events`, sem
migração ou alteração de schema. Os nomes técnicos `course_*` e `course_id`
permanecem compatíveis; os textos do admin passam a falar em “oferta”.

| Evento | Caminho da campanha do kit |
| --- | --- |
| `course_cta_view`, `course_cta_click` | Caminho do conversor seguido de `?course=reforma` |
| `course_page_view`, `course_outbound_click` | `/kit-reforma-tributaria.html?from=conversao`, `email` ou `pagina` |

As três rotas administrativas (`/admin/dashboard/overview`, `/admin/dashboard`,
`/admin/active-users`) aceitam `course_id=dcne|powerbi|reforma`. O padrão da API
permanece `dcne`; o frontend seleciona `reforma`. Respostas de outra campanha
não são apresentadas como resultados do kit durante um rollout parcial.

Os eventos antigos sem sufixo continuam exclusivos de Notas Explicativas.
Exposições, visitas e cliques de campanhas diferentes não são combinados.
A deduplicação do kit usa `ofx_course_cta_seen_reforma_v1`, mantendo as
regras anteriores de visibilidade, aba ativa e limite de 100 conversões por sessão.

| Entrada | SRC enviado à Hotmart |
| --- | --- |
| Conversão | `ofxs\|conversao\|reforma` |
| E-mail | `ofxs\|email\|reforma` |
| Direta/desconhecida ou sem JavaScript | `ofxs\|pagina\|reforma` |

Somente origens fixas são aceitas; nenhum dado pessoal ou de extrato é
enviado à Hotmart. O link usa `rel="sponsored noopener noreferrer"`.
Não há webhook de compra. Saídas para a Hotmart não confirmam vendas.
Os modelos de e-mail e envios existentes não são alterados por esta campanha.

## Avaliação

Registrar commit e horário do deploy real do frontend. Comparar períodos
completos em Brasília, de mesma duração e dias da semana, excluindo o dia
da troca. Acompanhar expostos, cliques qualificados, visitantes, saídas,
vendas atribuídas na Hotmart, downloads e erros de telemetria.

O teste inicial é uma comparação antes/depois, sem distribuição aleatória.
Tráfego e público podem mudar; poucos cliques não permitem concluir superioridade.
Não somar identidades únicas entre dias/origens. Os dados históricos das
outras duas ofertas permanecem consultáveis no admin.

## Validação e publicação

- `test_admin_course_metrics.py`: isolamento em todas as seis combinações de
  duas ofertas, ordem dos eventos, origens, exclusão de administradores,
  visitantes sem conversão, validação dos filtros e compatibilidade histórica.
- `test_admin_overview.py`: as três campanhas, três origens e paridade dos
  agregados; PostgreSQL exige o banco descartável configurado.
- `test_course_telemetry_http.py`: servidor HTTP local, três campanhas,
  telemetria, conversão CSV, relatórios e caminhos negativos. `/analyze`
  permanece aposentado (405); o caminho válido é `POST /convert`.
- `smoke_course_promotion.py`: três conversores, 390/1440 px, contas gratuitas,
  anônimas e pagas, downloads, restauração, deduplicação independente da oferta
  anterior, origens, Hotlinks das três ofertas, falha de telemetria e fallback
  sem JavaScript a 320 px. Todo tráfego é interceptado com dados sintéticos.
- `smoke_admin_course_metrics.py`: seleção das três campanhas, filtros, taxas,
  visitantes, resposta incompatível do backend, logout e responsividade.
- `smoke_conversion_feedback.py`: retorno à pesquisa com o experimento desativado.
- Rodar a suíte completa pelo runner, Ruff, lint de texto UTF-8/mojibake,
  lint de navegação e verificação sintática dos scripts JavaScript.

A CI da PR #659 revelou uma incompatibilidade de dependências: instalações
novas resolviam `opentelemetry-api==1.46.0`, cujo `get_logger` deixou de aceitar
os argumentos posicionais usados por `fastapi==0.163.1`. Até `/health`
falhava antes de alcançar a rota. O problema foi reproduzido com o teste
existente `test_health_api.py` usando 1.46.0 em uma pasta isolada.
`requirements-runtime.txt` fixa a versão compatível 1.45.2, também usada pelo
venv da validação inicial. A restrição vale para produção e CI, sem desligar
telemetria nem alterar o framework ou as regras de conversão. Reavaliar essa
restrição ao atualizar o FastAPI; a [mudança incompatível está documentada
na versão 1.46.0](https://github.com/open-telemetry/opentelemetry-python/releases/tag/v1.46.0).

Publicar primeiro o backend compatível. Em seguida publicar o frontend,
incluindo a página, a capa e todas as referências atualizadas ao script v7.
Conferir as três opções no admin, o fluxo de download e o Hotlink após o deploy.
O merge da PR não substitui a confirmação de publicação.

## Rollback

Para voltar à oferta de Power BI, mudar `ACTIVE_COURSE_ID` para `powerbi`,
incrementar a versão do script em todas as páginas consumidoras e publicar
o frontend. O admin continua permitindo selecionar qualquer campanha.
Para retornar também à seleção inicial anterior do admin, ajustar seus dois
seletores e fallbacks ou reverter o commit completo.

Para interromper todas as chamadas, usar `ENABLED = false`, incrementar a
versão do script e publicar o frontend; a pesquisa anterior volta a aparecer.
Preservar a nova página e seu arquivo de imagem ao interromper apenas a chamada,
para não quebrar links já compartilhados. Não apagar eventos históricos.
Nenhuma operação de banco é necessária.
