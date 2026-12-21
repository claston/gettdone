# EXP-046B · REL-04.4.1.2 · Integridade da classificação e da publicação

## Parecer e escopo

A candidata isolada corrige as duas regressões financeiras da #738. A abertura mensal deixa de gerar crédito e a contraparte perdida na chave de busca deixa de transformar um débito em fechamento. A composição local continua recuperando as dez ocorrências da EXP-046. Há dois riscos externos à correção que impedem generalizar esse resultado. O agregado datado de R461-03 continua podendo inflar o total. A cobertura de Q2 na #737 continua incompleta. Este relatório não aprova integração, nem libera a #737.

Consulte a [especificação anterior ao código](rel-04-4-1-2-especificacao.md), a [rastreabilidade ICF, CFM e PC](rel-04-4-1-2-rastreabilidade.csv), os [70 cenários](rel-04-4-1-2-cenarios.csv), as [injeções](rel-04-4-1-2-mutacoes.csv) e os [testes permanentes](../backend/tests/test_classification_integrity.py). Na matriz, os valores das ocorrências seguem a ordem observada, em centavos assinados. As colunas de fim ficam vazias quando o limite não foi fornecido. As colunas de diagnóstico indicam saídas divergentes ou recusas, não contagens de erros.

## Referências verificadas

| Ref. | Significado nesta avaliação | Commit funcional | Árvore de backend/app |
|---|---|---|---|
| A | main e base comum das duas PRs | 104c3c5029b9e92b866d9ff6855efd337c6edf9d | 046712c141c2b305e8c6fef88926214ed9a6481f |
| B | #738 original | 4eaaf442807571e79a74b9c305da62258f3af2fc | 5921db171f5c49f7af8dbdae5498e791329a4083 |
| C | #737 isolada | 232deb4bc537682ad8cb574d44171e17eaafb6ae | 1dac199539b64b7a3a58ec7f4028366963afb43b |
| D | composição anterior local | 06a750eb85178a242108e8a87aa8543b7427854e | b994832cc9dcb9663d5aa848765dd59ffd5aef41 |
| E | #738 corrigida | 2ab0f1435ff928044e7dab96d50e766c30be269d | 951974b4e484ef61fd0211ba3142977a620b89a9 |
| F | D com as correções, apenas local | ece703257392d9d1dee818d4c6b2b2882f6db41f | 25c6173c288dcb7132e1c541b3b121bdeebee154 |

A nomenclatura é local a esta avaliação. A composição preserva a confirmação estrutural do leitor de caixa nativo da #737. A diferença de arquivos de aplicação E–F coincide com B–D. Os leitores exclusivos da #737 ficaram fora da #738. Os commits locais de composição servem para reprodução. A atualização documental posterior preserva a árvore funcional de E.

## Primeiro desvio financeiro

| Caso | A e C | B e D | E e F |
|---|---|---|---|
| R461-01 · W14, com abertura 100,00 | 3 movimentos, fim 121,87 | 4 movimentos, fim 248,74 | +31,07, −4,20, −5,00. Líquido 21,87 e fim 121,87 |
| R461-02 · W13, com abertura 100,00 | 2 débitos, fim −40,00 | somente −120,00, fim −20,00 e OFX 200 | −120,00 e −20,00. Líquido −140,00 e fim −40,00. CSV e XLSX íntegros, OFX 400 por texto incompatível |

Em W14, a quarta ocorrência reabre dezembro em 126,87, exatamente a posição depois dos dois lançamentos de novembro. B só reconhecia a primeira abertura literal e mantinha a quarta ocorrência como crédito. As entradas resultavam em 157,94 e o líquido em 148,74. Em W13, a chave ASCII eliminava o complemento 李 de SALDO FINAL. A terceira linha virava fechamento antes do restauro do texto. A coincidência de 100 − 120 com o valor de −20 mascarava a perda.

Em ambos os casos, o leitor entregou as ocorrências. A primeira divergência destrutiva foi a seleção a partir de metadados normalizados. A verificação posterior reutilizava a seleção e a fonte viva. A prévia e o relatório podiam concordar com a mesma classificação errada, inclusive depois de salvar, reabrir e baixar. Os 56 testes cobriam históricos compostos e controles simples sem cruzar chave destrutiva, coincidência aritmética, limite terminal e reabertura. Os comparadores de PDFs e revisão não exercitavam essas planilhas.

