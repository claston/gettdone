# EXP-046D · REL-04.4.1.4 · Evidências de classificação contextual

## Parecer executivo

A correção elimina os dois bloqueadores financeiros reproduzidos em E. As duas reaberturas deixaram de gerar crédito e o movimento 0456 voltou à posição correta em todas as saídas verificadas. A mesma política resolveu os agregados datados comprováveis de R461-03. Os PDFs agrupados com colunas concorrentes de R461-04 agora interrompem a publicação. O resultado justifica uma nova avaliação independente da #738. Não constitui aprovação de integração.

O principal limite continua na interpretação anterior à classificação. Persistem 13 divergências de sequência na amostra de 148 arquivos e cobertura incompleta em Q2 na composição. A proteção também depende de testes para mutações realizadas depois da última verificação. O ganho de cobertura tem custo mensurável em históricos que começam como controles.

Consulte a [especificação anterior ao código](rel-04-4-1-4-especificacao.md), os [15 requisitos rastreados](rel-04-4-1-4-rastreabilidade.csv), os [219 arquivos sintéticos](rel-04-4-1-4-cenarios.csv), as [injeções](rel-04-4-1-4-mutacoes.csv), o [guia de geração](rel-04-4-1-4-geracao.md) e os [testes permanentes](../backend/tests/test_contextual_classification.py). Na tabela de arquivos, os valores são centavos assinados em ordem. A situação compara data e valor de cada ocorrência. Limite ausente não significa zero. Na tabela de injeções, um traço indica que o oráculo HTTP específico de U não foi aplicado ao caso M.

## Diagnóstico causal e comparação em reais

Os arquivos preservados foram executados em A e E antes do código funcional. O histórico integral, o tipo declarado, a sequência, o documento e a data estavam disponíveis antes da classificação. O erro já aparece na lista de exclusões. Exportadores e persistência propagam essa lista.

| Entrada CSV e XLSX | Ocorrências E → G | Líquido E → G | Fechamento E → G | Sequências publicadas em G |
|---|---|---|---|---|
| Y05 | 4 → 3 | 84,62 → 8,21 | 131,82 → 55,41 | 2, 3, 5 |
| Y11 | 3 → 2 | 105,62 → 29,21 | 152,82 → 76,41 | 2, 3 |
| Z7 | 4 → 4 | 161,03 → 84,62 | 208,23 → 131,82 | 2, 3, 4, 6 |

**RC-01 e R461-01.** A abertura de 47,20, o PIX de 37,21 e a tarifa de 8,00 deixam 76,41. Em Y05 a competência escrita não cabia na regra de rótulo. O registro 4 entrava como crédito e o saque de 21,00 era descontado da posição duplicada. Em Y11 a abertura literal falhava porque o algoritmo exigia um movimento seguinte. O mês final pode estar vazio. A e G concordam nos três documentos da tabela. Também exercitamos início qualificado, período vazio com par, ordem decrescente, mudança de dia, limite interno sem abertura inicial e posição diária.

**RC-02.** A primeira decisão errada de E excluía o crédito 0456 do registro 4 por igualdade com 76,41, rótulo qualificado e existência de uma abertura seguinte. Não exigia que o valor dessa abertura corroborasse a decisão. O registro 5, também no primeiro dia do mês, perdia a mudança de competência na comparação com o vizinho. Entrava como +152,82. Trocar 4 por 5 preservava a contagem, alterava o líquido em +76,41 e ainda introduzia um literal de controle que impedia a volta do OFX. Em G a lista é +37,21, −8,00, +76,41 e −21,00. Créditos de 113,62, débitos de 29,00 em magnitude. A abertura de 152,82 confirma a inclusão. A TED simples de `same_day` isola a segunda decisão da interpretação do rótulo.

**Por que a falha passou.** A conservação conferia os movimentos autorizados pela classificação. Uma exclusão semanticamente incorreta podia chegar com índice, valor e motivo internamente válidos. Os 111 testes separavam série, referência, reabertura e coincidência. Faltava cruzá-las com posição seguinte, mesmo dia e período terminal. Os comparadores documentais protegem um corpus de PDFs e revisões que não contém essas fronteiras tabulares. Não há evidência de que a conversão de caracteres ou a gravação tenham originado RC-01 ou RC-02.

## Decisão e fronteiras

