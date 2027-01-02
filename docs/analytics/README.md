# Uso gratuito, interesse comercial e entrada em planos

Este pacote extrai dados para investigar por que os usuários contratam ou permanecem no gratuito. Não presume que diminuir o gratuito seja a solução. As sete consultas são independentes, contêm somente `SELECT` e usam explicitamente o schema PostgreSQL `gettdone`. Não criam tabelas, não alteram registros e não acessam arquivos financeiros.

## Execução restrita

Use PostgreSQL com uma fotografia de teste autorizada, schema migrado e papel com permissão apenas de leitura. Execute os sete arquivos em ordem na mesma sessão entre `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY` e `ROLLBACK`. Defina o fuso da sessão como UTC antes de começar. Em caso de erro ou timeout, interrompa a análise. Não aplique migrações para contornar um erro de consulta.

Confira a contagem de cada resultado não vazio com `linhas_resultado_total`. Registre também os resultados vazios. Evite exportações individuais. Datas precisas, grupos pequenos e referências determinísticas permitem reidentificação. Mantenha os resultados no ambiente autorizado, descarte-os ao terminar e compartilhe somente agregados revisados. Não anexe linhas a tickets, PRs ou logs.

O recorte é o histórico de conversões de usuários e anônimos das tabelas indicadas em 00. Pedidos assistidos de conversões individuais, reservas, lotes PRO e pagamentos não entram como assinaturas por inferência. Os eventos administrativos e o inventário de campanhas têm populações próprias. Compare apenas janelas e populações comuns.

| Consulta / CSV | Unidade de cada linha | O que vamos avaliar |
| --- | --- | --- |
| [00_cobertura.sql](00_cobertura.sql) | Fonte de dados | Datas mais antigas/recentes, volume, tabelas vazias e cobertura de telemetria |
| [01_usuarios.sql](01_usuarios.sql) | Cadastro não administrador | Atividade, frequência, idade, tempo e uso até primeiro plano, evolução por mês de cadastro |
| [02_uso_diario.sql](02_uso_diario.sql) | Usuário + dia + fase do plano + tipo + status + erro | Recorrência, volume, falhas, limites e uso antes/durante/depois do plano |
| [03_pedidos.sql](03_pedidos.sql) | Pedido | Uso antes de pedir, espera pelo link, liberação e pedidos ainda abertos |
| [04_eventos_diarios.sql](04_eventos_diarios.sql) | Usuário/dia/evento; anônimos agregados | Visitas a planos, cliques, checkout, downloads e interação com a área de trabalho |
| [05_assinaturas.sql](05_assinaturas.sql) | Período de plano | Planos atuais/encerrados, versões, preços de tabela e limites |
| [06_anonimos_diarios.sql](06_anonimos_diarios.sql) | Dia + tipo + status + erro | Uso e bloqueios antes do cadastro, sem inferir a identidade da pessoa |

Para uma primeira rodada, priorize **00, 01, 02 e 03**. Os demais ajudam a explicar os resultados. Todas as consultas mantêm o histórico disponível; o perfil também calcula atividade nos últimos 30 dias. `usuario_ref` permite cruzar os CSVs de cadastrados. É um pseudônimo estável do ID interno, não anonimização irreversível.

## Definições que evitam conclusões erradas