## O que o código passa a verificar

1. O leitor responde pelas evidências que reconhece, inclusive correções OFX. [capture](../backend/app/application/movement_conservation.py) retém uma projeção imutável por sequência física antes da normalização. Inclui o valor com sinal, data, texto, tipo informado, referência, posição, proveniência e escopo de conta. Dicionários aninhados viram tuplas e as regiões são valores imutáveis. O UUID editável da ocorrência é calculado uma vez. FITID V2 não participa da associação.
2. [control_evidence](../backend/app/application/statement_controls.py) identifica controles por índice, papel e valor. A seleção precisa corresponder a esses destinos e preservar todos os movimentos de leitores confirmados. A classificação considera rótulo integral da fonte, posição na ordem contábil, referência, direção, limites e continuidade. Reconhece ordem descendente comprovada. Uma série em controle posterior exige qualificação, ausência de tipo explícito e valor contínuo. Pontuação isolada não basta. Abertura literal inicial sem referência ainda depende da convenção de extrato misto.
3. A [montagem](../backend/app/application/conversion_pipeline.py) conserva uma ocorrência por sequência. Confere brutos e líquido em decimal, referências, sinal, data, posição, conta, identidade e origem nas duas projeções. Só preenche posições ausentes do agrupado segundo a recorrência permitida. Os históricos originais ficam associados por ID. Os membros dos blocos de PDF vêm do índice original, mesmo se a apresentação mudar de ordem.
4. A versão montada é verificada depois dos vínculos de PDF e [antes da gravação](../backend/app/application/conversion/result_persistence.py), após produzir a projeção estruturada. Violações indicam a etapa e as contagens no log e interrompem a entrega ao cliente. O vínculo de limites detecta alterações posteriores à resolução. Não prova que o leitor escolheu o saldo correto.
5. O armazenamento, os serializadores e a revisão seguem seus contratos próprios. Edição, exclusão e restauração produzem versões autorizadas. Os testes confrontam bytes, estado salvo, reabertura e reimportação. A aplicação não relê todos os arquivos exportados. Não há alteração de esquema, protocolo público, serviço externo ou jornada do Free.

A independência tem um limite preciso. A guarda não confia na lista filtrada, no objeto mutável nem no líquido isolado. Continua compartilhando a semântica das normalizações, a classificação dos indícios e a autoridade estrutural do leitor. A repetição intencional do cálculo de brutos e de posição agrupada não equivale a um segundo parser. Cobertura ausente antes da interpretação continua fora da garantia.

## P1, P0 anterior e P2

**R461-04, P1.** O prefixo de abertura permitia transformar o número de um histórico em saldo mesmo com os movimentos intactos em P1–P3. No agrupado, N2–N4 e N6 já chegavam incompletos. N5 e K1 podiam registrar +20,00 como lançamento e −75,40 como posição. K1 independe da palavra saldo. O problema existia antes de B, que mudou a exposição do resultado. Agora o rótulo de abertura precisa ser integral. Quando uma linha com sufixo numérico sem sinal concorre com um valor destacado assinado após outra quantia destacada, o leitor agrupado indica a página e a data. N1, K2 e K3 preservam +350,50 e −75,40 sem limites inventados. Não se presume geometria ausente.

**R461-03, P0 anterior.** As seis referências contabilizam agregados datados. A grade genérica não identifica a região de soma nem as parcelas pertencentes a ela. O erro independe do tratamento de aberturas e da captura da EXP-046. Priorizar um contrato próprio de agregação comprovada que preserve os fornecedores de I18. O exemplo sintético abaixo reproduz I20 em XLSX com quatro colunas. Para I21 em CSV, substituir a linha TOTAL por SUBTOTAL de 31,07 no dia 03/11, entre os dois movimentos.

| Data | Histórico | Valor | Documento |
|---|---|---:|---|
| 2026-11-02 | PIX HORTA | 31,07 | 0001 |
| 2026-11-04 | BOLETO LUA | −4,20 | 0002 |
| 2026-11-05 | TOTAL | 26,87 | |