A alternativa B da especificação usa contexto delimitado em `statement_controls`. Ampliar apenas o vocabulário deixaria a troca de Z7 intacta. Enumerar interpretações exigiria decidir entre subconjuntos sem evidência documental. O classificador percorre índices na ordem contábil quando o documento é monotonicamente decrescente, mantém as sequências físicas e separa os rótulos integrais em uma tabela esparsa. Observa o mês anterior ao dia inteiro e a direção declarada. Calcula uma única cauda contínua até o fechamento impresso e os acumulados do período em decimal. Não procura combinações de lançamentos para ajustar o saldo.

- Uma abertura intermediária ou terminal precisa de evidência temporal ou estrutural compatível e continuidade quando há posição conhecida. Com um fragmento delimitado por lançamentos identificados, Y10 usa a posição local para o trecho seguinte sem inventar abertura global. Uma lacuna explícita entre fechamento e reabertura mantém os movimentos, suspende a validação global e pede revisão em J1 e J2. J0 contínuo ficou sem o aviso. J4 foi recuperado com líquido 29,21 e fechamento 49,21.
- Uma referência isolada não comprova série. A exclusão de uma reabertura numerada exige par qualificado, numeração consecutiva de mesma largura, ausência de tipo de lançamento e limites compatíveis. G04 protege o par autêntico. Uma posição final independente pode comprovar a inclusão de uma ocorrência tipada. Complementos comerciais e caracteres não latinos permanecem na evidência.
- **R461-03.** O problema também nasce na classificação da tabela mista. A ausência de saldo inicial encerrava a análise antes de considerar parcelas. O critério para retirar um agregado é próprio. Exige rótulo integral, sem tipo ou documento de lançamento, ordem coerente e soma exata da seção ou período. Subtotais reiniciam a seção. Uma reabertura reinicia o período. Há verificação de créditos, magnitude de débitos e total geral. I20 e I21 voltam de 53,74 e 57,94 para 26,87, inclusive sem abertura. Datas isoladas, aproximações e palavras em históricos compostos não bastam. A regra não generaliza todos os totais comerciais ou tabelas sem data.
- **R461-04.** Na representação agrupada de um PDF, uma data, um histórico com quantia, um valor destacado e outro registro destacado na mesma página admitem colunas concorrentes. O exemplo pode vir depois. A verificação também considera sinal, vários tokens, complementos e abertura incerta. V0–V8 param com página e conflito. Não se reconstruíram coordenadas ou blocos ausentes. As divergências anteriores à captura continuam separadas.
- **R461-07.** O conjunto de motivos de exclusão é fechado. A versão entregue vincula também banco, agência, conta, tipo e indicação de segurança disponível após a análise. A conferência anterior à gravação rejeita deriva. A captura continua independente das projeções. Uma edição autorizada produz outra versão. Identidade de ocorrência e FITID têm finalidades distintas.

Não há alteração de esquema, migração, parâmetro obrigatório ou novo serviço. A orientação para distinguir saldos pede uma versão que separe as linhas e evita mandar criar referências. No PDF informa página e campos concorrentes. O aviso de intervalo explicita a possibilidade de faltarem lançamentos e pede conferência dos totais. O erro de integridade interrompe a conversão e orienta contato com o suporte. Não há promessa de recuperação nem ação de revisão inexistente.

## Experimento generativo e TDD

O gerador determinístico cria primeiro o extrato em centavos, depois intercala observações e escolhe CSV ou XLSX. Compara movimentos físicos, sinais, documentos, histórico original, multiplicidade, totais brutos e líquidos e limites conhecidos nas duas projeções. A entrada ambígua ou contraditória deve produzir conflito localizado. A campanha é dirigida ao risco, com 20 estratos, 32 materializações por estrato, 320 por formato, 576 válidas, 32 ambíguas e 32 contraditórias por semente. As 640 representações lógicas de cada rodada são distintas. Nem um resultado da aplicação alimenta o oráculo.

| Execução | Semente | Aceites | Divergências válidas | Recusas de válidos | Publicações ambíguas |
|---|---:|---:|---:|---:|---:|
| E antes do código funcional | 4614 | 224 | 352 | 32 | 32 |
| Primeira correção | 4614 | 640 | 0 | 0 | 0 |
| G final | 4614 | 640 | 0 | 0 | 0 |
| G após congelar a solução | 970341 | 640 | 0 | 0 | 0 |

