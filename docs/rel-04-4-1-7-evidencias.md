# EXP-046G · O que mudou antes de excluir um lançamento

## Parecer

A classificação tabular deixou de perder compras em RE-01 e RE-02 e de inventar créditos nas duas manifestações de RE-03. Os sete pares RE-04 voltaram a converter. A rodada sustenta uma nova avaliação independente da #738. A decisão de integração continua pendente. A composição com a #737 é apenas local e a perda anterior à leitura em R44-01 continua fora deste escopo.

[Especificação](rel-04-4-1-7-especificacao.md) · [Matriz PEC](rel-04-4-1-7-rastreabilidade.csv) · [Geração](rel-04-4-1-7-geracao.md) · [Contraprovas mínimas](rel-04-4-1-7-contraexemplos.csv) · [Testes](../backend/tests/test_tabular_evidence.py)

## Referências reproduzidas

| Referência | Commit | Árvore de backend/app |
|---|---|---|
| A · base efetiva | `104c3c5029b9e92b866d9ff6855efd337c6edf9d` | `046712c141c2b305e8c6fef88926214ed9a6481f` |
| B · EXP-046 | `4eaaf442807571e79a74b9c305da62258f3af2fc` | `5921db171f5c49f7af8dbdae5498e791329a4083` |
| C · #737 | `232deb4bc537682ad8cb574d44171e17eaafb6ae` | `1dac199539b64b7a3a58ec7f4028366963afb43b` |
| D · B com C | `06a750eb85178a242108e8a87aa8543b7427854e` | `b994832cc9dcb9663d5aa848765dd59ffd5aef41` |
| E · EXP-046B | `f20ae05b261b889c783b6811ba0717773838d025` | `951974b4e484ef61fd0211ba3142977a620b89a9` |
| F · E com C | `ece703257392d9d1dee818d4c6b2b2882f6db41f` | `25c6173c288dcb7132e1c541b3b121bdeebee154` |
| G · EXP-046D | `d64439e663cef4d5295ef3e03cf2e963702fe8ae` | `fca496921c82e52e868d04c41f8d3636f3c63071` |
| H · G com C | `7384c0b2c83fc2a39fc90e34ea0a58bff17cccd2` | `d5a29b10f21bb59ce8e0fbb62c8448e4ca80c862` |
| I · EXP-046G | `019a1e4b6a15a172c533602648554ce4e2b160ba` | `de474badf624d08c217742592fffa58e5a149a3f` |
| J · incrementos de I sobre H | `839fe50fec17aaebe537062c4a2ef2e52df90134` | `7b23a74f1716258edbacc877bc1a8b02f8216b17` |

As composições D, F, H e J são locais. J recebeu os incrementos funcionais sobre a resolução anterior de H em worktree destacada. A base é o ancestral comum confirmado no Git e no GitHub. O commit 5957832 dos comparadores anteriores tem a árvore funcional de G. A entrega documental posterior mantém a árvore de I.

## Autoridade da evidência

Em G, a primeira perda ocorre na construção de NormalizedTransaction pelos leitores. Tipo torna-se apenas direção e presença de direção. Operação e Saldo desaparecem. O primeiro PIX de P26/P27 identifica o documento 0004. Na segunda linha, data, histórico TOTAL e valor −15 são idênticos. A captura de G devolve candidatos iguais. I mantém COMPRA CARTAO e posição 70 em P26, RESUMO e posição 85 em P27. A posição anterior é 85. A contraprova L1/L2 troca somente Tipo, sem a coluna Saldo.

A projeção transitória retém o texto bruto de Tipo e Operação e a posição opcional, inclusive o estado de valor inválido. Campo desconhecido conserva o texto sem atribuir papel. Contradições entre naturezas reconhecidas são distintas de uma coluna vazia. O mapeamento auxiliar não amplia os aliases de Valor. A referência conserva zeros observáveis. O registro mantém sequência, data, descrição, conta e origem já disponíveis. Não há nova tabela, cópia dos bytes ou serialização dessas células no resultado do cliente.

