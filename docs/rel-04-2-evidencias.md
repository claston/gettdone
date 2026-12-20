# EXP-038 · REL-04.2 · Cobertura de extratos do Banco do Brasil

## Parecer executivo

A leitura do extrato sintético S01 recuperou os dois lançamentos da segunda página. O Free e o worker PRO entregam os quatro movimentos. O OFX conserva R$ 130,00 em 02/07 e R$ 160,00 em 04/07, cada qual no seu bloco. Sem períodos declarados, a análise recomenda conferir a continuidade e deixa o saldo global em branco. No controle com períodos consecutivos comprovados, o saldo global é R$ 160,00. Nenhum campo ou passo obrigatório foi acrescentado.

A investigação complementar reproduziu a mesma perda no autoatendimento BB com colunas C/D, inclusive no PDF textual. A correção cobre os dois leitores. A incidência em produção permanece desconhecida. A amostra real congelada continha somente falhas. Nenhuma delas passou a ser aceita.

A [especificação e matriz CD-01 a CD-10](rel-04-2-especificacao.md) precedeu as intervenções em `f0c13c1` e `65d829f`. Os [testes permanentes](../backend/tests/test_bb_document_coverage.py) usam dados fictícios. O [mapa de contratos](financial-contracts.md) descreve as políticas aplicáveis.

## Investigação e decisões

1. A seleção por conta e a segmentação antecedem a leitura. `statement_blocks` reconhece mudança de período explícito ou, na ausência de período, abertura datada diferente que inicia a grade. A primeira linha datada precisa conter o rótulo para esse segundo caminho. Um cabeçalho ausente ou a distribuição da mesma linha visual em várias células pode deixar tudo no mesmo escopo.
2. Em `bb_signed_ocr`, as colunas Dia, Lote, Documento, Histórico e Valor delimitam janelas ao redor de cada quantia. O primeiro Saldo ou Saldo Atual encerrava tanto o laço de valores como o de páginas. A existência desse saldo também dispensava a verificação das datas órfãs. A extração acabava antes da identificação OFX.
3. Em `bb_cash_ocr`, a montagem da grade, o laço de páginas e o de datas terminavam no primeiro fechamento. O leitor atende também a `followup_native_tables`. A contraprova com `grid_pdf` verificou o caminho textual. Nos modelos nativos por linha, `_bb` e `parse_bb_split` têm outras regras. Eles rejeitam movimentos posteriores sem reinício identificado e o primeiro reconhece seções de aplicações e lançamentos futuros. Os testes em `test_multi_period_statements.py` cobrem a divisão nativa, inclusive 72 páginas.
4. A faixa de confiança alta pode produzir `safe_to_export`. Em S01, os dois controles conferiam, o número esperado de linhas vinha das próprias linhas emitidas e não havia indicação de paginação faltante. `validate_statement_completeness` verifica contadores e mensagens, sem provar cobertura da grade. A proteção de `_original_visual_provenance` olha páginas sem referências em uma rota visual específica. Ela não comprova a leitura do restante de uma página já utilizada.
5. O leitor agora percorre as células posteriores. Com nova abertura, fecha o escopo anterior e reinicia os controles. Sem abertura, mantém a soma e deixa de considerar o saldo intermediário como terminal ao receber outro movimento. Datas e valores ambíguos usam as exceções existentes. Divergência aritmética mantém linhas e sinaliza revisão. O diagnóstico do bloco divergente não é deslocado para um lançamento de um bloco íntegro.
6. A camada comum não eliminava as duas transações. Entretanto, duas reconstruções de `PdfParseResult`, em `_with_parse_observability` e no gateway de texto, perdiam `block_evidence`. Após corrigir só a leitura, quatro movimentos chegavam ao exportador sem a partição necessária para os saldos. A cópia com `replace` preserva os campos e a composição com anexos mantém os blocos. `combine_verified_blocks`, `combine_statement_results`, a captura de evidências e o escritor vigente continuam responsáveis por continuidade, proveniência e projeção.
7. A geometria permite reconhecer o início da grade nos dois leitores sem juntar linhas arbitrárias de todos os bancos. Não há nova chamada de OCR, etapa de IA ou releitura do PDF. A varredura passa a incluir as páginas que eram abandonadas. Mantêm-se os custos de associação de linhas e combinação de blocos existentes. Não houve ensaio de capacidade ou orçamento de desempenho.

**Inspeção proporcional.** Banpará percorre as páginas e confere a posição ao fim. A fatura Caixa tem verificação de células monetárias não consumidas na região lida. A separação de anexos e seções futuras é específica de cada modelo. O exame de código não certifica cobertura universal. Nenhum leitor de outra instituição foi alterado. O repasse compartilhado de evidências pode afetar extratos OCR de outros bancos com blocos já reconhecidos. Não há mudança no tratamento de separadores, inferência de sinal, esquema, incorporação ou dados já salvos.