A semente 4614 produziu 416 falhas de expectativa antes do código, em 13 estratos agrupados em sete mecanismos. A primeira execução em E levou 29,60 s e a primeira verde 10,64 s. As repetições da mesma semente medem evolução da implementação, sem aumentar a amostra. A semente 970341 era inédita para o desenvolvimento, com o mesmo domínio. O SHA-256 do oráculo inicial é `8252b85bb6e908bfc5dc466cb0d1c510ebe727bcd6633e607cb184a970f16b2c`. Os manifestos públicos anteriores conferiram em 3.519, 11.002 e 5.789 itens e o congelamento novo em 42 itens, sem divergência.

**Sequência.** Especificação em `743c91f` e testes em `b7183bd` antes do código. A primeira tentativa usou o upload genérico para duas planilhas com colunas separadas. O contrato aplicável era o leitor operacional. Corrigimos o ponto de entrada antes de congelar as expectativas. A execução RED consolidada em E teve 63 falhas e 24 passes. O primeiro conjunto congelado passou após a implementação. As sondas dirigidas adicionais ainda expuseram cinco falhas em limites de fragmento, documento incerto e PDFs com abertura não literal. Depois, quatro de cinco novas sondas falharam em lacuna, totais por período e posição diária terminal. Essas nove falhas de testes representam cobertura adicional, sem evidência de nove regressões novas. Nenhum exemplo que passava em E regrediu na campanha congelada. Os recortes verdes passaram de 282 para 287 itens. As correções foram separadas em `4c93d11` e `5957832`.

**Economia.** O recorte permanente inclui 40 exemplos dirigidos, 13 reduções, 12 relações metamórficas com duas execuções cada e 32 verificações de fronteira. Somados os tempos dos 97 itens no JUnit focado, foram 4,172 s em G e 4,250 s em H. Os 111 itens anteriores consumiram 7,280 s e 8,618 s respectivamente. Esse custo não inclui inicialização repetida do pytest. As duas execuções completas do recorte com 20 itens de identidade OFX somaram 228 passes em cada árvore, em 18,13 s e 21,65 s. A amostra de 640 e as injeções permanecem sob demanda.

## Compatibilidade financeira e governança

Os denominadores medem cortes sobrepostos. Um documento pode existir em dois formatos, ter uma representação em mais de uma auditoria ou compartilhar FITIDs com outro cenário. A unidade da comparação financeira é a ocorrência individual sob a versão correspondente.

| Recorte | Resultado verificado |
|---|---|
| 70 da EXP-046A em G e H | 38 preservados, 16 correções anteriores preservadas e 2 agregados corrigidos. Permanecem 8 ambiguidades explícitas e 6 limites de OFX literal. |
| 18 reservados da EXP-046B | Todos passaram com as duas materializações previstas, inclusive série G04, divergência de centavo G16 e movimento G18. |
| 72 cenários da EXP-046C, 148 arquivos | 101 sequências de datas e valores preservadas, 30 corrigidas e uma recuperada de recusa, J4. Total de 132 correspondências, 13 divergências de PDF herdadas e 3 recusas mantidas. |
| 71 contraprovas adicionais | 20 correspondências mantidas e 36 recuperadas. Das 15 recusas localizadas, 14 substituem publicação divergente e uma já ocorria em E. |
| 38 transições dentro das 71 | 19 variantes em dois formatos. Dezesseis variantes corrigidas em ambos. Três ficaram em conflito explícito nos dois formatos, Y12, Z1 e Z2. |
| 176 cenários históricos | 175 hashes distintos. BN03 e BP4 compartilham bytes. Sem diferença financeira de G para B ou H para D nessa matriz. Status, campos OFX e centavos exportados também conferiram com E e F. |

**Alcance da conferência.** Em F4.pdf a sequência confere e o fechamento continua indeterminado. Em B00, B02, B06, B12, B16, C2 e C5 de OFX, a referência esperada no modelo não consta como documento recuperável. A concordância de data e valor não prova esses atributos. Os PDFs F3 e F6 já chegam do leitor Cresol com uma ocorrência. P0–P4 perdem linhas ou confundem colunas. G0, G2, G5, G6, G8 e G9 agrupados perdem −120,30 antes da seleção. Os 13 divergem em A, E e G. D8 em CSV e XLSX carece de data. B17.ofx mantém a recusa de um literal de saldo.

