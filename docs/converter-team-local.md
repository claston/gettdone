# Testar o plano Equipe no OFX Simples

O piloto usa o conversor HTML e a Área do Cliente. A configuração inicial oferece duas vagas e 800 páginas por R$ 59,90 ao mês. Em **Conversões da equipe**, a titular vê o nome do arquivo, quem converteu, a data e as páginas debitadas no ciclo. Cada pessoa confere e baixa os próprios arquivos. A colaboradora vê o endereço da titular da equipe, o teto individual, o consumo e o saldo disponível. A lista e os saldos da equipe são atualizados a cada 30 segundos com a página visível, ao voltar à janela ou ao clicar em **Atualizar**.

## Abrir a prévia local

Com a API em execução, abra [Entrar](http://127.0.0.1:8000/login.html). O inicializador gera duas contas sintéticas e grava as senhas em `tmp/team-preview/acessos-locais.json`, ignorado pelo Git. Use dois perfis de navegador ou uma janela privativa para manter as sessões independentes.

1. Entre como titular, abra **Equipe** e convide o e-mail da colaboradora. O convite reserva uma vaga por três dias.
2. Na prévia local, o envio de e-mail é simulado. Basta entrar na segunda janela como colaboradora para acessar a equipe. Se a Área do Cliente já estiver aberta, recarregue a página. Caso existam convites de equipes diferentes, escolha a equipe desejada.
3. Na janela da titular, atualize a equipe e salve um teto de uma página. Na janela da colaboradora, converta um PDF de uma página, confira e baixe o resultado. A segunda conversão excede o teto. Remova o teto deixando o campo vazio ou aumente-o para continuar usando o saldo da equipe.
4. Remova o acesso e atualize as duas janelas. A pessoa perde o uso da franquia compartilhada. O consumo já realizado permanece no histórico da titular. As ações de revisão e download de arquivos próprios seguem os prazos de retenção existentes.

Quando o envio de e-mail está habilitado, a colaboradora recebe um link. Ao abri-lo, pode entrar ou criar a conta com o e-mail convidado. Se já estiver com a sessão dessa conta aberta, entra direto na equipe.

Com confirmação de e-mail obrigatória, a pessoa pode abrir a confirmação em outra aba do mesmo navegador e entrar por essa aba. O convite continua automaticamente após o login.

## Iniciar com outro PostgreSQL local

Use PostgreSQL e as dependências do backend instaladas. Crie um banco dedicado chamado `ofx_equipe_local`. Configure `DATABASE_URL` para esse banco em `localhost` ou `127.0.0.1`. O inicializador aplica as migrações no schema `converter_team_preview` e serve HTML e API na porta 8000.

```powershell
backend\venv\Scripts\python.exe scripts/run_converter_team_local.py
```

O script pode usar o Python do ambiente virtual do checkout principal. Reiniciar preserva as contas e o saldo. Para cadastrar uma nova oferta local, informe uma versão superior e os valores da oferta. Para iniciar novamente com essa configuração, repita os mesmos argumentos.

```powershell
backend\venv\Scripts\python.exe scripts/run_converter_team_local.py --plan-version 2 --price-cents 6990 --pages 1000 --seats 3
```

A nova versão aparece para novas contratações. A assinatura existente continua com a versão que contratou.

## Armazenamento e reversão

A continuação do convite usa um cookie HttpOnly, SameSite Strict, restrito a `/client/team`, com duração máxima de três dias e Secure em produção. O segredo sai do fragmento da URL somente após o servidor salvar esse contexto; não é gravado em localStorage. Após o aceite ou a rejeição definitiva, o cookie é removido. Uma tentativa com outro e-mail preserva o contexto para a troca de conta. O servidor sempre valida o destinatário e a validade do convite. Abas da versão anterior que já guardavam o convite em sessionStorage continuam compatíveis. Publique os endpoints da API antes do HTML atualizado.

A migração `20261211_02` adiciona um vínculo opcional entre o débito da equipe e o histórico da pessoa que converteu. A API e o worker registram o vínculo junto do histórico. Um débito antigo sem vínculo aparece com data, autoria, páginas e a indicação de que o nome está indisponível. O downgrade dessa coluna é recusado quando já existem vínculos. Em uma reversão da aplicação, preserve a coluna e os dados.

A migração `20261211_01` acrescenta vagas por versão de plano, convites associados à assinatura e débitos de páginas com autoria. O banco guarda apenas o resumo criptográfico da chave do link e o descarta quando a pessoa entra na equipe. O ciclo usa o aniversário mensal da assinatura. A conferência do teto, do saldo compartilhado e o registro do débito usam a mesma transação em PostgreSQL. O ID do trabalho evita duplicação na repetição.

O recurso é habilitado localmente pelo inicializador. Uma eventual implantação exige migrar o banco e atualizar API e workers antes de ativar `CONVERTER_TEAM_ENABLED` ou disponibilizar o plano. Para suspender o piloto, pause novas ativações e novos trabalhos, conclua os que estiverem em andamento e desative o recurso na API e nos workers atualizados. Mantenha o schema e os débitos para permitir retomada. O downgrade estrutural recusa descartar versões de equipe, vagas ou consumo existentes.