## Matriz financeira

Na referência `9ee4c20`, os quatro testes iniciais falharam. O parser e os dois canais entregaram duas linhas em vez de quatro, e o caso ilegível deixou de produzir o diagnóstico esperado. Na sonda C/D em `65d829f`, as três contraprovas falharam, inclusive em PDF nativo.

| Entrada sintética | Antes | Depois |
| --- | --- | --- |
| S01, páginas isoladas | 2 linhas por página. Fechamentos 130 e 160 validados | Mesmos movimentos e controles |
| S01, duas páginas sem período | Um escopo, +50 e −20, 100 → 130. HTTP 200, lote concluído, sem aviso, seguro. OFX com 2 STMTTRN | Dois blocos, +50, −20, +50, −20. 100 → 130 e 130 → 160. HTTP 200, lote concluído, revisão de continuidade. OFX com 4 STMTTRN e 2 LEDGERBAL |
| Páginas 1 e 2 com períodos 01–02 e 03–04/07 e BRL declarados | 4 linhas e saldo global 160. OFX com um fechamento, sem moeda | 4 linhas, saldo global 160, 2 fechamentos, períodos e BRL em cada resposta. Seguro |
| Continuação sem abertura e apenas o crédito de 03/07 | 2 linhas, seguro, saldo 130 | 3 linhas, revisão e nenhum fechamento publicado |
| Último saldo impresso 160,01 | 2 linhas, seguro, saldo 130 | 4 linhas, revisão, somente o primeiro controle elegível no OFX |
| Sinal ou valor ilegível na segunda página | O trecho anterior era considerado seguro | Diagnóstico de ambiguidade, sem inferência pelo saldo |
| C/D em duas páginas, OCR e PDF nativo | Um débito de 20 em 01/07, saldo 80 em 31/07 | Débitos de 20 em 01/07 e 01/08, saldos locais 80 em 31/07 e 60 em 31/08. Revisão |

Em S01, as aberturas impressas são de 30/06 e 02/07/2026. Os saldos diários usam data zero no papel. As datas OFX vêm dos fechamentos datados. Os créditos de 01 e 03/07 têm histórico “Pix Recebido CLIENTE TESTE” e documentos 10001 e 10003. Os débitos de 02 e 04/07 têm histórico “Pagamento de Boleto” e documentos 10002 e 10004. Entradas de 100, saídas de 40, líquido de 60. Os dois primeiros movimentos pertencem à página 1 e os dois últimos à 2. A indicação de revisão é “Validação automática incompleta”, com orientação para conferir os limites de cada trecho. Os 130 e 160 representam posições sucessivas e nunca devem ser somados.

## Identidade e reimportação

O escritor V2 e seus vetores permanecem intactos. A tabela compara a mesma entrada nas duas versões. As datas abaixo são de julho de 2026. A variante declarada é um teste extra, fora dos 90 PDFs protegidos. A conta publicada é 987654, agência 1234. O processamento anterior descartava a declaração de moeda, embora os movimentos estivessem completos. O repasse de BRL recupera o escopo e altera as quatro chaves. Em S01 não há moeda declarada e o valor de compatibilidade de conta do escritor não comprova titularidade.

| Entrada e dia | FITID anterior | FITID novo |
| --- | --- | --- |
| S01 · 01 | `827d7eb3a4fcdce8587d9d21df48a71e` | igual |
| S01 · 02 | `9fa2e430272ad94210a149b233a46142` | igual |
| S01 · 03 | ausente | `0d1f0e5c0d07a0e457a5857d19362c4d` |
| S01 · 04 | ausente | `caaaf3bfec28ea603b37f626feb8a7e3` |
| BRL · 01 | `5352477c87560bcc4d07081c49f42306` | `122e133f882399862a02c776ef9994ee` |
| BRL · 02 | `85401062bac6267826094a2b7a7f5a27` | `274eb3e97fb0deef54c6682e9675e912` |
| BRL · 03 | `7fc2de85c0387dee484165a3df1fbc66` | `2014ed11f1f84211b4afaddb0149edd5` |
| BRL · 04 | `d352b6dcfffd6e2f79c7a939b26fd67b` | `995c75b1c456b05b27341d44bf2ff1dd` |

Uma reimportação de período já lançado pode duplicar movimentos, especialmente quando a moeda antes ausente altera todos os IDs. Conferir o período e a conta no sistema de destino antes de importar novamente. A reimportação interna da nova saída com BRL preservou os quatro FITIDs, saldos e datas. Nenhum arquivo antigo é regenerado em massa.

## Sensibilidade e limites

