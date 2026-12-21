# EXP-046B · REL-04.4.1.2 · Integridade da classificação

Contrato incremental de 21/12/2026 sobre [CFM e PC](rel-04-4-1-especificacao.md). A, B, C e D são respectivamente main 104c3c5, #738 4eaaf44, #737 232deb4 e composição 06a750e. E é a correção isolada e F sua composição descartável com #737. A especificação e a reserva precedem a mudança funcional.

## Fronteiras

O leitor responde pela cobertura e por operações nativas como DELETE e REPLACE. Não se reconstrói o documento nesta etapa. Antes da normalização potencialmente destrutiva, reter uma projeção estável por ocorrência física, inclusive controles ainda candidatos. A classificação reconhece limites usando a fonte inteira, a estrutura e o contexto contábil. Deve justificar cada exclusão e respeitar confirmações estruturais. Conferir seleção contra esses destinos, e as duas projeções contra os valores de origem e as transformações permitidas. Revalidar a versão entregue para armazenamento. Comandos de revisão posteriores criam versões próprias. FITID não é chave de associação.

O rótulo de controle pode variar em caixa, acentuação, espaços, pontuação delimitadora e qualificação de data ou período. Uma chave de busca que apaga caracteres não prova que o rótulo é completo. Em tabela mista, reconhecer a abertura no limite cronológico e o fechamento pareado, inclusive na ordem inversa. Conferir reaberturas com a posição acumulada sem somá-las. Preservar referência de movimento, mesmo com rótulo literal. Quando um controle intermediário contradiz a continuidade ou a evidência é materialmente ambígua, explicitar o conflito antes de publicar um total enganoso. A mesma convenção não é aplicável indistintamente a OFX, relatórios de contas a pagar ou PDF. Não inferir que todo total datado é agregado.

No PDF agrupado, um texto de abertura com complemento não fornece saldo. Quando há duas interpretações plausíveis de valor e posição, exigir evidência ou indicar a ambiguidade localizada. Preservar controles destacados, colunas comprovadas e valores assinados. O recorte anterior à leitura, incluindo R44-01, permanece fora do contrato.

## Matriz de aceitação

Cada linha identifica problema, obrigação e decisão, teste ou relação, prova necessária e limite. M01–M12 referem-se às relações executáveis da EXP-046B. A numeração das injeções da EXP-046A é independente.

| ICF | CFM / PC | Risco e contrato | Decisão e aceite | Teste e evidência | Limite |
|---|---|---|---|---|---|
| 01 | 01,02 / 01,04 | Débito descartado por complemento perdido | Usar histórico de origem integral. W13 retém −120 e −20 e fecha em −40 | W13, M01–02, L1–6, arquivos com texto literal | OFX pode recusar texto incompatível |
| 02 | 03 / 07 | Abertura somada como crédito | Verificar limites e continuidade. W14 fecha em 121,87 com três movimentos | W01–04, W14, M06, centavos e sequências | Tabela sem natureza pode ser ambígua |
| 03 | 06 / 02,03 | Pares e repetições desaparecem | Um destino por ocorrência, sem colapso por valor | M03–04, M07, multiconjunto e brutos | Ordem só livre com associação preservada |
| 04 | 01,12 / 01,06 | Seleção se autoriza | Conferir índices e razões frente à origem, proibir descarte de confirmados | Injeções 10 e 17, impedir saída mesmo com líquido igual | Sem segundo classificador universal |
| 05 | 04,07 / 05,08 | Mutação simultânea de fonte e saída | Reter escalares, escopo independente e regiões imutáveis | M11–12, injeções 11,12,18,20,21, falha identificada | Só campos projetados |
| 06 | 05,08 / 06,10 | Selo desatualizado e alteração tardia | Conferir análise construída e passagem para persistência, IDs e posições | Injeções 09,15,16,19, teste pré-gravação, zero artefato divergente | Testes de bytes complementam a guarda |
| 07 | 02,03 / 04,07 | Histórico como controle ou coluna | Restringir evidência textual e localizar conflito agrupado sem inventar saldo | P1–4, N1–6, K1–3, resultado integral ou erro específico | Geometria geral fora do escopo |
| 08 | 08,10 / 09 | Bloquear edição ou usar estado obsoleto | Manter comandos e correções autorizados | M10, I01, I28–30, restauração e FITIDs | Versões posteriores têm autoridade própria |
| 09 | 11 / 10 | Recusa generalizada | Sem revisão de textos compostos legíveis | W07–08, I24, HTTP e worker, comparar disponibilidade | Importador externo não homologado |
| 10 | 04,09 / 05,10 | Diferenças por formato | Decisão tabular comum, preservar documento, data, tipo e centavos | M05, M08–09, CSV, XLSX, OFX decodificados | Colunas não equivalentes são avaliadas separadamente |
| 11 | 10,11 / 08,10 | Regredir Q13 ou trocar identidade | Manter dez recuperações e cinco FITIDs adicionais em F | 176 cenários, 90 PDFs, 170 estados, vetores V2 e REL-03.6 | H6 exige autorização humana para novas diferenças protegidas |
| 12 | 12 / 01,03,06 | Divergência silenciosa | Interromper antes da publicação com diagnóstico de etapa sem dados privados | Injeções, caplog, resposta e ausência de gravação | Não cobre desativação deliberada de todas as guardas |

## Reserva

A [reserva](../backend/tests/fixtures/classification_cases.json) usa datas ISO e centavos literais. Cada caso fixa linhas de entrada, índices físicos ativos a partir de 1 e limites explícitos ou desconhecidos. Casos de conflito exigem interrupção específica. Comparar valores, sinais, datas, referências, sequência e multiplicidade nas duas projeções e nos dois formatos. Registrar a primeira execução separada. É uma avaliação interna. A validação independente cabe a outra sessão.
