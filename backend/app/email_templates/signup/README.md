# E-mails de cadastro

Modelos aprovados de confirmação e boas-vindas, com a identidade visual do fluxo de compra. Renderização em `app/application/signup_email_service.py`; ambos incluem HTML e alternativa em texto simples.

## Quando são enviados

- Cadastro com e-mail/senha e `AUTH_EMAIL_VERIFICATION_REQUIRED=true`: confirmação HTML no cadastro e no reenvio já existente. As boas-vindas são enviadas após consumir com sucesso o token de confirmação.
- Cadastro com e-mail/senha sem confirmação obrigatória: boas-vindas após criar a conta. O texto diz que o cadastro foi concluído, sem afirmar que o e-mail foi verificado.
- Login comum e cadastro recusado por e-mail existente não enviam boas-vindas. O fluxo Google permanece inalterado.

O token continua de uso único. O envio de boas-vindas utiliza a chave de idempotência `signup-welcome/<user_id>` no provedor. Falha nesse envio é registrada como `signup_welcome_delivery_failed`, sem desfazer a criação ou confirmação da conta. Não há fila de reenvio automático das boas-vindas: uma falha de entrega exige diagnóstico operacional; o cliente continua podendo entrar normalmente. Não há backfill para contas antigas.

## Conteúdo e configuração

- Planos vêm de `list_public_plans()` no momento do envio, respeitando a política de cache do catálogo. Somente ofertas públicas pagas em BRL com período mensal ou pacote de três meses são exibidas. Os termos de ofertas promocionais acompanham o preço. Falha na consulta omite a oferta, preservando a confirmação.
- WhatsApp vem de `WHATSAPP_SUPPORT_NUMBER`, com o mesmo formato internacional usado nos e-mails de compra. Configuração ausente ou inválida omite o bloco inteiro, sem inventar um contato.
- Links do site usam `PURCHASE_FRONTEND_URL`; confirmação preserva `AUTH_EMAIL_VERIFICATION_FRONTEND_URL` e o token no fragmento. Nome, URLs, planos e termos são escapados no HTML. Validade apresentada no horário de Brasília.
- Falha na renderização HTML da confirmação mantém a alternativa de texto do fluxo anterior e registra `signup_confirmation_render_failed`.

## Publicação e rollback

Os templates são incluídos pelo `COPY backend/app` já existente no Dockerfile. Nenhuma variável nova, migração, mudança de contrato HTTP, franquia ou regra de autenticação. Versões anterior e nova convivem durante o deploy.

Publicar pelo PR e pelo fluxo existente de imagem GHCR/Render. Conferir os checks e o status do deploy. A validação funcional local usa HTTP real e captura de e-mails, sem destinatários reais. Um teste de entrega em produção deve usar uma conta de teste autorizada; não cadastrar usuários fictícios ou disparar mensagens para clientes sem instrução.

Monitorar os eventos acima, além de `email_verification_delivery_failed` e `signup_email_catalog_unavailable`. Reverter o commit e republicar a imagem anterior restaura o envio anterior; contas e tokens já confirmados continuam válidos. E-mails já entregues não são revogados.
