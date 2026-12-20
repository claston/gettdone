# EXP-039 · REL-04.3 · Recuperação de conversões reais

## Resultado executivo

Foram recuperados integralmente os três alvos, **3 dos 6 originais** e **57 de 57 movimentos** verificados. Os três controles continuam recusados. Não se observou redução de disponibilidade nos 90 PDFs ou nos 170 estados de revisão. Essa série foi selecionada por falha e já era conhecida. Não mede a taxa de conversão do produto.

A [especificação RC-01 a RC-12](rel-04-3-especificacao.md) foi versionada em `3c53dad`. Os [testes sintéticos](../backend/tests/test_native_document_recovery.py) foram congelados inicialmente em `67fac2a`. Os [contratos financeiros](financial-contracts.md) continuam comuns ao Free e ao PRO. Nenhuma mudança de banco de dados, serviço externo, incorporação, jornada ou regra do escritor.

## Método e referência privada

A PR #736 já estava integrada. Checkout de trabalho independente a partir da main `104c3c5029b9e92b866d9ff6855efd337c6edf9d`. Leitura dos relatórios 03, 04, 05, 06 e 08 da EXP-037 e das evidências da [EXP-038](rel-04-2-evidencias.md). Os sete replays usaram os mesmos bytes verificados por hash, com nome neutro. A classificação inicial, o roteamento e a extração até a recusa voltaram a produzir os sete trios históricos de etapa, motivo e exceção. Nenhuma recusa gerava arquivo, lista de movimentos, recomendação de segurança ou avisos de linha.

D01, D02, D03 e D06 tiveram leitura nativa integral até o ponto de falha. D04, em duas capturas, e D05 tiveram reprodução parcial com o OCR arquivado, verificação do hash preparado, páginas, palavras, linhas, coordenadas e vínculos. Nenhuma nova chamada de OCR ou IA. Os testes de serviço usaram apenas HTTP local, armazenamento privado e identidades fictícias. Não houve consulta à produção, ao S3 ou a banco de produção.

A referência financeira foi fixada antes da intervenção. A conferência usa o texto do original por região e a grade de glifos do PDFium, com agrupamento e contas decimais próprios. Compartilha o decodificador de PDF com a aplicação. Não é uma segunda captura nem transcrição visual cega. A associação por página e coluna foi comparada na ordem física, sem eliminar repetições. A memória de cálculo, os históricos e as saídas reais estão exclusivamente em `tmp/rel043/` no checkout original, ignorado pelo Git. Os arquivos `before.json`, `oracle*.json`, `verified.json` e os diretórios de conferência registram os campos individuais. Dados identificáveis não acompanham esta entrega.

## Antes, esperado e depois

Todas as falhas de entrada ocorreram na etapa de leitura. E indica falha técnica, C indica evidência inconclusiva e D indica recusa justificada pela evidência disponível ao conversor. A não afirma validação bancária externa.

| Documento e leitor | Antes | Testemunha independente | Depois e segurança |
| --- | --- | --- | --- |
| D01 Bradesco Net Empresa mensal | E. Validação exigia a grade principal mesmo com declaração de vazio | 5 movimentos, 3 créditos e 2 débitos, 2 datas, 5 documentos e 4 referências distintas | A. 5/5, 5 posições, abertura, totais por direção e fechamento conferidos |
| D02 Santander consolidado inteligente | E. Resumo exigia subtotal de débitos | 4 créditos, 2 datas, 3 documentos e uma linha sem número | A. 4/4, 2 posições, limites e total de créditos conferidos. Nenhum subtotal de débito fabricado |
| D03 instituição indeterminada | C. Pista de layout Caixa sem confirmação de emissor, nenhum padrão de linha selecionado | A data e a referência justapostas e a sobreposição de campos impedem certificar a natureza do relatório | C. Mesma recusa, sem atribuição de conta ou banco |
| D04 BB lançamentos assinados, duas ocorrências | D. Ambiguidade monetária no OCR fragmentado | Separadores mistos e alinhamento sem confirmação em seis páginas | D. Duas recusas mantidas, sem inferência de centavos |
| D05 BB autoatendimento C/D | D. Falha de validação no indicador do movimento | OCR sem sinal da operação. O indicador adjacente pertence ao saldo | D. Mesma recusa. A simulação da EXP-037 não conta como recuperação |
| D06 Itaú Empresas mensal com aplicações automáticas | E. Data inicial tratada como exclusiva | 48 movimentos em duas páginas, 24 de cada sinal, 12 datas, 46 pares distintos de data e valor | A. 48/48, 9 posições de caixa e 8 de investimento, sem duplicar resumos |