**Publicação.** Para Y05, Y11 e Z7 em ambos os formatos, os testes decodificaram prévia, análise gravada, relatório, CSV, XLSX, OFX e reimportação. A sequência da origem, os valores, datas, referências incluindo CHECKNUM 0456 e limites foram comparados nos canais aplicáveis. O worker concluiu as seis conversões e a reabertura preservou a prévia. W14 mantém três lançamentos, líquido 21,87 e fechamento 121,87. W13 preserva −120,00 e −20,00, com fechamento −40,00. I01 passou por edição, exclusão e restauração com líquidos de 26,88, −4,20 e 26,87 e recuperou os FITIDs. I28 aplicou DELETE, I29 aplicou REPLACE e I30 recusou correção órfã.

**R44-02 e composição.** Na matriz de 176, G teve 117 recusas, 46 indicações de revisão e 13 indicações de segurança. H teve 64, 44 e 68 respectivamente. São estados reportados pelo produto. Q2 em H ainda apresenta somente dois créditos, líquido 36,20 e segurança indevida. Esse R44-01 preexistente antecede a captura. A #737 continua com a própria restrição de cobertura. G isolada não incorpora os leitores da #737.

Em G houve 151 ocorrências de FITID. Em H foram 363 ante 353 em C. A diferença multiconjunto por documento conserva todas as anteriores, acrescenta dez ocorrências e cinco identificadores distintos históricos. Q9 e Q13 recuperam uma cada. Q11, Q12, Q15 e Q16 recuperam duas cada, inclusive os pares compensatórios. Em H, Q13 conserva +47,26, +18,24, −13,67 e +13,67, com a TED 004653 da página 2, créditos 79,17, débitos 13,67, líquido e fechamento 65,50. Nos originais locais autorizados, Bradesco, Santander e Itaú mantiveram 5, 4 e 48 movimentos e 57 identificadores distintos na volta. Os três demais mantiveram as recusas conhecidas. Não houve coleta ou publicação de material privado.

**H6 e FITID V2.** As árvores funcionais limpas de G contra A e H contra C passaram separadamente nos 90 PDFs e 170 estados de revisão. Zero diferença direta, zero nova diferença protegida. Em cada comparação contra a referência congelada foram identificadas 119 diferenças herdadas. Não se somam as duas execuções. A referência efetiva é `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b`, árvore `b9ae7c48c668dafa2be4a77765db97c79335acf5`. Os hashes dos conjuntos de diferenças congeladas foram `b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd` em G e `9cdc81b956ad661e561f9666757f3c0b70b1cfce9455f56be7835327f1764dd1` em H. Sem novas aprovações, alteração de identidade, vetores, tolerâncias ou comparadores. Um arquivo já importado com conteúdo incorreto pode exigir conferência antes de nova importação, mesmo com o algoritmo preservado.

**REL-03.6.** Requalificação local de 24 arquivos de conversão e 39 controles. Leitura interna com campos iguais e leitura permissiva em 24. Dez passaram no perfil estrito. Em 12 faltou CURDEF e em dois tabulares faltaram também os limites de período e a estrutura exigida. Resultado de leitores, campos e quantidades idêntico ao corpus anterior. O conversor não deve inventar moeda ou datas para aumentar essa aceitação.

## Disponibilidade e revisão

As oito ambiguidades anteriores continuam interrompidas antes da publicação. A recuperação automática comprovada nesses oito casos foi zero. A decisão vale para todas as saídas, pois a dúvida afeta o lançamento. Seria possível reavaliar com evidência adicional ou confirmação explícita em uma jornada futura. Esta entrega não cria essa interação.

| Caso | Evidência concorrente e decisão |
|---|---|
| W06 | Saldo inicial 100 também tipado. Após +31,07 e −4,20 há 126,87. −7,31 DEBIT pode ser débito, com fim 119,56, ou posição divergente em 134,18. A acertava a intenção sintética, com perda concreta de disponibilidade frente a A. A direção sozinha não resolve o conflito terminal. |
| W09 | Duas posições −7 com tipo DEBIT podem ser dois débitos ou limites iguais sem movimento. Sem documento ou terceiro evento, não assumir líquido −14 ou zero. |
| N2 | PIX e 20,00 no texto de saldo anterior, com −75,40 destacado. A indicação de PIX não separa as duas colunas. |
| N3 | ACERTO e 12,45 podem integrar o histórico. Não criar abertura ou escolher a quantia pelo sinal. |
| N4 | Competência destoante e LOJA enfraquecem a leitura de abertura. Não esclarecem a posição de 13,67. |
| N5 | TED com 20,00 e −75,40 admite uma troca de 95,40 no líquido. A sigla não fixa a coluna. |
| N6 | PEDIDO e 40,00 podem ser complemento ou quantia do lançamento. A posição da linha isolada não basta. |
| K1 | TED LOJA 20,00 e −75,40 reproduzem a ambiguidade mesmo sem a palavra saldo. |

