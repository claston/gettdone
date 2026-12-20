# EXP-034 · REL-03.6 · Qualificação dos validadores OFX

**Parecer.** A queda de 23 para 20 aceitações nos 43 casos comparáveis da EXP-028 foi efeito da configuração do OpenSP. Com os dois ajustes de interpretação, **24 passaram em cada versão**. Na base atual, 36 dos 43 passam na gramática. Sete ainda têm falhas estruturais e há divergências de conteúdo mesmo entre os aceitos. Nenhuma ferramenta, isolada ou em conjunto, demonstra homologação comercial.

[Protocolo prévio](rel-03-6-especificacao.md) · [execução em PowerShell](rel-03-6-reproducao.md) · [CSV por arquivo e mutação](rel-03-6-resultados.csv) · [contratos CF-01/02/05/10/11](financial-contracts.md)

## O que cada instrumento comprova

O ensaio usa a main `f0c7999` após a [PR #734](https://github.com/claston/gettdone/pull/734). A árvore funcional `backend/app` é `e6bc4b19253d4a5ff52fcf8c1d4c7f5afdae9671`. Os instrumentos internos são os dessa revisão. A reprodução histórica troca o arquivo e mantém os leitores fixos. Não houve acesso a clientes, produção, serviços de OCR ou sistemas contábeis.

| Instrumento e origem | Responsabilidade e limite | Dependências, uso e distribuição |
| --- | --- | --- |
| [FDX OFX 1.0.2](https://financialdataexchange.org/wp-content/uploads/2025/12/ofx1.0.2spec.zip), maio de 1997 | Texto para semântica, DTD para ordem, cardinalidade e hierarquia. Os tipos básicos são PCDATA. A DTD não mede saldo, calendário nem comprimento. | Oito módulos locais, independentes do sistema operacional. Direitos reservados no pacote. Só se versionam referências e hash. |
| [OpenSP 1.5.2](https://openjade.sourceforge.net/doc/index.htm), onsgmls | Validação SGML estrita do corpo. Não lê o cabeçalho OFX nem avalia o contrato financeiro. | libosp5, um processo por modo e arquivo. Licença permissiva de James Clark com aviso, empacotamento Debian GPL-2+. Linux ou WSL. Diagnóstico e avaliação periódica. |
| [ofxtools 1.2.0](https://pypi.org/project/ofxtools/1.2.0/) | Construir o modelo com `convert()`. Só construir a árvore seria insuficiente. Pode ignorar extensões, advertir sem rejeitar e parar no primeiro erro. | Python, sem extras de rede. GPL-3.0-only. Windows/Linux, diagnóstico em memória. |
| [ofxparse 0.21](https://github.com/jseutter/ofxparse) | `parse(fail_fast=True)` com conta. Recuperação tolerante, inclusive de extratos incompletos. Campo ausente na API não prova ausência nos bytes. | Python, Beautiful Soup, lxml e six. MIT com aviso. Windows/Linux, diagnóstico em memória. |
| [libofx 0.10.9](https://github.com/libofx/libofx), ofxdump | Verificar código, presença de extrato, erros e linhas separadamente. Usa OpenSP e sua própria declaração e DTD 1.6. Não é confirmação independente da gramática 102. | Linux ou WSL. Um processo por arquivo. GPL-2+ com componentes sob termos próprios. Diagnóstico e avaliação periódica. |
| [Leitor interno](../backend/app/application/parsers/ofx.py) e [conversão](../backend/app/application/default_conversion_pipeline.py) | Extração e elegibilidade para reimportação são operações distintas. Aceitar um arquivo próprio não prova interoperabilidade. | Venv atual em Windows/Linux. Teste local e CI. |
| [Guarda H2](../scripts/free_converter_guard.py), [auxiliar de resposta](../backend/tests/ofx_response_helpers.py) e perfil restrito da EXP-034 | Bytes e comparação exata de artefatos, estrutura da resposta e expectativas de campos independentes. O detector de sequências UTF-8 é uma heurística do corpus controlado. Não aplicar a uploads arbitrários. | Código do projeto, biblioteca padrão para o perfil. Windows/Linux, nível 1. Sem nova distribuição externa. |

As referências de licença descrevem os pacotes consultados. Não se incorpora nem se redistribui componente de terceiro. Versões e dependências transitivas estão no [roteiro](rel-03-6-reproducao.md).

## Q1–Q2 · Causa e configuração do OpenSP

Conferimos as fontes da [EXP-026](rel-03-3-estrutura-ofx.md), [EXP-028](rel-03-4-texto-ofx.md), seus logs `.dtd`, scripts e discussão da [PR #731](https://github.com/claston/gettdone/pull/731). Não localizamos uma cópia autônoma da auditoria complementar. Repetimos as sondas com o pacote original, SHA-256 `e8de7cfbdf5d801ccd9ece4b3eeeb7e7620b6a16c16202fff5206ab54608a5f2`.

1. **Arquivo original.** Ofexfin1 §§2.1–2.4 e Ofexfin2 §5.1 separam cabeçalho e SGML. No perfil do produto, USASCII com página 1252, CRLF, separador em branco e ausência de BOM. A guarda lê os bytes antes de qualquer adaptação. O perfil também exige cabeçalho completo, ausência de controles e escapes válidos. UTF-8 e 1252 podem produzir os mesmos bytes ou leituras diferentes. A prova de divergência usa texto conhecido.
2. **DTD.** O ZIP não fornece declaração SGML ou catálogo. OFXMAIN abre o DOCTYPE e referencia sete módulos SYSTEM em minúsculas. O ensaio antigo expandiu as inclusões locais. Agora os oito arquivos são extraídos byte a byte com os nomes em minúsculas. `onsgmls -R -D . ofxmain.dtd N.modo`, catálogos e busca externos vazios, [declaração implícita](https://openjade.sourceforge.net/doc/sgmldecl.htm). Só nomes numéricos gerados pelo ensaio chegam à linha de comando. Declarações, instruções de processamento e NUL vindos do documento interrompem a rodada antes dos leitores.
3. **Entidades.** A DTD não declara os três escapes exigidos pelo §2.3.2. Um catálogo ENTITY local para amp, lt e gt recuperou o texto de 37, mas persistiu o erro de entidade não declarada. A cópia de interpretação representa exclusivamente `&amp;`, `&lt;` e `&gt;` por `&#38;`, `&#60;` e `&#62;`, sem expandir recursivamente, inserir tags ou substituir entidades desconhecidas.
4. **Repertório.** O modo original interpreta 0x80 como caractere SGML 128 proibido. Em 1252 é U+20AC. Decodificar estritamente a página indicada pelo perfil e representar os mesmos caracteres em UTF-8 com [SP_BCTF=utf-8](https://openjade.sourceforge.net/doc/charset.htm) preservou o euro na saída de eventos. A declaração genérica `unicode.decl` ensaiada em separado introduziu diagnósticos de LITLEN 240 na própria DTD. Não foi adotada. Acentos portugueses simples passaram no modo original. A sonda conjunta exige literalmente “Ação & Café <PIX> €” no fluxo de eventos.
5. **Limite.** Separar o corpo na primeira linha em branco não pode transformar falha do cabeçalho em aprovação do arquivo. A coluna `adapted` observa só gramática, inclusive nos negativos de transporte. Byte indefinido produz `undecodable`. A DTD original e os bytes entregues ao produto e aos demais leitores ficam intactos.

| Mesmos 43 casos | Original | Só entidades | Só repertório | Ambos |
| --- | ---: | ---: | ---: | ---: |
| EXP-028 antes | 23 | 24 | 23 | 24 |
| EXP-028 depois | 20 | 22 | 21 | 24 |
| EXP-033 depois | 31 | 33 | 32 | 36 |

**C · Configuração.** No depois de 028, 16 exige ambos os ajustes, 36 exige o repertório e 44 exige entidades. O caso 37 já falhava antes por amp. Em 16e da 028 continuavam faltando moeda e limites. Na 033 esses dados passaram a existir e a configuração explica também 16e. No antes de 028, 16f tem bytes indefinidos em 1252 e fica inconclusivo na adaptação. A contagem de 24 é de aceites, nunca de arquivos remanescentes presumidos válidos.

## Q3–Q4 · Sensibilidade e limites

Os controles vêm de literais independentes do escritor. OFXMAIN 104, 188–224 e 304–309, OFXSIGN 35 e 41–43 e OFXBANK 121–139, 270–273, 397–409 e 505–509 fundamentam as respostas. Ofexfin1 §§3.2.1 e 3.2.5–9 e Ofexfin4 §§11.3–11.4 fundamentam FITID por conta, datas, moeda, referências e valores. Os oito positivos cobrem o mínimo com movimento, cartão USD, EUR, duas contas BRL, crédito, débitos repetidos com IDs distintos, saldo zero, disponível opcional com data própria, texto e comprimentos no limite. O fechamento explícito de FITID e o implícito passaram. A DTD exige fechamento dos agregados.

A tabela conta rejeições nos oito positivos (FP) e detecções nas mutações. Parênteses indicam omissões (FN) quando há expectativa de detecção. “obs.” mede apenas comportamento observado fora da responsabilidade assumida. “—” indica fora de escopo. Os dois vazios não entram nesses denominadores.

| Instrumento | FP / 8 | Estrutura / 7 | Domínio / 8 | Transporte / 9 | Financeiro / 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| OpenSP original | 3 | 7 (0) | — | — | — |
| OpenSP adaptado | 0 | 7 (0) | — | 2 obs., 1 inconclusivo | — |
| ofxtools | 0 | 6 obs. | 6 obs. | 2 obs. | — |
| ofxparse | 0 | 1 obs. | 2 obs. | 2 obs. | — |
| libofx com ERROR | 0 | 7 obs. | 0 obs. | 2 obs. | — |
| Leitor interno | 0 | 4 obs. | 3 obs. | 1 obs. | — |
| Guarda de bytes H2 | 0 | — | — | 5 de 5 previstos (0) | — |
| Perfil de teste | 0 | 7 (0) | 8 (0) | 9 (0) | — |
| Comparação H2 com original | 0 em 5 autocontroles | — | — | — | 5 (0) |

- **E · Interpretação.** A DTD estrita recusa a tag desconhecida. O §2.3.1 pede que leitores ignorem extensões. ofxtools avisa e continua. O modelo também avisa em NAME de 33 e aceita FITID repetido. Recusa MEMO de 256, CHECKNUM de 13, REFNUM de 33, valor inválido, moeda malformada e data impossível. PCDATA admite todos os oito negativos de domínio.
- A guarda detecta LF, BOM, página divergente, sequência UTF-8 conhecida e byte indefinido. O perfil acrescenta ampersand e maior que literais, entidade desconhecida e controle. OpenSP aceita os dois primeiros. Os aceites da DTD nos cinco negativos financeiros são esperados.
- **Financeiro.** `compare_snapshots` acusou cada diferença no OFX integral, sem tolerâncias ou aprovações novas. As mutações foram centavo, sinal, remoção de crédito, remoção de uma de duas tarifas e permuta de saldos entre contas com total global constante. O comparador detecta diferença literal, sem explicar sua causa. O [teste de serviço](../backend/tests/test_ofx_qualification.py) verifica datas, contas, moeda, texto, referências, quatro ocorrências e saldos por bloco no arquivo gravado. Não usa estruturas internas como oráculo.
- **D · Vazios.** A lista admite zero movimentos se houver os dois limites. O agregado de lista é opcional. Ambos os controles com saldo passaram na DTD e nos três externos. O leitor interno exige lançamentos. Abrir, interpretar campos e conseguir reimportar são resultados diferentes.

## Q5 · Reprodução por coorte

Prefixos do CSV identificam o experimento. Os conjuntos com 43 são a interseção das mesmas origens. As linhas com 46 incluem 17, 29 e 16g. As linhas de comparação não devem ser somadas. “Modelo” significa ofxtools. “Dump” exige extrato sem LibOFX ERROR. “Reabre” usa a conversão completa da base atual.

| Grupo | OFX | Movimentos | DTD original | DTD adaptada | Modelo | ofxparse | Dump | Reabre |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 024 originais | 50 | 126 | 0 | 0 | 0 | 47 | 0 | 49 |
| 026 e 028base, cada | 46 | 122 | 25 | 26 | 25 | 44 | 24 | 45 |
| 028base comparáveis | 43 | 114 | 23 | 24 | 24 | 42 | 22 | 42 |
| 028 e 033base, cada | 43 | 114 | 20 | 24 | 24 | 43 | 22 | 42 |
| 033 atuais | 43 | 114 | 31 | 36 | 36 | 43 | 34 | 42 |
| eligible e mixed, em 026, 028base e 028, cada | 2 | 5 | 2 | 2 | 2 | 2 | 1 | 2 |
| 033base C e 033 C, cada | 60 | 289 | 0 | 0 | 0 | 60 | 0 | 59 |
| 033base X | 19 | 69 | 5 | 6 | 6 | 19 | 5 | 17 |
| 033 X | 19 | 69 | 13 | 14 | 14 | 19 | 13 | 16 |

A EXP-024, investigada na [referência da PR #727](https://github.com/claston/gettdone/pull/727), usou 49 resultados do serviço e 18w direto da primitiva. Entre 026 e 028base os 48 arquivos, incluindo os dois adicionais, coincidem fora de DTSERVER. Os 16 estados P da [EXP-033](rel-03-5-5-auditoria.md) já estão nos 43. C e X são observações complementares, com origens repetidas, inclusive P21/C42. O CSV abrange 435 observações históricas e 39 controles. O coletor não soma as revisões do guardião nem os arquivos recusados.

- **A · Estrutura.** Faltavam os envoltórios completos em 024. A [EXP-026](rel-03-3-matriz.csv) resolveu esse grupo. Na 033, os sete reprovados são 03 e 04 sem LEDGERBAL, 15b sem CURRATE no câmbio, 18 sem moeda, BANKID, ACCTTYPE, limites e saldo, 18w sem limites e saldo, 20 e 21 sem CURDEF. A falta de evidência para publicar um campo não o torna opcional na DTD. A amostra C inteira carece de moeda em pelo menos um bloco. Na X atual, os cinco rejeitados são caixa, santander, cartao, continuation e parcial. Não inferir valores ausentes. As estruturas nativas inválidas FI sem ORG e campos bancários em cartão [continuam exceções fora da matriz](rel-03-3-estrutura-ofx.md#f6--identificação-nativa-originalmente-inválida).
- **A · Conteúdo normativo.** Em 34, ACCTID tem 25 caracteres para A-22. Em 31, o movimento de 02/11 às 12h UTC−3 está além de DTEND exclusivo de 02/11 sem horário (§3.2.7). São inconsistências de origem propagadas, aceitas pela gramática. Em 30 o saldo datado é anterior ao período e requer análise de significado. BANKID 000 não comprova a instituição. Não concluir associação errada apenas pelo código.
- **B · Financeiro histórico.** Na 024, 22 converteu −2,675 em −2,67, 27 alterou +90071992547409,93 para +90071992547409,94 e 33 perdeu a magnitude de −0,004. Em 35 havia valores conflitantes. Desde a 026 esses quatro casos são recusados. As mutações artificiais não são defeitos observados na main. Não identificamos nova alteração de centavos ou perda de ocorrências na reavaliação.
- **A/F · Transporte e saídas suspensas.** Em 024, 026 e 028base, a guarda acusa 16e–g (UTF-8 declarado 1252) e 18w (LF). 16f e 16g não decodificam estritamente, portanto não há veredito adaptado nessas versões. Em 026 o modelo recusou 17 por comprimento. Desde [028](rel-03-4-texto-ofx.md) só o OFX fica suspenso em 16g (texto não representável), 17 (histórico e referência longos) e 29 (cheque longo). As quatro recusas integrais e as três suspensões explicam 50 → 43.
- **D/G · Leitores.** Em 15, 41 e mixed, libofx registra CURRATE/CURSYM sem suporte mesmo retornando zero. Em 024 recuperou 126 linhas, apesar dos erros. O modelo e o leitor tolerante têm objetivos distintos. Em 23, 37, X-both e nos positivos multi, euro e limits, ofxparse não expõe REFNUM pela propriedade consultada. Nos 42 arquivos atuais com movimentos da série original, o dump e o leitor interno preservam os quatro campos comparados. O modelo os preserva nos 35 que aceita com movimentos. Em 16e antes de 028 o leitor interno atual recupera o texto histórico por compatibilidade V2, diferente da leitura literal em 1252. Em 024_25 ocorre TypeError no signon incompleto, classificado como inconclusivo para esse instrumento. Uma exceção interna não conta como recusa válida.
- **F · X-parcial.** O parser extrai quatro movimentos, mas a conversão rejeita a combinação de janeiro com BRL e março sem moeda. O documento anterior, consolidado sem moeda, reabria. A [exceção autorizada](rel-03-5-5-auditoria.md#x-parcial--limitação-de-interoperabilidade) preserva a lacuna, sem afirmar que existam duas moedas. A DTD continua recusando a ausência. O [teste com três ciclos históricos](../backend/tests/test_financial_evidence_export.py) protege a caracterização. Em 05, C57, X-caixa e X-santander a recusa decorre de zero movimentos. Apenas 05 está estruturalmente completo na 033.

**Leitura do CSV.** `raw/entities/unicode/adapted` são os quatro ensaios que isolam os efeitos da configuração. `tags` reúne nomes citados nos diagnósticos, inclusive o agregado incompleto. `bytes` mede a guarda H2, `transport` inclui as condições de Q1 e `profile` só se aplica às referências controladas. `tools/parse/lib/internal` representam o modelo, o leitor tolerante, o dump e a extração interna. `*_fields` compara por posição TRNAMT em decimal, FITID, MEMO e REFNUM contra os bytes declarados. Um traço indica falta de comparação aplicável. A comparação não prova exatidão da origem. A contraprova de reabertura executou duas vezes `build_default_conversion_pipeline().run(filename="fixture.ofx", raw_bytes=raw, analysis_id="an_test")` com rede e OCR desativados, exigindo a contagem original de movimentos. Só 033_X-parcial mudou de extração aceita para reimportação recusada.

## Decisão de integração e próximos riscos

1. **Bloqueante.** Descoberta automática dos 41 testes, sem instalação nem job extra. Exigir o comportamento dos controles, guarda financeira e arquivo real de duas contas. O perfil é deliberadamente restrito a esses controles. Nenhum documento histórico inválido se torna referência positiva. Os guardiões de 90 PDFs e 170 estados de revisão continuam separados e inalterados.
2. **Diagnóstico.** OpenSP adaptado, modelo, ofxparse e libofx permanecem opcionais. A DTD estrita não cobre todo o texto normativo. Empacotamento, licença, interpretação e custo de processos pesam contra seu uso bloqueante. Os erros do validador não podem liberar um check.
3. **Avaliação periódica.** Reservar o corpus maior e ciclos completos para release. Na EXP-035, decidir o tratamento de X-parcial, saldo indisponível, períodos, identificação e avisos de cobertura. Na EXP-036, definir amostragem, custo por plataforma e reimportação por campo antes do benchmark. Não houve avaliação comercial nem benchmark integral.

**Produto.** Priorizar representação fiel de saldo, moeda, janela e identificação sem preenchimento inventado. Avaliar separadamente câmbio incompleto e limites de conta. Qualquer mudança de elegibilidade ou FITID exige decisão própria.

**Infraestrutura.** Manter o ZIP fora do repositório, monitorar a disponibilidade das versões e preservar as mutações como contraprova ao atualizar ferramentas. A reversão remove apenas a extensão H2, seu lint e a documentação.

## Custo e repetibilidade

No Windows com Python 3.12.10 e um processo de pytest, os 41 testes somaram **0,46 s** no JUnit da seleção de impacto e **0,64 s** na suíte completa. Em execução isolada com carga concorrente somaram **1,37 s**, ou 4,31 s incluindo a preparação da sessão. São medições locais do módulo, sem estimativa de diferença causal no tempo total do GitHub Actions. O lint acrescenta dois arquivos ao comando atual. Não há novo job, download ou serviço na CI.

Os 39 controles com instrumentos externos levaram 34,59 s em WSL. As duas rodadas completas de diagnóstico levaram 446,94 s e 468,00 s. A etapa nativa, incluindo preparação e comunicação com WSL, consumiu 431,45 s e 454,55 s. A leitura Python e finalização tomaram 15,49 s e 13,45 s. Não isolar esses tempos como custo de uma biblioteca individual. Os quatro modos do OpenSP e o dump foram executados para 367 sequências de bytes distintas. As 474 observações resultaram no mesmo CSV (UTF-8, LF), SHA-256 `d7450d95c066bde60c181af5b3f475323c834a8320977d275328db8b498e6044`. As duas execuções sinalizaram 024_25 com código 1. Os 39 controles isolados retornaram zero e coincidem com o recorte do CSV.

Na contraprova sem ofxparse, o diagnóstico falhou antes de publicar um CSV. ZIP divergente, DOCTYPE, instrução de processamento e NUL foram recusados antes da execução externa. Os dois guardiões H2 retornaram zero, sem diferenças não autorizadas. A seleção de impacto complementada teve 224 aprovações, sem pulos.

**Suíte local.** O runner sem filtros com PostgreSQL descartável executou 6.832 testes. Foram 6.769 aprovações, 46 pulos de configuração, dois xfails conhecidos e 15 falhas de gravação por falta de espaço, inclusive duas expostas como HTTP 500. Após a limpeza automática, repetimos os quatro módulos afetados junto à seleção anterior. Os 262 testes dos 11 módulos passaram sem pulos. O cruzamento dos identificadores JUnit confirmou a recuperação dos 15 casos. A repetição foi parcial. Nenhum teste ou limite foi relaxado.