O esperado é 26,87. I20 produz 53,74 e I21 produz 57,94. Como contraprova, os pagamentos de I18 com históricos TOTAL TRANSPORTES de −0,90 e Pix Subtotal Serviços de +2,00 precisam permanecer. Excluir linhas só por palavra ou igualdade aritmética introduziria perda.

**P2.** R461-05 permanece uma limitação explícita de OFX. Há rejeição do literal em extrato com escopo na entrada I27 e na volta de I11, I12, I22, W10 e W16. Distinguir o literal legítimo de um controle sem enfraquecer REPLACE exige decisão de contrato. R461-06 e R461-07 são tratados pela captura estável, autorização de exclusões e verificações de identidade, posição, região e versão entregue.

## Ensaios e disponibilidade

- A especificação e a reserva foram registradas em f1379bb931652b52d8a8f7a2f47c3c4bbadfb342. O primeiro RED teve 28 falhas e dois controles verdes. Ao fornecer os campos obrigatórios do comando de restauração, antes da mudança funcional, ficaram 27 falhas e três controles verdes. A primeira rodada dirigida teve 176 aprovações. Os [18 desafios internos](../backend/tests/fixtures/classification_cases.json) passaram na primeira abertura em CSV e XLSX. SHA-256 da reserva 3d2f290865a70d542340e84fe7d3b2d89220a01c80d21c4b84e793e4df6fd2e3.
- M01–M12 da especificação executam origem, transformação e comparação. Variam texto, caixa, pontuação, referência, abertura, formato, par compensatório, repetição, ordem autorizada e centavo. Incluem restauração do OFX e mutações simples e compensadas antes da gravação. A permutação preserva os vínculos. Não concede liberdade para trocar o extrato de uma linha.
- Os 35 desafios e 35 contraprovas anteriores produziram 38 resultados corretos mantidos, inclusive a recusa de correção órfã, 16 correções, oito interrupções localizadas, seis limites de OFX e dois casos do P0 de agregados. Os 16 corrigidos são W01–05, W11–15, L2, L4, L5 e P1–3. E e F coincidem nos 70. W06 e W09 localizam o registro tipado em conflito. N2–N6 e K1 localizam a ambiguidade do PDF. São perdas deliberadas de disponibilidade nesses oito casos, sem solicitação generalizada de revisão. W07 preserva a divergência impressa de um centavo.
- O Free e o worker PRO produziram os mesmos valores, status por formato e identidades OFX comparáveis em W01, W13, W14, Tcsv, Txlsx, Q2, Q12, Q13 e Q16 nas composições aplicáveis. Reabertura, edição, exclusão e restauração de I01 foram verificadas. I28 aplicou DELETE, I29 aplicou REPLACE com alteração de data e centavo e I30 recusou a correção órfã. A rota vigente POST /convert e o relatório retornaram 200. Um relatório inexistente retornou 404. A rota histórica POST /analyze respondeu 405.

## Mutações e aperfeiçoamentos durante a implementação

A numeração das injeções da EXP-046A é distinta das relações metamórficas. Os módulos alterados foram importados de cópias isoladas. A análise compara as expressões injetadas, o caso principal e SP4, o erro em execução, as saídas e os XMLs. Contar falhas da suíte de 56 ou 111 testes em um mutante não mede diretamente o risco financeiro.

| Injeções | Antes em B | Agora em E |
|---|---|---|
| M01–08, M18, M20 | Interrompidas pela conservação | Continuam interrompidas |
| M09, M10, M11, M15, M16, M17, M19, M21 | Oito alterações observáveis publicadas | As oito são interrompidas pela conservação |
| M12 | Conta alterada só barrada pelo exportador | Interrompida pela conservação |
| M14 | Exceção deliberadamente suprimida | A verificação da versão montada impede a entrega |
| M13 | Remoção isolada da chamada, sem dano | Conjunto correto. O teste que usa essa chamada para permutar detecta sua ausência |
| M22, controle | Permutação aceita | Aceita com texto e blocos vinculados às ocorrências |

