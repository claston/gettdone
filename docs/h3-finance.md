# H3 · Propriedades financeiras

Use este roteiro junto ao [mapa de contratos](financial-contracts.md) para conferir uma alteração com fatos sintéticos. O H3 observa a prévia e, em PF22 e PF33, os arquivos gerados localmente. Preserve as verificações HTTP de exportação, revisão, FITID V2, S2 e compatibilidade do percurso alterado.

## Começar pela decisão financeira

Para “corrija a seleção do valor de uma movimentação”, procure PF05, PF15, PF16 e PF17. Confira também PF09/PF19 para trocas entre linhas e PF13/PF20 para perdas entre etapas. Em PowerShell, comece na raiz com o ambiente do projeto já preparado.

```powershell
$py = (Resolve-Path backend/venv/Scripts/python.exe).Path
Push-Location backend
& $py -m tests.h3_finance list --path app/application/parsers/csv.py
& $py -m tests.h3_finance quick --pf PF16
& $py -m tests.h3_finance quick
Pop-Location
```

O filtro por caminho inclui CSV e XLSX juntos, ou as três representações de PDF. Caminhos compartilhados ou desconhecidos mantêm todas as famílias. A seleção por PF usa a união dos casos daquela propriedade no nível solicitado. Uma seleção vazia encerra com erro. Confira efeitos indiretos e os outros formatos afetados.

| Nível | Quando usar | Execução |
| --- | --- | --- |
| 1 · Desenvolvimento | Durante a alteração | `quick` executa os controles determinísticos e pares neutros. `preflight` pode ser executado sozinho. |
| 2 · Impacto | Por instrução do agente | Use `list`, `--path` ou `--pf` e inclua o módulo no [runner de impacto](test-runtime.md). |
| 3 · PR | Automático na suíte pytest existente | [Testes do oráculo, pré-verificação e integrações obrigatórias](../backend/tests/test_h3_finance.py). Nenhuma campanha aleatória na CI. |
| 4 · Investigação | Sob demanda | `diagnose` reproduz problemas conhecidos. `explore` usa Hypothesis opcional. Reserve combinações novas para revisão independente. |

Na raiz, fora do sandbox no Windows, siga as regras de validação do repositório. O runner seleciona por nome de arquivo e pode deixar auxiliares sem correspondência.

```powershell
& $py scripts/test_backend.py --impacted --dry-run --explain backend/tests/test_h3_finance.py backend/tests/test_movement_conservation.py
& $py scripts/test_backend.py --impacted backend/tests/test_h3_finance.py backend/tests/test_movement_conservation.py
& $py scripts/test_backend.py
```

## Localizar um mecanismo

Para saber o que uma PF deixou em aberto em campanhas anteriores, busque [contraprovas e lacunas](knowledge.md) por código de propriedade.

Em `backend`, `list` mostra o [índice de riscos](../backend/tests/h3_finance/mechanisms.py) que intersecta os casos selecionados. O filtro `--mechanism` restringe por exemplos conhecidos e combina por interseção com caminho, caso e propriedade. Consulte o nível efetivo de cada exemplo antes de executar.

```powershell
& $py -m tests.h3_finance list --mechanism coluna-opcional
& $py -m tests.h3_finance quick --mechanism coluna-opcional
& $py -m tests.h3_finance list --mechanism efetivacao
& $py -m tests.h3_finance quick --mechanism contas
```

Cada linha `quick` corresponde a uma regressão obrigatória em `test_h3_finance.py::test_h3_regression`. Uma linha `pytest` sugere um teste complementar para a seleção por impacto na raiz. O H3 não o executa. Em coluna opcional, por exemplo, o controle compara o cabeçalho sem a coluna e o teste complementar confere a escolha do leitor.

O índice cobre recortes. Em efetivação, a seleção obrigatória inclui PDF, OCR, CSV e XLSX. O OCR também cobre conflito de titulares e a conta de terceiros. Em quebra de página, `daily` compara o mesmo livro em uma página e com cortes antes e depois de um complemento. Confere dia, sinal e vínculo entre movimentos de valor igual. Ausência de caso significa lacuna no índice. Reproduza cada falha conhecida com a mesma entrada na base. Nada aqui atribui [equivalência causal](../.agents/skills/investigate-financial-document/references/equivalence.md). Para complementar o índice aponte para casos existentes e sua propriedade principal, sem copiar os fatos ou o nível.

Em `quick --mechanism associacao`, o par `document-grid` desloca uma referência explícita para mais perto do lançamento de outro dia. O histórico normalizado e a referência de cada operação devem permanecer juntos. PF19 e PF20 detectam uma troca anterior à seleção, mesmo quando PF13 e a soma do período continuam corretas.

## Catálogo executável

Os [geradores](../backend/tests/h3_finance/cases.py) declaram fatos e efeitos antes de produzir bytes. O [observador](../backend/tests/h3_finance/reader.py) usa o pipeline padrão. OCR injeta linhas sintéticas ordenadas por posição no leitor real. A grade nativa inclui controles de reconciliação. O [oráculo](../backend/tests/h3_finance/oracle.py) não importa o produto. Cada caso exige a sequência completa de data, centavos assinados, referência e histórico, mais titular e abertura quando declarados. Apenas caixa, acentuação e espaços do histórico são neutros. Examine diferenças de pontuação antes de concluir dano financeiro.

