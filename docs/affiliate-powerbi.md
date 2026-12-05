# Oferta de Excel e Power BI

> A chamada ativa após a conversão passou para o kit da Reforma Tributária.
> Consulte [affiliate-reforma.md](affiliate-reforma.md). Esta página registra
> a campanha de Power BI, cujo conteúdo e histórico continuam disponíveis.

## Experiência e conteúdo

A chamada após a conversão gratuita indica o combo **Excel e Power BI da
Expert Cursos**, com o texto “Aprenda a transformar planilhas em dashboards.”
e o botão “Conhecer Excel e Power BI”. Abre
`/curso-excel-powerbi.html?from=conversao` em outra aba.

A página apresenta organização dos dados, indicadores e relatórios visuais.
Seu botão “Ver programa e condições do curso” abre o Hotlink
`https://go.hotmart.com/V107857392F`. Conferido em 28/11/2026: HTTP 200,
destino `https://experttcursos.com/excelpowerbi?ref=V107857392F`.
O programa público em <https://experttcursos.com/excelpowerbi> confirma Excel,
Power Query, DAX e dashboards com exemplos de vendas, RH e metas. A revisão
não incluiu acesso às aulas pagas. Não há promessa de integração automática
com o OFX Simples, preço, desconto, prazo ou resultado profissional.

`frontend/assets/powerbi-dashboard-preview.svg` é uma ilustração vetorial
original, feita em SVG, com dados fictícios. Não é uma captura do Power BI,
material do produtor ou tela do conversor. A página intermediária identifica
a ilustração e a indicação de afiliado e explica a possibilidade de comissão.
A chamada do conversor exibe imagem, título, descrição e botão, sem repetir
esses avisos. O conteúdo e o link da página continuam disponíveis sem JavaScript.

As regras de elegibilidade permanecem: conversão concluída em modo gratuito,
visitante anônimo ou conta gratuita. Planos pagos e o workspace PRO não exibem
a chamada. Downloads permanecem diretos e independentes da telemetria.
Os três conversores compartilham a alteração; o menu de navegação não muda.

## Histórico e separação de cursos

`/curso-notas-explicativas.html`, a foto de Laudelino, o Hotlink da Descomplicont
e seus eventos anteriores continuam preservados. A página antiga recebe o
mesmo script atualizado, que reconhece seu caminho e mantém o destino e o SRC
da Descomplicont. Não redirecionamos a página antiga para outro produto.

Usamos os quatro tipos de eventos existentes, sem migração ou novos campos
na gravação de `product_events`. `plan_code` permanece reservado a planos.

| Evento | `page_path` de Excel e Power BI |
| --- | --- |
| `course_cta_view`, `course_cta_click` | Caminho do conversor seguido de `?course=powerbi` |
| `course_page_view`, `course_outbound_click` | `/curso-excel-powerbi.html?from=conversao`, `email` ou `pagina` |

As comparações usam caminhos exatos e uma lista fixa de origens. Não registram
parâmetros arbitrários da URL, dados do extrato nem dados pessoais. Os eventos
antigos dos conversores, sem `?course=powerbi`, pertencem exclusivamente à
Descomplicont. Uma exposição ou visita em um curso nunca qualifica um clique
do outro curso. Abas antigas continuam registrando na campanha anterior.

A chave de deduplicação de exposição da nova campanha é
`ofx_course_cta_seen_powerbi_v1`. Continua limitada aos últimos 100 IDs de
conversão na sessão da aba. A impressão exige pelo menos 50% da chamada
visível com a aba ativa. Falhas de armazenamento, troca de aba/navegador e
troca de identidade podem produzir repetições; visitantes anônimos representam
navegadores. Falhas de telemetria não impedem cliques ou downloads.

## Painel administrativo e Hotmart

O admin abre com **Excel e Power BI** selecionado e permite escolher
**Descomplicont · Notas explicativas** para consultar o histórico.
O filtro aparece no funil e na lista de usuários ativos. “Ver visitantes de
todas as origens” preserva o curso, período e tipo de identidade selecionados.
Na lista sem filtro de interesse, a exigência de conversão continua igual;
o curso seleciona apenas quais contagens de interesse aparecem nos cartões.

`GET /admin/dashboard/overview`, `/admin/dashboard` e `/admin/active-users`
aceitam `course_id=dcne|powerbi` e retornam `course_id`. O padrão da API continua
`dcne`, preservando clientes antigos. `course_interest` mantém os valores
`all|visited|outbound`. Autorizações, exclusão de administradores e
`Cache-Control: no-store` permanecem. O frontend não apresenta números de
outra campanha se receber uma resposta de backend antigo durante o rollout.

