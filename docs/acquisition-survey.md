# Pesquisa de perfil para aquisição de clientes pagos

## Objetivo e hipótese

Substituir a chamada de afiliados após a conversão gratuita por uma pesquisa
opcional que ajude a escolher público, mensagem e canal para aquisição de
clientes dos planos pagos do OFX Simples. Não há classificação automática de
ICP, pontuação de propensão, contato comercial ou envio de mensagens.

As respostas identificam hipóteses. Por exemplo, contabilidade + uso semanal +
digitação manual + busca pode sugerir investigar aquisição por buscas ligadas
à importação contábil. Esse é um exemplo de interpretação, não um resultado
observado, recomendação de investimento ou prova de disposição para pagar.

## Questionário v1

| Pergunta | Decisão que ajuda a investigar |
| --- | --- |
| Em qual contexto você usa o OFX Simples? | Qual público encontra utilidade no conversor |
| Qual é o principal destino do arquivo que você converteu? | Qual tarefa deve orientar a mensagem de aquisição |
| Nos últimos 3 meses, com que frequência você precisou fazer essa tarefa? | Recorrência recente da necessidade |
| Antes do OFX Simples, como você resolvia essa tarefa? | Alternativa real: trabalho manual, ferramenta gratuita/paga, banco ou outra pessoa |
| Como você conheceu o OFX Simples pela primeira vez? | Canais declarados para formular novos testes de aquisição |