| Alvo | Evidência de controle | OFX | CSV | XLSX | Revisão e proveniência |
| --- | --- | --- | --- | --- | --- |
| D01 | Cada posição e o total reconciliam. A agência no quadro de conta tem um zero inicial a mais que no cabeçalho abreviado. O arquivo mantém a grafia do quadro | 5 | 5 | 5 | Seguro, sem alerta. 5 regiões e 5 referências de linha |
| D02 | Resumo e tabela coincidem. Nenhum sinal de débito na coluna. Não se preenchem os dois saldos intermediários ausentes | 4 | 4 | 4 | Seguro, sem alerta. 4 regiões e 4 referências de linha |
| D06 | 9 aplicações ou resgates separados dos 39 demais movimentos, incluindo rendimentos. Caixa inicial calculado pela primeira posição. Caixa final impresso e agregado conferidos separadamente | 48 | 48 | 48 | Seguro, sem alerta. 48 regiões e 46 referências de linha. As duas primeiras ocorrências têm página e região, sem número textual |

Os três controles não produziram nenhum dos três formatos, antes ou depois. Nenhuma aceitação fora dos alvos. A soma de créditos, débitos e líquido foi verificada por arquivo em decimal. Os valores reais permanecem privados. Não se somam saldos de contas diferentes. As 57 ocorrências têm dia, centavos assinados, histórico completo recomposto, referência quando presente e página correspondentes. Na testemunha Santander, dois espaços de fim de linha foram eliminados na comparação de termos. A verificação literal do OFX preserva a pontuação. CSV e XLSX seguem a normalização textual do produto.

## Diagnóstico e decisões

1. **Bradesco, CF-01 a 03 e 06.** O corte no título dos últimos lançamentos deixava a consulta sem linhas, antes de chamar o leitor da única grade. A declaração de inatividade precisa ocupar a faixa entre a identificação da consulta e o título, descontado o aviso institucional reconhecido. Texto contraditório, segunda tabela posterior e ausência de total impedem aceitar a seção autônoma. Duas seções ativas continuam com controles próprios. A página inicial do caso coberto contém a declaração e o título. Outros arranjos não foram certificados.
2. **Santander, CF-03, 05 e 06.** O resumo recusava a edição inteligente sem total de débitos antes de examinar a grade. Só a ausência do rótulo permite tentar a leitura unilateral. Exige créditos positivos, coluna de débito fisicamente vazia, abertura e fechamento. Um rótulo ilegível ou um débito residual bloqueia. Divergência aritmética de um centavo nos créditos requer revisão. A edição básica conserva o tratamento anterior.
3. **Itaú, CF-01 a 05.** A primeira data pode coincidir com a posição de abertura. A data da própria posição sai do conjunto que pode datar movimentos. Preservam-se as datas de grupo entre páginas, a coluna contábil, o limite superior, a distinção entre caixa e aplicação e o corte no saldo final. O mês vem do título datado com agência, conta e paginação. As datas de posições não determinam a janela OFX.
4. **Histórico Bradesco.** O corte entre bases de valores era aplicado a centros de caracteres. Numa grade compacta, a primeira linha do segundo histórico acompanhava o primeiro. Na seção autônoma, os limites usam centros dos dois valores vizinhos. Conferir apenas saldos não detectava a troca.
5. **Emissor compartilhado, CF-11.** O nome de coluna “Rendimento” também é um alias do catálogo. A tabela de investimentos de um anexo substituía indevidamente o código de Itaú pelo de Banco Rendimento. A busca de emissor para quando encontra esse cabeçalho de colunas. O nome explícito do banco continua válido. A proteção é compartilhada. As decisões de data, vazio, subtotal e alinhamento ficam nos respectivos leitores.
6. **Moeda e período, CF-10 e 11.** Os novos caminhos repassam ao contrato vigente a moeda comprovada nas colunas de lançamentos. Não se infere BRL pelo banco, pontuação ou saldo disponível. No Itaú a janela mensal era perdida entre o título e a exportação. A prova do mês foi separada da primeira data de caixa. Não foi criada regra geral para reinterpretar arquivos antigos.

