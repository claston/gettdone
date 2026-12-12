# Decisões de design

O experimento compara **qual é a unidade de trabalho mais útil para o auxiliar contábil**: a pendência, o arquivo ou o cliente em um mês. Cor, navegação e apresentação reforçam modelos diferentes, mas não são a variável principal. Não houve consulta à arquitetura do OFX Simples existente.

## A — Trabalho e pendências

A entrada é uma fila global. Os títulos são ações: identificar cliente, identificar mês, conferir diferença e conferir documento. Uma próxima ação permite começar sem escolher pasta ou empresa. A revisão abre um espaço de concentração, com a sequência de documentos à esquerda e avanço contínuo. Filtros são opcionais; o trabalho pode atravessar vários clientes sem voltar à lista.

**Hipótese:** uma pessoa responsável por esvaziar pendências de várias empresas terá menos decisões e mudanças de contexto. **Custo possível:** a visão do andamento de uma empresa fica menos evidente. **Observar:** tempo até iniciar uma tarefa, continuidade após confirmar e facilidade para encontrar um documento específico.

## B — Documentos

A entrada é um explorador de arquivos: pastas de clientes, nome do arquivo, filtro de mês e seleção. Abrir o arquivo mantém a listagem à vista e mostra uma prévia lateral; o usuário pode comparar, navegar entre arquivos e preparar uma seleção com itens de contextos diferentes. A seleção mostra quantos arquivos estão fora do filtro atual, evitando exportações inesperadas.

**Hipótese:** a familiaridade com pastas reduz esforço de aprendizagem para receber e localizar arquivos. **Custo possível:** as pendências competem com a organização documental; a prévia tem menos área no desktop. **Observar:** tempo para localizar cliente/mês, uso da prévia e compreensão da seleção persistente.

## C — Cliente e mês

A entrada é a carteira de clientes com o mês de trabalho escolhido. Abrir um cliente estabelece o contexto para recebimento, conferência e preparação da pasta. O progresso usa como denominador somente os documentos recebidos naquele contexto. A revisão percorre os pendentes do cliente/mês; a ação de preparar a pasta começa com os documentos desse contexto. Seleção manual continua disponível quando se deseja uma parte deles.

**Hipótese:** quem organiza o dia por empresa percebe melhor o andamento sem reconstruir filtros. **Custo possível:** receber documentos de várias empresas pode exigir mais navegação; os documentos sem identificação precisam de uma entrada transversal. **Observar:** manutenção do contexto, trocas de mês e interpretação da expressão “conferidos”.

## Padrões estudados

Pesquisa em documentação oficial realizada em 29/11/2026. As escolhas abaixo são interpretações para este experimento, não cópias completas dos produtos de referência.

- **Linear:** Triage organiza a entrada de trabalho para revisão; Inbox permite navegar entre itens e agir em seu contexto, inclusive pelo teclado. A adaptação em A é a fila de ações com revisão contínua. Não foram importados projetos, prioridades, responsáveis ou estados de engenharia. [Triage](https://linear.app/docs/triage), [Inbox](https://linear.app/docs/inbox).
- **Dropbox:** a prévia rápida pode ocupar a metade direita, mantendo arquivos e navegação à esquerda. B usa essa relação espacial entre arquivo e prévia, além de pastas e seleção. [Prévia de arquivos](https://help.dropbox.com/view-edit/preview).
- **Dext — revisão:** a página de detalhes reúne informações extraídas, documento e ações; o inbox diferencia documentos que precisam de revisão e os prontos para continuar. Adaptamos a conferência do original junto aos campos, avisos próximos ao problema e confirmação explícita. Não usamos categorias contábeis nem publicação em sistemas externos. [Item details](https://help.dext.com/en/articles/105676-how-to-use-the-item-details-page-in-dext), [Costs inbox](https://help.dext.com/en/articles/105789-the-costs-inbox).
- **Dext — exportação:** o usuário seleciona documentos e escolhe entre dados e originais; transações bancárias também podem ser selecionadas e exportadas. Adaptamos a escolha do resultado, a seleção visível e a preparação antes do download. OFX e Excel são necessidades deste experimento; não são alegações de formatos oferecidos pelo Dext. [Exportação documental](https://help.dext.com/en/articles/866627-how-can-i-export-my-documents-from-dext), [Transações bancárias](https://help.dext.com/en/articles/702266-how-to-view-and-export-bank-transactions-in-dext).

## Decisões comuns que protegem a comparação

- Mesma base, mesma qualidade de extração simulada, mesmas regras de revisão e exportação. Nenhuma alternativa ganha uma automação que as outras não têm.
- Metadados ausentes são corrigidos junto ao PDF; não há cadastro de clientes para começar.
- Edição autosalva; filtros, seleção e documento aberto sobrevivem ao recarregamento. A confirmação pode ser desfeita na prática ao editar qualquer campo: o documento volta à conferência.
- Diferenças de valor são bloqueios específicos. Um documento simplesmente pendente não recebe um aviso de erro em cada lançamento.
- O original não muda quando os campos são corrigidos. PDFs enviados não ganham lançamentos inventados.
- Confirmação documental não equivale a conciliação. Nenhuma tela declara um mês “completo”.
- Exportação informa exclusões e tem uma ação que abre exatamente os documentos pendentes selecionados. OFX não mistura movimentos de contas distintas em um mesmo arquivo.
- Desktop prioriza listas e informações úteis. No celular, campos continuam editáveis e a revisão alterna entre dados e original; a navegação móvel não aparece no desktop.
- Tipografia do sistema, cores discretas e ícones funcionais. Não há fontes, imagens, scripts ou APIs de terceiros carregados durante o uso.

## Limites de interpretação

O protótipo demonstra tarefas, não a velocidade ou a precisão de uma extração real. Não foram realizados testes com auxiliares contábeis; ainda não há evidência para declarar uma alternativa vencedora. As capturas e os roteiros automatizados validam a implementação e permitem uma rodada comparável de pesquisa.
