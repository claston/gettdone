# Verificações por tipo de entrega

Complemento das [regras da raiz](../AGENTS.md). Aplique as seções pertinentes junto à [validação local](test-runtime.md).

## Mensagens ao cliente

- Revise todos os fluxos afetados, inclusive erros da API exibidos na interface. Em PT-BR use acentuação e maiúsculas corretas. Salve HTML, CSS e JS em UTF-8. Antes de concluir, [procure texto corrompido](../scripts/lint_frontend_text.py) e corrija na fonte, sem compensação em tempo de execução.
- Explique o problema, o impacto prático e o próximo passo real. PDF, XML e OFX ajudam a decidir. Reserve estados internos, filas, nomes de componentes e detalhes de persistência para diagnóstico. Mantenha a mensagem principal curta. Respeite singular e plural, omita contagens zero, repetições e detalhes sem utilidade.
- Indique totais incompletos, documentos excluídos, incerteza e ambiguidade real. Não invente causa, atribua ao mês ou conta uma contagem da empresa ou some conjuntos possivelmente sobrepostos. Uma recomendação geral de revisão não implica erro em todas as linhas. Preserve os alertas específicos.
- Confira se a ação existe, se o destino resolve o problema e se o rótulo descreve o destino. Não prometa recuperação automática nem peça novo envio por padrão. Se a API não identifica o arquivo, apresente a lista como lista. Se faltar significado ou próximo passo seguro, proponha uma redação ao responsável e aguarde a decisão antes de publicar a mensagem. Continue o trabalho independente.
- Para avisos financeiros críticos valide presença, estados pertinentes e destino. Uma troca apenas de palavras não exige um teste por frase. Na navegação Free, o [ensaio de visibilidade](../scripts/smoke_acquisition_survey.py) amostra 390 e 1440 px. Confira também larguras de transição, abertura, fechamento, teclado e foco. O [lint de navegação](../scripts/lint_frontend_navigation.py) cobre destinos locais.

## Compatibilidade e API

Mantenha compatibilidade com a versão em produção. Se mudar a API, suba a aplicação e valide os endpoints afetados por HTTP real. No mínimo para V1, confira [conversão e relatório](../backend/tests/test_financial_document_http_real_api.py) com um arquivo sintético aceito, como CSV, em `POST /convert` e `GET /report/{analysis_id}`. Exercite arquivo inválido, formato incompatível ou análise inexistente ou expirada. Confira que [`POST /analyze` desativado](../backend/tests/test_analyze_report_http_real_api.py) continua retornando 405.

Ao mudar a conciliação, valide pelo menos uma transferência interna, um estorno e um agrupamento de possíveis duplicatas.

Prefira migrações aditivas. Evite remover ou renomear estruturas em uso. Se a quebra for inevitável, documente e implemente implantação por fases e reversão segura. Para mudanças em dados ou comportamento existentes explicite como validar avanço e retorno.

## Publicação

Dentro do escopo autorizado, após os testes, envie a branch e abra a PR pelo [modelo do repositório](../.github/pull_request_template.md). Preencha **Summary**, **Why**, **Type of change**, **How to test**, **Data / storage impact**, **Checklist** e **Risks and rollback** com evidências concretas. Inclua saídas sanitizadas quando possível. Registre a revisão das mensagens ao cliente ou justifique a inaplicabilidade. Corrija a própria PR se alguma seção faltar. Prefira `gh pr create --body-file <arquivo-preenchido>` e `gh pr edit <número> --body-file <arquivo-preenchido>`. Uma PR não autoriza H6, merge ou deploy.

### Checklist adicional para PR com mudança de esquema

Inclua estes itens com evidências no corpo da PR.

- [ ] Migração aditiva ou compatibilidade comprovada com a produção.
- [ ] API e worker compatíveis antes e depois da implantação.
- [ ] Sem remoção, renomeação ou estreitamento de tipo destrutivo, ou plano por fases documentado.
- [ ] Avanço validado em ambiente semelhante à produção.
- [ ] Reversão documentada e testada ou irreversibilidade explícita com mitigação.
- [ ] Preenchimento ou migração de dados com idempotência e segurança de repetição, se aplicável.
- [ ] Locks, duração de transações e criação de índices avaliados, com indisponibilidade prevista nula ou mínima.
- [ ] Monitoramento, alertas e verificações após implantação definidos.