## Generalização e sensibilidade

Os três testes positivos iniciais falharam em `104c3c5` nas mesmas validações das amostras. Nove contraprovas já passavam. Três casos reservados foram executados somente após as correções. São variantes sintéticas de desenvolvimento e não documentos reais inéditos.

| Reprodução mínima sintética | Falha antes da correção | Resultado depois |
| --- | --- | --- |
| `test_bradesco_recent_only` | A grade principal vazia abortava antes da grade recente | `2f9a051` recuperou os dois lançamentos com a mesma referência, sinais opostos e fechamento zero |
| `test_santander_credit_only` | A falta do subtotal de débito interrompia a leitura | `222c288` recuperou o único crédito e conferiu o resumo |
| `test_itau_first_day_inclusive` | O primeiro dia era recusado apesar de impresso na grade | `3748f90` preservou quatro movimentos e a posição final de caixa |

As provas complementares `test_bradesco_tight_two_line_debit`, `test_investment_column_cannot_replace_issuer`, `test_currency_of_posting_columns` e `test_itau_declared_month_is_not_the_first_cash_day` cobrem os defeitos descobertos no confronto com os originais. A compatibilidade adicional está em `test_existing_export_identity_scope_is_unchanged` e a contraprova de completude em `test_new_recent_ledger_does_not_hide_a_later_table`.

| Banco | Positivos ou relações | Negativos e revisão |
| --- | --- | --- |
| Bradesco | M1 espaços e quebra em duas linhas, M2 continuação na página seguinte, M3 novo nome, M4 alteração de ano e centavos com posição zero, M6 atendimento após o total. Documento repetido e lançamento em duas linhas apertadas | Consulta incerta ou contraditória, total retirado e outra grade após o encerramento |
| Santander | M3 nome, M5 ausência ou presença de zero no subtotal, M7 dois créditos idênticos com total atualizado. Mesmas ocorrências e limites em M5 | Rótulo ilegível, débito real, célula residual ilegível e centavo a mais ou a menos no subtotal |
| Itaú | M3 nome, M4 outra data de abertura, M6 anexo, M8 objetos de texto reordenados. Caixa isolado e caixa com aplicações | Data anterior, ausente ou inválida, saldos ou totais incorretos, falta de aplicação ou totalizador comprovadamente necessário |

O teste `test_sensitivity_of_recovered_exports` usa `snapshot_difference` da REL-03.6. A autocomparação passou e dez alterações deliberadas foram detectadas. Exclusão simples, exclusão de repetição, centavo, sinal, data, conta, saldo inserido como movimento, movimento substituído por saldo, truncagem e fechamento contraditório. Esse comparador tem acesso ao arquivo de referência. Na entrada, o leitor pode identificar um controle incompatível, data fora de contexto, estrutura truncada ou sinal ilegível. Uma edição internamente coerente de conta, dia, repetição ou cobertura pode exigir referência externa. Os testes não demonstram detecção universal de adulteração.

## Jornada, paridade e identidade

Em cada alvo o serviço local recebeu o PDF por `POST /convert`. No Free o armazenamento temporário foi consultado novamente em `/convert-edits` sem alterações. No PRO o lote local foi submetido, processado pelo worker com o original em memória, revisado e reaberto pela rota de lote. Não se reconstruíram autenticação, filas nem armazenamento de clientes. Os quatro estados de cada arquivo produziram as mesmas ocorrências e FITIDs. Download por `/convert-report`, conferência de CSV, células de XLSX, cabeçalho e movimentos OFX. A reimportação interna preservou os 57 identificadores de origem. Reexportar conservou FITID, banco, agência, conta, moeda, datas de lançamento, quantias, documentos, históricos, saldo e data de referência. Os três OFXs passaram em `inspect_profile`. Os testes HTTP retornaram 200 na conversão e no relatório, 404 para identificador inexistente e 405 na antiga rota `POST /analyze`.

