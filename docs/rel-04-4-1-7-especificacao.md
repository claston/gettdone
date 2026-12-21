# REL-04.4.1.7 · Preservação de evidências (EXP-046G)

## Contrato de negócio

Sobre G (d64439e), os leitores de CSV e XLSX descartam a operação e a posição e reduzem Tipo à direção. P26 e P27 são idênticos após essa projeção. O mesmo corte permite promover uma compra a fechamento. A competência abreviada e a exigência de sucessor posterior ao dia da abertura impedem reconhecer posições válidas. Uma referência isolada pode ainda vetar uma reabertura mesmo havendo dois limites independentes.

O contrato aplica-se aos registros efetivamente lidos. Extração, edição, incorporação e identidade bancária continuam separadas. Mantêm-se [CF-01 a CF-11](financial-contracts.md), [CFM e PC](rel-04-4-1-especificacao.md), [ICF](rel-04-4-1-2-especificacao.md) e [CCF](rel-04-4-1-4-especificacao.md). As colunas de vínculo abaixo seguem a ordem CCF/ICF/CFM/PC. A última coluna identifica o ensaio e a condição de aceite, com valores em centavos.

| PEC | Vínculo | Problema e evidência | Autoridade e transformação permitida | Limite | Ensaio e aceite |
|---|---|---|---|---|---|
| 01 | 08/01/02/04 | Tipo bruto descartado | Leitor retém o texto e resolve direção em separado | Direção sozinha não prova compra | L1/L2, naturezas distintas |
| 02 | 03/02/03/07 | Comércio com histórico de controle | Operação documental impede corte por rótulo | Sem inferir sinal da compra | P26/P27, −3000 e −1500 |
| 03 | 01/02/03/07 | Saldo adjacente perdido | Leitor conserva posição da linha para conferir delta | Não imprimir fechamento por essa célula | P13, −8000 e posição 2000, sem limite |
| 04 | 09/04/12/06 | Campo vazio, desconhecido ou conflito | Preservar pista, confrontar declarações e posições | Desconhecido não vota | X, conflito material interrompe |
| 05 | 11/05/07/05 | Exclusão circular | Conservação confronta corte com origem imutável | Não prova cobertura anterior | Mutação de compra bloqueada |
| 06 | 06/07/03/07 | Falso saldo por coincidência | Comércio ou delta sustentado impede exclusão | Referência isolada não decide | Z7 e F00, manter crédito |
| 07 | 07/03/06/02 | Dupla contagem ou resumo divergente | Escopo e parcelas ou declaração de resumo, comparar sem ajustar | Um valor igual sozinho não decide | I20/I21, 2687. Soma0, aviso |
| 08 | 04/02/03/07 | Abertura parcial ou terminal | Posição contextual autoriza projeção a partir do limite | Sem inventar início global | P32, Y11, J4, sequência exata |
| 09 | 05/02/05/06 | Competência e virada de ano | Validar mês/ano impressos com data e ordem | Não completar data do movimento | L8/L9, −5500 e fim 4500 |
| 10 | 06/07/03/07 | Reabertura numerada | Comparar inclusão e exclusão entre posições externas | Sem escolher por resíduo ou subconjuntos | RE-04, 14 arquivos com índices 2,3,6 |
| 11 | 09/04/12/06 | Duas sequências possíveis | Suspender se evidência não discrimina | Sem nova interface | U, F sem operação e W06/W09 interrompidos |
| 12 | 14/06/08/09 | Restrição de formato ou controle incorreto | Preservar movimentos inequívocos com aviso, restringir só saída inviável | Dúvida sobre a sequência afeta todas | W13, CSV e XLSX disponíveis |
| 13 | 11/05/07/05 | Troca compensatória | Preservar identidade, ordem física, conta e origem | FITID não é identidade interna | Conservação, nenhuma troca |
| 14 | 15/11/10/08 | Versão entregue diferente | Conferir prévia e relatório antes da gravação | Edição cria versão legítima | Persistência, restauração e OFX iguais à versão |
| 15 | 13/10/09/10 | Estruturas repetidas | Variar observações sobre mesma razão e comparar projeções | Reserva do implementador | PE01–16, dois formatos e ordens |
| 16 | 12/09/11/10 | Regressão entre produtos | Reutilizar validação e comparar com oráculos congelados | Sem mudar H6 ou leitores da #737 | Histórico, 90 PDFs, 170 revisões e vetores V2 |

## Desenho interno e falsificação

Acrescentar uma projeção transitória às ocorrências, manter a classificação compartilhada e os acumuladores locais. Testar duas hipóteses somente onde um intervalo conhecido puder discriminá-las. Conservar os padrões históricos de total datado após parcelas e subtotal entre operações. Rótulo isolado ao fim de um par sem declaração, direção ou posição discriminante pode ser outra compra. Suspender nesse caso. Divergência só de controle mantém os lançamentos com orientação de conferência.

Congelar antes da correção os pares da EXP-046E, os manifestos principal e de reserva da EXP-046F e a estratégia de composição. Comparar por índice, data, centavos, texto, referência, limites e avisos. Repetir com outras sementes e estruturas reservadas. Não contar recusa como acerto automático. O conjunto adversarial não estima frequência comercial. R44-01, otimização de duplicatas e separação definitiva permanecem fora do escopo.