As colunas abaixo identificam a origem sanitizada, a condição de disparo e a responsabilidade principal. T é a família tabular CSV/XLSX, P é PDF textual, G é a grade posicionada nativa ou OCR. Use `list --pf PFxx` para ver formatos concretos e nível de cada caso. A tabela delimita o que os exemplos exercitam. O simples cadastro de uma PF não comprova cobertura de todos os leitores.

| PF | Condição e gerador | Critério e responsabilidade | Origem |
| --- | --- | --- | --- |
| 01 | T `cancel`, `pending`, G `section`, `notice` | Excluir sem criar caixa e manter a parcela independente. Seleção | Efetivação e CF-01 |
| 02 | P `sale`, venda sem depósito | Nenhum fluxo bancário. Natureza do relatório | Venda e liquidação |
| 03 | T `pair`, G `stream`, estorno expresso | Cada reversão declarada permanece com sinal e dono. Seleção | CF-01 |
| 04 | Mesmo gabarito, variantes de coluna, texto, página ou coordenadas | Controle e variante precisam concordar em conta, retenção e fatos corretos. Leitura | CF-11 |
| 05 | T `admin`, `conflict`, `balance`, `reheader` | Respeitar autoridade e ordem das colunas. Suspender conflito | Mapeamento tabular |
| 06 | G `section`, nova seção explícita | A exclusão termina antes do estorno. Escopo | Limites de seção |
| 07 | G `owners`, dois titulares incompatíveis | Suspender a consolidação. Identidade | Isolamento de contas |
| 08 | G `recipient`, papel em linha separada | A conta do favorecido não vira titular. Identidade | Contraparte |
| 09 | T `links`, G `early`, fragmento de outro dia | Atributos permanecem com cada ocorrência. Associação | Vínculos entre linhas |
| 10 | T `twins`, `links`, G `stream` | Multiconjunto exato de datas e valores. Repetição e compensação | CF-02 |
| 11 | G `notice`, nota positiva em simulação | A nota não autoriza classificação segura. Confiança | CF-06 |
| 12 | T `question`, `conflict`, G `owners` | Suspensão explícita diante de dúvida material. Seleção | CF-06 |
| 13 | T, P, G com ocorrências elegíveis | Seleção de S2 e prévia concordam por ocorrência. Publicação | S2 |
| 14 | T `admin`, G `section`, P `deposit` | Não recusar nem perder os fatos separáveis. Disponibilidade | Liquidação independente |
| 15 | T `opening`, P `deposit` | Nenhum crédito de abertura. Em T, exigir também a abertura declarada | CF-03, controle qualificado |
| 16 | T `balance`, P `deposit` | Comparar valor com o lançamento, mesmo com saldo adjacente | CF-01/03, posição de linha |
| 17 | T `direction`, tipo crédito com palavra “pagamento” | Manter o crédito. Interpretação do sinal | CF-01, conflito de direção |
| 18 | P `position`, carteira patrimonial | Nenhuma movimentação. Natureza da quantia | Posição e fluxo |
| 19 | T `links`, G `neighbors` e `document`, referências distintas | Especialização de PF09 para histórico, valor e referência em conjunto | CF-02, fragmentação |
| 20 | T, P, G com fatos comprovados | Fatos de origem presentes tanto na seleção quanto na prévia, mesmo se ambas perderem a mesma ocorrência | Cobertura documental e S2 |
| 21 | G `cash`, `combined`, `conflicting` | Abertura e fechamento da prévia pertencem ao livro de movimentos. Ausência esperada exige ambos vazios | CF-03/04/05 |
| 22 | Mesmos livros, entrega e regeneração | Conferir o resumo XLSX, a presença de LEDGERBAL, BALAMT e DTASOF nos arquivos gravados antes e depois da revisão | CF-07/10/11 |
| 23 | Livro independente com posições comparáveis | Exigir a sequência completa, o número de intervalos conferidos e divergentes, a revisão e a decisão global esperadas | CF-01/02/03/05/06 |
| 24 | P `pagination`, `offsetting`, cortes em um livro diário | Mesmos fatos, conta, saldos e divergência nos dois percursos. A página de cada ocorrência acompanha a linha de valor | CF-02/03/06/11 |
| 25 | P `crossing`, `gross_difference`, `overlap`, uma tabela atravessa o fim da consulta | Conservar a seleção até o dia final inclusive e o inventário posterior separado. Distinguir revisão de controles de suspensão por sobreposição ambígua | CF-01/02/05/06/10/11 |
| 26 | P `route_period`, `route_crossing`, `route_overlap`, título, página ou representação muda a rota elegível | Cada leitura deve manter a consulta, as ocorrências, a identidade, os limites publicáveis e a decisão de revisão ou suspensão | CF-01/02/03/05/06/10/11 |
| 27 | G `binding`, duas datas e posições na mesma coluna dos lançamentos | Cada ocorrência mantém sua quantia assinada e a linha de origem, inclusive quando uma permuta preserva todas as somas | CF-01/02/03/05/06/11 |
| 28 | T `money`, `damaged`, `opposed`, `opposed_suffix`, `missing_direction` | Preservar centavos e direção entre grafias equivalentes ou suspender antes da seleção se os indícios se contradizem ou faltam | CF-01/02/11 |
| 29 | G `day`, `day_mismatch`, `day_tie`, `day_missing` | Vincular dia e linha física antes de herdar. Preservar o grupo aberto, suspender dúvida material e conferir saldos separadamente | CF-02/03/06/11 |
| 30 | P `narrative`, data anterior e futura nos históricos de um par | Preservar o dia do grupo, o débito e o estorno mesmo com emissão entre eles | CF-01/02/06 |
| 31 | P `footer`, contato e tabela repetida | Conservar a sequência física em S2, a ordem contábil da prévia e a abertura inferida em revisão | CF-01/02/04/05 |
| 32 | P `memo`, citação de saldo e histórico repartido | Manter documento, texto, página e valores do par entre controles genuínos, sem incorporar cabeçalho | CF-01/02/03/11 |
| 33 | P `forward`, `reverse`, `intraday`, `cent_conflict` | O sentido da apresentação não cria um saldo. Conferir as posições por ocorrência e a indicação de inferência a cada entrega | CF-03/04/07/08/10/11 |
| 34 | P `precision`, `displaced`, inteiro e décimo em colunas permutadas | Comparar a seleção, a prévia, cada posição e os intervalos com alerta em ambas as grafias | CF-01/03/06 |

