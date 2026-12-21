# EXP-046 · REL-04.4.1 · Conservação após a interpretação

Especificação v1, 20/12/2026. Base `104c3c5029b9e92b866d9ff6855efd337c6edf9d`. A #737 permanece em `232deb4bc537682ad8cb574d44171e17eaafb6ae` (EXP-041 em `89cc53f7f635bac17e81cfbb7f6167cb28cc49f7`). Complementa [CF-01 a CF-11](financial-contracts.md), incluindo [correções](rel-02-6-3-evidencias.md), [contas](rel-02-6-4-evidencias.md), [identidade V2](rel-02-6-5-1-identidade.md), [blocos](rel-03-5-5-evidencias.md), [qualificação](rel-03-6-especificacao.md) e [cobertura BB](rel-04-2-especificacao.md).

## Fronteira e decisão

A EXP-045 localizou duas decisões contraditórias. O leitor valida posições de lançamentos e o pipeline volta a decidir pelo histórico. Em Q13 a TED 004653 passa pela grade e pela validação das quatro posições. A seleção por substring remove o índice 2. O cálculo usa três lançamentos, mas a recomendação e o fechamento vêm do leitor. Q12 perde também a devolução e ainda fecha. CSV e XLSX recebem data, descrição, valor e tipo explícito ou inferido pelo sinal. A mesma substring vira abertura antes da exclusão. Há uma segunda via por proximidade entre valor e posição anterior, além de dois testes literais na revisão e na escrita.

| Alternativa | Cobertura e custo |
| --- | --- |
| A, retirar a decisão duplicada | Ataca a causa. Sozinha deixa passar perda futura na projeção. |
| B, conferir cada ocorrência | Detecta compensação e troca de escopo em tempo linear. Depende de uma autoridade anterior. |
| C, recalcular | Necessário para edições. Só comparar totais permite perdas compensadas. |
| D, explicitar motivos | Distingue controle, correção e versão. Um histórico persistente adicional seria desproporcional. |
| E, combinação escolhida | Classificação única dos candidatos, vínculo por ocorrência até as duas projeções internas, cálculo sobre as elegíveis e revisão existente para versões autorizadas. Sem nova persistência. |

O leitor cria, corrige sinais documentados, ordena, associa e confirma. A fronteira compartilhada só separa controles ainda misturados às linhas, com evidência estrutural (posição, rótulo completo, ausência de referência, posição bancária ou limite correspondente). Preservar controles PDF legados, inclusive o saldo codificado do BB. Em OFX consolidar DELETE/REPLACE antes da conferência e manter a proteção de correções ambíguas. Um complemento de TED não é evidência de abertura. O texto livre também não pode fornecer uma abertura fictícia.

A normalização pode aplicar tipo explícito e equivalência de texto e data. Usar a ordem física já numerada no documento para vincular cada ocorrência à sua projeção contábil, independentemente de posição na lista de saída. Conciliação e enriquecimento anotam, sem eliminar repetições. Uma falha interna comprovada de conservação deve impedir a publicação da versão inconsistente antes de copiar o selo. Diagnóstico local sem conteúdo financeiro. Nenhum novo bloqueio por mera suspeita lexical.

Persistência e reabertura transportam a versão. A revisão pode inserir, editar, excluir e restaurar mediante comando autorizado, recalculando as ativas e conservando a evidência bancária elegível. A escrita projeta as ativas conforme o contrato de cada formato. FITID vem depois. O árbitro de testes decodifica arquivos e compara com expectativas externas à seleção. A verificação em execução não prova cobertura de página, acerto do leitor, integridade futura do armazenamento nem correção de bytes serializados. R44-01 é controle negativo, fora desta entrega.

## Matriz de aceite

Os testes novos ficam em `backend/tests/test_movement_conservation.py`. As suítes citadas são da mesma pasta. A evidência final deve distinguir A/B (main) e C/D (#737), antes/depois, sem publicar D.

| CFM | PC | Componente e critério observável | Prova prevista |
| --- | --- | --- | --- |
| 01 | 01 | Pipeline entrega cada ocorrência elegível à prévia e relatório | Mesmo conjunto por origem em Q13 e nas duas planilhas |
| 02 | 04 | Seleção e abertura ignoram substring e proximidade isolada | Transformar o histórico mantendo as demais células |
| 03 | 07 | Separar abertura, posição e fechamento autênticos | Pares com rótulos completos, `test_analyze_service_multiformat` |
| 04 | 05,08 | Normalização preserva data, valor, sinal, bloco, conta, moeda e referência conforme a representação | Permutação, mutações e `test_ofx_accounts` |
| 05 | 06,07 | Cálculo e validação referem-se às ativas. Evidência observada sobrevive | Brutos, líquido, posições e `test_review_balances` |
| 06 | 02,03 | Sem deduplicação financeira por igualdade ou cancelamento | Pares e repetições em Q12, Q16 e planilhas |
| 07 | 01,05 | Preservar sequência física, página, linha, região e documento | Contraprova PDF e `test_conversion_pipeline` |
| 08 | 09,10 | Free, PRO, lote e consulta conservam a versão autorizada | HTTP, armazenamento, `test_ofx_corrections_http` |
| 09 | 10 | Downloads e volta OFX conservam a projeção de cada formato | Decodificar CSV, XLSX e OFX, comparar ocorrências |
| 10 | 08,09 | Correções nativas e identidades históricas protegidas | Comparadores 90/170, vetores V2 e REL-03.6 |
| 11 | 04,10 | Manter disponibilidade e revisões legítimas | Q14 e reexecução diferencial de 130 + 46 cenários |
| 12 | 01,03,06 | Garantias incompatíveis não chegam à publicação | Falhas injetadas após interpretação, inclusive com líquido inalterado |

## Desafios reservados

Congelar com esta especificação as entradas e expectativas de `tests/fixtures/conservation_cases.json` sob backend. R1–R4 em CSV e XLSX, R5–R6 em OFX. Datas ISO, valores em centavos, textos originais e referências. Todas as linhas são movimentos, sem abertura. Verificar a lista inteira, contas quando aplicáveis e somas literais. Executar só depois da primeira implementação. São desafios do implementador, sem independência externa. Também repetir Q2, Q12, Q13, Q14 e Q16 a partir dos bytes locais congelados pela EXP-044.