Uma operação comercial reconhecida impede o corte. Um resumo declarado pode divergir das parcelas. A conferência de seleção recusa descartar comércio ou reinserir controle declarado, mesmo com quantidade, papel e total internamente coerentes. Nos casos sem declaração, o texto completo e as observações independentes continuam essenciais. A guarda não é um segundo classificador e não prova cobertura anterior ao leitor.

A data impressa limita mês e ano de qualificadores. A ordem contábil considera dias coincidentes e listas decrescentes. Abertura parcial não cria posição inicial global. Para o reinício numerado entre um fechamento verificado e outro limite externo, compare o saldo anterior mais a cauda com a mesma soma incluindo o valor disputado. O motor só separa o controle quando a leitura como movimento é incompatível. Valor zero, falta de limite ou contradição material impedem seleção por essa prova. A verificação é local, sem procura de subconjuntos. Z7 exige incluir a ocorrência referenciada antes do reinício.

## Resultados por mecanismo

| Caso | G | I |
|---|---|---|
| P26 / P27 | Ambos com um débito, −15 | Compra com dois débitos e −30, resumo com um e −15 |
| P13 | Dois débitos, −40 e BALAMT −40 | Três débitos, −80 e posição auxiliar +20. Nenhum BALAMT ou data de fechamento fabricados |
| L8 / L9 | L8 com +30 e fim 130, L9 correto | Ambos com −55 e fim 45 |
| P32 | Posição de 85 adicionada | PIX e saque, −55 e fim 45, sem abertura global |
| R0561, R0841, R1261, R2031, R2241, R2451 e R2661 | 14 recusas | Índices 2, 3 e 6 nas duas mídias. Finais −440,19, 619,79, 796,43, 52,94, −374,73, 406,57 e −192,26 |
| I20 / I21 | 26,87 | 26,87, sem contar o agregado |
| P22 / P23 | Posição auxiliar contraditória perdida | Quatro movimentos, −20, fim 80 e aviso. A coluna do saque indica 20 após 120 − 40. Excluídos do escore |
| Soma0 | Resumo incorreto contado como débito | Movimento de −17, fim 33 e aviso sobre controle divergente |

### EXP-046F · mesmo oráculo, mesmos bytes

O acerto automático exige sequência física de data, valor assinado, referência e índice, líquido, fechamento ou ausência dele e aviso de lacuna quando aplicável. O texto foi comparado separadamente e coincide em todos os acertos. Controles separados medem a ausência no fluxo de movimentos, sem provar cada subtipo. A reserva de 24 é distinta dos 241. Outros recortes se sobrepõem.

| Indicador | G | I |
|---|---:|---:|
| Corretos / 241 decidíveis | 61 | 241 |
| Aceitos com erro | 100 | 0 |
| Preservados / 1.267 | 603 | 1.267 |
| Perdidos em aceitos | 88 | 0 |
| Inventados | 92 | 0 |
| Retidos por recusa | 576 | 0 |
| Controles separados / 903 | 191 | 903 |
| Recusas evitáveis | 80 | 0 |
| Reserva correta / 24 | 12 | 24 |
| Reserva com aceitação errada | 12 | 0 |
| Ambiguidades interrompidas, primeira rodada / 6 e reserva / 8 | 0 e 0 | 6 e 8 |
| Contradições interrompidas / 4 | 0 | 4 |
| Resumos divergentes com aviso / 2 | 0 | 2 |
| Controles permanentes preservados / 55 | 55 | 55 |

Em G, 28 arquivos tiveram perdas e inserções simultâneas, sem identificar uma substituição um a um. Em 64 aceitos com perda não havia divergência de saldo registrada. Em 76 dos 100 aceitos errados faltava esse sinal. Em I, nenhum desses eventos. Duas lacunas exigem orientação mesmo com sequência correta. A aferição principal alcança prévia e relatório. Downloads foram lidos no recorte HTTP. O universo dirigido não estima prevalência comercial. Os 241 acertos do protótipo T caíram para 14/24 na reserva e 50/55 no histórico. O ganho de I sobre essa referência aparece nos contrastes adicionais.