PF09 e PF19 compartilham a comparação ordenada. PF10 pode passar mesmo com históricos trocados. PF13 observa as ocorrências já selecionadas de S2. Uma linha de abertura ainda pode aparecer na tabela bruta. PF20 usa a referência anterior à leitura e cobre perdas antes de S2. Uma falha de cenário pode atingir várias PF. Identifique a causa nos fatos, sem somar os marcadores como defeitos independentes.

### Valor, posição e avisos

Em `backend`, rode `quick --mechanism valor-posicao`. O [livro descendente](../backend/tests/h3_finance/postings.py) tem um estorno positivo com saldo negativo e dois débitos iguais. O controle escreve centavos completos. As variantes abreviam o valor e trocam a ordem das colunas. Uma posição intermediária incorreta afeta duas transições, apesar de o líquido e os extremos permanecerem iguais. PF34 exige as duas ressalvas nas linhas de comparação, sem atribuir a divergência a um pagamento específico. As [mutações](../backend/tests/test_h3_finance.py) também deslocam os avisos mantendo a quantidade.

### Narrativa e limites do grupo

Em `backend`, execute `python -m tests.h3_finance quick --pf PF30` e repita para PF31 e PF32. Cada [livro](../backend/tests/h3_finance/narratives.py) declara as ocorrências antes da renderização. A variante desloca a quebra ou a emissão, preserva o livro e muda a página esperada. Confira os dois percursos contra a referência, inclusive quando o líquido for zero. PF31 compara as duas ordens separadamente porque o documento apresenta os horários do mais recente para o mais antigo.

Os [testes de fronteira](../backend/tests/test_statement_narratives.py) distinguem mudança de conta, título danificado, contato, seção de agendamentos e citação em uma operação. Os [downloads](../backend/tests/test_narrative_downloads.py) verificam a grafia do OFX e o histórico normalizado nos demais formatos antes e depois de editar, excluir e restaurar o débito. Nenhum desses testes estima a frequência das variantes em documentos reais.

### Dia da movimentação em OCR

Em `backend`, rode `python -m tests.h3_finance quick --mechanism datas-ocr`. O [livro](../backend/tests/h3_finance/temporal.py) tem dois fechamentos iguais e um débito compensado por um crédito. Mover apenas o dia do débito pode deixar S2, líquido e saldos de acordo entre si. A PF29 exige que o controle e a variante preservem os fatos de origem em S2 e na prévia, a página, a linha monetária, a caixa do dia explícito, a conta e a decisão financeira. A continuação sem novo dia mantém a data do grupo aberto. Uma diferença aritmética exige revisão. Dia entre duas linhas ou ausente após o fechamento exige suspensão sem seleção parcial.

Os [testes geométricos](../backend/tests/test_ocr_date_ownership.py) exercitam outros perfis com regras próprias para títulos, controles e datas agrupadas. Os [testes HTTP](../backend/tests/test_ocr_date_downloads.py) conferem o dia nos arquivos e a mudança localizada de FITID após edição. A PF29 usa caixas sintéticas e não comprova a leitura óptica dos dígitos.

### Integridade monetária e direção

Em `backend`, rode `python -m tests.h3_finance quick --mechanism valor`. O [livro sintético](../backend/tests/h3_finance/monetary.py) fixa dois débitos iguais e um crédito antes de produzir CSV e XLSX. Varie parênteses, separação da moeda, sufixos, tipos abreviados e colunas documentais. Use `explore --pf PF28` com as dependências opcionais para variar os centavos, as datas e os históricos.

A PF28 exige que o controle e a variante preservem tanto a seleção S2 quanto a prévia, por ocorrência. Na ambiguidade, exige suspensão sem seleção residual. PF04 compara a prévia com o controle, PF17 confronta a direção com o histórico e PF20 observa uma leitura por vez. Nenhuma isoladamente verifica os dois estágios do controle e a ausência de seleção parcial na recusa. Os [testes de mutação](../backend/tests/test_h3_finance.py) trocam sinais e deslocam centavos mantendo o líquido. Confira ainda a [conciliação e os arquivos baixados](../backend/tests/test_structured_amount_downloads.py). Os testes de PDF com coluna Tipo exercitam a sua própria estrutura física.

### Pertencimento monetário por ocorrência

