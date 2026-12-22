# REL-04.4.1.11 · Identidade de ocorrência na revisão

Especificação incremental de 21/12/2026 para [CF-02, CF-07 e CF-08](financial-contracts.md) e [CS2-02/04/08/09/10/12](rel-04-4-1-9-especificacao.md). O contrato começa com a versão que o usuário pode revisar. A cobertura de páginas e a classificação inicial precedem a conservação S2. A validação de saldos e a publicação dos arquivos usam a versão autorizada pela revisão.

## Decisão

A conservação permite permutar as projeções sem perder ocorrências. O editor resolve a linha na prévia e usa a mesma posição para o relatório, inclusive na conciliação por conta e nas posições recalculadas. Na reprodução J01, inverter apenas o relatório permitiu excluir em outra conta um lançamento de mesmo valor e histórico. Resolver só o alvo nas duas listas deixaria os cálculos posicionais vulneráveis. Antes do primeiro comando de linha, exigir correspondência ordenada da versão inteira que ele vai transformar. Não reordenar por similaridade. Manter a conferência de conjuntos na conversão, a consulta passiva e o download sem comandos independentes dessa restrição.

A análise e a sequência de origem determinam o identificador interno dos lançamentos extraídos. Inserções podem ter identificador próprio e compartilhar a sequência da âncora com outra subsequência. A versão atual inclui os excluídos. O comando de restauração informa os dados a repor. O contrato posicional antigo usa `row_N` na ordem da versão, com as evidências disponíveis. Uma representação antiga sem relatório independente usa a própria prévia. Sem identificadores ou proveniência, não se pode reconstruir a história de duas cópias indistinguíveis.

## Critérios anteriores à implementação

As provas permanentes em [test_review_identity.py](../backend/tests/test_review_identity.py) partem de lançamentos sintéticos conhecidos. As relações MI especificam o que deve permanecer invariável ao transformar essa entrada.

| Requisito | Decisão e prova esperada | Limite |
|---|---|---|
| IR-01 | Resolver o ID único na versão carregada. MI-07 altera só o alvo | Escopo da análise |
| IR-02 | MI-01 aceita permutação conjunta. MI-02 recusa permutação unilateral antes da edição | Vale onde a posição é compartilhada |
| IR-03 | MI-03 acrescenta cópias iguais com IDs distintos e exclui só uma. Recusar IDs duplicados | Sem deduplicação financeira |
| IR-04 | MI-04 usa duas contas com o mesmo lançamento. A outra conta preserva valores, ID e vínculo | Conta original precisa estar disponível |
| IR-05 | MI-07 compara data, valor, texto e estado antes da mudança. Aceitar os novos dados autorizados | As demais validações de edição continuam vigentes |
| IR-06 | MI-02 recusa divergência de conta, sequência, subsequência, página, linha, região ou referência | Não inventar evidência ausente |
| IR-07 | MI-08 recusa correspondência incompleta ou ambígua com erro de domínio antes de escrever | Sem recuperação por aproximação |
| IR-08 | MI-08 compara versão, recibos e arquivos byte a byte após recusar o lote | Não cobre falha de disco durante publicação aceita |
| IR-09 | MI-05 exclui e restaura. MI-07 edita depois de inserir, excluir e reabrir | Recalcular totais e posições conforme CF-07 |
| IR-10 | MI-06 reabre a versão persistida. Exercitar posição legada e ausência de relatório independente | Sem reparar versões antigas incorretas |
| IR-11 | MI-04 repete o FITID recebido em contas independentes. Usar identidade interna | FITID V2 pode mudar após edição |
| IR-12 | MI-06 usa os comandos atuais Free e PRO. Manter versão, repetição idempotente e recusa de versão obsoleta | Sem etapa ou campo adicional |

A versão é lida sob a proteção do adaptador. O armazenamento local mantém o bloqueio existente. O PostgreSQL já exige projeções iguais na entrada, forma ambas a partir das mesmas linhas e controla versões na transação. O worker produz a análise que o PRO reabre. Uma recusa da nova verificação deve anteceder recibos, alterações de metadados e arquivos. Não há autorização para corrigir retroativamente análises nem para voltar a importar arquivos já entregues.

## Implementação e evidência

Em [ReviewCommandService.apply](../backend/app/application/review_commands.py), depois de tratar repetição e versão obsoleta, `_review_index` confere as listas uma vez e guarda a posição por ID. O pareamento inclui os campos de origem e os dados financeiros anteriores à edição. Posições calculadas e estados de conciliação podem ser derivados novamente. A inserção atualiza as posições deslocadas. O custo inicial é linear no tamanho da versão e a busca por ID tem custo médio constante. A inserção numa lista continua linear.

Um ID estável que também endereçaria outra posição por `row_N` é ambíguo. Sem ID, duas projeções exigem evidência correspondente e distinguível na mesma posição. A verificação de cópias indistinguíveis serve apenas para recusar a operação. Nenhuma linha é eliminada ou escolhida por semelhança. Uma lista explícita incompleta difere da ausência histórica de relatório. A consulta passiva não repara uma versão salva incorretamente.

Na reprodução sintética sobre a base `104c3c5` e a S2 `88c801f`, as 12 edições ou exclusões com permutação unilateral por versão divergiram entre prévia e relatório. Os 12 controles de cada versão passaram. Com a verificação, as 12 operações inconsistentes foram recusadas e os 12 controles continuaram disponíveis. O teste HTTP compara a versão gravada, o relatório e os três arquivos antes e depois da recusa. O ciclo de duas contas verifica valores e vínculos após cada nova leitura.

Os [testes S2](../backend/tests/test_movement_conservation.py) exercitam o débito de R$ 13,67 com os históricos “SALDO INICIAL” em CSV e “SALDO ANTERIOR” em XLSX. No ensaio HTTP complementar, Free e PRO preservaram o crédito de R$ 31,07 após editar o histórico para “SALDO INICIAL” em ambas as mídias. Excluir e restaurar a linha manteve abertura e fechamento desconhecidos. O crédito voltou ao OFX com o FITID original após restaurar o histórico.

Uma alteração igual nas duas projeções antes da leitura ou uma adulteração posterior ao comando exige outra fonte de evidência. Avaliar separadamente versões históricas incorretas, inclusive caches e saldos já armazenados, antes de propor qualquer recuperação. A reimportação de históricos que parecem saldos ainda pode ser recusada. A validação de identidade não amplia a cobertura documental nem muda o FITID.
