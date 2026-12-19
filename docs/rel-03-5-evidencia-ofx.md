# REL-03.5 — Evidência e elegibilidade de OFX

Versão 1.0 • 19/12/2026 • Políticas aprovadas para Free e PRO sobre `56d6363`.

## Contrato e aceite da REL-03.5.1

O diagnóstico interno responde o que cada bloco consegue demonstrar na versão consultada. É uma leitura passiva, sem autorização de download ou declaração de conformidade. Distingue pendências de confirmação, impedimentos de representação ou associação, exceções incompletas e avisos. Conserva todos os motivos mesmo quando coexistem. Os identificadores de teste abaixo remetem a `backend/tests/test_ofx_evidence.py`.

| ID | Requisito e invariante | Aceite sintético da primeira PR |
| --- | --- | --- |
| P1 | Recuperar antes de perguntar. Exigir banco, número e tipo para conta bancária, número para cartão e moeda de contabilização em ambos. Agência e chave são opcionais quando o vínculo é inequívoco. | `test_header`, `test_native` distinguem conta incompleta e ausência opcional. |
| P2 | Preservar moeda declarada, indícios, conflito e origem do câmbio. Manter TRNAMT contabilizado. Não aplicar taxa nem tomar BRL de persistência como prova. | `test_currency`, `test_fx` cobrem Wise, código não reconhecido, taxa ausente ou inválida e compra convertida. |
| P3 | Separar dias civis inclusivos de intervalos nativos com fim exclusivo. Preservar frações e deslocamentos por limite. Nunca obter cobertura dos movimentos. | `test_period`, `test_blocks` cobrem janela parcial, revisão, instantes, inatividade e lacuna entre janeiro e março. |
| P4 | Manter elegibilidade de origem, natureza, valor, data e divergência separados de inferência, cálculo e ajuste manual. Zero é valor. | `test_balance` diferencia contábil e disponível, OCR reprovado, posição anterior, manual sem data e restauração. |
| P5 | Separar complemento de troca potencial. Correção e redirecionamento exigem intenção explícita. Não atribuir controles ou período anteriores ao novo destino. | `test_destination` preserva a prova e sinaliza vínculo a esclarecer. |
| P6 | Preservar zeros e identificadores opacos. Identificar substitutos por origem, excesso e incompatibilidade sem truncar. | `test_identifier` compara limites e zeros reais com padrões. |
| P7 | Diagnosticar FI sem ORG e campos bancários indevidos em cartão. Verificar perda de isolamento antes de projetar. | `test_structure` cobre colisão e preservação dos originais. |
| P8 | Compartilhar a decisão por bloco, inclusive vazio. Preservar a conversão imediata, formatos, downloads individuais, revisão e lote. | `test_passive`, comparadores de PDF e revisão e contratos HTTP/ZIP da [REL-03.4](rel-03-4-texto-ofx.md). |
| AR1 | Distinguir origem documental, inferida, manual, desconhecida e padrão. A autoridade canônica continua única. Ausência de evidência histórica continua desconhecida. | `test_canonical`, persistência e releitura sem escrita ou incorporação. |
| AR2 | Manter a [V2](rel-02-6-5-1-identidade.md), inclusive ordem e ocorrência. | Vetores em `test_ofx_identity.py`, zero mudança de bytes com relógio fixo e zero diferença financeira nova em H2. |

Continuam valendo [CF-01 a CF-12](financial-contracts.md), inclusive precisão, multiplicidade, proveniência, independência dos controles, restauração e paridade. A data de compatibilidade da [REL-02.5](rel-02-5-dtasof.md) não comprova a data do saldo. A confirmação futura terá de identificar documento, versão, bloco, conta, atributo, autor e fundamento, com revalidação após edição. Não persistir decisões derivadas nem o texto integral para reconstruí-las.

## Limites e próximas decisões