Em `backend`, execute `python -m tests.h3_finance quick --mechanism pertencimento`. O [gerador](../backend/tests/h3_finance/ownership.py) fixa o livro antes de montar blocos de OCR fictícios. O teste usa o gateway simulado e a revisão normal, incluindo interpretação com e sem tabela. Confira o controle com dois débitos no mesmo dia, a permuta de objetos, o marcador separado, o histórico com outra quantia, a repetição legítima e a quebra de página.

A PF27 confronta S2 e prévia com o livro e exige banco, agência, conta, moeda, página e índice da linha monetária na prévia. Uma troca pode conservar até a conciliação diária. Mute também só a referência de origem, a presença dos controles e a decisão de revisão. Uma recusa de linha comprovada falha. Diante de ambiguidade, confira a suspensão nas duas rotas, inclusive com os [testes de células e de entrega](../backend/tests/test_monetary_ownership.py). A propriedade não verifica pixels nem identifica uma alteração coerente de todas as evidências de origem.

### Restrições financeiras entre rotas

Em `backend`, execute `python -m tests.h3_finance quick --pf PF26`. O [gerador](../backend/tests/h3_finance/mixed_periods.py) mantém os fatos e varia o título, a paginação e a representação das células. A última variante imprime cada linha em um único objeto de texto. O controle e a transformação precisam satisfazer o mesmo gabarito independente. As páginas de origem acompanham a nova disposição. A ausência do controle deixa a propriedade inconclusiva.

O oráculo compara seleção S2 e prévia, inclusive históricos, referências, repetições, posições, banco, agência, conta e moeda declarada. Confere a consulta e as exclusões ordenadas. Uma tabela posterior autônoma não altera o fechamento comprovado da principal. O recorte de uma tabela mista exige revisão sem extremos globais. A sobreposição incerta exige suspensão em ambas as rotas. Uma recusa em um caso legível também falha. Os [testes de fronteira](../backend/tests/test_statement_route_scope.py) conferem as ocorrências excluídas antes da publicação. A propriedade não certifica sozinha os downloads nem o FITID.

### Uma tabela atravessa o fim do período

Em `backend`, execute `python -m tests.h3_finance quick --mechanism periodos-mistos`. O [livro independente](../backend/tests/h3_finance/mixed_periods.py) declara duas tarifas iguais no último dia e uma operação posterior. Desloque a quebra de página entre as tabelas, dentro do dia herdado ou antes da primeira data posterior. A seleção S2 e a prévia devem coincidir com a sequência esperada, inclusive referências, multiplicidade e páginas. PF25 exige ainda a lista de exclusões sinalizadas por data e página, revisão sem validação global e a indicação correta de divergência. A abertura da tabela adicional nunca fornece o dia do primeiro lançamento.

O controle de totais altera entradas e saídas pelo mesmo centavo. O líquido continua correto e a diferença precisa aparecer. A sobreposição no mesmo dia da última operação da primeira tabela, sem prova de independência, exige suspensão. PF13 sozinha pode aprovar duas listas igualmente truncadas. PF20 sozinha pode aprovar o recorte mesmo quando desaparece o aviso de exclusão. Os [testes de fronteira e de entrega](../backend/tests/test_mixed_statement_periods.py) conferem também a ocorrência posterior completa antes da seleção, os saldos individuais, as contas, a moeda, o histórico multilinha e as três saídas dos dois produtos.

### Colunas com saldo individual em OCR

Em `backend`, rode `quick --mechanism geometria` e `quick --mechanism apos-total`. O [livro sintético](../backend/tests/h3_finance/ocr_columns.py) representa linhas reconhecidas, sem rede ou reconhecimento de pixels. A variante 1 intercala um fragmento antes de um saldo, a 2 permuta as linhas e inclina a página e a 3 também redistribui o livro com inclinação própria por página. PF04 compara conta e fatos com o controle. PF24 verifica a origem de cada valor. PF05, PF09, PF16 e PF19 protegem o papel das colunas e os vínculos. PF13 e PF20 confrontam a sequência física selecionada e a prévia com a referência anterior à renderização.

O débito ausente e a continuação sem escopo após o total exigem suspensão (PF12). A tabela adicional com abertura própria sem data de lançamento exige manter o livro independente sob revisão (PF06, PF11, PF14 e PF18). Os [testes de fronteira e HTTP](../backend/tests/test_ocr_positioned_ledger.py) verificam a exclusão, a mensagem e a regeneração. A permutação é neutra apenas enquanto as coordenadas e o conteúdo das células forem preservados. A troca física de dois históricos completos pode ser indistinguível de um extrato diferente.

### Invariância à paginação

A propriedade de paginação da PR #764 passou de PF23 para PF24. PF23 permanece com os intervalos.

Execute `quick --pf PF24` em `backend`. O [gerador](../backend/tests/h3_finance/pagination.py) desloca a quebra entre cada par de linhas do corpo e combina três cortes. O controle contém o livro inteiro em uma página. A referência ordenada precede a renderização e declara as páginas das quantias. O observador confere a seleção S2 e a prévia em ambas as leituras. PF24 também exige que a divergência financeira permaneça visível quando duas diferenças de mesmo módulo se compensam. PF13 e PF21, isoladamente, podem aceitar a perda desse par.