A guarda interrompeu as 20 alterações com dano na entrada principal. Em SP4, M07 copia um documento idêntico, M08 e M12 não têm uma conta OFX a trocar e M17 não atinge o mínimo de cinco linhas. Essas sondas secundárias não exercitam o defeito. Não há alegação de imunidade à remoção de todas as defesas.

O desenvolvimento dirigido encontrou três casos adicionais de classificação, envolvendo pontuação com referência, histórico anterior multilinha e abertura mensal tipada, e dois de publicação, com alteração compensada dos brutos e substituição do histórico original. Na primeira campanha, M22 expôs associação por posição de lista. O teste de permutação reproduziu o problema e motivou o vínculo físico também dos blocos. Em M18 a guarda interrompia a entrega, mas o teste negativo passava com uma falha antecipada. A prova positiva de regiões reais passou a detectar a intervenção.

## Compatibilidade e identidade

R44-02 permanece corrigido. Em CSV e XLSX, a TED com complemento SALDO INICIAL ou SALDO ANTERIOR mantém o débito de 13,67. O conjunto conserva quatro ocorrências, 79,17 de entradas, 13,67 de saídas, líquido de 65,50 e nenhum limite fictício. O mesmo oráculo compara também LOTE INICIAL e SALDO FINAL nos três downloads.

Os 130 casos históricos e 46 da EXP-044, com 175 conteúdos distintos por coincidência de BN03 e BP4, foram reprocessados em E e F contra as entradas preservadas. A–D foram recuperados da [matriz anterior](rel-04-4-1-cenarios.csv) e dos resultados originais. Os 176 hashes de entrada, as colunas históricas e as comparações individuais de estado, valores, avisos, saídas e volta foram reconciliados. Em todos os casos E equivale a B e F a D. Para cada OFX foram confrontados FITID, data, valor, histórico, CHECKNUM e REFNUM. A e B já divergiam de C e D por cobertura. Não se atribui essa diferença à EXP-046B.

| Comparação | Movimentos recuperados sobre C em F | Evidência |
|---|---:|---|
| Q9 | 1 | TED de −7,19 com referência 000778 |
| Q11, Q12 | 4 | Dois pares de −13,67 e +13,67 com complemento SALDO INICIAL |
| Q13 | 1 | Débito TED 004653 de −13,67 |
| Q15, Q16 | 4 | Dois pares de −13,67 e +13,67 com complemento SALDO ANTERIOR |

Em Q13, F preserva +47,26, +18,24, −13,67 e +13,67. As entradas somam 79,17 e as saídas 13,67 em magnitude. Líquido e fechamento de 65,50. E isolada conserva a leitura de B, dois movimentos em revisão. Q2 continua com dois de quatro em F e recomendação indevida de segurança. É o R44-01 anterior à captura, bloqueador da #737.

Os cinco FITIDs adicionais da composição anterior são uma referência de Q9, duas do par com SALDO INICIAL e duas do par com SALDO ANTERIOR. As mesmas ocorrências reaparecem nas variantes sintéticas. São dez recuperações distribuídas entre seis arquivos, sem remover ou renumerar lançamentos anteriores na matriz. Não há mudança no algoritmo nem nos vetores de FITID V2. Em W13 a correção retira a disponibilidade de um OFX incompleto. Em W14 o crédito fictício desaparece. Reimportar um arquivo corrigido não estorna lançamentos já importados. Conferir o extrato e os itens existentes antes de nova importação.

A validação privada local em F confirmou 5, 4 e 48 movimentos com 57 identidades distintas na volta. Três documentos distintos permaneceram recusados. Uma das recusas consta duas vezes na trilha. Nenhum documento, identificador de cliente ou conteúdo de lançamento real integra a evidência versionada.

A qualificação [REL-03.6](rel-03-6-reproducao.md) repetiu 39 controles e 24 OFX sintéticos da conversão. A comparação com a EXP-046 não encontrou mudança de diagnóstico. O leitor interno recuperou os campos comparados nos 24 arquivos e ofxparse aceitou os 24. OpenSP, libofx e ofxtools aceitaram dez. Doze variantes de Q11–Q16 carecem de moeda comprovada. As duas saídas tabulares também carecem do período exigido. Manter a ausência de evidência evita inventar moeda ou datas. Essa diferença entre integridade financeira, estrutura, aceitação e reimportação impede afirmar homologação comercial.