Não havia FITID emitido para os seis documentos na referência. São 57 IDs novos e distintos. Na amostra histórica houve zero FITID alterado no resultado final. Uma nova leitura de outra representação pode mudar a moeda comprovada e com isso os IDs. Em particular, M5 verifica movimentos e controles. Uma edição que já era aceita com subtotal explícito conserva a projeção histórica, que pode omitir a unidade. Não se promete identidade entre representações que publiquem unidades diferentes. Conferir conta e período antes de reimportar dados que já existam no destino.

## Regressões intermediárias e H6

- O gabarito de históricos expôs a transferência de texto entre duas linhas do Bradesco. A auditoria de código bancário expôs a troca 341 → 633 no Itaú. O primeiro OFX do Itaú também ficou sem janela. Os testes de associação, coluna monetária e mês declarado falharam antes dos respectivos ajustes. Um teste novo usava uma chave de métrica genérica ausente no mensal Itaú. A asserção passou a verificar o diagnóstico e o fechamento próprios desse leitor.
- Em `667cda3`, o comparador de PDF acusou 64 diferenças diretas em quatro casos Bradesco, 21, 21, 11 e 11 respectivamente na ordem da tabela. Houve 60 variações de coordenadas ou alturas em cinco representações e quatro arquivos OFX com BRL adicional. A lógica específica da grade autônoma foi isolada. A geometria dos arquivos que já convertiam foi restaurada.
- Em `72722b7`, uma comparação complementar com três fixtures antigas revelou mudança de moeda no Santander e no Itaú, além do período no Itaú. A aplicação anterior foi lida da árvore idêntica da #736. A captura nova ficou restrita ao contexto recuperado. Os três OFXs voltaram a coincidir após descontar o horário técnico do servidor. Uma segunda grade após o total também foi detectada por contraprova adicional e passou a bloquear a leitura ambígua.
- As diferenças abaixo foram descartadas. A coluna central é simultaneamente a referência anterior e o resultado final confirmado. São apenas dados sintéticos. A mudança transitória de escopo podia duplicar lançamentos em um importador. Nenhum aceite novo foi aplicado ou necessário para a árvore entregue.

| Caso e ocorrência | Antes e final | Intermediário descartado |
| --- | --- | --- |
| bradesco_missing_period · 1 | `d491faac4468a03ff7566831dafbdb21` | `9821ba36418778f8c6c4a13c92859e70` |
| bradesco_missing_period · 2 | `a79ab5273c7f2b181a909a0bc8272fb1` | `4e836e028ae8d937fdf1d6e33fdb13c6` |
| bradesco_missing_period · 3 | `851b34440c7ef7c8be7b065b9a09b1dc` | `a8f0c7a57bc90c1601481dc561fd133a` |
| bradesco_native_wrapped · 1 | `e8965ee573c4df5f60e0c0140cdfea3e` | `243e99e43479aeef775eb02e08cd461d` |
| bradesco_native_wrapped · 2 | `c720e38f5bba9e6711274cc7a11d4c88` | `28db5ab119ebc2ea676cc67f0a630b88` |
| bradesco_native_wrapped · 3 | `97c9ab22c012c2c356fc7c861a53d0e9` | `ccac692ae75dacd67c59c967e535dd18` |
| bradesco_printed_totals_diverge · 1 | `7cf6f718e74790899020238aff871b4b` | `dadad4394cc1e1ff42ad3440460aea80` |
| bradesco_printed_totals_diverge · 2 | `b456bfa1fbbb23fbbe5486ff4a46ef88` | `470368ab1e09622c95fa852b54178c76` |
| bradesco_reordered_header · 1 | `7cf6f718e74790899020238aff871b4b` | `dadad4394cc1e1ff42ad3440460aea80` |
| bradesco_reordered_header · 2 | `b456bfa1fbbb23fbbe5486ff4a46ef88` | `470368ab1e09622c95fa852b54178c76` |
| cash · 1 | `19c1d3b672b5b0c25e1fb7221827ac21` | `e72830b5b1aa01a70df35dc55145d79f` |
| cash · 2 | `81c28cc9829610968d485e1d498c2441` | `3e90bbfa06f49846410ecd2081c73218` |
| monthly · 1 | `19c1d3b672b5b0c25e1fb7221827ac21` | `e72830b5b1aa01a70df35dc55145d79f` |
| monthly · 2 | `c335184fcf3573adf6f157c507fd54f9` | `a16bebd2099baf594f0cebae96fba948` |
| monthly · 3 | `81c28cc9829610968d485e1d498c2441` | `3e90bbfa06f49846410ecd2081c73218` |
| monthly · 4 | `39e26af47e03564bcea54328cc33cc46` | `c12ac35402702151303abbc86dbc1d3c` |
| consolidated · 1 | `75cdc5157b5439548abafd05daa1c30c` | `4b77b32962b204259475f3618d17e225` |
| consolidated · 2 | `4eee59ad413f8972b99955b96080e644` | `56932c0aaf7f08e90db0619b5255fad2` |

