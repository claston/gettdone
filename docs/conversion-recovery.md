# Recuperação da conversão no navegador

## Quando o leitor não reproduz a falha

Execute a prova de jornada com dados sintéticos mesmo se a extração isolada terminar com sucesso. Separe o que foi observado do que só foi simulado. Um resultado financeiro correto, isoladamente, não demonstra disponibilidade do fluxo de envio, revisão ou download.

1. Determine versão, etapa visível, ação anterior e se já havia uma prévia ou uma operação em andamento. Use apenas informações operacionais autorizadas. Não solicite cookies, documentos ou links assinados.
2. Execute `python scripts/smoke_conversion_recovery.py` no ambiente de testes com Playwright. O navegador intercepta as requisições. A prova cobre sessão ausente, troca de titular, expiração, limites por perfil, respostas perdidas e retomada. A CI também a executa por `scripts/smoke_free_review_frontend.py`.
3. Execute `python scripts/smoke_conversion_transitions.py` para comparar seleção, revisões, recibos, alternância de resultados e valores exportados. Inclua `backend/tests/test_conversion_journey.py`, `test_conversion_batch_service.py`, `test_async_quota_history.py` e `test_convert_edits_http_real_api.py` na seleção por impacto antes da suíte completa. Siga as regras de ambiente e isolamento do repositório.
4. Registre a primeira divergência reproduzível. Sem evidência de uma etapa, mantenha a causa em aberto. Preserve o leitor e as referências financeiras até haver prova específica.

## Decisões da interface

- O servidor confirma o titular pelos cookies. A referência opaca em `X-Conversion-Owner` só detecta mudança de identidade. A autorização por recurso permanece obrigatória. Um acesso inválido ou renovável não vira uma sessão anônima. O primeiro acesso sem histórico da aba só prossegue após reler o cookie.
- Uma resposta perdida na criação permite nova ação com a mesma chave enquanto a seleção existe. A transferência usa os arquivos confirmados por tarefa. Antes de pedir processamento, a aba registra a referência do lote. Diante de resposta incerta, consulta o lote por GET. Apenas uma indicação de envio ainda pendente permite iniciar explicitamente o processamento. O caminho simples só substitui a recusa por modo desabilitado na criação inicial de um único PDF.
- Um resultado simples recebido fica em memória até validar a sessão. Se a resposta se perder sem recibo, procure suporte antes de reenviar. Ao restaurar uma prévia, HEAD verifica o acesso sem gerar arquivo. Uma nova seleção encerra a visualização anterior.
- Após uma edição incerta, consulte o recibo por operação. Um 404 isolado não prova que a gravação falhou. Só ofereça repetir a mesma edição mediante nova ação, versão e resumo do pedido idênticos e confirmação explícita. A API valida o titular, a operação e a versão. Na dúvida, preserve a pendência e bloqueie o download.

## Como ler os eventos

O código de atendimento traz a etapa e o início de um UUID aleatório. Busque o prefixo em minúsculas em uma janela curta de horário e confirme a sequência pelo identificador completo. Não use o código como credencial, índice de usuário ou chave de cobrança. O cliente pode fornecer uma correlação com formato válido. Em caso de colisão, mantenha a incerteza.

| Prefixo | Ação no navegador | Evento ou limite da evidência |
| --- | --- | --- |
| S | Confirmar sessão | session, bootstrap ou refresh |
| P | Preparar arquivo | Etapa local. Pode não haver requisição |
| C | Solicitar conversão | create |
| E | Transferir arquivo | Envio direto pode não passar pela API |
| I | Iniciar processamento | submit |
| A | Consultar andamento | poll |
| R | Repetir um arquivo | retry e poll |
| D | Conversão simples | upload e desfecho processing no fluxo de eventos |
| L | Processar | conversion_worker_result |
| V | Gravar ou confirmar revisão | edit |
| B | Baixar | export |

O evento `conversion_journey` também distingue configuração (`runtime`) e restauração (`restore`). HTTP 200 ao abrir um fluxo não prova sua conclusão. HTTP 202 indica aceitação. Correlacione com o estado da tarefa e o desfecho do processamento. O sinal de versão é `unknown` quando indisponível. Uma tentativa interrompida antes da API, uma falha no armazenamento direto ou a gravação local de um download não são comprovadas pelos logs da API.

Os eventos operacionais usam vocabulário fechado e o canal de logs existente. Não some requisições, consultas e tentativas aos indicadores administrativos de conversão. Use as regras de acesso e retenção existentes. Não copie cabeçalhos, corpos, mensagens livres, dados de conta, nomes ou resumos de documentos para o diagnóstico.

## Compatibilidade

Disponibilize primeiro o suporte de API para a consulta de sessão e a autorização de restauração. Clientes existentes mantêm os controles por recurso. Uma versão de interface sem o servidor correspondente pode bloquear a confirmação da sessão. Para reverter, restaure primeiro os recursos web compatíveis e depois os componentes de servidor. Não apague lotes, recibos ou registros de cota. Não há migração.