- M1 a M6 verificam a mesma projeção por campos, referências e origem física esperada, inclusive duas grades em uma página. M7 testa continuidade, posição terminal ausente e ambiguidade. Controles adicionais incluem três blocos, períodos consecutivos, sobreposição, lacuna, conta conflitante, página em branco, publicidade, cabeçalhos, rodapés, saldo zero e saldo desconhecido. O modelo BB explicitamente inativo é coberto em `test_review_recovery_lot.py`.
- O avaliador independente detectou a página removida e o falso seguro injetado. O guarda REL-03.6 detectou no OFX real a remoção de uma linha, a perda de uma repetição legítima, o centavo, o sinal invertido, o fechamento trocado pelo intermediário e a truncagem no primeiro bloco. A autocomparação sem mudança não acusou diferença.
- Na entrada, o centavo e o sinal alterados sem ajuste dos controles são detectáveis pela aritmética. A página 1 isolada é íntegra. Sem paginação ou outra evidência residual, somente a referência externa denuncia a página ausente. A conferência não detecta adulterações internamente coerentes de forma geral.

## Coorte local da EXP-037

Replay offline com seis originais, sete ocorrências, verificação de hash e rede bloqueada no processo. Quatro leituras nativas e três reidratações de OCR arquivado, sem nova chamada ao provedor. Os sete trios de etapa, subcódigo e classe da exceção coincidiram com a referência.

| Documento | Resultado |
| --- | --- |
| D01 Bradesco, D02 Santander | Recusas de validação mantidas. Respectivamente seção recente e subtotal ausente |
| D03 | Recusa mantida por ausência de padrão de linha. Natureza do documento e emissor inconclusivos |
| D04 BB assinado, duas capturas | Ambiguidade de OCR mantida. Separadores e alinhamento impedem confirmar a grade |
| D05 BB C/D | Recusa mantida por sinal ausente. A sonda que fornece o sinal em memória produz 156 linhas e não conta como recuperação |
| D06 Itaú | Recusa de validação mantida na data de abertura |

Recuperação real de 0/6 PDFs e 0/7 tentativas. Nenhum sucesso real auditável, transição para seguro ou nova falha observada nessa série. A classe econômica incerta de D03 e a leitura monetária de D04 não tornam o replay inconclusivo. Não existe amostra cega, denominador de produção ou estimativa de incidência. Nenhum dado de cliente foi versionado.

A primeira revisão C/D recusava o resumo de limite e CET de D05 mesmo na sonda de sinal suprido. A contraprova do apêndice passou a exigir ausência de data na coluna contábil, marcadores do quadro de custos e ausência de indícios de grade conflitante. Repetimos a sonda e recuperamos as 156 linhas com os controles validados. Essa simulação não autoriza suprir o indicador do documento real. O teste `test_cash_limit_summary_is_not_a_ledger_or_a_page_exemption` exige que uma linha ambígua nessa situação continue sendo detectada.

## Qualificação REL-03.6

Foram 48 observações offline com os instrumentos da [REL-03.6](rel-03-6-reproducao.md), 39 controles e nove arquivos sintéticos do serviço. O SHA-256 do CSV local desta execução foi `96929d01dd4fd1ccde58db888e3ea22636dbe4eade4fd50ba3ddd172ff4d41fe`. Os bytes incluem a data técnica de geração, que varia em outra execução.

| Artefato | Resultado financeiro e estrutural |
| --- | --- |
| S01 antes e depois | O leitor interno e ofxparse 0.21 leram 2 e 4 movimentos, respectivamente. OpenSP, libofx e ofxtools recusaram ambas as saídas sem CURDEF, DTSTART e DTEND. O dump parcial do libofx reproduziu os campos, apesar da recusa. |
| Períodos e BRL declarados | Na referência havia a mesma recusa estrutural. A nova saída passou nos quatro modos do OpenSP, em libofx 0.10.9, ofxtools 1.2.0, ofxparse e no leitor interno. Campos das 4 ocorrências iguais. |
| C/D sem período | Dois movimentos lidos internamente e por ofxparse. Mesmos limites estruturais de S01. |
| Continuação incompleta e saldo divergente | O leitor interno e ofxparse preservaram 3 e 4 linhas. Os leitores estritos recusaram os arquivos. Além da moeda e período ausentes, o OpenSP apontou STMTRS em resposta sem fechamento elegível. |

Não se presume conformidade de um OFX só porque o download ou a reimportação interna funcionou. Inventar moeda, datas ou saldo para satisfazer um importador violaria os contratos. A política de disponibilidade não foi alterada.

## H2 e governança H6

Os comparadores ativos executaram sobre o mesmo commit limpo com os aceites existentes. PDF e revisão retornaram código 0, respectivamente 90 e 170 casos, zero diferenças diretas e zero diferenças de geometria. As 119 diferenças da referência congelada coincidem integralmente com as herdadas. Nenhuma autorização nova foi registrada ou necessária nos guardiões. Os quatro FITIDs da variante BRL acima são uma diferença observada fora desse corpus.

