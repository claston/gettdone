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