- **REL-03.5.1** captura evidências adicionais apenas nas novas leituras. Mantém API, escritor, FITIDs, disponibilidade, arquivos anteriores, armazenamento financeiro, controles de acesso e aprovações. Validar com TIA complementada, suíte sequencial integral, lint, HTTP e comparadores H2 intactos.
- **Revisão futura** reutilizará Free e PRO para confirmação versionada e restaurável apenas ao solicitar OFX. Distinguir complementação, correção e redirecionamento. Oferecer confirmação fundamentada do saldo com sua data. Só saldo ou período incompletos admitem exceção com associação inequívoca, ação explícita e aviso de possível recusa. Classificar a saída como incompleta. Nenhuma dessas ações integra esta PR.
- **Publicação futura** usará atributos efetivamente publicados, sem substitutos. Omitir detalhe cambial opcional incompleto com aviso, preservando a evidência. Corrigir FI e cartão somente com isolamento demonstrado. Suspender exclusivamente o OFX sem representação fiel, manter CSV/XLSX representáveis e individuais elegíveis, impedir ZIP silenciosamente parcial. Auditar por ocorrência e obter autorização específica antes de qualquer mudança de identidade. Nenhum aceite antecipado.
- **Persistência** requer decisão prévia se a confirmação exigir evolução incompatível. Proibido reetiquetar apenas o arquivo, reinterpretar históricos ou alterar dados já incorporados.

## Implementação e compatibilidade

A [captura de PDF e OCR](../backend/app/application/parsers/pdf/ofx_evidence.py) complementa a análise com `ofx_evidence.version = 1` somente quando há fatos adicionais. A partição do leitor associa os IDs estáveis às partes antes de perder as observações locais na consolidação. O [leitor Wise](../backend/app/application/parsers/pdf/layout_specific/wise.py) conserva a conta e os deslocamentos impressos. Em OFX, reutilizam-se `statement_account` e `ofx_source`, inclusive no cartão, nas correções e nos blocos vazios. Um rótulo de layout, o símbolo isolado e o BRL fixo do relatório de recebimentos não confirmam moeda.

O [diagnóstico](../backend/app/application/ofx_evidence.py) lê a análise vigente, sem salvar a decisão. Cada bloco separa atributos originais, efetivos, padrões e dados de lançamento. A precedência é impedimento, confirmação, exceção incompleta e dados suficientes. Avisos são independentes desse resultado. A lista local de reconhecimento usa os códigos com unidade menor definida na [lista 1 da SIX](https://www.six-group.com/dam/download/financial-information/data-center/iso-currrency/lists/list-one.xml) de 17/09/2026. Uma unidade fora do recorte requer conferência. Não há consulta externa durante a conversão. Os [testes sintéticos](../backend/tests/test_ofx_evidence.py) exercitam a matriz acima.

**AR1.** [Ingestão PRO](../backend/app/application/canonical_pro.py) e [recuperação legada](../backend/app/application/canonical_receipt_recovery.py) usam `statement_currency`, que recorre a BRL. A análise e as linhas exigem três letras no [esquema v1](../backend/app/application/canonical_movement_schema_v1.py). O gatilho protege a moeda da análise. A evidência opcional cabe no JSONB de metadados e na versão inicial. A [leitura canônica](../backend/app/adapters/conversion/canonical_movements.py) compara a unidade sob o mesmo bloqueio e autorização. O [ensaio PostgreSQL](../backend/tests/test_canonical_movements_postgres.py) verifica reingestão idempotente, edição, leitura, projeção, moeda das linhas e recusa da troca direta.

**Limite de ativação.** Não há migration nesta etapa. Se a confirmação divergir da unidade gravada, será preciso decidir entre uma nova versão autorizada com substituição atômica de análise, movimentos e projeções, ou evolução aditiva do esquema para representar unidade desconhecida e correção versionada. Ambas exigem preservar dados incorporados, validar concorrência e reversão e obter aprovação prévia. A consulta do diagnóstico não executa nenhuma das duas.