As referências foram extraídas dos dois relatórios gerados, do caminho `FROZEN_BASELINE` importado pelo comparador e das árvores Git correspondentes. Listas de diferenças em JSON compacto UTF-8, chaves ordenadas e Unicode literal.

| Medição | Identificador |
| --- | --- |
| Base direta comum | `104c3c5029b9e92b866d9ff6855efd337c6edf9d` |
| Árvore base de backend/app | `046712c141c2b305e8c6fef88926214ed9a6481f` |
| free_converter_document_baseline.json | `b2cbaa28f64f3ee575fca43a394ea0d0d6e550061dac1722261549c488c01f25` |
| Referência congelada | `26d1b7b231daa09d69d68ee0fcfed515cef8ec4b` |
| Árvore congelada de backend/app | `b9ae7c48c668dafa2be4a77765db97c79335acf5` |
| Commit medido | `f4295bf41032fbaf52f23da11711c7a850067054` |
| Árvore definitiva de backend/app | `a07b336ff9de732f832de8ce325c3795e676e72e` |
| Aplicação no comparador de revisão | `2a071d4fbbd6f3705711887e8168fd8b77bf2c1090a0570bf62f06d288e57364` |
| Corpus gerado dos 90 PDFs | `5a4e1178b077608efe8c0814f46c4f654d9aa30fca58dee12e66a3b51ef78582` |
| Lista vazia de cada comparação direta | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |
| 119 diferenças congeladas, todas herdadas | `b0b6d4320e98db82dc949bcfeb48329f710bb2642b027fc34a6b077608d68ecd` |

## Validação final

A matriz financeira completa está em `tmp/rel043/matriz-privada.md` no checkout original. Não é necessária para executar as provas sintéticas da branch.