Uma rodada intermediária sinalizou 18 diferenças no caso `bb_pending_marker_mismatch`. O aviso de depósito pendente foi deslocado de primeiro para terceiro em seis representações. A ordem foi restaurada na origem, antes da nova comparação. Não se alteraram baselines, tolerâncias ou comparadores.

| Referência efetivamente lida | Identificador |
| --- | --- |
| Base direta de PDF e revisão | `9ee4c2003bce460544b416c5b7c75f19ff556b81` |
| Árvore base de backend/app | `e6bc4b19253d4a5ff52fcf8c1d4c7f5afdae9671` |
| Referência de FROZEN_BASELINE | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Árvore congelada de backend/app | `b9ae7c48c668dafa2be4a77765db97c79335acf5` |
| SHA-256 do arquivo congelado | `b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25` |
| Commit da aplicação medido | `7d855759c93de782eaaf3b4279efdc2478836e94` |
| Árvore definitiva de backend/app | `046712c141c2b305e8c6fef88926214ed9a6481f` |
| SHA-256 da aplicação no comparador de revisão | `db05128379bc2bb967018c14d2e33ef235dfcce6b44141c1635e0f8b81efcc71` |
| SHA-256 do corpus gerado na rodada de 90 PDFs | `0ed261300310870fe5fed97f3ab068ed3ee5ac25b77d0e12b0b7681f6caa7158` |
| SHA-256 de cada lista vazia de diferenças diretas | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |
| SHA-256 das 119 diferenças congeladas herdadas | `97c3dd72490c33b9529c8135b3a83d0b2acaaf8af06658160ffff1972ec3a8c5` |

Os hashes das listas usam JSON compacto UTF-8, chaves ordenadas e caracteres Unicode literais. Para repetir na raiz, usar o venv do projeto. Os dois comandos abaixo consultam a referência direta da rodada local.

```powershell
$py = 'backend\venv\Scripts\python.exe'
& $py scripts/check_pdf_compatibility.py --base-ref 9ee4c2003bce460544b416c5b7c75f19ff556b81 --approvals docs/transaction-document-approvals.json
& $py scripts/check_review_compatibility.py --base-ref 9ee4c2003bce460544b416c5b7c75f19ff556b81 --approvals docs/transaction-document-approvals.json
```

## Contraprovas em outros bancos e validação local

O primeiro ciclo completo encontrou três regressões que não apareceram nos comparadores. Com a recuperação das evidências de cada bloco, passaram a ser publicados fechamentos sem data própria no Mercado Pago por OCR de texto e de tabela e no Banrisul textual com lacuna. A última movimentação não comprova a data do saldo. A elegibilidade de um fechamento entre vários blocos de PDF sem conta individualizada agora exige data local, além de validação. Permanecem os lançamentos, a partição e os controles datados elegíveis. A regra não modifica o tratamento de conta individualizada, OFX de origem ou extrato com bloco único. A regeneração de arquivos com evidências antigas de vários blocos sem data pode deixar de publicar esses saldos.

As contraprovas HTTP de `test_multi_period_statements_http.py` e `test_recovery_first_layout_batch_http.py` passaram com os casos de evidência e BB em um grupo de 82 testes. A prévia por nome não encontrou correspondência direta para os leitores BB, `verified_statements.py` e os três documentos. A seleção foi ampliada por comportamento para 67 módulos, incluindo HTTP, revisão, validação, exportação, FITID V2, bancos relacionados e PostgreSQL. Foram 1.065 aprovações sem omissões com `scripts/test_backend.py --impacted --workers 1` e caminhos adicionais.

No serviço HTTP local, `POST /convert` e a leitura do relatório retornaram 200 e o relatório inexistente retornou 404. A rota antiga `POST /analyze` retornou 405, como previsto na aplicação. No Free, os testes de navegador cobriram revisão, restauração e downloads, com editor em 320, 390, 768, 1.024 e 1.440 pixels. No PRO, 521 testes em 74 arquivos passaram com Node 24, além da sessão administrativa, lint e verificação de tipos. Ruff, navegação, UTF-8 e varredura de caracteres corrompidos passaram.

A suíte sem filtros, `scripts/test_backend.py --workers 1`, usou PostgreSQL 16 local descartável. Resultado em 23 min 11 s, com 6.856 aprovações, 5 testes pulados, 2 falhas esperadas e 3 avisos de depreciação. O módulo novo teve 31 aprovações. Dois testes pulados passaram em execução separada com o executável do Tesseract no PATH e o DSN específico da migração PRO. Três dependem do servidor PRO compilado e ficaram fora da execução local. As falhas esperadas já estavam descritas no corpus sintético de texto nativo, para datas ISO em linha e inferência de coluna de débito zerada. Nenhuma tolerância ou marcação foi alterada.
