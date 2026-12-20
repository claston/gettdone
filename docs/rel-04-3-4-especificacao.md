# REL-04.3.4 · Fronteiras documentais nos extratos nativos

EXP-043, v1.0, 20/12/2026. Incremento dos [contratos CF](financial-contracts.md), [CD](rel-04-2-especificacao.md), [RC](rel-04-3-especificacao.md) e [PF](rel-04-3-2-especificacao.md). Base da PR #737 104c3c5, implementação original f2e1efa, referência C 89cc53f, árvore de aplicação c273b8d952fe3efa4f6c836d8bc37726a23b05f6.

## Falhas reproduzidas antes da mudança

A recusou os três PDFs. B ampliou a exposição ao admitir o resumo unilateral e a abertura inclusiva. Na repetição local, os 130 resultados de C coincidiram com a auditoria, inclusive conteúdo das planilhas, tags OFX e estados de revisão. A prévia e os três downloads das sondas abaixo contêm duas das quatro linhas, sem alerta. Não há evidência de incidência em produção.

- **F03-S**. Em SP2 e SP3, após SALDO EM 30/04, a ausência de seis títulos na folha seguinte desvia o fluxo antes das células. Ignora em 30/04 TED MAR 000778 −7,19 e TED SOL 000779 +7,19 (alturas 415 e 387, antes de Saldos por Período). Posições 36,20 → 29,01 → 36,20. Entradas/saídas 36,20/0 em vez de 43,39/7,19. Líquido e fechamento 36,20. SP1 repete a grade e já funciona.
- **F03-I**. Em IP2, após Saldo final, a busca lexical de C considera a página inteira um anexo. Ignora em 06/06 PIX AZUL INVESTIMENTOS −8,11 e PIX ROXO +8,11 (alturas 410 e 380 da segunda folha, posições 68,45 → 60,34 → 68,45). Entradas/saídas 30,50/12,05 em vez de 38,61/20,16. Líquido 18,45 e fechamento 68,45. IP1 sem a palavra é recusado. IN05 com colunas já funciona.

A aceitação ampliada expôs cortes anteriores. A EXP-041 percorreu o restante da grade e grades repetidas, mas não exigiu cobertura da folha sem títulos. A soma líquida e a paridade de arquivos não detectam os pares. Exigir quatro linhas com revisão pelos totais desatualizados nos dois P0.

## Critérios e contraprovas

S indica native_cash_columns (Santander) e I indica native_itau_monthly. Os nomes curtos apontam para testes em test_native_document_boundaries.py. A verificação privada usa os mesmos scripts da EXP-040/042 e referências da EXP-039.

| ID | Contratos | Obrigação e componentes | Prova |
| --- | --- | --- | --- |
| FD-01 | CD-01, RC-06, PF-03 | S/I examinam a folha mesmo sem títulos. Reutilizar colunas, nunca o dia encerrado por posição. | pagination, ambiguous, SP1–3, IP1–2 |
| FD-02 | CF-07, PF-08 | I distingue histórico, posição e seção pela faixa de coluna, estrutura da linha e valores. | history, annex, IP2 |
| FD-03 | CD-05, RC-09, PF-05 | S/I encaminham resíduo a movimento, controle, complemento, estrutura ou anexo comprovado. Ambiguidade financeira impede emissão parcial. | ambiguous, annex, SN08 |
| FD-04 | CF-01/02, PF-01 | S/I preservam cada ocorrência e os dois brutos mesmo com líquido invariável. | pagination, IN04, SP3 |
| FD-05 | CF-03/05/06/10, PF-02 | S/I confrontam posições e resumos, recomendam revisão com totais divergentes e preservam as linhas. | residual, IX9, SX2 |
| FD-06 | CD-06/10, RC-12 | Conservar indicação segura com controles coerentes, anexos e rodapés. Free mantém envio, conversão e download. | pagination, annex, navegador Free |
| FD-07 | CD-04, PF-04/06/09 | Respeitar segmentação, conta, período, datas de grupo e separação de caixa e posições. | ambiguous, annex, IX12, D06 |
| FD-08 | CD-08/09, RC-05/07 | Manter data, sinais, histórico, documento, conta, moeda, origem e identidade V2 nos atributos estáveis. | history, pagination, comparador de ocorrências |
| FD-09 | RC-11, PF-01 a 10 | Preservar proteções anteriores, recusas justificadas e 57 ocorrências reais. | test_native_cash_integrity, 130 replays, seis originais e H6 |
| FD-10 | CD-07, RC-10, CF-07 a 11 | Mesmos movimentos na API, Free, worker PRO, reabertura, CSV, XLSX e OFX elegível. | replay HTTP, delivery, roundtrip e test_statement_review_parity |

| Propriedade | Transformação e oráculo independente |
| --- | --- |
| PFD-01 | pagination distribui lançamentos em folhas distintas. Sequência e saldos constantes, origem acompanha a folha. |
| PFD-02 | pagination alterna títulos completos, parciais e ausentes sem perder o grupo aberto. |
| PFD-03 | history varia posição, grafia, quebra e termos de seção. Muda só o texto da ocorrência e sua identidade quando aplicável. |
| PFD-04 | pagination inclui pares não adjacentes. Entradas e módulo das saídas crescem pela soma dos pares. Líquido e saldo ficam iguais. |
| PFD-05 | annex contrapõe seção real com posições, histórico e comunicação institucional. |
| PFD-06 | residual contrasta posição aparente com lançamentos posteriores e totais obsoletos. |
| PFD-07 | ambiguous retira o dia ou o valor e troca identidade ou período. Proibido promover a seguro. |
| PFD-08 | history e comparação de FITIDs mantêm movimentos independentes, respeitada a ordem de ocorrências indistinguíveis. |

## Decisão e congelamento

A REL-04.2 percorre células, reinicia controles por bloco e não usa o fechamento como prova de cobertura. Reutilizar esse princípio e os mecanismos atuais de segmentação, geometria, agrupamento, revisão e exportação. Preferir intervenções locais nos dois leitores. O Santander tem documento e limite de saldos por período, o Itaú separa caixa, consolidado e investimentos. Uma guarda compartilhada por vocabulário ou presença de dinheiro perderia esse contexto, ampliaria o risco de recusa em outros bancos e exigiria nova passagem. Manter custo por página e nenhuma chamada adicional de OCR.

Verificados 593 e 942 hashes das entregas anteriores. Antes do código, congelados em tmp/rel0434/reserved 16 PDFs adicionais com SHA-256 individual no oracle.json, digest e6eb77d8500989a93e40a9068335c446a3fd1e06f759dea88a9b669829b744af. Gerador freeze.py com digest 5dde89bc8ea73a58be355e0befd239f07645d74b0d2015f8a8c687e6d34188d8. Para cada leitor, plain, split, partial e annex exigem recuperação segura, conflict exige recuperação com revisão, date, owner e orphan exigem recusa. Variam dia, altura, valores e históricos. Primeira execução reservada para depois da implementação. Generalização pelo implementador, sem avaliação cega. Não alterar expectativas, vetores, tolerâncias ou aprovações. Diferença protegida nova exige decisão H6 antes de publicar.