**Controles de disponibilidade.** N1, K2 e K3 preservaram +350,50 e −75,40. J4 voltou a converter. J1 e J2 retornaram 200 com aviso de intervalo. A reabertura PRO de J1 manteve o aviso e J0 permaneceu sem ele. Em Y12, 000 pode ser preenchimento ou documento. Em Z1 e Z2, tipo e fechamento sem documento disputam a interpretação. As seis representações saíram de uma publicação divergente para interrupção localizada, assim como oito variantes adicionais de PDF agrupado. Nenhuma conversão correta da referência E virou recusa nos dois lotes da EXP-046C. Não há base para inferir a taxa de recusa em produção.

**Restrição de formato.** Em W13 o complemento 李 é incompatível com Windows-1252. CSV e XLSX continuam disponíveis. L2, L3 e L5 suspendem somente OFX, L1, L4 e L6 permitem OFX. I11, I12, I22, W10 e W16 ainda recusam reimportação de literal de abertura. I27 recusa a entrada. Há custo de disponibilidade, mas o gerador não autoriza escolher uma leitura quando a representação perdeu a pista essencial.

## Injeções e fronteiras de proteção

Cada módulo mutado foi carregado em processo isolado com verificação de caminho e SHA-256 da cópia. Nenhum arquivo da aplicação foi substituído. Por mutante foram executados os 111 testes anteriores e os 97 novos, sem erro de coleta. Uma asserção que falha no mutante indica detecção pelos testes. Um erro de entrada anterior ao ponto de injeção não demonstra ativação da guarda.

| Prova | E | G |
|---|---:|---:|
| Histórico, bloqueio direto | 20/21 | 20/21 |
| Inéditas, bloqueio pela guarda na sonda original | 8/16 | 10/16 |
| Inéditas, guarda em entrada que alcança a mutação | 8/16 | 11/16 |
| Inéditas, ao menos uma falha permanente | 14/16 | 15/16 |
| Inéditas, oráculo histórico HTTP | 15/16 | 16/16 |

M13 remove uma chamada sem alterar sozinho o resultado observado. Outra conferência permanece. M22 é controle adicional de permutação sem perda financeira. A conservação permite reordenar com vínculos intactos e os testes de ordem física continuam sensíveis. M22 fica fora do denominador de 21. As relações metamórficas M01–M12 da EXP-046D pertencem a outro conjunto.

| Sobrevivente de E | Risco plausível | Decisão e contraprova em G |
|---|---|---|
| U02 | Papel desconhecido autorizava perder uma TED | Validar vocabulário antes da seleção. Conservação interrompe. |
| U03 | Filtro de competência omite posição válida | A classificação já chega falsa. Publica no mutante. Testes de W14 e reabertura e o oráculo externo detectam. |
| U04 | Dois movimentos recebem papel permitido de posição | Publica no mutante. Pares, multiplicidade e oráculo detectam. Não duplicar a política semântica na conservação. |
| U11 | Adaptador retira par após a última guarda | Disco, relatório, downloads e volta divergem. Cobrir na fronteira de persistência. |
| U12 | Exportador elimina uma ocorrência ativa | CSV, XLSX, OFX e volta divergem. Manter testes do artefato decodificado. |
| U13 | Serializador inverte o sinal de uma prévia | Prévia e volta divergem. A fronteira de escrita e leitura continua dependente de testes. |
| U14 | Selo de segurança de outra análise | V0 agora para na interpretação. A mesma injeção em I35, com revisão, é barrada na entrega com zero análises salvas. O oráculo HTTP acusa a recusa. O mutante exato não falha no recorte permanente, embora o teste de deriva altere o mesmo campo. |
| U16, metadado | Conta substituída no cabeçalho | O escopo da versão é vinculado antes da entrega. A guarda interrompe e dois testes anteriores agora detectam a injeção. |