Para outro livro, descreva o gabarito em `PaginatedDocument`, use `paginate` com índices crescentes e declare as páginas a partir da posição das ocorrências na fonte. Mantenha a variante zero sem cortes. Use apenas transformações que conservem titular, período, seção, efetivação e significado dos controles. Uma mudança semântica exige um controle próprio. Os [testes de fronteira e downloads](../backend/tests/test_grouped_pagination.py) conferem também a origem do complemento, o isolamento de contas e os arquivos regenerados. Em `explore --pf PF24`, só variam os cortes cadastrados e o valor de um crédito com o respectivo resumo.

### Histórico em células multilinha

Em `backend`, execute `python -m tests.h3_finance quick --mechanism celulas`. Nos [livros de tabela nativa](../backend/tests/h3_finance/multiline_cells.py), `cells` desloca uma palavra em uma única coluna. `neighbors` combina fragmentos acima e abaixo, referências distintas no texto, valores iguais e campos vazios. PF04 compara cada variante com o controle em uma linha. PF09, PF19 e PF20 comparam o histórico de cada ocorrência com o livro anterior à renderização. PF13 sozinha não detecta texto perdido antes da seleção. A [verificação dos downloads](../backend/tests/test_itau_multiline_cells.py) distingue a grafia do MEMO da descrição normalizada em CSV e XLSX e cobre edição e restauração nos dois produtos.

### Intervalos entre controles

Execute `quick --mechanism intervalos`. Os [livros de controle](../backend/tests/h3_finance/intervals.py) cruzam abertura presente ou ausente, histórico repartido, documento sem lote e diferenças que se compensam. PF20 verifica as ocorrências e PF21 verifica os extremos. PF23 falha também se o leitor omitir uma comparação, validar globalmente uma divergência ou dispensar a revisão exigida.

Para outra família, declare em `IntervalDocument` os fatos, os limites publicáveis e os resultados esperados antes de renderizar. Conte apenas intervalos entre controles independentes do mesmo escopo. Use zero para nenhuma diferença observada e `None` quando não houver evidência para atribuí-la. Confira a origem no teste da mensagem e o conteúdo de cada download separadamente. A propriedade não prova sozinha a cobertura de uma nova representação.

### Ordem contábil e autoridade dos saldos

Em `backend`, use `python -m tests.h3_finance quick --mechanism ordem-contabil`. O [livro](../backend/tests/h3_finance/postings.py) declara antes da renderização um crédito de 30, um débito de 10 e suas posições de 130 e 120. A apresentação inversa conserva abertura de 100 e fecho de 120. O par intradiário requer uma única direção compatível. Uma divergência de um centavo suspende a inferência, preservando posições e movimentos para revisão.

A PF33 compara seleção, prévia, posição de cada linha no XLSX, valor e origem de cada extremo, resumo e controle datado no OFX inicial, após edição de histórico e na regeneração. Cada livro tem uma [contraprova sem movimentos](../backend/tests/h3_finance/postings.py) com esperados independentes para a edição e a reabertura. A conta pode coincidir com o fechamento original ou divergir dele. Um zero calculado não autoriza um saldo no OFX. A troca manual pelo mesmo valor não transfere a data de uma observação documental.

As [contraprovas de PF30 a PF33](../backend/tests/test_narrative_balance_authority.py) atravessam as mesmas fronteiras. Separe dados do titular e saldos das citações no histórico, inclusive em agendamentos. Um contador repetido na mesma página só confirma a mesma informação. Contagens contraditórias ou páginas ausentes suspendem a reconstrução da abertura. Conserve o dia da última posição separado da data do resumo. Havendo dois fechamentos incompatíveis, a ordem de impressão não decide entre eles. Fora do período, não compare o resumo com o fluxo daquele mês. Confira a restauração após editar o valor e a elegibilidade do OFX ao repetir uma exportação com o destino já configurado.

Os [testes de proveniência](../backend/tests/test_balance_provenance.py) também confrontam a versão salva, o cálculo auxiliar e os arquivos após exclusão integral, restauração, ajuste pelo download e regeneração em armazenamento local e de objetos simulado. Os [testes de entrega](../backend/tests/test_balance_authority.py) incluem ausência de autorização mesmo com uma cadeia aritmeticamente coerente, HTTP nos dois produtos, exclusão, restauração e reimportação. Nenhum desses testes comprova que um extrato real esteja completo.

### Escopo e publicação de saldos

Em `backend`, execute `python -m tests.h3_finance quick --pf PF21` ou `quick --pf PF22` com o ambiente do projeto. Localize os testes adicionais com `list --mechanism saldo-exportado`. Os [livros fictícios](../backend/tests/h3_finance/balance_scope.py) variam o papel da abertura e introduzem um conflito de um centavo sem mudar os movimentos. PF13 e PF20 continuam comparando as ocorrências. Um líquido correto, sozinho, não demonstra PF21 nem PF22.

Para outro livro simples, declare os dois saldos em centavos e a data contábil em `Bounds`. Use `None` para ausência, inclusive na data. O [observador](../backend/tests/h3_finance/reader.py) usa armazenamento temporário, edita o histórico do primeiro crédito e solicita novamente o OFX com o banco de origem. O [oráculo](../backend/tests/h3_finance/oracle.py) confronta cada entrega com a referência independente. Este recorte cobre um único caixa, com ou sem saldo contábil, sem saldo disponível separado. Para outros contratos, adapte o observador ao formato antes de aplicar a propriedade.