| Prova | Execução e resultado |
| --- | --- |
| Recuperação, identidade e contratos anteriores | Na suíte final, 33 casos em `test_native_document_recovery.py`, 20 em `test_ofx_identity.py`, 41 em `test_ofx_qualification.py` e 31 em `test_bb_document_coverage.py` aprovados. Incluem as três reproduções, as variantes reservadas, M1 a M8, a sensibilidade, os Golden Vectors e a proteção entre páginas. |
| Histórico H2 | `scripts/check_pdf_compatibility.py` e `scripts/check_review_compatibility.py` com `--base-ref 104c3c5`. 90 PDFs e 170 estados. Zero diferenças diretas, de geometria ou erros. As 119 diferenças contra a referência congelada já existiam. Sem modificação dos comparadores ou da TIA. Não se aplicou um limite de desempenho no comparador local. |
| Qualificação OFX | `scripts/qualify_ofx.py` com 39 controles e 6 saídas sintéticas novas. Para as seis, OpenSP 1.5.2 aceitou as quatro modalidades e libofx 0.10.9, ofxtools 1.2.0, ofxparse 0.21 e o leitor interno coincidiram nos campos avaliados. SHA-256 da planilha local `2f677956388ea64b4421c02fcbb825f7c7b50a8828f142c40e734f798a9cf3ea`. A qualificação externa não recebeu arquivos de cliente. |
| Backend completo | `scripts/test_backend.py --workers 1` sem filtro, PostgreSQL 16 descartável, Tesseract e temporário exclusivo. 6.891 aprovados, 3 pulados, 2 falhas esperadas e 3 avisos em 36 min 52 s. Os três testes de navegador opcionais foram executados separadamente. As falhas esperadas são casos já marcados do corpus. |
| TIA ampliada | Prévia com `--impacted --dry-run --explain`, depois `--impacted --workers 1` e módulos explícitos de leitores, identidade, controles, revisão, persistência, qualificação e HTTP. Seleção final de 83 módulos, 1.401 aprovados, nenhum pulado e 2 avisos em 302,75 s. |
| PRO e verificações estáticas | 521 testes em 74 arquivos, tipos, lint e build de produção com webpack. Ruff de aplicação e testes, UTF-8, mojibake, navegação e teste da sessão administrativa aprovados. Não houve alteração de tela ou mensagem ao cliente. |
| Navegador Free | `smoke_free_review_frontend.py` e `smoke_free_editor.py` aprovados, incluindo larguras de 320, 390, 768, 1.024 e 1.440 px no editor. |

O teste PRO de edição com dois editores e PostgreSQL passou, assim como os de relatórios e navegação ociosa. Dois testes opcionais da Central falharam também na base. `test_financial_center_browser.py` procurou o campo de mês “De” onde aparecem datas inicial e final. `test_document_conference_browser.py` não encontrou a região de conferência e a tela exibiu um erro de operação. A comparação usou `f44e3ca`, com árvores de aplicação, PRO e scripts idênticas às de `104c3c5`. Não se comprovou a causa do erro de operação. Essas jornadas ficam fora do conversor.

No PRO, `smoke_pro_workspace.py` excedeu inicialmente o orçamento de abertura de 12 s (17,299 s e 13,137 s). `smoke_pro_pdf_sync.py` excedeu o prazo para “Salvo”. Com a mesma interface e os scripts da base, o lote abriu em 11,206 s e expirou ao aguardar “Salvo”, enquanto a sincronização passou. Na repetição final isolada da branch, ambos passaram sem mudança de limites, com atraso simulado de 6 s no recibo, abertura em 9,191 s e edição em 120 ms. A sincronização cobriu 30 páginas e 541 lançamentos sintéticos. A variação não permite isolar uma causa de desempenho.

O ambiente local tinha memória e disco limitados. A execução completa intermediária em `72722b7` foi interrompida para corrigir a identidade antes da repetição integral. Foi necessário compactar arquivos SQLite temporários já concluídos e liberar cache local de build. Nenhuma seleção parcial substituiu a suíte completa. O PostgreSQL temporário foi encerrado e removido após as verificações.

## Avaliação de engenharia

Três bloqueios primários investigados e corrigidos. A conferência posterior isolou quatro problemas adicionais de histórico, emissor, moeda e período. As três recusas de controle foram reproduzidas, sem tentativa de correção. As regressões intermediárias foram tratadas sem intervenção humana nas decisões financeiras, mudança de tolerância, manifesto, vetor ou métrica. O risco de inferência excessiva recomenda ampliar futuramente a caracterização histórica com extratos posicionais que já convertiam, em especial o mensal Itaú e o Santander simples com resumo completo. A TIA por nome não alcançou diretamente os dois leitores nem `verified_statements.py`.

O próximo passo recomendado para a REL-04 é investigar a evidência do sinal ausente no BB C/D em atividade própria, separando releitura da célula, confiança e procedência. Uma hipótese a testar é que uma releitura local restrita à célula correta possa resolver parte das ambiguidades. A simulação anterior não autoriza completar sinais. Não se iniciou a EXP-040.