U01, U05–U10 e U15 continuam protegidas em execução, inclusive data, escopo aninhado, IDs de TED iguais, regiões, ordem, redistribuição de valor e abertura. Cinco mutantes ainda publicam divergências deliberadas. Uma proteção de escrita atômica verificada ou uma auditoria de cobertura anterior à captura teria escopo próprio. Não se repetiu o parser nem se adicionou uma releitura de todos os downloads no caminho de conversão.

## Desempenho e memória

CSV local, sem rede, banco, exportação física ou OCR. O tempo de classificação inclui `control_evidence` e `classify_controls` sobre candidatos capturados. Conferência mede `verify_publication` sobre projeções prontas. O pipeline completo medido vai dos bytes à análise, incluindo leitura e conciliação. Um aquecimento, cinco tempos de classificação, sete de conferência, três de pipeline e outra execução com tracemalloc. Os intervalos abaixo são de medianas entre seis perfis, com E e G em processos separados. Houve concorrência com testes e variação de memória disponível.

| Movimentos | Classificação E / G em ms | Conferência E / G em ms | Pipeline E / G em ms | Pico Python de G menos E, bytes |
|---:|---|---|---|---:|
| 100 | 0,02–1,26 / 0,06–1,65 | 0,20–0,43 / 0,21–0,24 | 24,61–73,28 / 18,20–68,28 | −756 a 1.733 |
| 1.000 | 0,03–12,91 / 0,47–17,69 | 1,74–2,54 / 1,75–3,67 | 131,01–203,62 / 118,35–306,80 | −808 a 12.265 |
| 10.000 | 0,02–176,11 / 6,26–193,23 | 18,36–36,49 / 26,04–37,11 | 1.186–2.342 / 1.487–2.372 | −315 a 127.573 |

| Perfil com 10 mil movimentos | Classificação G, ms | Pipeline E → G, ms | Diferença de pico, bytes |
|---|---:|---:|---:|
| Pares compensados | 6,84 | 1.195 → 1.513 | −147 |
| Ocorrências idênticas | 7,25 | 1.187 → 1.487 | +202 |
| Prefixo ambíguo | 110,05 | 1.186 → 2.372 | +1.369 |
| Históricos longos | 6,26 | 2.156 → 2.136 | −315 |
| Mil períodos, 12 mil linhas | 50,33 | 1.475 → 1.497 | +127.573 |
| Mil períodos e texto adverso com estorno | 193,23 | 2.342 → 2.288 | +126.943 |

**Contraprova temporal.** A primeira medição de texto ambíguo quase dobrou. Repetimos em ordem EGGEGEEG, sem instrumentar memória. A mediana das quatro medianas de pipeline passou de 1.531,79 para 1.703,98 ms, cerca de +11,2%. A classificação passou de 0,065 para 91,59 ms e a conferência de 20,15 para 24,99 ms. E encerrava cedo sem abertura, precisamente o caminho que ignorava agregados datados. G inspeciona as linhas mesmo nesse caso. Há custo mensurável. A direção e magnitude de variações pequenas não podem ser atribuídas integralmente ao código.

**Complexidade.** O percurso contextual e a conferência são lineares no volume de linhas e texto processado, com tabela esparsa de rótulos e decisões. A varredura reversa de um sufixo acontece uma vez. Sem busca combinatória na produção. Os picos incrementais de G sobre E são maiores nos períodos densos. A conferência de G usa 20.464 bytes em 10 mil linhas sem controles e 24.464 em 12 mil. A faixa anterior de 15,59–27,22 ms era uma referência. O acréscimo histórico de 1,39–1,48 MB comparava E a B e já faz parte da base desta medição. Os picos das etapas não são somáveis. O filtro barato de prefixo e a tabela esparsa evitam normalizar todo histórico comum. Voltar a exigir primeira abertura perderia a correção de R461-03. Um cache de textos distintos pode elevar memória e não foi introduzido sem ganho demonstrado.

**Sequência adversa sem estorno declarado.** A primeira versão da carga deixou todos os pares para a busca de possíveis duplicatas. A 100 movimentos o pipeline mediu 365,46 ms em E e 327,43 ms em G. A 1.000 mediu 28,54 s e 29,19 s. Em 250 movimentos, o perfil de G registrou 31.125 chamadas de comparação de duplicatas, exatamente n(n−1)/2. A conciliação preexistente respondeu por 10,82 dos 11,21 s instrumentados. O risco quadrático é real e separado da classificação. Preservamos esse ensaio até 1.000. Para isolar o custo contextual até 10.000, mantivemos os rótulos longos e os blocos e identificamos o estorno de cada par nos três tamanhos, igualmente em E e G. Não há tempo medido para 10.000 sem par nesse perfil. Nenhum limite do produto ou teste foi alterado.