Os CTRs usam identidades distintas por curso, origem e período, com clique
posterior à exposição/visita; sem denominador, exibem “—”. Visitas e cliques
brutos nos cartões não são vendas. Estes eventos não alteram consentimento
de marketing nem a propensão de compra dos planos do OFX Simples.

| Entrada | SRC da Hotmart |
| --- | --- |
| Conversão | `ofxs\|conversao\|powerbi` |
| E-mail | `ofxs\|email\|powerbi` |
| Direta/desconhecida ou sem JavaScript | `ofxs\|pagina\|powerbi` |

São códigos fixos, com menos de 30 caracteres, sem dados pessoais. O Hotlink
mantém `rel="sponsored noopener noreferrer"`. A confirmação de vendas continua
dependendo dos relatórios de atribuição da Hotmart; não há webhook de compras.

Registrar commit e horário do deploy real do frontend. Comparar períodos
completos em Brasília, de mesma duração e dias da semana, acompanhando expostos,
cliques qualificados, visitantes, saídas e vendas atribuídas. Não somar
identidades distintas entre dias/origens; mudanças de público e tráfego também
afetam comparações antes/depois. A referência antiga de 1 clique em 287
expostos é incerta e não comprova o efeito da nova oferta.

## Material de e-mail

`marketing/templates/ofx-content-series/04-excel-powerbi.*` passa a ser a oferta
selecionada na sequência editorial, com o assunto “Da planilha ao dashboard:
aprenda Excel e Power BI”. O link leva à nova página com `?from=email`, para
medir visita e saída e atribuir `ofxs|email|powerbi` na Hotmart.

Assunto, HTML, texto, ordem em `campaign.json` e cópia na prévia estão alinhados.
A Descomplicont permanece como alternativa independente. O guia educativo 01
e seu envio existente não mudam. O e-mail de curso continua editorial/manual:
esta alteração não cria campanha de envio nem dispara mensagens. Antes de
enviar, publicar a página, preencher remetente e descadastro individual e
revalidar opt-in vigente para ofertas de parceiros (versão 2).

## Implantação, verificação e rollback

1. Publicar primeiro o backend, que reconhece as duas campanhas e mantém o
   padrão antigo. Conferir `course_id=powerbi` e `course_id=dcne` no admin.
2. Publicar o frontend com os dois arquivos da nova página, o SVG, scripts e
   versões de cache atualizadas. Verificar o fluxo gratuito e o destino real.
3. Conferir download, elegibilidade, impressões e origens. Confirmar que o
   curso antigo continua acessível e que seu histórico permanece separado.

O backend antigo já aceita os eventos: se o frontend chegar antes, os novos
eventos são armazenados, mas não aparecem no funil antigo. O admin atualizado
mostra indisponibilidade em vez de rotular números antigos como Power BI.
Não há tabela, coluna, dependência ou segredo novo.

Para voltar à oferta anterior, restaurar os arquivos anteriores do conversor,
admin e material editorial. Manter a página nova, seu CSS e SVG publicados para
atender links já distribuídos. Se restaurar também o script compartilhado
`course-promotion.js`, remover sua referência da página nova: o link HTML
continua funcional com SRC `ofxs|pagina|powerbi`, sem registrar eventos de Power BI
como se fossem da Descomplicont. O backend desta PR pode permanecer instalado,
preservando a leitura das duas campanhas. Um rollback do backend mantém os
eventos gravados, mas oculta a campanha nova até a atualização seguinte.
Não apagar eventos históricos nem páginas já distribuídas.

Validações:

- `scripts/smoke_course_promotion.py`: três conversores, 390/1440 px,
  identidades anônima/gratuita/paga, deduplicação, downloads antes/depois,
  falha de telemetria, caminhos por campanha, origens e ambas as páginas sem
  JavaScript a 320 px. Tráfego externo interceptado com dados fictícios.
- `scripts/smoke_admin_course_metrics.py`: seleção de curso/origem,
  encaminhamento dos filtros à lista, badges e logout; backend antigo nunca
  aparece como resultado de Power BI. Capturas em `tmp/course-promotion-preview/`.
- `test_admin_course_metrics.py`: cliques de uma oferta não usam exposições
  da outra; filtros, exclusão de administradores e padrão antigo.
- `test_admin_overview.py`: paridade de indicadores e consultas com ambas as
  campanhas/origens em SQLite e PostgreSQL quando configurado.
- `test_course_telemetry_http.py`: API local real com conversão CSV, download,
  telemetria e admin para cada curso; `/analyze` mantém seu contrato aposentado
  (405), com happy path em `/convert`; ID inexistente retorna 404.
- Suíte completa pelo runner `scripts/test_backend.py`, Ruff e lints de texto
  UTF-8/mojibake e navegação.