## Governança H6

As referências foram extraídas dos relatórios produzidos pelos próprios comparadores nas worktrees limpas. A–E e C–F usaram os commits e árvores da tabela acima. Em cada comparação foram observados 90 PDFs e 170 estados de revisão, sem diferença direta nem nova diferença protegida. A comparação congelada retornou 119 diferenças herdadas em cada execução. São dois conjuntos comparados separadamente.

| Objeto | Identificador |
|---|---|
| Referência congelada | 26d1b7b231daa09d69d68ee0fcfed515cef8ec4b |
| Árvore congelada de backend/app | b9ae7c48c668dafa2be4a77765db97c79335acf5 |
| SHA-256 do JSON congelado | b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25 |
| SHA-256 do corpus A–E | 35597d06c2c952d05dce08d1459b5a9c63eff8db32ab256d562bbc87ff49ac54 |
| SHA-256 do corpus C–F | 3f14e5aae59a3b4818237ff5e259be2fd5f702b6801576e7a7ca17f599c6df43 |
| SHA-256 das diferenças congeladas A–E | b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd |
| SHA-256 das diferenças congeladas C–F | 9cdc81b956ad661e561f9666757f3c0b70b1cfce9455f56be7835327f1764dd1 |

O corpus gerado varia entre execuções apenas nos bytes do PDF fictício protegido por senha, free_password_protected. O cotejo dos 90 objetos confirmou expectativas e demais campos idênticos. Os dois lados de cada comparação usaram o mesmo corpus. Nenhuma nova aprovação H6 foi registrada. Os blobs da referência, dos comparadores, da política de aprovação, do algoritmo de identidade e dos testes de vetores foram comparados em A–F. A medição de desempenho é separada dos comparadores financeiros.

## Custo medido

Quatro distribuições sintéticas em CSV, com pares compensatórios adjacentes, históricos repetidos, linhas idênticas e históricos ambíguos. Cada intervalo contém as medianas dos quatro perfis. Após aquecimento foram feitas sete medições da conferência, cinco da captura até a conferência e três do pipeline por perfil, com alocações medidas em separado. B e E usaram processos diferentes. O pipeline inclui leitura e montagem, sem rede, OCR ou persistência.

| Ocorrências | Conferência B em ms | Conferência E em ms | Captura até conferência E em ms | Pipeline B em ms | Pipeline E em ms |
|---|---:|---:|---:|---:|---:|
| 100 | 0,14–0,83 | 0,21–0,33 | 0,95–2,07 | 18,64–21,90 | 19,53–26,57 |
| 1.000 | 1,03–8,67 | 1,84–2,06 | 7,70–18,44 | 109,72–194,55 | 117,37–175,98 |
| 10.000 | 9,58–66,13 | 15,23–17,01 | 71,37–187,11 | 852,25–1.210,76 | 799,19–1.032,38 |

A comparação isolada em E já recebe a referência construída. Em 10 mil linhas o vetor de presença reduz o pico dessa etapa de cerca de 443 KB para 20.464 bytes. A referência, a geração dos IDs, a autorização e a conferência juntas chegam a 2,77 MB e 30.023 alocações retidas. Há trabalho deslocado das duas projeções para a captura. O pico do pipeline aumenta entre 1,40 e 1,48 MB por perfil, cerca de 140–148 bytes por linha. O acréscimo observado em 100 e 1.000 linhas fica em 13–15 KB e 139–144 KB. A proteção é linear para esquema fixo. O custo compra independência de objetos mutáveis e uma prova por ocorrência. Resumir por valor ou líquido não cobriria as perdas compensadas. Não se copia o documento inteiro.

O histórico ambíguo em 10 mil linhas passou de 989,86 para 1.032,38 ms no pipeline, aumento de 4,3%. Os demais perfis desse volume tiveram medianas menores. Houve concorrência com a suíte sequencial e dispersão entre amostras. Não há base para prometer aceleração, estabelecer limite a partir da faixa anterior de 8,68–42,66 ms ou extrapolar para produção.

## Validação da árvore funcional