## Avaliação do experimento de FDE

1. **Reprodução automática.** Sim. A competência e o período vazio reproduziram RC-01. A combinação de referência, coincidência e posição posterior reproduziu RC-02.
2. **Famílias.** Sete mecanismos analíticos em treze estratos com falha. Não são sete causas raiz independentes.
3. **Novidade.** A TED sem rótulo no mesmo dia da reabertura isolou a perda de contexto temporal. Houve também variações com abertura negativa, documento de zeros, período vazio em ordem inversa e controle diário. Nem toda combinação é um defeito inédito.
4. **Redução.** Treze testemunhas reproduzíveis, com remoção condicionada de lançamentos. Não foi alegada minimalidade absoluta.
5. **Antes da implementação.** Todos os sete mecanismos apareceram em E. Foram 352 resultados divergentes, 32 recusas indevidas e 32 publicações de casos ambíguos.
6. **Regressões intermediárias.** Zero na amostra congelada entre a primeira solução e a final. Os testes adicionais encontraram cinco e depois quatro falhas em fronteiras não cobertas. A campanha verde não dispensou investigação dirigida.
7. **Lacunas dos testes anteriores.** Os cruzamentos de período terminal, saldo numerado, mesma data, agregados sem abertura, posição diária e tipo concorrente escaparam aos 111 testes. A revisão anterior já conhecia parte deles.
8. **Custo.** 4,172 s somando os 97 itens focados em G, contra 7,280 s para os 111 anteriores no mesmo processo. Sem dependência nova. A campanha de 640 da primeira versão verde levou 10,64 s, além dos custos de investigação e redução.
9. **Reuso.** O livro em centavos e a comparação por ocorrência podem servir a outro leitor. Cada representação exige sua própria materialização e prova de observabilidade, sobretudo PDF e OFX.
10. **Na CI.** Manter os dois formatos por estrato, mínimos, doze relações pareadas, limites e injeções de integridade de entrega.
11. **Sob demanda.** Mais sementes, subdomínios, redução, composição com leitores, injeções sistemáticas, qualificação externa de formatos e desempenho adverso.
12. **Revisão independente.** Ainda necessária para escolher hipóteses ausentes, desafiar a suficiência dos indícios, inspecionar blocos perdidos, originais com geometria diferente e mudanças depois da última conferência.
13. **Retorno.** Favorável neste recorte. Houve isolamento de uma causa que o exemplo composto escondia, regressões reproduzíveis pequenas e custo permanente mensurado. Não há medição longitudinal de retrabalho nem certificação independente.

## Referências e composição

| Ref. | Papel | Commit funcional ou referência preservada | Árvore de backend/app |
|---|---|---|---|
| A | Base da #738 | 104c3c5029b9e92b866d9ff6855efd337c6edf9d | 046712c141c2b305e8c6fef88926214ed9a6481f |
| B | EXP-046 original | 4eaaf442807571e79a74b9c305da62258f3af2fc | 5921db171f5c49f7af8dbdae5498e791329a4083 |
| C | #737 isolada | 232deb4bc537682ad8cb574d44171e17eaafb6ae | 1dac199539b64b7a3a58ec7f4028366963afb43b |
| D | Composição original | 06a750eb85178a242108e8a87aa8543b7427854e | b994832cc9dcb9663d5aa848765dd59ffd5aef41 |
| E | EXP-046B publicada | f20ae05b261b889c783b6811ba0717773838d025 | 951974b4e484ef61fd0211ba3142977a620b89a9 |
| F | Composição da EXP-046B | ece703257392d9d1dee818d4c6b2b2882f6db41f | 25c6173c288dcb7132e1c541b3b121bdeebee154 |
| G | EXP-046D funcional | 59578324b81c0d10cc3f04eda676692e98b5a9d4 | fca496921c82e52e868d04c41f8d3636f3c63071 |
| H | Composição local de G e C | 7384c0b2c83fc2a39fc90e34ea0a58bff17cccd2 | d5a29b10f21bb59ce8e0fbb62c8448e4ca80c862 |

