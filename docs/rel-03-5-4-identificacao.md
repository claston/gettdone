# REL-03.5.4 • Integridade da identificação bancária

Especificação incremental da EXP-032 sobre `251d1d8` (PR #732), em 19/12/2026.
Aplicam-se a [v1.0](rel-03-5-evidencia-ofx.md), P5 e AR2 da EXP-030 e os
[contratos financeiros](financial-contracts.md). O recorte é a associação bancária.

| Requisito | Invariante e aceite sintético | Contratos |
| --- | --- | --- |
| RF-01 | Ler o par agência e conta do titular, incluindo zeros e DV. C25/C26 devem resultar em 1234 e 123456-7, mesmo com divergência. Nenhuma TED, data ou referência fornece a conta. | P1, P6, CF-01/06 |
| RF-02 | Usar prova inequívoca da parte antes de padrão, inclusive Wise sem linhas. Distinguir emissor, inferência, complemento e conflito. | P1, AR1, CF-03/05 |
| RF-03 | Preservar linhas, repetições, moeda, janela, controles e datas no bloco de origem. Recusar associação ambígua sem unir blocos. | P2–P5, CF-01 a 06 |
| RF-04 | Aceitar complemento coerente, sem promover controle rejeitado. Em 01, 05 e 20 suspender a projeção para destino divergente antes de gravar. Correção e troca não se distinguem pelo valor enviado. Conservar versão e arquivos anteriores. | P5, CF-07 a 10 |
| RF-05 | Edição, exclusão e restauração respeitam a conta mesmo com lançamentos iguais e blocos permutados. Restaurar controles e divergências originais. | P7, CF-02/05/08 |
| RF-06 | Conferir bytes OFX e paridade CSV/XLSX conforme colunas existentes. Preservar opacos e todos os dígitos. Manter a convenção numérica de DV e o algoritmo V2. Auditar mudanças por ocorrência e reimportação. | P6, AR2, CF-10/11 |
| RF-07 | Free e PRO compartilham a proteção sem novas etapas. Preservar consulta, edição, reabertura, downloads e isolamento da incorporação. | P8, AR1, CF-09/11/12 |

Não ativar D + C, H1 ou F6. Sem migration, regravação histórica, nova política
monetária ou alteração de comparadores. H6 exige aprovação específica dos
deltas antes da integração. Evidência de validação somente sintética.