- A suíte completa sequencial com PostgreSQL descartável teve 6.968 aprovações, quatro testes ignorados, duas falhas esperadas e três avisos de depreciação em 1.765,64 s. As falhas esperadas de prefixo de data ISO e de escolha de coluna de débito zerada foram reproduzidas em A e B com os mesmos resultados. O teste de OCR ignorado passou separadamente com Tesseract local.
- Na última mudança de aplicação, 308 testes focados em E e 458 testes em F passaram. A combinação permanente soma 56 testes anteriores e 55 novos. As seleções se sobrepõem. Não somar resultados de execuções diferentes.
- O PRO teve 521 testes aprovados em 74 arquivos. ESLint, TypeScript, sessão administrativa, Ruff, textos e navegação passaram. O Turbopack não resolveu a dependência ligada fora da worktree. O build padrão passou usando o arquivo de versões travadas, instalação offline e uma cópia limpa de E com Node 24.21.0. As três suítes de navegador da CI passaram com os orçamentos originais.
- A TIA ampliada final cobriu 114 módulos, com 1.820 aprovações e nenhum teste ignorado. A seleção por nome deixou itens sem correspondência automática. O complemento explícito incluiu armazenamento, projeção estruturada, histórico, regiões, worker, identidade, PDF agrupado, correções OFX e revisão.
- Os 12 testes Playwright do frontend passaram. A edição simultânea e o isolamento financeiro passaram em seis testes com build local e PostgreSQL. Os três testes de navegador ignorados na suíte padrão foram executados separadamente, incluindo os dois opcionais descritos abaixo.

Os dois testes opcionais da Central falharam nos mesmos seletores em A, B e E. O teste da URL financeira procura “De”. O controle atual indica abril de 2026 e as datas inicial e final corretas. O de conferência procura “Conferência por movimentação” em /documents, que redireciona para /central. Os arquivos dos testes e as árvores de frontend são idênticos nas três versões. Essas duas falhas preexistentes estão fora da suíte obrigatória de navegador da CI. Nenhum seletor ou comportamento da Central foi alterado.

## Evolução arquitetural e limites da avaliação

| Questão | Evidência e consequência |
|---|---|
| 1. Prevenção em execução | As injeções confirmam proteção de multiplicidade, sinal, conta, posição, identidade, brutos e versão entregue. |
| 2. O que exige testes | Interpretação dos rótulos, bytes exportados, restauração, operações OFX e permutações legítimas dependem de oráculos de produto. |
| 3. Revisão independente | Uma linha não entregue pelo leitor, uma intenção de agregado não indicada e um erro comum de interpretação podem passar pela conferência. Os desafios internos não substituem outra avaliação. |
| 4. Responsabilidade | O módulo de classificação identifica destinos para os controles mistos reconhecidos. A cobertura continua nos leitores. |
| 5. Independência | Os valores estáveis e os destinos anteriores ao filtro permitem questionar a seleção e a publicação. Não há oráculo independente para a semântica de todo o documento. |
| 6. Duplicação | Recalcular os brutos e as posições permitidas é proposital. As regras de leitura e os contratos de identidade permanecem compartilhados. |
| 7. Generalização | As variações de idioma, limites e formato exercitam a mesma política. Não se mede aqui uma redução futura de correções por layout. |
| 8. Reutilização | Sequência física, motivos de exclusão e validação antes da gravação podem receber evidências futuras de cobertura. Nenhuma cobertura adicional geral é presumida. |
| 9. Decisões humanas | A convenção de abertura literal inicial, o tratamento de agregados e a volta OFX ambígua dependem de contrato de negócio. Novas diferenças protegidas exigiriam autorização específica. |
| 10. Regressões intermediárias | Os testes dirigidos e as injeções expuseram casos adicionais de classificação, resumo, região e dependência de ordem. As entradas e resultados da primeira execução foram preservados. |

Em caso de regressão, suspender a integração ou reverter os incrementos funcionais em ordem inversa e repetir os comparadores. Não regenerar documentos ou alterar registros já importados automaticamente. A reversão reabre os riscos de débito perdido e crédito fictício. A candidata depende de decisão humana e de avaliação independente posterior.