### Compatibilidade e limites

- Na EXP-046E, o comparador histórico por datas, valores, referências e texto da projeção normalizada passou de 726 para 762 acertos em 1.234 arquivos, sem perda de acertos prévios. Houve 28 transições de recusa para acerto, oito de sequência divergente para acerto e duas para diferença somente textual. Restam 240 recusas, 91 diferenças de texto, três de referência e 138 de sequência. Das últimas, 44 pertencem à família de intenção ambígua e 58 à contraditória. Na família A persistem 34 tabulares e dois PDFs. Totalizações por categoria, texto livre, documento em resumo e abreviação do próprio rótulo carecem de contrato adicional. D22, D33, D37 e D44 continuam divergentes. Colunas separadas ou Valor vazio também limitam o upload. Esses casos permanecem identificados para decisão, fora do ganho declarado.
- As 70 sondas anteriores mantêm os resultados da referência, incluindo oito ambiguidades e seis limites de OFX literal. As 18 provas reservadas da EXP-046B passaram na suíte. A EXP-046C mantém 132 sequências corretas, 13 divergências herdadas e três recusas em 148 arquivos. Nas 71 contraprovas são 56 correspondências e 15 interrupções. Sem mudança individual na comparação do histórico G/I ou H/J.
- W13 preserva os dois débitos e restringe somente OFX pela codificação. W14 fecha em 121,87. Y05 e Y11 fecham em 55,41 e 76,41. Z7 conserva quatro movimentos, 0456, líquido 84,62 e fim 131,82. J4 mantém dois lançamentos e fecha em 49,21. W06, W09, N2 a N6 e K1 continuam exigindo esclarecimento. Não há interface de arbitragem. Um campo indispensável ausente permanece erro de entrada.
- O percurso HTTP local comparou prévia, relatórios, downloads, worker e reabertura. Em I, 36 de 39 sondas iniciais chegaram ao worker e todas reabriram. W06, W09 e F02 pararam com 400. As verificações adicionais de P22, P23 e Soma0 confirmaram orientação comum. I01 recuperou os identificadores após edição, exclusão e restauração. J preservou os quatro percursos PDF auditados. As diferenças de tempo interno foram excluídas da comparação de conteúdo.
- Nos 176 cenários históricos, 175 hashes distintos, A/I, G/I e H/J não têm diferenças financeiras. A matriz HTTP precedeu apenas o aviso auxiliar tabular, inaplicável a esses PDFs. Houve reexecução da projeção interna na árvore final. C/J preserva dez ocorrências adicionais e cinco identificadores distintos sem perda nas seis entradas Q9, Q11, Q12, Q13, Q15 e Q16. Em Q13 foram quatro movimentos, créditos 79,17, débitos 13,67, líquido e fim 65,50, com TED 004653 na segunda página. Q2 mantém o limite conhecido de cobertura. Nos três originais locais autorizados, 5, 4 e 48 movimentos e 57 FITIDs distintos na reimportação. Os demais diagnósticos privados têm somente evidência histórica.
- H6 em I/A e J/C verificou 90 PDFs e 170 estados de revisão por composição, sem diferença direta ou nova aprovação. A referência congelada efetiva foi `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`, árvore `b9ae7c48c668dafa2be4a77765db97c79335acf5`. As 119 diferenças herdadas por execução mantiveram os hashes `b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd` e `9cdc81b956ad661e561f9666757f3c0b70b1cfce9455f56be7835327f1764dd1`. FITID V2, vetores, comparadores e tolerâncias inalterados. Reimportar uma versão anteriormente incorreta exige conferir o destino. A REL-03.6 confirmou 24 leituras internas equivalentes, dez aceites estritos e 14 restrições herdadas.

## Custo, mutações e reprodução