Nos [testes HTTP](../backend/tests/test_cash_balance_scope.py), confira também CSV, datas, históricos, sinais, edição de valor, FITIDs, reabertura e restauração no Free e no PRO. O mesmo teste de publicação local é aplicado à grade mensal e à tabela completa. A data do saldo pode diferir da data do último movimento.

### Competência dos lançamentos em PDF

Execute `quick --mechanism competencia` para confrontar a mesma ocorrência em fevereiro bissexto com competência numérica, nominal e repetida em outra página. A emissão ocorre no ano seguinte. PF04 compara com o controle e PF20 exige a data e os demais atributos esperados nas duas etapas. PF13 isolada pode conservar uma data já incorreta. Em `quick --mechanism ano-ambiguo`, PF12 exige suspensão quando o intervalo permite dois anos para o mesmo dia e mês.

Os [testes de competência](../backend/tests/test_statement_year.py) cobrem também ordem inversa, datas completas, limites de bloco, continuação, horários e arquivos baixados. O ano acompanha a linha antes da validação civil. Uma data de emissão ou citada no histórico não desloca janeiro. A escolha do ano não autoriza atribuir dia ou direção a outra parcela. Reimportar um período com datas corrigidas pode duplicar lançamentos porque o dia participa do FITID V2.

### Componentes do grupo diário

Em `quick --mechanism componentes`, PF04 compara a repetição da data em cada linha com o mesmo grupo sob um título diário. PF09, PF10, PF19 e PF20 exigem preservar cada parcela na ordem do livro, inclusive repetições idênticas. PF13 só observa perdas posteriores à seleção. Em `quick --mechanism compensacao`, PF12 exige suspensão quando um centavo se anula no intervalo seguinte. A equação confere as parcelas já identificadas. Ela não determina sua data, natureza ou quantidade. Os [testes de células e saldos parciais](../backend/tests/test_statement_components.py) também deslocam uma cifra entre Valor e Saldo com duas ordens de objetos.

### Valor e sinal em extratos PDF

Os [casos de extrato](../backend/tests/h3_finance/statements.py) entram em `quick` e no pytest obrigatório. Para investigar uma mudança de sinal, execute `quick --pf PF17` e confira `retype` e `empty_type`. Para perdas de linhas, comece por `quick --pf PF20`. Inclua os [testes de escopo](../backend/tests/test_statement_scope.py) na seleção de impacto.

| Variação | O que comparar |
| --- | --- |
| `retype`, `empty_type`, `pending_block` | Tipo antes ou depois do histórico, sinal explícito e efetivação. Uma palavra do histórico não preenche uma célula vazia |
| `position`, `portfolio`, `resume` | Posição isolada, anexo e retomada de caixa com campos em linhas separadas |
| `sparse`, `carry` | Ordem e ausência de posições, repetição e transporte de saldo sem fluxo adicional |
| `reference` | Número no fim da narrativa e documento opcional da própria ocorrência |

Use `explore` para variar combinações e `replay` para repetir um caso registrado. Confira as [precondições da leitura](rel-04-5-papeis-monetarios.md) antes de transformar uma sonda em regra. A associação no OFX exige verificar também o arquivo baixado.

### Efetivação e retomada da seção

Na REL-04.24.2 os 18 diagnósticos de tabelas, OCR e venda passaram ao grupo obrigatório com os mesmos gabaritos. A seleção de diagnóstico pode ficar vazia. Para repetir um vermelho anterior use o arquivo de evidências original e o comando de reprodução abaixo.

