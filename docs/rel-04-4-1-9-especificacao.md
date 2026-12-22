# REL-04.4.1.9 · EXP-046I · Conservação de movimentos reconhecidos

Contrato incremental de 21/12/2026 sobre 104c3c5. Complementa [CF-01 a CF-11](financial-contracts.md). Free e PRO compartilham este percurso. CF-12, cobertura física, classificação contextual, armazenamento permanente e autorização de incorporação ficam fora.

## Decisão anterior à implementação

O leitor entrega lançamentos de uma grade verificada após separar os controles. Essa autoridade acompanha cada ocorrência até o pipeline, mesmo quando o documento precisa de revisão. Dados tabulares mistos e o restante do legado ainda dependem da classificação existente. Uma direção de crédito ou débito descreve o sinal. Mesmo com número de documento, não prova sozinha que a linha seja uma operação. Manter as convenções da base nas entradas mistas. Não ampliar a gramática.

Congelar os atributos antes de normalizar. Reservar por sequência a identidade dentro da análise. Uma decisão de exclusão só é admissível em um candidato ainda misto. Aplicar essa decisão uma vez, conferir as duas projeções independentemente da ordem e confrontar o estado a gravar com a mesma referência. Na revisão, os comandos autorizados definem outra versão. Um novo histórico não autoriza nova seleção por texto. O verificador não reinterpreta a fonte nem lê novamente os bytes de produção.

A sonda da EXP-046F usava aprovação global ou, em uma grade, nome do leitor, página, linha, documento e posição de todas as ocorrências. Na reexecução em C, S1 deixa Q9 com três e S2 recupera a quarta sem remover a revisão. Os dois recortes preservam as sequências de A. Substituir a dependência daquele layout pela declaração do leitor. Evitar a solução S1, comprovação só por líquido, comparação de duas saídas derivadas entre si e importação de statement_controls. A primeira perde Q9, as duas seguintes aceitam perda compensada e a última traz decisões de classificação fora desta entrega.

## Propriedades e critérios de aceite

Cada linha identifica motivação e escopo, proteção, ensaio e evidência exigida, limite e condição de aprovação. Os testes permanentes estão em `backend/tests/test_movement_conservation.py`. A matriz diferencial, os arquivos sintéticos e as injeções ficam no laboratório local da EXP-046I.

| ID | Risco e escopo | Mecanismo | Ensaio e evidência de aceite | Limite |
|---|---|---|---|---|
| CS2-01 | Descarte após leitura | Referência por sequência física antes da seleção | Q13 em C+S2 com quatro linhas e documento 004653 na página 2 | Q2 já chega incompleto |
| CS2-02 | Duas linhas iguais viram uma | Identidade individual e visita única por projeção | M2 aumenta a contagem em um e substituição repetida falha | Identidade local à análise |
| CS2-03 | Líquido esconde perda dupla | Ocorrências, brutos e líquido assinado | M1, Q12 e Q16 mantêm o par. Remoção dupla impede publicação | Não prova completude do leitor |
| CS2-04 | Alteração ou troca de vínculo | Comparar centavos, data, descrição, referência, posição, página, linha, regiões, conta, moeda e bloco quando disponíveis | M9 e M10 barram trocas inclusive sem delta no líquido | Sem inventar campos ausentes |
| CS2-05 | Fonte e saída compartilham mutações | Congelar valores e vínculos aninhados. Separar autorização e projeção | Alterar a lista original ou a conta aninhada não altera o esperado | Erro comum ao leitor e à interpretação do sinal requer oráculo externo |
| CS2-06 | Revisão remove lançamento | Papel transacional independente da aprovação geral | M4 e M6, Q9 com quatro ocorrências e revisão mantida | Revisão não corrige a origem |
| CS2-07 | Controles contados como receita | Respeitar controles separados e seleção antiga de tabelas mistas | W14, I20/21, D49/54 e RH contra as bases. Nenhum controle adicional | Erros preexistentes registrados por ocorrência |
| CS2-08 | Confundir transformação com perda | Permitir normalização, posição calculada, permutação, comandos de revisão e correções OFX prévias | M3, M5, M7, M8, DELETE/REPLACE, edição, exclusão e restauração mantêm a versão ativa | Não revalidar revisão contra versão superada |
| CS2-09 | Relatório ou orientação obsoleta | Conferir prévia, relatório, metadados e totais no retorno e antes de gravar | Mutação tardia não grava. Downloads e reabertura representam a versão conferida | Gravação externa e escritor verificados por testes |
| CS2-10 | Dependência de OFX | Sequência e ID internos independentes do FITID | Vetores V2 e inventário individual de diferenças sem mudança indevida | Recortes de repetidos podem reutilizar IDs |
| CS2-11 | Perda de disponibilidade | Sem novo campo obrigatório, etapa ou restrição por nome | Comparação por formato sem recusa nova injustificada | Sintéticos sem estimativa populacional |
| CS2-12 | Entregar versão sabidamente parcial | Interromper antes da persistência, diagnóstico sem dados bancários | Injeções financeiras falham pelo erro de domínio. W13 preserva as mídias compatíveis | Incompatibilidade OFX é local ao formato |

## Qualificação e manutenção

Comparar A→K e C→L separadamente de I→K e J→L. Medir ocorrências, sinais, posições, avisos e disponibilidade. Não autorizar diferenças H6. Reserva sintética de 72 livros, semente 46194217, SHA-256 `77497c6375004a611273c649c552a36afed222956ff4299b7310f6384b818c50`, congelada antes de alterar a aplicação. Aceite exige zero falha de conservação na reserva e zero agravamento conhecido. Qualquer mudança de papel em tabela mista exige decisão e qualificação separadas.