A diferença de aplicação para G é de nove arquivos, 295 linhas acrescentadas e 25 removidas. A suíte dirigida passou de 208 para 262 itens antes dos 20 itens de identidade. Os 54 adicionais consumiram 2,569 s somados no JUnit direcionado. A caracterização inicial registrou 35 falhas em 37. A reserva e as contraprovas descobriram as falhas intermediárias descritas no roteiro de geração. Para repetir, execute os módulos test_movement_conservation, test_classification_integrity, test_contextual_classification, test_tabular_evidence e test_ofx_identity com o pytest do ambiente virtual.

A guarda bloqueou 20/21 mutações históricas nas sondas originais. M13 remove uma verificação redundante e M22 é a permutação de controle fora do denominador. Em 20 mudanças isoladas da política, 14 alteraram algum resultado do oráculo em 143 CSV e cinco acionaram também a guarda. As seis sem diferença observada abrangem virada com mês anterior, posição declarada em um ramo, prefixo, reinício do subtotal, âncora negativa e referência. Não se infere equivalência desses mutantes. A guarda limita cortes incompatíveis com a origem. O oráculo independente de geração verifica o significado. Nenhum substitui revisão independente.

Medianas entre seis perfis, em ms. Cada perfil teve aquecimento e medianas de cinco medições de classificação, sete de conferência das duas projeções e três do pipeline. O pico indicado é o maior do perfil Python com tracemalloc, em execução separada. Carga concorrente local impede atribuir toda a variação à alteração.

| Movimentos | Classificação G / I | Conferência G / I | Pipeline G / I | Pico G / I em bytes |
|---:|---:|---:|---:|---:|
| 100 | 0,324 / 0,403 | 0,236 / 0,314 | 35,589 / 43,424 | 296338 / 298888 |
| 1.000 | 2,457 / 5,287 | 3,430 / 3,364 | 241,324 / 238,747 | 2875579 / 2906393 |
| 10.000 | 30,853 / 28,114 | 21,330 / 26,368 | 1391,634 / 1503,374 | 28298874 / 28604536 |

Aos 10 mil, o pipeline variou +8,0% e o pico +305.662 bytes. A sonda de conflito terminal levou 33,2 ms em I e interrompeu a sequência. G aceitou em 20,1 ms. As varreduras usam espaço proporcional às linhas e aos controles. Os perfis incluem pares compensados, valores repetidos, históricos ambíguos e longos, múltiplos meses e fronteiras frequentes. Os pares evitam a conciliação quadrática já conhecida. Não foi medida a carga de 10 mil lançamentos sem par.

## Validação da entrega

A seleção por impacto apontou 47 módulos e não vinculou sozinha a seleção e a persistência. A TIA intermediária chegou a 118 módulos e 1.981 passes. O runner sequencial definitivo com PostgreSQL local concluiu 7.119 passes em 1.664,40 s, quatro saltos, dois xfails e três avisos. O primeiro início foi interrompido em 15% para incluir a verificação da posição auxiliar. Os xfails conhecidos são data ISO na linha genérica e escolha da coluna de débito zerada. Dos saltos, OCR real e edição concorrente passaram separadamente. Os outros dois opcionais da Central falham nos mesmos seletores em I, A e B, com hashes iguais das telas e dos testes. Os seis testes com PostgreSQL, Central, PDF, workspace, 521 testes PRO, build, tipos, Ruff, navegação e UTF-8 passaram. ESLint terminou sem erro, com três avisos de variável não utilizada.

Por HTTP real em loopback, POST /convert e GET /report/{analysis_id} retornaram 200, relatório inexistente 404 e POST /analyze 405, como na referência. A validação positiva usou a rota vigente. A verificação inicial de H6 recusou uma árvore com documentação em edição. A execução limpa em I e J passou sem relaxar o critério.

## Reversão

Reverter os incrementos PEC em ordem inversa na branch de trabalho e repetir os comparadores. Não há migração, alteração dos dados já incorporados ou reprocessamento retroativo. Uma reversão reabre os três riscos financeiros e as recusas anteriores. Não liberar automaticamente a versão anterior.