O ensaio de composição encontrou três conflitos. No pipeline, o leitor de caixa nativo da #737 já confirma lançamentos que a #738 precisa conservar. Na exportação, colunas de lançamento verificadas não admitem nova filtragem de abertura legada. No mapa de contratos, as duas branches editam o mesmo contexto documental. Em worktree destacada, H reaproveitou F com essas resoluções e recebeu os testes e os dois incrementos funcionais de G. Essa decisão preserva a confirmação do leitor nativo e o tratamento do exportador apenas na composição aplicável. G mantém a ancestralidade da #738, sem incorporar os leitores da #737. As referências de composição são locais. O fechamento documental da #738 mantém a árvore funcional de G.

## Validação de engenharia

- A prévia de impacto por nome selecionou 44 módulos. Entre os arquivos sem associação estavam os controles tabulares, a persistência, o tratamento de colunas em PDF, o gerador e as reservas. O recorte ampliado com leitura, projeções, autorização, persistência, revisão, exportação e identidade chegou a 115 módulos. Foram 1.912 passes sem saltos em 596,62 s na versão intermediária. As últimas cinco verificações entraram no recorte focado e na suíte integral final.
- O runner completo sem filtros, com um trabalhador e PostgreSQL 16 descartável em loopback, registrou 7.065 passes, quatro saltos, duas falhas esperadas e três avisos em 1.987,68 s. Os seis casos sem passe coincidem com o JUnit de E. Os dois defeitos já marcados são prefixo de data ISO em linha genérica e possível seleção da coluna de débito zerada. Entre os quatro saltos, o de OCR passou em separado com PDF sintético e Tesseract local e três dependiam de navegador. O runner limpou os dois diretórios temporários. O espaço disponível chegou perto de 220 MiB. Para limitar a ocupação do banco efêmero foram ajustadas apenas a retenção e a rotação de WAL dessa instância.
- HTTP real em loopback com o mesmo resultado em A e G. POST /analyze devolveu 405. A rota ativa POST /convert e GET /report/{analysis_id} devolveram 200. Relatório inexistente devolveu 404. A rota histórica não oferece o caminho feliz requerido pelo roteiro antigo. Nenhuma rota foi modificada.
- Ruff no backend e nos scripts da CI, lint de texto e navegação, teste de sessão administrativa, ESLint, TypeScript e build de produção do PRO passaram. Vitest teve 521 passes em 74 arquivos. O build isolado usou Node 24 e dependências instaladas com lockfile idêntico. A árvore PRO é a mesma de A.
- As suítes de Central, PDF e área de trabalho passaram. A primeira rodada sob carga excedeu o prazo de salvamento em PDF e área de trabalho. Na repetição, o PDF passou e a abertura da área de trabalho levou 12.437 ms para um limite de 12.000 ms. Sem o runner concorrente, a abertura levou 7.038 ms e a suíte passou. Nenhum limite foi mudado. Os seis testes de navegador com PostgreSQL passaram.
- Dois testes opcionais da Central falharam também em A e B com os mesmos seletores e telas. O teste do período espera o campo “De” com valor mensal. A página mostra um intervalo de datas e “abr. de 2026” selecionado. O segundo procura a região “Conferência por movimentação” na tela da Central de Documentos. Esses fluxos não foram modificados. Os primeiros ensaios opcionais sem conexão de teste configurada foram descartados como erros de preparação e repetidos com o cluster local. O confronto definitivo usa somente execuções com banco. As falhas continuam abertas.

## Risco, reversão e decisão

O risco de classificação é alto. Uma mudança de papel pode preservar a quantidade e ainda trocar o conteúdo. Acompanhamento recomendado para uma futura promoção autorizada inclui comparar ocorrências e limites nos casos críticos, o motivo das interrupções e os arquivos de saída, com atenção a períodos e documentos numerados. Uma regressão pede suspensão da promoção e reversão dos commits na ordem inversa, sem migração ou regravação automática de análises. Reverter somente este incremento reexpõe RC-01 e RC-02. Preservar os originais, identificar as versões afetadas e conferir importações anteriores antes de reemitir arquivos.

As evidências são internas. A avaliação independente deve priorizar colisões de autorização com ocorrências legítimas, lacunas sem limites explícitos, controles com direção, impacto das recusas e integridade após a última guarda. A CI remota corresponde ao HEAD publicado da [PR #738](https://github.com/claston/gettdone/pull/738). Acompanhar os resultados daquele commit junto com as contraprovas acima. Nenhuma aprovação H6 nova, integração ou liberação em produção decorre deste relatório.