Os casos `timed_return` e `group_return` restauram o par de valor líquido zero em página posterior. O gabarito fixa tanto a sequência de cada leitor quanto as linhas físicas de origem. Retirar o par preserva o líquido e viola PF20. Inverter a sequência de origem fere a rastreabilidade. O [contraste de efetivação](../backend/tests/test_posting_authority.py) conserva a exclusão quando há só uma grade repetida ou outra seção futura e confronta históricos de totalização com resumos genuínos. Confira [CF-01](financial-contracts.md#cf-01-movimentos-e-sinais) antes de promover variantes.

Em `execution_conflict`, um movimento comprovado convive com uma operação cuja baixa expressa contradiz a situação pendente. A série obrigatória de CSV e XLSX exige suspensão, inclusive com colunas permutadas e quebra na própria célula. Os [contrastes de M52](../backend/tests/test_posting_predicate.py) alteram somente o identificador em torno do sujeito, depois alteram a relação entre os eventos. A decisão deve resistir à primeira mudança e discriminar a segunda. Repita a verificação de PF13 e PF20 nas leituras que devem permanecer disponíveis.

## Prova preventiva

Antes de rodar o leitor, congele um gabarito independente (Golden Record) por ocorrência. Inclua origem, ordem, papel, valor assinado e resultado esperado de disponibilidade conforme a [investigação](../.agents/skills/investigate-financial-document/SKILL.md). Gere o documento sintético a partir desses fatos. O resultado da versão atual serve para comparar comportamentos, sem determinar sozinho o que está correto.

- **Relação metamórfica.** No [gerador de pertencimento](../backend/tests/h3_finance/ownership.py), variar a ordem dos objetos mantendo a geometria deve preservar o vínculo. Trocar o valor de linha ou retirar a evidência de vínculo exige uma expectativa própria. Compare cada ocorrência com a origem, mesmo com totais idênticos.
- **Contraprova.** Confira se o [oráculo](../backend/tests/test_h3_finance.py) distingue uma troca indevida de um par neutro. Preserve também uma entrada válida que uma regra excessiva recusaria. Compare base e candidata com os mesmos fatos e separe erro do leitor de erro da medição.
- **Alcance.** Registre a primeira decisão que muda ao retirar o gatilho. Respeite os [níveis de equivalência](../.agents/skills/investigate-financial-document/references/equivalence.md) e a [revisão independente](../.agents/skills/qualify-financial-change/references/review.md). Um caso sintético pode sustentar a correção do contrato. Sem original autorizado e revalidado não há E5. Não promova exploração a controle obrigatório por mera coincidência de sintoma.

## Contrastes causais de OCR

Na raiz, consulte `scripts/knowledge.py M04 M05 M22 --json` com o Python do projeto. Depois, em `backend`, use o mesmo venv. Todos os exemplos são fictícios. A simulação produz blocos de texto PAGE → LINE → WORD com geometria e CHILD. O gateway de teste injeta esses blocos no mapeador real. O PDF é um suporte de transporte. Não há imagem reconhecida, chamada à AWS, resposta bruta do serviço ou demonstração de equivalência óptica.

```powershell
& $py -m tests.h3_finance quick --mechanism referencia-ocr
& $py -m tests.h3_finance quick --mechanism agenda-terminal
& $py -m tests.h3_finance quick --mechanism limites-ocr
& $py -m tests.h3_finance quick --mechanism dia-vinculado
& $py -m tests.h3_finance list --mechanism ordem-periodo
& $py -m tests.h3_finance quick --mechanism ordem-periodo
& $py -m tests.h3_finance quick --mechanism periodo-citado
& $py -m tests.h3_finance.causal_replay
```

| Livro e transformação | Primeira decisão a conferir | Proteção |
| --- | --- | --- |
| M04 · `fragment` divide uma LINE mantendo as duas palavras e o espaço | Duas referências em `parse_reviewed_cash` na b1f7216. Na 2004692 a adjacência e outra operação com padrão íntegro permitem a união | PF04/09/19/20 e aviso PF11. Distância excessiva, ausência de testemunha ou testemunha em saldo exigem suspensão PF12 |
| M05 · `agenda` acrescenta uma página após o mesmo caixa decrescente | Na b1f7216 a data futura chega a `contextual_row_date`. Na 2004692 a página é delimitada antes do período e duas exclusões são demonstradas | PF01/06/10/11/20. Débitos gêmeos com linhas de origem distintas, exclusão, aviso e controles. Sem título ou com órfão após o resumo, suspender |
| M22 · `period_order` permuta só as duas LINE do período | Em b08ceee, a inversão separava o rótulo do intervalo no texto linear. Confira o campo impresso em `cash_page_period` | PF04/14/20 obrigatórias. Ambas as ordens precisam devolver o mesmo livro |
| M22 · `quoted_period` mantém julho de 2038 no cabeçalho e julho de 2037 no histórico do crédito | Em b08ceee, a ordem comum gerava conflito. A inversão transferia o ano da narrativa às três operações com dois controles e indicação segura | PF13 aceitava a concordância no ano errado. PF20 detectava a troca. As duas ordens e `quoted_full` exigem 2038 no grupo obrigatório |
| Bradesco · `linked_day` reaproveita o [livro mensal](../backend/tests/h3_finance/temporal.py) com palavras e desloca o segundo dia | Na 1aa3ef8 a faixa estreita perde o dia 03 e a linha herda 02 mesmo com saldo correto. Na a7780ae o dia pertence à ocorrência | PF29 verifica o dia, a região e a célula de origem |

O [replay histórico](../backend/tests/h3_finance/causal_replay.py) é opcional e requer os seis commits no Git local. Executa cada versão de `backend/app` em processo separado e diretório temporário. Confere 76 leituras pelo intermediário e três até a prévia em a1d19af. Falha se a decisão histórica ou o controle não corresponder. Sucesso significa reproduzir o contraste, inclusive a falha antiga. O `quick` usa o produto atual até a prévia. PF13 compara a seleção com a prévia. PF20 compara ambas com a fonte. PF23 verifica também as posições, a moeda e os controles Sicoob. Os [testes de mutação](../backend/tests/test_causal_documents.py) conservam a soma e atacam as duas etapas juntas. Nenhum desses caminhos mede entrega por download ou E5.

As [contraprovas de competência](../backend/tests/test_period_authority.py) exercitam outros anos, fevereiro, blocos, narrativa, emissão e embaralhamento do grafo. M43 verifica três outras grades. M44 separa posição física, índice recebido e ordem contábil. Na agenda terminal, a grade e seu controle são impressos de baixo para cima. PF04 e PF20 exigem a seleção física com os dois débitos antes do crédito e a prévia contábil com o crédito antes dos débitos. PF13 compara as etapas pela direção fixada no gerador antes da leitura. Trocar uma das sequências precisa falhar mesmo com os mesmos totais. Confira os [downloads e a reimportação](../backend/tests/test_period_authority_http.py) separadamente, incluindo histórico literal, pares repetidos, edição e restauração de FITID V2.

Para acrescentar uma variação, congele primeiro os fatos e a disponibilidade. Altere uma dimensão por vez e confira também controles e avisos. Exemplo de reserva fora da CI, em `backend`:

```python
from tests.h3_finance.sicoob import ledger
from tests.h3_finance.reader import observe
from tests.h3_finance.oracle import judge

control, trigger = (ledger("fragment", i, 7183, year=2035, crossing=True, shift=.008) for i in (0, 1))
assert control.expected == trigger.expected
assert judge(trigger, observe("ocr", trigger.rows), observe("ocr", control.rows)).ok
```

Para outra família, reutilize [o grafo](../backend/tests/h3_finance/ocr_graph.py) com células autorais. Registre o par em `cases.py` e o comando em `mechanisms.py`. Preserve os gabaritos quando promover um diagnóstico. Acrescente uma PF apenas se a mutação passar indevidamente com as propriedades aplicáveis. Registre a primeira divergência, os testes e as lacunas na [memória](knowledge.md), sem transportar fragmentos, identificadores ou medidas particulares.

## Diagnóstico e reprodução

A partir de `backend`, use somente casos sintéticos. O registro JSONL guarda parâmetros, linhas, referência, observação, semente e veredito. Use um caminho novo em uma pasta temporária existente. O replay reconstrói a referência e recusa um contrato alterado. Compare a mesma entrada na base e na candidata.

```powershell
$proof = Join-Path ([IO.Path]::GetTempPath()) ("h3-" + [guid]::NewGuid() + ".jsonl")
& $py -m tests.h3_finance quick --case cancel-csv-0 --record $proof
& $py -m tests.h3_finance replay --input $proof
```

- Código 0 exige casos executados, sem falha ou inconclusão. Código 1 sinaliza divergência, recusa excessiva, dúvida liberada ou verificação inconclusiva. Um erro de configuração ou exceção exige corrigir o ensaio antes de interpretar o resultado.
- Uma expectativa vazia admite exclusão ou recusa justificada. Uma expectativa indeterminada exige suspensão. Um válido recusado perde disponibilidade. PF13 sem seleção observável e PF04 sem controle ficam inconclusivas. A ausência de um gatilho não comprova a propriedade.
- Para promover uma correção, mova o mesmo cenário de diagnóstico para a parte obrigatória de `CASES`, sem mudar fatos ou critérios. Confirme a falha na base e o sucesso na correção. O pytest coleta a nova regressão automaticamente. Mantenha uma contraprova com efeito oposto.
- Para criar um caso, declare a ocorrência e o efeito antes da representação. Uma mudança semântica como cancelamento, novo titular ou troca de papel exige outra referência. Em uma transformação neutra, preserve os fatos e compare com a variante zero. Recuse entradas inválidas, campos ausentes e misturas sem interpretação comprovada.

## Exploração opcional

Use um venv exclusivo com Python 3.12 a partir de `backend`. O pré-voo confere versões fixadas, origem dos módulos e checkout. Não instala nada. A lista extra fica restrita aos testes e não integra a instalação padrão.

```powershell
& $py -m pip install -r tests/h3_finance/requirements-h3.txt
& $py -m tests.h3_finance explore --examples 40 --seed 46172
& $py -m tests.h3_finance explore --case question-csv-0 --examples 20 --seed 46172
```

A exploração padrão parte dos controles obrigatórios. Um diagnóstico exige seleção explícita por nome. O orçamento é um máximo de exemplos gerados. Um par neutro faz duas leituras. Para repetir uma descoberta prefira `--record` e `replay`, pois sementes dependem das versões e estratégias. As [estratégias compostas](https://hypothesis.readthedocs.io/en/latest/reference/strategies.html) geram datas, centavos, históricos, papéis e listas válidas. Comece com poucos PDFs e XLSX.

Para reduzir uma falha específica, use [`reduce_failure`](../backend/tests/h3_finance/generative.py) com uma função que exija o mesmo mecanismo e um controle correto. Exemplo de uso em uma sessão Python em `backend`, para um crédito cancelado que apareceu junto ao estorno.

```python
from dataclasses import replace
from tests.h3_finance.cases import Scenario
from tests.h3_finance.generative import reduce_failure
from tests.h3_finance.reader import check

def extra_credit(s):
    before = check(replace(s, kind="pair"))
    after = check(s)
    return before.ok and after.result == "divergence" and after.observed.entries == before.observed.entries

small = reduce_failure(Scenario("cancel"), extra_credit, 80, 46172)
assert extra_credit(small)
print(small)
```

Sem testemunho dentro do orçamento, a busca pode encerrar com `NoSuchExample`. Confira os dois documentos e o vínculo causal antes de promover o caso reduzido. A [API do Hypothesis](https://hypothesis.readthedocs.io/en/latest/reference/api.html) não garante mínimo global. A redução é dirigida pelo predicado e não roda em cada chamada de `explore`.

## Independência do relógio

Em `backend`, execute `python -m tests.h3_finance quick --mechanism relogio`. PF35 lê a mesma declaração mensal em cinco [relógios locais ao teste](../backend/tests/h3_finance/clocks.py), inclusive quando o UTC já mudou de ano e Brasília ainda está em dezembro. Cada par deve preservar os fatos, as linhas de origem, a recomendação de revisão por cobertura parcial e as identidades do OFX. A concordância entre duas leituras com o mesmo erro também falha. As datas e os FITIDs de referência são fixos e independentes da execução.

Os [casos de seção e virada](../backend/tests/test_documentary_year.py) exercitam títulos fragmentados, calendários bissextos, ordem inversa, conflitos e ausência de autoridade. PF35 não compara horários operacionais de geração de arquivo. Preserve a distinção ao acrescentar novos leitores.