- **Ativo no produto:** pelo menos uma conversão com sucesso nos últimos 30 dias (`ativo_produto_30d`). `tentou_ultimos_30d` inclui tentativas frustradas. `conta_habilitada` é uma permissão administrativa, não atividade. Login ou visita também não provam uso bem-sucedido.
- **Sucesso técnico:** status `sucesso`, `success` ou `completed`, sem exigir transações > 0. Isso não comprova satisfação ou qualidade financeira. O uso diário preserva status desconhecidos e sinaliza sucessos com alertas. Downloads contam eventos de solicitação registrados pelo servidor, podem se repetir e não comprovam que a pessoa usou o arquivo.
- **Primeiro plano comercial:** primeira assinatura de uma versão cujo `price_cents > 0`, inclusive já encerrada. A ativação pode ser administrativa. `RELEASED_FOR_USE` indica liberação; não há, nessas tabelas, uma confirmação independente de pagamento/liquidação. Não calcular receita, MRR ou compradores confirmados somando preço de tabela. A validação de compra exigirá conciliação com registros do meio de pagamento.
- **Tempo até contratar:** compare `dias_cadastro_ate_plano` com tentativas, sucessos, downloads, dias e semanas de uso anteriores. Uma conta antiga que só usou ontem não é uso contínuo de meses. `amplitude_uso_pre_plano_dias` é a distância entre o primeiro e o último sucesso anterior ao plano; não é tempo de sessão e não implica atividade diária. Nenhuma consulta mede minutos de permanência na página.
- **Histórico anterior ao plano:** nos usuários que nunca tiveram plano comercial, as colunas `antes_primeiro_plano` abrangem todo o histórico observado. Nos demais, só eventos estritamente anteriores à primeira ativação. Uma ativação no mesmo instante da conversão conta como durante o plano. Planos sem preço são identificados separadamente no uso diário; uma concessão de plano com preço positivo continua sendo indistinguível de compra sem dados de pagamento.
- **Gratuito recorrente:** investigue quem nunca teve plano comercial, usou com sucesso em várias semanas e continua ativo. Valide no uso diário se havia plano sem preço. Contas antigas sem retorno não são usuários recorrentes do gratuito. Ex-assinantes ficam em segmento separado.
- **Cota:** `usage` é um snapshot que reinicia por janela e na ativação de plano, não uma série histórica. Pode estar vencido até a próxima consulta da aplicação. `cota_snapshot_*` não mede consumo total nem saldo válido agora. O gratuito usa conversões; planos podem usar páginas. Não some essas unidades e não trate semanas de calendário como as janelas individuais de cota. O limite gratuito depende da configuração de produção; não foi fixado na consulta.
- **Pressão de limite:** use os bloqueios de cota observados e os de tamanho/páginas, separados das demais falhas. Eles são um limite inferior do ocorrido, pois a gravação depende do caminho de execução e da versão implantada. Várias tentativas bloqueadas não significam várias pessoas nem necessariamente vários avisos exibidos.
- **Janela completa:** `ativou_ate_d7`, `plano_ate_d7`, `plano_ate_d30`, `usou_na_semana_2`, `usou_na_semana_5` e `sucessos_30d_apos_plano_janela_completa` ficam vazios enquanto não há tempo suficiente para observar a janela inteira. Nos indicadores de aquisição, os intervalos começam no cadastro: D7 é `[0,7)`, D30 é `[0,30)`, semana 2 é `[7,14)` e semana 5 é `[28,35)` dias. Não converta vazio em falso/zero. A comparação pós-plano de 30 dias inclui uso posterior à ativação mesmo se o plano terminar antes; para uso apenas durante vigência, use `02` e `05`.
- **Pedidos antes do cadastro:** pedidos sem `user_id` podem ser associados por e-mail normalizado quando há um único cadastro correspondente. O campo `origem_associacao` sinaliza essa inferência e o e-mail não sai do banco. Dias negativos entre cadastro e pedido são possíveis. Pedido sem associação continua no CSV, com uso anterior desconhecido (vazio), não zero. Associação por e-mail não prova que a pessoa já estava identificada no instante do pedido.
- **Cobertura e retenção:** `00` mostra o intervalo observado, não a data comprovada de início da instrumentação nem ausência de perdas. Eventos de produto foram introduzidos depois dos registros principais; zero pode significar ausência de instrumentação. Compare coortes com cobertura equivalente. O perfil preserva usuários sem conversão e contas desativadas para não selecionar apenas quem voltou. Administradores atuais são excluídos de `01` a `05`; contas internas não marcadas como admin ainda podem aparecer. `00` cobre toda a base e `06` não permite excluir administradores anônimos.
- **Anônimos:** não há vínculo histórico confiável, nessas fontes, entre navegação anônima e cadastro posterior. “Sem uso registrado antes” não significa “nunca testou”. Identificadores anônimos não equivalem a pessoas; não some contagens distintas de grupos/dias.
- **Datas e snapshots:** offsets das datas ISO são preservados; colunas `_utc` estão em UTC, dias e meses de análise em `America/Sao_Paulo`. Execute com timezone UTC se houver dados legados sem offset. As consultas representam o banco no momento de cada execução; estados atuais e snapshots não reconstituem o passado. Executadas separadamente, podem ter pequenas diferenças por novas atividades. Para uma reprodução exata, use a mesma fotografia do banco/transação de leitura.

## Perguntas e critérios para a análise dos CSVs

| Pergunta | Medida / comparação | Como interpretar sem antecipar a conclusão |
| --- | --- | --- |
| O gratuito atende quem realmente usa? | Entre ativos que nunca tiveram plano: frequência semanal, amplitude, volume, downloads e bloqueios | Uso recorrente sem bloqueios sugere investigar valor adicional dos planos; não demonstra que baixar a cota aumentará compras |
| As pessoas entram em plano logo ou depois de testar? | Entre primeiras ativações: até 24h, 1–7, 7–30 e 30+ dias, cruzados com `jornada_ate_plano` | Separar tempo de cadastro de experiência observada; mostrar quantidades e percentuais, sem chamar ativação de pagamento |
| O problema é chegar ao primeiro resultado? | Por mês de cadastro: proporção com `ativou_ate_d7 = true` entre valores não vazios; falhas antes de sucesso/download | Se a ativação é baixa, investigar obstáculos e qualidade antes de concluir sobre disposição para pagar |
| As pessoas voltam? | Uso na semana 2 e 5; dias ativos; semanas distintas a partir do uso diário | Usar como denominador apenas cadastros com a janela completa e cobertura suficiente; distinguir todos os cadastros dos já ativados |
| Há interesse, mas o pedido não avança? | Visitas/cliques/checkout observados, pedidos, primeiro link, liberação, idade dos pedidos abertos | Separar contagem de eventos, pessoas e pedidos; não tratar somas agregadas como um funil sequencial comprovado |
| Chegar à cota antecede a compra? | Bloqueios nos 7 dias anteriores ao pedido, etapa comercial posterior e não compradores comparáveis | A proximidade temporal é associação, não causalidade; usuários intensivos também têm mais oportunidade de bloquear e contratar |
| O produto segue útil depois do plano? | Sucessos nos primeiros 30 dias após ativação, com janela completa; dias e frequência durante vigência | Separar ausência de uso, falhas e fim do período; não inferir cancelamento por falta de atividade |

Na primeira devolutiva, produzir: tamanho de cada segmento, percentuais com denominador explícito, mediana/percentis do tempo até primeiro plano, conversão D7/D30 por mês de cadastro e distribuição de uso do gratuito. Classificar hipóteses entre **ativação/qualidade**, **recorrência**, **diferenciação dos planos**, **pressão de limite** e **atrito de compra**. Priorizar experimentos conforme os dados; estes registros não mostram, sozinhos, o motivo declarado da não compra.

As consultas foram conferidas em PostgreSQL 16 local, com dados fictícios e transação somente leitura. Não houve acesso à produção.