As opções incluem contextos profissionais e pessoais, outras alternativas e
“Prefiro não responder” em todas as perguntas. A origem inclui “Não lembro”.
Não há pergunta hipotética de compra ou resposta marcada por padrão. Códigos
e textos ficam em `backend/app/application/acquisition_survey.py`; alterar o
sentido de uma pergunta exige nova versão da pesquisa para separar coortes.
Referência metodológica: [Pew Research Center, Writing Survey Questions](https://www.pewresearch.org/writing-survey-questions/),
especialmente clareza, opções de resposta e efeitos de ordem. A ordem das
opções nesta primeira versão é fixa; a pesquisa não é uma amostra aleatória.

## Experiência e privacidade

- Convite no espaço da antiga oferta, após resultado gratuito concluído, nos
  três conversores. Funciona para visitantes anônimos e contas gratuitas;
  planos pagos e o workspace PRO não recebem a pesquisa de aquisição.
- Cinco etapas, resposta parcial persistida após cada avanço, botão Voltar,
  opção de não responder a cada pergunta e botão para dispensar a pesquisa.
  Downloads ficam disponíveis antes, durante e depois, inclusive se a API falhar.
- Uma resposta por versão e identidade: conta ou navegador. Conversões
  adicionais não contam novamente. Conclusão ou dispensa suprimem novos
  convites para a mesma identidade. Sem armazenamento no navegador para as
  respostas; o servidor usa a identidade já existente.
- A pesquisa informa sua finalidade e a associação à conta/navegador antes
  de iniciar. Só aceita códigos fixos; não solicita e-mail, telefone ou texto
  livre, não inclui conteúdo de arquivos e não altera consentimento de marketing.
- As respostas ficam no banco já utilizado pelo produto, sem envio ao PostHog
  ou à Hotmart. O admin recebe
  agregados, sem IDs das pessoas. Cadastro ou troca de navegador podem contar
  a mesma pessoa em identidades diferentes; não há união automática.

## Medição no admin

“Pesquisa de perfil e aquisição” usa os filtros existentes de período e tipo
de identidade, em dias de Brasília. A coorte é formada pela primeira exposição
registrada no período, não pela data de cada conversão. Convite visto significa
ao menos 50% do painel na área visível, com a aba ativa; não comprova leitura.
Uma resposta ou dispensa também registra exposição se o envio anterior falhou.
Falhas de rede, scripts bloqueados e páginas em cache podem causar perdas.

- Convites vistos: identidades distintas da coorte, excluindo administradores.
- Iniciadas: pelo menos uma etapa salva, inclusive “Prefiro não responder”.
- Concluídas: todas as cinco etapas salvas, inclusive opções de não resposta.
- Dispensadas: escolha explícita de não continuar. Pode haver respostas parciais;
  esses grupos se sobrepõem e não devem ser somados como pessoas diferentes.
- Cada pergunta mostra suas contagens e seu próprio denominador de respostas,
  incluindo pesquisas parciais e excluindo “Prefiro não responder”.
- A tabela mostra até 30 combinações mais frequentes entre pesquisas concluídas,
  cruzando as cinco dimensões. Não é uma exportação de todas as combinações.

As contagens refletem o estado atual das respostas da coorte. Não somar
identidades entre períodos sobrepostos. O público pesquisado chegou a um
resultado de conversão; visitantes que abandonaram antes, tiveram erro ou
não responderam podem ter necessidades diferentes. Origem declarada não é
atribuição de mídia, e “anúncio” pode se sobrepor na lembrança a busca ou rede social.
Não calcular CAC, ROAS, receita ou taxa de compra com estes dados.

## Uso para aquisição

1. Registrar commit e horário do deploy real. Comparar períodos completos a
   partir do primeiro dia seguinte, acompanhando convites, respostas e downloads.
2. Procurar combinações de público, tarefa recorrente e solução anterior;
   considerar tanto contagens quanto não resposta, sem escolher ICP só pela maioria.
3. Escolher uma hipótese por vez para um teste de mensagem e canal. Descrever
   o problema concreto relatado e a funcionalidade que o produto realmente entrega.
4. Confirmar a hipótese com retorno ao produto e contratação efetiva. Esta
   entrega não cruza respostas com pagamentos nem comprova vendas. Os eventos
   atuais de entrada no checkout também não comprovam pagamento.
5. Complementar com entrevistas voluntárias e pesquisa de abandono antes de
   ampliar investimento. Esta entrega não coleta autorização para esse contato
   e não inicia entrevistas, anúncios, automações ou e-mails.

## API e compatibilidade

- `GET /acquisition-survey/{processing_id}`: lê o estado e as perguntas, sem
  registrar impressão. Exige identidade e propriedade da conversão, incluindo
  a resolução de resultados assíncronos já usada pelos relatórios.
- `PUT` no mesmo caminho: `{}` registra exposição; `answers` aceita um mapa
  parcial de códigos fixos; `dismissed: true` registra dispensa. Repetições são
  idempotentes. Atualização por coluna preserva respostas parciais concorrentes.
- `GET /admin/acquisition-survey?days=30&identity_type=all`: agregados protegidos
  pela autenticação administrativa existente. Consultas agregam no banco e
  limitam os cruzamentos a 30 linhas. Respostas usam `private, no-store`.
- `conversion-feedback`, páginas, Hotlinks e eventos `course_*` permanecem
  compatíveis. A chamada de afiliados está desativada; páginas antigas em cache
  ainda podem produzir eventos históricos, mantidos separados da nova pesquisa.

## Banco, implantação e rollback

A migração `20261213_02`, após o merge `20261213_01`, cria apenas a tabela
`acquisition_survey` e seu índice de coorte. Não altera tabelas, colunas,
transações financeiras, planos ou cotas existentes. SQLite aplica o mesmo DDL
no bootstrap local. Não há backfill. A chave é versão + tipo de identidade +
identidade; os cinco campos opcionais contêm códigos e há horários de exposição
e dispensa. A criação é idempotente e não percorre tabelas existentes.

Publicar nesta ordem: migração → backend → frontend, incluindo os novos JS/CSS
e as referências versionadas. Conferir o convite e o admin após o deploy. Se o
frontend chegar antes do backend, a pesquisa fica indisponível e o download
continua funcional; não apresentar isso como ausência de respostas no admin.

O downgrade da migração retém tabela, índice e respostas, incluindo a supressão
de convites já concluídos/dispensados. A versão anterior da aplicação ignora
esses objetos; re-upgrade não perde dados. Não é um procedimento de exclusão
de respostas. Para interromper a pesquisa, retirar suas referências JS/CSS dos
conversores e publicar referências de assets novas; volta a avaliação anterior.
Para restaurar também a oferta parceira, reativar `ENABLED` em
`course-promotion.js`. Preservar páginas, imagens e histórico de afiliados.

Impacto esperado: tabela nova pequena, escritas curtas e agregação indexada por
coorte; nenhuma alteração de lock em tabelas financeiras, nenhuma interrupção
planejada. Monitorar erros HTTP das novas rotas, latência do admin e downloads
após o deploy. Não há alerta ou monitoramento agendado criado por esta entrega.

## Validação

Na preparação para publicação, a CI identificou que o teste do admin ainda
esperava apenas a consulta do resumo. O contrato foi atualizado para incluir
a consulta independente da pesquisa, mantendo os detalhes pesados sob demanda.
O comparador de 90 PDFs mostrou zero diferenças contra `main` (`19247de`).
As 43 diferenças contra o retrato histórico são exatamente os metadados já
aprovados na release PRO de 13/12/2026; essa aprovação foi preservada e vinculada
também à árvore atual da aplicação, sem nova exceção ou alteração do gate.

- `test_acquisition_survey.py`: retomada, persistência, idempotência, coortes,
  filtros, não resposta, dispensa, exclusão de administradores e códigos inválidos.
- `test_acquisition_survey_http.py`: servidor HTTP real, CSV via `/convert`,
  relatório, pesquisa, admin, sessão de outro proprietário, ID inexistente,
  feedback legado e exclusão de plano pago com resultado assíncrono. `/analyze`
  mantém o contrato aposentado, HTTP 405; não foi reintroduzido.
- `test_acquisition_survey_migration.py`: SQLite e PostgreSQL descartável,
  cadeia real de migrações, downgrade/re-upgrade, preservação de respostas e
  escrita pela funcionalidade antiga após downgrade.
- `scripts/smoke_acquisition_survey.py`: três conversores a 390/1440 px,
  anônimo/cadastrado gratuito/pago, retomada, correção, dispensa, falhas da API,
  downloads, filtros e erro do admin, logout e menu responsivo. Tráfego sintético
  interceptado; capturas em `tmp/acquisition-survey-preview/`.
- Smokes antigos continuam validando rollback da oferta e da avaliação de
  conversão. Suíte completa pelo runner, Ruff, lints de texto/navegação e
  sintaxe JavaScript complementam os testes da mudança.
